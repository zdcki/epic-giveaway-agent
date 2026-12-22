#!/usr/bin/env python3
"""Create a Gmail API refresh token locally; credentials are never written to disk."""
from __future__ import annotations

import base64
import getpass
import hashlib
import json
import secrets
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse, parse_qs
from urllib.request import Request, urlopen


AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/gmail.send"


def base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def main() -> int:
    print("Gmail API OAuth setup")
    print("This helper only requests permission to SEND mail (gmail.send).")
    client_id = input("OAuth Client ID: ").strip()
    client_secret = getpass.getpass("OAuth Client Secret (input hidden): ").strip()
    if not client_id or not client_secret:
        print("Client ID and Client Secret are required.", file=sys.stderr)
        return 1

    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64url(hashlib.sha256(verifier.encode("ascii")).digest())

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            params = parse_qs(urlparse(self.path).query)
            returned_state = params.get("state", [""])[0]
            if returned_state != state:
                self.server.oauth_error = "OAuth state check failed."
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"OAuth state check failed. You can close this tab.")
                return

            error = params.get("error", [""])[0]
            if error:
                self.server.oauth_error = error
            else:
                self.server.auth_code = params.get("code", [""])[0]

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><body><h2>Google authorization received.</h2>"
                b"<p>You can close this tab and return to the terminal.</p></body></html>"
            )

        def log_message(self, fmt: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), CallbackHandler)
    server.timeout = 300
    redirect_uri = f"http://127.0.0.1:{server.server_port}/"
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    auth_url = AUTH_URL + "?" + urlencode(params)

    print("\nOpening Google sign-in in your browser.")
    print("Sign in to the Gmail account that the agent should send FROM.")
    print("Approve the send-only permission. Do not share the resulting token.\n")
    try:
        opened = webbrowser.open(auth_url)
        if not opened:
            print("Browser did not open automatically. Open this URL manually:\n")
            print(auth_url)
        server.handle_request()
    finally:
        server.server_close()

    if getattr(server, "oauth_error", None):
        print(f"Google authorization failed: {server.oauth_error}", file=sys.stderr)
        return 1
    auth_code = getattr(server, "auth_code", "")
    if not auth_code:
        print("No authorization code received (timed out or cancelled).", file=sys.stderr)
        return 1

    form = urlencode({
        "code": auth_code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
        "code_verifier": verifier,
    }).encode("utf-8")
    request = Request(
        TOKEN_URL,
        data=form,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            token_data = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        print(f"Google token exchange failed (HTTP {exc.code}): {detail}", file=sys.stderr)
        return 1
    except (URLError, TimeoutError, ValueError) as exc:
        print(f"Could not contact Google token endpoint: {exc}", file=sys.stderr)
        return 1

    refresh_token = token_data.get("refresh_token")
    if not refresh_token:
        print(
            "Google did not return a refresh_token. Check that offline access is allowed "
            "and repeat consent with prompt=consent. No token has been saved.",
            file=sys.stderr,
        )
        return 1

    print("\nSUCCESS. Copy the value below into the GitHub secret GMAIL_REFRESH_TOKEN.")
    print("Do not paste this value into chats, issues, source files, or screenshots.\n")
    print(refresh_token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
