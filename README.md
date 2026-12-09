# Floorplan AI — Campus Hot-Desking & Room Booking

Reads campus floor plan images with a free, open-source OCR model, turns the
rooms and desks it finds into a bookable web app with one floor plan per
floor, and matches every bookable room/desk to its actual location on that
floor's map.

## What's in here

- **Multi-floor OCR pipeline** (`find_rooms_floor.py`) — reads every image in
  `floorplans/` (one per floor: ground + 14 levels) with
  [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) (CPU only, no GPU
  needed), classifies each label as a bookable room, a bookable desk, or a
  non-bookable area (Reception, Toilets, Staff Office, Store Room, Stairs &
  Lift, ...), and writes the result to `output/floors.json` / `output/floors.md`.
  Every bookable item's position on its floor's image is recorded directly
  (these floor plans draw each room/desk in its own real spot, unlike the
  legend-panel style of the original single-image floor plan below), so
  everything bookable is also clickable on the map — nothing is left
  unmapped.
- **Web app** (`build_app.py` generates `app.html`) — a floor switcher (one
  dropdown, 14 floors), a clickable floor-plan map per floor, and a full
  day/time-slot schedule grid for every bookable room/desk on the selected
  floor. Supports multi-slot bookings, a real booking form (name, mobile,
  student/staff ID, meeting info), booking rules (no weekends/holidays/past
  dates, no more than 2 weeks ahead, closes 8pm), "Add to Calendar" (.ics)
  and email confirmation, and a 3-color status legend (a slot booked by
  someone else shows the same as "Unavailable" — only your own bookings show
  as "Your Booking").
- **Legacy single-floor pipeline** (`find_rooms.py` + `clean_rooms.py` +
  `map_locations.py`, reading `floorplan.png` → `output/rooms.json`) — the
  original single-image, single-floor OCR + legend-matching pipeline this
  project started from. Kept for history; the live app above now runs on the
  multi-floor pipeline instead, not this one.
- **Backend** (`server.py`) — a Flask server with a SQLite database
  (`bookings.db`), serving the app's pages plus the JSON API they talk to.
- **Accounts** — real email + password sign-up/log-in (`login.html`,
  `signup.html`), so multiple students and staff can use the same
  deployment. Everyone can only view full details of, or cancel, their own
  bookings — not anyone else's. Includes "Forgot password" (`forgot_password.html`
  / `reset_password.html`) — emails a time-limited reset link via SendGrid's
  HTTPS API, or SMTP as a fallback (see `DEPLOY.md`); locally, with neither
  configured, the link is printed to the
  console instead, so the flow is still fully testable.
- **Bookings overview** (`overview.html`, at `/overview`) — stat cards and a
  "most-booked rooms" chart covering everyone's bookings (no personal info in
  those), plus a "My Bookings" list of just your own, with search, an
  "upcoming only" filter, and cancelling from the list.
- **QR check-in** (`checkin.html`, at `/checkin/<room>` and
  `/checkin/floor/<floor_id>`) — two-factor, in-person confirmation, with
  no login needed on the device doing the scanning. Booking a room emails
  the booker a 6-digit code (nobody else sees it). One QR code per floor
  (not per room) is meant to be printed and placed on a table on that
  floor; scanning it opens a check-in page that asks for the room/desk ID,
  the email the booking was made under, and that code — confirming needs
  all three: being at the floor's QR (so you're physically there), knowing
  which room/desk you booked, and knowing the email + code from the
  confirmation email (so it's genuinely the booker, not just whoever's at
  the table). Must happen within 15 minutes of the booking's start time
  (`CHECK_IN_WINDOW` in `server.py`) — too early, too late, an unknown
  room, or a wrong email/code all show an explanatory message instead of
  letting the check-in through. Missing the window auto-releases the room
  for someone else to book (checked lazily on the next booking read/write,
  since there's no background scheduler on this hosting setup — see
  `_release_expired_bookings()` in `server.py`).
- **Admin QR/tracking page** (`/qr-codes` and `/qr/floor/<floor_id>.png`) —
  restricted to a single admin account (`ADMIN_EMAIL`, see `DEPLOY.md`),
  not students. One printable QR code per floor to stick up on that
  floor's table, plus a room-by-room list of every upcoming booking (who,
  when, checked in or not) so the admin can track bookings without seeing
  each student's own "My Bookings" view.

## Setup

```powershell
python -m venv venv
venv\Scripts\pip install -r requirements.txt
```

## Running the OCR pipeline (optional — already done once)

`output/floors.json` and `app.html` are already generated and committed, so
you don't need to re-run this unless you want to regenerate them (e.g. after
changing the images in `floorplans/`):

```powershell
venv\Scripts\python.exe find_rooms_floor.py floorplans   # OCR every floor -> output/floors.json, floors.md
venv\Scripts\python.exe build_app.py                     # regenerate app.html from the latest floor data
```

## Running the booking app

```powershell
venv\Scripts\python.exe server.py
```

Then open **http://localhost:5000** in a browser — it redirects to `/login`
if you're not signed in yet; use `/signup` to create the first account.
Opening `app.html` directly as a file will not work — the app needs the
server running to load and save bookings.

By default this runs locally only: the server binds to `127.0.0.1`, so it's
only reachable from this machine. Booking data (and accounts) live in
`bookings.db` next to `server.py` (a plain SQLite file) — delete it to start
over with an empty database, including all accounts.

To make it reachable by other people (students/staff, not just you), see
[DEPLOY.md](DEPLOY.md) for deploying it to PythonAnywhere's free tier.

## Known limitations

- Each floor's "Reception", "Toilets", "Staff Office", "Store Room", "Pantry"
  / "Print Room" and "Stairs & Lift" are drawn on the plan but intentionally
  not bookable (they're not real meeting/study spaces) — only classrooms,
  meeting/discussion/study/tutorial rooms, computer labs, and the 12 numbered
  desks per floor are bookable.
- Accounts have no email verification at signup — anyone can sign up with
  any email address with nothing confirming they own it (password reset
  does require owning the inbox, via a real emailed link).
- No staff/student permission difference beyond the single `ADMIN_EMAIL`
  account — every other account behaves the same: it can see full details
  of, and cancel, only its own bookings.
- QR check-in doesn't verify physical location (no GPS/Bluetooth check) —
  the check-in page is a plain URL, so nothing stops someone from typing it
  in directly instead of scanning the floor's QR. The room/desk ID + email
  + code combination is what actually proves it's the booker and not a
  stranger who found the URL; scanning the floor's QR is there to make
  "walk to the floor" the natural way in, not a technical guarantee that
  whoever scans it is physically present (someone could still just as
  easily open the URL remotely if they already had all three).
- `PUBLIC_HOLIDAYS` in `build_app.py` holds Malaysia's national public
  holidays for 2026-2027. Several of them (Chinese New Year, Hari Raya
  Aidilfitri, Hari Raya Haji, Wesak Day, Awal Muharram, Maulidur Rasul)
  follow the Islamic/lunar calendar and are provisional until the government
  confirms them closer to the date — re-check against the official gazette.
  It stops at 2027 because that's as far out as reliable calculated dates
  were available when this was written (2028's Islamic dates were still
  marked provisional everywhere checked, and Wesak Day wasn't listed at
  all) — add later years once a source has real dates for them.
- `server.py` still runs as Flask's single-process development server
  locally (`python server.py`). That's fine at this scale either way — once
  deployed (see `DEPLOY.md`), PythonAnywhere's own WSGI serving replaces
  `app.run()`, so this isn't a production concern for the hosted version.
