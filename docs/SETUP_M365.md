# Microsoft 365 setup (Outlook mail, read-only)

One-time setup so TARS can read your Outlook / Microsoft 365 mail via Microsoft Graph. You do
steps 1–4 in the browser; TARS handles the rest.

## 1. Register an app
- Go to https://entra.microsoft.com/ (or portal.azure.com → **Microsoft Entra ID**).
- **App registrations** → **New registration**.
- Name: `TARS`.
- **Supported account types:** *Accounts in any organizational directory and personal Microsoft
  accounts* (this is the "both" option — works for work/school **and** personal outlook.com).
- **Redirect URI:** platform **Mobile and desktop applications** → add
  `http://localhost` (the MSAL interactive flow needs a loopback redirect).
- Register.

## 2. Allow the public-client / loopback flow
- The app → **Authentication** → under **Advanced settings**, set
  **Allow public client flows** → **Yes** → Save.

## 3. Add the Graph permission
- The app → **API permissions** → **Add a permission** → **Microsoft Graph** →
  **Delegated permissions** → search **Mail.Read** → add.
- For a **personal** account no admin consent is needed. For a **work/school** tenant, if your org
  requires it, click **Grant admin consent** (or ask an admin). `Mail.Read` (delegated) is usually
  low-friction.

## 4. Copy the client id into `.env`
- The app → **Overview** → copy **Application (client) ID**.
```
M365_CLIENT_ID=<paste-the-application-client-id>
M365_TENANT=common        # leave as 'common' to support both work and personal accounts
```

## 5. Sign in (opens a browser once)
```
.venv/bin/python scripts/auth_m365.py
```
Sign in and consent to read your mail. The token cache is written to
`~/.config/tars/m365_token.json` and refreshed silently afterward.

## 6. Turn it on
Add `m365` to the server list in `.env`:
```
TARS_MCP_SERVERS=apple,google,m365
```
Restart the core. You now have `m365_mail_search`.

### Scope used
`Mail.Read` (delegated) — read-only. Sending mail is a later milestone and would add `Mail.Send`
behind the confirm gate.
