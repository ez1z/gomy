# Trip weather plan

**Goal:** tell people what the weather will do *during their trip*, not just "is it raining at the start right now", and let it change which route Gomy recommends.

Confirmed with the user:

- **Scope:** forecast along the trip. Each leg is checked at the time the traveller reaches it.
- **Hazards:** rain, heavy downpour (flash floods / slow roads), thunderstorms, heat and UV, haze (air quality), strong wind.
- **Ranking:** weather changes the ranking. It builds on the existing rain penalty.
- **Departure time:** add "Leave now / Leave at". The forecast and the early-hours train notice use that time.

**Data:** Open-Meteo. It is free and needs no API key; the app already uses it.

- Forecast: `https://api.open-meteo.com/v1/forecast?latitude=..&longitude=..&hourly=precipitation,precipitation_probability,weather_code,apparent_temperature,uv_index,wind_gusts_10m,is_day&timeformat=unixtime&forecast_days=4&timezone=Asia%2FKuala_Lumpur`
- Air quality: `https://air-quality-api.open-meteo.com/v1/air-quality?latitude=..&longitude=..&hourly=us_aqi,pm2_5&timeformat=unixtime&forecast_days=4`

Both reply `{"hourly": {"time": [unix...], "<var>": [...]}}`, and any value can be `null`.

## API contract (backend and frontend both build to this)

### Request

`GET /api/plan` gets one new optional query parameter:

- `depart`: an ISO date-time. Naive values (e.g. `2026-12-05T17:30`, which is what `<input type="datetime-local">` gives) are read as Asia/Kuala_Lumpur time. Values with an offset are converted to KL time.
- Omitted means "now".
- Earlier than now minus 10 minutes: 422 `"That time has passed. Pick a later time."`
- Later than now plus 72 hours: 422 `"Pick a time within the next 3 days."`
- Not parseable: 422 from FastAPI.

### Response additions (every existing field keeps its meaning)

```jsonc
{
  "depart": "2026-12-05T17:30:00+08:00",   // resolved departure, KL time, seconds 00
  "depart_is_now": true,                    // false when the client sent `depart`
  "weather": {
    "raining": false,     // rain at the start at departure time (was "now"); kept for old clients
    "simulated": false,
    "known": true,        // false when the forecast could not be fetched
    "level": "watch",     // "ok" | "watch" | "warning"; "ok" when unknown
    "summary": "Rain likely from about 6pm",   // one short line about the area during the trip; null when unknown
    "hazards": [Hazard]   // area hazards (origin + destination) during the top option's trip window; max 4, one per kind
  },
  "options": [{
    "arrive": "2026-12-05T18:05:00+08:00",
    "hazards": [Hazard],  // what this option exposes the traveller to; most severe first, then by time; max 3
    "legs": [{
      "start": "2026-12-05T17:30:00+08:00",
      "end":   "2026-12-05T17:38:00+08:00",
      "hazards": [Hazard] // may be empty
    }]
  }]
}
```

`Hazard = {"kind": "rain"|"downpour"|"storm"|"heat"|"uv"|"haze"|"wind", "level": "watch"|"warning", "at": ISO KL time, "text": str}`

The server writes all hazard and summary `text`. The client only shows it. Text rules (same as the rest of the app): short, plain, and the hazard is named in words, never shown by colour or icon alone. Times look like `5:40pm` or `6pm` (12-hour, lowercase, no leading zero, `:mm` dropped on the hour). Examples:

- rain on a walk: `Rain likely around 5:40pm on your 600 m walk to Pasar Seni.` If part is covered, add ` 200 m of it is covered.`
- downpour on a Grab/Bolt leg: `Heavy rain around 6pm. Roads may flood and rides may be slow.`
- storm: `Thunderstorm likely around 6pm. Avoid open walks and shelter indoors if you hear thunder.`
- heat: `Feels like 37°C around 2pm on your 900 m walk. Bring water.`
- uv: `UV is very high (9) around 1pm. Cover up on the walk.`
- haze: `Air quality is unhealthy (AQI 160) around 5pm. Consider a mask for the walk.`
- wind: `Strong gusts up to 60 km/h around 4pm.`
- summary: `Dry for your trip`, `Rain likely from about 6pm`, `Thunderstorm likely around 6pm`, `Hot: feels like 37°C`, `Hazy: AQI 160`. When several apply, the most severe one wins (storm > downpour > rain > haze > heat > wind > uv).

Walk legs name their destination: the station name (title-cased the way the frontend's `stationName` does it) or `your destination`.

## Engine rules (constants live at the top of `engine.py`)

**Timeline.** Legs run back to back from `depart`. Each leg's start is the previous leg's end, and its length is `leg["min"]`. `option["arrive"]` is the last leg's end.

**Forecast cells.** Round lat/lon to a 0.05° grid and fetch each cell once per plan. Fetch the cells in parallel (small thread pool), and never more than 6 cells per plan; points past that use the nearest fetched cell. `services` caches each cell for 15 minutes and uses the existing breaker/timeout pattern. If a fetch fails, that source counts as unknown. It never makes `plan` raise.

**Which hour applies.** A leg is affected by every forecast hour that overlaps `[start, end)`. Sample the leg's start point and end point cells.

**Exposure by mode.**
- `walk`: every hazard.
- `ehail`: only `downpour` and `storm` (shown as the road/ride text).
- `train`: none (the trains are indoor).

**Thresholds** (per hour):

| kind | watch | warning |
|---|---|---|
| rain | `precipitation_probability >= 50` or `precipitation >= 0.3` or code in `RAIN_CODES` | n/a |
| downpour | n/a | `precipitation >= 7.6` mm/h or code in {65, 67, 82} |
| storm | n/a | code 95–99 |
| heat | `apparent_temperature >= 35` and `is_day` | `>= 40` |
| uv | `uv_index >= 8` | `>= 11` |
| haze | `us_aqi >= 101` | `>= 151` |
| wind | `wind_gusts_10m >= 50` km/h | `>= 70` |

A downpour hour does not also report `rain`. A storm hour does not also report `rain` or `downpour`. Do not report uv or heat on walks shorter than 0.3 km of open (uncovered) walking.

**Score.** `score(option, priority, wet)` becomes `score(option, priority)`. The rain state is now per leg, and these penalties replace the old flat `RAIN_PENALTY_MIN_PER_KM * open_km`:

- rain on a walk leg: `RAIN_PENALTY_MIN_PER_KM (15) * leg open km`, only when `keep_dry` is on
- downpour on a walk leg: `25 * open km` when `keep_dry` is on; on an ehail leg, `0.3 * leg min` always (traffic)
- storm on a walk leg: `40 * open km` always (safety); on an ehail leg, `0.3 * leg min`
- heat on a walk leg: `4` (watch) or `10` (warning) `* open km`
- haze on a walk leg: `5` (watch) or `12` (warning) `* walk km` (cover does not help)
- uv and wind: no penalty, warning text only

Each kind counts at most once per leg. Store the total on the option as `weather_penalty` (minutes, rounded to 1 dp), so tests and the "why" line can see it.

**Candidate preselection** (step 1 in `plan`) runs before routing and so has no leg times. Use the departure hour at the origin cell: when that hour has rain (or the demo switch is on) and `keep_dry` is on, add `15 * open_km` the way the old code did.

**Simulated rain** (`simulate_rain=true`): every hour in every cell reads as rain (`precipitation 2`, `probability 100`, code 63). Every other field is neutral, and air quality is unknown. `weather.simulated` is true. No network calls are made for that plan.

**Early-hours notice.** Use `depart`. When `depart_is_now` is false, the text ends `...so they may be closed then.` instead of `now.`

**Shared trips** (`/api/trips`) store only places, so nothing changes there.

## Frontend

- **Departure picker** in the planner panel, under the place fields: chips `Now`, `In 30 min`, `In 1 hour` and `Pick a time`. `Pick a time` shows a `datetime-local` input limited to now..now+72h. Chips are `aria-pressed` buttons; reuse `.chip`/`.chip-on`. All times are KL time: build `depart` with a pure helper that formats a `Date` in `Asia/Kuala_Lumpur` (`Intl.DateTimeFormat`), not the device zone. Changing the departure replans (the plan effect deps). `Now` sends no `depart`.
- **Rain status line** (`rainText`): when `weather.summary` is present, show it, and treat `level` `watch`/`warning` as the rainy style. Keep the old fallbacks ("Simulated rain", "Weather unavailable").
- **Option card:** show `Leave 5:30pm · Arrive 6:05pm` (from `depart` / `option.arrive`) and up to 2 hazard badges (`.badge` for watch, `.badge-warn` for warning) with short labels: Rain, Heavy rain, Storm, Hot, High UV, Haze, Windy.
- **Steps:** under each leg that has hazards, a small note row with the hazard `text` (use the `.notice` look, warning style for `warning`).
- **Pure helpers** in `format.js` (with `format.test.js` cases): `clockLabel(iso)` (reads the hh:mm from the ISO string, so the device zone does not matter), `hazardLabel(kind)`, `hazardBadges(option, max=2)`, `departLabel(depart, arrive)`, `klLocalIso(date)`, `departOptions(nowDate)`. Put the `depart` query param in `api.js` `planQuery`, with an `api.test.js` case.
- Prefs are unchanged. The departure is per trip and is not saved.
- Run `npm run build` and commit `gomy/web/dist` (the backend serves it).

## Tests

- Backend: `pytest -q` passes. Add fixtures `tests/fixtures/forecast.json` and `tests/fixtures/air.json` in Open-Meteo's real shape. Engine tests drive hazards through `FakeServices` (give it `forecast(lat, lon)` and `air_quality(lat, lon)`). API tests cover `depart` validation.
- Frontend: `cd gomy/web && npm test` and `npm run build` pass.
