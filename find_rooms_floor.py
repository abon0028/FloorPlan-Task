"""
find_rooms_floor.py

Multi-floor variant of find_rooms.py, for the hot-desking floor plan set:
14 separate clean images (one per floor), each drawing its own rooms AND
individual bookable desks directly -- no legend panels, no wing colors, no
numbered-bullet legend entries like the original floorplan.png. Every box
IS the room/desk itself at that exact position, so this skips the
bullet-number re-check step entirely (not applicable here).

Each floor's labels follow one fixed template (see the images): a floor
title ("GROUND FLOOR" / "LEVEL n"), five top-row rooms, "CORRIDOR",
"OPEN WORKSPACE", twelve desks named "<floor>-D01".."<floor>-D12", a side
room, "STAIRS & LIFT", and a caption line -- but the room NAMES themselves
differ per floor (e.g. "STUDY ROOM 703" on one floor, "COMPUTER LAB 101" on
another), so each image still needs its own OCR pass.

Two-line labels (e.g. "MEETING" / "ROOM G01") are merged using horizontal
overlap between the two lines' boxes, not the small x0-shift the original
clean_rooms.group_wrapped_lines() assumes -- these labels are center-aligned
within their room, so a wrapped second line can sit well left/right of the
first line's x0 (e.g. "CLASSROOM" / "G03"), which group_wrapped_lines would
wrongly refuse to merge.

Usage:
    venv\\Scripts\\python.exe find_rooms_floor.py [path\\to\\floor_image_dir]
"""

import json
import os
import re
import sys

os.environ["PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT"] = "False"
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from PIL import Image
from paddleocr import PaddleOCR

from clean_rooms import CONFIDENCE_THRESHOLD, dedup_keep_order

OUTPUT_DIR = "output"

FLOOR_TITLE_RE = re.compile(r"^(GROUND FLOOR|LEVEL\s*\d+)$", re.IGNORECASE)
DESK_RE = re.compile(r"^[A-Z0-9]+-D\d+$", re.IGNORECASE)
CAPTION_RE = re.compile(r"bookable desks", re.IGNORECASE)
SKIP_EXACT = {"CORRIDOR", "OPEN WORKSPACE"}

# Rooms that exist on the drawing but aren't meant to be booked by students/
# staff through this app (utility/circulation space, or staff-only offices).
NON_BOOKABLE_EXACT = {"RECEPTION", "TOILETS", "STAIRS & LIFT", "STORE ROOM", "PANTRY", "PRINT ROOM"}
NON_BOOKABLE_PREFIXES = ("STAFF OFFICE",)

# How close two text lines have to be, vertically, to count as one label
# wrapped onto two lines. Unlike the legend-panel text in the original
# floorplan.png, these labels are generously spaced (~4-10px gap at this
# image's resolution), so this is deliberately looser than
# clean_rooms.WRAP_MAX_GAP.
WRAP_MAX_GAP = 25


def entries_from_ocr_result(res):
    entries = []
    for text, score, box in zip(res["rec_texts"], res["rec_scores"], res["rec_boxes"]):
        text = text.strip()
        if not text or score < CONFIDENCE_THRESHOLD:
            continue
        x0, y0, x1, y1 = (int(v) for v in box)
        entries.append({"text": text, "score": score, "x0": x0, "y0": y0, "x1": x1, "y1": y1})
    return entries


def _union_box(entries):
    return {
        "x0": min(e["x0"] for e in entries),
        "y0": min(e["y0"] for e in entries),
        "x1": max(e["x1"] for e in entries),
        "y1": max(e["y1"] for e in entries),
    }


def _x_overlap(a, b):
    return min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])


def _stacked(a, b):
    """True if `a` and `b` are the same label's lines, one above the other:
    a real (positive) vertical gap within WRAP_MAX_GAP, AND their x-ranges
    overlap (centered multi-line labels don't share a left edge, but a
    wrapped second line always sits roughly under the first)."""
    upper, lower = (a, b) if a["y0"] <= b["y0"] else (b, a)
    gap = lower["y0"] - upper["y1"]
    return 0 <= gap <= WRAP_MAX_GAP and _x_overlap(a, b) > 0


def group_stacked_lines(entries):
    n = len(entries)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj

    for i in range(n):
        for j in range(i + 1, n):
            if _stacked(entries[i], entries[j]):
                union(i, j)

    groups = {}
    for i, e in enumerate(entries):
        groups.setdefault(find(i), []).append(e)
    return [sorted(g, key=lambda e: (e["y0"], e["x0"])) for g in groups.values()]


def is_bookable_room(name):
    n = name.upper().strip()
    if n in NON_BOOKABLE_EXACT:
        return False
    if n.startswith(NON_BOOKABLE_PREFIXES):
        return False
    return True


def find_floor(image_path, fallback_label, ocr):
    results = list(ocr.predict(image_path))
    entries = [e for res in results for e in entries_from_ocr_result(res)]

    title = None
    desks, room_candidates = [], []
    for e in entries:
        text = e["text"].strip()
        if FLOOR_TITLE_RE.match(text):
            title = text
        elif text.upper() in SKIP_EXACT or CAPTION_RE.search(text):
            continue
        elif DESK_RE.match(text):
            desks.append(e)
        else:
            room_candidates.append(e)

    groups = group_stacked_lines(room_candidates)
    rooms = [
        {"name": " ".join(e["text"] for e in g), "box": _union_box(g)}
        for g in groups
    ]

    items = []
    for r in rooms:
        items.append({"name": r["name"], "kind": "room", "bookable": is_bookable_room(r["name"]), "box": r["box"]})
    for d in desks:
        items.append({"name": d["text"].upper(), "kind": "desk", "bookable": True, "box": _union_box([d])})
    items.sort(key=lambda it: (it["box"]["y0"], it["box"]["x0"]))

    return title or fallback_label, items


def main():
    image_dir = sys.argv[1] if len(sys.argv) > 1 else "_untrusted_new_floorplans"
    filenames = sorted(f for f in os.listdir(image_dir) if f.lower().endswith(".png"))
    if not filenames:
        print(f"No .png files found in {image_dir}")
        return

    print("Loading PaddleOCR (English, CPU)...")
    ocr = PaddleOCR(
        lang="en",
        device="cpu",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )

    floors = []
    for i, filename in enumerate(filenames):
        image_path = os.path.join(image_dir, filename)
        fallback_label = os.path.splitext(filename)[0].replace("_", " ").title()
        print(f"\nRunning OCR on {image_path} ...")
        label, items = find_floor(image_path, fallback_label, ocr)
        width, height = Image.open(image_path).size
        bookable_rooms = sum(1 for it in items if it["kind"] == "room" and it["bookable"])
        desks = sum(1 for it in items if it["kind"] == "desk")
        print(f"  {label}: {bookable_rooms} bookable room(s), {desks} desk(s), {len(items) - bookable_rooms - desks} non-bookable area(s)")
        floors.append({
            "floor_id": i,
            "label": label,
            "source_image": filename,
            "image_size": {"width": width, "height": height},
            "items": items,
        })

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    out_path = os.path.join(OUTPUT_DIR, "floors.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"source_dir": image_dir, "floors": floors}, f, indent=2)
    print(f"\nSaved {len(floors)} floors to {out_path}")

    md_path = os.path.join(OUTPUT_DIR, "floors.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("# Hot-desking floor plans -- extracted rooms & desks\n\n")
        for fl in floors:
            f.write(f"## {fl['label']} (`{fl['source_image']}`)\n\n")
            for it in fl["items"]:
                flag = "bookable" if it["bookable"] else "not bookable"
                f.write(f"- [{it['kind']}] {it['name']} ({flag})\n")
            f.write("\n")
    print(f"Saved human-readable summary to {md_path}")


if __name__ == "__main__":
    main()
