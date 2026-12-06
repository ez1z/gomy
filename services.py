"""External services: routing (OSRM), weather (Open-Meteo), place search
(Nominatim) and covered-walkway measurement.

Import-cycle safety: this module imports nothing from engine (it carries a
small private haversine), so engine may import or receive it freely.
"""
import json
import math
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from pathlib import Path

USER_AGENT = "Gomy/0.1 (hackathon demo)"

# Minimum seconds between requests to the same host.
HOST_INTERVALS = {
    "routing.openstreetmap.de": 1.0,
    "valhalla1.openstreetmap.de": 1.0,
    "nominatim.openstreetmap.org": 1.1,
    "api.open-meteo.com": 0.0,
    "air-quality-api.open-meteo.com": 0.0,
    "overpass-api.de": 1.0,
    "api.met.no": 0.0,
}

ROUTE_TIMEOUT_S = 5
OSM_TIMEOUT_S = 5
WEATHER_TIMEOUT_S = 4
SEARCH_TIMEOUT_S = 12
BREAKER_SECONDS = 60

KV_LAT = (2.5, 3.6)
KV_LON = (101.2, 102.0)
COVER_RADIUS_M = 20
COVER_CELL = 0.0005
COVERED_PATH = Path(__file__).parent / "covered.json"
WEATHER_TTL_S = 600
FORECAST_TTL_S = 900       # hourly forecast and air quality, per 0.05 degree cell
FORECAST_CELL_DEG = 0.05
FORECAST_DAYS = 4
RAIN_CODES = set(range(51, 68)) | {80, 81, 82} | set(range(95, 100))

_clock = time.monotonic
_sleep = time.sleep


def _haversine_m(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lon2 - lon1)
    h = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371008.8 * math.asin(math.sqrt(h))


class LRUCache:
    """Thread-safe bounded cache; evicts the least recently used entry."""

    def __init__(self, maxsize):
        self.maxsize = maxsize
        self._d = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key, default=None):
        with self._lock:
            if key not in self._d:
                return default
            self._d.move_to_end(key)
            return self._d[key]

    def set(self, key, value):
        with self._lock:
            self._d[key] = value
            self._d.move_to_end(key)
            while len(self._d) > self.maxsize:
                self._d.popitem(last=False)

    def clear(self):
        with self._lock:
            self._d.clear()

    def __len__(self):
        return len(self._d)


_route_cache = LRUCache(2000)
_weather_cache = LRUCache(500)
_search_cache = LRUCache(500)
_forecast_cache = LRUCache(500)
_air_cache = LRUCache(500)
_metno_cache = LRUCache(500)
_osm_access_cache = LRUCache(500)
_OSM_CACHE_MISS = object()


def clear_caches():
    for c in (_route_cache, _weather_cache, _search_cache, _forecast_cache, _air_cache,
              _metno_cache, _osm_access_cache):
        c.clear()
    with _locks_guard:
        _tripped.clear()
    _last_request.clear()


# ---- HTTP with per-host rate limiting ----

_last_request = {}
_host_locks = {h: threading.Lock() for h in HOST_INTERVALS}
_locks_guard = threading.Lock()


def _lock_for(host):
    with _locks_guard:
        return _host_locks.setdefault(host, threading.Lock())


def _throttle(host):
    """Block until `host` may be hit again; other hosts are never delayed."""
    interval = HOST_INTERVALS.get(host, 0.0)
    with _lock_for(host):
        last = _last_request.get(host)
        if last is not None and interval > 0:
            wait = interval - (_clock() - last)
            if wait > 0:
                _sleep(wait)
        _last_request[host] = _clock()


class HostDown(Exception):
    """The host's circuit breaker is open; no request was made."""


# Per-host circuit breaker: host -> monotonic time until which it is skipped.
_tripped = {}


def _trip(host):
    with _locks_guard:
        _tripped[host] = _clock() + BREAKER_SECONDS


def _is_down(host):
    with _locks_guard:
        until = _tripped.get(host)
        if until is None:
            return False
        if _clock() >= until:
            del _tripped[host]
            return False
        return True


def http_get_json(url, timeout=SEARCH_TIMEOUT_S):
    host = urllib.parse.urlsplit(url).hostname or ""
    if _is_down(host):
        raise HostDown(host)
    _throttle(host)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code >= 500:
            _trip(host)
        raise  # 4xx: the host is up, the request was bad
    except (urllib.error.URLError, OSError):  # timeouts and connection errors
        _trip(host)
        raise


# ---- routing ----

def _r5(p):
    return (round(p[0], 5), round(p[1], 5))


VALHALLA_COSTING = {"foot": "pedestrian", "car": "auto"}


def _decode_polyline6(text):
    """Decode a Valhalla polyline (precision 6) into [[lat, lon], ...]."""
    coords, index, lat, lon = [], 0, 0, 0
    while index < len(text):
        for which in (0, 1):
            shift = result = 0
            while True:
                b = ord(text[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if which == 0:
                lat += delta
            else:
                lon += delta
        coords.append([lat / 1e6, lon / 1e6])
    return coords


def _route_osrm(profile, a, b):
    url = (
        f"https://routing.openstreetmap.de/routed-{profile}/route/v1/driving/"
        f"{a[1]},{a[0]};{b[1]},{b[0]}?overview=full&geometries=geojson"
    )
    data = http_get_json(url, timeout=ROUTE_TIMEOUT_S)
    if data.get("code") != "Ok":
        return None
    r = data["routes"][0]
    return {
        "km": r["distance"] / 1000.0,
        "min": r["duration"] / 60.0,
        "path": [[lat, lon] for lon, lat in r["geometry"]["coordinates"]],
        "routed": True,
    }


def _route_valhalla(profile, a, b):
    body = {
        "locations": [{"lat": a[0], "lon": a[1]}, {"lat": b[0], "lon": b[1]}],
        "costing": VALHALLA_COSTING[profile],
        "directions_type": "none",
    }
    url = ("https://valhalla1.openstreetmap.de/route?json="
           + urllib.parse.quote(json.dumps(body, separators=(",", ":"))))
    data = http_get_json(url, timeout=ROUTE_TIMEOUT_S)
    trip = data["trip"]
    if trip.get("status", 0) != 0:
        return None
    path = _decode_polyline6(trip["legs"][0]["shape"])
    if len(path) < 2:
        return None
    return {
        "km": float(trip["summary"]["length"]),
        "min": float(trip["summary"]["time"]) / 60.0,
        "path": path,
        "routed": True,
    }


_ROUTER_HOSTS = ((_route_osrm, "routing.openstreetmap.de"),
                 (_route_valhalla, "valhalla1.openstreetmap.de"))


def _router_order():
    """OSRM first, unless it is down or Valhalla is free sooner: both allow one request
    a second, so sharing the legs of a plan between them halves the wait."""
    def ready_in(host):
        if _is_down(host):
            return math.inf
        last = _last_request.get(host)
        if last is None:
            return 0.0
        return max(0.0, HOST_INTERVALS.get(host, 0.0) - (_clock() - last))
    order = sorted(_ROUTER_HOSTS, key=lambda bh: ready_in(bh[1]))
    return [b for b, _ in order]


def bus_rides(origin, dest, depart_ts, max_access_km, limit):
    """Single-bus rides from the open GTFS feeds (see bus.py)."""
    import bus
    return bus.rides(origin, dest, depart_ts, max_access_km=max_access_km, limit=limit)


def bus_wait_ready(points):
    import bus
    bus.wait_ready(points)


def bus_area_state(points):
    import bus
    return bus.area_state(points)


def route(profile, a, b):
    """Router result for a -> b (lat, lon), or None when both street routers fail.

    The OSRM server answers first; when it is slow, down or has no route, the
    Valhalla server (a separate machine and engine) is asked instead, so one
    busy host no longer turns every leg into a straight line."""
    key = (profile, _r5(a), _r5(b))
    hit = _route_cache.get(key)
    if hit is not None:
        return hit
    result = None
    for backend in _router_order():
        try:
            result = backend(profile, a, b)
        except Exception:
            result = None
        if result is not None:
            break
    if result is None:
        return None
    _route_cache.set(key, result)
    return result


# ---- weather ----

def rain_now(lat, lon):
    key = (round(lat, 2), round(lon, 2))
    hit = _weather_cache.get(key)
    if hit is not None and _clock() - hit[0] < WEATHER_TTL_S:
        return hit[1]
    try:
        url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={key[0]}&longitude={key[1]}"
            "&current=precipitation,rain,showers,weather_code"
        )
        cur = http_get_json(url, timeout=WEATHER_TIMEOUT_S)["current"]
        raining = bool((cur.get("precipitation") or 0) > 0 or cur.get("weather_code") in RAIN_CODES)
    except Exception:
        return None
    _weather_cache.set(key, (_clock(), raining))
    return raining


def forecast_cell(lat, lon):
    """(lat, lon) snapped to the 0.05 degree forecast grid."""
    g = FORECAST_CELL_DEG
    return (round(round(lat / g) * g, 4), round(round(lon / g) * g, 4))


def _num(v):
    """A finite float, or None for null, booleans, strings and NaN."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    v = float(v)
    return v if math.isfinite(v) else None


_INT_FIELDS = {"code", "prob", "is_day", "aqi"}


def _hourly_rows(data, fields):
    """Open-Meteo {"hourly": {"time": [...], var: [...]}} -> rows sorted by time.

    `fields` maps our key -> Open-Meteo variable. Returns None when the payload
    is malformed or has no usable hours. Any single value may be null."""
    hourly = data.get("hourly") if isinstance(data, dict) else None
    times = hourly.get("time") if isinstance(hourly, dict) else None
    if not isinstance(times, list):
        return None
    cols = {}
    for key, var in fields.items():
        col = hourly.get(var)
        cols[key] = col if isinstance(col, list) else []
    rows = {}
    for i, t in enumerate(times):
        if isinstance(t, bool) or not isinstance(t, (int, float)):
            continue
        row = {"t": int(t)}
        for key, col in cols.items():
            v = _num(col[i]) if i < len(col) else None
            row[key] = int(round(v)) if v is not None and key in _INT_FIELDS else v
        rows[row["t"]] = row
    return [rows[t] for t in sorted(rows)] or None


def _cached_hourly(cache, url_fmt, fields, lat, lon):
    key = forecast_cell(lat, lon)
    hit = cache.get(key)
    if hit is not None and _clock() - hit[0] < FORECAST_TTL_S:
        return hit[1]
    try:
        rows = _hourly_rows(
            http_get_json(url_fmt.format(lat=key[0], lon=key[1]), timeout=WEATHER_TIMEOUT_S),
            fields)
    except Exception:
        return None
    if rows is None:
        return None
    cache.set(key, (_clock(), rows))
    return rows


FORECAST_URL = (
    "https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
    "&hourly=precipitation,precipitation_probability,weather_code,apparent_temperature,"
    "uv_index,wind_gusts_10m,is_day&timeformat=unixtime&forecast_days=" + str(FORECAST_DAYS)
    + "&timezone=Asia%2FKuala_Lumpur"
)
AIR_URL = (
    "https://air-quality-api.open-meteo.com/v1/air-quality?latitude={lat}&longitude={lon}"
    "&hourly=us_aqi,pm2_5&timeformat=unixtime&forecast_days=" + str(FORECAST_DAYS)
)
_FORECAST_FIELDS = {"precip": "precipitation", "prob": "precipitation_probability",
                    "code": "weather_code", "feels": "apparent_temperature",
                    "uv": "uv_index", "gust": "wind_gusts_10m", "is_day": "is_day"}
_AIR_FIELDS = {"aqi": "us_aqi", "pm25": "pm2_5"}


def forecast(lat, lon):
    """Hourly forecast for the 0.05 degree cell around (lat, lon), sorted by time:
    [{"t": unix, "precip", "prob", "code", "feels", "uv", "gust", "is_day"}], any value
    may be None. Open-Meteo first, MET Norway when that fails. None when both fail
    or reply with junk (not cached)."""
    rows = _cached_hourly(_forecast_cache, FORECAST_URL, _FORECAST_FIELDS, lat, lon)
    if rows is not None:
        WEATHER_SOURCE["last"] = "open-meteo"
        return rows
    key = forecast_cell(lat, lon)
    hit = _metno_cache.get(key)
    if hit is not None and _clock() - hit[0] < FORECAST_TTL_S:
        return hit[1]
    try:
        rows = metno_rows(http_get_json(METNO_URL.format(lat=key[0], lon=key[1]), timeout=WEATHER_TIMEOUT_S))
    except Exception as e:
        WEATHER_SOURCE["error"] = type(e).__name__
        return None
    if rows is None:
        return None
    WEATHER_SOURCE["last"] = "met.no"
    _metno_cache.set(key, (_clock(), rows))
    return rows


# MET Norway's free forecast (no key; it asks for a User-Agent that names the app).
METNO_URL = "https://api.met.no/weatherapi/locationforecast/2.0/complete?lat={lat}&lon={lon}"
WEATHER_SOURCE = {"last": None, "error": None}

# MET symbol -> (WMO-like weather code, rough chance of rain %).
_SYMBOL_RAIN = (
    ("thunder", 95, 85),
    ("heavyrain", 65, 85),
    ("heavysleet", 65, 85),
    ("lightrain", 61, 55),
    ("rain", 63, 75),
    ("sleet", 63, 70),
    ("fog", 45, 10),
    ("cloudy", 3, 15),
    ("partlycloudy", 2, 10),
    ("fair", 1, 5),
    ("clearsky", 0, 0),
)


def _symbol(code):
    base = (code or "").split("_")[0]
    for name, wmo, prob in _SYMBOL_RAIN:
        if base == name or (name in ("thunder", "heavyrain", "lightrain", "rain", "sleet", "heavysleet") and name in base):
            return wmo, prob
    return None, None


def metno_rows(data):
    """MET Norway locationforecast JSON -> the same hourly rows as forecast(), or None.

    Only hourly steps (those with next_1_hours) are kept. The chance of rain comes from
    the probability field when MET gives one, otherwise from the weather symbol."""
    import datetime as _dt
    series = (data or {}).get("properties", {}).get("timeseries") if isinstance(data, dict) else None
    if not isinstance(series, list):
        return None
    rows = {}
    for item in series:
        try:
            nxt = item["data"].get("next_1_hours")
            if not nxt:
                continue
            t = int(_dt.datetime.fromisoformat(item["time"].replace("Z", "+00:00")).timestamp())
            inst = item["data"].get("instant", {}).get("details", {}) or {}
            det = nxt.get("details", {}) or {}
            sym = (nxt.get("summary") or {}).get("symbol_code") or ""
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        code, prob = _symbol(sym)
        precip = _num(det.get("precipitation_amount"))
        p = _num(det.get("probability_of_precipitation"))
        if p is not None:
            prob = p
        elif precip is not None and precip > 0 and (prob is None or prob < 40):
            prob = 40
        gust = _num(inst.get("wind_speed_of_gust"))
        rows[t] = {
            "t": t,
            "precip": precip,
            "prob": int(round(prob)) if prob is not None else None,
            "code": code,
            "feels": _num(inst.get("air_temperature")),
            "uv": _num(inst.get("ultraviolet_index_clear_sky")),
            "gust": round(gust * 3.6, 1) if gust is not None else None,
            "is_day": 0 if sym.endswith("_night") else 1,
        }
    return [rows[t] for t in sorted(rows)] or None


def air_quality(lat, lon):
    """Hourly air quality for the cell: [{"t": unix, "aqi", "pm25"}] or None."""
    return _cached_hourly(_air_cache, AIR_URL, _AIR_FIELDS, lat, lon)


# ---- place search ----

class SearchUnavailable(Exception):
    pass


def _in_valley(lat, lon):
    return KV_LAT[0] <= lat <= KV_LAT[1] and KV_LON[0] <= lon <= KV_LON[1]


def _map_place(item):
    parts = [p.strip() for p in (item.get("display_name") or "").split(",")]
    name = item.get("name") or parts[0]
    rest = parts[1:] if parts and parts[0] == name else parts
    return {
        "name": name,
        "detail": ", ".join(rest[:3]),
        "lat": float(item["lat"]),
        "lon": float(item["lon"]),
    }


def _nominatim(q, bounded):
    params = urllib.parse.urlencode(
        {
            "q": q,
            "format": "jsonv2",
            "limit": 6,
            "countrycodes": "my",
            "viewbox": "101.2,3.6,102.0,2.5",
            "bounded": bounded,
        },
        safe=",",
    )
    return http_get_json("https://nominatim.openstreetmap.org/search?" + params)


def search_places(q):
    key = q.strip().lower()
    hit = _search_cache.get(key)
    if hit is not None:
        return hit
    try:
        items = _nominatim(q, 1)
        if not items:
            # nothing in the Klang Valley: anywhere in Malaysia, Klang Valley places first
            items = sorted(_nominatim(q, 0),
                           key=lambda i: not _in_valley(float(i["lat"]), float(i["lon"])))
        result = [_map_place(i) for i in items]
    except Exception as e:
        raise SearchUnavailable(str(e)) from e
    _search_cache.set(key, result)
    return result


# ---- OpenStreetMap walking access ----

_OSM_HIGHWAYS = {"footway", "path", "pedestrian", "steps", "corridor", "living_street"}
_OSM_UNEVEN = {"cobblestone", "sett", "gravel", "fine_gravel", "unpaved", "ground",
              "dirt", "grass", "sand", "mud", "woodchips"}
_OSM_UNPAVED = {"unpaved", "gravel", "ground", "dirt", "grass", "sand", "mud"}
_OSM_PAVED = {"asphalt", "concrete", "paving_stones", "paved", "paving_stone",
              "concrete:plates", "wood"}


def osm_access(path):
    """Return a small, cached accessibility summary for OSM ways near ``path``.

    This is best-effort: malformed paths, service failures, and malformed responses
    all produce ``None`` rather than disrupting trip planning.
    """
    try:
        if not isinstance(path, (list, tuple)) or not path:
            return None
        points = []
        for point in path:
            if (not isinstance(point, (list, tuple)) or len(point) < 2
                    or isinstance(point[0], bool) or isinstance(point[1], bool)
                    or not isinstance(point[0], (int, float))
                    or not isinstance(point[1], (int, float))
                    or not math.isfinite(point[0]) or not math.isfinite(point[1])
                    or not -90 <= point[0] <= 90 or not -180 <= point[1] <= 180):
                return None
            points.append((float(point[0]), float(point[1])))
        south = min(p[0] for p in points) - 0.0003
        west = min(p[1] for p in points) - 0.0003
        north = max(p[0] for p in points) + 0.0003
        east = max(p[1] for p in points) + 0.0003
        bbox = (south, west, north, east)
        key = tuple(round(v, 4) for v in bbox)
        cached = _osm_access_cache.get(key, _OSM_CACHE_MISS)
        if cached is not _OSM_CACHE_MISS:
            return cached

        s, w, n, e = bbox
        query = ('[out:json][timeout:5];way["highway"~"^(footway|path|pedestrian|steps|corridor|'
                 f'living_street)$"]({s},{w},{n},{e});out tags;')
        url = "https://overpass-api.de/api/interpreter?data=" + urllib.parse.quote(query, safe="")
        data = http_get_json(url, timeout=OSM_TIMEOUT_S)
        if not isinstance(data, dict) or not isinstance(data.get("elements"), list):
            return None
        ways = []
        for element in data["elements"]:
            if not isinstance(element, dict) or element.get("type") != "way":
                continue
            tags = element.get("tags")
            if isinstance(tags, dict) and tags.get("highway") in _OSM_HIGHWAYS:
                ways.append(tags)
        if not ways:
            _osm_access_cache.set(key, None)
            return None

        classes, surfaces = [], set()
        steps = False
        wheelchair_no = False
        for tags in ways:
            if tags.get("highway") == "steps" or tags.get("steps") in {"yes", "separate"}:
                steps = True
            if tags.get("wheelchair") == "no":
                wheelchair_no = True
            for name in ("width", "est_width"):
                value = tags.get(name)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    width = float(value)
                elif isinstance(value, str):
                    match = re.match(r"^\s*(\d+(?:\.\d*)?|\.\d+)", value)
                    width = float(match.group(1)) if match else None
                else:
                    width = None
                if width is not None and math.isfinite(width) and width >= 0:
                    classes.append("narrow" if width < 1.2 else "normal" if width <= 2.0 else "wide")
            surface = tags.get("surface")
            if isinstance(surface, str):
                surfaces.add(surface.lower())
        if wheelchair_no:
            steps = True
        width_class = ("narrow" if "narrow" in classes else
                       "normal" if "normal" in classes else "wide" if "wide" in classes else None)
        surface = ("uneven" if surfaces & _OSM_UNEVEN else
                   "unpaved" if surfaces & _OSM_UNPAVED else
                   "paved" if surfaces & _OSM_PAVED else None)
        result = {"width_class": width_class, "surface": surface,
                  "steps": steps if steps else False}
        _osm_access_cache.set(key, result)
        return result
    except Exception:
        return None


# ---- covered walkways ----

_covered_grid = None
_covered_lock = threading.Lock()


def _cell(lat, lon):
    return (math.floor(lat / COVER_CELL), math.floor(lon / COVER_CELL))


def set_covered_points(points):
    """Inject covered points (list of [lat, lon]); None resets to lazy-load."""
    global _covered_grid
    with _covered_lock:
        if points is None:
            _covered_grid = None
            return
        grid = {}
        for lat, lon in points:
            grid.setdefault(_cell(lat, lon), []).append((lat, lon))
        _covered_grid = grid


def _grid():
    global _covered_grid
    with _covered_lock:
        if _covered_grid is None:
            try:
                points = json.loads(COVERED_PATH.read_text(encoding="utf-8"))
                if not isinstance(points, list):
                    raise ValueError("covered points must be a list")
                grid = {}
                for point in points:
                    if not isinstance(point, (list, tuple)) or len(point) != 2:
                        raise ValueError("covered point must contain latitude and longitude")
                    lat, lon = point
                    if (isinstance(lat, bool) or isinstance(lon, bool)
                            or not isinstance(lat, (int, float)) or not isinstance(lon, (int, float))
                            or not -90 <= lat <= 90 or not -180 <= lon <= 180):
                        raise ValueError("covered coordinates must be valid latitude/longitude numbers")
                    grid.setdefault(_cell(lat, lon), []).append((lat, lon))
                _covered_grid = grid
            except (OSError, ValueError, TypeError):
                _covered_grid = {}
        return _covered_grid


def covered_near(lat, lon):
    grid = _grid()
    ci, cj = _cell(lat, lon)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            for plat, plon in grid.get((ci + di, cj + dj), ()):
                if _haversine_m(lat, lon, plat, plon) <= COVER_RADIUS_M:
                    return True
    return False


def _densify(path, step_m=10.0):
    out = [tuple(path[0])]
    for p, q in zip(path, path[1:]):
        d = _haversine_m(p[0], p[1], q[0], q[1])
        n = max(1, math.ceil(d / step_m))
        for k in range(1, n + 1):
            f = k / n
            out.append((p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f))
    return out


def measure_cover(path):
    """Return (covered_km, covered_paths) for a [lat, lon] polyline."""
    if len(path) < 2:
        return 0.0, []
    pts = _densify(path)
    near = [covered_near(lat, lon) for lat, lon in pts]
    covered_m = 0.0
    runs = []
    cur = None
    for i in range(len(pts) - 1):
        if near[i] and near[i + 1]:
            covered_m += _haversine_m(*pts[i], *pts[i + 1])
            if cur is None:
                cur = [list(pts[i])]
            cur.append(list(pts[i + 1]))
        elif cur is not None:
            runs.append(cur)
            cur = None
    if cur is not None:
        runs.append(cur)
    return covered_m / 1000.0, runs
