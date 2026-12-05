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
    assert prefs["train"] is True and prefs["ehail"] is True
    assert prefs["simulate_rain"] is False


def test_plan_bool_params(client, monkeypatch):
    calls = _stub(monkeypatch)
    client.get("/api/plan", params={**OK, "train": 0, "simulate_rain": "true"})
    assert calls[0][4]["train"] is False and calls[0][4]["simulate_rain"] is True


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
