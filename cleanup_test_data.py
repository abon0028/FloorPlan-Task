"""
One-off cleanup script: removes bookings and user accounts created purely
for testing (email domains @test.local and @mailinator.com), and lists
what's left under your real account so you can review it yourself.

Run this from a PythonAnywhere Bash console:
    cd ~/FloorPlan-Task
    python3 cleanup_test_data.py
"""
import sqlite3

conn = sqlite3.connect("bookings.db")
conn.row_factory = sqlite3.Row

TEST_PATTERNS = ("%@test.local", "%@mailinator.com")

print("=== Bookings being deleted (test domains) ===")
for pattern in TEST_PATTERNS:
    rows = conn.execute(
        "SELECT id, room_name, date, email, meeting FROM bookings WHERE email LIKE ?",
        (pattern,),
    ).fetchall()
    for r in rows:
        print(f"  #{r['id']}  {r['room_name']}  {r['date']}  {r['email']}  ({r['meeting']})")
    conn.execute("DELETE FROM bookings WHERE email LIKE ?", (pattern,))

print("\n=== User accounts being deleted (test domains) ===")
for pattern in TEST_PATTERNS:
    rows = conn.execute("SELECT id, email FROM users WHERE email LIKE ?", (pattern,)).fetchall()
    for r in rows:
        print(f"  #{r['id']}  {r['email']}")
    conn.execute("DELETE FROM users WHERE email LIKE ?", (pattern,))

conn.commit()

print("\n=== Remaining bookings under your real account(s) -- review these yourself ===")
rows = conn.execute(
    "SELECT id, room_name, date, start_time, end_time, email, meeting FROM bookings ORDER BY date, start_time"
).fetchall()
if not rows:
    print("  (none left)")
for r in rows:
    print(f"  #{r['id']}  {r['room_name']}  {r['date']} {r['start_time']}-{r['end_time']}  {r['email']}  ({r['meeting']})")

conn.close()
print("\nDone. Test data removed; review the list above and cancel any extras via the Overview page.")
