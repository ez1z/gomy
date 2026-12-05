# Gomy: build architecture

For the team building Gomy. State: 5 December 2026. Covers what exists now and the full vision.

Companion file for design: `gomy-ui-architecture.md`.

**Labels:** **Built** = in the code today. **Proposed** = design only, nothing written.

## 1. Architecture today (Built)

```mermaid
flowchart LR
  subgraph Phone
    UI[React screen]
    LS[(localStorage<br/>preferences)]
  end
  subgraph Server[One FastAPI process]
    API[app.py]
    ENG[engine.py]
    SVC[services.py<br/>cache + rate limit]
    F[(rail.zip<br/>covered.json)]
  end
  UI --- LS
  UI -->|/api/plan, /api/search| API
  API --> ENG --> SVC
  API --> SVC
  ENG --> F
  SVC --> F
  SVC --> R[routing.openstreetmap.de]
  SVC --> W[Open-Meteo]
  SVC --> N[Nominatim]
  UI --> T[OpenStreetMap tiles]
```

One process serves both the API and the built screen. There is no database.

### Planning pipeline

1. **Candidates:** Grab/Bolt only, walk only, and train with walk or Grab/Bolt at each end (Dijkstra on the rail graph). Stations are picked using straight-line distance x 1.3.
2. **Refine:** replace each walk and car estimate with a street route.
3. **Measure:** time, cost, walking, covered share.
4. **Filter:** by walking limit.
5. **Rank:** by priority, with a rain penalty on open-air walking.
6. **Badge:** Fastest, Cheapest, Least walking.

## 2. Target architecture (Proposed)

```mermaid
flowchart LR
  PWA[Web app / PWA] --> CDN[Static hosting]
  PWA --> GW[Gomy API]
  GW --> PL[Journey planner]
  GW --> RP[Reports service]
  GW --> GEO[Own geocoder<br/>with suggestions]
  PL --> RT[Own walking and<br/>driving router]
  PL --> TD[(Rail, bus, KTM<br/>timetables)]
  PL --> LIVE[(Live vehicle cache)]
  ING[Feed ingester] --> LIVE
  ING --> GTFS[data.gov.my feeds]
  PL --> DB[(Postgres + PostGIS)]
  RP --> DB
  RP --> OBJ[(Photo storage)]
  PL --> WX[Weather]
```

### What changes, and why

| Need | Today | Target |
|---|---|---|
| Walk under cover | Cover is only measured | Own walking graph where covered paths cost less |
| Avoid reported problems | None | Raise the cost of paths near active reports |
| Step-free routes | Not supported | Needs surveyed stairs, lifts and kerbs first |
| Buses and KTM | None | Add their timetables. Plan by departure time, or adopt OpenTripPlanner |
| Live positions | None | Poll vehicle positions. No stable Rapid Rail feed |
| Type-ahead search | Not allowed on current service | Own geocoder, for example Photon |
| Many users | Public demo servers | Own router and tile provider |
| Real fares | Estimates | Fare tables for rail. Operator access for Grab/Bolt |

## 3. Folder structure

### Today (Built)

```
(repo root)/
  app.py            API routes, input limits, serves web/dist
  engine.py         candidates, rail search, ranking, price estimates
  services.py       routing, rain, place search, covered walkways
  covered.json      points along covered walkways
  rail.zip          Rapid KL rail timetable (GTFS)
  requirements.txt  fastapi, uvicorn
  README.md
  web/
    package.json
    vite.config.js  dev server proxies /api to port 8000
    index.html
    src/
      main.jsx         entry, fonts, styles
      App.jsx          state, fetching, layout
      Preferences.jsx  first-use questions
      PlaceField.jsx   From / To inputs and search
      MapView.jsx      map, route lines, pins
      Options.jsx      route cards, journey strip, steps
      style.css
    dist/              built screen
```

| To change | Edit |
|---|---|
| Prices, speeds, walking limits | Constants at the top of `engine.py` |
| Ranking | `score()` in `engine.py` |
| Add a mode | `candidates()` and `summarise()` in `engine.py`, then `Options.jsx` and `MapView.jsx` |
| Swap routing or weather service | `services.py` |
| Look and layout | `style.css` and the components |

### When it grows (Proposed)

```
(repo root)/
  api/
    main.py
    routes/      plan.py, search.py, reports.py, trips.py
    planner/     candidates.py, rail.py, ranking.py, fares.py
    providers/   routing.py, weather.py, geocode.py
    db/          models.py, migrations/
  ingest/        gtfs_static.py, gtfs_realtime.py
  web/src/
    screens/     Preferences, Home, Results, Report
    components/
    api/
  tests/
```

Split only when two people keep editing the same file. Do not restructure during the hackathon.

## 4. API design

### Built

**`GET /api/plan`**

| Parameter | Values | Default |
|---|---|---|
| `olat`, `dlat` | 2.5 to 3.6 | required |
| `olon`, `dlon` | 101.2 to 102.0 | required |
| `priority` | `budget`, `fastest`, `mix` | `mix` |
| `walk` | `little`, `some`, `lots` | `some` |
| `keep_dry` | bool | true |
| `mobility` | bool | false |
| `train`, `ehail` | bool | true |
| `simulate_rain` | bool | false |

```json
{
  "options": [{
    "name": "Train + Walk",
    "minutes": 19,
    "cost": [1.6, 1.6],
    "walk_km": 0.06,
    "covered_km": 0.0,
    "open_km": 0.06,
    "over_limit": false,
    "badges": ["Fastest", "Cheapest"],
    "legs": [
      {"mode": "train", "min": 18, "km": 3.17, "fare": 1.6,
       "segments": [{"line": "Kelana Jaya Line", "color": "#D50032",
                     "from": "KL SENTRAL", "to": "PASAR SENI", "path": [[3.14, 101.69]]},
                    {"line": "Kajang Line", "color": "#047940",
                     "from": "PASAR SENI", "to": "BUKIT BINTANG", "path": [[3.14, 101.70]]}]},
      {"mode": "walk", "min": 1, "km": 0.06, "rm": [0, 0], "routed": true,
       "covered_share": 0.0, "covered_paths": [], "path": [[3.14, 101.71]]}
    ]
  }],
  "notices": [],
  "weather": {"raining": true, "simulated": false, "known": true},
  "walk_limit_km": 1.2
}
```

Values above are shortened and illustrative. A `ehail` leg has the walk fields without the cover ones, and `rm` holds a low and high price.

**`GET /api/search?q=`** (2 to 80 characters) returns `[{name, detail, lat, lon}]`. Returns 502 if the search service fails.

Invalid parameters return 422.

### Proposed

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Check the server is up |
| `POST /api/reports` | Create a report (multipart: fields + optional photo) |
| `GET /api/reports?bbox=` | Active reports in the visible map area |
| `POST /api/reports/{id}/votes` | "Still there" or "gone" |
| `POST /api/trips` | Save a trip for sharing, returns an id |
| `GET /api/trips/{id}` | Open a shared trip |

## 5. Data design

Today: no database. Preferences stay in the browser. Caches are in memory and lost on restart.

### Proposed tables (Postgres + PostGIS)

**reports**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid, primary key | |
| `type` | text | `blocked`, `no_sidewalk`, `no_shelter`, `unsafe` |
| `location` | geography(point) | spatial index |
| `note` | text | optional, max 200 characters |
| `photo_path` | text | optional |
| `device_id` | uuid | random, never shown to others |
| `status` | text | `active`, `resolved`, `hidden` |
| `created_at` | timestamptz | |

**report_votes**

| Column | Type | Notes |
|---|---|---|
| `report_id` | uuid, references reports | |
| `device_id` | uuid | |
| `still_there` | boolean | |
| `created_at` | timestamptz | |

Primary key: `report_id` + `device_id`, so one vote per device.

**shared_trips**

| Column | Type |
|---|---|
| `id` | short text, primary key |
| `origin`, `destination` | geography(point) |
| `preferences` | jsonb |
| `created_at`, `expires_at` | timestamptz |

**Later, only if accounts are added:** `users`, `saved_places`.

### Rules for reports

- Remove location metadata from photos before storing them.
- Limit how many reports one device or address can send.
- Add a way to hide bad content before opening reports to the public.
- A device id is easy to reset, so votes are a hint, not proof.
- Shared trips contain places people go. Use unguessable ids and expire them.

## 6. Deployment

### A. Demo: laptop only (safest)

```
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 8000
```

### B. Demo: laptop with a public HTTPS link (recommended for phones)

Install `cloudflared`, keep uvicorn running, then:

```
cloudflared tunnel --url http://localhost:8000
```

- HTTPS makes "My location" work on phones.
- Anyone with the link can reach the app.
- The link stops when the command stops. No uptime guarantee.

### C. Hosted: Render free web service

1. Push the `gomy` folder to a GitHub repository. Include `web/dist` and `rail.zip`.
2. Create a Python web service.
3. Build command: `pip install -r requirements.txt`
4. Start command: `uvicorn app:app --host 0.0.0.0 --port $PORT`

- It sleeps after 15 minutes without traffic, and waking takes up to a minute.
- Files written on the server are lost, so reports need a real database.
- Not tested with Gomy yet.

### D. Production (Proposed)

Static web hosting, API in a container, managed Postgres with PostGIS, object storage for photos, own router, a scheduled job for timetable updates and a worker for live feeds.

### Before every demo

- Run each demo trip once so its routes are cached.
- Restarting the server clears the cache.
- Keep a screen recording in case the Wi-Fi fails.

## 7. Known limits and technical debt

| Limit | Effect | Fix |
|---|---|---|
| One shared lock, held while waiting for rate limits | Users queue behind each other | Per-service queues, own router |
| Cache has no size limit | Memory grows | Bounded cache |
| Stations chosen by straight line | A better station can be missed | Rank with routed distances |
| Station points are not entrances | Some walks far too long | Add entrance points |
| No departure time | Ignores timetable and frequency | Time-dependent search |
| No automated tests | Changes can break quietly | Start with `score()` and `/api/plan` |
| Free services are for light use | Not fit for real users | Self-host or pay. Open-Meteo is free for non-commercial use only |

## Sources

- Timetables: https://developer.data.gov.my/realtime-api/gtfs-static
- Live positions: https://developer.data.gov.my/realtime-api/gtfs-realtime
- Public routing server rules: https://fossgis.de/arbeitsgruppen/osm-server/nutzungsbedingungen
- Quick tunnels: https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/
- Render free limits: https://render.com/docs/free
