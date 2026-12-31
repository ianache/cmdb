"""How complete, right and recent the information of the CIs in use is.

Nothing is stored: each figure uses the conditions of the filters of `GET /cis`, so the list it links
to has exactly the CIs that pull it down.
"""
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from app.schemas import IndicatorGroup
from app.services import ci_service

# code: (name, formula, filter that lists the failing ones, whether only the checked CIs count)
_INDICATORS = {
    "completeness": (
        "Completeness", "CIs with nothing in `missing` / CIs in use", "incomplete", False,
    ),
    "accuracy": (
        "Accuracy", "CIs without open discrepancies / CIs in use that were ever verified or have open discrepancies",
        "discrepant", True,
    ),
    "currency": (
        "Currency", "CIs whose verification is not overdue / CIs in use", "overdue", False,
    ),
}


def percent(part: int, whole: int) -> float | None:
    """Rounded down, so it only says 100 when nothing fails."""
    return 1000 * part // whole / 10 if whole else None


def _indicators(counts: dict, scope: dict) -> list[dict]:
    found = []
    for code, (name, formula, flag, only_checked) in _INDICATORS.items():
        whole, failing = counts["checked" if only_checked else "in_use"], counts[flag]
        link = urlencode({"in_use": "true", flag: "true"} | scope)
        found.append({
            "code": code, "name": name, "formula": formula, "numerator": whole - failing, "denominator": whole,
            "percent": percent(whole - failing, whole), "failing": failing, "failing_cis": f"/api/v1/cis?{link}",
        })
    return found


def _group(row: dict, by: str) -> tuple[dict, dict]:
    """What identifies the group, and the filters that select its CIs."""
    if by == "ci_type":
        return {"ci_type": row["ci_type"]}, {"ci_type": row["ci_type"]}
    if row["owner_id"] is None:
        return {"owner": None}, {"owned": "false"}
    owner = {"party_id": row["owner_id"], "name": row["owner_name"]}
    return {"owner": owner}, {"party_id": row["owner_id"], "responsible_role": "OWNER"}


def indicators(session: Session, group_by: IndicatorGroup | None = None) -> dict:
    rows = ci_service.quality_counts(session, group_by)
    totals = {name: sum(row[name] for row in rows) for name in ("in_use", "checked", "incomplete", "discrepant",
                                                                "overdue")}
    groups = []
    for row in rows if group_by else []:
        identity, scope = _group(row, group_by)
        groups.append(identity | {"indicators": _indicators(row, scope)})
    return {"indicators": _indicators(totals, {}), "group_by": group_by, "groups": groups}
