import hashlib
import hmac
import io
import uuid

import pytest
from PIL import Image

import engine
import store

DEV = str(uuid.uuid4())


def _jpeg_with_exif():
    img = Image.new("RGB", (40, 30), "red")
    exif = Image.Exif()
    exif[0x010F] = "TestCam"
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


def test_photo_exif_stripped():
    raw = _jpeg_with_exif()
    assert len(Image.open(io.BytesIO(raw)).getexif()) > 0
    out = store.process_photo(raw)
    assert len(Image.open(io.BytesIO(out)).getexif()) == 0


def test_photo_downscaled_and_rejects_garbage():
    big = io.BytesIO()
    Image.new("RGB", (3000, 1000), "blue").save(big, "PNG")
    assert max(Image.open(io.BytesIO(store.process_photo(big.getvalue()))).size) == 1600
    with pytest.raises(store.BadPhoto):
        store.process_photo(b"not an image")
    with pytest.raises(store.PhotoTooLarge):
        store.process_photo(b"x" * (5 * 1024 * 1024 + 1))


def test_vote_upsert_and_auto_resolve():
    rep = store.create_report("blocked", 3.13, 101.69, "", DEV, "ip")
    d1 = str(uuid.uuid4())
    store.vote(rep["id"], d1, False)
    r = store.vote(rep["id"], d1, False)
    assert r["gone_count"] == 1
    r = store.vote(rep["id"], d1, True)
    assert (r["gone_count"], r["still_there_count"]) == (0, 1)
    for i in range(3):
        r = store.vote(rep["id"], str(uuid.uuid4()), False, f"10.0.0.{i}")
    assert r["gone_count"] == 3 and r["status"] == "resolved"
    assert store.vote(rep["id"], str(uuid.uuid4()), True) is None  # resolved: no more votes


def test_sybil_votes_from_one_ip_do_not_resolve():
    rep = store.create_report("blocked", 3.13, 101.69, "", DEV, "ip")
    for _ in range(3):
        r = store.vote(rep["id"], str(uuid.uuid4()), False, "9.9.9.9")
    assert r["gone_count"] == 3 and r["status"] == "active"


def test_raw_ip_never_stored():
    store.create_report("blocked", 3.13, 101.69, "", DEV, "203.0.113.7")
    with store._lock:
        rows = store._conn.execute("SELECT ip_hash FROM reports").fetchall()
    assert "203.0.113.7" not in rows[0][0] and len(rows[0][0]) == 64


def test_ip_hash_is_stable_across_reopen(tmp_path, monkeypatch):
    monkeypatch.delenv("GOMY_IP_KEY", raising=False)
    db_path = tmp_path / "stable.db"
    store.init(db_path, tmp_path / "uploads")
    before = store.ip_hash("203.0.113.7")
    store.close()
    store.init(db_path, tmp_path / "uploads")
    assert store.ip_hash("203.0.113.7") == before


def test_ip_hash_uses_configured_key(monkeypatch):
    key_hex = "ab" * 32
    monkeypatch.setenv("GOMY_IP_KEY", key_hex)
    store.init()
    expected = hmac.new(bytes.fromhex(key_hex), b"203.0.113.7", hashlib.sha256).hexdigest()
    assert store.ip_hash("203.0.113.7") == expected


def test_generated_ip_key_persists_in_meta_and_is_reused(tmp_path, monkeypatch):
    monkeypatch.delenv("GOMY_IP_KEY", raising=False)
    db_path = tmp_path / "generated.db"
    store.init(db_path, tmp_path / "uploads")
    hashed = store.ip_hash("203.0.113.7")
    with store._lock:
        key_hex = store._conn.execute("SELECT v FROM meta WHERE k = 'ip_key'").fetchone()[0]
    assert len(bytes.fromhex(key_hex)) == 32
    store.close()
    store.init(db_path, tmp_path / "uploads")
    assert store.ip_hash("203.0.113.7") == hashed


def test_ip_hash_is_64_hex_and_excludes_raw_ip():
    raw_ip = "198.51.100.42"
    result = store.ip_hash(raw_ip)
    assert len(result) == 64
    int(result, 16)
    assert raw_ip not in result


def test_invalid_configured_ip_key_fails_during_init(monkeypatch):
    monkeypatch.setenv("GOMY_IP_KEY", "bad-key")
    with pytest.raises(RuntimeError, match="GOMY_IP_KEY"):
        store.init()


def test_decompression_bomb_rejected():
    buf = io.BytesIO()
    Image.new("1", (12000, 12000)).save(buf, "PNG")
    assert len(buf.getvalue()) < 100_000
    with pytest.raises(store.PhotoTooManyPixels):
        store.process_photo(buf.getvalue())


def test_over_25mp_is_distinct_from_bad_photo():
    buf = io.BytesIO()
    Image.new("1", (6000, 5000)).save(buf, "PNG")  # 30 MP, below Pillow's bomb warning
    with pytest.raises(store.PhotoTooManyPixels):
        store.process_photo(buf.getvalue())
    assert not issubclass(store.PhotoTooManyPixels, store.BadPhoto)


def test_jpeg_comment_does_not_survive():
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(buf, "JPEG", comment=b"secret")
    assert Image.open(io.BytesIO(buf.getvalue())).info.get("comment") == b"secret"
    out = store.process_photo(buf.getvalue())
    assert "comment" not in Image.open(io.BytesIO(out)).info
    assert b"secret" not in out


def test_no_orphan_photo_on_insert_failure(tmp_path, monkeypatch):
    img = io.BytesIO()
    Image.new("RGB", (10, 10)).save(img, "PNG")
    monkeypatch.setattr(store, "_report_limited", lambda *a: False)
    with store._lock:
        store._conn.execute("DROP TABLE report_votes")
        store._conn.execute("DROP TABLE reports")
        store._conn.execute("CREATE TABLE reports (id TEXT PRIMARY KEY)")
    with pytest.raises(Exception):
        store.create_report("blocked", 3.13, 101.69, "", DEV, "ip", img.getvalue())
    assert list((tmp_path / "uploads").glob("*.jpg")) == []


def test_trip_expiry():
    tid = store.create_trip(3.1, 101.6, 3.2, 101.7, "A", "B", {"walk": "some"}, "Train")
    assert store.get_trip(tid)["preferences"] == {"walk": "some"}
    with store._lock, store._conn:
        store._conn.execute("UPDATE shared_trips SET expires_at = '2000-01-01T00:00:00Z'")
    assert store.get_trip(tid) is None


def _result(path):
    return {"options": [{"legs": [{"mode": "walk", "path": path},
                                  {"mode": "train", "path": [[3.5, 101.9], [3.5, 101.95]]}]}],
            "notices": []}


def test_attach_reports_distance():
    path = [[3.1000, 101.6000], [3.1000, 101.6100]]  # ~1.1 km east-west
    near = {"id": "n", "lat": 3.1002, "lon": 101.6050}   # ~22 m north of the middle
    far = {"id": "f", "lat": 3.1005, "lon": 101.6050}    # ~55 m
    transit = {"id": "t", "lat": 3.5, "lon": 101.92}     # on a train leg only
    res = engine.attach_reports(_result(path), [near, far, transit])
    assert [r["id"] for r in res["options"][0]["reports"]] == ["n"]
    assert engine.NOTICE_REPORTS in res["notices"]


def test_attach_reports_notice_deduped():
    res = _result([[3.1, 101.6], [3.1, 101.61]])
    rep_ = [{"id": "n", "lat": 3.1, "lon": 101.605}]
    engine.attach_reports(res, rep_)
    engine.attach_reports(res, rep_)
    assert res["notices"].count(engine.NOTICE_REPORTS) == 1


def test_attach_reports_empty_and_cap():
    res = engine.attach_reports(_result([[3.1, 101.6], [3.1, 101.61]]), [])
    assert res["options"][0]["reports"] == [] and res["notices"] == []
    many = [{"id": str(i), "lat": 3.1, "lon": 101.6 + i * 1e-5} for i in range(15)]
    res = engine.attach_reports(_result([[3.1, 101.6], [3.1, 101.61]]), many)
    assert len(res["options"][0]["reports"]) == 10
