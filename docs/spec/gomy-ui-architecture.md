# Gomy: architecture and features for UI/UX

For the designer redesigning Gomy in Figma. State of the app: 5 December 2026.

**Gomy** is a mobile-first web app that plans pedestrian-friendly trips in the Klang Valley, mixing walking, trains and e-hailing (Grab/Bolt). It asks how you like to travel before showing routes.

**One-line pitch:** a citizen-improved map that suits the person, not just the road.

## Status labels

| Label | Meaning |
|---|---|
| **Built** | Works in the app today |
| **Next** | Proposed for the hackathon, not built |
| **Vision** | Longer-term idea, not built or committed |

Design the Built screens first, then Next. Vision screens are optional concepts. Never present Next or Vision features as working in the demo.

## 1. High-level architecture

Solid lines are built. Dashed lines are not.

```mermaid
flowchart LR
  U([Traveller]) --> W[Web app<br/>React + Leaflet map]
  W -->|preferences, start, end| A[Gomy API<br/>FastAPI]
  W --> T[(OpenStreetMap tiles)]
  W --- L[(Preferences saved<br/>on the phone)]
  A --> E[Journey engine<br/>build, filter, rank]
  E --> G[(Rail timetables<br/>data.gov.my)]
  E --> R[Street routing<br/>OpenStreetMap]
  E --> C[(Covered walkways<br/>OpenStreetMap)]
  E --> M[Current rain<br/>Open-Meteo]
  A --> S[Place search<br/>Nominatim]
  A -.-> P[(Path reports<br/>and photos)]
  E -.-> B[(Bus and KTM data)]
  E -.-> F[Operator fares]
```

**What happens on a search**

1. The traveller's preferences, start and end go to the API.
2. The engine builds candidates: walk, Grab/Bolt, and train with walking or Grab/Bolt at each end.
3. It adds real street routes, covered-walkway share and current rain.
4. It filters by walking limit, ranks by priority and adds badges.
5. The app draws the options as cards and the selected one on the map.

## 2. Features

### Travel preferences

| Feature | Status | Choices (default in bold) | Effect |
|---|---|---|---|
| Priority | Built | Save money, Get there fast, **A mix** | Order of options |
| Walking limit | Built | Up to 500 m, **Up to 1.2 km**, Up to 2.5 km | Hides or flags long walks |
| Rain | Built | **Keep me dry**, I don't mind | When raining, ranks open-air walking lower |
| Wheelchair, stroller, heavy bags | Built, limited | **No**, Yes | Caps walking at 300 m. Does **not** check stairs or lifts |
| Transport | Built | **Train**, **Grab / Bolt** (multi-select) | Walking is always allowed |
| Ask once, edit later | Built | | Shown on first visit, remembered on the device |

### Planning a trip

| Feature | Status | Notes |
|---|---|---|
| Search a place by name | Built | Runs on Enter only. No type-ahead suggestions (search service rule) |
| Pick start or end on the map | Built | |
| Use my location as start | Built | Works only on localhost or HTTPS |
| Demo trips | Built | APU to KLCC, KL Sentral to Bukit Bintang, UM to Bukit Bintang |
| Swap start and end | Next | |
| Saved places (home, campus) | Vision | |
| Leave at / arrive by | Vision | |

### Results and map

| Feature | Status | Notes |
|---|---|---|
| Option cards: time, price, walking, covered distance | Built | |
| Journey strip | Built | Bar split by time: dotted = walk, line colour = train, dark = Grab/Bolt |
| Badges | Built | Fastest, Cheapest, Least walking |
| Step list for the selected option | Built | |
| Route drawn on map, covered stretches highlighted | Built | |
| Current rain status | Built | |
| "Pretend it's raining" switch | Built | Demo tool only. Hide it in a real product |
| "Why this route" line | Next | Example format: "RM9 cheaper, 5 min slower" |
| Share a trip link | Next | |
| Turn-by-turn walking guidance | Vision | |

### Citizen-improved map

| Feature | Status | Notes |
|---|---|---|
| Report a bad path (pin + photo + type) | Next | Types: blocked, no sidewalk, no shelter, unsafe |
| See reports on the map and on routes | Next | |
| Confirm or dispute a report | Vision | Keeps reports fresh and trustworthy |
| Routes avoid reported problems | Vision | |

### Routing and transport

| Feature | Status | Notes |
|---|---|---|
| Rapid KL rail (LRT, MRT, monorail, BRT) | Built | Scheduled ride times, fixed waiting time |
| Walking and driving on real streets | Built | No live traffic |
| Steer walks along covered paths | Vision | Today cover is only measured |
| Step-free routing | Vision | Needs better data |
| Buses and KTM | Vision | |
| Live arrivals and timetables | Vision | |
| Real Grab/Bolt fares | Vision | Needs operator access |
| Cycling and other modes | Vision | |
| Booking, payment, accounts | Vision | Left out of the hackathon on purpose |

## 3. Screens and user flows

```mermaid
flowchart TD
  A([Open Gomy]) --> B{First visit?}
  B -->|yes| C[Preferences]
  B -->|no| D[Home: map + From / To]
  C -->|Show routes| D
  D -->|search, map tap, location, demo trip| E{Both places set?}
  E -->|no| D
  E -->|yes| F[Finding routes]
  F --> G[Route options]
  F --> X[Error message]
  G -->|tap a card| H[Selected: steps + map line]
  G -->|change preferences| C
  G -.->|Next| I[Report a bad path]
  G -.->|Next| J[Share trip]
```

### Layout

- **Phone (design first, 390 px wide):** map on the top 40%, scrolling panel below.
- **Desktop (800 px and wider):** 420 px panel on the left, map fills the rest.

### Built screens

**A. Preferences** (full screen)
- Title: "How do you like to travel?"
- Note: "Gomy remembers this. You can change it any time."
- Five questions as tap chips (section 2)
- One main button: "Show routes"

**B. Home** (no trip yet)
- Map of Kuala Lumpur
- "Gomy" header, plus a button showing the current priority, for example "A mix, change"
- From field: text input, "On map", "My location"
- To field: text input, "On map"
- "Or try a trip:" with three demo chips
- Rain demo switch

**C. Route options**
- Rain status line
- Warning messages, if any
- Option cards, best first. The first is selected automatically
- Each card: total minutes, price, journey strip, mode names, walking and covered distance, badges
- Selected card expands to numbered steps
- Footnote: prices and times are estimates, not live

**D. Map layer**
- Start: white dot with dark ring. End: solid dark dot
- Walk: blue dotted line, teal glow where covered
- Train: official line colour with white edge
- Grab/Bolt: solid dark line

### Proposed screens (Next, not designed or built)

**E. Report a bad path**
1. Tap "Report a problem"
2. Place or move the pin
3. Choose a type
4. Add a photo (optional) and a short note
5. Submit, then show a confirmation

Consider: it should take under 20 seconds, work one-handed in the rain, warn people not to photograph faces or number plates, and handle no photo, no location and no signal.

**F. Report details:** type, photo, when reported, "Still there?" buttons.

**G. Share trip:** a link that opens the same start, end and chosen option.

## 4. UI states and errors

| State | When | Message shown today |
|---|---|---|
| First visit | No saved preferences | Preferences screen |
| Empty | Start or end missing | "Or try a trip:" |
| Picking on map | After "On map" | Button reads "Tap the map" |
| Searching | After Enter | "Searching…" |
| No search result | | "No place found. Try another name or pick it on the map." |
| Search failed | | "Search did not answer. Pick the place on the map." |
| Loading routes | Can take about 10 s for a new trip | "Finding routes. A new trip can take about 10 seconds." |
| Raining | | "Raining at your start now" |
| Dry | | "No rain at your start now" |
| Demo rain | Switch on | "Simulated rain" |
| Weather missing | | "Weather unavailable" |
| No route | Choices too strict | "No route found with these choices. Allow Grab/Bolt or more walking." |
| Over limit | Every option walks too far | "Every route needs more walking than you chose." plus a card badge "More walking than you chose" |
| Rough estimate | Street router silent | "Street router did not answer for some parts, so they are straight-line estimates." |
| Mobility | Preference on | "Stairs, lifts and kerbs are not checked yet. Gomy only keeps walking short." |
| Early hours | Midnight to 6am, train allowed | "Rapid KL trains run about 6am to midnight, so they may be closed now." |
| Outside area | Place not in Klang Valley | "Gomy only covers the Klang Valley for now. Choose two places there." |
| Server unreachable | | "Can't reach the route server. Check that it is running." |
| Server error | | "The route server had a problem. Try again." |
| Location unsupported | | "This browser can't share your location." |
| Location blocked | | "Location is blocked. Pick your start on the map." |

### Known UX problems worth solving

- The preferences screen cannot be closed without saving.
- Keyboard focus is not kept inside the preferences screen.
- "A mix, change" is an awkward button label.
- Station names arrive in capitals ("PASAR SENI").
- The phone panel cannot be dragged to enlarge the map or the list.
- No swap or clear button for From and To.
- The loading wait has no progress or placeholder cards.
- The yellow Putrajaya line is faint on light backgrounds.
- Some walks to or from stations are much too long, because station points are not entrances.

## 5. Current design style (free to change)

### Colours

| Role | Hex |
|---|---|
| Ink: text, main button, Grab/Bolt | `#13213C` |
| Mist: page background | `#EEF3F1` |
| Surface | `#FFFFFF` |
| Border | `#CFDAD6` |
| Shelter teal: selected chip | `#0B6E61` |
| Covered glow on map | `#2BB3A0` |
| Blue: walking, rain, focus ring | `#1D4ED8` |
| Secondary text | `#52605E` |
| Badge background / text | `#D7EFE9` / `#08544A` |
| Warning background / edge / badge text | `#FFF4D6` / `#B7791F` / `#7A4F0B` |

### Train line colours (from the timetable data, keep these)

| Line | Hex |
|---|---|
| Ampang | `#E57200` |
| Kelana Jaya | `#D50032` |
| Sri Petaling | `#76232F` |
| Kajang | `#047940` |
| Putrajaya | `#FFCD00` |
| KL Monorail | `#84BD00` |
| Sunway BRT | `#115740` |
| Shah Alam | `#FF00FF` |

### Type and shape

- Font: **Overpass** (inspired by road signs), weights 400, 600, 800
- Sizes: title 28–30, trip time 24, body 16, details 14, small buttons 13, badges 12
- Corners: fields 8, cards 12, main button 10, chips fully round
- Signature element: the journey strip

### Components to build in Figma

Chip (off, on), main button, small button (off, on), place field, search result row, option card (default, selected, over limit), journey strip, badge (normal, warning), step row, warning box, rain status line, map pins and line styles, preferences screen.

## 6. Data behind the UI

### Sent by the app

| Field | Values |
|---|---|
| Start and end | latitude, longitude |
| `priority` | `budget`, `fastest`, `mix` |
| `walk` | `little`, `some`, `lots` |
| `keep_dry`, `mobility`, `train`, `ehail`, `simulate_rain` | true or false |
| `depart` (optional) | ISO date-time. No offset means KL time. Omitted means now. Must be from 10 minutes ago to 72 hours ahead, else 422 |

### Received for each search

| Field | Meaning |
|---|---|
| `options[]` | Routes, best first. Can be empty |
| `notices[]` | Warning sentences |
| `weather` | `raining` (at the start, at departure), `simulated`, `known`, `level` (`ok`, `watch`, `warning`), `summary` (one line, or null when unknown), `hazards[]` (origin and destination during the top trip, max 4) |
| `walk_limit_km` | Limit applied |
| `depart` | Departure used, KL time, for example `2026-12-05T17:30:00+08:00` |
| `depart_is_now` | False when the app sent `depart` |

### Each option

| Field | Meaning |
|---|---|
| `name` | For example "Train + Walk" |
| `minutes` | Total time |
| `cost` | `[low, high]` in RM. `[0, 0]` shows "Free" |
| `walk_km`, `covered_km`, `open_km` | Total, covered and open-air walking |
| `badges[]` | Any of Fastest, Cheapest, Least walking |
| `over_limit` | Walks more than chosen |
| `legs[]` | Parts of the trip, in order |
| `arrive` | Arrival time, KL time |
| `hazards[]` | Weather this route exposes you to, most severe first, max 3 |
| `weather_penalty` | Minutes the weather added to the ranking score |

A hazard is `{kind, level, at, text}`. `kind` is `rain`, `downpour`, `storm`, `heat`, `uv`, `haze` or `wind`; `level` is `watch` or `warning`; `at` is a KL time; `text` is a ready-to-show sentence written by the server. See `docs/plans/2026-12-05-trip-weather.md` for the rules.

### Each leg

| Mode | Fields |
|---|---|
| `walk` | `km`, `min`, `covered_share` (0 to 1), `path`, `covered_paths`, `routed` |
| `ehail` | `km`, `min`, `rm` `[low, high]`, `path`, `routed` |
| `train` | `km`, `min`, `fare`, `segments[]` with `line`, `color`, `from`, `to`, `path` |
| every leg | `start`, `end` (KL times, back to back from `depart`), `hazards[]` (train legs: always empty) |

### Example for mock-ups (KL Sentral to Bukit Bintang)

| Option | Time | Price | Badges |
|---|---|---|---|
| Train + Walk (60 m) | 19 min | about RM1.60 | Fastest, Cheapest |
| Grab/Bolt | 20 min | about RM10–19 | Least walking |

These are Gomy's estimates from one test run, not operator quotes.

### Proposed report data (Next, not built)

`type`, `latitude`, `longitude`, `photo` (optional), `note` (optional), `created_at`, `still_there_count`, `gone_count`

## 7. Design rules that must hold

- Label prices and times as estimates.
- Do not suggest a route is step-free or wheelchair-safe.
- "Not covered" really means "no cover recorded in the map data".
- Keep the "© OpenStreetMap contributors" credit visible on the map.
- No type-ahead suggestions with the current search service.
- Never rely on colour alone: keep mode and line names in text.
- Large tap targets and readable contrast, for use outdoors and on the move.
- Do not copy Grab, Bolt or Rapid KL logos or app styling.
