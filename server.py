"""
server.py

Backend for the campus booking app: a Flask server with a SQLite database.
Serves app.html, overview.html, login.html and signup.html, plus a small
JSON API they talk to. Supports real accounts (email + password) so multiple
students and staff can use the same deployment, each only able to view full
details of / cancel their own bookings.

Run locally:
    venv\\Scripts\\python.exe server.py
Then open http://localhost:5000 in your browser.

For running this on a real host (e.g. PythonAnywhere) so it's reachable from
anywhere, see DEPLOY.md.

Data lives in bookings.db (SQLite, a plain file next to this script) --
delete that file to reset everything, including accounts.
"""

import io
import json
import os
import re
import secrets
import smtplib
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from functools import wraps
from html import escape as html_escape
from zoneinfo import ZoneInfo

import qrcode
import requests
from flask import Flask, g, jsonify, redirect, request, send_file, send_from_directory, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, "bookings.db")
SECRET_KEY_PATH = os.path.join(APP_DIR, ".secret_key")
ENV_FILE_PATH = os.path.join(APP_DIR, ".env")
FLOORS_JSON_PATH = os.path.join(APP_DIR, "output", "floors.json")

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
MIN_PASSWORD_LENGTH = 8
RESET_TOKEN_LIFETIME = timedelta(hours=1)
ADVANCE_BOOKING_DAYS = 14
# How long after a booking's start time its QR check-in stays open, and (no
# relation to _release_expired_bookings, which always keys off start time)
# how long before it opens -- so someone already at the room can check in up
# to CHECK_IN_EARLY_WINDOW early. Scanning any earlier, or more than
# CHECK_IN_WINDOW after start, is rejected -- see checkin_submit() below.
# Missing the late boundary auto-releases the room -- see
# _release_expired_bookings(), which is unaffected by the early boundary.
CHECK_IN_WINDOW = timedelta(minutes=15)
CHECK_IN_EARLY_WINDOW = timedelta(minutes=15)
# Bookings store wall-clock date/start_time/end_time strings in the campus's
# own timezone (e.g. "11:30" means 11:30am on campus), not UTC. Anything that
# compares "now" against those fields -- the check-in window, releasing a
# no-show's room, deciding what "today" is -- must use this same zone, or the
# comparison silently drifts by however many hours the server's own clock
# (UTC on PythonAnywhere) is offset from campus local time.
LOCAL_TZ = ZoneInfo("Australia/Melbourne")


def _load_local_env_file():
    """Loads KEY=VALUE lines from a local .env file (gitignored -- see
    .env.example) into os.environ, for local SMTP testing without having to
    re-type environment variables every time the server starts. Only fills
    in values that aren't already set, so real environment variables (e.g.
    PythonAnywhere's own dashboard-set ones in production) always win."""
    if not os.path.exists(ENV_FILE_PATH):
        return
    with open(ENV_FILE_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


_load_local_env_file()

app = Flask(__name__)


def _get_or_create_secret_key():
    """Prefer a SECRET_KEY env var (set this in PythonAnywhere's dashboard).
    Falls back to a key persisted in a local, gitignored file, so sessions
    survive a restart even without one -- works out of the box locally."""
    env_key = os.environ.get("SECRET_KEY")
    if env_key:
        return env_key
    if os.path.exists(SECRET_KEY_PATH):
        with open(SECRET_KEY_PATH, "r", encoding="utf-8") as f:
            return f.read().strip()
    key = secrets.token_hex(32)
    with open(SECRET_KEY_PATH, "w", encoding="utf-8") as f:
        f.write(key)
    return key


app.secret_key = _get_or_create_secret_key()


def send_email(to_address, subject, body):
    """Sends a plain-text email, preferring (in order):

    1. Resend's HTTPS API (RESEND_API_KEY + SMTP_FROM env vars).
    2. SendGrid's HTTPS API (SENDGRID_API_KEY + SMTP_FROM env vars).
       Either HTTPS API is the recommendation, since PythonAnywhere's free
       tier blocks outbound SMTP to everything except Gmail's servers, and
       even that exception can break with "Network is unreachable" (or an
       unexpectedly closed connection) if Google rotates the IPs
       PythonAnywhere's firewall whitelist is pinned to. An HTTPS API isn't
       affected by either restriction.
    3. Raw SMTP (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM)
       -- for a paid PythonAnywhere plan (unrestricted outbound network)
       or running elsewhere.
    4. With none configured (e.g. running locally with nothing set up),
       prints the email to the console instead, so the reset/booking
       flows stay fully testable without real email credentials.

    See DEPLOY.md for setting any of this up."""
    resend_key = os.environ.get("RESEND_API_KEY")
    if resend_key:
        from_address = os.environ.get("SMTP_FROM")
        if not from_address:
            raise RuntimeError("SMTP_FROM must be set (to a Resend-verified sender) when RESEND_API_KEY is set")
        resp = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {resend_key}"},
            json={
                "from": from_address,
                "to": [to_address],
                "subject": subject,
                "text": body,
            },
            timeout=10,
        )
        resp.raise_for_status()
        return

    sendgrid_key = os.environ.get("SENDGRID_API_KEY")
    if sendgrid_key:
        from_address = os.environ.get("SMTP_FROM")
        if not from_address:
            raise RuntimeError("SMTP_FROM must be set (to a SendGrid-verified sender) when SENDGRID_API_KEY is set")
        resp = requests.post(
            "https://api.sendgrid.com/v3/mail/send",
            headers={"Authorization": f"Bearer {sendgrid_key}"},
            json={
                "personalizations": [{"to": [{"email": to_address}]}],
                "from": {"email": from_address},
                "subject": subject,
                "content": [{"type": "text/plain", "value": body}],
            },
            timeout=10,
        )
        resp.raise_for_status()
        return

    host = os.environ.get("SMTP_HOST")
    if not host:
        print("=" * 60, flush=True)
        print("[dev] No SENDGRID_API_KEY or SMTP_HOST configured -- printing email instead of sending it.", flush=True)
        print(f"To: {to_address}\nSubject: {subject}\n\n{body}", flush=True)
        print("=" * 60, flush=True)
        return
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASSWORD")
    from_address = os.environ.get("SMTP_FROM", user)

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_address
    msg["To"] = to_address
    msg.set_content(body)

    with smtplib.SMTP(host, port) as smtp:
        smtp.starttls()
        if user and password:
            smtp.login(user, password)
        smtp.send_message(msg)


def _escape_ics_text(text):
    """Escapes special characters for an iCalendar text value (RFC 5545)."""
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _format_ics_datetime(date_str, time_str):
    """Combines a 'YYYY-MM-DD' date and 'HH:MM' time into an iCalendar
    floating local date-time (no timezone) -- simplest option since every
    user of this app is on the same campus, same timezone."""
    dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    return dt.strftime("%Y%m%dT%H%M%S")


def _fold_ics_line(line):
    """Folds a content line longer than 75 octets per RFC 5545 -- continuation
    lines start with a space. Most calendar apps tolerate long lines anyway,
    but this keeps strict clients (e.g. Outlook) happy too."""
    if len(line) <= 75:
        return line
    chunks = [line[:75]]
    rest = line[75:]
    while rest:
        chunks.append(" " + rest[:74])
        rest = rest[74:]
    return "\r\n".join(chunks)


def _load_bookable_rooms():
    """Every bookable room/desk across every floor, from the same
    output/floors.json the hot-desking map is built from (see
    find_rooms_floor.py) -- used to list rooms for the printable QR-code
    page. Room names are already globally unique across floors (e.g.
    "G-D01" vs "1-D01"), so this is a flat list, no per-floor grouping."""
    with open(FLOORS_JSON_PATH, encoding="utf-8") as f:
        data = json.load(f)
    rooms = [
        {"name": item["name"], "floor": floor["label"], "floor_id": floor["floor_id"], "kind": item["kind"]}
        for floor in data["floors"]
        for item in floor["items"]
        if item["bookable"]
    ]
    # Sort by the floor's actual numeric id, not its label -- "LEVEL 10"
    # sorts before "LEVEL 2" as a string, which is wrong.
    rooms.sort(key=lambda r: (r["floor_id"], r["kind"], r["name"]))
    return rooms


def _release_expired_bookings(db):
    """Auto-releases today's bookings whose 15-minute check-in window has
    passed without a check-in -- the room becomes bookable again. There's
    no background scheduler on this hosting setup, so this runs lazily:
    called from every route that reads or creates bookings, it deletes
    anything stale before that route does its own work, which is enough to
    make "missed check-in frees the room" true in practice without a cron
    job. Only ever touches today's date -- a future booking's start time
    can't be in the past, so it's never a candidate here regardless of
    which rows a given call happens to scan."""
    now = datetime.now(LOCAL_TZ)
    today_str = now.strftime("%Y-%m-%d")
    cutoff = (now - CHECK_IN_WINDOW).strftime("%H:%M")
    db.execute(
        "DELETE FROM bookings WHERE date = ? AND checked_in_at IS NULL AND start_time < ?",
        (today_str, cutoff),
    )
    db.commit()


def _generate_checkin_code():
    return str(secrets.randbelow(900000) + 100000)


def _upcoming_bookings_by_room(db):
    """Every upcoming (today or later) booking, one entry per group_id,
    grouped by room_name -- powers the admin QR/tracking page so the admin
    can see who booked what without needing each student's own 'My
    Bookings' view."""
    today_str = datetime.now(LOCAL_TZ).strftime("%Y-%m-%d")
    rows = db.execute(
        "SELECT * FROM bookings WHERE date >= ? ORDER BY date ASC, start_time ASC",
        (today_str,),
    ).fetchall()
    grouped = {}
    for row in rows:
        gid = row["group_id"]
        if gid not in grouped:
            grouped[gid] = {
                "room": row["room_name"],
                "date": row["date"],
                "startTime": row["start_time"],
                "endTime": row["end_time"],
                "name": row["name"],
                "email": row["email"],
                "checkedInAt": row["checked_in_at"],
            }
    by_room = {}
    for b in grouped.values():
        by_room.setdefault(b["room"], []).append(b)
    return by_room


def _find_checkin_booking(db, room_name, email):
    """Finds today's booking for `room_name` made under `email` (case-
    insensitive) that check-in applies to right now. No session/login
    involved -- this is the whole point of the in-person flow: whoever is
    physically at the room's QR proves it by typing the email + code from
    the booking confirmation, not by being logged in on that device.
    Returns (row, error_message, status_code) -- row is None if
    error_message is set."""
    now = datetime.now(LOCAL_TZ)
    today_str = now.strftime("%Y-%m-%d")
    rows = db.execute(
        """SELECT * FROM bookings
           WHERE room_name = ? AND date = ? AND lower(email) = ? AND checked_in_at IS NULL
           ORDER BY start_time ASC""",
        (room_name, today_str, email.lower()),
    ).fetchall()
    if not rows:
        return None, "No booking found for that email, for this room, today.", 404

    candidates = []
    for row in rows:
        start_dt = datetime.strptime(row["date"] + " " + row["start_time"], "%Y-%m-%d %H:%M").replace(tzinfo=LOCAL_TZ)
        candidates.append((row, start_dt - CHECK_IN_EARLY_WINDOW, start_dt + CHECK_IN_WINDOW))

    for row, window_start, window_end in candidates:
        if window_start <= now <= window_end:
            return row, None, 200

    future = [c for c in candidates if c[1] > now]
    if future:
        row, window_start, _ = min(future, key=lambda c: c[1])
        return None, "Too early -- check-in opens at " + window_start.strftime("%H:%M") + ".", 400
    # Anything past its window would already have been deleted by
    # _release_expired_bookings, called right before this -- but just in
    # case of a race, report it rather than crash.
    return None, "The check-in window has closed.", 400


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id TEXT NOT NULL,
            user_id INTEGER NOT NULL,
            room_name TEXT NOT NULL,
            date TEXT NOT NULL,
            slot TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            name TEXT NOT NULL,
            mobile TEXT NOT NULL,
            student_id TEXT NOT NULL,
            email TEXT NOT NULL,
            meeting TEXT NOT NULL,
            booked_at TEXT NOT NULL,
            UNIQUE(room_name, date, slot)
        )
        """
    )
    # Migration for databases created before the password-reset feature --
    # CREATE TABLE IF NOT EXISTS above won't add columns to an existing table.
    existing_cols = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
    if "reset_token" not in existing_cols:
        db.execute("ALTER TABLE users ADD COLUMN reset_token TEXT")
    if "reset_token_expires" not in existing_cols:
        db.execute("ALTER TABLE users ADD COLUMN reset_token_expires TEXT")
    # Migration for the QR check-in feature.
    existing_booking_cols = {row["name"] for row in db.execute("PRAGMA table_info(bookings)")}
    if "checked_in_at" not in existing_booking_cols:
        db.execute("ALTER TABLE bookings ADD COLUMN checked_in_at TEXT")
    if "checkin_code" not in existing_booking_cols:
        db.execute("ALTER TABLE bookings ADD COLUMN checkin_code TEXT")
    db.commit()
    db.close()


# Runs at import time (not just "python server.py" directly) so the tables
# exist whether PythonAnywhere imports this module via WSGI or it's run
# locally in the usual way.
init_db()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "login required"}), 401
            return redirect(url_for("login_page"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    """Restricts a route to the single admin account (ADMIN_EMAIL env var --
    see DEPLOY.md), for pages meant for tracking bookings rather than for
    students/staff to browse. Must be used after @login_required so
    session["email"] is already populated."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        if not admin_email or session.get("email", "").lower() != admin_email:
            if request.path.startswith("/api/"):
                return jsonify({"error": "admin only"}), 403
            return "Admin only.", 403
        return view(*args, **kwargs)
    return wrapped


@app.route("/")
@login_required
def index():
    return send_from_directory(APP_DIR, "app.html")


@app.route("/floorplan.png")
def floorplan_image():
    return send_from_directory(APP_DIR, "floorplan.png")


@app.route("/floorplans/<path:filename>")
@login_required
def floor_image(filename):
    return send_from_directory(os.path.join(APP_DIR, "floorplans"), filename)


@app.route("/overview")
@login_required
def overview_page():
    return send_from_directory(APP_DIR, "overview.html")


@app.route("/signup", methods=["GET"])
def signup_page():
    return send_from_directory(APP_DIR, "signup.html")


@app.route("/login", methods=["GET"])
def login_page():
    return send_from_directory(APP_DIR, "login.html")


@app.route("/forgot-password", methods=["GET"])
def forgot_password_page():
    return send_from_directory(APP_DIR, "forgot_password.html")


@app.route("/reset-password", methods=["GET"])
def reset_password_page():
    return send_from_directory(APP_DIR, "reset_password.html")


@app.route("/api/signup", methods=["POST"])
def signup_submit():
    data = request.get_json(force=True, silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not EMAIL_RE.match(email):
        return jsonify({"error": "Please enter a valid email address."}), 400
    if len(password) < MIN_PASSWORD_LENGTH:
        return jsonify({"error": f"Password must be at least {MIN_PASSWORD_LENGTH} characters."}), 400

    db = get_db()
    existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if existing:
        return jsonify({"error": "An account with that email already exists."}), 409

    password_hash = generate_password_hash(password)
    created_at = datetime.now(timezone.utc).isoformat()
    cur = db.execute(
        "INSERT INTO users (email, password_hash, created_at) VALUES (?, ?, ?)",
        (email, password_hash, created_at),
    )
    db.commit()
    session["user_id"] = cur.lastrowid
    session["email"] = email
    return jsonify({"ok": True})


@app.route("/api/login", methods=["POST"])
def login_submit():
    data = request.get_json(force=True, silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    db = get_db()
    user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Incorrect email or password."}), 401

    session["user_id"] = user["id"]
    session["email"] = user["email"]
    return jsonify({"ok": True})


@app.route("/api/forgot-password", methods=["POST"])
def forgot_password_submit():
    data = request.get_json(force=True, silent=True) or {}
    email = (data.get("email") or "").strip().lower()

    # Always return the same message whether or not the email is registered
    # -- otherwise this endpoint would let anyone check who has an account.
    generic_response = jsonify({"ok": True, "message": "If an account exists for that email, a reset link has been sent."})

    if not EMAIL_RE.match(email):
        return generic_response

    db = get_db()
    user = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if not user:
        return generic_response

    token = secrets.token_urlsafe(32)
    expires_at = (datetime.now(timezone.utc) + RESET_TOKEN_LIFETIME).isoformat()
    db.execute(
        "UPDATE users SET reset_token = ?, reset_token_expires = ? WHERE id = ?",
        (token, expires_at, user["id"]),
    )
    db.commit()

    reset_link = request.host_url.rstrip("/") + "/reset-password?token=" + token
    try:
        send_email(
            email,
            "Reset your campus booking password",
            "Someone (hopefully you) asked to reset the password for this account.\n\n"
            f"Reset it here (expires in 1 hour): {reset_link}\n\n"
            "If you didn't request this, you can ignore this email.",
        )
    except Exception as e:
        # A misconfigured SMTP password/host shouldn't surface as a raw 500 --
        # log it (visible in the server's error log) and still return the
        # same generic response, since the reset token was saved regardless.
        print(f"[send_email failed] {e}", flush=True)
    return generic_response


@app.route("/api/reset-password", methods=["POST"])
def reset_password_submit():
    data = request.get_json(force=True, silent=True) or {}
    token = data.get("token") or ""
    password = data.get("password") or ""

    if len(password) < MIN_PASSWORD_LENGTH:
        return jsonify({"error": f"Password must be at least {MIN_PASSWORD_LENGTH} characters."}), 400

    db = get_db()
    user = db.execute("SELECT * FROM users WHERE reset_token = ?", (token,)).fetchone()
    if not user or not user["reset_token_expires"]:
        return jsonify({"error": "That reset link is invalid. Request a new one."}), 400

    expires_at = datetime.fromisoformat(user["reset_token_expires"])
    if datetime.now(timezone.utc) > expires_at:
        return jsonify({"error": "That reset link has expired. Request a new one."}), 400

    password_hash = generate_password_hash(password)
    db.execute(
        "UPDATE users SET password_hash = ?, reset_token = NULL, reset_token_expires = NULL WHERE id = ?",
        (password_hash, user["id"]),
    )
    db.commit()
    return jsonify({"ok": True})


@app.route("/change-password", methods=["GET"])
@login_required
def change_password_page():
    return send_from_directory(APP_DIR, "change_password.html")


@app.route("/api/change-password", methods=["POST"])
@login_required
def change_password_submit():
    data = request.get_json(force=True, silent=True) or {}
    current_password = data.get("current_password") or ""
    new_password = data.get("new_password") or ""

    if len(new_password) < MIN_PASSWORD_LENGTH:
        return jsonify({"error": f"New password must be at least {MIN_PASSWORD_LENGTH} characters."}), 400

    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    if not user or not check_password_hash(user["password_hash"], current_password):
        return jsonify({"error": "Current password is incorrect."}), 401

    password_hash = generate_password_hash(new_password)
    db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (password_hash, user["id"]))
    db.commit()
    return jsonify({"ok": True})


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login_page"))


@app.route("/api/me")
def api_me():
    if not session.get("user_id"):
        return jsonify({"error": "login required"}), 401
    return jsonify({"email": session["email"]})


@app.route("/api/server-time")
def api_server_time():
    # The client greys out "already started today" slots as a best-effort
    # hint using its own device clock, but booking itself is validated
    # against LOCAL_TZ. A device clock/timezone that doesn't match campus
    # local time would otherwise show a slot as bookable right up until the
    # server rejects it, so the client syncs against this instead of trusting
    # its own clock.
    now = datetime.now(LOCAL_TZ)
    return jsonify({"date": now.strftime("%Y-%m-%d"), "time": now.strftime("%H:%M")})


@app.route("/api/bookings/all")
@login_required
def list_all_bookings():
    """Every booking, one entry per group_id (a multi-slot booking shares
    one group_id across several rows) -- powers the overview page's stats
    (room + date only, for everyone) and "My Bookings" list (full details,
    only for the logged-in user's own). Personal fields (name/mobile/ID/
    email/meeting) are only ever sent for the caller's own bookings -- never
    sent to the client at all for anyone else's, not just hidden by the
    page's own display logic."""
    db = get_db()
    _release_expired_bookings(db)
    rows = db.execute(
        "SELECT * FROM bookings ORDER BY date ASC, start_time ASC"
    ).fetchall()
    grouped = {}
    for row in rows:
        gid = row["group_id"]
        mine = row["user_id"] == session["user_id"]
        if gid not in grouped:
            entry = {
                "group_id": gid,
                "room": row["room_name"],
                "date": row["date"],
                "startTime": row["start_time"],
                "endTime": row["end_time"],
                "slotCount": 0,
                "mine": mine,
            }
            if mine:
                entry.update({
                    "name": row["name"],
                    "mobile": row["mobile"],
                    "id": row["student_id"],
                    "email": row["email"],
                    "meeting": row["meeting"],
                    "bookedAt": row["booked_at"],
                    "checkedInAt": row["checked_in_at"],
                })
            grouped[gid] = entry
        grouped[gid]["slotCount"] += 1
    bookings = sorted(grouped.values(), key=lambda b: (b["date"], b["startTime"]))
    return jsonify(bookings)


@app.route("/api/bookings")
@login_required
def list_bookings():
    """All bookings for one date, across every room -- the client fetches
    this once per date shown and renders every room's status from it.
    Personal fields are only sent for the caller's own bookings -- for
    anyone else's, the client only learns that the slot is taken."""
    date = request.args.get("date")
    if not date:
        return jsonify({"error": "date query param required"}), 400
    db = get_db()
    _release_expired_bookings(db)
    rows = db.execute("SELECT * FROM bookings WHERE date = ?", (date,)).fetchall()
    bookings = {}
    for row in rows:
        key = row["room_name"] + "|" + row["slot"]
        mine = row["user_id"] == session["user_id"]
        if mine:
            bookings[key] = {
                "group_id": row["group_id"],
                "name": row["name"],
                "mobile": row["mobile"],
                "id": row["student_id"],
                "email": row["email"],
                "meeting": row["meeting"],
                "startTime": row["start_time"],
                "endTime": row["end_time"],
                "bookedAt": row["booked_at"],
                "checkedInAt": row["checked_in_at"],
                "mine": True,
            }
        else:
            bookings[key] = {"mine": False}
    return jsonify(bookings)


@app.route("/api/bookings", methods=["POST"])
@login_required
def create_booking():
    data = request.get_json(force=True, silent=True) or {}
    required = ["room", "date", "startTime", "endTime", "slots", "name", "mobile", "id", "meeting"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": "missing field(s): " + ", ".join(missing)}), 400
    if not isinstance(data["slots"], list) or not data["slots"]:
        return jsonify({"error": "slots must be a non-empty list"}), 400

    try:
        booking_date = datetime.strptime(data["date"], "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"error": "date must be in YYYY-MM-DD format"}), 400
    today = datetime.now(LOCAL_TZ).date()
    if booking_date < today:
        return jsonify({"error": "cannot book a past date"}), 400
    if booking_date > today + timedelta(days=ADVANCE_BOOKING_DAYS):
        return jsonify({"error": f"bookings can only be made up to {ADVANCE_BOOKING_DAYS} days in advance"}), 400
    if booking_date == today:
        # Otherwise this would "succeed" and then vanish moments later --
        # _release_expired_bookings deletes anything whose check-in window
        # has already closed, which a slot already in the past today always
        # has.
        try:
            slot_start_time = datetime.strptime(data["startTime"], "%H:%M").time()
        except (ValueError, TypeError):
            return jsonify({"error": "startTime must be in HH:MM format"}), 400
        if slot_start_time <= datetime.now(LOCAL_TZ).time():
            return jsonify({"error": "cannot book a time slot that has already started today"}), 400

    db = get_db()
    _release_expired_bookings(db)
    placeholders = ",".join("?" * len(data["slots"]))
    existing = db.execute(
        f"SELECT slot FROM bookings WHERE room_name = ? AND date = ? AND slot IN ({placeholders})",
        [data["room"], data["date"], *data["slots"]],
    ).fetchall()
    if existing:
        return jsonify({"error": "one or more slots already booked", "slots": [r["slot"] for r in existing]}), 409

    group_id = str(uuid.uuid4())
    checkin_code = _generate_checkin_code()
    booked_at = datetime.now(timezone.utc).isoformat()
    for slot in data["slots"]:
        db.execute(
            """INSERT INTO bookings
               (group_id, user_id, room_name, date, slot, start_time, end_time,
                name, mobile, student_id, email, meeting, booked_at, checkin_code)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                group_id, session["user_id"], data["room"], data["date"], slot,
                data["startTime"], data["endTime"], data["name"], data["mobile"],
                data["id"], session["email"], data["meeting"], booked_at, checkin_code,
            ),
        )
    db.commit()

    try:
        send_email(
            session["email"],
            "Booking confirmed: " + data["room"],
            "Your booking is confirmed.\n\n"
            f"Location: {data['room']}\n"
            f"Date: {data['date']}\n"
            f"Time: {data['startTime']} - {data['endTime']}\n"
            f"Meeting: {data['meeting']}\n\n"
            "CHECK-IN REQUIRED: when you arrive, scan the QR code posted in "
            f"{data['room']} and enter this code to confirm your booking:\n\n"
            f"    {checkin_code}\n\n"
            f"You can do this from {int(CHECK_IN_EARLY_WINDOW.total_seconds() // 60)} minutes "
            f"before the start time above, up to {int(CHECK_IN_WINDOW.total_seconds() // 60)} "
            "minutes after it -- after that, the room will be released for others to book.\n\n"
            "You can view or cancel this booking anytime from the 'View all bookings' page.",
        )
    except Exception as e:
        # Same reasoning as the forgot-password email -- a misconfigured SMTP
        # setup shouldn't block the booking itself, which already succeeded.
        print(f"[send_email failed] {e}", flush=True)

    return jsonify({"group_id": group_id}), 201


@app.route("/api/bookings/<group_id>", methods=["DELETE"])
@login_required
def cancel_booking(group_id):
    db = get_db()
    rows = db.execute("SELECT user_id FROM bookings WHERE group_id = ?", (group_id,)).fetchall()
    if not rows:
        return jsonify({"error": "booking not found"}), 404
    if rows[0]["user_id"] != session["user_id"]:
        return jsonify({"error": "you can only cancel your own bookings"}), 403
    db.execute("DELETE FROM bookings WHERE group_id = ?", (group_id,))
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/bookings/<group_id>/calendar.ics")
@login_required
def booking_calendar(group_id):
    db = get_db()
    rows = db.execute("SELECT * FROM bookings WHERE group_id = ?", (group_id,)).fetchall()
    if not rows:
        return jsonify({"error": "booking not found"}), 404
    if rows[0]["user_id"] != session["user_id"]:
        return jsonify({"error": "you can only download your own bookings"}), 403

    row = rows[0]
    uid = f"{group_id}@{request.host}"
    dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dtstart = _format_ics_datetime(row["date"], row["start_time"])
    dtend = _format_ics_datetime(row["date"], row["end_time"])
    description = f"Booked by {row['name']} -- {row['meeting']}"

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Campus Map//Booking//EN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{dtstamp}",
        f"DTSTART:{dtstart}",
        f"DTEND:{dtend}",
        f"SUMMARY:{_escape_ics_text('Booking: ' + row['room_name'])}",
        f"LOCATION:{_escape_ics_text(row['room_name'])}",
        f"DESCRIPTION:{_escape_ics_text(description)}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    ics_body = "\r\n".join(_fold_ics_line(line) for line in lines) + "\r\n"

    response = app.response_class(ics_body, mimetype="text/calendar")
    response.headers["Content-Disposition"] = f'attachment; filename="booking-{group_id[:8]}.ics"'
    return response


@app.route("/checkin/<room_name>")
def checkin_page(room_name):
    # Deliberately not @login_required -- this is the page meant to be
    # opened by scanning the room's physical QR code, possibly on a device
    # that was never logged in to this app at all. Ownership of the
    # booking is proven by the email + code form on the page instead.
    return send_from_directory(APP_DIR, "checkin.html")


@app.route("/api/checkin", methods=["POST"])
def checkin_submit():
    data = request.get_json(force=True, silent=True) or {}
    room = (data.get("room") or "").strip()
    email = (data.get("email") or "").strip().lower()
    code = (data.get("code") or "").strip()
    if not room:
        return jsonify({"error": "room required"}), 400
    if not email or not EMAIL_RE.match(email):
        return jsonify({"error": "enter the email you booked with"}), 400
    if not code:
        return jsonify({"error": "enter the code from your booking confirmation email"}), 400

    db = get_db()
    _release_expired_bookings(db)
    row, error, status = _find_checkin_booking(db, room, email)
    if error:
        return jsonify({"error": error}), status
    if code != row["checkin_code"]:
        return jsonify({"error": "incorrect code -- check your booking confirmation email"}), 400

    now = datetime.now(timezone.utc)
    db.execute("UPDATE bookings SET checked_in_at = ? WHERE group_id = ?", (now.isoformat(), row["group_id"]))
    db.commit()
    return jsonify({"ok": True, "startTime": row["start_time"], "endTime": row["end_time"]})


@app.route("/qr/floor/<int:floor_id>.png")
@login_required
@admin_required
def floor_qr_code(floor_id):
    checkin_url = request.host_url.rstrip("/") + "/checkin/floor/" + str(floor_id)
    img = qrcode.make(checkin_url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return send_file(buf, mimetype="image/png")


@app.route("/checkin/floor/<int:floor_id>")
def checkin_floor_page(floor_id):
    # Also deliberately not @login_required -- see checkin_page() above.
    # One QR per floor (posted on a table, not per room/desk) means the
    # page itself has to ask which room/desk too, since the QR alone no
    # longer identifies it.
    return send_from_directory(APP_DIR, "checkin.html")


@app.route("/qr-codes")
@login_required
@admin_required
def qr_codes_page():
    """Admin-only: one printable QR code per floor (meant for a table on
    that floor, not one per room/desk), plus a room-by-room list of who's
    booked what for tracking. Not linked from anywhere students see."""
    db = get_db()
    _release_expired_bookings(db)
    bookings_by_room = _upcoming_bookings_by_room(db)
    rooms = _load_bookable_rooms()
    floors = []
    current_floor = None
    for r in rooms:
        if r["floor"] != current_floor:
            current_floor = r["floor"]
            floors.append({"floor_id": r["floor_id"], "label": current_floor, "rooms": []})
        floors[-1]["rooms"].append(r)

    cards = []
    for floor in floors:
        qr_src = "/qr/floor/" + str(floor["floor_id"]) + ".png"
        room_items = ""
        for r in floor["rooms"]:
            bookings_html = ""
            for b in bookings_by_room.get(r["name"], []):
                status = "Checked in" if b["checkedInAt"] else "Not checked in"
                status_class = "checked-in" if b["checkedInAt"] else ""
                bookings_html += (
                    f"<li class='{status_class}'>"
                    f"{html_escape(b['date'])} {html_escape(b['startTime'])}-{html_escape(b['endTime'])} &mdash; "
                    f"{html_escape(b['name'])} ({html_escape(b['email'])}) &mdash; {status}"
                    "</li>"
                )
            bookings_block = f"<ul class='room-bookings'>{bookings_html}</ul>" if bookings_html else "<div class='room-none'>No upcoming bookings</div>"
            room_items += (
                "<div class='room-row'>"
                f"<div class='room-id'>{html_escape(r['name'])} <span class='room-kind'>({html_escape(r['kind'].title())})</span></div>"
                f"{bookings_block}"
                "</div>"
            )
        cards.append(
            f"<h2>{html_escape(floor['label'])}</h2>"
            "<div class='floor-block'>"
            "<div class='floor-qr'>"
            f"<img src='{qr_src}' alt='QR code for {html_escape(floor['label'])}'>"
            "<div class='qr-caption'>Print &amp; place on this floor's table</div>"
            "</div>"
            f"<div class='floor-rooms'>{room_items}</div>"
            "</div>"
        )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Floor QR Codes - Campus Spaces</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Poppins:wght@600;700;800&display=swap" rel="stylesheet">
<style>
  :root {{
    --ink: #1c1517; --muted: #6b7280; --border: #e9e7ea; --accent: #a6192e;
    --font-heading: 'Poppins', 'Inter', -apple-system, sans-serif;
    --font-body: 'Inter', -apple-system, Segoe UI, Roboto, Arial, sans-serif;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 24px; font-family: var(--font-body); color: var(--ink); background: #f6f4f5; }}
  h1 {{ font-family: var(--font-heading); font-weight: 800; text-transform: uppercase; letter-spacing: 0.03em; color: var(--accent); font-size: 22px; }}
  .sub {{ color: var(--muted); font-size: 13px; margin: 0 0 24px; }}
  h2 {{ font-family: var(--font-heading); font-size: 15px; margin: 28px 0 10px; }}
  .floor-block {{ display: flex; gap: 20px; align-items: flex-start; flex-wrap: wrap; }}
  .floor-qr {{
    background: white; border: 1px solid var(--border); border-radius: 12px;
    padding: 14px; width: 180px; text-align: center; page-break-inside: avoid; flex-shrink: 0;
  }}
  .floor-qr img {{ width: 100%; height: auto; display: block; max-width: 150px; margin: 0 auto; }}
  .qr-caption {{ color: var(--muted); font-size: 11px; margin-top: 8px; }}
  .floor-rooms {{ flex: 1 1 320px; display: flex; flex-wrap: wrap; gap: 10px; }}
  .room-row {{
    background: white; border: 1px solid var(--border); border-radius: 10px;
    padding: 10px 12px; width: 230px; font-size: 12px;
  }}
  .room-id {{ font-weight: 700; font-size: 13px; }}
  .room-kind {{ color: var(--muted); font-weight: 400; font-size: 11px; text-transform: uppercase; letter-spacing: 0.03em; }}
  .room-bookings {{ list-style: none; margin: 8px 0 0; padding: 8px 0 0; border-top: 1px dashed var(--border); font-size: 11px; color: var(--ink); }}
  .room-bookings li {{ margin-bottom: 6px; line-height: 1.4; }}
  .room-bookings li.checked-in {{ color: #16a34a; font-weight: 600; }}
  .room-none {{ margin-top: 8px; padding-top: 8px; border-top: 1px dashed var(--border); font-size: 11px; color: var(--muted); }}
  a {{ color: var(--accent); }}
  @media print {{ a.no-print, .no-print {{ display: none; }} }}
</style>
</head>
<body>
<p class="no-print"><a href="/">&larr; Back to map</a></p>
<h1>Floor Check-In QR Codes (Admin)</h1>
<p class="sub">One QR code per floor -- print each and place it on that floor's table. Scanning it opens a check-in page asking for the room/desk ID, the booker's email, and the code from their confirmation email, and only confirms from {int(CHECK_IN_EARLY_WINDOW.total_seconds() // 60)} minutes before to {int(CHECK_IN_WINDOW.total_seconds() // 60)} minutes after the booking's start time. This page itself is admin-only, not for students. Each room's upcoming bookings are listed for tracking.</p>
{"".join(cards)}
</body>
</html>"""
    return html


@app.errorhandler(404)
def not_found(e):
    return send_from_directory(APP_DIR, "404.html"), 404


if __name__ == "__main__":
    print(f"Database: {DB_PATH}")
    print("Starting server at http://localhost:5000 ...")
    app.run(host="127.0.0.1", port=5000, debug=False)
