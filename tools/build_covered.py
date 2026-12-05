"""Build covered.json (sheltered walkways) from an Overpass `out geom` JSON.

Usage: python -I build_covered.py <raw.json> <out.json>
Keeps only footway/path/pedestrian/steps/corridor ways, densifies to <=15 m
spacing, rounds to 6 decimals, dedupes, writes a JSON list of [lat, lon].
"""
import json
import math
import sys

KEEP = {"footway", "path", "pedestrian", "steps", "corridor"}
MAX_GAP_M = 15.0
R = 6371000.0


def _dist(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    x = (lo2 - lo1) * math.cos((la1 + la2) / 2)
    y = la2 - la1
    return R * math.hypot(x, y)


def densify(pts):
    out = []
    for i, p in enumerate(pts):
        out.append(p)
        if i + 1 < len(pts):
            q = pts[i + 1]
            n = math.ceil(_dist(p, q) / MAX_GAP_M)
            for k in range(1, n):
                t = k / n
                out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return out


def build(raw):
    seen = set()
    result = []
    for el in raw.get("elements", []):
        if el.get("type") != "way":
            continue
        if (el.get("tags") or {}).get("highway") not in KEEP:
            continue
        geom = el.get("geometry") or []
        pts = [(g["lat"], g["lon"]) for g in geom]
        for lat, lon in densify(pts):
            key = (round(lat, 6), round(lon, 6))
            if key not in seen:
                seen.add(key)
                result.append([key[0], key[1]])
    return result


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    with open(argv[1], encoding="utf-8") as f:
        raw = json.load(f)
    pts = build(raw)
    with open(argv[2], "w", encoding="utf-8") as f:
        json.dump(pts, f, separators=(",", ":"))
    print(f"{len(pts)} points -> {argv[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
