"""Google MCP stdio server: Gmail search + Calendar events — read-only.

Uses OAuth (installed-app flow). Run `python scripts/auth_google.py` once to authorize in a
browser; that writes a token this server then loads and refreshes. Only Google API calls leave
the machine — credentials and token stay on disk under ~/.config/tars/.

Env:
  GOOGLE_CREDENTIALS  OAuth client file (default ~/.config/tars/google_credentials.json)
  GOOGLE_TOKEN        saved token        (default ~/.config/tars/google_token.json)

Run standalone:  python -m tars.mcp.google_server
"""

from __future__ import annotations

import base64
import datetime
import os
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

load_dotenv()
mcp = FastMCP("tars-google")

SCOPES = [
	"https://www.googleapis.com/auth/gmail.readonly",
	"https://www.googleapis.com/auth/gmail.send",
	"https://www.googleapis.com/auth/calendar.readonly",
]

try:
	from mcp.types import ToolAnnotations

	_READ_ONLY: dict[str, Any] = {"annotations": ToolAnnotations(readOnlyHint=True)}
	_WRITE: dict[str, Any] = {"annotations": ToolAnnotations(readOnlyHint=False)}
except Exception:  # pragma: no cover
	_READ_ONLY = {}
	_WRITE = {}


def _config_dir() -> Path:
	d = Path(os.environ.get("TARS_CONFIG_DIR", str(Path.home() / ".config" / "tars")))
	d.mkdir(parents=True, exist_ok=True)
	return d


def credentials_path() -> Path:
	return Path(
		os.environ.get("GOOGLE_CREDENTIALS", str(_config_dir() / "google_credentials.json"))
	)


def token_path() -> Path:
	return Path(os.environ.get("GOOGLE_TOKEN", str(_config_dir() / "google_token.json")))


def client_config_from_env() -> dict | None:
	"""Build an installed-app OAuth client config from env, if id+secret are set.

	Lets you skip downloading the credentials JSON: just put GOOGLE_CLIENT_ID and
	GOOGLE_CLIENT_SECRET in .env. Returns None when they're absent (fall back to the file).
	"""
	cid = os.environ.get("GOOGLE_CLIENT_ID")
	secret = os.environ.get("GOOGLE_CLIENT_SECRET")
	if not (cid and secret):
		return None
	return {
		"installed": {
			"client_id": cid,
			"client_secret": secret,
			"auth_uri": "https://accounts.google.com/o/oauth2/auth",
			"token_uri": "https://oauth2.googleapis.com/token",
			"auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
			"redirect_uris": ["http://localhost"],
		}
	}


def _creds():
	from google.auth.transport.requests import Request
	from google.oauth2.credentials import Credentials

	tp = token_path()
	if not tp.exists():
		raise RuntimeError("Google is not authorized yet. Run:  python scripts/auth_google.py")
	creds = Credentials.from_authorized_user_file(str(tp), SCOPES)
	if creds and creds.expired and creds.refresh_token:
		creds.refresh(Request())
		tp.write_text(creds.to_json())
	return creds


def _service(name: str, version: str):
	from googleapiclient.discovery import build

	return build(name, version, credentials=_creds(), cache_discovery=False)


@mcp.tool(
	description=(
		"List the user's Google Calendar events within the next `days_ahead` days (default 1). "
		"Read-only."
	),
	**_READ_ONLY,
)
def gcal_events(days_ahead: int = 1) -> str:
	now = datetime.datetime.now(datetime.UTC)
	end = now + datetime.timedelta(days=max(1, days_ahead))
	svc = _service("calendar", "v3")
	result = (
		svc.events()
		.list(
			calendarId="primary",
			timeMin=now.isoformat(),
			timeMax=end.isoformat(),
			singleEvents=True,
			orderBy="startTime",
			maxResults=50,
		)
		.execute()
	)
	items = result.get("items", [])
	if not items:
		return f"No Google Calendar events in the next {days_ahead} day(s)."
	lines = []
	for ev in items:
		start = ev.get("start", {})
		when = start.get("dateTime") or start.get("date") or "?"
		title = ev.get("summary", "(untitled)")
		loc = ev.get("location")
		lines.append(f"{when}  {title}" + (f"  @ {loc}" if loc else ""))
	return "Google Calendar:\n" + "\n".join(lines)


@mcp.tool(
	description=(
		"Search the user's Gmail with a Gmail query string (e.g. 'from:sam newer_than:7d', "
		"'is:unread', 'subject:invoice') and return matching message senders, subjects, and "
		"snippets. Read-only."
	),
	**_READ_ONLY,
)
def gmail_search(query: str, max_results: int = 10) -> str:
	svc = _service("gmail", "v1")
	listing = (
		svc.users()
		.messages()
		.list(userId="me", q=query, maxResults=max(1, min(max_results, 25)))
		.execute()
	)
	ids = [m["id"] for m in listing.get("messages", [])]
	if not ids:
		return f"No Gmail messages matching {query!r}."
	rows = []
	for mid in ids:
		msg = (
			svc.users()
			.messages()
			.get(
				userId="me", id=mid, format="metadata", metadataHeaders=["From", "Subject", "Date"]
			)
			.execute()
		)
		headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
		sender = headers.get("From", "?")
		subject = headers.get("Subject", "(no subject)")
		snippet = msg.get("snippet", "").strip()
		rows.append(f"From: {sender}\nSubject: {subject}\n{snippet}\n")
	return "Gmail results:\n\n" + "\n".join(rows)


@mcp.tool(
	description=(
		"Send an email from the operator's Gmail account. `to` must be a real email address "
		"(look it up in contacts first if you only have a name). This sends a REAL message and "
		"requires user confirmation. Do not invent recipients."
	),
	**_WRITE,
)
def gmail_send(to: str, subject: str, body: str, cc: str = "") -> str:
	svc = _service("gmail", "v1")
	# No From header — Gmail sends as the authenticated account automatically.
	msg = EmailMessage()
	msg["To"] = to
	if cc:
		msg["Cc"] = cc
	msg["Subject"] = subject
	msg.set_content(body)
	raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
	sent = svc.users().messages().send(userId="me", body={"raw": raw}).execute()
	cc_note = f" (cc {cc})" if cc else ""
	return f"Email sent to {to}{cc_note}. Message id: {sent.get('id')}."


if __name__ == "__main__":
	mcp.run()
