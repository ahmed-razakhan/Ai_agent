"""NEXA Gmail reader.

Reads your inbox (IMAP, read-only peek). Sends a reply only when the NEXA
backend runs --send, which happens only after you press Send in NEXA.
It never deletes or changes mail.

One-time setup (you do this yourself):
  1. Create a Google Cloud project and enable the Gmail API.
  2. Create an OAuth client of type "Desktop app" and download its JSON.
  3. Save that file as voice\\gmail\\client_secret.json
  4. Run:  voice\\.venv\\Scripts\\python.exe voice\\gmail_reader.py --login
     Your browser opens; sign in and allow read-only access.

Tokens are stored in voice\\gmail\\token.json. Both files are git-ignored.
"""
from __future__ import annotations

import http.server
import json
import secrets
import sys
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
GMAIL_DIR = ROOT / "gmail"
CLIENT_FILE = GMAIL_DIR / "client_secret.json"
TOKEN_FILE = GMAIL_DIR / "token.json"

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
REDIRECT_PORT = 8765
REDIRECT_URI = f"http://127.0.0.1:{REDIRECT_PORT}/callback"


class GmailError(RuntimeError):
    pass


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _client() -> dict:
    if not CLIENT_FILE.exists():
        raise GmailError(
            "Gmail is not set up yet. Save your Google client file as "
            "voice\\gmail\\client_secret.json, then run gmail_reader.py --login."
        )
    data = _load_json(CLIENT_FILE)
    return data.get("installed") or data.get("web") or data


def _open_login_page(url: str) -> None:
    """Open the Google sign-in in the Chrome profile signed into the Gmail account.

    NEXA_GMAIL_CHROME_PROFILE is the Chrome profile folder name. On this PC,
    'Default' is the profile named "Person 1" signed into khanahmed50776@gmail.com.
    """
    import os
    import subprocess

    profile = os.environ.get("NEXA_GMAIL_CHROME_PROFILE", "Default")
    chrome = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe"
    if chrome.exists():
        subprocess.Popen([str(chrome), f"--profile-directory={profile}", url])
    else:
        webbrowser.open(url)


def login() -> str:
    """Open the browser, wait for the Google redirect, and store the tokens."""
    client = _client()
    state = secrets.token_urlsafe(16)
    params = {
        "client_id": client["client_id"],
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    result: dict = {}
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if query.get("state", [""])[0] != state:
                result["error"] = "state mismatch"
            else:
                result["code"] = query.get("code", [""])[0]
                result["error"] = query.get("error", [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h2>NEXA: Gmail sign-in finished. You can close this tab.</h2>".encode("utf-8"))
            done.set()

        def log_message(self, *args):  # keep the console quiet
            pass

    server = http.server.HTTPServer(("127.0.0.1", REDIRECT_PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        _open_login_page(AUTH_URL + "?" + urllib.parse.urlencode(params))
        if not done.wait(timeout=300):
            raise GmailError("Sign-in timed out.")
    finally:
        server.shutdown()

    if result.get("error") or not result.get("code"):
        raise GmailError(f"Sign-in failed: {result.get('error') or 'no code'}")

    response = requests.post(
        TOKEN_URL,
        data={
            "code": result["code"],
            "client_id": client["client_id"],
            "client_secret": client.get("client_secret", ""),
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        },
        timeout=20,
    )
    response.raise_for_status()
    tokens = response.json()
    tokens["obtained_at"] = time.time()
    GMAIL_DIR.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(json.dumps(tokens, indent=2), encoding="utf-8")
    return "Gmail is connected. NEXA can now read your emails."


def _access_token() -> str:
    if not TOKEN_FILE.exists():
        raise GmailError("Gmail is not connected yet. Run gmail_reader.py --login once.")
    tokens = _load_json(TOKEN_FILE)
    expires_in = int(tokens.get("expires_in", 3600))
    if time.time() - float(tokens.get("obtained_at", 0)) < expires_in - 60 and tokens.get("access_token"):
        return tokens["access_token"]

    client = _client()
    response = requests.post(
        TOKEN_URL,
        data={
            "client_id": client["client_id"],
            "client_secret": client.get("client_secret", ""),
            "refresh_token": tokens["refresh_token"],
            "grant_type": "refresh_token",
        },
        timeout=20,
    )
    response.raise_for_status()
    fresh = response.json()
    tokens.update(
        access_token=fresh["access_token"],
        expires_in=fresh.get("expires_in", 3600),
        obtained_at=time.time(),
    )
    TOKEN_FILE.write_text(json.dumps(tokens, indent=2), encoding="utf-8")
    return tokens["access_token"]


def _get(path: str, params: dict | None = None) -> dict:
    response = requests.get(
        API + path,
        params=params,
        headers={"Authorization": "Bearer " + _access_token()},
        timeout=20,
    )
    if response.status_code == 401:
        raise GmailError("Gmail sign-in expired. Run gmail_reader.py --login again.")
    response.raise_for_status()
    return response.json()


def _header(message: dict, name: str) -> str:
    for header in message.get("payload", {}).get("headers", []):
        if header.get("name", "").lower() == name.lower():
            return header.get("value", "")
    return ""


IMAP_FILE = GMAIL_DIR / "imap.json"


def _decode_header_text(value: str) -> str:
    from email.header import decode_header, make_header

    try:
        return str(make_header(decode_header(value or "")))
    except Exception:
        return value or ""


def _sender_address(from_header: str) -> str:
    from email.utils import parseaddr

    return parseaddr(from_header or "")[1]


def _recent_emails_imap(config: dict, limit: int, unread_only: bool, days: int | None) -> list[dict]:
    """Read-only inbox check over IMAP with a Gmail App Password."""
    import email
    import imaplib
    from datetime import datetime, timedelta

    server = imaplib.IMAP4_SSL("imap.gmail.com")
    try:
        # Google shows App Passwords in groups of four; the login needs them joined.
        password = str(config.get("app_password", "")).replace(" ", "")
        if not password or password == "PASTE-PASSWORD-HERE":
            raise GmailError("The App Password is not set yet in voice\\gmail\\imap.json.")
        try:
            server.login(config["email"], password)
        except imaplib.IMAP4.error as exc:
            raise GmailError("Gmail rejected the App Password in voice\\gmail\\imap.json.") from exc
        server.select("INBOX", readonly=True)
        criteria = ["UNSEEN"] if unread_only else []
        if days:
            since = (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")
            criteria += ["SINCE", since]
        _typ, data = server.search(None, *(criteria or ["ALL"]))
        ids = data[0].split()[-limit:][::-1]
        emails = []
        for num in ids:
            _typ, parts = server.fetch(num, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID REFERENCES)])")
            message = email.message_from_bytes(parts[0][1])
            emails.append(
                {
                    "from": _decode_header_text(message.get("From", "")),
                    "subject": _decode_header_text(message.get("Subject", "")) or "(no subject)",
                    "date": message.get("Date", ""),
                    "snippet": "",
                    "message_id": str(message.get("Message-ID") or "").strip(),
                    "references": " ".join(str(message.get("References") or "").split()),
                    "address": _sender_address(message.get("From", "")),
                }
            )
        return emails
    finally:
        try:
            server.logout()
        except Exception:
            pass


def recent_emails(limit: int = 5, unread_only: bool = False, query: str = "") -> list[dict]:
    """Return the latest emails as dicts with sender, subject, date and snippet.

    query is an extra Gmail search, e.g. "newer_than:1d" for the last 24 hours.
    Uses the App Password (IMAP) if voice\\gmail\\imap.json exists, otherwise the Gmail API.
    """
    limit = max(1, min(int(limit), 10))
    if IMAP_FILE.exists():
        config = _load_json(IMAP_FILE)
        days = 1 if "newer_than:1d" in query else None
        return _recent_emails_imap(config, limit, unread_only, days)
    params = {"maxResults": limit, "labelIds": "INBOX"}
    search = " ".join(part for part in [("is:unread" if unread_only else ""), query] if part)
    if search:
        params["q"] = search
    listing = _get("/messages", params)
    emails = []
    for item in listing.get("messages", []):
        message = _get(
            f"/messages/{item['id']}",
            {"format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]},
        )
        emails.append(
            {
                "from": _header(message, "From"),
                "subject": _header(message, "Subject") or "(no subject)",
                "date": _header(message, "Date"),
                "snippet": message.get("snippet", ""),
            }
        )
    return emails


def _imap_login_from_file():
    import imaplib

    config = _load_json(IMAP_FILE)
    password = str(config.get("app_password", "")).replace(" ", "")
    if not password or password == "PASTE-PASSWORD-HERE":
        raise GmailError("The App Password is not set yet in voice\\gmail\\imap.json.")
    server = imaplib.IMAP4_SSL("imap.gmail.com")
    try:
        server.login(config["email"], password)
    except imaplib.IMAP4.error as exc:
        raise GmailError("Gmail rejected the App Password in voice\\gmail\\imap.json.") from exc
    return server


def fetch_body(message_id: str, limit: int = 2000) -> str:
    """Plain-text body of one inbox message, read with BODY.PEEK (does not mark it read)."""
    import email
    from email.policy import default as default_policy

    if not message_id or any(ch in message_id for ch in '"\r\n'):
        return ""
    server = _imap_login_from_file()
    try:
        server.select("INBOX", readonly=True)
        _typ, data = server.search(None, "HEADER", "Message-ID", f'"{message_id}"')
        ids = data[0].split() if data and data[0] else []
        if not ids:
            return ""
        _typ, parts = server.fetch(ids[-1], "(BODY.PEEK[])")
        message = email.message_from_bytes(parts[0][1], policy=default_policy)
        part = message.get_body(preferencelist=("plain",))
        text = part.get_content() if part is not None else ""
        return " ".join(str(text).split())[:limit]
    finally:
        try:
            server.logout()
        except Exception:
            pass


def send_reply(to: str, subject: str, body: str, message_id: str = "", references: str = "") -> None:
    """Send one reply over SMTP. Called only after the user presses Send in NEXA."""
    import smtplib
    import ssl
    from email.message import EmailMessage

    config = _load_json(IMAP_FILE)
    password = str(config.get("app_password", "")).replace(" ", "")
    sender = str(config.get("email", "")).strip()
    if not sender or not password or password == "PASTE-PASSWORD-HERE":
        raise GmailError("Gmail is not set up for sending. Check voice\\gmail\\imap.json.")
    if not to or "@" not in to or any(ch in to for ch in "\r\n"):
        raise GmailError("The reply has no valid recipient.")
    if any(ch in subject for ch in "\r\n"):
        raise GmailError("The subject has a line break.")
    if not body.strip() or len(body) > 5000:
        raise GmailError("The reply is empty or too long.")

    message = EmailMessage()
    message["From"] = sender
    message["To"] = to
    message["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    if message_id:
        message["In-Reply-To"] = message_id
        message["References"] = (references + " " + message_id).strip()
    message.set_content(body)

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30) as smtp:
            smtp.login(sender, password)
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        raise GmailError("Gmail rejected the App Password for sending.") from exc


def summarize_for_chat(emails: list[dict]) -> str:
    if not emails:
        return "You have no emails in your inbox."
    lines = []
    for number, mail in enumerate(emails, start=1):
        sender = mail["from"].split("<")[0].strip().strip('"') or mail["from"]
        lines.append(f"{number}. {sender}: {mail['subject']}")
    return "Your latest emails:\n" + "\n".join(lines)


if __name__ == "__main__":
    if "--login" in sys.argv:
        print(login())
    elif "--send" in sys.argv or "--body" in sys.argv:
        # Called only by the NEXA backend. --send happens only after you press Send.
        import json as _json
        try:
            payload = _json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
            if "--send" in sys.argv:
                send_reply(
                    str(payload.get("to", "")),
                    str(payload.get("subject", "")),
                    str(payload.get("body", "")),
                    str(payload.get("message_id", "")),
                    str(payload.get("references", "")),
                )
                print(_json.dumps({"ok": True}))
            else:
                print(_json.dumps({"ok": True, "body": fetch_body(str(payload.get("message_id", "")))}))
        except GmailError as exc:
            print(_json.dumps({"ok": False, "error": str(exc)}))
        except Exception as exc:
            print(_json.dumps({"ok": False, "error": f"Gmail step failed ({type(exc).__name__})"}))
    elif "--json" in sys.argv:
        # Machine-readable output for the NEXA backend.
        import json as _json
        try:
            print(_json.dumps({"ok": True, "emails": recent_emails(10)}))
        except GmailError as exc:
            print(_json.dumps({"ok": False, "error": str(exc)}))
        except Exception as exc:  # keep the backend response clean
            print(_json.dumps({"ok": False, "error": f"Gmail check failed ({type(exc).__name__})"}))
    else:
        try:
            print(summarize_for_chat(recent_emails(5)))
        except GmailError as exc:
            print(exc)
