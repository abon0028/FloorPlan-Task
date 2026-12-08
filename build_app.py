"""
build_app.py

Generates app.html: a single, self-contained web page implementing the
hot-desking campus booking feature end to end --
  - a floor switcher covering every floor in output/floors.json (see
    find_rooms_floor.py), each with its own floor plan image
  - the selected floor's plan, with clickable highlights on every bookable
    room AND individual desk on that floor
  - a spreadsheet-style schedule grid below it, scoped to the selected
    floor: one row per room/desk, one column per time slot, green =
    available / amber = yours / red = booked or closed

Run this again any time output/floors.json changes (e.g. after re-running
find_rooms_floor.py on updated floor plan images) to regenerate app.html
with the latest data.

Usage:
    venv\\Scripts\\python.exe build_app.py
"""

import json
import os

FLOORS_JSON = os.path.join("output", "floors.json")
OUTPUT_HTML = "app.html"

# Plain string substitution (not str.format) -- the page body is full of
# literal { } from CSS and JS, so a token-based replace is far less
# error-prone than escaping every brace for .format().
TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<script>
// Applied before first paint so there's no flash of the wrong theme.
(function () {
  if (localStorage.getItem('theme') === 'dark') document.documentElement.dataset.theme = 'dark';
})();
</script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Poppins:wght@600;700;800&display=swap" rel="stylesheet">
<style>
  :root {
    --page-bg: #f6f4f5;
    --surface: #ffffff;
    --surface-alt: #f8f7f8;
    --ink: #1c1517;
    --muted: #6b7280;
    --border: #e9e7ea;
    --border-strong: #c7c3c7;
    --accent: #a6192e;
    --accent-hover: #841321;
    --accent-bg: #fbe9ea;
    --available: #16a34a;
    --available-bg: #d7f0db;
    --available-bg-hover: #bfe6c7;
    --yours: #d97706;
    --yours-bg: #fde8c7;
    --yours-bg-hover: #fbd9a0;
    --unavailable: #dc2626;
    --unavailable-bg: #f3c6c6;
    --unavailable-bg-hover: #edb0b0;
    --warn-bg: #fef3c7;
    --warn-text: #92400e;
    --warn-border: #fde68a;
    --font-heading: 'Poppins', 'Inter', -apple-system, sans-serif;
    --font-body: 'Inter', -apple-system, Segoe UI, Roboto, Arial, sans-serif;
    --radius-sm: 8px;
    --radius-md: 10px;
    --radius-lg: 16px;
    --shadow-card: 0 1px 2px rgba(15,23,42,0.04), 0 10px 30px rgba(15,23,42,0.06);
    --shadow-pop: 0 20px 45px rgba(15,23,42,0.18);
    --ease: 0.15s ease;
  }
  /* Dark theme -- toggled by adding data-theme="dark" to <html> (see
     themeToggle below). Floor plan images are deliberately NOT inverted
     (.map-wrap img keeps a white background) -- they're line-art diagrams
     drawn for a light background, and re-coloring 14 separate PNGs isn't
     worth the risk of making them unreadable. */
  [data-theme="dark"] {
    --page-bg: #121016;
    --surface: #1c181e;
    --surface-alt: #242026;
    --ink: #f1eef1;
    --muted: #a39da3;
    --border: #322d35;
    --border-strong: #46404a;
    --accent: #ff5a72;
    --accent-hover: #ff7a8f;
    --accent-bg: #3a1f24;
    --available: #4ade80;
    --available-bg: rgba(74, 222, 128, 0.16);
    --available-bg-hover: rgba(74, 222, 128, 0.26);
    --yours: #fbbf24;
    --yours-bg: rgba(251, 191, 36, 0.22);
    --yours-bg-hover: rgba(251, 191, 36, 0.32);
    --unavailable: #f87171;
    --unavailable-bg: rgba(248, 113, 113, 0.16);
    --unavailable-bg-hover: rgba(248, 113, 113, 0.26);
    --warn-bg: #3a2f0d;
    --warn-text: #fbd776;
    --warn-border: #5c4d14;
    --shadow-card: 0 1px 2px rgba(0,0,0,0.3), 0 10px 30px rgba(0,0,0,0.35);
    --shadow-pop: 0 20px 45px rgba(0,0,0,0.5);
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: var(--font-body);
    color: var(--ink);
    background: var(--page-bg);
    transition: background var(--ease), color var(--ease);
  }
  h1, h2, h3 { font-family: var(--font-heading); }
  .map-wrap img { background: white; }
  .theme-toggle {
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--ink);
    border-radius: 999px;
    width: 32px;
    height: 32px;
    display: flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    transition: background var(--ease), transform var(--ease);
  }
  .theme-toggle svg { width: 16px; height: 16px; }
  .theme-toggle:hover { transform: translateY(-1px); }
  header { background: var(--surface); }
  .topbar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
    padding: 16px 24px;
  }
  .topbar h1 { margin: 0; font-weight: 800; font-size: 21px; letter-spacing: 0.04em; text-transform: uppercase; color: var(--accent); }
  #accountInfo { color: var(--muted); font-size: 13px; }
  #accountInfo a { color: var(--accent); font-weight: 600; text-decoration: none; }
  #accountInfo a:hover { text-decoration: underline; }
  .navbar {
    display: flex;
    align-items: center;
    gap: 6px;
    background: linear-gradient(120deg, #15100f 0%, var(--accent) 100%);
    padding: 8px 18px;
  }
  .navbar a {
    color: rgba(255,255,255,0.92);
    font-size: 14px;
    font-weight: 600;
    text-decoration: none;
    padding: 7px 14px;
    border-radius: 999px;
    transition: background var(--ease), color var(--ease);
  }
  .navbar a:hover { background: rgba(255,255,255,0.16); color: white; }
  .header-body { padding: 16px 24px 20px; }
  .header-body p { margin: 0; color: var(--muted); font-size: 13px; }
  .legend { display: flex; gap: 10px; margin-top: 12px; flex-wrap: wrap; }
  .legend-item {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    color: var(--ink);
    font-weight: 600;
    background: var(--page-bg);
    padding: 5px 10px 5px 8px;
    border-radius: 999px;
  }
  .legend .swatch { width: 9px; height: 9px; border-radius: 50%; display: inline-block; }
  .legend .swatch.available { background: var(--available); }
  .legend .swatch.yours { background: var(--yours); }
  .legend .swatch.unavailable { background: var(--unavailable); }
  .map-panel {
    margin: 20px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-card);
    padding: 16px;
  }
  .floor-switcher {
    display: flex;
    align-items: center;
    gap: 10px;
    max-width: 900px;
    margin: 0 auto 14px;
  }
  .floor-switcher label { font-size: 13px; font-weight: 600; color: var(--muted); }
  .floor-switcher select {
    flex: 1;
    padding: 9px 14px;
    border: 1px solid var(--border);
    border-radius: var(--radius-md);
    font-size: 14px;
    font-family: inherit;
    background: var(--surface);
    color: var(--ink);
    transition: border-color var(--ease), box-shadow var(--ease);
  }
  .floor-switcher select:focus {
    outline: none;
    border-color: var(--accent);
    box-shadow: 0 0 0 3px var(--accent-bg);
  }
  .map-wrap {
    position: relative;
    max-width: 900px;
    margin: 0 auto;
    line-height: 0;
  }
  .map-wrap img { width: 100%; height: auto; display: block; border-radius: var(--radius-md); }
  .hotspot {
    position: absolute;
    border: 2px solid var(--available);
    background: rgba(22, 163, 74, 0.18);
    border-radius: 3px;
    cursor: pointer;
    transition: background 0.15s;
  }
  .hotspot:hover { background: rgba(22, 163, 74, 0.32); }
  .hotspot.yours { border-color: var(--yours); background: rgba(217, 119, 6, 0.22); }
  .hotspot.unavailable { border-color: var(--unavailable); background: rgba(220, 38, 38, 0.18); }
  .hotspot.selected { box-shadow: 0 0 0 3px rgba(166, 25, 46, 0.55); z-index: 2; }
  .grid-panel {
    margin: 0 20px 20px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-card);
    padding: 16px;
  }
  .controls {
    display: flex;
    gap: 12px;
    align-items: center;
    flex-wrap: wrap;
    padding-bottom: 14px;
    margin-bottom: 12px;
    border-bottom: 1px solid var(--border);
  }
  .controls input[type=text] {
    flex: 1 1 220px;
    padding: 9px 12px;
    border: 1px solid var(--border);
    border-radius: var(--radius-md);
    font-size: 14px;
    background: var(--surface);
    color: var(--ink);
    transition: border-color var(--ease), box-shadow var(--ease);
  }
  .controls input[type=date] {
    padding: 8px 12px;
    border: 1px solid var(--border);
    border-radius: var(--radius-md);
    font-size: 14px;
    background: var(--surface);
    color: var(--ink);
    transition: border-color var(--ease), box-shadow var(--ease);
  }
  .controls input[type=text]:focus, .controls input[type=date]:focus {
    outline: none;
    border-color: var(--accent);
    box-shadow: 0 0 0 3px var(--accent-bg);
  }
  .controls label.toggle {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    color: var(--muted);
    cursor: pointer;
    user-select: none;
    white-space: nowrap;
  }
  .closed-notice {
    background: var(--warn-bg);
    color: var(--warn-text);
    border: 1px solid var(--warn-border);
    border-radius: var(--radius-sm);
    padding: 9px 14px;
    font-size: 13px;
    font-weight: 600;
    margin-bottom: 12px;
  }
  .reminder-banner {
    margin: 0 20px 16px;
    background: var(--accent-bg);
    color: var(--accent);
    border: 1px solid var(--accent);
    border-radius: var(--radius-md);
    padding: 11px 16px;
    font-size: 13px;
    font-weight: 600;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }
  .reminder-banner svg { width: 14px; height: 14px; vertical-align: -2px; }
  .reminder-banner button {
    background: none;
    border: none;
    color: inherit;
    font-size: 18px;
    line-height: 1;
    cursor: pointer;
    padding: 0 2px;
  }
  .grid-scroll { overflow-x: auto; border-radius: var(--radius-sm); }
  table.schedule { border-collapse: separate; border-spacing: 0; width: 100%; min-width: 760px; }
  table.schedule th, table.schedule td { border-bottom: 1px solid var(--border-strong); border-right: 1px solid var(--border-strong); }
  table.schedule thead th {
    position: sticky;
    top: 0;
    background: var(--surface-alt);
    padding: 10px 8px;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    font-weight: 600;
    white-space: nowrap;
    z-index: 1;
  }
  table.schedule thead th.room-col { left: 0; z-index: 2; text-align: left; }
  .wing-row td {
    background: var(--surface-alt);
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    padding: 7px 12px;
    position: sticky;
    left: 0;
  }
  td.room-name {
    position: sticky;
    left: 0;
    background: var(--surface);
    padding: 9px 12px;
    font-size: 13px;
    white-space: nowrap;
    cursor: pointer;
    transition: background var(--ease);
  }
  tr:hover td.room-name { background: var(--surface-alt); }
  tr.selected td.room-name { background: var(--accent-bg); }
  td.room-name .dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; margin-right: 6px; }
  td.room-name .dot.mapped { background: var(--accent); }
  td.room-name .dot.unmapped { background: #d1d5db; }
  td.slot-cell {
    padding: 0;
    text-align: center;
    cursor: pointer;
    min-width: 72px;
    height: 36px;
    transition: background var(--ease);
  }
  td.slot-cell.available { background: var(--available-bg); }
  td.slot-cell.available:hover { background: var(--available-bg-hover); }
  td.slot-cell.yours { background: var(--yours-bg); }
  td.slot-cell.yours:hover { background: var(--yours-bg-hover); }
  td.slot-cell.closed { background: var(--unavailable-bg); cursor: not-allowed; }
  .empty-state { padding: 20px; color: var(--muted); font-size: 13px; text-align: center; }
  .map-popover {
    position: absolute;
    display: none;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius-md);
    box-shadow: var(--shadow-pop);
    padding: 14px;
    /* .map-wrap sets line-height: 0 so the floor plan image packs tightly --
       undo that here so this popover's own text (h3, wing-label) doesn't
       collapse to zero-height lines and overlap. */
    line-height: normal;
    width: 230px;
    z-index: 5;
  }
  .map-popover.open { display: block; animation: popIn 0.15s ease; }
  .map-popover .close-btn {
    position: absolute;
    top: 8px;
    right: 10px;
    border: none;
    background: none;
    font-size: 16px;
    line-height: 1;
    cursor: pointer;
    color: var(--muted);
    border-radius: 50%;
    width: 22px;
    height: 22px;
    transition: background var(--ease);
  }
  .map-popover .close-btn:hover { background: var(--surface-alt); }
  .map-popover h3 { margin: 0 0 2px; font-size: 14px; padding-right: 16px; }
  .map-popover .wing-label { color: var(--muted); font-size: 12px; margin-bottom: 10px; }
  .map-popover .slot-grid {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 6px;
  }
  .map-popover .slot {
    padding: 7px 4px;
    border: none;
    border-radius: var(--radius-sm);
    font-size: 11px;
    font-weight: 600;
    cursor: pointer;
    text-align: center;
    transition: background var(--ease), transform var(--ease);
  }
  .map-popover .slot.available { background: var(--available-bg); color: var(--available); }
  .map-popover .slot.available:hover { background: var(--available-bg-hover); }
  .map-popover .slot.yours { background: var(--yours-bg); color: var(--yours); }
  .map-popover .slot.yours:hover { background: var(--yours-bg-hover); }
  .map-popover .slot.closed { background: var(--unavailable-bg); color: var(--unavailable); cursor: not-allowed; }
  .modal-overlay {
    position: fixed;
    inset: 0;
    background: rgba(15, 23, 42, 0.5);
    backdrop-filter: blur(2px);
    display: none;
    align-items: center;
    justify-content: center;
    z-index: 20;
    padding: 20px;
  }
  .modal-overlay.open { display: flex; animation: fadeIn 0.15s ease; }
  .modal-card {
    background: var(--surface);
    border-radius: var(--radius-lg);
    padding: 22px;
    width: 380px;
    max-width: 100%;
    max-height: 85vh;
    overflow-y: auto;
    box-shadow: var(--shadow-pop);
    animation: popIn 0.18s ease;
  }
  @keyframes fadeIn { from { opacity: 0; } to { opacity: 1; } }
  @keyframes popIn {
    from { opacity: 0; transform: translateY(6px) scale(0.98); }
    to { opacity: 1; transform: translateY(0) scale(1); }
  }
  .modal-card h3, .booking-panel h3 { margin: 0 0 2px; font-size: 17px; }
  .modal-card .modal-sub, .booking-panel .modal-sub { color: var(--muted); font-size: 13px; margin-bottom: 14px; }
  .modal-card label, .booking-panel label { display: block; font-size: 12px; font-weight: 600; color: var(--muted); margin: 10px 0 4px; }
  .modal-card input, .modal-card textarea, .modal-card select,
  .booking-panel input, .booking-panel textarea, .booking-panel select {
    width: 100%;
    padding: 9px 12px;
    border: 1px solid var(--border);
    border-radius: var(--radius-md);
    font-size: 16px; /* 16px stops iOS Safari auto-zooming in on focus */
    font-family: inherit;
    background: var(--surface);
    color: var(--ink);
    transition: border-color var(--ease), box-shadow var(--ease);
  }
  [data-theme="dark"] input::-webkit-calendar-picker-indicator { filter: invert(1); }
  .modal-card textarea, .booking-panel textarea { resize: vertical; min-height: 60px; }
  .modal-card input:focus, .modal-card textarea:focus, .modal-card select:focus,
  .booking-panel input:focus, .booking-panel textarea:focus, .booking-panel select:focus {
    outline: none;
    border-color: var(--accent);
    box-shadow: 0 0 0 3px var(--accent-bg);
  }
  .booking-panel {
    margin: 0 20px 20px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-card);
    padding: 18px 22px 22px;
  }
  .booking-panel .btn-submit-times { max-width: 420px; margin: 16px auto 0; display: block; }
  .time-row { display: flex; gap: 10px; margin-top: 10px; }
  .time-row > div { flex: 1; }
  .time-box {
    padding: 9px 12px;
    border: 1px solid var(--border);
    border-radius: var(--radius-md);
    font-size: 14px;
    background: var(--surface-alt);
    color: var(--ink);
  }
  .time-summary-bar {
    display: flex;
    align-items: center;
    gap: 8px;
    background: var(--surface-alt);
    border: 1px solid var(--border);
    border-radius: var(--radius-md);
    padding: 11px 14px;
    margin: 12px 0;
  }
  .time-summary-text { flex: 1; font-size: 13px; color: var(--ink); }
  .time-summary-bar select {
    padding: 6px 8px;
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    font-size: 13px;
    font-family: inherit;
    background: var(--surface);
    color: var(--ink);
  }
  .trash-btn {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    padding: 6px 10px;
    cursor: pointer;
    color: var(--muted);
    display: inline-flex;
    align-items: center;
    transition: background var(--ease), color var(--ease);
  }
  .trash-btn svg { width: 14px; height: 14px; }
  .trash-btn:hover { background: var(--surface-alt); color: var(--unavailable); }
  .btn-submit-times {
    width: 100%;
    margin-top: 16px;
    padding: 11px;
    border: none;
    border-radius: var(--radius-md);
    background: var(--accent);
    color: white;
    font-weight: 600;
    font-size: 14px;
    cursor: pointer;
    transition: background var(--ease), transform var(--ease), box-shadow var(--ease);
  }
  .btn-submit-times:hover:not(:disabled) { background: var(--accent-hover); transform: translateY(-1px); box-shadow: 0 6px 16px rgba(166,25,46,0.25); }
  .btn-submit-times:active:not(:disabled) { transform: translateY(0); }
  .btn-submit-times:disabled { opacity: 0.6; cursor: not-allowed; }
  .modal-actions { display: flex; gap: 8px; margin-top: 16px; }
  .modal-actions button, .modal-actions a {
    flex: 1;
    padding: 11px;
    border: none;
    border-radius: var(--radius-md);
    font-weight: 600;
    cursor: pointer;
    font-size: 14px;
    text-align: center;
    text-decoration: none;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 5px;
    box-sizing: border-box;
    transition: filter var(--ease), transform var(--ease);
  }
  .modal-actions svg { width: 14px; height: 14px; }
  .modal-actions button:hover, .modal-actions a:hover { filter: brightness(1.08); transform: translateY(-1px); }
  .modal-actions .btn-primary { background: var(--available); color: white; }
  .modal-actions .btn-danger { background: var(--unavailable); color: white; }
  .modal-actions .btn-secondary { background: var(--surface-alt); color: var(--ink); }
  .detail-row { margin-bottom: 10px; font-size: 14px; }
  .detail-row .label { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; display: block; margin-bottom: 1px; }
  .checkin-row { color: var(--muted); }
  .checkin-row a { color: var(--accent); }
  .checkin-row.checked-in { color: var(--available); font-weight: 600; }
  .checkin-row svg { width: 14px; height: 14px; vertical-align: -2px; }
  .form-error { color: var(--unavailable); font-size: 12px; margin-top: 8px; display: none; }
</style>
</head>
<body>
<header>
  <div class="topbar">
    <h1>__TITLE__</h1>
    <div style="display:flex; align-items:center; gap:14px;">
      <span id="accountInfo"></span>
      <button type="button" class="theme-toggle" id="themeToggle" title="Toggle dark mode">&#127769;</button>
    </div>
  </div>
  <nav class="navbar">
    <a href="/">Map</a>
    <a href="/overview">View all bookings</a>
    <a href="/floorplan.png" target="_blank" rel="noopener">Campus Map (reference)</a>
    <a href="/qr-codes" target="_blank" rel="noopener">Room QR Codes</a>
  </nav>
  <div class="header-body">
    <p>__FLOOR_COUNT__ floors, __TOTAL_BOOKABLE__ bookable rooms &amp; desks in total -- pick a floor, then click a box to book it, per time slot.</p>
    <div class="legend">
      <span class="legend-item"><span class="swatch available"></span>Available</span>
      <span class="legend-item"><span class="swatch yours"></span>Your Booking</span>
      <span class="legend-item"><span class="swatch unavailable"></span>Unavailable</span>
    </div>
  </div>
</header>
<div class="reminder-banner" id="reminderBanner" style="display:none">
  <span id="reminderText"></span>
  <button type="button" id="reminderDismiss" title="Dismiss">&times;</button>
</div>
<div class="map-panel">
  <div class="floor-switcher">
    <label for="floorSelect">Floor</label>
    <select id="floorSelect"></select>
  </div>
  <div class="map-wrap" id="mapWrap">
    <img src="__IMAGE_PATH__" id="floorplanImg" alt="Floor plan">
    <div class="map-popover" id="mapPopover">
      <button class="close-btn" id="popoverClose">&times;</button>
      <h3 id="popoverTitle"></h3>
      <div class="wing-label" id="popoverWing"></div>
      <div class="slot-grid" id="popoverSlots"></div>
    </div>
  </div>
</div>
<div class="grid-panel">
  <div class="controls">
    <input type="text" id="searchBox" placeholder="Search rooms &amp; desks on this floor...">
    <input type="date" id="bookingDate">
    <label class="toggle">
      <input type="checkbox" id="availableOnly">
      Available rooms only
    </label>
  </div>
  <div class="closed-notice" id="closedNotice" style="display:none"></div>
  <div class="grid-scroll">
    <table class="schedule" id="scheduleTable"></table>
  </div>
</div>
<div class="booking-panel" id="bookingPanel" style="display:none"></div>
<div class="modal-overlay" id="bookingModal">
  <div class="modal-card" id="modalContent"></div>
</div>

<script>
// Small inline icon set (stroke="currentColor" so each one picks up
// whatever color/theme its container sets) -- used in place of emoji for
// a cleaner, consistent look across light and dark mode.
const ICONS = {
  calendar: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>',
  clock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M9 12l2 2 4-4"/></svg>',
  trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M8 6V4a1 1 0 011-1h6a1 1 0 011 1v2m2 0l-1 14a1 1 0 01-1 1H7a1 1 0 01-1-1L5 6h14z"/></svg>',
  close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  sun: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
  moon: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8.5 8.5 0 119.5 4a7 7 0 1010.5 10.5z"/></svg>',
};

const FLOORS = __FLOORS_JSON__;
let currentFloorIndex = 0;
let ROOMS = FLOORS[currentFloorIndex].rooms;
let IMAGE_SIZE = FLOORS[currentFloorIndex].image_size;
// Generates ['09:00-09:30', '09:30-10:00', ..., '19:30-20:00'] -- change
// SLOT_INTERVAL_MINUTES to adjust the granularity (e.g. back to 60 for
// hourly slots) without touching anything else; every other calculation
// below works off TIME_SLOTS/SLOT_BOUNDARIES, not a hardcoded interval.
const SLOT_INTERVAL_MINUTES = 30;
const OPENING_HOUR = 9;
const CLOSING_HOUR = 20;
function generateTimeSlots(startHour, endHour, intervalMinutes) {
  const pad = n => String(n).padStart(2, '0');
  const label = mins => pad(Math.floor(mins / 60)) + ':' + pad(mins % 60);
  const slots = [];
  for (let m = startHour * 60; m < endHour * 60; m += intervalMinutes) {
    slots.push(label(m) + '-' + label(m + intervalMinutes));
  }
  return slots;
}
const TIME_SLOTS = generateTimeSlots(OPENING_HOUR, CLOSING_HOUR, SLOT_INTERVAL_MINUTES);
// Every mark a booking's Start/End pickers can land on -- one more entry
// than TIME_SLOTS, since each slot's end is the next slot's start.
const SLOT_BOUNDARIES = TIME_SLOTS.map(s => s.split('-')[0]).concat([TIME_SLOTS[TIME_SLOTS.length - 1].split('-')[1]]);

// Every TIME_SLOTS entry whose range falls within [startTime, endTime) --
// this is what lets one booking span several consecutive time slots.
function slotsInRange(startTime, endTime) {
  return TIME_SLOTS.filter(s => {
    const [a, b] = s.split('-');
    return a >= startTime && b <= endTime;
  });
}

// Malaysia national public holidays, 2026-2027 (source: officeholidays.com,
// checked 2026-11-26). Several of these -- Chinese New Year, Hari Raya
// Aidilfitri, Hari Raya Haji, Wesak Day, Awal Muharram, and Maulidur Rasul --
// follow the Islamic or lunar calendar and are provisional until Malaysia's
// government confirms them closer to the date; re-check against the official
// gazette before relying on them. State-only holidays (e.g. Thaipusam,
// Deepavali, individual sultans'/governors' birthdays) are not included here.
//
// Stops at 2027: that's as far out as officeholidays.com has calculated
// lunar dates at the time of writing. A check of calendarific.com's 2028
// Malaysia list found every Islamic-calendar date marked "(Provisional)"
// and no Wesak Day entry at all, so 2028 isn't included here rather than
// guessing -- add it (and each year after) once a source has real dates.
//
// New Year's Day (Jan 1) is included even though it's technically a
// state-level holiday, not a national one: 5 states (Johor, Kedah,
// Kelantan, Perlis, Terengganu) treat it as a normal working day, but the
// rest, plus the federal territories, observe it -- included here since
// that's the majority.
const PUBLIC_HOLIDAYS = [
  // 2026
  '2026-01-01', // New Year's Day (not observed in Johor, Kedah, Kelantan, Perlis, Terengganu)
  '2026-02-17', // Chinese New Year
  '2026-02-18', // Chinese New Year holiday
  '2026-03-20', // Hari Raya Aidilfitri holiday
  '2026-03-21', // Hari Raya Aidilfitri (provisional)
  '2026-03-22', // Hari Raya Aidilfitri holiday
  '2026-03-23', // Hari Raya Aidilfitri holiday
  '2026-05-01', // Labour Day
  '2026-05-27', // Hari Raya Haji (provisional)
  '2026-05-31', // Wesak Day (provisional)
  '2026-06-01', // Birthday of SPB Yang di-Pertuan Agong
  '2026-06-17', // Awal Muharram (provisional)
  '2026-08-25', // Maulidur Rasul -- Birthday of Prophet Muhammad (provisional)
  '2026-08-31', // National Day (Merdeka Day)
  '2026-09-16', // Malaysia Day
  '2026-12-25', // Christmas Day

  // 2027
  '2027-01-01', // New Year's Day (not observed in Johor, Kedah, Kelantan, Perlis, Terengganu)
  '2027-02-06', // Chinese New Year
  '2027-02-07', // Chinese New Year holiday
  '2027-03-10', // Hari Raya Aidilfitri (provisional)
  '2027-03-11', // Hari Raya Aidilfitri holiday
  '2027-05-01', // Labour Day
  '2027-05-17', // Hari Raya Haji (provisional)
  '2027-05-20', // Wesak Day (provisional)
  '2027-06-06', // Awal Muharram (provisional)
  '2027-06-07', // Birthday of SPB Yang di-Pertuan Agong
  '2027-08-15', // Maulidur Rasul -- Birthday of Prophet Muhammad (provisional)
  '2027-08-31', // National Day (Merdeka Day)
  '2027-09-16', // Malaysia Day
  '2027-12-25', // Christmas Day
];

const mapWrap = document.getElementById('mapWrap');
const floorplanImg = document.getElementById('floorplanImg');
const floorSelect = document.getElementById('floorSelect');
const scheduleTable = document.getElementById('scheduleTable');
const searchBox = document.getElementById('searchBox');
const availableOnlyBox = document.getElementById('availableOnly');
const dateInput = document.getElementById('bookingDate');
const mapPopover = document.getElementById('mapPopover');
const popoverClose = document.getElementById('popoverClose');
const popoverTitle = document.getElementById('popoverTitle');
const popoverWing = document.getElementById('popoverWing');
const popoverSlots = document.getElementById('popoverSlots');
const bookingModal = document.getElementById('bookingModal');
const modalContent = document.getElementById('modalContent');
const bookingPanel = document.getElementById('bookingPanel');

let selectedId = null;

function refreshAfterBookingChange() {
  renderGrid(searchBox.value);
  renderHotspots();
  if (selectedId !== null && mapPopover.classList.contains('open')) {
    renderPopoverSlots(ROOMS[selectedId]);
  }
}

function closeBookingModal() {
  bookingModal.classList.remove('open');
}
bookingModal.addEventListener('click', (e) => {
  if (e.target === bookingModal) closeBookingModal();
});

function closeBookingPanel() {
  bookingPanel.style.display = 'none';
  bookingPanel.innerHTML = '';
}

// An existing booking opens the (unchanged) popup for viewing/cancelling it.
// A free slot opens the new-booking form as a panel docked at the bottom of
// the page, below the grid, instead of a popup -- per the reference layout.
function openSlotModal(room, date, slot) {
  const existing = getBooking(room, date, slot);
  if (existing) {
    renderBookingDetails(room, date, slot, existing);
    bookingModal.classList.add('open');
  } else {
    renderBookingForm(room, date, slot);
    bookingPanel.style.display = 'block';
    bookingPanel.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }
}

function formatDisplayDate(dateStr) {
  const d = new Date(dateStr + 'T00:00:00');
  const weekday = d.toLocaleDateString('en-GB', { weekday: 'short' });
  const dd = String(d.getDate()).padStart(2, '0');
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  return `${weekday}, ${dd}/${mm}/${d.getFullYear()}`;
}

function renderBookingForm(room, date, slot) {
  const [clickedStart, clickedEnd] = slot.split('-');
  const endOptions = SLOT_BOUNDARIES.slice(1);
  const optionTags = (options, selected) =>
    options.map(t => `<option value="${t}"${t === selected ? ' selected' : ''}>${t}</option>`).join('');

  bookingPanel.innerHTML = `
    <h3>${room.name} &mdash; ${formatDisplayDate(date)}</h3>
    <div class="modal-sub">${room.wing || 'Not part of a numbered wing'}</div>
    <label>Name (student / lecturer)</label>
    <input type="text" id="f_name">
    <label>Mobile number</label>
    <input type="tel" id="f_mobile" placeholder="Phone number">
    <label>ID (student / staff)</label>
    <input type="text" id="f_id">
    <label>Meeting information</label>
    <textarea id="f_meeting" placeholder="Enter your meeting description here"></textarea>
    <div class="form-error" id="f_error"></div>
    <div class="time-summary-bar">
      <div class="time-summary-text"><strong>${room.name}</strong>: ${clickedStart} ${formatDisplayDate(date)} until&hellip;</div>
      <select id="f_end">${optionTags(endOptions, clickedEnd)}</select>
      <button type="button" class="trash-btn" id="f_remove" title="Cancel this booking">${ICONS.trash}</button>
    </div>
    <button class="btn-submit-times" id="f_submit">Submit Times</button>
  `;
  document.getElementById('f_remove').addEventListener('click', closeBookingPanel);
  document.getElementById('f_submit').addEventListener('click', async () => {
    const startTime = clickedStart;
    const endTime = document.getElementById('f_end').value;
    const name = document.getElementById('f_name').value.trim();
    const mobile = document.getElementById('f_mobile').value.trim();
    const studentId = document.getElementById('f_id').value.trim();
    const meeting = document.getElementById('f_meeting').value.trim();
    const errorEl = document.getElementById('f_error');
    const submitBtn = document.getElementById('f_submit');

    if (endTime <= startTime) {
      errorEl.textContent = 'End Time must be after Start Time.';
      errorEl.style.display = 'block';
      return;
    }
    const coveredSlots = slotsInRange(startTime, endTime);
    const alreadyBooked = coveredSlots.filter(s => isSlotBooked(room, date, s));
    if (alreadyBooked.length > 0) {
      errorEl.textContent = 'One or more of those hours is already booked (' + alreadyBooked.join(', ') + ').';
      errorEl.style.display = 'block';
      return;
    }
    if (!name || !mobile || !studentId || !meeting) {
      errorEl.textContent = 'Please fill in all fields.';
      errorEl.style.display = 'block';
      return;
    }

    submitBtn.disabled = true;
    submitBtn.textContent = 'Submitting...';
    const result = await createBookingOnServer(
      room, date, startTime, endTime, coveredSlots,
      { name, mobile, id: studentId, meeting }
    );
    if (!result.ok) {
      errorEl.textContent = result.error;
      errorEl.style.display = 'block';
      submitBtn.disabled = false;
      submitBtn.textContent = 'Submit Times';
      return;
    }
    await loadBookingsForDate(date);
    closeBookingPanel();
    refreshAfterBookingChange();
  });
}

function renderBookingDetails(room, date, slot, details) {
  const [fallbackStart, fallbackEnd] = slot.split('-');
  const startTime = details.startTime || fallbackStart;
  const endTime = details.endTime || fallbackEnd;

  modalContent.innerHTML = `
    <h3>${room.name} &mdash; ${formatDisplayDate(date)}</h3>
    <div class="modal-sub">${room.wing || 'Not part of a numbered wing'}</div>
    <div class="time-row">
      <div>
        <label>Start Time</label>
        <div class="time-box">${startTime}</div>
      </div>
      <div>
        <label>End Time</label>
        <div class="time-box">${endTime}</div>
      </div>
    </div>
    <div class="detail-row"><span class="label">Name</span>${details.name}</div>
    <div class="detail-row"><span class="label">Mobile</span>${details.mobile}</div>
    <div class="detail-row"><span class="label">ID</span>${details.id}</div>
    <div class="detail-row"><span class="label">University email</span>${details.email}</div>
    <div class="detail-row"><span class="label">Meeting information</span>${details.meeting}</div>
    <div class="detail-row checkin-row ${details.checkedInAt ? 'checked-in' : ''}">
      <span class="label">Check-in</span>
      ${details.checkedInAt
        ? `${ICONS.check} Checked in`
        : `Not checked in yet &mdash; <a href="/checkin/${encodeURIComponent(room.name)}">scan the room's QR code</a> to confirm within 15 minutes of the start time.`}
    </div>
    <div class="modal-actions">
      <button class="btn-secondary" id="d_close">${ICONS.close} Close</button>
      <a class="btn-secondary" href="/api/bookings/${encodeURIComponent(details.group_id)}/calendar.ics">${ICONS.calendar} Add to Calendar</a>
      <button class="btn-danger" id="d_cancel">Cancel Booking</button>
    </div>
  `;
  document.getElementById('d_close').addEventListener('click', closeBookingModal);
  document.getElementById('d_cancel').addEventListener('click', async () => {
    const cancelBtn = document.getElementById('d_cancel');
    cancelBtn.disabled = true;
    cancelBtn.textContent = 'Cancelling...';
    const result = await cancelBookingOnServer(details.group_id);
    if (!result.ok) {
      alert(result.error);
      cancelBtn.disabled = false;
      cancelBtn.textContent = 'Cancel Booking';
      return;
    }
    await loadBookingsForDate(date);
    closeBookingModal();
    refreshAfterBookingChange();
  });
}

function todayStr() {
  const d = new Date();
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
}
const ADVANCE_BOOKING_DAYS = 14;
function dateStrPlusDays(days) {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
}
dateInput.value = todayStr();
dateInput.min = todayStr(); // no booking dates before today
dateInput.max = dateStrPlusDays(ADVANCE_BOOKING_DAYS); // no booking more than 2 weeks ahead

function isWeekend(dateStr) {
  const day = new Date(dateStr + 'T00:00:00').getDay();
  return day === 0 || day === 6; // Sunday, Saturday
}
function isHoliday(dateStr) { return PUBLIC_HOLIDAYS.includes(dateStr); }
function isPastDate(dateStr) { return dateStr < todayStr(); }
function isTooFarAhead(dateStr) { return dateStr > dateStrPlusDays(ADVANCE_BOOKING_DAYS); }
function isBookableDate(dateStr) { return !isPastDate(dateStr) && !isTooFarAhead(dateStr) && !isWeekend(dateStr) && !isHoliday(dateStr); }
function unbookableReason(dateStr) {
  if (isPastDate(dateStr)) return 'Past date';
  if (isTooFarAhead(dateStr)) return 'More than ' + ADVANCE_BOOKING_DAYS + ' days ahead';
  if (isHoliday(dateStr)) return 'Public holiday';
  if (isWeekend(dateStr)) return 'Weekend';
  return null;
}

// Bookings now live in a real database behind server.py, not the browser.
// This page fetches the whole day's bookings once per date shown and
// keeps them in this cache; every render function below reads the cache
// synchronously (unchanged from the localStorage version), so only the
// "load a date" and "create/cancel a booking" paths need to be async.
let bookingsCache = {};
let bookingsCacheDate = null;

function cacheKey(room, slot) { return room.name + '|' + slot; }

// Reminder banner: tells you about your own bookings today that are about
// to start (within REMINDER_WINDOW_MINUTES) or already under way. Purely
// client-side and computed on page load -- no background scheduler or
// per-booking email exists for this (the hosting setup here has no
// reliable way to run one), so this is the honest, deliverable version of
// "notify me before my booking."
const REMINDER_WINDOW_MINUTES = 60;

function dismissedReminderIds() {
  try { return JSON.parse(sessionStorage.getItem('dismissedReminders') || '[]'); }
  catch (err) { return []; }
}

async function checkUpcomingReminders() {
  const banner = document.getElementById('reminderBanner');
  try {
    const res = await fetch('/api/bookings/all');
    if (!res.ok) return;
    const bookings = await res.json();

    const now = new Date();
    const todayStr = now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0') + '-' + String(now.getDate()).padStart(2, '0');
    const nowMinutes = now.getHours() * 60 + now.getMinutes();
    const dismissed = dismissedReminderIds();

    const toMinutes = t => { const [h, m] = t.split(':').map(Number); return h * 60 + m; };
    const upcoming = bookings
      .filter(b => b.mine && b.date === todayStr && !dismissed.includes(b.group_id))
      .map(b => ({ ...b, startMinutes: toMinutes(b.startTime), endMinutes: toMinutes(b.endTime) }))
      .filter(b => b.endMinutes > nowMinutes && b.startMinutes <= nowMinutes + REMINDER_WINDOW_MINUTES)
      .sort((a, b) => a.startMinutes - b.startMinutes);

    if (upcoming.length === 0) { banner.style.display = 'none'; return; }

    const next = upcoming[0];
    const statusText = next.startMinutes <= nowMinutes ? 'is happening now' : ('starts at ' + next.startTime);
    const extra = upcoming.length > 1 ? ' (+' + (upcoming.length - 1) + ' more today)' : '';
    const textEl = document.getElementById('reminderText');
    textEl.innerHTML = ICONS.clock;
    textEl.append(' Reminder: your booking for ');
    const strong = document.createElement('strong');
    strong.textContent = next.room;
    textEl.append(strong);
    textEl.append(' ' + statusText + extra + '.');
    banner.style.display = 'flex';

    document.getElementById('reminderDismiss').onclick = () => {
      sessionStorage.setItem('dismissedReminders', JSON.stringify([...dismissed, next.group_id]));
      banner.style.display = 'none';
    };
  } catch (err) { /* not critical -- just don't show a reminder */ }
}

async function loadBookingsForDate(date) {
  try {
    const res = await fetch('/api/bookings?date=' + encodeURIComponent(date));
    if (res.status === 401) { window.location.href = '/login'; return; }
    if (!res.ok) throw new Error('server returned ' + res.status);
    bookingsCache = await res.json();
  } catch (err) {
    bookingsCache = {};
    alert('Could not reach the booking server at this address.\\n\\n' +
      'Make sure you started it with "python server.py" and are viewing ' +
      'this page at http://localhost:5000 -- opening app.html directly ' +
      'as a file will not work anymore.');
  }
  bookingsCacheDate = date;
}

function getBooking(room, date, slot) {
  if (date !== bookingsCacheDate) return null; // cache not loaded for this date yet
  return bookingsCache[cacheKey(room, slot)] || null;
}

async function createBookingOnServer(room, date, startTime, endTime, slots, details) {
  const res = await fetch('/api/bookings', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(Object.assign({ room: room.name, date, startTime, endTime, slots }, details)),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    return { ok: false, error: body.error || ('Server error ' + res.status) };
  }
  return { ok: true };
}

async function cancelBookingOnServer(groupId) {
  const res = await fetch('/api/bookings/' + encodeURIComponent(groupId), { method: 'DELETE' });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    return { ok: false, error: body.error || ('Server error ' + res.status) };
  }
  return { ok: true };
}

function isSlotBooked(room, date, slot) { return getBooking(room, date, slot) !== null; }
function isSlotMine(room, date, slot) {
  const b = getBooking(room, date, slot);
  return !!b && b.mine === true;
}

// Three-way status for a whole room on a given date, matching the legend:
// 'closed' (red -- the date isn't bookable, or every slot is taken and none
// of them are the logged-in user's), 'yours' (amber -- no free slots, but at
// least one of the booked ones is the logged-in user's own), or 'available'
// (green, at least one open slot).
function roomDateStatus(room, date) {
  if (!isBookableDate(date)) return 'closed';
  if (TIME_SLOTS.some(slot => !isSlotBooked(room, date, slot))) return 'available';
  return TIME_SLOTS.some(slot => isSlotMine(room, date, slot)) ? 'yours' : 'closed';
}

function pctBox(box) {
  return {
    left: (box.x0 / IMAGE_SIZE.width * 100) + '%',
    top: (box.y0 / IMAGE_SIZE.height * 100) + '%',
    width: ((box.x1 - box.x0) / IMAGE_SIZE.width * 100) + '%',
    height: ((box.y1 - box.y0) / IMAGE_SIZE.height * 100) + '%',
  };
}

function renderHotspots() {
  const date = dateInput.value;
  mapWrap.querySelectorAll('.hotspot').forEach(el => el.remove());
  ROOMS.forEach((room, i) => {
    if (!room.location_box) return;
    const status = roomDateStatus(room, date);
    if (availableOnlyBox.checked && status !== 'available') return;
    const el = document.createElement('div');
    el.className = 'hotspot' + (status !== 'available' ? ' ' + status : '') + (i === selectedId ? ' selected' : '');
    const p = pctBox(room.location_box);
    Object.assign(el.style, p);
    const statusText = status === 'closed' ? 'not bookable on ' + date
      : status === 'yours' ? 'fully booked on ' + date
      : 'available on ' + date;
    el.title = room.name + ' (' + statusText + ')';
    el.addEventListener('click', () => openMapPopover(i, el));
    mapWrap.appendChild(el);
  });
}

function renderPopoverSlots(room) {
  const date = dateInput.value;
  popoverSlots.innerHTML = '';
  const reason = unbookableReason(date);
  if (reason) {
    popoverSlots.innerHTML = `<div class="closed-notice">${reason} &mdash; not bookable</div>`;
    return;
  }
  TIME_SLOTS.forEach(slot => {
    const booked = isSlotBooked(room, date, slot);
    const mine = isSlotMine(room, date, slot);
    const btn = document.createElement('button');
    btn.className = 'slot ' + (!booked ? 'available' : mine ? 'yours' : 'closed');
    btn.textContent = slot + (booked ? ' X' : '');
    if (!booked || mine) btn.addEventListener('click', () => openSlotModal(room, date, slot));
    popoverSlots.appendChild(btn);
  });
}

function openMapPopover(i, hotspotEl) {
  selectedId = i;
  const room = ROOMS[i];
  popoverTitle.textContent = room.name;
  popoverWing.textContent = room.wing || 'Not part of a numbered wing';
  renderPopoverSlots(room);

  // position the popover next to the hotspot, clamped so it stays inside the map
  const left = Math.min(hotspotEl.offsetLeft + hotspotEl.offsetWidth + 10, mapWrap.offsetWidth - 240);
  const top = Math.min(hotspotEl.offsetTop, mapWrap.offsetHeight - 180);
  mapPopover.style.left = Math.max(10, left) + 'px';
  mapPopover.style.top = Math.max(10, top) + 'px';
  mapPopover.classList.add('open');

  renderGrid(searchBox.value);
  renderHotspots();
}

function closeMapPopover() {
  mapPopover.classList.remove('open');
}
popoverClose.addEventListener('click', closeMapPopover);

function renderGrid(filterText) {
  const date = dateInput.value;
  const closedReason = unbookableReason(date);
  const notice = document.getElementById('closedNotice');
  if (closedReason) {
    notice.textContent = closedReason + ' — no bookings available on this date.';
    notice.style.display = 'block';
  } else {
    notice.style.display = 'none';
  }

  const filtered = ROOMS
    .map((room, i) => ({ room, i }))
    .filter(({ room }) => !filterText || room.name.toLowerCase().includes(filterText.toLowerCase()))
    .filter(({ room }) => !availableOnlyBox.checked || roomDateStatus(room, date) === 'available');

  scheduleTable.innerHTML = '';
  if (filtered.length === 0) {
    scheduleTable.innerHTML = '';
    document.getElementById('scheduleTable').insertAdjacentHTML('afterend',
      '<div class="empty-state" id="emptyMsg">No rooms or desks match your filters.</div>');
    return;
  }
  const existingEmpty = document.getElementById('emptyMsg');
  if (existingEmpty) existingEmpty.remove();

  const thead = document.createElement('thead');
  const headRow = document.createElement('tr');
  headRow.innerHTML = '<th class="room-col">Room / Desk</th>' +
    TIME_SLOTS.map(s => `<th>${s}</th>`).join('');
  thead.appendChild(headRow);
  scheduleTable.appendChild(thead);

  const tbody = document.createElement('tbody');
  const byWing = {};
  filtered.forEach(({ room, i }) => {
    const wing = room.wing || 'Other / Unassigned';
    (byWing[wing] = byWing[wing] || []).push(i);
  });

  Object.keys(byWing).sort((a, b) => {
    if (a === 'Other / Unassigned') return 1;
    if (b === 'Other / Unassigned') return -1;
    return a.localeCompare(b);
  }).forEach(wing => {
    const wingRow = document.createElement('tr');
    wingRow.className = 'wing-row';
    wingRow.innerHTML = `<td colspan="${TIME_SLOTS.length + 1}">${wing} (${byWing[wing].length})</td>`;
    tbody.appendChild(wingRow);

    byWing[wing].forEach(i => {
      const room = ROOMS[i];
      const tr = document.createElement('tr');
      if (i === selectedId) tr.className = 'selected';
      tr.id = 'room-row-' + i;

      const nameTd = document.createElement('td');
      nameTd.className = 'room-name';
      nameTd.innerHTML = `<span class="dot ${room.location_box ? 'mapped' : 'unmapped'}"></span>${room.name}`;
      nameTd.addEventListener('click', () => selectRoom(i));
      tr.appendChild(nameTd);

      TIME_SLOTS.forEach(slot => {
        const td = document.createElement('td');
        const bookedByOther = !closedReason && isSlotBooked(room, date, slot) && !isSlotMine(room, date, slot);
        if (closedReason || bookedByOther) {
          td.className = 'slot-cell closed';
          td.title = room.name + ' - ' + slot + ' (' + (closedReason || 'already booked') + ', not bookable)';
        } else {
          const booked = isSlotBooked(room, date, slot);
          td.className = 'slot-cell ' + (booked ? 'yours' : 'available');
          td.title = room.name + ' - ' + slot + (booked ? ' (your booking - click to view/cancel)' : ' (available - click to book)');
          td.addEventListener('click', () => openSlotModal(room, date, slot));
        }
        tr.appendChild(td);
      });

      tbody.appendChild(tr);
    });
  });
  scheduleTable.appendChild(tbody);
}

function selectRoom(i) {
  selectedId = i;
  renderGrid(searchBox.value);
  renderHotspots();
  const row = document.getElementById('room-row-' + i);
  if (row) row.scrollIntoView({ behavior: 'smooth', block: 'center' });
}

searchBox.addEventListener('input', () => renderGrid(searchBox.value));
availableOnlyBox.addEventListener('change', () => {
  if (selectedId !== null && availableOnlyBox.checked && roomDateStatus(ROOMS[selectedId], dateInput.value) !== 'available') {
    selectedId = null;
  }
  renderGrid(searchBox.value);
  renderHotspots();
});
dateInput.addEventListener('change', async () => {
  closeBookingPanel(); // a pending booking form would otherwise point at the old date
  await loadBookingsForDate(dateInput.value);
  renderGrid(searchBox.value);
  renderHotspots();
  if (selectedId !== null && mapPopover.classList.contains('open')) {
    renderPopoverSlots(ROOMS[selectedId]);
  }
});

const themeToggle = document.getElementById('themeToggle');
function updateThemeToggleIcon() {
  themeToggle.innerHTML = document.documentElement.dataset.theme === 'dark' ? ICONS.sun : ICONS.moon;
}
themeToggle.addEventListener('click', () => {
  const isDark = document.documentElement.dataset.theme === 'dark';
  if (isDark) {
    delete document.documentElement.dataset.theme;
    localStorage.setItem('theme', 'light');
  } else {
    document.documentElement.dataset.theme = 'dark';
    localStorage.setItem('theme', 'dark');
  }
  updateThemeToggleIcon();
});
updateThemeToggleIcon();

async function loadAccountInfo() {
  try {
    const res = await fetch('/api/me');
    if (!res.ok) return;
    const me = await res.json();
    document.getElementById('accountInfo').innerHTML =
      'Logged in as ' + me.email + ' &middot; <a href="/change-password">Change password</a> &middot; <a href="/logout">Log out</a>';
  } catch (err) { /* not critical -- just leave the line blank */ }
}

function populateFloorSelect() {
  floorSelect.innerHTML = FLOORS.map((floor, i) =>
    `<option value="${i}">${floor.label}</option>`
  ).join('');
  floorSelect.value = currentFloorIndex;
}

// Switching floors swaps which rooms/desks are shown and clickable, but
// bookings for the selected date are already loaded for every room across
// every floor in one go (GET /api/bookings?date=... isn't room-scoped), so
// this never needs a new fetch -- just re-render against the new floor.
function switchFloor(index) {
  currentFloorIndex = index;
  const floor = FLOORS[currentFloorIndex];
  ROOMS = floor.rooms;
  IMAGE_SIZE = floor.image_size;
  floorplanImg.src = floor.image;
  selectedId = null;
  closeMapPopover();
  renderGrid(searchBox.value);
  renderHotspots();
}
floorSelect.addEventListener('change', () => switchFloor(Number(floorSelect.value)));

(async () => {
  loadAccountInfo();
  populateFloorSelect();
  checkUpcomingReminders();
  await loadBookingsForDate(dateInput.value);
  renderGrid('');
  renderHotspots();
})();
</script>
</body>
</html>
"""


def main():
    with open(FLOORS_JSON, encoding="utf-8") as f:
        data = json.load(f)

    floors_out = []
    total_bookable = 0
    for floor in data["floors"]:
        # Only bookable items (rooms + desks) become clickable map/grid
        # entries -- utility areas (Reception, Toilets, Stairs & Lift, ...)
        # are real labels on the drawing but aren't bookable locations, so
        # they're left out of the live app entirely rather than shown as
        # dead hotspots.
        bookable_rooms = [
            {
                "name": item["name"],
                "location_box": item["box"],
                # Reused by the existing per-room "wing" display/grouping
                # code as-is (modal subtitle, grid section headers) -- here
                # it's "Room" or "Desk" instead of an architectural wing.
                "wing": "Desk" if item["kind"] == "desk" else "Room",
            }
            for item in floor["items"]
            if item["bookable"]
        ]
        total_bookable += len(bookable_rooms)
        floors_out.append({
            "id": floor["floor_id"],
            "label": floor["label"].title(),
            "image": "/floorplans/" + floor["source_image"],
            "image_size": floor["image_size"],
            "rooms": bookable_rooms,
        })

    title = "Campus Spaces"

    html = TEMPLATE
    html = html.replace("__TITLE__", title)
    html = html.replace("__FLOOR_COUNT__", str(len(floors_out)))
    html = html.replace("__TOTAL_BOOKABLE__", str(total_bookable))
    html = html.replace("__IMAGE_PATH__", floors_out[0]["image"])
    html = html.replace("__FLOORS_JSON__", json.dumps(floors_out))

    with open(OUTPUT_HTML, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"Wrote {OUTPUT_HTML} ({len(floors_out)} floors, {total_bookable} bookable rooms & desks total)")


if __name__ == "__main__":
    main()
