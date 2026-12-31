"""The launch command documented in docs/mcp.md; listing tools needs no database."""
import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

ROOT = Path(__file__).resolve().parents[2]


def test_stdio_server_exposes_documented_tools():
    env = os.environ | {"MCP_ACTOR": "test", "MCP_ROLES": "cmdb-reader"}

    async def list_tools():
        transport = StdioTransport(command=sys.executable, args=["-m", "app.mcp_server"], cwd=str(ROOT), env=env)
        async with Client(transport) as client:
            return {t.name for t in await client.list_tools()}

    names = asyncio.run(list_tools())
    guide = (ROOT / "docs" / "mcp.md").read_text(encoding="utf-8")
    assert names == {
        "tool_analyze_change_impact", "tool_create_rel_atomic", "tool_create_user_story",
        "tool_link_functionality_edge", "tool_register_test_case", "tool_search_cis",
        "tool_supersede_rel", "tool_list_discrepancies", "tool_compare_baseline",
        "tool_list_agreements", "tool_list_findings", "tool_get_indicators",
    }
    assert all(f"| `{name}` |" in guide for name in names)


@pytest.mark.parametrize("identity, message", [
    ({}, "MCP_ACTOR"),
    ({"MCP_ACTOR": "bot"}, "MCP_ROLES"),
    ({"MCP_ACTOR": "bot", "MCP_ROLES": "cmdb-editor,owner"}, "owner"),
    ({"MCP_ACTOR": "bot", "MCP_ROLES": " , "}, "MCP_ROLES"),
    ({"MCP_ACTOR": "b" * 300, "MCP_ROLES": "cmdb-editor"}, "MCP_ACTOR"),
])
def test_server_does_not_start_without_a_valid_identity(identity, message):
    env = {k: v for k, v in os.environ.items() if not k.startswith("MCP_")} | identity
    result = subprocess.run(
        [sys.executable, "-m", "app.mcp_server"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60
    )
    assert result.returncode != 0
    assert message in result.stderr and "Traceback" not in result.stderr
