"""One-time Microsoft 365 sign-in: authorize Outlook mail (read-only) via Microsoft Graph.

Prereq: an Azure app registration (public client) with delegated Graph permission Mail.Read,
and its client id in M365_CLIENT_ID. See docs/SETUP_M365.md.

    python scripts/auth_m365.py

Opens a browser to sign in; the token cache is written to ~/.config/tars/m365_token.json and
the MCP server refreshes it silently afterward.
"""

from __future__ import annotations

from tars.mcp.m365_server import SCOPES, build_app, load_cache, save_cache


def main() -> None:
	cache = load_cache()
	app = build_app(cache)
	result = app.acquire_token_interactive(SCOPES)
	save_cache(cache)
	if "access_token" in result:
		account = (result.get("id_token_claims") or {}).get("preferred_username", "your account")
		print(f"Signed in ✅  as {account}; token cached.")
	else:
		raise SystemExit(f"Sign-in failed: {result.get('error_description', result)}")


if __name__ == "__main__":
	main()
