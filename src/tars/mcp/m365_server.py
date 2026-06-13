"""Microsoft 365 MCP stdio server: Outlook mail search — read-only (Microsoft Graph).

Uses MSAL (public-client / installed-app flow). Run `python scripts/auth_m365.py` once to sign
in via a browser; the token cache is persisted and silently refreshed afterward. Only Graph API
calls leave the machine.

Env:
  M365_CLIENT_ID   Azure app (application) id — required
  M365_TENANT      'common' (work + personal, default), 'consumers', 'organizations', or a tenant id
  M365_TOKEN       token cache path (default ~/.config/tars/m365_token.json)

Run standalone:  python -m tars.mcp.m365_server
"""

from __future__ import annotations

import os
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

load_dotenv()
mcp = FastMCP("tars-m365")

SCOPES = ["Mail.Read"]
GRAPH = "https://graph.microsoft.com/v1.0"

try:
	from mcp.types import ToolAnnotations

	_READ_ONLY: dict[str, Any] = {"annotations": ToolAnnotations(readOnlyHint=True)}
except Exception:  # pragma: no cover
	_READ_ONLY = {}


def _config_dir() -> Path:
	d = Path(os.environ.get("TARS_CONFIG_DIR", str(Path.home() / ".config" / "tars")))
	d.mkdir(parents=True, exist_ok=True)
	return d


def token_path() -> Path:
	return Path(os.environ.get("M365_TOKEN", str(_config_dir() / "m365_token.json")))


def authority() -> str:
	return f"https://login.microsoftonline.com/{os.environ.get('M365_TENANT', 'common')}"


def build_app(cache=None):
	import msal

	client_id = os.environ.get("M365_CLIENT_ID")
	if not client_id:
		raise RuntimeError("M365_CLIENT_ID is not set. See docs/SETUP_M365.md.")
	return msal.PublicClientApplication(client_id, authority=authority(), token_cache=cache)


def load_cache():
	import msal

	cache = msal.SerializableTokenCache()
	tp = token_path()
	if tp.exists():
		cache.deserialize(tp.read_text())
	return cache


def save_cache(cache) -> None:
	if cache.has_state_changed:
		token_path().write_text(cache.serialize())


def _access_token() -> str:
	cache = load_cache()
	app = build_app(cache)
	accounts = app.get_accounts()
	if not accounts:
		raise RuntimeError("Microsoft 365 is not signed in yet. Run:  python scripts/auth_m365.py")
	result = app.acquire_token_silent(SCOPES, account=accounts[0])
	save_cache(cache)
	if not result or "access_token" not in result:
		raise RuntimeError("Could not refresh the Microsoft token. Re-run scripts/auth_m365.py.")
	return result["access_token"]


def _graph_get(path: str, params: dict[str, str], token: str) -> dict[str, Any]:
	import json

	query = urllib.parse.urlencode(params, safe='"')
	url = f"{GRAPH}{path}?{query}"
	req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
	with urllib.request.urlopen(req, timeout=30) as resp:
		return json.loads(resp.read().decode())


@mcp.tool(
	description=(
		"Search the user's Microsoft 365 / Outlook mail. With a query, returns matching messages; "
		"without one, returns the most recent. Reports sender, subject, and a preview. Read-only."
	),
	**_READ_ONLY,
)
def m365_mail_search(query: str = "", max_results: int = 10) -> str:
	token = _access_token()
	top = str(max(1, min(max_results, 25)))
	if query.strip():
		# $search can't combine with $orderby on messages.
		params = {"$search": f'"{query}"', "$top": top}
	else:
		params = {"$top": top, "$orderby": "receivedDateTime desc"}
	params["$select"] = "subject,from,receivedDateTime,bodyPreview"

	data = _graph_get("/me/messages", params, token)
	messages = data.get("value", [])
	if not messages:
		return f"No Outlook messages{f' matching {query!r}' if query else ''}."
	rows = []
	for m in messages:
		sender = (m.get("from", {}).get("emailAddress", {}) or {}).get("address", "?")
		subject = m.get("subject") or "(no subject)"
		when = m.get("receivedDateTime", "")
		preview = (m.get("bodyPreview") or "").strip()
		rows.append(f"From: {sender}  ({when})\nSubject: {subject}\n{preview}\n")
	return "Outlook results:\n\n" + "\n".join(rows)


if __name__ == "__main__":
	mcp.run()
