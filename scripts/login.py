"""Logs a person in with a browser and prints a token for the API and the MCP server.

    export CMDB_TOKEN=$(uv run python -m scripts.login)

Uses the device flow of the issuer in OIDC_ISSUER, as the public client `cmdb-cli`.
"""
import sys
import time

import httpx

from app.config import ConfigError, required

CLIENT_ID = "cmdb-cli"
GRANT = "urn:ietf:params:oauth:grant-type:device_code"


class LoginError(RuntimeError):
    pass


def login(issuer: str, show) -> str:
    """Calls `show` with the page where the person confirms, and waits for them."""
    with httpx.Client(timeout=10) as http:
        discovery = http.get(issuer.rstrip("/") + "/.well-known/openid-configuration").raise_for_status().json()
        request = {"client_id": CLIENT_ID, "scope": "openid"}
        device = http.post(discovery["device_authorization_endpoint"], data=request).raise_for_status().json()
        show(device["verification_uri_complete"])
        interval, deadline = device.get("interval", 5), time.monotonic() + device["expires_in"]
        while time.monotonic() < deadline:
            time.sleep(interval)
            answer = http.post(discovery["token_endpoint"], data={
                "client_id": CLIENT_ID, "grant_type": GRANT, "device_code": device["device_code"],
            }).json()
            if "access_token" in answer:
                return answer["access_token"]
            if answer.get("error") == "slow_down":
                interval += 5
            elif answer.get("error") != "authorization_pending":
                raise LoginError(answer.get("error_description") or answer.get("error") or "Login failed")
    raise LoginError("Nobody confirmed the login in time")


def main() -> None:
    try:
        print(login(required("OIDC_ISSUER"), lambda url: print(f"Open {url}", file=sys.stderr, flush=True)))
    except (ConfigError, LoginError, httpx.HTTPError) as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
