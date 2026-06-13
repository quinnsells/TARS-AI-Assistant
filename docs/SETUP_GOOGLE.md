# Google setup (Gmail + Calendar, read-only)

One-time setup so TARS can read your Gmail and Google Calendar. ~10 minutes. You do steps 1–6 in
the browser; TARS handles the rest.

## 1. Create / pick a Google Cloud project
- Go to https://console.cloud.google.com/ → top bar project picker → **New Project** (any name).

## 2. Enable the APIs
- APIs & Services → **Library** → search and **Enable** both:
  - **Gmail API**
  - **Google Calendar API**

## 3. Configure the OAuth consent screen
- APIs & Services → **OAuth consent screen**.
- User type **External** (unless this is a Workspace org and you want Internal) → Create.
- Fill app name + your email where required; you can skip optional fields.
- **Scopes:** you can leave this empty here (we request scopes at sign-in).
- **Test users:** add your own Google address (`tg@dsbgstl.com`). While the app is in "Testing",
  only listed test users can authorize — that's fine for personal use, no verification needed.

## 4. Create an OAuth client (Desktop app)
- APIs & Services → **Credentials** → **Create Credentials** → **OAuth client ID**.
- Application type: **Desktop app** → Create.
- Click **Download JSON**.

## 5. Drop the client file where TARS expects it
```
mkdir -p ~/.config/tars
mv ~/Downloads/client_secret_*.json ~/.config/tars/google_credentials.json
```
(Or set `GOOGLE_CREDENTIALS` in `.env` to wherever you put it.)

## 6. Authorize (opens a browser once)
```
.venv/bin/python scripts/auth_google.py
```
Sign in, approve read-only Gmail + Calendar. A token is written to
`~/.config/tars/google_token.json` and refreshed automatically afterward — no more prompts.

## 7. Turn it on
Add `google` to the server list in `.env`:
```
TARS_MCP_SERVERS=apple,google
```
Restart the core. You now have `gmail_search` and `gcal_events`.

### Scopes used
`gmail.readonly`, `calendar.readonly` — read-only. Sending mail / creating events is a later
milestone and would add `gmail.send` / `calendar.events` behind the confirm gate.
