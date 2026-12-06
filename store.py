"""SQLite store for citizen reports, votes and shared trips."""
import hashlib
import hmac
import io
import json
import os
import secrets
import sqlite3
import threading
import uuid
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageOps

REPORT_TYPES = ("blocked", "no_sidewalk", "no_shelter", "unsafe", "flooded",
                "narrow_path", "uneven_surface", "no_ramp")
MAX_PHOTO_BYTES = 5 * 1024 * 1024
DEVICE_LIMIT_PER_HOUR = 5
IP_LIMIT_PER_HOUR = 20
TRIP_DAYS = 30
FLOOD_HOURS = 24  # standing water drains: a flooded report stops showing after a day
TRIP_LIMIT_PER_HOUR = 30
VOTE_LIMIT_PER_HOUR = 60
MAX_PIXELS = 25_000_000
RESOLVE_MIN_GONE = 3

_lock = threading.RLock()
_conn = None
_uploads = None
_ip_key = None

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    k TEXT PRIMARY KEY,
    v TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    note TEXT,
    photo_path TEXT,
    device_id TEXT NOT NULL,
    ip_hash TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reports_loc ON reports (lat, lon);
CREATE INDEX IF NOT EXISTS idx_reports_device ON reports (device_id, created_at);
CREATE INDEX IF NOT EXISTS idx_reports_ip ON reports (ip_hash, created_at);
CREATE TABLE IF NOT EXISTS report_votes (
    report_id TEXT NOT NULL REFERENCES reports(id),
    device_id TEXT NOT NULL,
    still_there INTEGER NOT NULL,
    ip_hash TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (report_id, device_id)
);
CREATE TABLE IF NOT EXISTS shared_trips (
    id TEXT PRIMARY KEY,
    olat REAL NOT NULL, olon REAL NOT NULL,
    dlat REAL NOT NULL, dlon REAL NOT NULL,
    origin_label TEXT, destination_label TEXT,
    preferences TEXT NOT NULL,
    option_name TEXT,
    ip_hash TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""


class RateLimited(Exception):
    pass


class VoteLimited(RateLimited):
    pass


class TripLimited(RateLimited):
    pass


class BadPhoto(Exception):
    pass


class PhotoTooLarge(Exception):
    pass


class PhotoTooManyPixels(Exception):
    """Decoded size above MAX_PIXELS (distinct from BadPhoto: the file is a real image)."""


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_ip_key():
    """Return the stable HMAC key, preferring an explicitly configured key."""
    global _ip_key
    with _lock:
        configured = os.environ.get("GOMY_IP_KEY")
        if configured is not None:
            try:
                key = bytes.fromhex(configured)
            except ValueError as e:
                raise RuntimeError("GOMY_IP_KEY must be exactly 64 hexadecimal characters") from e
            if len(configured) != 64 or len(key) != 32:
                raise RuntimeError("GOMY_IP_KEY must be exactly 64 hexadecimal characters (32 bytes)")
            _ip_key = key
            return key
        if _ip_key is not None:
            return _ip_key

        db = _db()
        row = db.execute("SELECT v FROM meta WHERE k = 'ip_key'").fetchone()
        if row is None:
            with db:
                db.execute("INSERT OR IGNORE INTO meta (k, v) VALUES ('ip_key', ?)",
                           (secrets.token_bytes(32).hex(),))
            row = db.execute("SELECT v FROM meta WHERE k = 'ip_key'").fetchone()
        try:
            key = bytes.fromhex(row["v"])
        except (TypeError, ValueError) as e:
            raise RuntimeError("stored ip_key must be 64 hexadecimal characters") from e
        if len(key) != 32:
            raise RuntimeError("stored ip_key must be exactly 32 bytes")
        _ip_key = key
        return key


def ip_hash(ip):
    return hmac.new(_load_ip_key(), str(ip).encode(), hashlib.sha256).hexdigest()


def _now():
    return datetime.now(timezone.utc)


def init(db_path=None, uploads_dir=None):
    """(Re)open the database. Reads GOMY_DB / GOMY_UPLOADS when args are None."""
    global _conn, _uploads, _ip_key
    with _lock:
        _ip_key = None
        if _conn is not None:
            _conn.close()
        db_path = db_path or os.environ.get("GOMY_DB") or "gomy.db"
        _uploads = Path(uploads_dir or os.environ.get("GOMY_UPLOADS") or "uploads")
        _conn = sqlite3.connect(str(db_path), check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        with _conn:
            _conn.executescript(_SCHEMA)
        _load_ip_key()


def close():
    global _conn, _ip_key
    with _lock:
        if _conn is not None:
            _conn.close()
            _conn = None
        _ip_key = None


def _db():
    if _conn is None:
        init()
    return _conn


def valid_uuid(value):
    """Return the canonical string of a valid UUID, else None."""
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        return None


_REPORT_SELECT = """
SELECT r.id, r.type, r.lat, r.lon, r.note, r.photo_path, r.status, r.created_at,
  (SELECT COUNT(*) FROM report_votes v WHERE v.report_id = r.id AND v.still_there = 1) AS still_there_count,
  (SELECT COUNT(*) FROM report_votes v WHERE v.report_id = r.id AND v.still_there = 0) AS gone_count
FROM reports r
"""


def _report_json(row):
    return {
        "id": row["id"], "type": row["type"], "lat": row["lat"], "lon": row["lon"],
        "note": row["note"],
        "photo_url": f"/api/reports/{row['id']}/photo" if row["photo_path"] else None,
        "status": row["status"], "created_at": row["created_at"],
        "still_there_count": row["still_there_count"],
        "gone_count": row["gone_count"],
    }


def process_photo(data):
    """Re-encode to a metadata-free JPEG (max side 1600). Raises BadPhoto."""
    if len(data) > MAX_PHOTO_BYTES:
        raise PhotoTooLarge()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(data))
            if img.width * img.height > MAX_PIXELS:
                raise PhotoTooManyPixels()
            img.load()
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB")
    except (BadPhoto, PhotoTooManyPixels):
        raise
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        raise PhotoTooManyPixels()
    except Exception:
        raise BadPhoto()
    img.thumbnail((1600, 1600))
    img.info.clear()  # drop JPEG comments and any other carried-over metadata
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)  # no exif= argument: metadata is dropped
    return out.getvalue()


def _count(db, table, col, value, since):
    return db.execute(f"SELECT COUNT(*) FROM {table} WHERE {col} = ? AND created_at > ?",
                      (value, since)).fetchone()[0]


def _report_limited(db, device_id, iph, since):
    return (_count(db, "reports", "device_id", device_id, since) >= DEVICE_LIMIT_PER_HOUR
            or _count(db, "reports", "ip_hash", iph, since) >= IP_LIMIT_PER_HOUR)


def create_report(type_, lat, lon, note, device_id, client_ip, photo_bytes=None):
    iph = ip_hash(client_ip)
    since = _iso(_now() - timedelta(hours=1))
    with _lock:  # cheap pre-check so a limited client cannot make us decode images
        if _report_limited(_db(), device_id, iph, since):
            raise RateLimited()
    jpeg = process_photo(photo_bytes) if photo_bytes else None
    rid = str(uuid.uuid4())
    now = _now()
    with _lock:
        db = _db()
        if _report_limited(db, device_id, iph, since):
            raise RateLimited()
        photo_path = None
        try:
            if jpeg:
                _uploads.mkdir(parents=True, exist_ok=True)
                photo_path = _uploads / f"{rid}.jpg"
                photo_path.write_bytes(jpeg)
            with db:
                db.execute(
                    "INSERT INTO reports (id, type, lat, lon, note, photo_path, device_id, ip_hash, status, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
                    (rid, type_, lat, lon, note or None,
                     str(photo_path) if photo_path else None, device_id, iph, _iso(now)))
        except Exception:
            if photo_path is not None:
                photo_path.unlink(missing_ok=True)
            raise
        return get_report(rid)


def get_report(rid):
    with _lock:
        row = _db().execute(_REPORT_SELECT + " WHERE r.id = ?", (rid,)).fetchone()
    return _report_json(row) if row else None


def list_reports(min_lon, min_lat, max_lon, max_lat, limit=200):
    with _lock:
        rows = _db().execute(
            _REPORT_SELECT + " WHERE r.status = 'active' AND r.lat BETWEEN ? AND ?"
            " AND r.lon BETWEEN ? AND ? AND (r.type != 'flooded' OR r.created_at > ?)"
            " ORDER BY r.created_at DESC, r.rowid DESC LIMIT ?",
            (min_lat, max_lat, min_lon, max_lon,
             _iso(_now() - timedelta(hours=FLOOD_HOURS)), limit)).fetchall()
    return [_report_json(r) for r in rows]


def photo_file(rid):
    with _lock:
        row = _db().execute("SELECT photo_path FROM reports WHERE id = ? AND status != 'hidden'",
                            (rid,)).fetchone()
    if not row or not row["photo_path"]:
        return None
    p = Path(row["photo_path"])
    return p if p.is_file() else None


def vote(rid, device_id, still_there, client_ip="unknown"):
    """Upsert one vote per device. None if the report is unknown or not active."""
    iph = ip_hash(client_ip)
    with _lock:
        db = _db()
        row = db.execute("SELECT status FROM reports WHERE id = ?", (rid,)).fetchone()
        if row is None or row["status"] != "active":
            return None
        since = _iso(_now() - timedelta(hours=1))
        if _count(db, "report_votes", "ip_hash", iph, since) >= VOTE_LIMIT_PER_HOUR:
            raise VoteLimited()
        with db:
            db.execute(
                "INSERT INTO report_votes (report_id, device_id, still_there, ip_hash, created_at)"
                " VALUES (?, ?, ?, ?, ?) ON CONFLICT(report_id, device_id)"
                " DO UPDATE SET still_there = excluded.still_there, ip_hash = excluded.ip_hash,"
                " created_at = excluded.created_at",
                (rid, device_id, 1 if still_there else 0, iph, _iso(_now())))
            rep = get_report(rid)
            gone_ips = db.execute(
                "SELECT COUNT(DISTINCT ip_hash) FROM report_votes WHERE report_id = ? AND still_there = 0",
                (rid,)).fetchone()[0]
            if (rep["gone_count"] >= RESOLVE_MIN_GONE and rep["gone_count"] > rep["still_there_count"]
                    and gone_ips >= RESOLVE_MIN_GONE):
                db.execute("UPDATE reports SET status = 'resolved' WHERE id = ?", (rid,))
        return get_report(rid)


def hide(rid):
    with _lock:
        db = _db()
        with db:
            cur = db.execute("UPDATE reports SET status = 'hidden' WHERE id = ?", (rid,))
        if cur.rowcount == 0:
            return None
        return get_report(rid)


def create_trip(olat, olon, dlat, dlon, origin_label, destination_label, preferences, option_name,
                client_ip="unknown"):
    tid = secrets.token_urlsafe(9)
    now = _now()
    iph = ip_hash(client_ip)
    with _lock:
        db = _db()
        if _count(db, "shared_trips", "ip_hash", iph, _iso(now - timedelta(hours=1))) >= TRIP_LIMIT_PER_HOUR:
            raise TripLimited()
        with db:
            db.execute(
                "INSERT INTO shared_trips (id, olat, olon, dlat, dlon, origin_label, destination_label,"
                " preferences, option_name, ip_hash, created_at, expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (tid, olat, olon, dlat, dlon, origin_label, destination_label,
                 json.dumps(preferences or {}), option_name, iph, _iso(now),
                 _iso(now + timedelta(days=TRIP_DAYS))))
    return tid


def get_trip(tid):
    with _lock:
        row = _db().execute("SELECT * FROM shared_trips WHERE id = ?", (tid,)).fetchone()
    if row is None or row["expires_at"] <= _iso(_now()):
        return None
    return {
        "id": row["id"], "olat": row["olat"], "olon": row["olon"],
        "dlat": row["dlat"], "dlon": row["dlon"],
        "origin_label": row["origin_label"], "destination_label": row["destination_label"],
        "preferences": json.loads(row["preferences"]), "option_name": row["option_name"],
        "created_at": row["created_at"], "expires_at": row["expires_at"],
    }
