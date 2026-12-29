"""The launch command documented in docs/mcp.md; listing tools needs no database."""
import asyncio
import sys
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

ROOT = Path(__file__).resolve().parents[2]


def test_stdio_server_exposes_documented_tools():
    async def list_tools():
        transport = StdioTransport(command=sys.executable, args=["-m", "app.mcp_server"], cwd=str(ROOT))
        async with Client(transport) as client:
            return {t.name for t in await client.list_tools()}

    names = asyncio.run(list_tools())
    guide = (ROOT / "docs" / "mcp.md").read_text(encoding="utf-8")
    assert names == {
        "tool_analyze_change_impact", "tool_create_rel_atomic", "tool_create_user_story",
        "tool_link_functionality_edge", "tool_register_test_case", "tool_supersede_rel",
    }
    assert all(f"| `{name}` |" in guide for name in names)
