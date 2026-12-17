"""Run this on YOUR computer once now, and again every ~60 days.

    python scripts/get_linkedin_token.py

It opens LinkedIn in your browser, you click "Allow", and it gets a fresh access
token. If the GitHub CLI (`gh`) is installed and logged in, it saves the token
straight into your repo's secrets; otherwise it prints what to paste.

Your LinkedIn app must have this exact redirect URL added (Auth tab):
    http://localhost:8765/callback
"""
import datetime as dt
import http.server
import os
import secrets
import shutil
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from getpass import getpass

import requests

REDIRECT = "http://localhost:8765/callback"
SCOPES = "openid profile w_member_social"


def ask(name, prompt, hidden=False):
    val = os.getenv(name, "").strip()
    if val:
        return val
    return (getpass if hidden else input)(prompt).strip()


def main():
    client_id = ask("LINKEDIN_CLIENT_ID", "LinkedIn app Client ID: ")
    client_secret = ask("LINKEDIN_CLIENT_SECRET", "LinkedIn app Client Secret (hidden): ", hidden=True)
    state = secrets.token_urlsafe(16)
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("state", [""])[0] == state:
                result.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            ok = "code" in result
            self.wfile.write(("<h2>Done — you can close this tab.</h2>" if ok
                              else f"<h2>Failed: {result.get('error_description', 'unknown')}</h2>").encode())
            threading.Thread(target=self.server.shutdown, daemon=True).start()

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("localhost", 8765), Handler)
    url = "https://www.linkedin.com/oauth/v2/authorization?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT,
        "state": state, "scope": SCOPES,
    })
    print("\nOpening LinkedIn in your browser. If it doesn't open, visit:\n" + url + "\n")
    webbrowser.open(url)
    server.serve_forever()

    if "code" not in result:
        sys.exit(f"Authorization failed: {result}")

    r = requests.post("https://www.linkedin.com/oauth/v2/accessToken", data={
        "grant_type": "authorization_code", "code": result["code"], "redirect_uri": REDIRECT,
        "client_id": client_id, "client_secret": client_secret,
    }, timeout=30)
    r.raise_for_status()
    tok = r.json()
    access = tok["access_token"]
    expires = (dt.date.today() + dt.timedelta(seconds=int(tok.get("expires_in", 5184000)))).isoformat()

    me = requests.get("https://api.linkedin.com/v2/userinfo",
                      headers={"Authorization": f"Bearer {access}"}, timeout=30).json()
    urn = "urn:li:person:" + me["sub"]
    print(f"\nConnected as: {me.get('name')}  ({urn})\nToken valid until: {expires}\n")

    values = {"LINKEDIN_ACCESS_TOKEN": access, "LINKEDIN_PERSON_URN": urn, "LINKEDIN_TOKEN_EXPIRES": expires}
    repo = os.getenv("GITHUB_REPO", "").strip()
    if shutil.which("gh"):
        repo = repo or input("GitHub repo to update (e.g. yourname/linkedin-autopost), Enter to skip: ").strip()
    if repo and shutil.which("gh"):
        for k, v in values.items():
            subprocess.run(["gh", "secret", "set", k, "--repo", repo, "--body", v], check=True)
        print(f"Saved 3 secrets to {repo}. Nothing else to do.")
    else:
        print("Add these as repository secrets (Settings → Secrets and variables → Actions):\n")
        for k, v in values.items():
            print(f"{k}\n{v}\n")


if __name__ == "__main__":
    main()
