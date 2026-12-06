# Gomy

Gomy is a hackathon trip planner for cities and towns across Malaysia. It plans door-to-door trips combining walking, Grab/Bolt rides, regional bus feeds, and Rapid KL rail (rail routing is Klang Valley-only for now). Prices and times are estimates only.

Live demo: https://gomy-bnit.onrender.com (Render free plan, so the first visit after idle takes about a minute).

## Run the backend

```
python -m venv .venv
```

Activate the venv:

- Linux/macOS: `source .venv/bin/activate`
- Windows PowerShell: `.venv\Scripts\Activate.ps1` (cmd: `.venv\Scripts\activate.bat`)

```
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 0.0.0.0 --port 8000
```

## Tests

```
python -m pip install -r requirements-dev.txt
python -m pytest -q      # backend
cd web && npm test       # frontend (vitest)
```

## Plan API

`GET /api/plan?olat=..&olon=..&dlat=..&dlon=..` plus the preferences (`priority`, `walk`, `keep_dry`, `mobility`, `train`, `ehail`, `bus`, `simulate_rain`) and an optional `depart` (ISO date-time; no offset means Kuala Lumpur time; omitted means now; 10 minutes ago to 72 hours ahead, else 422). The reply has `options`, `notices`, `weather`, `walk_limit_km`, `depart` and `depart_is_now`. Each option has `arrive`, `hazards` and `weather_penalty`; each leg has `start`, `end` and `hazards`. Weather comes from the Open-Meteo hourly forecast and air-quality APIs (no key), cached for 15 minutes per 0.05 degree cell. If Open-Meteo fails, the server falls back to the MET Norway forecast (also no key); `GET /api/health` shows which source answered last. The browser also fetches its own Open-Meteo forecast for the rain card on the planner. Full contract: `docs/plans/2026-12-05-trip-weather.md`.

## Frontend dev server

```
cd web
npm install
npm run dev
```

The dev server proxies `/api` to `http://localhost:8000`. `npm run build` writes `web/dist`, which is committed (the backend serves it, and Render does not run a Node build).

On networks where registry.npmjs.org is blocked, `web/.npmrc` points npm at registry.yarnpkg.com.

## Deploy

### A. Laptop only (safest)

With the venv active (see [Run the backend](#run-the-backend)):

```
python -m uvicorn app:app --host 0.0.0.0 --port 8000
```

### B. Laptop with a public HTTPS link (best for phones)

Start uvicorn with `GOMY_PROXY_HOPS=1` set (with the venv active), then in another terminal start the tunnel.

bash:

```
GOMY_PROXY_HOPS=1 python -m uvicorn app:app --host 0.0.0.0 --port 8000
```

PowerShell:

```
$env:GOMY_PROXY_HOPS="1"; python -m uvicorn app:app --host 0.0.0.0 --port 8000
```

Tunnel:

```
cloudflared tunnel --url http://localhost:8000
```

HTTPS makes "My location" work on phones. Anyone with the link can reach the app. The link stops when the command stops.

### C. Render free web service

`render.yaml` is a Render Blueprint (free plan, Python 3.14.2, repo root); set the Blueprint path to `render.yaml`. Pushes to `main` auto-deploy. Or create the service by hand:

- Build: `pip install -r requirements.txt`
- Start: `uvicorn app:app --host 0.0.0.0 --port $PORT`
- Env: `GOMY_PROXY_HOPS=1`

Deployed and working on Render since 2026-12-05. It sleeps after 15 minutes idle and waking takes up to a minute. The free tier has an ephemeral disk, so the database and photos are lost on restart and redeploy.

### Client IP behind a proxy

Behind a proxy every client arrives from the proxy's IP, so the per-IP limits on reports, votes and shared trips would become one global bucket. Set `GOMY_PROXY_HOPS` to the number of trusted proxies in front of the app (default 0, which uses the connecting IP). Gomy then takes that entry counted from the right of `X-Forwarded-For`, because the client can forge entries on the left but cannot change the one our nearest proxy appends. Use 1 for a cloudflared quick tunnel and 1 for Render. If Render turns out to put more than one proxy in front, all users share one bucket; raise the value. Reports accept photos up to 5 MB, so the proxy should also cap request body size.

## Environment variables

| Variable | Purpose | Default |
|---|---|---|
| `GOMY_DB` | SQLite file path | `gomy.db` |
| `GOMY_UPLOADS` | Photo directory | `uploads` |
| `GOMY_IP_KEY` | 32-byte (64 hex character) key for hashing client IPs; this is the stable per-install secret. If unset, a key is generated and stored in the SQLite `meta` table. | generated per install |
| `GOMY_GTFS` | Set to `off` to skip background bus-feed loading at startup | `on` |
| `GOMY_GTFS_DIR` | Disk cache directory for downloaded bus GTFS zips | `gtfs_cache` |
| `GOMY_PROXY_HOPS` | Trusted proxies in front of the app (see above) | `0` |
| `GOMY_ADMIN_TOKEN` | Enables hiding reports. Unset means the hide route returns 404. | unset |
| `GEMINI_API_KEY` | Free Google AI Studio key. Turns on Gemini-written trip tips and Ask Gomy answers; without it, built-in tips are used. | unset |
| `GOMY_AI_MODEL` | Gemini model tried first for trip tips | `gemini-3.5-flash-lite`, then the `-latest` Flash aliases if Google answers 404 |

Hide a report:

```
curl -X POST -H "X-Admin-Token: $GOMY_ADMIN_TOKEN" https://YOUR-HOST/api/reports/REPORT_ID/hide
```

## Before every demo

- Run each demo trip once so its routes are cached.
- Restarting the server clears the cache.
- Seed the demo reports with `python tools/seed_demo.py` (from the repo root; respects `GOMY_DB`). It adds a "no shelter" report and an accessibility ("narrow footpath") report near Bukit Bintang station for the KL Sentral to Bukit Bintang trip, and skips each report if it already exists.
- Keep a screen recording in case the Wi-Fi fails.

## Known limits

| Limit | Effect | Status |
|---|---|---|
| Cache has no size limit | Memory grows | FIXED: bounded LRU (2000 entries) |
| One shared lock held while waiting for rate limits | Users queue behind each other | FIXED: per-host rate limits |
| No automated tests | Changes can break quietly | FIXED: pytest and vitest suites |
| Stations chosen by straight line | A better station can be missed | Open: rank with routed distances |
| Station points are not entrances | Some walks far too long | Open: add entrance points |
| Departure time drives only the weather and the early-hours notice | Ignores timetable and frequency | Open: time-dependent search |
| Free services are for light use | Not fit for real users. Open-Meteo is free for non-commercial use only | Open: self-host or pay |
| Rate-limit windows across restarts | Counters are DB-backed and keyed by a stable IP hash, so a restart keeps them; they reset only if the database is lost | FIXED: stable GOMY_IP_KEY + DB counters |
| SQLite file and uploads are lost on Render free | Reports and shared trips vanish on restart or redeploy | Open: persistent disk or a managed database |
| This GitHub repo uses the SHA-256 object format | Some hosts may not clone it | Render clones it fine; for other hosts, mirror to a SHA-1 repo |
| npm registry blocked on some networks | `npm install` fails | `web/.npmrc` uses registry.yarnpkg.com |
