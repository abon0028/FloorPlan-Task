"""
Second cleanup pass: removes specific gibberish-named test bookings made
during debugging, scoped only to the two accounts used for testing
(abon0028@student.monash.edu, surya.akriti290105@gmail.com) so it can
never touch a booking made by anyone else.

Run from a PythonAnywhere Bash console:
    cd ~/FloorPlan-Task
    python3 cleanup_test_bookings2.py
"""
import sqlite3

conn = sqlite3.connect("bookings.db")
conn.row_factory = sqlite3.Row

OWNER_EMAILS = ("abon0028@student.monash.edu", "surya.akriti290105@gmail.com")
GIBBERISH_MEETINGS = (
    "m", "sfd", "mnm", ", ,fds", ",,", "xz", "mmm", "mmmmmmm", "lml",
    "lsdskd", "COUNCIL MEETING",
)

placeholders_emails = ",".join("?" for _ in OWNER_EMAILS)
placeholders_meetings = ",".join("?" for _ in GIBBERISH_MEETINGS)

print("=== Bookings being deleted (gibberish test data) ===")
rows = conn.execute(
    f"""SELECT id, room_name, date, start_time, end_time, email, meeting FROM bookings
        WHERE email IN ({placeholders_emails}) AND meeting IN ({placeholders_meetings})
        ORDER BY date, start_time""",
    OWNER_EMAILS + GIBBERISH_MEETINGS,
).fetchall()
for r in rows:
    print(f"  #{r['id']}  {r['room_name']}  {r['date']} {r['start_time']}-{r['end_time']}  {r['email']}  ({r['meeting']})")

conn.execute(
    f"""DELETE FROM bookings
        WHERE email IN ({placeholders_emails}) AND meeting IN ({placeholders_meetings})""",
    OWNER_EMAILS + GIBBERISH_MEETINGS,
)
conn.commit()

print(f"\nDeleted {len(rows)} bookings.")

print("\n=== Remaining bookings (final state) ===")
rows = conn.execute(
    "SELECT id, room_name, date, start_time, end_time, email, meeting FROM bookings ORDER BY date, start_time"
).fetchall()
if not rows:
    print("  (none left)")
for r in rows:
    print(f"  #{r['id']}  {r['room_name']}  {r['date']} {r['start_time']}-{r['end_time']}  {r['email']}  ({r['meeting']})")

conn.close()
