"""Write web/src/stations.js: one entry per rail station name in rail.zip.

Run from the repo root: python tools/build_places.py
"""
import csv
import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import engine  # noqa: E402

KIND = {"MR": "Monorail"}


def main():
    with zipfile.ZipFile(ROOT / "rail.zip") as z:
        rows = list(csv.DictReader(io.TextIOWrapper(z.open("stops.txt"), "utf-8")))
    seen = {}
    for r in rows:
        if r.get("status") and r["status"] != "valid":
            continue
        name = engine.display_name(r["stop_name"])
        kind = KIND.get(r["category"], r["category"])
        key = name.lower()
        if key in seen:
            if kind not in seen[key]["kinds"]:
                seen[key]["kinds"].append(kind)
            continue
        seen[key] = {"name": name, "lat": round(float(r["stop_lat"]), 6),
                     "lon": round(float(r["stop_lon"]), 6), "kinds": [kind]}
    lines = ["// Generated from rail.zip stops.txt by tools/build_places.py. Do not edit by hand.",
             "export const STATIONS = ["]
    for s in sorted(seen.values(), key=lambda s: s["name"]):
        detail = " / ".join(s["kinds"]) + " station"
        lines.append(f'  {{ name: {json.dumps(s["name"])}, lat: {s["lat"]}, lon: {s["lon"]}, '
                     f'detail: {json.dumps(detail)} }},')
    lines.append("];")
    (ROOT / "web" / "src" / "stations.js").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(seen)} stations")


if __name__ == "__main__":
    main()
