"""Seed one demo report on the KL Sentral -> Bukit Bintang walk path.

Usage (from the repo root):  python tools/seed_demo.py     (respects GOMY_DB / GOMY_UPLOADS)
Safe to run repeatedly: it does nothing if the demo report already exists.
"""
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import store  # noqa: E402

NOTE = "Demo: no shelter on this stretch"
# A middle vertex of the last walk leg of the top "Train + Walk" option for the demo trip
# KL Sentral (3.1341106, 101.6865153) -> Pavilion/Bukit Bintang (3.1491540, 101.7129531),
# taken from a real engine.plan run. Routing data changes could move this path; if the
# demo trip stops showing the report, re-run a plan and pick a new vertex.
LAT, LON = 3.147161, 101.711675


def seed():
    """Create the demo report; returns it, or None if it already exists."""
    store.init()
    with store._lock:
        row = store._db().execute("SELECT id FROM reports WHERE note = ?", (NOTE,)).fetchone()
    if row is not None:
        return None
    return store.create_report("no_shelter", LAT, LON, NOTE, str(uuid.uuid4()), "seed-demo")


def main():
    rep = seed()
    print("Demo report already exists." if rep is None else f"Seeded demo report {rep['id']}.")


if __name__ == "__main__":
    main()
