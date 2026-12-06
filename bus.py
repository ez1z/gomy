"""Bus timetables from Malaysia's official open GTFS feeds (api.data.gov.my, CC BY 4.0).

Each feed is downloaded on the server, cached on disk and parsed into stop patterns:
the ordered stops of a route in one direction, with ride minutes between them and the
start times of every trip that follows the pattern. A query finds single-bus rides from
stops near the origin to stops near the destination, with the next real departure.

No network access happens at import time; `start_background_load()` fetches the feeds
in a thread so the app starts at once and buses appear when the data is ready."""

import csv
import io
import math
import os
import re
import threading
import time
import urllib.request
import zipfile
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

API = "https://api.data.gov.my/gtfs-static/"
USER_AGENT = "Gomy/0.1 (hackathon demo)"
CACHE_DIR = Path(os.environ.get("GOMY_GTFS_DIR", Path(__file__).parent / "gtfs_cache"))
REFRESH_S = 24 * 3600
DOWNLOAD_TIMEOUT_S = 60

# Every bus feed the national Open API publishes. `area` is a rough box
# (lat_min, lat_max, lon_min, lon_max) used to load only the feeds a trip can use.
FEEDS = {
    "rapid-bus-kl": {"path": "prasarana?category=rapid-bus-kl", "operator": "Rapid KL",
                     "area": (2.6, 3.6, 101.2, 102.0)},
    "rapid-bus-mrtfeeder": {"path": "prasarana?category=rapid-bus-mrtfeeder",
                            "operator": "Rapid KL MRT feeder", "area": (2.6, 3.6, 101.2, 102.0)},
    "rapid-bus-penang": {"path": "prasarana?category=rapid-bus-penang", "operator": "Rapid Penang",
                         "area": (5.0, 5.75, 100.1, 100.7)},
    "mybas-kangar": {"path": "mybas-kangar", "operator": "BAS.MY Kangar",
                     "area": (6.2, 6.8, 99.9, 100.5)},
    "mybas-alor-setar": {"path": "mybas-alor-setar", "operator": "BAS.MY Alor Setar",
                         "area": (5.8, 6.5, 100.1, 100.7)},
    "mybas-kota-bharu": {"path": "mybas-kota-bharu", "operator": "BAS.MY Kota Bharu",
                         "area": (5.6, 6.3, 101.9, 102.6)},
    "mybas-kuala-terengganu": {"path": "mybas-kuala-terengganu",
                               "operator": "BAS.MY Kuala Terengganu",
                               "area": (4.9, 5.6, 102.8, 103.3)},
    "mybas-ipoh": {"path": "mybas-ipoh", "operator": "BAS.MY Ipoh",
                   "area": (4.3, 4.9, 100.8, 101.4)},
    "mybas-seremban-a": {"path": "mybas-seremban-a", "operator": "BAS.MY Seremban",
                         "area": (2.4, 3.0, 101.7, 102.3)},
    "mybas-seremban-b": {"path": "mybas-seremban-b", "operator": "BAS.MY Seremban",
                         "area": (2.4, 3.0, 101.7, 102.3)},
    "mybas-melaka": {"path": "mybas-melaka", "operator": "BAS.MY Melaka",
                     "area": (2.0, 2.5, 102.0, 102.6)},
    "mybas-johor": {"path": "mybas-johor", "operator": "BAS.MY Johor Bahru",
                    "area": (1.25, 1.85, 103.4, 104.1)},
    "mybas-kuching": {"path": "mybas-kuching", "operator": "BAS.MY Kuching",
                      "area": (1.3, 1.8, 110.1, 110.6)},
}
# Loaded at start-up; the rest load the first time a trip starts in their area.
PRELOAD = ("rapid-bus-kl", "rapid-bus-mrtfeeder")

WALK_KMH = 4.8
DETOUR = 1.3
MAX_ACCESS_KM = 1.0          # straight-line walk to or from a bus stop
MAX_STOPS_EACH_END = 30
MAX_WAIT_MIN = 45            # a longer wait is not offered as a bus option
MIN_RIDE_STOPS = 1
NEXT_BUSES = 4               # departures listed per ride (first catchable one is used)
BOARD_SLACK_MIN = 2          # spare minutes at the stop, as walks are only estimated here
WALK_WEIGHT = 2.0            # a minute on foot counts double when picking stops and buses
FARE_ESTIMATE = (1.0, 3.0)   # RM, shown as an estimate when the feed has no fares
GRID = 0.01                  # degrees, stop index cell

_KL_TZ = None


def _tz():
    global _KL_TZ
    if _KL_TZ is None:
        try:
            from zoneinfo import ZoneInfo
            _KL_TZ = ZoneInfo("Asia/Kuala_Lumpur")
        except Exception:
            from datetime import timezone
            _KL_TZ = timezone(timedelta(hours=8))
    return _KL_TZ


def haversine_km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


def gtfs_secs(s):
    """'25:10:00' -> 90600; '' or junk -> None."""
    try:
        h, m, sec = (s or "").strip().split(":")
        return int(h) * 3600 + int(m) * 60 + int(sec)
    except ValueError:
        return None


def _rows(zf, name):
    """csv.DictReader over a member of the zip (any folder), or [] when absent."""
    member = next((n for n in zf.namelist() if n.rsplit("/", 1)[-1] == name), None)
    if member is None:
        return []
    return csv.DictReader(io.TextIOWrapper(zf.open(member), encoding="utf-8-sig", newline=""))


# A short marker in brackets like "(m)" and the operator's stop code like "KL1107", at the front.
_STOP_CODE = re.compile(r"^(?:\([A-Za-z0-9]{1,3}\)\s*)?(?:[A-Z]{1,4}\d{2,6}[A-Z]?\s+(?=\S))?")


def stop_display_name(name):
    """'KL1082 SK METHODIST' -> 'SK METHODIST' and '(m) KL1107 Dewan Tunku Canselor UM' ->
    'Dewan Tunku Canselor UM': drop the marker and the operator's stop code."""
    return _STOP_CODE.sub("", (name or "").strip())


def _clean(row):
    return {k.strip(): (v or "").strip() for k, v in row.items() if k}


class Feed:
    def __init__(self, feed_id, operator):
        self.id, self.operator = feed_id, operator
        self.stops = []          # [(stop_id, name, lat, lon)]
        self.routes = {}         # route_id -> {"short", "long", "color"}
        self.patterns = []       # see load_feed
        self.at_stop = defaultdict(list)   # stop index -> [(pattern index, position)]
        self.grid = defaultdict(list)      # (cell lat, cell lon) -> [stop index]
        self.weekly = {}         # service_id -> 7 bools (Mon..Sun), with start/end dates
        self.exceptions = defaultdict(dict)   # yyyymmdd -> {service_id: 1 add | 2 remove}
        self.fares = {}          # route_id -> RM (from fare_attributes/fare_rules)
        self.flat_fare = None    # RM when the feed has a single fare for everything

    # ---- calendar ----
    def services_on(self, day):
        key = day.strftime("%Y%m%d")
        on = set()
        for sid, (days, start, end) in self.weekly.items():
            if days[day.weekday()] and start <= key <= end:
                on.add(sid)
        for sid, kind in self.exceptions.get(key, {}).items():
            if kind == "1":
                on.add(sid)
            else:
                on.discard(sid)
        return on

    # ---- stops near a point ----
    def stops_near(self, p, max_km):
        cells = int(math.ceil(max_km / 111.0 / GRID)) + 1
        ci, cj = int(math.floor(p[0] / GRID)), int(math.floor(p[1] / GRID))
        out = []
        for di in range(-cells, cells + 1):
            for dj in range(-cells, cells + 1):
                for si in self.grid.get((ci + di, cj + dj), ()):
                    _, _, lat, lon = self.stops[si]
                    km = haversine_km(p, (lat, lon))
                    if km <= max_km:
                        out.append((km, si))
        out.sort()
        return out[:MAX_STOPS_EACH_END]

    def fare(self, route_id):
        if route_id in self.fares:
            return self.fares[route_id], False
        if self.flat_fare is not None:
            return self.flat_fare, False
        return None, True


def load_feed(source, feed_id="feed", operator="Bus"):
    """Parse a GTFS zip (path, bytes or file object) into a Feed."""
    if isinstance(source, (bytes, bytearray)):
        source = io.BytesIO(source)
    feed = Feed(feed_id, operator)
    with zipfile.ZipFile(source) as zf:
        stop_index = {}
        for r in map(_clean, _rows(zf, "stops.txt")):
            try:
                lat, lon = float(r["stop_lat"]), float(r["stop_lon"])
            except (KeyError, ValueError):
                continue
            if r.get("location_type", "0") not in ("", "0"):
                continue
            stop_index[r["stop_id"]] = len(feed.stops)
            feed.stops.append((r["stop_id"], stop_display_name(r.get("stop_name")) or r["stop_id"],
                               lat, lon))

        for r in map(_clean, _rows(zf, "routes.txt")):
            color = r.get("route_color") or ""
            feed.routes[r["route_id"]] = {
                "short": r.get("route_short_name") or r.get("route_long_name") or r["route_id"],
                "long": r.get("route_long_name") or "",
                "color": ("#" + color) if color and not color.startswith("#") else (color or "#e11d48"),
            }

        for r in map(_clean, _rows(zf, "calendar.txt")):
            days = tuple(r.get(d) == "1" for d in (
                "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"))
            feed.weekly[r["service_id"]] = (days, r.get("start_date") or "00000000",
                                            r.get("end_date") or "99999999")
        for r in map(_clean, _rows(zf, "calendar_dates.txt")):
            feed.exceptions[r["date"]][r["service_id"]] = r.get("exception_type", "1")

        prices = {}
        for r in map(_clean, _rows(zf, "fare_attributes.txt")):
            try:
                prices[r["fare_id"]] = float(r["price"])
            except (KeyError, ValueError):
                pass
        ruled = False
        for r in map(_clean, _rows(zf, "fare_rules.txt")):
            ruled = True
            if r.get("route_id") and r.get("fare_id") in prices:
                feed.fares[r["route_id"]] = prices[r["fare_id"]]
        if prices and not ruled and len(set(prices.values())) == 1:
            feed.flat_fare = next(iter(prices.values()))

        trips = {}
        for r in map(_clean, _rows(zf, "trips.txt")):
            if r.get("route_id") in feed.routes:
                trips[r["trip_id"]] = (r["route_id"], r.get("service_id", ""))

        freqs = defaultdict(list)
        for r in map(_clean, _rows(zf, "frequencies.txt")):
            s, e = gtfs_secs(r.get("start_time")), gtfs_secs(r.get("end_time"))
            try:
                step = int(r["headway_secs"])
            except (KeyError, ValueError):
                continue
            if s is not None and e is not None and step > 0:
                freqs[r["trip_id"]].append((s, e, step))

        by_key = {}   # (route_id, stop tuple) -> pattern index

        def finish(trip_id, rows):
            info = trips.get(trip_id)
            if info is None or len(rows) < 2:
                return
            rows.sort()
            stops = [r[1] for r in rows]
            times = [r[2] for r in rows]
            known = [i for i, t in enumerate(times) if t is not None]
            if len(known) < 2:
                return
            # fill stops without a time linearly between timed stops
            for a, b in zip(known, known[1:]):
                for i in range(a + 1, b):
                    times[i] = times[a] + (times[b] - times[a]) * (i - a) / (b - a)
            first, last = known[0], known[-1]
            stops, times = stops[first:last + 1], times[first:last + 1]
            route_id, service = info
            key = (route_id, tuple(stops))
            pi = by_key.get(key)
            if pi is None:
                pi = by_key[key] = len(feed.patterns)
                feed.patterns.append({
                    "route": route_id, "stops": stops,
                    "offsets": [(t - times[0]) / 60.0 for t in times],
                    "starts": defaultdict(list)})
            starts = feed.patterns[pi]["starts"][service]
            if trip_id in freqs:
                for s, e, step in freqs[trip_id]:
                    starts.extend(range(s, e, step))
            else:
                starts.append(int(times[0]))

        # stop_times.txt is grouped by trip in the official feeds, so each trip is
        # finished as soon as the next begins and memory stays small. Rows of a trip
        # that turns up again later are dropped rather than buffering the whole file.
        current, rows, done = None, [], set()
        for r in _rows(zf, "stop_times.txt"):
            tid = (r.get("trip_id") or "").strip()
            if tid != current:
                if current is not None:
                    finish(current, rows)
                    done.add(current)
                current, rows = tid, []
            if tid in done:
                continue
            si = stop_index.get((r.get("stop_id") or "").strip())
            if si is None:
                continue
            try:
                seq = int(r.get("stop_sequence") or 0)
            except ValueError:
                continue
            t = gtfs_secs(r.get("departure_time"))
            if t is None:
                t = gtfs_secs(r.get("arrival_time"))
            rows.append((seq, si, t))
        if current is not None and current not in done:
            finish(current, rows)

    for pi, pat in enumerate(feed.patterns):
        pat["starts"] = {s: sorted(v) for s, v in pat["starts"].items()}
        for pos, si in enumerate(pat["stops"][:-1]):
            feed.at_stop[si].append((pi, pos))
    used = {si for pat in feed.patterns for si in pat["stops"]}
    for si in used:
        _, _, lat, lon = feed.stops[si]
        feed.grid[(int(math.floor(lat / GRID)), int(math.floor(lon / GRID)))].append(si)
    return feed


# ---- feed store ----

_feeds = {}             # feed id -> Feed
_status = {}            # feed id -> "loading" | "ready" | "failed" | "unavailable"
_lock = threading.Lock()
_clock = time.monotonic
_sleep = time.sleep
READY_WAIT_S = 8.0
RETRY_BASE_S = 60
RETRY_MAX_S = 3600
RETRY_FACTOR = 2
_failures = {}           # feed id -> consecutive failure count
_next_retry = {}         # feed id -> monotonic retry deadline


def _retry_delay(n):
    return min(RETRY_MAX_S, RETRY_BASE_S * RETRY_FACTOR ** (n - 1))


def _download(feed_id):
    path = CACHE_DIR / f"{feed_id}.zip"
    fresh = path.exists() and time.time() - path.stat().st_mtime < REFRESH_S
    if not fresh:
        req = urllib.request.Request(API + FEEDS[feed_id]["path"],
                                     headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=DOWNLOAD_TIMEOUT_S) as resp:
                data = resp.read()
            zipfile.ZipFile(io.BytesIO(data)).testzip()
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path)
        except Exception:
            if not path.exists():
                raise  # nothing cached: the feed is unavailable for now
    return path


def load(feed_id):
    """Download (or reuse the cached copy) and parse one feed. Safe to call twice."""
    with _lock:
        status = _status.get(feed_id)
        if status in ("loading", "ready"):
            return
        if status == "failed" and _next_retry.get(feed_id, 0) > _clock():
            return
        _status[feed_id] = "loading"
    try:
        feed = load_feed(_download(feed_id), feed_id, FEEDS[feed_id]["operator"])
    except Exception:
        with _lock:
            _status[feed_id] = "failed"
            failures = _failures.get(feed_id, 0) + 1
            _failures[feed_id] = failures
            _next_retry[feed_id] = _clock() + _retry_delay(failures)
        return
    with _lock:
        _feeds[feed_id] = feed
        _status[feed_id] = "ready"
        _failures.pop(feed_id, None)
        _next_retry.pop(feed_id, None)


def start_background_load(ids=PRELOAD):
    def run():
        for fid in ids:
            load(fid)
    threading.Thread(target=run, name="gtfs-load", daemon=True).start()


def feeds_for(points):
    """Loaded feeds whose area holds any of the points; starts loading the others."""
    ready, missing = [], []
    for fid, meta in FEEDS.items():
        la0, la1, lo0, lo1 = meta["area"]
        if not any(la0 <= p[0] <= la1 and lo0 <= p[1] <= lo1 for p in points):
            continue
        with _lock:
            feed, st = _feeds.get(fid), _status.get(fid)
        if feed is not None:
            ready.append(feed)
        elif st != "loading" and (st != "failed" or _next_retry.get(fid, 0) <= _clock()):
            missing.append(fid)
    if missing:
        start_background_load(missing)
    return ready


def area_state(points):
    """'loading' while a feed for these points is still on its way, 'failed' when every
    feed for them failed, otherwise 'ready' (or None where no bus feed exists)."""
    states = []
    for fid, meta in FEEDS.items():
        la0, la1, lo0, lo1 = meta["area"]
        if any(la0 <= p[0] <= la1 and lo0 <= p[1] <= lo1 for p in points):
            with _lock:
                states.append(_status.get(fid, "loading"))
    if not states:
        return None
    if any(s in ("loading", "not loaded") for s in states):
        return "loading"
    if all(s == "failed" for s in states):
        return "failed"
    return "ready"


def wait_ready(points, timeout_s=READY_WAIT_S):
    """Wait (up to timeout_s) while a feed for these points is still loading, so a plan
    made just after a cold start still shows buses."""
    feeds_for(points)  # starts any load not yet running
    end = _clock() + timeout_s
    while area_state(points) == "loading" and _clock() < end:
        time.sleep(0.25)


def status():
    with _lock:
        return {fid: _status.get(fid, "not loaded") for fid in FEEDS}


# ---- what runs near a point ----

DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def near(point, max_km=0.5, day=None, feeds=None):
    """Bus stops within max_km of point, each with the routes that call there and the
    days of the coming week they run. Used to check what the timetables hold."""
    day = day or datetime.now(_tz())
    week = [(day + timedelta(days=i)).replace(hour=0, minute=0, second=0, microsecond=0)
            for i in range(7)]
    out = []
    for feed in (feeds_for([point]) if feeds is None else feeds):
        running = [feed.services_on(d) for d in week]
        for km, si in feed.stops_near(point, max_km):
            routes = {}
            for pi, _ in feed.at_stop.get(si, ()):
                pat = feed.patterns[pi]
                r = routes.setdefault(pat["route"], set())
                for i, d in enumerate(week):
                    if running[i] & pat["starts"].keys():
                        r.add(i)
            out.append({
                "feed": feed.id, "stop": feed.stops[si][1], "km": round(km, 3),
                "routes": [{"route": feed.routes[rid]["short"],
                            "days": [DAY_NAMES[week[i].weekday()] for i in sorted(days)]}
                           for rid, days in sorted(routes.items(),
                                                   key=lambda kv: feed.routes[kv[0]]["short"])],
            })
    out.sort(key=lambda s: s["km"])
    return out


def route_patterns(route_short, point, day=None):
    """Each stop pattern of a route (by its short name) in the feeds for point: the stop
    names in order and how many trips run on day. For checking the timetables."""
    day = (day or datetime.now(_tz())).replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    for feed in feeds_for([point]):
        running = feed.services_on(day)
        for pat in feed.patterns:
            if feed.routes[pat["route"]]["short"] != route_short:
                continue
            starts = sorted(t for sid, ts in pat["starts"].items() if sid in running for t in ts)
            out.append({
                "feed": feed.id,
                "stops": [f"{feed.stops[si][1]} ({feed.stops[si][2]:.5f},{feed.stops[si][3]:.5f})"
                          for si in pat["stops"]],
                "minutes": round(pat["offsets"][-1]),
                "trips_today": len(starts),
                "first": starts and "%02d:%02d" % divmod(starts[0] // 60, 60),
                "last": starts and "%02d:%02d" % divmod(starts[-1] // 60, 60),
            })
    return out


# ---- query ----

def _next_departure(pat, pos, feed, at_ts):
    """Unix time of the first bus that leaves stop `pos` of pattern `pat` at or after
    `at_ts`, or None. Trips run on service days; GTFS times may pass 24:00."""
    tz = _tz()
    when = datetime.fromtimestamp(at_ts, tz)
    best = None
    off = pat["offsets"][pos] * 60
    for back in (1, 0):
        day = (when - timedelta(days=back)).replace(hour=0, minute=0, second=0, microsecond=0)
        base = day.timestamp()
        need = at_ts - base - off
        for service in feed.services_on(day) & pat["starts"].keys():
            starts = pat["starts"][service]
            i = bisect_left(starts, need)
            if i < len(starts):
                t = base + starts[i] + off
                if best is None or t < best:
                    best = t
    return best


def rides(origin, dest, depart_ts, max_access_km=MAX_ACCESS_KM, limit=3, feeds=None):
    """Up to `limit` single-bus rides (best first, one per route) from near origin to
    near dest. Each is a dict ready for engine._bus_leg."""
    feeds = feeds_for([origin, dest]) if feeds is None else feeds
    best = {}
    for feed in feeds:
        near_o = feed.stops_near(origin, max_access_km)
        near_d = {si: km for km, si in feed.stops_near(dest, max_access_km)}
        if not near_o or not near_d:
            continue
        for km_o, so in near_o:
            walk_o = km_o * DETOUR / WALK_KMH * 60
            for pi, pos in feed.at_stop.get(so, ()):
                pat = feed.patterns[pi]
                # best alighting stop on this pattern after `pos`
                end = None
                for j in range(pos + MIN_RIDE_STOPS, len(pat["stops"])):
                    sd = pat["stops"][j]
                    if sd in near_d:
                        walk_d = near_d[sd] * DETOUR / WALK_KMH * 60
                        cost = pat["offsets"][j] + WALK_WEIGHT * walk_d
                        if end is None or cost < end[0]:
                            end = (cost, j, walk_d)
                if end is None:
                    continue
                _, j, walk_d = end
                at_stop = depart_ts + (walk_o + BOARD_SLACK_MIN) * 60
                dep = _next_departure(pat, pos, feed, at_stop)
                if dep is None:
                    continue
                wait = (dep - at_stop) / 60
                if wait > MAX_WAIT_MIN:
                    continue
                # the next few buses too, in case the walk to the stop runs long
                board_options = [int(dep)]
                while len(board_options) < NEXT_BUSES:
                    nxt = _next_departure(pat, pos, feed, board_options[-1] + 60)
                    if nxt is None or (nxt - at_stop) / 60 > MAX_WAIT_MIN:
                        break
                    board_options.append(int(nxt))
                ride = pat["offsets"][j] - pat["offsets"][pos]
                total = walk_o + wait + ride + walk_d
                # the stop next door beats a walk to the stop after it for the same bus
                weighted = total + (WALK_WEIGHT - 1) * (walk_o + walk_d)
                key = (feed.id, pat["route"])
                if key in best and best[key]["_weighted"] <= weighted:
                    continue
                route = feed.routes[pat["route"]]
                fare, estimated = feed.fare(pat["route"])
                stops = [feed.stops[si] for si in pat["stops"][pos:j + 1]]
                best[key] = {
                    "total": total, "_weighted": weighted, "operator": feed.operator, "feed": feed.id,
                    "route": route["short"], "route_long": route["long"],
                    "color": route["color"],
                    "from_stop": stops[0][1], "to_stop": stops[-1][1],
                    "from": [stops[0][2], stops[0][3]], "to": [stops[-1][2], stops[-1][3]],
                    "path": [[s[2], s[3]] for s in stops],
                    "n_stops": len(stops) - 1,
                    "board_ts": int(dep), "board_options": board_options,
                    "wait_min": wait, "ride_min": ride,
                    "fare": fare, "fare_estimated": estimated,
                }
    out = sorted(best.values(), key=lambda r: r["_weighted"])[:limit]
    for r in out:
        del r["_weighted"]
    return out
