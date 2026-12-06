import json
import threading
from pathlib import Path

import pytest

import services

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _fresh_caches():
    services.clear_caches()
    yield
    services.clear_caches()


# ---- LRU cache ----

def test_lru_evicts_oldest():
    c = services.LRUCache(2)
    c.set("a", 1)
    c.set("b", 2)
    c.set("c", 3)
    assert c.get("a") is None
    assert c.get("b") == 2 and c.get("c") == 3


def test_lru_get_refreshes_recency():
    c = services.LRUCache(2)
    c.set("a", 1)
    c.set("b", 2)
    c.get("a")
    c.set("c", 3)
    assert c.get("b") is None
    assert c.get("a") == 1


# ---- route ----

A = (3.1342, 101.6869)
B = (3.1466, 101.7108)


def test_route_parses_and_flips_coords(monkeypatch):
    urls = []

    def fake(url, timeout=12):
        urls.append(url)
        return load("walk.json")

    monkeypatch.setattr(services, "http_get_json", fake)
    r = services.route("foot", A, B)
    assert r["routed"] is True
    assert r["km"] == pytest.approx(3.784)
    assert r["min"] == pytest.approx(3031.7 / 60)
    assert r["path"][0] == [3.133888, 101.687082]
    assert urls[0] == (
        "https://routing.openstreetmap.de/routed-foot/route/v1/driving/"
        "101.6869,3.1342;101.7108,3.1466?overview=full&geometries=geojson"
    )


def test_route_car_url(monkeypatch):
    urls = []
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: urls.append(u) or load("car.json"))
    r = services.route("car", A, B)
    assert "routed-car" in urls[0]
    assert r["km"] == pytest.approx(4.9381)


def test_route_cached(monkeypatch):
    calls = []
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: calls.append(u) or load("walk.json"))
    services.route("foot", A, B)
    services.route("foot", (3.134200001, 101.6869), B)  # same at 5 dp
    assert len(calls) == 1
    services.route("car", A, B)
    assert len(calls) == 2


def test_route_none_on_exception(monkeypatch):
    def boom(url, timeout=12):
        raise TimeoutError("slow")

    monkeypatch.setattr(services, "http_get_json", boom)
    assert services.route("foot", A, B) is None


def test_route_none_on_bad_code_and_not_cached(monkeypatch):
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: {"code": "NoRoute"})
    assert services.route("foot", A, B) is None
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: load("walk.json"))
    assert services.route("foot", A, B) is not None


def test_route_none_on_malformed(monkeypatch):
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: {"code": "Ok", "routes": []})
    assert services.route("foot", A, B) is None


# ---- rain ----

def wx(precip=0.0, code=0):
    return {"current": {"precipitation": precip, "weather_code": code}}


@pytest.mark.parametrize("precip,code,expected", [
    (0.03, 0, True),
    (0.0, 0, False),
    (0.0, 51, True),
    (0.0, 67, True),
    (0.0, 68, False),
    (0.0, 80, True),
    (0.0, 82, True),
    (0.0, 83, False),
    (0.0, 95, True),
    (0.0, 99, True),
    (0.0, 3, False),
])
def test_rain_logic(monkeypatch, precip, code, expected):
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: wx(precip, code))
    assert services.rain_now(3.14, 101.69) is expected


def test_rain_fixture_and_url(monkeypatch):
    urls = []
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: urls.append(u) or load("weather.json"))
    assert services.rain_now(3.14, 101.69) is True
    assert "current=precipitation,rain,showers,weather_code" in urls[0]
    assert "latitude=3.14" in urls[0] and "longitude=101.69" in urls[0]


def test_rain_failure_none(monkeypatch):
    def boom(url, timeout=12):
        raise OSError("down")

    monkeypatch.setattr(services, "http_get_json", boom)
    assert services.rain_now(3.14, 101.69) is None
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: {"nope": 1})
    assert services.rain_now(3.14, 101.69) is None


def test_rain_cache_and_ttl(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(services, "_clock", lambda: now[0])
    calls = []
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: calls.append(u) or wx(0, 0))
    services.rain_now(3.141, 101.691)
    services.rain_now(3.144, 101.694)  # same 2 dp cell
    assert len(calls) == 1
    now[0] += 601
    services.rain_now(3.141, 101.691)
    assert len(calls) == 2


# ---- search ----

def test_search_mapping(monkeypatch):
    urls = []
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: urls.append(u) or load("nom_klcc.json"))
    res = services.search_places("KLCC")
    assert res[0] == {
        "name": "Suria KLCC",
        "detail": "Lorong Kuda, Kuala Lumpur City Centre, Kampung Cendana",
        "lat": 3.1573751,
        "lon": 101.7123797,
    }
    assert isinstance(res[1]["lat"], float)
    assert len(urls) == 1
    u = urls[0]
    assert "format=jsonv2" in u and "limit=6" in u and "countrycodes=my" in u
    assert "viewbox=101.2,3.6,102.0,2.5" in u and "bounded=1" in u


def test_search_name_fallback_to_display(monkeypatch):
    item = {"lat": "3.1", "lon": "101.7", "name": "", "display_name": "Foo Place, Bar Road, KL, Malaysia"}
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: [item])
    r = services.search_places("foo")[0]
    assert r["name"] == "Foo Place"
    assert r["detail"] == "Bar Road, KL, Malaysia"


def test_search_retry_unbounded_and_filters(monkeypatch):
    urls = []
    inside = {"lat": "3.0557", "lon": "101.7009", "name": "Asia Pacific University",
              "display_name": "Asia Pacific University, Jalan Teknologi 6, Sungai Besi"}
    outside = {"lat": "5.4", "lon": "100.3", "name": "Penang Thing", "display_name": "Penang Thing, Penang"}

    def fake(u, timeout=12):
        urls.append(u)
        return [] if "bounded=1" in u else [outside, inside]

    monkeypatch.setattr(services, "http_get_json", fake)
    res = services.search_places("Asia Pacific University")
    assert len(urls) == 2 and "bounded=0" in urls[1] and "viewbox=101.2,3.6,102.0,2.5" in urls[1]
    assert [r["name"] for r in res] == ["Asia Pacific University", "Penang Thing"]


def test_search_cached_by_lowercase(monkeypatch):
    calls = []
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: calls.append(u) or load("nom_klcc.json"))
    services.search_places("KLCC")
    services.search_places("klcc")
    assert len(calls) == 1


def test_search_failure_raises(monkeypatch):
    def boom(url, timeout=12):
        raise OSError("down")

    monkeypatch.setattr(services, "http_get_json", boom)
    with pytest.raises(services.SearchUnavailable):
        services.search_places("KLCC")


# ---- OSM walking access ----

def test_osm_access_aggregates_tags_and_caches(monkeypatch):
    calls = []
    payload = {"elements": [
        {"type": "way", "tags": {"highway": "steps"}},
        {"type": "way", "tags": {"highway": "footway", "width": "1.0 m"}},
        {"type": "way", "tags": {"highway": "path", "surface": "gravel"}},
        {"type": "way", "tags": {"highway": "path", "wheelchair": "no"}},
    ]}

    def fake(url, timeout=None):
        calls.append((url, timeout))
        return payload

    monkeypatch.setattr(services, "http_get_json", fake)
    path = [[3.1, 101.7], [3.101, 101.701]]
    expected = {"width_class": "narrow", "surface": "uneven", "steps": True}
    assert services.osm_access(path) == expected
    assert services.osm_access(path) == expected
    assert len(calls) == 1
    url, timeout = calls[0]
    assert url.startswith("https://overpass-api.de/api/interpreter?data=")
    query = services.urllib.parse.unquote(url.split("data=", 1)[1])
    assert query.startswith('[out:json][timeout:5];way["highway"~"^(footway|path|pedestrian|steps|corridor|')
    assert timeout == services.OSM_TIMEOUT_S == 5


def test_osm_access_failure_returns_none(monkeypatch):
    def fail(url, timeout=None):
        assert timeout == services.OSM_TIMEOUT_S == 5
        raise OSError("offline")

    monkeypatch.setattr(services, "http_get_json", fail)
    assert services.osm_access([[3.1, 101.7], [3.101, 101.701]]) is None
    monkeypatch.setattr(services, "http_get_json", lambda url, timeout=12: {"elements": "bad"})
    assert services.osm_access([[3.2, 101.7], [3.201, 101.701]]) is None


# ---- covered walkways ----

@pytest.fixture
def covered():
    # a covered line along lat 3.1, lon 101.7000 -> 101.7010 (about 111 m)
    services.set_covered_points([[3.1, 101.7 + i * 0.0001] for i in range(11)])
    yield
    services.set_covered_points(None)


def test_covered_near(covered):
    assert services.covered_near(3.1, 101.7005) is True
    assert services.covered_near(3.10010, 101.7005) is True   # ~11 m
    assert services.covered_near(3.1005, 101.7005) is False   # ~55 m


def test_measure_cover_partial(covered):
    path = [[3.1, 101.7], [3.1, 101.7010], [3.1, 101.7030]]
    km, paths = services.measure_cover(path)
    assert 0.09 < km < 0.15          # ~111 m covered plus the cover radius, tail is not
    assert len(paths) == 1
    assert paths[0][0] == [3.1, 101.7]
    assert paths[0][-1][1] < 101.7015


def test_measure_cover_none(covered):
    km, paths = services.measure_cover([[3.2, 101.7], [3.2, 101.71]])
    assert km == 0.0 and paths == []


def test_measure_cover_two_runs(covered):
    # leaves the cover to the north then comes back: two covered runs
    path = [[3.1, 101.7000], [3.1, 101.7003], [3.1010, 101.7003], [3.1, 101.7003], [3.1, 101.7008]]
    km, paths = services.measure_cover(path)
    assert len(paths) == 2


def test_measure_cover_short_inputs(covered):
    assert services.measure_cover([]) == (0.0, [])
    assert services.measure_cover([[3.1, 101.7]]) == (0.0, [])


def test_covered_lazy_load_from_file(monkeypatch, tmp_path):
    f = tmp_path / "covered.json"
    f.write_text("[[3.1, 101.7]]")
    services.set_covered_points(None)
    monkeypatch.setattr(services, "COVERED_PATH", f)
    assert services.covered_near(3.1, 101.7) is True
    services.set_covered_points(None)


@pytest.mark.parametrize("contents", [None, "{not json", "[1,2,3]", '{"a":1}'])
def test_covered_invalid_file_gracefully_degrades(monkeypatch, tmp_path, contents):
    path = tmp_path / "covered.json"
    if contents is not None:
        path.write_text(contents)
    monkeypatch.setattr(services, "COVERED_PATH", path)
    services.set_covered_points(None)
    try:
        assert services.covered_near(3.1, 101.7) is False
        assert services.measure_cover([[3.1, 101.7], [3.1, 101.71]]) == (0.0, [])
    finally:
        services.set_covered_points(None)


# ---- http_get_json + rate limit ----

class FakeResp:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_http_get_json_sets_user_agent(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout=None):
        seen["ua"] = req.get_header("User-agent")
        seen["timeout"] = timeout
        return FakeResp(b'{"ok": 1}')

    monkeypatch.setattr(services.urllib.request, "urlopen", fake_urlopen)
    assert services.http_get_json("https://api.open-meteo.com/x") == {"ok": 1}
    assert seen["ua"] == "Gomy/0.1 (hackathon demo)"
    assert seen["timeout"] == 12


def test_rate_limit_spaces_same_host(monkeypatch):
    now = [100.0]
    slept = []

    def fake_sleep(s):
        slept.append(s)
        now[0] += s

    monkeypatch.setattr(services, "_clock", lambda: now[0])
    monkeypatch.setattr(services, "_sleep", fake_sleep)
    services._last_request.clear()
    services._throttle("routing.openstreetmap.de")
    assert slept == []
    now[0] += 0.4
    services._throttle("routing.openstreetmap.de")
    assert slept == [pytest.approx(0.6)]
    # zero-interval host never sleeps
    services._throttle("api.open-meteo.com")
    services._throttle("api.open-meteo.com")
    assert len(slept) == 1


def test_rate_limit_is_per_host(monkeypatch):
    release = threading.Event()
    entered = threading.Event()
    monkeypatch.setattr(services, "_clock", lambda: 0.0)

    def slow_sleep(s):
        if threading.current_thread().name == "slow":
            entered.set()
            release.wait(5)

    monkeypatch.setattr(services, "_sleep", slow_sleep)
    services._last_request.clear()
    services._throttle("nominatim.openstreetmap.org")  # first call, no wait

    t = threading.Thread(target=services._throttle, args=("nominatim.openstreetmap.org",), name="slow")
    t.start()
    assert entered.wait(2)  # blocked inside the nominatim wait
    done = []

    def other():
        services._throttle("routing.openstreetmap.de")
        done.append(1)

    t2 = threading.Thread(target=other, name="other")
    t2.start()
    t2.join(2)
    assert done == [1]  # other host not blocked
    release.set()
    t.join(2)


# ---- circuit breaker and timeouts ----

def _breaker_env(monkeypatch, behaviour):
    """Fake clock + fake urlopen; behaviour(url, timeout) returns bytes or raises."""
    now = [1000.0]
    calls = []
    monkeypatch.setattr(services, "_clock", lambda: now[0])
    monkeypatch.setattr(services, "_sleep", lambda s: None)

    def fake_urlopen(req, timeout=None):
        calls.append((req.full_url, timeout))
        return FakeResp(behaviour(req.full_url, timeout))

    monkeypatch.setattr(services.urllib.request, "urlopen", fake_urlopen)
    return now, calls


def test_timeouts_per_service(monkeypatch):
    _, calls = _breaker_env(monkeypatch, lambda u, t: b'{"code":"NoRoute","current":{}}')
    services.route("foot", A, B)  # OSRM, then the Valhalla fallback
    services.rain_now(3.1, 101.6)
    assert [t for _, t in calls] == [5, 5, 4]
    assert services.SEARCH_TIMEOUT_S == 12


def _hosts(calls):
    return [services.urllib.parse.urlsplit(u).hostname for u, _ in calls]


OSRM, VALHALLA = "routing.openstreetmap.de", "valhalla1.openstreetmap.de"


def test_breaker_skips_host_after_timeout_and_recovers(monkeypatch):
    state = {"fail": True}

    def behaviour(url, timeout):
        if state["fail"]:
            raise TimeoutError("timed out")
        return json.dumps(load("walk.json")).encode()

    now, calls = _breaker_env(monkeypatch, behaviour)
    assert services.route("foot", A, B) is None
    assert _hosts(calls) == [OSRM, VALHALLA]
    # within 60 s: both routers are skipped without any request
    now[0] += 59
    assert services.route("foot", (3.2, 101.7), B) is None
    assert len(calls) == 2
    # other hosts are unaffected
    assert services.rain_now(3.1, 101.6) is None and len(calls) == 3
    # after 60 s the host is tried again
    now[0] += 2
    state["fail"] = False
    assert services.route("foot", (3.2, 101.7), B)["routed"] is True
    assert len(calls) == 4


def test_breaker_trips_on_connection_error(monkeypatch):
    def behaviour(url, timeout):
        raise services.urllib.error.URLError("refused")

    _, calls = _breaker_env(monkeypatch, behaviour)
    services.route("foot", A, B)
    services.route("car", A, B)
    assert _hosts(calls) == [OSRM, VALHALLA]


def test_breaker_does_not_trip_on_4xx(monkeypatch):
    def behaviour(url, timeout):
        raise services.urllib.error.HTTPError(url, 400, "bad", {}, None)

    _, calls = _breaker_env(monkeypatch, behaviour)
    assert services.route("foot", A, B) is None
    assert services.route("foot", (3.2, 101.7), B) is None
    assert _hosts(calls) == [OSRM, VALHALLA, OSRM, VALHALLA]


# ---- Valhalla fallback router ----

def _encode6(points):
    out, plat, plon = [], 0, 0
    for lat, lon in points:
        for v, prev in ((round(lat * 1e6), plat), (round(lon * 1e6), plon)):
            d = v - prev
            d = ~(d << 1) if d < 0 else d << 1
            while d >= 0x20:
                out.append(chr((0x20 | (d & 0x1F)) + 63))
                d >>= 5
            out.append(chr(d + 63))
        plat, plon = round(lat * 1e6), round(lon * 1e6)
    return "".join(out)


def valhalla_reply(points, km=1.9, sec=1400):
    return {"trip": {"status": 0, "summary": {"length": km, "time": sec},
                     "legs": [{"shape": _encode6(points)}]}}


def test_polyline6_round_trip():
    pts = [[3.134206, 101.686867], [3.140001, 101.7], [3.1466, 101.7108]]
    assert services._decode_polyline6(_encode6(pts)) == pts


def test_route_falls_back_to_valhalla(monkeypatch):
    pts = [[3.1342, 101.6869], [3.14, 101.7], [3.1466, 101.7108]]
    urls = []

    def fake(u, timeout=12):
        urls.append(u)
        if "routing.openstreetmap.de" in u:
            raise TimeoutError("slow")
        return valhalla_reply(pts, km=1.9, sec=1440)

    monkeypatch.setattr(services, "http_get_json", fake)
    r = services.route("foot", A, B)
    assert r == {"km": 1.9, "min": 24.0, "path": pts, "routed": True}
    assert "valhalla1.openstreetmap.de/route?json=" in urls[1]
    assert "pedestrian" in services.urllib.parse.unquote(urls[1])
    # cached: no more calls
    services.route("foot", A, B)
    assert len(urls) == 2


def test_route_valhalla_car_costing_and_failure(monkeypatch):
    urls = []

    def fake(u, timeout=12):
        urls.append(u)
        if "routing.openstreetmap.de" in u:
            return {"code": "NoRoute"}
        return {"trip": {"status": 442}}

    monkeypatch.setattr(services, "http_get_json", fake)
    assert services.route("car", A, B) is None
    assert '"costing":"auto"' in services.urllib.parse.unquote(urls[1])


# ---- hourly forecast and air quality ----

T0 = 1796400000  # 2026-12-05 00:00 KL, first hour in the fixtures


def test_forecast_parses_fixture_and_url(monkeypatch):
    urls = []
    monkeypatch.setattr(services, "http_get_json",
                        lambda u, timeout=12: urls.append((u, timeout)) or load("forecast.json"))
    rows = services.forecast(3.1341, 101.6865)
    assert len(rows) == 96 and [r["t"] for r in rows] == sorted(r["t"] for r in rows)
    assert rows[0]["t"] == T0
    assert set(rows[0]) == {"t", "precip", "prob", "code", "feels", "uv", "gust", "is_day"}
    assert rows[17] == {"t": T0 + 17 * 3600, "precip": 9.1, "prob": 90, "code": 65,
                        "feels": 30.0, "uv": 3.0, "gust": 18.4, "is_day": 1}
    assert rows[18]["code"] == 95 and rows[18]["gust"] == 55.8
    assert rows[95]["precip"] is None and rows[95]["code"] is None and rows[95]["is_day"] == 0
    url, timeout = urls[0]
    assert timeout == services.WEATHER_TIMEOUT_S
    assert url.startswith("https://api.open-meteo.com/v1/forecast?latitude=3.15&longitude=101.7&")
    assert ("hourly=precipitation,precipitation_probability,weather_code,apparent_temperature,"
            "uv_index,wind_gusts_10m,is_day") in url
    assert "timeformat=unixtime" in url and "forecast_days=4" in url
    assert "timezone=Asia%2FKuala_Lumpur" in url


def test_air_quality_parses_fixture_and_url(monkeypatch):
    urls = []
    monkeypatch.setattr(services, "http_get_json",
                        lambda u, timeout=12: urls.append(u) or load("air.json"))
    rows = services.air_quality(3.1341, 101.6865)
    assert len(rows) == 96
    assert rows[17] == {"t": T0 + 17 * 3600, "aqi": 165, "pm25": 82.4}
    assert rows[3] == {"t": T0 + 3 * 3600, "aqi": None, "pm25": None}
    assert urls[0].startswith(
        "https://air-quality-api.open-meteo.com/v1/air-quality?latitude=3.15&longitude=101.7&")
    assert "hourly=us_aqi,pm2_5" in urls[0] and "timeformat=unixtime" in urls[0]
    assert "air-quality-api.open-meteo.com" in services.HOST_INTERVALS


def test_forecast_cell_grid():
    assert services.forecast_cell(3.1341, 101.6865) == (3.15, 101.7)
    assert services.forecast_cell(3.124, 101.674) == (3.1, 101.65)


def test_forecast_cached_per_cell_with_ttl(monkeypatch):
    now = [1000.0]
    calls = []
    monkeypatch.setattr(services, "_clock", lambda: now[0])
    monkeypatch.setattr(services, "http_get_json",
                        lambda u, timeout=12: calls.append(u) or load("forecast.json"))
    services.forecast(3.141, 101.691)
    services.forecast(3.159, 101.709)  # same 0.05 degree cell
    assert len(calls) == 1
    services.air_quality(3.141, 101.691)  # separate cache and host
    assert len(calls) == 2
    now[0] += services.FORECAST_TTL_S - 1
    services.forecast(3.141, 101.691)
    assert len(calls) == 2
    now[0] += 2
    services.forecast(3.141, 101.691)
    assert len(calls) == 3


def test_forecast_tolerates_nulls_and_ragged_columns(monkeypatch):
    data = {"hourly": {"time": [T0 + 3600, T0, "bad", None],
                       "precipitation": [None, "x", 1.0],
                       "weather_code": [61.0],
                       "is_day": [True, 1]}}
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: data)
    rows = services.forecast(3.14, 101.69)
    assert [r["t"] for r in rows] == [T0, T0 + 3600]
    assert rows[0] == {"t": T0, "precip": None, "prob": None, "code": None, "feels": None,
                       "uv": None, "gust": None, "is_day": 1}
    assert rows[1]["code"] == 61 and rows[1]["precip"] is None and rows[1]["is_day"] is None


@pytest.mark.parametrize("payload", [
    {}, [], None, {"hourly": None}, {"hourly": {}}, {"hourly": {"time": "x"}},
    {"hourly": {"time": []}}, {"hourly": {"time": ["a", "b"]}}, {"error": True, "reason": "bad"},
])
def test_forecast_malformed_is_none_and_not_cached(monkeypatch, payload):
    calls = []
    monkeypatch.setattr(services, "http_get_json", lambda u, timeout=12: calls.append(u) or payload)
    assert services.forecast(3.14, 101.69) is None
    assert services.air_quality(3.14, 101.69) is None
    assert services.forecast(3.14, 101.69) is None
    assert len([u for u in calls if "open-meteo" in u]) == 3  # nothing cached


def test_forecast_and_air_failure_none(monkeypatch):
    def boom(u, timeout=12):
        raise TimeoutError("slow")

    monkeypatch.setattr(services, "http_get_json", boom)
    assert services.forecast(3.14, 101.69) is None
    assert services.air_quality(3.14, 101.69) is None


def test_forecast_breaker_per_host(monkeypatch):
    def behaviour(url, timeout):
        if "air-quality" in url:
            raise TimeoutError("timed out")
        return json.dumps(load("forecast.json")).encode()

    _, calls = _breaker_env(monkeypatch, behaviour)
    assert services.air_quality(3.14, 101.69) is None
    assert services.air_quality(3.34, 101.39) is None  # breaker open: no request
    assert services.forecast(3.14, 101.69) is not None
    assert len(calls) == 2


# ---- MET Norway fallback for the hourly forecast ----

def _metno(symbol="rain", precip=1.2, prob=None):
    nxt = {"summary": {"symbol_code": symbol}, "details": {"precipitation_amount": precip}}
    if prob is not None:
        nxt["details"]["probability_of_precipitation"] = prob
    return {"properties": {"timeseries": [
        {"time": "2026-12-05T10:00:00Z", "data": {
            "instant": {"details": {"air_temperature": 29.5, "wind_speed_of_gust": 5.0}},
            "next_1_hours": nxt}},
        {"time": "2026-12-05T09:00:00Z", "data": {
            "instant": {"details": {"air_temperature": 30.0}},
            "next_1_hours": {"summary": {"symbol_code": "clearsky_day"}, "details": {"precipitation_amount": 0}}}},
        {"time": "2026-12-08T00:00:00Z", "data": {"instant": {"details": {}}, "next_6_hours": {}}},
        {"time": "junk", "data": {}},
    ]}}


def test_metno_rows_maps_symbols_and_skips_six_hour_steps():
    rows = services.metno_rows(_metno())
    assert [r["t"] for r in rows] == [1796461200, 1796464800]  # 09:00 and 10:00 UTC
    dry, wet = rows
    assert dry["code"] == 0 and dry["prob"] == 0 and dry["is_day"] == 1
    assert wet["code"] == 63 and wet["prob"] == 75 and wet["precip"] == 1.2
    assert wet["gust"] == 18.0 and wet["feels"] == 29.5


def test_metno_rows_prefers_given_probability_and_reads_thunder():
    rows = services.metno_rows(_metno("heavyrainshowersandthunder_night", 3.0, prob=62))
    assert rows[-1]["code"] == 95 and rows[-1]["prob"] == 62 and rows[-1]["is_day"] == 0
    assert services.metno_rows({"nope": 1}) is None
    assert services.metno_rows(None) is None


def test_forecast_falls_back_to_metno(monkeypatch):
    calls = []

    def fake(url, timeout=12):
        calls.append(url)
        if "open-meteo" in url:
            raise OSError("blocked")
        return _metno()

    monkeypatch.setattr(services, "http_get_json", fake)
    rows = services.forecast(3.14, 101.69)
    assert rows and rows[-1]["prob"] == 75
    assert any("api.met.no" in u for u in calls)
    assert services.WEATHER_SOURCE["last"] == "met.no"
    n = len(calls)
    services.forecast(3.14, 101.69)  # met.no result is cached
    assert sum("api.met.no" in u for u in calls[n:]) == 0


def test_forecast_none_when_both_fail(monkeypatch):
    def boom(url, timeout=12):
        raise OSError("down")
    monkeypatch.setattr(services, "http_get_json", boom)
    assert services.forecast(3.0, 101.5) is None
