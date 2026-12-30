"""The MCP server over HTTP: who calls is whoever the token names."""
import asyncio
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from fastmcp import Client
from fastmcp.exceptions import ToolError

AUDIENCE = "cmdb-mcp"


@pytest.fixture(scope="module")
def server():
    from app.mcp_http import app

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive()
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(10)


def ping(url, token=None):
    headers = {"Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return httpx.post(f"{url}/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})


async def call(url, token, name, args):
    async with Client(f"{url}/mcp", auth=token) as client:
        return (await client.call_tool(name, args)).data


def story(tag, functionality, n=0):
    return {"payload": {"external_key": f"{tag}-{n}", "title": "t", "functionality_id": functionality}}


def test_without_a_token_it_says_where_to_get_one(server, idp):
    response = ping(server)
    assert response.status_code == 401
    assert "/.well-known/oauth-protected-resource/mcp" in response.headers["WWW-Authenticate"]
    metadata = httpx.get(f"{server}/.well-known/oauth-protected-resource/mcp").json()
    assert [s.rstrip("/") for s in metadata["authorization_servers"]] == [idp.issuer]
    assert metadata["resource"] == "http://127.0.0.1:8001/mcp"
    assert metadata["scopes_supported"] == ["openid"]


def test_only_tokens_for_this_server_are_accepted(server, idp):
    assert ping(server, idp.token("ana", "cmdb-admin")).status_code == 401  # for the REST API
    assert ping(server, idp.token("ana", "cmdb-admin", aud=AUDIENCE, hours=-1)).status_code == 401
    assert ping(server, "x").status_code == 401
    assert ping(server, idp.token("ana", "cmdb-admin", aud=AUDIENCE)).status_code != 401


def test_the_role_of_the_token_decides(server, idp, catalog, tag):
    f = catalog["functionality"]
    for roles in ((), ("cmdb-reader",)):
        token = idp.token("ana", *roles, aud=AUDIENCE)
        with pytest.raises(ToolError, match="FORBIDDEN"):
            asyncio.run(call(server, token, "tool_create_user_story", story(tag, f)))
    impact = asyncio.run(call(server, token, "tool_analyze_change_impact", {"ci_id": catalog["cis"][0]}))
    assert impact


def test_each_write_belongs_to_the_person_of_its_token(server, idp, api, catalog, tag, logs):
    f = catalog["functionality"]

    async def both():
        return await asyncio.gather(*(
            call(server, idp.token(f"{tag}-{who}", "cmdb-editor", aud=AUDIENCE),
                 "tool_create_user_story", story(f"{tag}-{who}", f, n))
            for n in range(5) for who in ("ana", "luis")
        ))

    asyncio.run(both())
    for who in ("ana", "luis"):
        events = api.get("/audit-events", actor=f"{tag}-{who}").json()["items"]
        assert len(events) == 5
        assert {e["channel"] for e in events} == {"MCP"}
        assert all(e["after"]["external_key"].startswith(f"{tag}-{who}") for e in events)
    assert {r["actor"] for r in logs if r.get("tool")} == {f"{tag}-ana", f"{tag}-luis"}


def test_an_unreachable_issuer_is_not_a_bad_token(server, idp, monkeypatch):
    from app import mcp_http
    from app.domain.exceptions import AuthUnavailableError

    def down(token):
        raise AuthUnavailableError("The identity provider is not answering, retry later")

    monkeypatch.setattr(mcp_http.verifier, "verify", down)
    response = ping(server, idp.token("ana", "cmdb-admin", aud=AUDIENCE))
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "AUTH_UNAVAILABLE"
