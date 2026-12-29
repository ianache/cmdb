"""A throwaway OpenID Connect issuer for development and tests. Never deploy it.

    uv run python -m scripts.dev_idp

prints a token per role and serves the signing keys until it is stopped.
"""
import argparse
import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.domain.context import ROLES

AUDIENCE = "cmdb-api"


class DevIdp:
    def __init__(self, port: int = 0) -> None:
        self.kid = uuid.uuid4().hex
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        idp = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = {
                    "/.well-known/openid-configuration": {"issuer": idp.issuer, "jwks_uri": f"{idp.issuer}/jwks"},
                    "/jwks": idp.jwks(),
                }.get(self.path)
                self.send_response(200 if body else 404)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.issuer = f"http://127.0.0.1:{self.server.server_port}"

    def start(self) -> "DevIdp":
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def jwks(self) -> dict:
        public = jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
        return {"keys": [public | {"kid": self.kid, "use": "sig"}]}

    def token(self, subject: str, *roles: str, hours: float = 8, **claims) -> str:
        now = int(time.time())
        payload = {
            "iss": self.issuer, "aud": AUDIENCE, "sub": subject, "preferred_username": subject,
            "iat": now, "exp": now + int(hours * 3600), "roles": list(roles),
        } | claims
        return jwt.encode(payload, self.key, algorithm="RS256", headers={"kid": self.kid})


def main() -> None:
    parser = argparse.ArgumentParser(description="Development token issuer")
    parser.add_argument("--port", type=int, default=9000)
    idp = DevIdp(parser.parse_args().port).start()
    print(f"OIDC_ISSUER={idp.issuer}\nOIDC_AUDIENCE={AUDIENCE}")
    for role in ROLES:
        print(f"\n# {role}, 8 hours\n{idp.token(role.replace('cmdb-', 'dev-'), role)}")
    print("\nServing keys. The tokens stop working when this process ends (Ctrl+C).", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
