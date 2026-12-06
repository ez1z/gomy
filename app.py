from pathlib import Path

from typing import Literal

import json
import mimetypes
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

import assistant
import bus
import engine
import services
import store


@asynccontextmanager
async def lifespan(app):
    store.init()
    if os.environ.get("GOMY_GTFS", "on") != "off":
        bus.start_background_load()  # bus timetables load in the background
    yield


mimetypes.add_type("application/manifest+json", ".webmanifest")

app = FastAPI(title="Gomy", lifespan=lifespan)


@app.get("/api/health")
def health():
    return {"status": "ok", "weather": dict(services.WEATHER_SOURCE), "bus_feeds": bus.status(),
            "ai": assistant.ai_enabled(), "ai_status": assistant.ai_status()}


# Peninsular Malaysia, Sabah and Sarawak. Trips stay within one city or town.
MY_LAT = (0.8, 7.5)
MY_LON = (99.5, 119.5)
MAX_TRIP_KM = 80
DEPART_PAST_SLACK = timedelta(minutes=10)
DEPART_MAX_AHEAD = timedelta(hours=72)


@app.get("/api/plan")
def plan(
    olat: float = Query(..., ge=MY_LAT[0], le=MY_LAT[1]),
    olon: float = Query(..., ge=MY_LON[0], le=MY_LON[1]),
    dlat: float = Query(..., ge=MY_LAT[0], le=MY_LAT[1]),
    dlon: float = Query(..., ge=MY_LON[0], le=MY_LON[1]),
    priority: Literal["budget", "fastest", "mix"] = "mix",
    walk: Literal["little", "some", "lots"] = "some",
    keep_dry: bool = True,
    mobility: bool = False,
    step_free: bool = False,
    train: bool = True,
    ehail: bool = True,
    bus: bool = True,
    fewer_changes: bool = False,
    simulate_rain: bool = False,
    depart: datetime | None = None,
):
    km = engine.haversine_km((olat, olon), (dlat, dlon))
    if km < 0.05:
        raise HTTPException(422, "Start and end are the same place.")
    if km > MAX_TRIP_KM:
        raise HTTPException(422, "Gomy plans trips within a city. Pick two places closer together.")
    now = engine._local_now(None)
    if depart is not None:
        depart = engine._local_now(depart)  # naive = KL time; offsets converted to KL
        if depart < now - DEPART_PAST_SLACK:
            raise HTTPException(422, "That time has passed. Pick a later time.")
        if depart > now + DEPART_MAX_AHEAD:
            raise HTTPException(422, "Pick a time within the next 3 days.")
    prefs = {"priority": priority, "walk": walk, "keep_dry": keep_dry,
             "mobility": mobility, "step_free": step_free, "train": train, "ehail": ehail, "bus": bus,
             "fewer_changes": fewer_changes, "simulate_rain": simulate_rain, "now": now, "depart": depart}
    result = engine.plan(olat, olon, dlat, dlon, prefs)
    paths = engine.walk_paths(result)
    if paths:
        pad = engine.REPORT_PAD_DEG
        pts = [p for path in paths for p in path]
        reports = store.list_reports(
            min(p[1] for p in pts) - pad, min(p[0] for p in pts) - pad,
            max(p[1] for p in pts) + pad, max(p[0] for p in pts) + pad, limit=500)
        engine.attach_reports(result, reports)
    else:
        engine.attach_reports(result, [])
    return result


@app.get("/api/buses/near")
def buses_near(lat: float = Query(..., ge=MY_LAT[0], le=MY_LAT[1]),
               lon: float = Query(..., ge=MY_LON[0], le=MY_LON[1]),
               km: float = Query(0.5, gt=0, le=1.5)):
    return {"state": bus.area_state([(lat, lon)]), "stops": bus.near((lat, lon), km)}


@app.get("/api/buses/route")
def bus_route(name: str = Query(..., max_length=20),
              lat: float = Query(..., ge=MY_LAT[0], le=MY_LAT[1]),
              lon: float = Query(..., ge=MY_LON[0], le=MY_LON[1])):
    return {"patterns": bus.route_patterns(name, (lat, lon))}


@app.get("/api/search")
def search(q: str = Query(...)):
    q = q.strip()
    if not 2 <= len(q) <= 80:
        raise HTTPException(422, "q must be 2 to 80 characters.")
    try:
        return services.search_places(q)
    except services.SearchUnavailable:
        raise HTTPException(502, "Search did not answer. Pick the place on the map.")


KV_LAT = dict(ge=MY_LAT[0], le=MY_LAT[1])   # any place in Malaysia (name kept for history)
KV_LON = dict(ge=MY_LON[0], le=MY_LON[1])


def _proxy_hops():
    try:
        return max(0, int(os.environ.get("GOMY_PROXY_HOPS", "0")))
    except ValueError:
        return 0


def client_ip(request):
    """Client IP for rate limiting. With GOMY_PROXY_HOPS=N, trust only the Nth
    X-Forwarded-For entry from the right (appended by our nearest trusted proxy)."""
    peer = request.client.host if request.client else "unknown"
    hops = _proxy_hops()
    if hops < 1:
        return peer
    header = request.headers.get("x-forwarded-for")
    if not header:
        return peer
    entries = [e.strip() for e in header.split(",") if e.strip()]
    if len(entries) < hops:
        return peer
    return entries[-hops]


def _device(value):
    d = store.valid_uuid(value)
    if d is None:
        raise HTTPException(422, "device_id must be a valid UUID.")
    return d


@app.post("/api/reports", status_code=201)
def create_report(
    request: Request,
    type: str = Form(...),
    lat: float = Form(..., **KV_LAT),
    lon: float = Form(..., **KV_LON),
    device_id: str = Form(...),
    note: str = Form(""),
    photo: UploadFile | None = File(None),
):
    if type not in store.REPORT_TYPES:
        raise HTTPException(422, "type must be one of: " + ", ".join(store.REPORT_TYPES) + ".")
    note = note.strip()
    if len(note) > 200:
        raise HTTPException(422, "Note must be 200 characters or fewer.")
    device_id = _device(device_id)
    data = None
    if photo is not None and photo.filename:
        data = photo.file.read(store.MAX_PHOTO_BYTES + 1)
    ip = client_ip(request)
    try:
        return store.create_report(type, lat, lon, note, device_id, ip, data)
    except store.PhotoTooLarge:
        raise HTTPException(413, "Photo must be 5 MB or smaller.")
    except store.PhotoTooManyPixels:
        raise HTTPException(422, "That photo is too large. Try a smaller one.")
    except store.BadPhoto:
        raise HTTPException(422, "Photo must be an image.")
    except store.RateLimited:
        raise HTTPException(429, "Too many reports. Try again later.")


@app.get("/api/reports")
def list_reports(bbox: str = Query(...)):
    try:
        min_lon, min_lat, max_lon, max_lat = (float(x) for x in bbox.split(","))
    except ValueError:
        raise HTTPException(422, "bbox must be minLon,minLat,maxLon,maxLat.")
    if min_lon > max_lon or min_lat > max_lat:
        raise HTTPException(422, "bbox must be minLon,minLat,maxLon,maxLat.")
    return store.list_reports(min_lon, min_lat, max_lon, max_lat)


@app.get("/api/reports/{report_id}/photo")
def report_photo(report_id: str):
    path = store.photo_file(report_id)
    if path is None:
        raise HTTPException(404, "Photo not found.")
    return FileResponse(path, media_type="image/jpeg",
                        headers={"X-Content-Type-Options": "nosniff"})


class VoteBody(BaseModel):
    device_id: str
    still_there: bool


@app.post("/api/reports/{report_id}/votes")
def vote_report(request: Request, report_id: str, body: VoteBody):
    try:
        rep = store.vote(report_id, _device(body.device_id), body.still_there, client_ip(request))
    except store.VoteLimited:
        raise HTTPException(429, "Too many votes. Try again later.")
    if rep is None:
        raise HTTPException(404, "Report not found.")
    return rep


@app.post("/api/reports/{report_id}/hide")
def hide_report(report_id: str, x_admin_token: str | None = Header(None)):
    expected = os.environ.get("GOMY_ADMIN_TOKEN")
    if not expected:
        raise HTTPException(404, "Not found.")
    if x_admin_token is None or not secrets.compare_digest(x_admin_token.encode(), expected.encode()):
        raise HTTPException(403, "Forbidden.")
    rep = store.hide(report_id)
    if rep is None:
        raise HTTPException(404, "Report not found.")
    return rep


class TripPrefs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    priority: Literal["budget", "fastest", "mix"] = "mix"
    walk: Literal["little", "some", "lots"] = "some"
    keep_dry: bool = True
    mobility: bool = False
    step_free: bool = False
    train: bool = True
    ehail: bool = True
    bus: bool = True
    fewer_changes: bool = False


class TripBody(BaseModel):
    olat: float = Field(..., **KV_LAT)
    olon: float = Field(..., **KV_LON)
    dlat: float = Field(..., **KV_LAT)
    dlon: float = Field(..., **KV_LON)
    origin_label: str = Field("", max_length=120)
    destination_label: str = Field("", max_length=120)
    preferences: TripPrefs = Field(default_factory=TripPrefs)
    option_name: str = Field("", max_length=120)


@app.post("/api/trips", status_code=201)
def create_trip(request: Request, body: TripBody):
    try:
        tid = store.create_trip(body.olat, body.olon, body.dlat, body.dlon, body.origin_label,
                                body.destination_label, body.preferences.model_dump(),
                                body.option_name, client_ip(request))
    except store.TripLimited:
        raise HTTPException(429, "Too many shared trips. Try again later.")
    return {"id": tid}


@app.get("/api/trips/{trip_id}")
def get_trip(trip_id: str):
    trip = store.get_trip(trip_id)
    if trip is None:
        raise HTTPException(404, "Trip not found or expired.")
    return trip


class AssistBody(BaseModel):
    option: dict
    origin_label: str = Field("", max_length=120)
    destination_label: str = Field("", max_length=120)
    weather: dict = Field(default_factory=dict)
    preferences: dict = Field(default_factory=dict)
    question: str = Field("", max_length=300)
    history: list = Field(default_factory=list, max_length=6)
    others: list = Field(default_factory=list, max_length=6)


ASSIST_MAX_BYTES = 30000


@app.post("/api/assist")
def assist(request: Request, body: AssistBody):
    data = body.model_dump()
    if len(json.dumps(data, default=str)) > ASSIST_MAX_BYTES:
        raise HTTPException(413, "That trip is too large to send.")
    try:
        return assistant.advise(data, client_ip(request))
    except Exception:
        raise HTTPException(502, "Trip tips are not available right now.")


# Later tasks add /api routes ABOVE this line. The static mount must stay the
# LAST thing registered, otherwise it would shadow the API routes.
_dist = Path(__file__).parent / "web" / "dist"


class _WebFiles(StaticFiles):
    """The built web app. Hashed assets cache for a year; the HTML page is always
    revalidated, so a new deploy shows up on the next load instead of hours later."""

    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        if path.startswith("assets/"):
            resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            resp.headers["Cache-Control"] = "no-cache"
        return resp


if _dist.is_dir():
    app.mount("/", _WebFiles(directory=_dist, html=True), name="web")
