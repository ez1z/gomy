"""Seed demo reports on the KL Sentral -> Bukit Bintang walk path.

Usage (from the repo root):  python tools/seed_demo.py     (respects GOMY_DB / GOMY_UPLOADS)
Safe to run repeatedly: it does nothing if either demo report already exists.
"""
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import store  # noqa: E402

NOTE = "Demo: no shelter on this stretch"
ACCESSIBILITY_NOTE = "Demo: narrow footpath on this stretch"
# A middle vertex of the last walk leg of the top "Train + Walk" option for the demo trip
# KL Sentral (3.1341106, 101.6865153) -> Pavilion/Bukit Bintang (3.1491540, 101.7129531),
# taken from a real engine.plan run. Routing data changes could move this path; if the
# demo trip stops showing the report, re-run a plan and pick a new vertex.
LAT, LON = 3.147161, 101.711675


def seed():
    """Create both demo reports; each result is None if it already exists."""
    store.init()
    reports = {}
    for key, type_, note in (
        ("no_shelter", "no_shelter", NOTE),
        ("narrow_path", "narrow_path", ACCESSIBILITY_NOTE),
    ):
        with store._lock:
            row = store._db().execute("SELECT id FROM reports WHERE note = ?", (note,)).fetchone()
        reports[key] = (None if row is not None else
                        store.create_report(type_, LAT, LON, note, str(uuid.uuid4()), "seed-demo"))
    return reports


def main():
    names = {"no_shelter": "no-shelter", "narrow_path": "accessibility"}
    for key, rep in seed().items():
        status = f"created (id {rep['id']})" if rep is not None else "already existed"
        print(f"Demo {names[key]} report: {status}.")


if __name__ == "__main__":
    main()
