"""Loads a CSV file of CIs from a source.

    export CMDB_TOKEN=$(uv run python -m scripts.login)
    uv run python -m scripts.load_cis servers.csv --source SCANNER --dry-run

Columns are separated by commas, semicolons or tabs. The first line names them: source_key, ci_type
and name; optionally external_key, description, environment, criticality and classification. An empty
cell says nothing about the CI.
"""
import argparse
import csv
import io
import os
import sys
from pathlib import Path
from urllib.parse import quote

import httpx

from app.config import ConfigError, required

BATCH = 1000  # the most the API takes at once


def read(path: str) -> list[dict]:
    content = Path(path).read_bytes()
    try:
        content = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        print(f"{path} is not UTF-8: I read it as Windows-1252.", file=sys.stderr)
        content = content.decode("cp1252")
    header = content.partition("\n")[0]
    rows = csv.reader(io.StringIO(content, newline=""), delimiter=max(",;\t", key=header.count), strict=True)
    names = [name.strip() for name in next(rows, [])]
    if len(names) != len(set(names)):
        raise ValueError("a column is twice in the first line")
    items, lines = [], {}
    for row in rows:
        if not row:
            continue
        if len(row) != len(names):
            raise ValueError(f"line {rows.line_num} does not have the columns of the first one")
        item = {name: value.strip() for name, value in zip(names, row) if value.strip()}
        if (key := item.get("source_key")) and lines.setdefault(key, rows.line_num) != rows.line_num:
            raise ValueError(f"{key} is in lines {lines[key]} and {rows.line_num}")
        items.append(item)
    if not items:
        raise ValueError("there are no CIs in the file")
    return items


def _explain(response: httpx.Response) -> str:
    try:
        detail = response.json()["detail"]
    except (ValueError, KeyError, TypeError):
        return f"HTTP {response.status_code}"
    if isinstance(detail, dict):
        return f"{detail['code']}: {detail.get('message', '')}"
    if not isinstance(detail, list):
        return f"HTTP {response.status_code}: {detail}"
    # Where: body, items, position, field.
    return "\n".join(f"  {'.'.join(map(str, e['loc'][1:]))}: {e['msg']}" for e in detail[:10])


def load(client: httpx.Client, source: str, items: list[dict], dry_run: bool) -> bool:
    done = True
    for start in range(0, len(items), BATCH):
        batch = items[start:start + BATCH]
        url = f"/api/v1/sources/{quote(source, safe='')}/loads"
        response = client.post(url, json={"items": batch, "dry_run": dry_run})
        where = f"CIs {start + 1} to {start + len(batch)}"
        if response.status_code != 200:
            print(f"{where}: nothing loaded, and I stop here.\n{_explain(response)}", file=sys.stderr)
            return False
        result = response.json()
        print(f"{where}: " + ", ".join(f"{count} {name}" for name, count in result["summary"].items()))
        for item in result["items"]:
            for c in item["conflicts"]:
                print(f"  {item['source_key']}: {c['attribute']} is {c['recorded']!r} ({c['recorded_by']}),"
                      f" the file says {c['found']!r}")
        for item in result["rejected"]:
            print(f"  {item['source_key']}: rejected, {item['error']}")
            done = False
    return done


def main() -> None:
    parser = argparse.ArgumentParser(description="Loads a CSV file of CIs from a source.")
    parser.add_argument("file")
    parser.add_argument("--source", required=True, help="code of the source")
    parser.add_argument("--dry-run", action="store_true", help="tell what it would do, without doing it")
    parser.add_argument("--change-ref", help="key of the change in the tool that manages them")
    parser.add_argument("--emergency", action="store_true", help="go ahead without a change; it stays pending")
    parser.add_argument("--api", default=os.environ.get("CMDB_API", "http://127.0.0.1:8000"))
    arguments = parser.parse_args()
    try:
        headers = {"Authorization": f"Bearer {required('CMDB_TOKEN')}"}
        if arguments.change_ref:
            headers["X-Change-Ref"] = arguments.change_ref.encode()
        if arguments.emergency:
            headers["X-Change-Emergency"] = "true"
        items = read(arguments.file)
        with httpx.Client(base_url=arguments.api, headers=headers, timeout=120) as client:
            sys.exit(0 if load(client, arguments.source, items, arguments.dry_run) else 1)
    except (ConfigError, OSError, ValueError, csv.Error, httpx.HTTPError) as exc:
        sys.exit(f"{arguments.file}: {exc}")


if __name__ == "__main__":
    main()
