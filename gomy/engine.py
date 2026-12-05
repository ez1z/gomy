"""Gomy engine: rail graph, rail search and the trip planning pipeline."""
import csv
import heapq
import io
import math
import re
import statistics
import time
import zipfile
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from pathlib import Path

# ---- Constants (prices, speeds, limits live here) ----
TRANSFER_MIN = 4
TRAIN_WAIT_MIN = 5
INTERCHANGE_M = 300
DETOUR = 1.3
RAIL_FARE_BASE = 1.2
RAIL_FARE_PER_KM = 0.13
RAIL_FARE_MAX = 6.4
EARTH_RADIUS_KM = 6371.0088
WALK_KMH = 4.8           # straight-line fallback: km * DETOUR
CAR_KMH = 22             # fallback speed for car legs
EHAIL_WAIT_MIN = 5       # pickup wait added to every ehail leg
WALK_LIMITS = {"little": 0.5, "some": 1.2, "lots": 2.5}
MOBILITY_WALK_CAP = 0.3
EHAIL_MAX_ACCESS_KM = 8  # max straight-line*DETOUR for an ehail leg to/from a station
WALK_MAX_ACCESS_KM = 2.5
PLAN_DEADLINE_S = 20     # after this, remaining street legs use straight-line estimates
TINY_WALK_KM = 0.03      # straight-line walks shorter than this are not routed
RM_PER_MIN = {"budget": 6.0, "mix": 2.0, "fastest": 0.5}   # minutes one ringgit is worth
RAIN_PENALTY_MIN_PER_KM = 15
RAIL_ZIP = Path(__file__).resolve().parent / "rail.zip"

# Fallback line colours (UI spec section 5), keyed by normalised line name.
LINE_COLOR_FALLBACK = {
    "AMPANG": "#E57200",
    "KELANA JAYA": "#D50032",
    "SRI PETALING": "#76232F",
    "KAJANG": "#047940",
    "PUTRAJAYA": "#FFCD00",
    "KL MONORAIL": "#84BD00",
    "SUNWAY": "#115740",
    "SHAH ALAM": "#FF00FF",
}
DEFAULT_LINE_COLOR = "#555555"


# ---- Geometry helpers ----
def haversine_km(a, b):
    """Great-circle distance in km between (lat, lon) points a and b."""
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


def path_length_km(path):
    """Summed haversine length of a [[lat, lon], ...] path."""
    return sum(haversine_km(path[i], path[i + 1]) for i in range(len(path) - 1))


def rail_fare(km):
    return round(min(RAIL_FARE_MAX, RAIL_FARE_BASE + RAIL_FARE_PER_KM * km), 1)


# ---- GTFS parsing ----
def parse_gtfs_time(s):
    """'H:MM:SS' (possibly unpadded, possibly >= 24h) to seconds."""
    h, m, sec = s.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + int(sec)


def normalize_name(name):
    n = re.sub(r"\s+", " ", name.strip().upper())
    n = re.sub(r"\s*-\s*REDONE$", "", n)
    return n.strip()


def display_name(name):
    """Stripped GTFS name without a ' - REDONE' style suffix (case kept)."""
    return re.sub(r"\s*-\s*REDONE$", "", re.sub(r"\s+", " ", name.strip()), flags=re.I).strip()


def _line_name(long_name):
    n = long_name.strip()
    return n if n.lower().endswith(" line") else n + " Line"


def _line_color(route_color, line):
    c = (route_color or "").strip().lstrip("#")
    if re.fullmatch(r"[0-9A-Fa-f]{6}", c):
        return "#" + c.upper()
    key = re.sub(r"\s+LINE$", "", line.upper())
    return LINE_COLOR_FALLBACK.get(key, DEFAULT_LINE_COLOR)


def _find_member(zf, name):
    for n in zf.namelist():
        if n.startswith("__MACOSX") or n.endswith("/"):
            continue
        if n == name or n.endswith("/" + name):
            return n
    raise KeyError(name)


def _read_csv(zf, name):
    with zf.open(_find_member(zf, name)) as f:
        text = io.TextIOWrapper(f, encoding="utf-8-sig", newline="")
        return list(csv.DictReader(text))


class Rail:
    def __init__(self):
        self.stations = {}              # stop_id -> {stop_id,name,norm,lat,lon,routes}
        self.routes = {}                # route_id -> {line,color}
        self.edges = defaultdict(list)  # stop_id -> [(to_stop, route_id, minutes, shape_id)]
        self.links = defaultdict(list)  # stop_id -> [(other_stop, minutes)]
        self.shapes = {}                # shape_id -> [[lat, lon], ...]


def load_rail(path=RAIL_ZIP):
    rail = Rail()
    with zipfile.ZipFile(path) as zf:
        rows = {n: _read_csv(zf, n + ".txt")
                for n in ("routes", "trips", "stops", "stop_times", "shapes")}

    for r in rows["routes"]:
        line = _line_name(r["route_long_name"])
        rail.routes[r["route_id"]] = {
            "line": line, "color": _line_color(r.get("route_color"), line)}

    for s in rows["stops"]:
        sid = s["stop_id"].strip()
        name = display_name(s["stop_name"])
        rail.stations[sid] = {
            "stop_id": sid, "name": name, "norm": normalize_name(name),
            "lat": float(s["stop_lat"]), "lon": float(s["stop_lon"]),
            "routes": set()}

    # shapes.txt is lon,lat ordered; store as [lat, lon] sorted by sequence
    tmp = defaultdict(list)
    for p in rows["shapes"]:
        tmp[p["shape_id"]].append(
            (int(p["shape_pt_sequence"]), float(p["shape_pt_lat"]), float(p["shape_pt_lon"])))
    for sid, pts in tmp.items():
        rail.shapes[sid] = [[la, lo] for _, la, lo in sorted(pts)]

    # route membership comes from trips.txt only (stop_times route codes differ)
    trip_info = {t["trip_id"]: (t["route_id"], t["direction_id"], t["shape_id"])
                 for t in rows["trips"]}
    seqs = defaultdict(list)
    for st in rows["stop_times"]:
        sid = st["stop_id"].strip()
        if st["trip_id"] in trip_info and sid in rail.stations:
            seqs[st["trip_id"]].append((
                int(st["stop_sequence"]), sid,
                parse_gtfs_time(st["arrival_time"]), parse_gtfs_time(st["departure_time"])))
    for tid, lst in seqs.items():
        lst.sort()
        for _, sid, _, _ in lst:
            rail.stations[sid]["routes"].add(trip_info[tid][0])

    # representative trip per (route, direction): the one with the most stops
    rep = {}
    for tid, lst in seqs.items():
        key = trip_info[tid][:2]
        if key not in rep or len(lst) > len(seqs[rep[key]]):
            rep[key] = tid

    # ride minutes: median over all trips of the route for each consecutive pair
    durations = defaultdict(list)
    for tid, lst in seqs.items():
        route = trip_info[tid][0]
        for a, b in zip(lst, lst[1:]):
            durations[(route, a[1], b[1])].append(b[2] - a[3])
    for (route, _direction), tid in rep.items():
        shape_id = trip_info[tid][2]
        lst = seqs[tid]
        for a, b in zip(lst, lst[1:]):
            sec = statistics.median(durations[(route, a[1], b[1])])
            rail.edges[a[1]].append((b[1], route, max(1.0, sec / 60.0), shape_id))

    # interchanges between stops of different routes: same name or <= 300 m
    ids = list(rail.stations)
    for i, ai in enumerate(ids):
        a = rail.stations[ai]
        for bi in ids[i + 1:]:
            b = rail.stations[bi]
            if a["routes"] & b["routes"]:
                continue
            near = haversine_km((a["lat"], a["lon"]), (b["lat"], b["lon"])) * 1000 <= INTERCHANGE_M
            if near or a["norm"] == b["norm"]:
                rail.links[ai].append((bi, TRANSFER_MIN))
                rail.links[bi].append((ai, TRANSFER_MIN))
    return rail


_RAIL = None


def get_rail():
    global _RAIL
    if _RAIL is None:
        _RAIL = load_rail()
    return _RAIL


# ---- Search ----
def _nearest_index(shape, lat, lon):
    best, bi = None, 0
    for i, p in enumerate(shape):
        d = (p[0] - lat) ** 2 + (p[1] - lon) ** 2
        if best is None or d < best:
            best, bi = d, i
    return bi


def _segment_path(rail, shape_id, stops):
    pts = [[rail.stations[s]["lat"], rail.stations[s]["lon"]] for s in stops]
    shape = rail.shapes.get(shape_id)
    if not shape or len(shape) < 2:
        return pts
    i = _nearest_index(shape, *pts[0])
    j = _nearest_index(shape, *pts[-1])
    if i == j:
        return pts
    sl = shape[i:j + 1] if i < j else shape[j:i + 1][::-1]
    return [list(p) for p in sl]


def rail_route(from_stop_id, to_stop_id):
    rail = get_rail()
    if (from_stop_id not in rail.stations or to_stop_id not in rail.stations
            or from_stop_id == to_stop_id):
        return None
    # interchange partners of origin are free starting points, of destination valid ends
    starts = [from_stop_id] + [o for o, _ in rail.links.get(from_stop_id, [])]
    ends = {to_stop_id} | {o for o, _ in rail.links.get(to_stop_id, [])}
    dist = {(s, None): 0.0 for s in starts}
    prev = {}  # state -> (prev_state, kind, shape_id)
    heap = [(0.0, i, st) for i, st in enumerate(dist)]
    counter = len(heap)
    goal = None
    while heap:
        d, _, state = heapq.heappop(heap)
        if d > dist.get(state, math.inf):
            continue
        stop, route = state
        if stop in ends:
            goal = state
            break
        nxt = []
        if route is None:
            for r in rail.stations[stop]["routes"]:
                nxt.append(((stop, r), TRAIN_WAIT_MIN, "board", None))
        else:
            for to, r, mins, shp in rail.edges.get(stop, []):
                if r == route:
                    nxt.append(((to, r), mins, "ride", shp))
            for other, cost in rail.links.get(stop, []):
                for r in rail.stations[other]["routes"]:
                    if r != route:
                        nxt.append(((other, r), cost, "transfer", None))
        for ns, cost, kind, shp in nxt:
            nd = d + cost
            if nd < dist.get(ns, math.inf):
                dist[ns] = nd
                prev[ns] = (state, kind, shp)
                heapq.heappush(heap, (nd, counter, ns))
                counter += 1
    if goal is None:
        return None

    chain = []
    s = goal
    while s in prev:
        p, kind, shp = prev[s]
        chain.append((p, s, kind, shp))
        s = p
    chain.reverse()

    # one segment per run of ride edges on the same route
    runs = []
    for p, s, kind, shp in chain:
        if kind != "ride":
            continue
        if runs and runs[-1]["route"] == s[1] and runs[-1]["stops"][-1] == p[0]:
            runs[-1]["stops"].append(s[0])
        else:
            runs.append({"route": s[1], "stops": [p[0], s[0]], "shape": shp})
    segments, total_km = [], 0.0
    for run in runs:
        info = rail.routes[run["route"]]
        path = _segment_path(rail, run["shape"], run["stops"])
        total_km += path_length_km(path)
        segments.append({
            "line": info["line"], "color": info["color"],
            "from": rail.stations[run["stops"][0]]["name"],
            "to": rail.stations[run["stops"][-1]]["name"],
            "path": path})
    if not segments:
        return None
    km = round(total_km, 2)
    return {"min": int(round(dist[goal])), "km": km, "fare": rail_fare(km),
            "segments": segments}


def nearest_stations(lat, lon, k=3):
    """k nearest distinct stations (interchange duplicates deduped by name)."""
    rail = get_rail()
    cand = sorted(rail.stations.values(),
                  key=lambda s: haversine_km((lat, lon), (s["lat"], s["lon"])))
    out, seen = [], set()
    for s in cand:
        if s["norm"] in seen:
            continue
        seen.add(s["norm"])
        km = haversine_km((lat, lon), (s["lat"], s["lon"]))
        out.append({"stop_id": s["stop_id"], "name": s["name"], "lat": s["lat"],
                    "lon": s["lon"], "est_km": round(km * DETOUR, 2),
                    "routes": sorted(s["routes"])})
        if len(out) == k:
            break
    return out


# ---- Planning pipeline ----
NOTICE_UNROUTED = "Street router did not answer for some parts, so they are straight-line estimates."
NOTICE_OVER_LIMIT = "Every route needs more walking than you chose."
NOTICE_NONE = "No route found with these choices. Allow Grab/Bolt or more walking."
NOTICE_MOBILITY = "Stairs, lifts and kerbs are not checked yet. Gomy only keeps walking short."
NOTICE_EARLY = "Rapid KL trains run about 6am to midnight, so they may be closed now."
_clock = time.monotonic
MODE_LABEL = {"ehail": "Grab/Bolt", "train": "Train"}
PATTERNS = [("walk", "walk"), ("ehail", "walk"), ("walk", "ehail"), ("ehail", "ehail")]


def ehail_rm(km, drive_min):
    """Estimated e-hail price [low, high] in whole RM; drive_min excludes the pickup wait."""
    low = max(6, round(2.5 + 1.0 * km + 0.2 * drive_min))
    return [low, round(low * 1.7)]


def _ll(p):
    return [p[0], p[1]]


def _street_leg(mode, a, b, routed=None):
    """A walk or ehail leg from a to b. `routed` is a services.route result, or None for a
    straight-line estimate. Never mutates `routed` (results come from a shared cache)."""
    h = haversine_km(a, b)
    if routed:
        km, raw_min = routed["km"], float(routed["min"])
        path, ok = [list(p) for p in routed["path"]], True
    else:
        km = h * DETOUR
        raw_min = km / (WALK_KMH if mode == "walk" else CAR_KMH) * 60
        path, ok = [_ll(a), _ll(b)], False
    if mode == "walk":
        if h < TINY_WALK_KM:
            ok = True  # nothing worth routing
        return {"mode": "walk", "min": max(1, int(round(raw_min))), "km": round(km, 2),
                "rm": [0, 0], "routed": ok, "path": path, "from": _ll(a), "to": _ll(b)}
    return {"mode": "ehail", "min": max(1, int(round(raw_min + EHAIL_WAIT_MIN))),
            "km": round(km, 2), "rm": ehail_rm(km, raw_min), "routed": ok,
            "path": path, "from": _ll(a), "to": _ll(b)}


def _train_leg(rr, st_from, st_to):
    return {"mode": "train", "min": int(round(rr["min"])), "km": rr["km"], "fare": rr["fare"],
            "segments": rr["segments"], "from": [st_from["lat"], st_from["lon"]],
            "to": [st_to["lat"], st_to["lon"]],
            "from_station": st_from["name"], "to_station": st_to["name"]}


def _measure(legs, covered=None):
    """Option totals. `covered` maps leg index -> covered km."""
    covered = covered or {}
    walk = sum(l["km"] for l in legs if l["mode"] == "walk")
    cov = sum(covered.values())
    low = sum(l["rm"][0] for l in legs if l["mode"] == "ehail")
    high = sum(l["rm"][1] for l in legs if l["mode"] == "ehail")
    for l in legs:
        if l["mode"] == "train":
            low += l["fare"]
            high += l["fare"]
    return {"minutes": int(round(sum(l["min"] for l in legs))),
            "cost": [round(low, 1), round(high, 1)],
            "walk_km": round(walk, 2), "covered_km": round(cov, 2),
            "open_km": max(0.0, round(walk - cov, 2))}


def score(option, priority, wet):
    """Lower is better. wet = raining (or simulated) AND the user wants to keep dry."""
    mean_cost = (option["cost"][0] + option["cost"][1]) / 2
    penalty = RAIN_PENALTY_MIN_PER_KM * option["open_km"] if wet else 0
    return option["minutes"] + RM_PER_MIN[priority] * mean_cost + penalty


def _mean_cost(o):
    return (o["cost"][0] + o["cost"][1]) / 2


def _option_name(legs):
    names = []
    for l in legs:
        label = MODE_LABEL.get(l["mode"])
        if label and label not in names:
            names.append(label)
    if any(l["mode"] == "walk" for l in legs):
        names.append("Walk")
    return " + ".join(names)


def _local_now(now):
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Asia/Kuala_Lumpur")
    except Exception:
        tz = timezone(timedelta(hours=8))
    if now is None:
        return datetime.now(tz)
    if now.tzinfo is None:
        return now.replace(tzinfo=tz)
    return now.astimezone(tz)


def _why(options):
    """Compare the top option with the best other one; None if nothing worth saying."""
    if len(options) < 2:
        return None
    top, others = options[0], options[1:]
    if top["minutes"] > min(o["minutes"] for o in others):
        target = min(others, key=lambda o: o["minutes"])
    else:
        target = min(others, key=_mean_cost)
    parts = []
    diff = _mean_cost(top) - _mean_cost(target)
    money = math.floor(abs(diff) + 0.5)
    if money >= 1:
        parts.append(f"RM{money} cheaper" if diff < 0 else f"RM{money} more")
    dm = top["minutes"] - target["minutes"]
    if dm:
        parts.append(f"{-dm} min faster" if dm < 0 else f"{dm} min slower")
    dw = round(top["walk_km"] - target["walk_km"], 2)
    if abs(dw) >= 0.2:
        parts.append(f"{abs(dw):.1f} km less walking" if dw < 0 else f"{dw:.1f} km more walking")
    if not parts:
        return None
    return f"{', '.join(parts)} than {target['name']}"


def _badges(options):
    keys = (("Fastest", lambda o: o["minutes"]), ("Cheapest", _mean_cost),
            ("Least walking", lambda o: o["walk_km"]))
    for label, key in keys:
        best = min(key(o) for o in options)
        for o in options:
            if key(o) == best:
                o["badges"].append(label)


def plan(olat, olon, dlat, dlon, prefs, services=None):
    """Plan trips between two points. Returns the /api/plan JSON shape.

    Seam for Task 6: attach_reports(result, reports) will post-process this result."""
    if services is None:
        import services as _services  # lazy: avoids an import cycle
        services = _services
    priority = prefs.get("priority", "mix")
    walk_pref = prefs.get("walk", "some")
    mobility = prefs.get("mobility", False)
    use_train = prefs.get("train", True)
    use_ehail = prefs.get("ehail", True)
    o, d = (olat, olon), (dlat, dlon)
    deadline = _clock() + PLAN_DEADLINE_S

    # weather
    if prefs.get("simulate_rain"):
        weather = {"raining": True, "simulated": True, "known": True}
    else:
        r = services.rain_now(olat, olon)
        weather = {"raining": bool(r), "simulated": False, "known": r is not None}
    wet = bool(prefs.get("keep_dry", True) and weather["raining"])

    # 1. candidates, ranked on straight-line estimates. A spec is (mode, a, b) for a street
    #    leg or ("train", rail_route_result, from_station, to_station).
    def est(specs):
        legs = [_train_leg(s[1], s[2], s[3]) if s[0] == "train" else _street_leg(*s)
                for s in specs]
        return _measure(legs)

    candidates = [[("walk", o, d)]]
    if use_ehail:
        candidates.append([("ehail", o, d)])
    if use_train:
        origin_st = nearest_stations(olat, olon, 3)
        dest_st = nearest_stations(dlat, dlon, 3)
        rr_cache, best = {}, {}
        for os_ in origin_st:
            for ds in dest_st:
                if os_["stop_id"] == ds["stop_id"] or os_["name"] == ds["name"]:
                    continue
                key = (os_["stop_id"], ds["stop_id"])
                if key not in rr_cache:
                    rr_cache[key] = rail_route(*key)
                rr = rr_cache[key]
                if rr is None:
                    continue
                for pat in PATTERNS:
                    if "ehail" in pat and not use_ehail:
                        continue
                    ok = True
                    for mode, st in zip(pat, (os_, ds)):
                        limit = WALK_MAX_ACCESS_KM if mode == "walk" else EHAIL_MAX_ACCESS_KM
                        if st["est_km"] > limit:
                            ok = False
                    if not ok:
                        continue
                    sp, dp = (os_["lat"], os_["lon"]), (ds["lat"], ds["lon"])
                    specs = [(pat[0], o, sp), ("train", rr, os_, ds), (pat[1], dp, d)]
                    sc = score(est(specs), priority, wet)
                    if pat not in best or sc < best[pat][0]:
                        best[pat] = (sc, specs)
        candidates += [best[p][1] for p in PATTERNS if p in best]

    # 2 + 3. refine street legs with the router (final candidates only; identical endpoints
    # are routed once), then measure cover on walk legs.
    route_cache = {}

    def routed(mode, a, b):
        key = ("foot" if mode == "walk" else "car", tuple(a), tuple(b))
        if key not in route_cache:
            if _clock() > deadline:
                return None  # out of time: straight-line estimate (not cached)
            route_cache[key] = services.route(key[0], a, b)
        return route_cache[key]

    # A long walk-only trip is always filtered out by the walk limit when anything else
    # exists, so do not spend a router call on it.
    skip_walk_only = len(candidates) > 1 and haversine_km(o, d) > WALK_MAX_ACCESS_KM

    options = []
    for specs in candidates:
        legs, covered = [], {}
        for s in specs:
            if s[0] == "train":
                legs.append(_train_leg(s[1], s[2], s[3]))
                continue
            mode, a, b = s
            tiny = mode == "walk" and haversine_km(a, b) < TINY_WALK_KM
            skip = skip_walk_only and specs is candidates[0]
            leg = _street_leg(mode, a, b, None if tiny or skip else routed(mode, a, b))
            if mode == "walk":
                cov_km, cov_paths = (0.0, []) if tiny or skip else services.measure_cover(leg["path"])
                leg["covered_share"] = (
                    round(min(1.0, cov_km / leg["km"]), 2) if leg["km"] > 0 else 0.0)
                leg["covered_paths"] = cov_paths
                covered[len(legs)] = min(cov_km, leg["km"])
            legs.append(leg)
        options.append({"name": _option_name(legs), **_measure(legs, covered),
                        "over_limit": False, "badges": [], "why": None, "legs": legs})

    notices = []

    # 4. filter by walking limit
    limit = WALK_LIMITS[walk_pref]
    if mobility:
        limit = min(limit, MOBILITY_WALK_CAP)
    kept = [op for op in options if op["walk_km"] <= limit]
    if options and not kept:
        kept = options
        for op in kept:
            op["over_limit"] = True
        notices.append(NOTICE_OVER_LIMIT)
    options = kept
    if any(not l["routed"] for op in options for l in op["legs"] if l["mode"] != "train"):
        notices.insert(0, NOTICE_UNROUTED)
    if not options:
        notices.append(NOTICE_NONE)
    if mobility:
        notices.append(NOTICE_MOBILITY)
    if use_train and 0 <= _local_now(prefs.get("now")).hour < 6:
        notices.append(NOTICE_EARLY)

    # 5-7. rank, badges, why
    options.sort(key=lambda op: score(op, priority, wet))
    if options:
        _badges(options)
        options[0]["why"] = _why(options)

    return {"options": options, "notices": notices, "weather": weather,
            "walk_limit_km": limit}


# ---- Citizen reports on routes ----
NOTICE_REPORTS = "Someone reported a problem on part of a route. Check the map."
REPORT_NEAR_KM = 0.04
REPORT_PAD_DEG = 0.0005
MAX_ROUTE_REPORTS = 10


def walk_paths(result):
    """All walk-leg paths ([[lat, lon], ...]) of every option in a plan result."""
    return [leg["path"] for o in result.get("options", []) for leg in o.get("legs", [])
            if leg.get("mode") == "walk" and leg.get("path")]


def attach_reports(result, reports):
    """Set option["reports"] to the reports within 40 m of a walk leg (max 10)."""
    found_any = False
    for option in result.get("options", []):
        legs = []
        for leg in option.get("legs", []):
            path = leg.get("path")
            if leg.get("mode") != "walk" or not path:
                continue
            lats = [p[0] for p in path]
            lons = [p[1] for p in path]
            legs.append((path, min(lats) - REPORT_PAD_DEG, max(lats) + REPORT_PAD_DEG,
                         min(lons) - REPORT_PAD_DEG, max(lons) + REPORT_PAD_DEG))
        matched = []
        for rep in reports:
            for path, la0, la1, lo0, lo1 in legs:
                if not (la0 <= rep["lat"] <= la1 and lo0 <= rep["lon"] <= lo1):
                    continue
                if any(haversine_km((rep["lat"], rep["lon"]), (p[0], p[1])) <= REPORT_NEAR_KM
                       for p in path) or _near_segment(rep, path):
                    matched.append(rep)
                    break
            if len(matched) >= MAX_ROUTE_REPORTS:
                break
        option["reports"] = matched
        found_any = found_any or bool(matched)
    if found_any and NOTICE_REPORTS not in result.setdefault("notices", []):
        result["notices"].append(NOTICE_REPORTS)
    return result


def _near_segment(rep, path):
    """True if the report is within 40 m of any segment (local flat approximation)."""
    kx = 111.32 * math.cos(math.radians(rep["lat"]))
    ky = 110.57
    px, py = rep["lon"] * kx, rep["lat"] * ky
    for a, b in zip(path, path[1:]):
        ax, ay, bx, by = a[1] * kx, a[0] * ky, b[1] * kx, b[0] * ky
        dx, dy = bx - ax, by - ay
        d2 = dx * dx + dy * dy
        t = 0 if d2 == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / d2))
        if math.hypot(px - (ax + t * dx), py - (ay + t * dy)) <= REPORT_NEAR_KM:
            return True
    return False
