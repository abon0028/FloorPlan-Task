# Deploying to PythonAnywhere

This makes the app reachable from anywhere (not just your laptop), with real
accounts so multiple students and staff can use it. PythonAnywhere's free
tier is used because, unlike most free hosts, its filesystem is **persistent**
— `bookings.db` survives restarts instead of getting wiped.

This is a one-time setup you do yourself (it needs your own PythonAnywhere
account and login) — the steps below are everything to copy-paste once you
have an account.

## 1. Create a free account

Go to [pythonanywhere.com](https://www.pythonanywhere.com) and sign up for
the **Beginner** (free) plan. No credit card needed.

## 2. Open a Bash console and get the code

From your PythonAnywhere dashboard: **Consoles** tab → **Bash**.

```bash
git clone https://github.com/abon0028/FloorPlan-Task.git
cd FloorPlan-Task
python3.10 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

(This installs PaddleOCR too, which you don't need just to run the booking
app — only `Flask` actually matters for serving it. If `pip install` is slow
or hits the free tier's disk-space limit, install just what `server.py`
needs instead: `pip install Flask`.)

## 3. Create the web app

**Web** tab → **Add a new web app** → pick **Manual configuration** (not the
Flask wizard) → **Python 3.10**.

- **Source code / Working directory**: `/home/yourusername/FloorPlan-Task`
- **Virtualenv**: `/home/yourusername/FloorPlan-Task/venv`

## 4. Point the WSGI file at `server.py`

Still on the **Web** tab, click the WSGI configuration file link (something
like `/var/www/yourusername_pythonanywhere_com_wsgi.py`). Delete its contents
and replace with:

```python
import sys

path = '/home/yourusername/FloorPlan-Task'
if path not in sys.path:
    sys.path.insert(0, path)

from server import app as application
```

(Replace `yourusername` with your actual PythonAnywhere username, in both
this file and step 3.)

## 5. Set a persistent session secret

Still on the **Web** tab, under **Environment variables**, add:

- `SECRET_KEY` — any long random string (e.g. generate one locally with
  `python -c "import secrets; print(secrets.token_hex(32))"` and paste the
  result). This keeps everyone logged in across server restarts. If you skip
  this, `server.py` generates and persists its own key in a local file
  instead — also fine, just slightly less standard practice.

## 6. Set up email for password resets and booking confirmations (optional, but recommended)

Without this, those emails still "work" for testing — the server just prints
them to its log output (visible from the log links on the **Web** tab)
instead of actually sending them, which isn't something you want real users
to have to ask you for.

**Important:** PythonAnywhere's free tier blocks outbound network
connections except HTTP(S) to a whitelist of sites, plus one firewall
exception for Gmail's SMTP servers specifically. That Gmail exception is
pinned to Gmail's IP addresses rather than its hostname, so it can silently
break (`[Errno 101] Network is unreachable` in the error log) whenever
Google rotates those IPs, until PythonAnywhere's staff update their
whitelist. Raw SMTP to anything else (Outlook/Office365, Yahoo, a custom
domain's mail server, etc.) is blocked outright on the free tier, full stop.

### Recommended: Resend (HTTPS API, not SMTP)

Because this goes over HTTPS instead of a raw socket, it isn't affected by
either restriction above. Resend is the easiest of the HTTPS options to get
working — signup doesn't require phone verification, unlike SendGrid below.

1. Sign up free at [resend.com](https://resend.com) (email + password, or
   GitHub/Google login).
2. Under **API Keys**, create a key (Full Access is fine).
3. Add these **Environment variables** on the **Web** tab:
   - `RESEND_API_KEY` — the key from step 2.
   - `SMTP_FROM` — `onboarding@resend.dev` (Resend's pre-verified test
     sender — use this literal address, not a placeholder).

**Important limitation:** without verifying your own domain in Resend (which
requires owning a domain and adding DNS records — not realistic for a quick
deploy), emails can only be delivered **to the email address you signed up
to Resend with**. Any other recipient gets a `403 Forbidden`. This is fine
for demoing the feature end-to-end, but real multi-user email delivery needs
a verified domain.

### Alternative: SendGrid (HTTPS API, more setup friction)

Works the same way, but signup/login can require phone-based MFA, and
sending requires a separately-verified "single sender" identity on top of
the API key — more steps than Resend for the same result.

1. Sign up free at [sendgrid.com](https://sendgrid.com).
2. Under **Settings → Sender Authentication**, verify a "single sender" —
   an email address you actually control; SendGrid will email *that*
   address a confirmation link.
3. Under **Settings → API Keys**, create a key (Full Access, or at least
   Mail Send).
4. Add these **Environment variables** on the **Web** tab:
   - `SENDGRID_API_KEY` — the key from step 3.
   - `SMTP_FROM` — the address you verified in step 2.

(`server.py` checks `RESEND_API_KEY` first, then `SENDGRID_API_KEY` — only
set one of the two.)

### If you can't find "Environment variables" on the Web tab

Some PythonAnywhere account/UI versions don't show that section. As a
fallback, set the variables directly in the WSGI configuration file instead
(same file from step 4 above), before the `from server import app` line:

```python
import os

os.environ['RESEND_API_KEY'] = 'your-resend-api-key'
os.environ['SMTP_FROM'] = 'onboarding@resend.dev'
```

Saving this file triggers an automatic reload, same as clicking **Reload**.

### Alternative: raw SMTP (Gmail only works reliably on a paid plan)

If you'd rather use SMTP directly — e.g. you've upgraded to a paid
PythonAnywhere plan, which removes the network restriction entirely — add
these instead (leave `RESEND_API_KEY` and `SENDGRID_API_KEY` both unset,
since either one takes priority over SMTP if set):

- `SMTP_HOST` — `smtp.gmail.com`, using a Gmail account with an
  [App Password](https://myaccount.google.com/apppasswords) (requires
  2-Step Verification turned on first — a regular Gmail password won't
  work here). Any other SMTP provider works the same way on a paid plan —
  just use its host/port instead.
- `SMTP_PORT` — `587`
- `SMTP_USER` — the Gmail address sending the emails
- `SMTP_PASSWORD` — the 16-character App Password (not your regular Gmail
  password)
- `SMTP_FROM` — optional, defaults to `SMTP_USER` if not set

## 6b. Set the admin account

Still on the same **Environment variables** section, add:

- `ADMIN_EMAIL` — the email of the account (sign up for it first, same as any
  other account) that should be allowed to see `/qr-codes` — one printable
  QR code per floor (for a table on that floor) plus who's booked each
  room. This page is **not** for students; without `ADMIN_EMAIL` set,
  nobody can reach it at all, even logged in.

## 7. Reload

Click the big green **Reload** button at the top of the **Web** tab. Your
app is now live at `https://yourusername.pythonanywhere.com`, with HTTPS
included automatically.

## Notes

- The deployed `bookings.db` starts **empty** — it's a separate database
  from the one on your own laptop (your local testing data stays local,
  nothing is migrated).
- Free tier gives you `yourusername.pythonanywhere.com`, not a custom domain.
  A custom domain needs a paid plan.
- After pulling new code changes (`git pull` in the Bash console), click
  **Reload** on the **Web** tab again to pick them up — PythonAnywhere
  doesn't auto-restart on file changes.
- If something goes wrong, the **Web** tab has an **Error log** link —
  that's the first place to check.
