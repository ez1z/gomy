import io
import uuid

from PIL import Image

import engine

DEV = str(uuid.uuid4())
FORM = {"type": "blocked", "lat": "3.13", "lon": "101.69", "device_id": DEV}
BBOX = "101.6,3.0,101.8,3.2"


def _jpeg_exif():
    exif = Image.Exif()
    exif[0x010F] = "TestCam"
    buf = io.BytesIO()
    Image.new("RGB", (50, 50), "green").save(buf, "JPEG", exif=exif)
    return buf.getvalue()


def _post(client, data=None, files=None):
    return client.post("/api/reports", data={**FORM, **(data or {})}, files=files)


def test_create_accessibility_report(client):
    r = _post(client, {"type": "narrow_path"})
    assert r.status_code == 201 and r.json()["type"] == "narrow_path"


def test_create_without_photo(client):
    r = _post(client, {"note": "  tree down  "})
    assert r.status_code == 201
    j = r.json()
    assert j["note"] == "tree down" and j["photo_url"] is None and j["status"] == "active"
    assert j["created_at"].endswith("Z") and "device_id" not in j
    assert (j["still_there_count"], j["gone_count"]) == (0, 0)


def test_create_with_photo_strips_exif(client, tmp_path):
    r = _post(client, files={"photo": ("a.jpg", _jpeg_exif(), "image/jpeg")})
    assert r.status_code == 201
    j = r.json()
    assert j["photo_url"] == f"/api/reports/{j['id']}/photo"
    saved = tmp_path / "uploads" / f"{j['id']}.jpg"
    assert len(Image.open(saved).getexif()) == 0
    p = client.get(j["photo_url"])
    assert p.status_code == 200 and p.headers["content-type"] == "image/jpeg"
    assert client.get("/api/reports/nope/photo").status_code == 404


def test_bad_photo_and_oversize(client):
    r = _post(client, files={"photo": ("a.jpg", b"hello", "image/jpeg")})
    assert r.status_code == 422 and r.json()["detail"] == "Photo must be an image."
    r = _post(client, files={"photo": ("a.jpg", b"x" * (5 * 1024 * 1024 + 10), "image/jpeg")})
    assert r.status_code == 413


def test_validation(client):
    assert _post(client, {"note": "x" * 201}).status_code == 422
    assert _post(client, {"type": "lava"}).status_code == 422
    assert _post(client, {"device_id": "abc"}).status_code == 422
    assert _post(client, {"lat": "10"}).status_code == 422
    assert _post(client, {"lon": "50"}).status_code == 422


def test_device_rate_limit(client):
    for _ in range(5):
        assert _post(client).status_code == 201
    r = _post(client)
    assert r.status_code == 429
    assert r.json() == {"detail": "Too many reports. Try again later."}
    assert _post(client, {"device_id": str(uuid.uuid4())}).status_code == 201


def test_ip_rate_limit(client):
    for _ in range(20):
        assert _post(client, {"device_id": str(uuid.uuid4())}).status_code == 201
    assert _post(client, {"device_id": str(uuid.uuid4())}).status_code == 429


def test_bbox_filter_and_errors(client):
    a = _post(client, {"lat": "3.13", "lon": "101.69"}).json()
    _post(client, {"lat": "3.50", "lon": "101.90"})
    ids = [r["id"] for r in client.get("/api/reports", params={"bbox": BBOX}).json()]
    assert ids == [a["id"]]
    for bad in ("1,2,3", "a,b,c,d", "101.8,3.2,101.6,3.0"):
        assert client.get("/api/reports", params={"bbox": bad}).status_code == 422
    assert client.get("/api/reports").status_code == 422


def test_vote_endpoint(client):
    rid = _post(client).json()["id"]
    d = str(uuid.uuid4())
    for _ in range(2):
        j = client.post(f"/api/reports/{rid}/votes", json={"device_id": d, "still_there": True}).json()
    assert j["still_there_count"] == 1
    assert client.post("/api/reports/zzz/votes", json={"device_id": d, "still_there": True}).status_code == 404
    assert client.post(f"/api/reports/{rid}/votes", json={"device_id": "bad", "still_there": True}).status_code == 422


def test_same_ip_gone_votes_do_not_resolve(client):
    rid = _post(client).json()["id"]
    for _ in range(3):
        j = client.post(f"/api/reports/{rid}/votes",
                        json={"device_id": str(uuid.uuid4()), "still_there": False}).json()
    assert j["status"] == "active" and j["gone_count"] == 3


def test_vote_on_resolved_or_hidden_is_404(client, monkeypatch):
    import store
    a = _post(client).json()["id"]
    b = _post(client).json()["id"]
    with store._lock, store._conn:
        store._conn.execute("UPDATE reports SET status='resolved' WHERE id=?", (a,))
        store._conn.execute("UPDATE reports SET status='hidden' WHERE id=?", (b,))
    for rid in (a, b):
        r = client.post(f"/api/reports/{rid}/votes", json={"device_id": str(uuid.uuid4()), "still_there": True})
        assert r.status_code == 404 and "type" not in r.json()


def test_vote_ip_limit(client):
    rid = _post(client).json()["id"]
    for _ in range(60):
        assert client.post(f"/api/reports/{rid}/votes",
                           json={"device_id": str(uuid.uuid4()), "still_there": True}).status_code == 200
    r = client.post(f"/api/reports/{rid}/votes", json={"device_id": str(uuid.uuid4()), "still_there": True})
    assert r.status_code == 429 and r.json() == {"detail": "Too many votes. Try again later."}


def test_bomb_via_api_422_and_limited_client_not_decoded(client, monkeypatch):
    import store
    buf = io.BytesIO()
    Image.new("1", (12000, 12000)).save(buf, "PNG")
    r = _post(client, files={"photo": ("a.png", buf.getvalue(), "image/png")})
    assert r.status_code == 422 and r.json()["detail"] == "That photo is too large. Try a smaller one."
    for _ in range(5):
        _post(client)
    calls = []
    monkeypatch.setattr(store, "process_photo", lambda d: calls.append(1))
    r = _post(client, files={"photo": ("a.jpg", _jpeg_exif(), "image/jpeg")})
    assert r.status_code == 429 and calls == []


def test_photo_nosniff(client):
    j = _post(client, files={"photo": ("a.jpg", _jpeg_exif(), "image/jpeg")}).json()
    assert client.get(j["photo_url"]).headers["x-content-type-options"] == "nosniff"


def test_hide_auth(client, monkeypatch):
    rid = _post(client).json()["id"]
    url = f"/api/reports/{rid}/hide"
    monkeypatch.delenv("GOMY_ADMIN_TOKEN", raising=False)
    assert client.post(url, headers={"X-Admin-Token": "s"}).status_code == 404
    monkeypatch.setenv("GOMY_ADMIN_TOKEN", "s3cret")
    assert client.post(url).status_code == 403
    assert client.post(url, headers={"X-Admin-Token": "café".encode("utf8")}).status_code == 403
    assert client.post(url, headers={"X-Admin-Token": "nope"}).status_code == 403
    r = client.post(url, headers={"X-Admin-Token": "s3cret"})
    assert r.status_code == 200 and r.json()["status"] == "hidden"
    assert client.get("/api/reports", params={"bbox": BBOX}).json() == []
    assert client.post("/api/reports/zzz/hide", headers={"X-Admin-Token": "s3cret"}).status_code == 404


TRIP = {"olat": 3.13, "olon": 101.69, "dlat": 3.15, "dlon": 101.71,
        "origin_label": "A", "destination_label": "B",
        "preferences": {"walk": "some"}, "option_name": "Train"}


def test_trips(client):
    r = client.post("/api/trips", json=TRIP)
    assert r.status_code == 201
    tid = r.json()["id"]
    assert len(tid) == 12
    got = client.get(f"/api/trips/{tid}").json()
    assert got["origin_label"] == "A" and got["preferences"]["walk"] == "some"
    assert got["expires_at"].endswith("Z")
    assert client.get("/api/trips/missing").status_code == 404
    assert client.post("/api/trips", json={**TRIP, "olat": 50}).status_code == 422
    assert client.post("/api/trips", json={**TRIP, "origin_label": "x" * 121}).status_code == 422


def test_trip_preferences_strict_and_ip_limit(client):
    bad = {**TRIP, "preferences": {"walk": "some", "evil": "x" * 1000}}
    assert client.post("/api/trips", json=bad).status_code == 422
    assert client.post("/api/trips", json={**TRIP, "preferences": {"priority": "x"}}).status_code == 422
    full = {"priority": "budget", "walk": "lots", "keep_dry": False, "mobility": True,
            "step_free": True, "train": False, "ehail": False, "bus": False, "fewer_changes": True}
    tid = client.post("/api/trips", json={**TRIP, "preferences": full}).json()["id"]
    assert client.get(f"/api/trips/{tid}").json()["preferences"] == full
    for _ in range(29):
        assert client.post("/api/trips", json=TRIP).status_code == 201
    r = client.post("/api/trips", json=TRIP)
    assert r.status_code == 429 and r.json() == {"detail": "Too many shared trips. Try again later."}


def test_plan_attaches_reports(client, monkeypatch):
    rep = _post(client, {"lat": "3.1002", "lon": "101.6050"}).json()

    def fake(olat, olon, dlat, dlon, prefs, services=None):
        return {"options": [{"legs": [{"mode": "walk",
                                       "path": [[3.1, 101.6], [3.1, 101.61]]}]}],
                "notices": [], "weather": {}, "walk_limit_km": 1.2}

    monkeypatch.setattr(engine, "plan", fake)
    j = client.get("/api/plan", params={"olat": 3.13, "olon": 101.69, "dlat": 3.15, "dlon": 101.71}).json()
    assert [r["id"] for r in j["options"][0]["reports"]] == [rep["id"]]
    assert engine.NOTICE_REPORTS in j["notices"]


def test_photo_over_25mp_vs_non_image(client):
    buf = io.BytesIO()
    Image.new("1", (6000, 5000)).save(buf, "PNG")
    r = _post(client, files={"photo": ("a.png", buf.getvalue(), "image/png")})
    assert r.status_code == 422 and r.json()["detail"] == "That photo is too large. Try a smaller one."
    r = _post(client, files={"photo": ("a.txt", b"hello", "text/plain")})
    assert r.status_code == 422 and r.json()["detail"] == "Photo must be an image."


def test_flooded_report_listed_then_ages_out(client, monkeypatch):
    from datetime import timedelta

    import store

    r = _post(client, {"type": "flooded"})
    assert r.status_code == 201 and r.json()["type"] == "flooded"
    _post(client, {"type": "blocked"})
    types = {x["type"] for x in client.get("/api/reports", params={"bbox": BBOX}).json()}
    assert types == {"flooded", "blocked"}
    later = store._now() + timedelta(hours=store.FLOOD_HOURS + 1)
    monkeypatch.setattr(store, "_now", lambda: later)
    types = {x["type"] for x in client.get("/api/reports", params={"bbox": BBOX}).json()}
    assert types == {"blocked"}
