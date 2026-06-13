"""One-time Google OAuth: authorize Gmail + Calendar (read-only) in a browser.

Prereq: a Google Cloud OAuth client of type "Desktop app", downloaded as JSON to
~/.config/tars/google_credentials.json (or set GOOGLE_CREDENTIALS). See docs/SETUP_GOOGLE.md.

    python scripts/auth_google.py

Opens a browser, you consent, and a token is written to ~/.config/tars/google_token.json.
The MCP server loads and refreshes that token afterward — no further browser prompts.
"""

from __future__ import annotations

from tars.mcp.google_server import SCOPES, credentials_path, token_path


def main() -> None:
	from google_auth_oauthlib.flow import InstalledAppFlow

	creds_file = credentials_path()
	if not creds_file.exists():
		raise SystemExit(
			f"Missing OAuth client at {creds_file}.\n"
			"Create a 'Desktop app' OAuth client in Google Cloud Console and save it there.\n"
			"See docs/SETUP_GOOGLE.md."
		)
	flow = InstalledAppFlow.from_client_secrets_file(str(creds_file), SCOPES)
	creds = flow.run_local_server(port=0)
	tp = token_path()
	tp.write_text(creds.to_json())
	print(f"Authorized ✅  token saved to {tp}")


if __name__ == "__main__":
	main()
