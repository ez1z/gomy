"""Gomy engine: rail graph, rail search and the trip planning pipeline."""
import csv
import heapq
import io
import math
import re
import statistics
import time
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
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
STEP_FREE_WALK_CAP = 0.6
ACCESS_HAZARD_MIN = 25
RM_PER_MIN = {"budget": 6.0, "mix": 2.0, "fastest": 0.5}   # minutes one ringgit is worth
# Walking is costly to the people Gomy serves, so each walking minute also counts extra
# minutes in the score, by the walk setting (mobility users weigh it most).
WALK_WEIGHT = {"little": 2.0, "some": 1.0, "lots": 0.4}
MOBILITY_WALK_WEIGHT = 3.0
TRANSFER_PENALTY_MIN = 4   # per change between vehicles (or train lines)
FEWER_CHANGES_PENALTY_MIN = 15  # extra per change for someone who asked for fewer changes
# Longest walk to or from one station or bus stop, by the walk setting. A station
# further than this is reached by bus or Grab/Bolt instead, never by a long walk.
ACCESS_WALK_KM = {"little": 0.5, "some": 1.0, "lots": 1.5}
# A walk-only trip longer than this is never offered while any other way exists.
WALK_ONLY_MAX_KM = {"little": 1.5, "some": 3.0, "lots": 5.0}
MOBILITY_WALK_ONLY_MAX_KM = 0.5
# When nothing fits the settings, a second pass allows these, and marks what each breaks.
RELAX_ACCESS_KM = 2.0
RELAX_MOBILITY_ACCESS_KM = 0.6
RELAX_BUS_ACCESS_KM = 1.0
OFF_MODE_PENALTY_MIN = 10
# Each way an option breaks the settings (a long walk to a station, a mode turned off)
# counts this many minutes against it, so the option that breaks the least comes first.
BREAK_PENALTY_MIN = 15
# A station this far away on foot is still walkable, but a feeder bus to it is offered too.
FEEDER_BUS_OVER_KM = 0.7
FEEDER_WALK_OK_MIN = 15   # a walk to a feeder bus up to this long is never called pointless
RELAX_WHEN_NOTHING_FITS = True  # score cost of using a mode the user turned off
TRAIN_STATIONS_EACH_END = 4
MAX_TRAIN_OPTIONS = 5
FEEDER_RIDES = 2          # feeder buses tried at each end of a train trip
SPECS_PER_PATTERN = 2     # spare train trips kept per way of reaching the stations
MAX_TRAIN_SPECS = 8       # train trips built and checked before ranking
ACCESS_ROUTED_SLACK = 1.35  # a routed walk may run this much past the cap before it is dropped
# A Grab/Bolt + train trip is only offered when it saves real money over Grab/Bolt alone.
HYBRID_MAX_COST_SHARE = 0.75
HYBRID_MIN_FASTER_MIN = 5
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

# ---- Trip weather (Open-Meteo hourly forecast and air quality) ----
# Penalties are minutes added to an option's score.
DOWNPOUR_PENALTY_MIN_PER_KM = 25     # walk, open km, only with keep_dry
STORM_PENALTY_MIN_PER_KM = 40        # walk, open km, always (safety)
EHAIL_WEATHER_SLOWDOWN = 0.3         # x leg minutes for a downpour or storm on a Grab/Bolt leg
HEAT_PENALTY_MIN_PER_KM = {"watch": 4, "warning": 10}   # x open km
HAZE_PENALTY_MIN_PER_KM = {"watch": 5, "warning": 12}   # x walk km (cover does not help)
# Thresholds per forecast hour.
RAIN_PROB_PCT = 50
RAIN_MM = 0.3
RAIN_SUPPORT_PCT = 35   # a wet weather code or a trace of rain counts only with this chance
RAIN_LIKELY_PCT = 60    # below this chance rain is "showers possible", not "rain likely"
DOWNPOUR_MM = 7.6
RAIN_CODES = set(range(51, 68)) | {80, 81, 82} | set(range(95, 100))
DOWNPOUR_CODES = {65, 67, 82}
STORM_CODES = set(range(95, 100))
HEAT_C = {"watch": 35, "warning": 40}      # apparent temperature, daytime only
UV_INDEX = {"watch": 8, "warning": 11}
AQI_US = {"watch": 101, "warning": 151}
GUST_KMH = {"watch": 50, "warning": 70}
SUN_MIN_OPEN_KM = 0.3          # no uv/heat hazard on walks with less open walking
WEATHER_CELL_DEG = 0.05        # forecast grid
MAX_WEATHER_CELLS = 6          # per plan; points past that use the nearest fetched cell
WEATHER_WORKERS = 6
MAX_OPTION_HAZARDS = 3
MAX_AREA_HAZARDS = 4
WHY_WEATHER_MIN = 5            # penalty gap (min) worth a mention in the "why" line
NO_TRIP_WINDOW_MIN = 60        # area window when there is no option
HAZARD_ORDER = ("storm", "downpour", "rain", "haze", "heat", "wind", "uv")  # most severe first
EXPOSED = {"walk": set(HAZARD_ORDER), "ehail": {"downpour", "storm"}, "train": set(), "bus": set()}
SIM_RAIN_HOUR = {"precip": 2.0, "prob": 100, "code": 63, "feels": None, "uv": None,
                 "gust": None, "is_day": None}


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
NOTICE_RELAXED = "Nothing fits your settings, so these are the closest ways. Each one says what it breaks."
NOTICE_NONE = "No route found with these choices. Allow Grab/Bolt or more walking."
NOTICE_MOBILITY = "Stairs, lifts and kerbs are not checked yet. Gomy only keeps walking short."
NOTICE_ACCESS_UNVERIFIED = "Step-free access is not verified. Gomy avoids known steps and narrow or uneven paths where it can."
NOTICE_ACCESS_HAZARD = "Some routes include known steps or uneven surfaces. Check before you travel."
NOTICE_EARLY = "Rapid KL trains run about 6am to midnight, so they may be closed now."
NOTICE_BUS_LOADING = "Bus times for this area are still loading. Gomy will add buses here as soon as they are ready."
NOTICE_BUS_FAILED = "Bus times could not be loaded right now, so buses are left out."
NOTICE_TRAINS_CLOSED = "Trains are closed at this hour (they run about 6am to midnight), so train routes are left out."
TRAIN_CLOSED_HOURS = (0, 6)    # KL hours with no Rapid KL rail service
_clock = time.monotonic
MODE_LABEL = {"ehail": "Grab/Bolt", "train": "Train", "bus": "Bus"}
BUS_FARE_ESTIMATE = (1.0, 3.0)   # RM, when the bus feed publishes no fares
MAX_BUS_OPTIONS = 3
BUS_MAX_ACCESS_KM = 1.0
BUS_MAX_WAIT_MIN = 45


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


def _bus_leg(ride, wait_min=None, board_ts=None):
    """A bus leg; `wait_min` (minutes at the stop) and `board_ts` (the bus caught) replace
    the feed-time estimate once the legs before the stop are known."""
    wait = ride["wait_min"] if wait_min is None else wait_min
    board_ts = ride["board_ts"] if board_ts is None else board_ts
    fare = ride.get("fare")
    est = fare is None
    rm = list(BUS_FARE_ESTIMATE) if est else [fare, fare]
    path = ride["path"]
    return {"mode": "bus", "min": int(round(wait + ride["ride_min"])),
            "wait_min": int(round(wait)), "ride_min": int(round(ride["ride_min"])),
            "km": round(path_length_km(path), 2), "rm": rm, "fare_estimated": est,
            "board_ts": board_ts, "board_at": _iso(board_ts),
            "operator": ride["operator"],
            "route": ride["route"], "route_long": ride.get("route_long", ""),
            "n_stops": ride["n_stops"],
            "segments": [{"line": ride["route"], "color": ride["color"],
                          "from": ride["from_stop"], "to": ride["to_stop"], "path": path}],
            "from": ride["from"], "to": ride["to"],
            "from_station": ride["from_stop"], "to_station": ride["to_stop"]}


def _measure(legs, covered=None):
    """Option totals. `covered` maps leg index -> covered km."""
    covered = covered or {}
    walk = sum(l["km"] for l in legs if l["mode"] == "walk")
    cov = sum(covered.values())
    low = sum(l["rm"][0] for l in legs if l["mode"] in ("ehail", "bus"))
    high = sum(l["rm"][1] for l in legs if l["mode"] in ("ehail", "bus"))
    for l in legs:
        if l["mode"] == "train":
            low += l["fare"]
            high += l["fare"]
    return {"minutes": int(round(sum(l["min"] for l in legs))),
            "cost": [round(low, 1), round(high, 1)],
            "walk_km": round(walk, 2), "covered_km": round(cov, 2),
            "open_km": max(0.0, round(walk - cov, 2))}


def walk_weight(walk="some", mobility=False):
    return MOBILITY_WALK_WEIGHT if mobility else WALK_WEIGHT.get(walk, WALK_WEIGHT["some"])


def changes(option):
    """Number of changes between vehicles, counting train line changes."""
    rides = 0
    for leg in option.get("legs", ()):
        if leg["mode"] == "train":
            rides += max(1, len(leg.get("segments") or ()))
        elif leg["mode"] in ("bus", "ehail"):
            rides += 1
    return max(0, rides - 1)


def score(option, priority, walk="some", mobility=False, fewer_changes=False):
    """Lower is better: minutes, money by priority, walking by the walk setting, changes
    (weighed far more for someone who asked for fewer), and weather
    (option["weather_penalty"] minutes)."""
    per_change = TRANSFER_PENALTY_MIN + (FEWER_CHANGES_PENALTY_MIN if fewer_changes else 0)
    mean_cost = (option["cost"][0] + option["cost"][1]) / 2
    walk_min = option.get("walk_km", 0) / WALK_KMH * 60
    return (option["minutes"] + RM_PER_MIN[priority] * mean_cost
            + walk_weight(walk, mobility) * walk_min
            + per_change * changes(option)
            + OFF_MODE_PENALTY_MIN * len(option.get("off_modes", ()))
            + BREAK_PENALTY_MIN * len(option.get("breaks", ()))
            + option.get("weather_penalty", 0)
            + option.get("access_penalty", 0))


OFF_MODE_TEXT = {"ehail": "Uses Grab/Bolt, which you turned off",
                 "train": "Uses the train, which you turned off",
                 "bus": "Uses a bus, which you turned off"}


def _pointless_feeder(option):
    """A bus to a train that is a long walk away and takes over twice as long to walk to
    as it rides: walking to the station is about as good, so it only adds a change."""
    legs = option["legs"]
    for i, leg in enumerate(legs):
        if (leg["mode"] == "bus" and 0 < i and legs[i - 1]["mode"] == "walk"
                and any(l["mode"] == "train" for l in legs[i + 1:])
                and legs[i - 1]["min"] > max(FEEDER_WALK_OK_MIN, 2 * leg.get("ride_min", leg["min"]))):
            return True
    return False


def _spec_key(specs):
    out = []
    for s in specs:
        if s[0] == "train":
            out.append(("train", s[2]["stop_id"], s[3]["stop_id"]))
        elif s[0] == "bus":
            out.append(("bus", s[1].get("route"), tuple(s[1].get("from", ())), tuple(s[1].get("to", ()))))
        else:
            out.append((s[0], tuple(round(x, 5) for x in s[1]), tuple(round(x, 5) for x in s[2])))
    return tuple(out)


def _breaks(option, limit, cap, off_modes):
    """Short reasons an option falls outside the traveller's settings."""
    out = [OFF_MODE_TEXT[m] for m in off_modes if m in OFF_MODE_TEXT]
    longest = max((l["km"] for l in option["legs"] if l["mode"] == "walk"), default=0)
    if len(option["legs"]) > 1 and longest > cap * ACCESS_ROUTED_SLACK:
        out.append(f"{_km_text(longest)} walk to a stop or station")
    elif option["walk_km"] > limit:
        out.append(f"{_km_text(option['walk_km'])} walk in all")
    return out


def _km_text(km):
    return f"{round(km * 1000, -1):.0f} m" if km < 1 else f"{km:.1f} km"


def _mean_cost(o):
    return (o["cost"][0] + o["cost"][1]) / 2


def _option_name(legs):
    names = []
    for l in legs:
        label = MODE_LABEL.get(l["mode"])
        if l["mode"] == "bus":
            label = f"Bus {l['route']}"
        if label and label not in names:
            names.append(label)
    if any(l["mode"] == "walk" for l in legs):
        names.append("Walk")
    return " + ".join(names)


def _kl_tz():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("Asia/Kuala_Lumpur")
    except Exception:
        return timezone(timedelta(hours=8))


KL_TZ = _kl_tz()


def _kl_now():
    """Current KL time. Tests replace this to pin "now"."""
    return datetime.now(KL_TZ)


def _local_now(now):
    """`now` as an aware KL datetime: naive values are KL time, None means now."""
    if now is None:
        return _kl_now()
    if now.tzinfo is None:
        return now.replace(tzinfo=KL_TZ)
    return now.astimezone(KL_TZ)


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
    if target.get("weather_penalty", 0) - top.get("weather_penalty", 0) >= WHY_WEATHER_MIN:
        parts.append("less time out in the weather")
    if not parts:
        return None
    return f"{', '.join(parts)} than {target['name']}"


def _dominated(b, a):
    """True when option a is at least as good as b on time, cost, walking and exposed
    walking, and strictly better on one of them, so b is never worth showing."""
    pairs = ((a["minutes"], b["minutes"]), (_mean_cost(a), _mean_cost(b)),
             (a["walk_km"], b["walk_km"]), (a.get("open_km", 0), b.get("open_km", 0)),
             (a.get("weather_penalty", 0), b.get("weather_penalty", 0)))
    eps = 1e-6
    return (all(x <= y + eps for x, y in pairs)
            and any(x < y - eps for x, y in pairs))


def drop_dominated(options):
    return [b for b in options
            if not any(a is not b and _dominated(b, a) for a in options)]


def _access_ok(option, max_km):
    """No walk to or from a vehicle is longer than max_km (a walk-only trip is judged by
    the total walking limit alone)."""
    legs = option["legs"]
    if len(legs) < 2:
        return True
    return all(l["km"] <= max_km for l in legs if l["mode"] == "walk")


def _drop_pointless_hybrids(options):
    """Drop a Grab/Bolt + train or bus trip that costs nearly as much as Grab/Bolt door to
    door without being clearly faster: nobody wants to pay for a ride and still change."""
    direct = next((o for o in options if [l["mode"] for l in o["legs"]] == ["ehail"]), None)
    if direct is None:
        return options
    out = []
    for o in options:
        modes = {l["mode"] for l in o["legs"]}
        if (o is not direct and "ehail" in modes and modes & {"train", "bus"}
                and _mean_cost(o) >= HYBRID_MAX_COST_SHARE * _mean_cost(direct)
                and o["minutes"] > direct["minutes"] - HYBRID_MIN_FASTER_MIN):
            continue
        out.append(o)
    return out


def _one_per_name(options):
    """Keep the best of options that read the same (e.g. two Train + Walk trips)."""
    seen, out = set(), []
    for o in options:
        if o["name"] in seen:
            continue
        seen.add(o["name"])
        out.append(o)
    return out


def _boards_train_when_closed(option, depart_ts):
    t = depart_ts
    for leg in option["legs"]:
        if leg["mode"] == "train":
            hour = datetime.fromtimestamp(t, KL_TZ).hour
            return TRAIN_CLOSED_HOURS[0] <= hour < TRAIN_CLOSED_HOURS[1]
        t += 60 * leg["min"]
    return False


def _badges(options):
    """Mark the best option(s) on time, cost and walking. With a single option there is
    nothing to compare, so it gets no badge."""
    if len(options) < 2:
        return
    keys = (("Fastest", lambda o: o["minutes"]), ("Cheapest", _mean_cost),
            ("Least walking", lambda o: o["walk_km"]))
    for label, key in keys:
        best = min(key(o) for o in options)
        for o in options:
            if key(o) == best:
                o["badges"].append(label)


# ---- Trip weather ----
NOTICE_EARLY_THEN = "Rapid KL trains run about 6am to midnight, so they may be closed then."
_LEVEL_RANK = {"watch": 1, "warning": 2}
KEEP_UPPER = {"KL", "KLCC", "LRT", "MRT", "BRT", "KTM", "UM", "TRX", "PPR", "IOI", "KPJ", "USJ",
              "SS", "PJ", "PWTC", "UITM", "UPM", "UOB", "CBP", "SA"}


def _half_up(x):
    return int(math.floor(x + 0.5))


def station_name(s):
    """'PASAR SENI' -> 'Pasar Seni', same rules as the web app's stationName."""
    def word(m):
        t = m.group(0)
        up = t.upper()
        if up in KEEP_UPPER or re.search(r"\d", t):
            return up
        return t[:1].upper() + t[1:].lower()
    return re.sub(r"[^\s-]+", word, " ".join(str(s or "").split()))


def distance_text(km):
    """'600 m' below 1 km (10 m steps), else '1.2 km'."""
    m = _half_up(km * 1000 / 10) * 10
    return f"{m} m" if m < 1000 else f"{_half_up(km * 10) / 10:.1f} km"


def clock_label(ts):
    """Unix time -> KL '5:40pm' / '6pm', rounded to 5 minutes."""
    dt = datetime.fromtimestamp(_half_up(ts / 300) * 300, KL_TZ)
    h12 = dt.hour % 12 or 12
    suffix = "am" if dt.hour < 12 else "pm"
    return f"{h12}{suffix}" if dt.minute == 0 else f"{h12}:{dt.minute:02d}{suffix}"


def _iso(ts):
    return datetime.fromtimestamp(ts, KL_TZ).isoformat(timespec="seconds")


def _walk_target(legs, i):
    nxt = legs[i + 1] if i + 1 < len(legs) else None
    if nxt is None:
        return "your destination"
    if nxt["mode"] in ("train", "bus"):
        st = nxt.get("from_station") or (nxt.get("segments") or [{}])[0].get("from")
        return station_name(st) if st else "the station"
    if nxt["mode"] == "ehail":
        return "the pickup point"
    return "your destination"


def _weather_cell(p):
    g = WEATHER_CELL_DEG
    return (round(round(p[0] / g) * g, 4), round(round(p[1] / g) * g, 4))


def _level(value, thresholds):
    if value is None:
        return None
    if value >= thresholds["warning"]:
        return "warning"
    if value >= thresholds["watch"]:
        return "watch"
    return None


def _hour_hazards(f, a):
    """{kind: (level, value)} for one forecast row `f` and air row `a` (either may be None)."""
    out = {}
    if f:
        code, mm, prob = f.get("code"), f.get("precip"), f.get("prob")
        # the weather code and amount come from one model run and the chance from many,
        # so a drizzle code at a 13% chance is not called rain
        backed = prob is None or prob >= RAIN_SUPPORT_PCT
        if code in STORM_CODES and backed:
            out["storm"] = ("warning", None)
        if (mm is not None and mm >= DOWNPOUR_MM) or (code in DOWNPOUR_CODES and backed):
            out["downpour"] = ("warning", mm)
        if ((prob is not None and prob >= RAIN_PROB_PCT)
                or (backed and ((mm is not None and mm >= RAIN_MM) or code in RAIN_CODES))):
            out["rain"] = ("watch", prob)  # the value is the chance (None when unknown)
        for kind, key, th in (("heat", "feels", HEAT_C), ("uv", "uv", UV_INDEX),
                              ("wind", "gust", GUST_KMH)):
            if kind == "heat" and not f.get("is_day"):
                continue
            lv = _level(f.get(key), th)
            if lv:
                out[kind] = (lv, f[key])
    if a:
        lv = _level(a.get("aqi"), AQI_US)
        if lv:
            out["haze"] = (lv, a["aqi"])
    return out


def _merge_hour(parts):
    """Combine one hour's hazards from several cells: worst level and value per kind, then a
    storm hides downpour and rain, and a downpour hides rain."""
    out = {}
    for d in parts:
        for kind, (lv, val) in d.items():
            if kind in out:
                lv0, val0 = out[kind]
                lv = lv if _LEVEL_RANK[lv] >= _LEVEL_RANK[lv0] else lv0
                val = val0 if val is None else (val if val0 is None else max(val, val0))
            out[kind] = (lv, val)
    if "storm" in out:
        out.pop("downpour", None)
        out.pop("rain", None)
    if "downpour" in out:
        out.pop("rain", None)
    return out


def _by_hour(rows):
    out = {}
    for r in rows or ():
        t = r.get("t") if isinstance(r, dict) else None
        if isinstance(t, (int, float)) and not isinstance(t, bool):
            out[int(t) - int(t) % 3600] = r
    return out


def _safe_call(fn, cell):
    try:
        return fn(cell[0], cell[1])
    except Exception:
        return None


class _TripWeather:
    """Forecast and air-quality cells fetched for one plan (at most MAX_WEATHER_CELLS)."""

    def __init__(self, services, simulated):
        self.simulated = simulated
        self._fc_fn = None if simulated else getattr(services, "forecast", None)
        self._aq_fn = None if simulated else getattr(services, "air_quality", None)
        self.fc, self.aq = {}, {}   # cell -> {hour_start_unix: row}; {} when unknown

    def fetch(self, points):
        cells = []
        for p in points:
            c = _weather_cell(p)
            if c not in self.fc and c not in cells:
                cells.append(c)
        cells = cells[:max(0, MAX_WEATHER_CELLS - len(self.fc))]
        for c in cells:
            self.fc[c], self.aq[c] = {}, {}
        jobs = [(store, fn, c) for c in cells
                for store, fn in ((self.fc, self._fc_fn), (self.aq, self._aq_fn)) if fn]
        if not jobs:
            return
        with ThreadPoolExecutor(max_workers=min(WEATHER_WORKERS, len(jobs))) as ex:
            futures = [(store, c, ex.submit(_safe_call, fn, c)) for store, fn, c in jobs]
        for store, c, fut in futures:
            store[c] = _by_hour(fut.result())

    @property
    def known(self):
        return self.simulated or any(self.fc.values())

    @staticmethod
    def _nearest(store, cell):
        if store.get(cell):
            return store[cell]
        have = [c for c, rows in store.items() if rows]
        if not have:
            return {}
        return store[min(have, key=lambda c: haversine_km(c, cell))]

    def hours(self, points, start, end):
        """[(hour_start, {kind: (level, value)})] for every hour overlapping [start, end)."""
        out = []
        h = start - start % 3600
        while h < end:
            parts = []
            for p in points:
                if self.simulated:
                    f, a = SIM_RAIN_HOUR, None
                else:
                    c = _weather_cell(p)
                    f, a = self._nearest(self.fc, c).get(h), self._nearest(self.aq, c).get(h)
                parts.append(_hour_hazards(f, a))
            out.append((h, _merge_hour(parts)))
            h += 3600
        return out


def _first_worst(hours, start, allowed):
    """{kind: (level, at, value)}: the most severe hour per kind, earliest on ties.
    `at` is when the traveller meets it (the hour start, or `start` if later)."""
    best = {}
    for h, kinds in hours:
        for kind, (lv, val) in kinds.items():
            if kind in allowed and (kind not in best
                                    or _LEVEL_RANK[lv] > _LEVEL_RANK[best[kind][0]]):
                best[kind] = (lv, max(h, start), val)
    return best


def _aqi_word(aqi):
    if aqi >= 301:
        return "hazardous"
    if aqi >= 201:
        return "very unhealthy"
    if aqi >= AQI_US["warning"]:
        return "unhealthy"
    return "unhealthy for sensitive groups"


def _rain_likely(prob):
    """A "rain" hour is called likely only at a high chance (or when the chance is unknown)."""
    return prob is None or prob >= RAIN_LIKELY_PCT


def _hazard_text(kind, level, at, value, ctx=None):
    """Hazard sentence. ctx: None for the area, {"mode": "ehail"}, or a walk
    {"mode": "walk", "km", "covered_km", "target"}."""
    t = clock_label(at)
    mode = (ctx or {}).get("mode")
    walk = ctx if mode == "walk" else None
    if mode == "ehail" or (kind == "downpour" and not walk):
        lead = "Heavy rain around" if kind == "downpour" else "Thunderstorm likely around"
        return f"{lead} {t}. Roads may flood and rides may be slow."
    if kind == "storm":
        return f"Thunderstorm likely around {t}. Avoid open walks and shelter indoors if you hear thunder."
    if kind in ("rain", "downpour"):
        lead = ("Heavy rain" if kind == "downpour" else "Rain likely" if _rain_likely(value)
                else f"Showers possible ({_half_up(value)}%)")
        if not walk:
            return f"{lead} around {t}."
        text = f"{lead} around {t} on your {distance_text(walk['km'])} walk to {walk['target']}."
        if _half_up(walk["covered_km"] * 100) > 0:
            text += f" {distance_text(walk['covered_km'])} of it is covered."
        if kind == "downpour":
            text += " Streets may flood."
        return text
    on_walk = f" on your {distance_text(walk['km'])} walk" if walk else ""
    if kind == "heat":
        advice = "Bring water." if level == "watch" else "Bring water and rest in the shade."
        return f"Feels like {_half_up(value)}°C around {t}{on_walk}. {advice}"
    if kind == "uv":
        word = "very high" if level == "watch" else "extreme"
        return f"UV is {word} ({_half_up(value)}) around {t}. Cover up " + (
            "on the walk." if walk else "outdoors.")
    if kind == "haze":
        return (f"Air quality is {_aqi_word(value)} (AQI {_half_up(value)}) around {t}. "
                "Consider a mask " + ("for the walk." if walk else "outdoors."))
    lead = "Strong" if level == "watch" else "Very strong"
    return f"{lead} gusts up to {_half_up(value)} km/h around {t}."


def _summary(area):
    """One line for the area: the most severe kind wins."""
    kind = next((k for k in HAZARD_ORDER if k in area), None)
    if kind is None:
        return "Dry for your trip"
    lv, at, val = area[kind]
    t = clock_label(at)
    if kind == "storm":
        return f"Thunderstorm likely around {t}"
    if kind == "downpour":
        return f"Heavy rain likely around {t}"
    if kind == "rain":
        if _rain_likely(val):
            return f"Rain likely from about {t}"
        return f"Showers possible from about {t} ({_half_up(val)}% chance)"
    if kind == "haze":
        return f"Hazy: AQI {_half_up(val)}"
    if kind == "heat":
        return f"Hot: feels like {_half_up(val)}°C"
    if kind == "wind":
        return f"Windy: gusts up to {_half_up(val)} km/h"
    return f"UV is {'very high' if lv == 'watch' else 'extreme'} ({_half_up(val)})"


def _hazard_sort_key(h):
    return (-_LEVEL_RANK[h["level"]], h["at"], HAZARD_ORDER.index(h["kind"]))


def _leg_weather(leg, found, ctx, keep_dry):
    """(hazards, penalty minutes) for one leg from _first_worst output."""
    hazards, penalty = [], 0.0
    walk = leg["mode"] == "walk"
    open_km = max(0.0, leg["km"] - ctx.get("covered_km", 0.0)) if walk else 0.0
    for kind, (lv, at, val) in found.items():
        if walk and kind in ("uv", "heat") and open_km < SUN_MIN_OPEN_KM:
            continue
        hazards.append({"kind": kind, "level": lv, "at": _iso(at),
                        "text": _hazard_text(kind, lv, at, val, ctx)})
        if walk:
            penalty += {
                "rain": RAIN_PENALTY_MIN_PER_KM * open_km if keep_dry else 0,
                "downpour": DOWNPOUR_PENALTY_MIN_PER_KM * open_km if keep_dry else 0,
                "storm": STORM_PENALTY_MIN_PER_KM * open_km,
                "heat": HEAT_PENALTY_MIN_PER_KM[lv] * open_km,
                "haze": HAZE_PENALTY_MIN_PER_KM[lv] * leg["km"],
            }.get(kind, 0)
        elif kind in ("downpour", "storm"):
            penalty += EHAIL_WEATHER_SLOWDOWN * leg["min"]
    hazards.sort(key=_hazard_sort_key)
    return hazards, penalty


def _apply_weather(options, wx, depart_ts, leg_cover, keep_dry):
    """Set leg start/end/hazards and option arrive/hazards/weather_penalty in place."""
    spans = {}
    for op in options:
        t = depart_ts
        for leg in op["legs"]:
            spans[id(leg)] = (t, t + 60 * leg["min"])
            leg["start"], leg["end"] = _iso(t), _iso(t + 60 * leg["min"])
            leg["hazards"] = []
            t += 60 * leg["min"]
        op["arrive"] = _iso(t)
        op["hazards"], op["weather_penalty"] = [], 0.0

    def exposed(leg):
        return EXPOSED[leg["mode"]] and not (leg["mode"] == "walk" and leg["km"] < TINY_WALK_KM)

    wx.fetch([p for op in options for leg in op["legs"] if exposed(leg)
              for p in (leg["from"], leg["to"])])
    if not wx.known:
        return
    for op in options:
        penalty, all_hz = 0.0, []
        for i, leg in enumerate(op["legs"]):
            if not exposed(leg):
                continue
            start, end = spans[id(leg)]
            found = _first_worst(wx.hours([leg["from"], leg["to"]], start, end), start,
                                 EXPOSED[leg["mode"]])
            ctx = {"mode": leg["mode"]}
            if leg["mode"] == "walk":
                ctx.update(km=leg["km"], covered_km=leg_cover.get(id(leg), 0.0),
                           target=_walk_target(op["legs"], i))
            leg["hazards"], p = _leg_weather(leg, found, ctx, keep_dry)
            penalty += p
            all_hz += leg["hazards"]
        seen = set()
        for h in sorted(all_hz, key=_hazard_sort_key):
            if h["kind"] not in seen and len(op["hazards"]) < MAX_OPTION_HAZARDS:
                seen.add(h["kind"])
                op["hazards"].append(h)
        op["weather_penalty"] = round(penalty, 1)


def _area_weather(wx, o, d, start, end):
    """weather.level / summary / hazards for origin + destination over [start, end)."""
    if not wx.known:
        return {"level": "ok", "summary": None, "hazards": []}
    area = _first_worst(wx.hours([o, d], start, end), start, set(HAZARD_ORDER))
    kinds = [k for k in HAZARD_ORDER if k in area][:MAX_AREA_HAZARDS]
    hazards = [{"kind": k, "level": area[k][0], "at": _iso(area[k][1]),
                "text": _hazard_text(k, area[k][0], area[k][1], area[k][2])} for k in kinds]
    level = "ok"
    if hazards:
        level = max((h["level"] for h in hazards), key=_LEVEL_RANK.get)
    return {"level": level, "summary": _summary(area), "hazards": hazards}


def plan(olat, olon, dlat, dlon, prefs, services=None):
    """Plan trips between two points. Returns the /api/plan JSON shape.

    Seam for Task 6: attach_reports(result, reports) will post-process this result."""
    if services is None:
        import services as _services  # lazy: avoids an import cycle
        services = _services
    priority = prefs.get("priority", "mix")
    walk_pref = prefs.get("walk", "some")
    mobility = prefs.get("mobility", False)
    step_free = prefs.get("step_free", False)
    fewer_changes = bool(prefs.get("fewer_changes", False))
    use_train = prefs.get("train", True)
    use_ehail = prefs.get("ehail", True)
    use_bus = prefs.get("bus", True)
    keep_dry = prefs.get("keep_dry", True)
    simulated = bool(prefs.get("simulate_rain"))
    o, d = (olat, olon), (dlat, dlon)
    deadline = _clock() + PLAN_DEADLINE_S

    # departure: prefs["depart"] (None = now); prefs["now"] pins "now" for tests
    depart_is_now = prefs.get("depart") is None
    depart = _local_now(prefs.get("now") if depart_is_now else prefs["depart"])
    depart = depart.replace(second=0, microsecond=0)
    depart_ts = int(depart.timestamp())

    # weather at the start, at departure time (origin and destination cells)
    wx = _TripWeather(services, simulated)
    wx.fetch([o, d])
    start_kinds = wx.hours([o], depart_ts, depart_ts + 1)[0][1]
    wet_start = wx.known and bool({"rain", "downpour", "storm"} & set(start_kinds))
    wet = bool(keep_dry and wet_start)  # even a moderate chance favours drier routes
    # "raining" (shown to people and the trip helper) only when rain is really likely
    raining = wx.known and bool({"downpour", "storm"} & set(start_kinds)
                                or ("rain" in start_kinds and _rain_likely(start_kinds["rain"][1])))

    # 1. candidates, ranked on straight-line estimates. A spec is (mode, a, b) for a street
    #    leg or ("train", rail_route_result, from_station, to_station).
    def est(specs):
        legs = [_train_leg(s[1], s[2], s[3]) if s[0] == "train"
                else _bus_leg(s[1]) if s[0] == "bus" else _street_leg(*s)
                for s in specs]
        m = _measure(legs)
        m["weather_penalty"] = RAIN_PENALTY_MIN_PER_KM * m["open_km"] if wet else 0
        return m

    cap = MOBILITY_WALK_CAP if mobility else ACCESS_WALK_KM.get(walk_pref, ACCESS_WALK_KM["some"])
    bus_fn = getattr(services, "bus_rides", None)
    bus_state = None
    if bus_fn is not None:
        state_of = getattr(services, "bus_area_state", None)
        wait_ready = getattr(services, "bus_wait_ready", None)
        try:
            if wait_ready is not None:
                wait_ready([o, d])  # a cold start may still be loading the timetables
            bus_state = state_of([o, d]) if state_of else None
        except Exception:
            bus_state = None

    def rides_between_any(a, b, at_ts):
        try:
            return bus_fn(a, b, at_ts, RELAX_BUS_ACCESS_KM, MAX_BUS_OPTIONS) or []
        except Exception:
            return []

    def rank(specs):
        return score({**est(specs), "legs": [{"mode": s[0]} for s in specs]},
                     priority, walk_pref, mobility, fewer_changes)

    def gather(cap, with_train, with_ehail, with_bus, bus_access, any_end=False):
        """Candidate spec lists. any_end lets a ride or bus reach a station at an end that
        also has one within walking reach (the relaxed pass)."""
        def rides_between(a, b, at_ts, limit):
            try:
                return bus_fn(a, b, at_ts, bus_access, limit) or []
            except Exception:
                return []

        candidates = [[("walk", o, d)]]
        if with_ehail:
            candidates.append([("ehail", o, d)])
        if with_train:
            origin_st = nearest_stations(olat, olon, TRAIN_STATIONS_EACH_END)
            dest_st = nearest_stations(dlat, dlon, TRAIN_STATIONS_EACH_END)
            # Reach a station on foot only within the walk cap. Grab/Bolt or a bus covers the
            # first or last mile only at an end where no station is within walking reach.
            o_walkable = any(st["est_km"] <= cap for st in origin_st) and not any_end
            d_walkable = any(st["est_km"] <= cap for st in dest_st) and not any_end
            bus_cache = {}

            def feeder_bus(a, b, at_ts, key):
                if key not in bus_cache:
                    found = rides_between(a, b, at_ts, FEEDER_RIDES)
                    for r in found:
                        r["_query"] = (a, b)  # to look again if the bus is missed
                    bus_cache[key] = found
                return bus_cache[key]

            def access(st, end, at_ts):
                """(mode, spec-or-None) ways to cover one end of a train trip."""
                pt = (st["lat"], st["lon"])
                ways = []
                if st["est_km"] <= cap:
                    ways.append("walk")
                walkable = o_walkable if end == "o" else d_walkable
                if not walkable and st["est_km"] <= EHAIL_MAX_ACCESS_KM and with_ehail:
                    ways.append("ehail")
                # a feeder bus where no station is walkable, or where the walk is long
                if with_bus and st["est_km"] <= EHAIL_MAX_ACCESS_KM and (
                        not walkable or st["est_km"] > FEEDER_BUS_OVER_KM):
                    if end == "o":
                        found = feeder_bus(o, pt, depart_ts, ("o", st["stop_id"]))
                    else:
                        found = feeder_bus(pt, d, at_ts, ("d", st["stop_id"], at_ts // 600))
                    ways += [("bus", ride) for ride in found]
                return ways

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
                    sp, dp = (os_["lat"], os_["lon"]), (ds["lat"], ds["lon"])
                    for wa in access(os_, "o", depart_ts):
                        if isinstance(wa, tuple):
                            ra = wa[1]
                            head = [("walk", o, tuple(ra["from"])), ("bus", ra),
                                    ("walk", tuple(ra["to"]), sp)]
                        else:
                            head = [(wa, o, sp)]
                        # a bus at the far end is looked up for when this way of
                        # starting really reaches that station, so its wait holds
                        at_dest_station = depart_ts + 60 * int(
                            est(head)["minutes"] + rr["min"])
                        for wb in access(ds, "d", at_dest_station):
                            if isinstance(wb, tuple):
                                rb = wb[1]
                                tail = [("walk", dp, tuple(rb["from"])), ("bus", rb),
                                        ("walk", tuple(rb["to"]), d)]
                            else:
                                tail = [(wb, dp, d)]
                            specs = head + [("train", rr, os_, ds)] + tail
                            pat = (wa if isinstance(wa, str) else "bus",
                                   wb if isinstance(wb, str) else "bus")
                            # the best per pattern and set of buses, so a spare with other
                            # buses is at hand when the best one misses its bus
                            buses = tuple(x[1]["route"] for x in specs if x[0] == "bus")
                            by_bus = best.setdefault(pat, {})
                            sc = rank(specs)
                            if buses not in by_bus or sc < by_bus[buses][0]:
                                by_bus[buses] = (sc, len(by_bus), specs)
            per_pat = [sorted(v.values(), key=lambda x: x[:2])[:SPECS_PER_PATTERN]
                       for v in best.values()]
            firsts = sorted((v[0] for v in per_pat), key=lambda x: x[:2])[:MAX_TRAIN_OPTIONS]
            spares = sorted((x for v in per_pat for x in v[1:]), key=lambda x: x[:2])
            train_specs = (firsts + spares)[:MAX_TRAIN_SPECS]
            candidates += [specs for _, _, specs in train_specs]
        if with_bus:
            for ride in rides_between(o, d, depart_ts, MAX_BUS_OPTIONS):
                candidates.append([("walk", o, tuple(ride["from"])), ("bus", ride),
                                   ("walk", tuple(ride["to"]), d)])
        return candidates

    candidates = gather(cap, use_train, use_ehail, use_bus and bus_fn is not None,
                        min(BUS_MAX_ACCESS_KM, cap))

    # 2 + 3. refine street legs with the router (final candidates only; identical endpoints
    # are routed once), then measure cover on walk legs.
    route_cache = {}
    leg_cover = {}  # id(walk leg) -> covered km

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

    def build(specs, skip):
        legs, covered = [], {}
        for s in specs:
            if s[0] == "train":
                legs.append(_train_leg(s[1], s[2], s[3]))
                continue
            if s[0] == "bus":
                # wait from when the legs before reach the stop to the first timetabled
                # bus still to come (a later one when the walk runs longer than estimated)
                at_stop = depart_ts + 60 * sum(l["min"] for l in legs)
                times = s[1].get("board_options") or [s[1]["board_ts"]]
                board = next((t for t in times if t >= at_stop), None)
                if board is None and s[1].get("_query") and legs:
                    # the listed buses were looked up for an earlier arrival: ask again
                    # for the same bus from the same stop
                    leave = depart_ts + 60 * sum(l["min"] for l in legs[:-1])
                    again = next((r for r in rides_between_any(*s[1]["_query"], leave)
                                  if r["route"] == s[1]["route"] and r["from"] == s[1]["from"]), None)
                    if again is not None:
                        board = next((t for t in again.get("board_options") or [again["board_ts"]]
                                      if t >= at_stop), None)
                if board is None or (board - at_stop) / 60 > BUS_MAX_WAIT_MIN:
                    return None  # every listed bus is missed or too far off
                legs.append(_bus_leg(s[1], (board - at_stop) / 60, board))
                continue
            mode, a, b = s
            tiny = mode == "walk" and haversine_km(a, b) < TINY_WALK_KM
            leg = _street_leg(mode, a, b, None if tiny or skip else routed(mode, a, b))
            if mode == "walk":
                cov_km, cov_paths = (0.0, []) if tiny or skip else services.measure_cover(leg["path"])
                leg["covered_share"] = (
                    round(min(1.0, cov_km / leg["km"]), 2) if leg["km"] > 0 else 0.0)
                leg["covered_paths"] = cov_paths
                covered[len(legs)] = leg_cover[id(leg)] = min(cov_km, leg["km"])
                leg.update(width_class=None, surface=None, steps=None, access_source=None)
                if step_free and not tiny and not skip:
                    try:
                        access = services.osm_access(leg["path"])
                    except Exception:
                        access = None
                    if isinstance(access, dict):
                        leg["width_class"] = access.get("width_class")
                        leg["surface"] = access.get("surface")
                        leg["steps"] = access.get("steps")
                        leg["access_source"] = "osm"
            legs.append(leg)
        access_penalty = (sum(ACCESS_HAZARD_MIN for leg in legs
                              if leg["mode"] == "walk" and
                              (leg.get("steps") is True
                               or leg.get("surface") in ("uneven", "unpaved")
                               or leg.get("width_class") == "narrow")) if step_free else 0)
        return {"name": _option_name(legs), **_measure(legs, covered),
                "over_limit": False, "badges": [], "why": None, "legs": legs,
                "access_penalty": access_penalty,
                "_specs": specs, "_skipped": skip}

    options = [build(specs, skip_walk_only and specs is candidates[0]) for specs in candidates]
    options = [op for op in options if op is not None]

    notices = []

    # no train routes while the trains are closed, when anything else can be offered
    closed = [op for op in options if _boards_train_when_closed(op, depart_ts)]
    trains_dropped = bool(closed) and len(closed) < len(options)
    if trains_dropped:
        options = [op for op in options if op not in closed]

    # 4. filter by walking limit
    limit = WALK_LIMITS[walk_pref]
    if mobility:
        limit = min(limit, MOBILITY_WALK_CAP)
    if step_free:
        limit = min(limit, STEP_FREE_WALK_CAP)
    walk_only_max = MOBILITY_WALK_ONLY_MAX_KM if mobility else WALK_ONLY_MAX_KM[walk_pref]

    def long_walk_only(op):
        return all(l["mode"] == "walk" for l in op["legs"]) and op["walk_km"] > walk_only_max

    kept = [op for op in options
            if op["walk_km"] <= limit and _access_ok(op, cap * ACCESS_ROUTED_SLACK)]
    over = bool(options) and not kept
    relaxed = False
    if over and RELAX_WHEN_NOTHING_FITS:
        # Nothing fits: also look with longer walks to stations and every way of getting
        # around, and say on each option what it breaks.
        loose_cap = RELAX_MOBILITY_ACCESS_KM if mobility else max(cap, RELAX_ACCESS_KM)
        seen = {_spec_key(op["_specs"]) for op in options}
        extra = [specs for specs in gather(loose_cap, True, True, bus_fn is not None,
                                           RELAX_BUS_ACCESS_KM, any_end=True)[1:]
                 if _spec_key(specs) not in seen]
        extra = [op for op in (build(specs, False) for specs in extra)
                 if op is not None and _access_ok(op, loose_cap * ACCESS_ROUTED_SLACK)]
        # an option from the first pass that walks far to a station is no better
        options = [op for op in options
                   if len(op["legs"]) < 2 or _access_ok(op, loose_cap * ACCESS_ROUTED_SLACK)]
        relaxed = bool(extra)
        kept = options + extra
        notices.append(NOTICE_RELAXED if relaxed else NOTICE_OVER_LIMIT)
    elif over:
        kept = options
        notices.append(NOTICE_OVER_LIMIT)
    # a feeder bus that is a longer walk away than its ride is never offered beside others
    if any(not _pointless_feeder(op) for op in kept):
        kept = [op for op in kept if not _pointless_feeder(op)]
    # a long walk-only trip is never offered while there is another way to go
    if any(not long_walk_only(op) for op in kept):
        kept = [op for op in kept if not long_walk_only(op)]
    # a walk-only trip that was not routed (to save time) but is shown after all gets
    # its real street path now, so it is never drawn as a straight line by choice
    kept = [build(op["_specs"], False) if op["_skipped"] else op for op in kept]
    off = {"train": not use_train, "ehail": not use_ehail, "bus": not use_bus}
    for op in kept:
        op["off_modes"] = sorted({l["mode"] for l in op["legs"] if off.get(l["mode"])})
        op["over_limit"] = over
        op["breaks"] = _breaks(op, limit, cap, op["off_modes"]) if over else []
    options = kept
    if step_free:
        notices.append(NOTICE_ACCESS_UNVERIFIED)
        if any(l["mode"] == "walk" and
               (l.get("steps") is True or l.get("surface") in ("uneven", "unpaved")
                or l.get("width_class") == "narrow")
               for op in options for l in op["legs"]):
            notices.append(NOTICE_ACCESS_HAZARD)
    if any(not l["routed"] for op in options for l in op["legs"] if l["mode"] in ("walk", "ehail")):
        notices.insert(0, NOTICE_UNROUTED)
    if not options:
        notices.append(NOTICE_NONE)
    if mobility and not step_free:
        notices.append(NOTICE_MOBILITY)
    if bus_state == "loading":
        notices.append(NOTICE_BUS_LOADING)
    elif bus_state == "failed":
        notices.append(NOTICE_BUS_FAILED)
    if trains_dropped:
        notices.append(NOTICE_TRAINS_CLOSED)
    elif any(_boards_train_when_closed(op, depart_ts) for op in options):
        notices.append(NOTICE_EARLY if depart_is_now else NOTICE_EARLY_THEN)

    # weather along each trip: leg times, hazards and penalties
    _apply_weather(options, wx, depart_ts, leg_cover, keep_dry)

    # 5-7. rank, badges, why
    # an option that is slower, dearer and walks more than another is never shown
    options = drop_dominated(options)
    options = _drop_pointless_hybrids(options)
    # a way you turned off comes after every way that only walks further than you like
    options.sort(key=lambda op: (bool(op.get("off_modes")),
                                 score(op, priority, walk_pref, mobility, fewer_changes)))
    for op in options:
        op.pop("_specs", None)
        op.pop("_skipped", None)
        op.pop("off_modes", None)
    options = _one_per_name(options)
    if options:
        _badges(options)
        options[0]["why"] = _why(options)

    end_ts = (depart_ts + 60 * sum(l["min"] for l in options[0]["legs"]) if options
              else depart_ts + 60 * NO_TRIP_WINDOW_MIN)
    weather = {"raining": raining, "simulated": simulated, "known": wx.known,
               **_area_weather(wx, o, d, depart_ts, end_ts)}
    return {"options": options, "notices": notices, "weather": weather,
            "walk_limit_km": limit, "depart": depart.isoformat(timespec="seconds"),
            "depart_is_now": depart_is_now, "bus_loading": bus_state == "loading"}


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
            legs.append((leg, path, min(lats) - REPORT_PAD_DEG, max(lats) + REPORT_PAD_DEG,
                         min(lons) - REPORT_PAD_DEG, max(lons) + REPORT_PAD_DEG))
        matched = []
        for rep in reports:
            for leg, path, la0, la1, lo0, lo1 in legs:
                if not (la0 <= rep["lat"] <= la1 and lo0 <= rep["lon"] <= lo1):
                    continue
                if any(haversine_km((rep["lat"], rep["lon"]), (p[0], p[1])) <= REPORT_NEAR_KM
                       for p in path) or _near_segment(rep, path):
                    annotations = {"narrow_path": ("width_class", "narrow"),
                                   "uneven_surface": ("surface", "uneven"),
                                   "no_ramp": ("steps", True)}
                    annotation = annotations.get(rep.get("type"))
                    if annotation:
                        leg[annotation[0]] = annotation[1]
                        leg["access_source"] = "report"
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
