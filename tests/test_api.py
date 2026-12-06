import pytest

import engine
import services

OK = {"olat": 3.13, "olon": 101.69, "dlat": 3.15, "dlon": 101.71}


def _stub(monkeypatch):
    calls = []

    def fake(olat, olon, dlat, dlon, prefs, services=None):
        calls.append((olat, olon, dlat, dlon, prefs))
        return {"options": [], "notices": [], "weather": {}, "walk_limit_km": 1.2}

    monkeypatch.setattr(engine, "plan", fake)
    return calls


def test_plan_passthrough_and_defaults(client, monkeypatch):
    calls = _stub(monkeypatch)
    r = client.get("/api/plan", params=OK)
    assert r.status_code == 200
    assert r.json()["walk_limit_km"] == 1.2
    prefs = calls[0][4]
    assert prefs["priority"] == "mix" and prefs["walk"] == "some"
    assert prefs["keep_dry"] is True and prefs["mobility"] is False
    assert prefs["step_free"] is False
    assert prefs["train"] is True and prefs["ehail"] is True
    assert prefs["simulate_rain"] is False and prefs["fewer_changes"] is False
    assert prefs["depart"] is None and prefs["now"].utcoffset().total_seconds() == 8 * 3600


def test_plan_bool_params(client, monkeypatch):
    calls = _stub(monkeypatch)
    client.get("/api/plan", params={**OK, "train": 0, "simulate_rain": "true",
                                   "fewer_changes": "true", "step_free": "true"})
    assert calls[0][4]["train"] is False and calls[0][4]["simulate_rain"] is True
    assert calls[0][4]["fewer_changes"] is True and calls[0][4]["step_free"] is True


def test_plan_rejects_bad_input(client, monkeypatch):
    _stub(monkeypatch)
    assert client.get("/api/plan", params={**OK, "olat": 9}).status_code == 422
    assert client.get("/api/plan", params={**OK, "dlon": 100}).status_code == 422
    assert client.get("/api/plan", params={**OK, "priority": "x"}).status_code == 422
    assert client.get("/api/plan", params={**OK, "walk": "far"}).status_code == 422
    assert client.get("/api/plan", params={"olat": 3.1}).status_code == 422


def test_plan_same_place(client, monkeypatch):
    calls = _stub(monkeypatch)
    r = client.get("/api/plan", params={**OK, "dlat": 3.13001, "dlon": 101.69001})
    assert r.status_code == 422
    assert r.json()["detail"] == "Start and end are the same place."
    assert not calls


# ---- departure time ----

from datetime import datetime, timedelta, timezone  # noqa: E402

NOW = datetime(2026, 12, 5, 14, 0, tzinfo=engine.KL_TZ)


def _pin_now(monkeypatch):
    monkeypatch.setattr(engine, "_kl_now", lambda: NOW)


@pytest.mark.parametrize("value, expected", [
    ("2026-12-05T17:30", datetime(2026, 12, 5, 17, 30)),             # naive = KL time
    ("2026-12-05T17:30:00+08:00", datetime(2026, 12, 5, 17, 30)),
    ("2026-12-05T09:30:00Z", datetime(2026, 12, 5, 17, 30)),          # UTC -> KL
    ("2026-12-05T11:30:00+02:00", datetime(2026, 12, 5, 17, 30)),
    ("2026-12-05T13:50", datetime(2026, 12, 5, 13, 50)),              # 10 min slack
    ("2026-12-08T14:00", datetime(2026, 12, 8, 14, 0)),               # exactly 72 h
])
def test_plan_depart_parsed_as_kl(client, monkeypatch, value, expected):
    _pin_now(monkeypatch)
    calls = _stub(monkeypatch)
    r = client.get("/api/plan", params={**OK, "depart": value})
    assert r.status_code == 200, r.text
    got = calls[0][4]["depart"]
    assert got.utcoffset() == timedelta(hours=8)
    assert got.replace(tzinfo=None) == expected
    assert calls[0][4]["now"] == NOW


@pytest.mark.parametrize("value, detail", [
    ("2026-12-05T13:49", "That time has passed. Pick a later time."),
    ("2026-12-05T05:49:00Z", "That time has passed. Pick a later time."),
    ("2026-12-08T14:01", "Pick a time within the next 3 days."),
    ("2026-12-08T06:01:00+00:00", "Pick a time within the next 3 days."),
])
def test_plan_depart_out_of_range(client, monkeypatch, value, detail):
    _pin_now(monkeypatch)
    calls = _stub(monkeypatch)
    r = client.get("/api/plan", params={**OK, "depart": value})
    assert r.status_code == 422
    assert r.json() == {"detail": detail}
    assert not calls


def test_plan_depart_unparseable(client, monkeypatch):
    _pin_now(monkeypatch)
    calls = _stub(monkeypatch)
    for bad in ("tomorrow", "2026-13-05T10:00", "5pm"):
        assert client.get("/api/plan", params={**OK, "depart": bad}).status_code == 422
    assert not calls


def test_search_ok(client, monkeypatch):
    hit = [{"name": "KLCC", "detail": "KL", "lat": 3.15, "lon": 101.71}]
    monkeypatch.setattr(services, "search_places", lambda q: hit)
    r = client.get("/api/search", params={"q": " klcc "})
    assert r.status_code == 200 and r.json() == hit


def test_search_length(client, monkeypatch):
    monkeypatch.setattr(services, "search_places", lambda q: [])
    assert client.get("/api/search", params={"q": "a"}).status_code == 422
    assert client.get("/api/search", params={"q": " a "}).status_code == 422
    assert client.get("/api/search", params={"q": "x" * 81}).status_code == 422
    assert client.get("/api/search").status_code == 422


def test_search_unavailable(client, monkeypatch):
    def boom(q):
        raise services.SearchUnavailable("down")

    monkeypatch.setattr(services, "search_places", boom)
    r = client.get("/api/search", params={"q": "klcc"})
    assert r.status_code == 502
    assert r.json() == {"detail": "Search did not answer. Pick the place on the map."}


# ---- reports in /api/plan, real engine with fake services ----

import uuid

import store

SHORT = {"olat": 3.1341, "olon": 101.6865, "dlat": 3.1370, "dlon": 101.6890,
         "train": "false", "ehail": "false"}


class _Svc:
    def route(self, profile, a, b):
        km = engine.haversine_km(a, b) * 1.2
        return {"km": km, "min": km / 4.8 * 60, "routed": True,
                "path": [list(a), [a[0], b[1]], list(b)]}

    def rain_now(self, lat, lon):
        return False

    def measure_cover(self, path):
        return 0.0, []


def _real_engine_with_fake_services(monkeypatch):
    real = engine.plan
    monkeypatch.setattr(engine, "plan",
                        lambda *a, **k: real(*a, services=_Svc(), **{x: v for x, v in k.items() if x != "services"}))


def _seed(lat=3.1341, lon=101.6878):
    return store.create_report("no_shelter", lat, lon, "seeded", str(uuid.uuid4()), "ip")


def test_real_engine_attaches_reports_and_notice(client, monkeypatch):
    _real_engine_with_fake_services(monkeypatch)
    rep = _seed()
    body = client.get("/api/plan", params=SHORT).json()
    assert body["options"]
    assert [r["id"] for r in body["options"][0]["reports"]] == [rep["id"]]
    assert engine.NOTICE_REPORTS in body["notices"]


def test_hidden_report_excluded_from_plan(client, monkeypatch):
    _real_engine_with_fake_services(monkeypatch)
    rep = _seed()
    store.hide(rep["id"])
    body = client.get("/api/plan", params=SHORT).json()
    assert body["options"][0]["reports"] == []
    assert engine.NOTICE_REPORTS not in body["notices"]


def test_hidden_report_photo_is_404(client):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(buf, "JPEG")
    rep = store.create_report("blocked", 3.13, 101.69, "", str(uuid.uuid4()), "ip", buf.getvalue())
    assert client.get(rep["photo_url"]).status_code == 200
    store.hide(rep["id"])
    assert client.get(rep["photo_url"]).status_code == 404


def test_real_engine_depart_fields(client, monkeypatch):
    _pin_now(monkeypatch)
    _real_engine_with_fake_services(monkeypatch)
    body = client.get("/api/plan", params={**SHORT, "depart": "2026-12-05T17:30"}).json()
    assert body["depart"] == "2026-12-05T17:30:00+08:00" and body["depart_is_now"] is False
    leg = body["options"][0]["legs"][0]
    assert leg["start"] == body["depart"] and body["options"][0]["arrive"] == leg["end"]
    # _Svc has no forecast: weather is unknown, never an error
    assert body["weather"]["known"] is False and body["weather"]["level"] == "ok"
    body = client.get("/api/plan", params=SHORT).json()
    assert body["depart"] == "2026-12-05T14:00:00+08:00" and body["depart_is_now"] is True


def test_plan_anywhere_in_malaysia_within_a_city(client, monkeypatch):
    import engine as eng
    seen = []
    monkeypatch.setattr(eng, "plan", lambda *a, **k: seen.append(a[:4]) or
                        {"options": [], "notices": [], "weather": {}, "walk_limit_km": 1.2,
                         "depart": "", "depart_is_now": True})
    # George Town, Penang: accepted now
    r = client.get("/api/plan", params={"olat": 5.4141, "olon": 100.3288,
                                        "dlat": 5.3547, "dlon": 100.3011})
    assert r.status_code == 200 and seen
    # KL to Penang is not a city trip
    r = client.get("/api/plan", params={"olat": 3.1390, "olon": 101.6869,
                                        "dlat": 5.4141, "dlon": 100.3288})
    assert r.status_code == 422 and "within a city" in r.json()["detail"]
    # Bangkok is outside
    r = client.get("/api/plan", params={"olat": 13.75, "olon": 100.50, "dlat": 13.76, "dlon": 100.51})
    assert r.status_code == 422


def test_icons_and_manifest_are_served(client):
    r = client.get("/manifest.webmanifest")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/manifest+json")
    assert r.json()["icons"]
    for path in ("/favicon.ico", "/apple-touch-icon.png", "/og-image.png", "/logo-128.png"):
        assert client.get(path).status_code == 200
    assert 'og:image' in client.get("/").text
