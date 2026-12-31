"""The stack of docker-compose.yml, with the realm it imports. Needs the variables of .env and the schema."""
import asyncio
import html
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import DBAPIError

from scripts.login import login

ROOT = Path(__file__).resolve().parents[2]
ISSUER = os.environ["OIDC_ISSUER"]
PASSWORD = os.environ["CMDB_DEV_PASSWORD"]
API, MCP = "http://127.0.0.1:8000", "http://127.0.0.1:8001"
CLAUDE_CODE, CODEX = "http://localhost:8765/callback", "http://127.0.0.1:43117/callback"


@pytest.fixture(scope="session", autouse=True)
def servers():
    """Both servers, started as the guides say."""
    processes = [
        subprocess.Popen([sys.executable, "-m", "uvicorn", app, "--port", port], cwd=ROOT)
        for app, port in (("app.main:app", "8000"), ("app.mcp_http:app", "8001"))
    ]
    transport = httpx.HTTPTransport(retries=8)
    with httpx.Client(transport=transport) as client:
        assert client.get(f"{API}/openapi.json").status_code == 200
        assert client.post(f"{MCP}/mcp").status_code == 401
    yield
    for process in processes:
        process.terminate()
        process.wait(10)


def new_browser(**options):
    """Browsers send Secure cookies to localhost without TLS; httpx has to be told."""
    def accept(response):
        for cookie in browser.cookies.jar:
            cookie.secure = False

    browser = httpx.Client(event_hooks={"response": [accept]}, **options)
    return browser


def submit(browser, page, **fields):
    """Sends the form of a Keycloak page, as a person would."""
    form = re.search(r"<form\b.*?</form>", page.text, re.S)[0]
    action = html.unescape(re.search(r'action="([^"]+)"', form)[1])
    hidden = {}
    for tag in re.findall(r"<input\b[^>]*>", form):
        name, value = re.search(r'name="([^"]+)"', tag), re.search(r'value="([^"]*)"', tag)
        if name and 'type="hidden"' in tag:
            hidden[name[1]] = html.unescape(value[1]) if value else ""
    return browser.post(str(page.url.join(action)), data=hidden | fields)


def confirm_device(user, password=PASSWORD):
    def show(url):
        with new_browser(follow_redirects=True) as browser:
            page = submit(browser, browser.get(url), username=user, password=password)
            submit(browser, page, accept="Yes")
    return show


def token(user):
    return login(ISSUER, confirm_device(user))


@pytest.fixture(scope="session")
def tokens():
    found = {}

    def run(user):
        found[user] = token(user)

    threads = [threading.Thread(target=run, args=(f"dev-{r}",)) for r in ("reader", "editor", "admin", "auditor")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return found


def api(method, path, token, **kwargs):
    return httpx.request(method, f"{API}/api/v1{path}", headers={"Authorization": f"Bearer {token}"}, **kwargs)


@pytest.mark.parametrize("user, read, write, catalog, audit", [
    ("dev-reader", 200, 403, 403, 403),
    ("dev-editor", 200, 422, 403, 403),
    ("dev-admin", 200, 422, 422, 200),
    ("dev-auditor", 200, 403, 403, 200),
])
def test_each_user_of_the_realm_has_its_role_in_the_api(tokens, user, read, write, catalog, audit):
    got = [
        api("GET", "/ci-types", tokens[user]), api("POST", "/cis", tokens[user], json={}),
        api("POST", "/ci-types", tokens[user], json={}), api("GET", "/audit-events", tokens[user]),
    ]
    assert [r.status_code for r in got] == [read, write, catalog, audit]


def mcp_client(token):
    from fastmcp import Client

    return Client(f"{MCP}/mcp", auth=token)


def test_the_same_token_works_in_the_mcp_server(tokens):
    async def tools():
        async with mcp_client(tokens["dev-reader"]) as client:
            return await client.list_tools()

    assert len(asyncio.run(tools())) == 12


def authorize(redirect_uri, **extra):
    """The first half of the OAuth login of an MCP client, up to the page Keycloak answers with."""
    challenge = httpx.post(f"{MCP}/mcp").headers["WWW-Authenticate"]
    resource = httpx.get(re.search(r'resource_metadata="([^"]+)"', challenge)[1]).json()
    issuer = urlsplit(resource["authorization_servers"][0])
    metadata = httpx.get(
        f"{issuer.scheme}://{issuer.netloc}/.well-known/oauth-authorization-server{issuer.path}"
    ).json()
    assert "S256" in metadata["code_challenge_methods_supported"]
    # Codex changes its redirect address when the issuer does not identify itself.
    assert metadata["authorization_response_iss_parameter_supported"] is True
    browser = new_browser()
    page = browser.get(metadata["authorization_endpoint"], params={
        "client_id": "cmdb-agent", "response_type": "code", "redirect_uri": redirect_uri, "state": "s",
        # Claude Code adds offline_access when the issuer offers it.
        "scope": " ".join([*resource["scopes_supported"], "offline_access"]), "prompt": "consent",
        "resource": resource["resource"],
    } | extra)
    return browser, page, metadata


VERIFIER = "v" * 64
PKCE = {"code_challenge": "w1TpKUdYE9hUAcNSeeSRFioHDxfUxuHho_JHAfZ_vDM", "code_challenge_method": "S256"}


@pytest.mark.parametrize("redirect_uri", [CLAUDE_CODE, CODEX])
def test_an_agent_logs_a_person_in_and_acts_as_them(redirect_uri):
    browser, page, metadata = authorize(redirect_uri, **PKCE)
    answer = submit(browser, page, username="dev-reader", password=PASSWORD)
    location = answer.headers["Location"]
    assert location.startswith(redirect_uri)
    granted = httpx.post(metadata["token_endpoint"], data={
        "client_id": "cmdb-agent", "grant_type": "authorization_code", "redirect_uri": redirect_uri,
        "code": parse_qs(urlsplit(location).query)["code"][0], "code_verifier": VERIFIER, "resource": f"{MCP}/mcp",
    }).json()
    claims = jwt.decode(granted["access_token"], options={"verify_signature": False})
    assert claims["preferred_username"] == "dev-reader" and claims["exp"] - claims["iat"] == 300
    assert granted["refresh_token"]
    # Nothing but this server and these roles: not the person's Keycloak account.
    assert claims["aud"] == "cmdb-mcp" and "resource_access" not in claims
    assert set(claims["realm_access"]["roles"]) == {"cmdb-reader", "offline_access"}

    async def write():
        async with mcp_client(granted["access_token"]) as client:
            args = {"parent_id": 1, "child_id": 2}
            return await client.call_tool("tool_link_functionality_edge", args, raise_on_error=False)

    assert "FORBIDDEN" in asyncio.run(write()).content[0].text
    # The agent got a token for the MCP server, not for the REST API.
    assert api("GET", "/ci-types", granted["access_token"]).status_code == 401


def test_an_agent_needs_pkce_and_a_registered_address():
    _, page, _ = authorize(CODEX)
    assert "error=invalid_request" in page.headers.get("Location", "")
    _, page, _ = authorize("https://example.com/callback", **PKCE)
    assert page.status_code == 400


def test_our_clients_do_not_exchange_passwords_for_tokens():
    for client in ("cmdb-cli", "cmdb-agent"):
        response = httpx.post(f"{ISSUER}/protocol/openid-connect/token", data={
            "client_id": client, "grant_type": "password", "username": "dev-admin", "password": PASSWORD,
        })
        assert response.status_code == 400


def databases(url):
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return set(connection.execute(text("SHOW DATABASES")).scalars()) - {
                "information_schema", "performance_schema",
            }
    finally:
        engine.dispose()


def test_one_server_with_two_databases_that_do_not_see_each_other():
    cmdb = make_url(os.environ["DATABASE_URL"])
    keycloak = cmdb.set(username="keycloak", password=os.environ["KEYCLOAK_DB_PASSWORD"], database="keycloak")
    assert databases(cmdb) == {"cmdb_traceability"}
    assert databases(keycloak) == {"keycloak"}
    with pytest.raises(DBAPIError, match="denied"):
        databases(cmdb.set(database="keycloak"))


def test_the_database_script_can_be_repeated():
    command = ["docker", "compose", "exec", "-T", "mysql", "bash", "/docker-entrypoint-initdb.d/10-keycloak.sh"]
    assert subprocess.run(command, cwd=ROOT, timeout=60).returncode == 0
