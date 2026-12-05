# Gomy UI redesign plan

**Goal:** make the shipped React app (`gomy/web/src`) look and lay out like the team-approved prototype. Keep every existing behaviour, API call, copy rule and accessibility feature (focus return, `inert` + `aria-hidden` background under the preferences dialog, aria names, radiogroup keyboard support). No backend changes.

**Spec:** `docs/spec/ui-ux-export.html` (binding for visuals and layout). Behaviour and copy stay as in `docs/spec/gomy-ui-architecture.md` sections 3, 4 and 7. Below, "export L1–2" means lines 1–2 of the export file.

## Global Constraints

- **Design tokens.** Replace the `:root` block in `style.css` with the export's tokens (export L14–53), using the exact values:
  - Colours: `--ink #13213C`, `--mist #EEF3F1`, `--surface #FFFFFF`, `--border #CFDAD6`, `--teal #0B6E61`, `--teal-soft #E7F3F0`, `--teal-mid #BFE0D8`, `--covered #2BB3A0`, `--blue #1D4ED8`, `--blue-soft #EBF1FF`, `--secondary #52605E`, `--muted #6A7A77`, `--badge-bg #D7EFE9`, `--badge-text #08544A`, `--warn-bg #FFF4D6`, `--warn-edge #B7791F`, `--warn-text #7A4F0B`.
  - Line colours: `--line-ampang #E57200`, `--line-kelana #D50032`, `--line-sri-petaling #76232F`, `--line-kajang #047940`, `--line-putrajaya #FFCD00`, `--line-monorail #84BD00`, `--line-brt #115740`, `--line-shah-alam #FF00FF`. These are for reference only. Segment colours still come from the API and are passed in as an inline `--line` custom property (the export does the same, e.g. `style="--line:#047940"`).
  - Shadows: `--shadow-sm: 0 1px 2px rgba(19,33,60,0.04), 0 2px 6px rgba(19,33,60,0.03)`; `--shadow: 0 6px 16px rgba(19,33,60,0.08), 0 1px 3px rgba(19,33,60,0.04)`; `--shadow-lg: 0 16px 40px rgba(19,33,60,0.12), 0 4px 10px rgba(19,33,60,0.06)`.
  - Radii and motion: `--radius-card 12px`, `--radius-field 8px`, `--radius-btn 10px`, `--radius-pill 999px`, `--transition 200ms cubic-bezier(0.2, 0.8, 0.2, 1)`.
  - Keep one token that is not in the export, `--tap: 44px`. Rename the old tokens wherever they are used: `--shelter`→`--teal`, `--text-2`→`--secondary`, `--r-field`/`--r-card`/`--r-main`/`--r-chip`→`--radius-field`/`--radius-card`/`--radius-btn`/`--radius-pill`. Drop the `--fs-*` tokens and use the export's literal sizes.
- **Fonts.** The export uses only Overpass. It loads DM Sans, but no rule uses it, so leave DM Sans out. Keep self-hosted `@fontsource/overpass`, which is already installed and includes every weight, so no new package or registry access is needed. In `main.jsx`, import weights 400, 500, 600, 700 and 800. Do not use the Google Fonts CDN: it adds a third-party request and fails offline or behind the demo network. Body font stack (export L70): `'Overpass', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif`.
- **Do not port these showcase-only export parts:** `.page-bg`, `.bg-*`, `.showcase`, `.brief*`, `.brand*`, `.eyebrow`, `.hero-*`, `.feature-*`, `.principle*`, `.stage`, `.phone*`, `.status-bar`, `.screen*`, `.proto-*`, the export overrides at L2197–2220, `.map-placeholder`, the SVG pan prototype at L1955–1993, the old journey styles at L1542–1720 (the export hides them itself at L1951–1953), and `.place-pin`/`.cat-*` (L2032–2091).
- **Phone notch offsets.** Where the export puts an overlay at `top: 54px` or `top: 110px` to clear its fake status bar, use `top: max(12px, env(safe-area-inset-top))`. Place the next overlay below that one with normal flow or a gap; do not use the fixed 54/110 px.
- **Focus ring.** Keep the app's global `:focus-visible { outline: 3px solid var(--blue); outline-offset: 2px; }`. Do not port the export's `#7FB5F0` 2px ring (L501–512): it is below 3:1 contrast on white.
- **Behaviour is frozen.** Keep the API calls in `api.js` and when they fire (the plan effect in `App.jsx` still runs whenever from, to, prefs or rain change). Keep all copy from spec section 4. Mode and line names always appear in text, never colour alone. Prices and times are labelled as estimates. Never call a route step-free or wheelchair-safe. "© OpenStreetMap contributors" stays visible on every map screen. Tap targets are at least 44 px; where the export is smaller (`.small-btn` 36 px, `.demo-chip` 36 px), raise `min-height` to 44px.
- **Tests.** Vitest runs pure helper modules only (node environment, no DOM). Every new helper gets a `*.test.js` case. `cd gomy/web && npm test` must pass after every task. Run `npm run build` after every task to check that it compiles, but stage `gomy/web/dist` only in Task 6.
- **Git.** Commit and push after each task. Commit messages are one line with no trailers or co-author lines, e.g. `style(gomy): adopt export design tokens`. Never commit `node_modules`.

## Screen → component mapping

| Export section (lines) | Export ids / key classes | React file(s) |
|---|---|---|
| 1. Preferences (L2231–2234: empty frame; CSS L401–565) | `.prefs-*`, `.pref-group*`, `.chip`, `.btn-primary` | `Preferences.jsx` |
| 2. Home, map part (L2240–2263) | `.map-area`, `.map-topbar`, `.map-brand`, `#btnOpenPrefs.pref-summary-btn`, `.map-attribution` | `App.jsx` (shell + overlays), `MapView.jsx` (Leaflet in `.live-map`) |
| 2. Home, planner panel (L2265–2354) | `.panel`, `.panel-handle`, `.panel-scroll`, `.rain-status`, `.place-fields`, `.place-field`, `.demo-trips`, `.demo-switch-row`, `#btnFindRoutes.btn-primary` | `App.jsx` (panel), `PlaceField.jsx` |
| 2. Home, loading overlay (L2356–2369) | `.loading-card`, `.loading-spinner`, `.loading-bars` | `Options.jsx` (loading state on the results panel) |
| 3. Route options (L2380–2748) | `.map-back-btn`, `.map-trip-pill`, `.pref-summary-btn-compact`, `.results-head`, `.notices`, `.option-card*`, `.journey-strip`, `.option-steps`, `.results-action`, `.results-footnote` | `App.jsx` (topbar), `Options.jsx` |
| 4. Journey (live) (L2758–2816) | `.journey-live`, `.live-topbar`, `.live-pill`, `.live-instruction`, `.live-sheet`, `.map-attribution-live` | new `Journey.jsx`, `MapView.jsx` (user dot) |
| (not in export) Report / Report details / Share | reuse `.panel-title`, `.chip`, `.btn-primary`, `.notice-warning`, `.small-btn` | `Report.jsx`, `ReportDetails.jsx`, `Options.jsx` (`ShareBox`) |

---

### Task 1: Tokens, fonts, base styles and shared primitives

**Files:** `gomy/web/src/style.css`, `gomy/web/src/main.jsx`, `gomy/web/index.html`.

1. `main.jsx`: add `@fontsource/overpass/500.css` and `700.css` next to the existing 400/600/800 imports.
2. `index.html`: leave `theme-color` as `#13213C`. The map is now on top, so add `<meta name="color-scheme" content="light">`.
3. `style.css`:
   - Replace `:root` as listed in Global Constraints.
   - Port the base reset (export L55–92): box-sizing, font smoothing, button reset, `p, h1–h6 { margin: 0 }`, `ul, ol` reset, `img, svg { display: block }`. Keep `html, body, #root { height: 100% }`, `#root { display: flex; flex-direction: column }`, `[hidden] { display: none !important }`, `.visually-hidden`, and the global focus ring. Body: `background: var(--mist)`, `line-height: 1.4`, `color: var(--ink)`.
   - Add these export primitives as new sections, copying their rules exactly:
     - `.btn-primary` (L529–553)
     - `.small-btn`, `.small-btn-icon`, `.small-btn-on` (L861–890), with `min-height: 44px`
     - `.chip`, `.chip-on`, `.chip-check` (L476–524). Also give `.chip[aria-pressed="true"]` the `.chip-on` styles. Delete the old `::before` check mark.
     - `.badge`, `.badge-warn` (L1234–1250)
     - `.notice`, `.notice-icon`, `.notice-mobility`, `.notice-warning` (L1018–1038)
     - `.rain-status*` (L767–796)
     - `.panel-title`, `.panel-sub` (L749–762). Keep `.panel-title:focus { outline: none }` and the `:focus-visible` ring rule for headings focused by script.
     - `.field-hint` (L902–910)
     - `.loading-card`, `.loading-spinner`, `.loading-title`, `.loading-text`, `.loading-bars`, `.loading-bar`, `@keyframes gomyBounce` and `@keyframes gomyShimmer` (L1463–1514)
     - the `prefers-reduced-motion` block (L1439–1446)
   - Add `.btn-ghost`, a secondary full-width button that is not in the export: `min-height: 48px; background: var(--surface); border: 1px solid #CCD9D5; border-radius: var(--radius-btn); font-weight: 700; color: #3E545F`, with the `.small-btn:hover` colours on hover.
   - Restyle `.field-error` and `.warn-box` to the `.notice-warning` look (warning colours and border from L1034–1038, `border-radius: 10px`, `font-size: 13px`).
   - Keep every old component rule (`.card`, `.strip`, `.field-*`, `.switch` and so on) for now, with renamed tokens, so the app still renders between tasks. Later tasks delete the rules they replace.

**Verify:** `npm test`; `npm run build`; `npm run dev`, then check the current screens still render, now in Overpass with the new palette. **Commit:** `style(gomy): adopt export design tokens, fonts and primitives`.

### Task 2: App shell, map overlays and Home planner

**Files:** `App.jsx`, `PlaceField.jsx`, `MapView.jsx` (class names and attribution only), `geo.js` + `geo.test.js`, `format.js` + `format.test.js`, `style.css`.

**Shell structure** (replaces `<header>` and `<main className="layout">`):
```
<div className="app" inert={editing} aria-hidden={editing || undefined}>
  <div className="map-area">              // export L569–576 and L2240
    <MapView …/>                           // root div gets className "live-map map-region"
    <div className="map-topbar">…</div>    // per-stage content, below
    <p className="map-attribution">© OpenStreetMap contributors</p>
  </div>
  <section className="panel" aria-label="Plan your trip">   // L719–747
    <div className="panel-handle" aria-hidden="true" />
    <div className="panel-scroll" ref={scrollRef}>…stages…</div>
  </section>
</div>
{editing && <Preferences …/>}
```
- Add state `stage`: `"home" | "results" | "journey"` (Task 5 adds journey). It sits beside the existing `view` (`plan | report | details`). `view` still decides whether the panel shows planner/results, the report form or report details.
  - Keep the home content mounted with `hidden={view !== "plan" || stage !== "home"}` so PlaceField search text survives.
  - Mount the results content (`<Options>`) with `hidden={view !== "plan" || stage !== "results"}`.
  - On every stage change, set `scrollRef.current.scrollTop = 0`.
- **Topbar, home stage** (export L2244–2254): `<h1 className="map-brand"><span className="map-brand-dot" aria-hidden="true"/><span className="map-brand-name">Gomy</span></h1>`. The h1 keeps the page heading. Then `<button className="pref-summary-btn">` with `{priorityLabel}` `<span className="pref-summary-sep" aria-hidden>·</span>` `<span className="pref-summary-change">change</span>`. Keep the current aria-label `` `Priority: ${label}. Change travel preferences` ``. Render it only when `prefs` is set (as now).
- **Topbar, results stage** (export L2386–2397):
  - `.map-back-btn` with aria-label "Back to planner" and the chevron SVG from L2388. It sets `stage = "home"` and focuses the Find routes button.
  - `.map-trip-pill` with dot and `<span className="map-trip-pill-text">{from.name} <span className="map-trip-arrow" aria-hidden="true">→</span> {to.name}</span>`.
  - `.pref-summary-btn.pref-summary-btn-compact`: the slider SVG from L2395, with the same aria-label as the home prefs button.
- **Prefs focus return:** both prefs buttons store the button that opened the dialog in a ref (`prefsOpener.current = e.currentTarget`). Pass that ref as `returnFocusTo`, and use it in the "after close, focus" effect in place of `headerBtn`. The `inert` + `aria-hidden` wrapper must cover the whole `.app`.
- **Report focus return:** when entering `report`/`details`, save `document.activeElement` in `reportOpener`. When going back to `plan`, focus it if `isConnected`; otherwise focus the stage's Find routes button or results heading. This replaces the single `reportBtn` ref.
- `MapView.jsx`:
  - Create the map with `attributionControl: false`; the `.map-attribution` overlay replaces it.
  - Give the root div `className="live-map map-region"`. Keep `role="region"` and `aria-label="Map"`.
  - Keep `is-picking` toggling.
- CSS to port:
  - `.map-area` (L569–576): drop the fixed `height: 320px`; use `flex: 0 0 40%` like the current layout.
  - `.live-map` and the Leaflet overrides (L1998–2027, without `.leaflet-control-attribution` because the control is off)
  - `.map-topbar` (L582–594), `.map-brand` (L596–618), `.pref-summary-btn*` (L620–645), `.map-attribution` (L647–658), `.map-back-btn` (L673–684), `.map-trip-pill*` (L686–714). Overlays use `z-index: 500` (L2013–2018).
  - `.panel`, `.panel-handle`, `.panel-scroll`, `.panel-head` (L719–749). The handle is decorative only.
  - **Desktop (≥800px):** `.app` becomes a row. `.panel` is `order: 1; flex: 0 0 420px; margin-top: 0; border-radius: 0; border-right: 1px solid var(--border); box-shadow: none` with the handle hidden. `.map-area` is `order: 2; flex: 1; height: auto`.
  - Delete the old `.app-header`, `.brand`, `.btn-small`, `.layout`, `.map-region` (layout part) and `.panel` rules.

**Home panel** (export L2268–2354, in this order):
1. `.panel-head`: `.panel-title` "Plan a trip". `.panel-sub` "Walking, trains and e-hailing across the Klang Valley." If `prefs?.mobility`, add `.oku-home-pill` (L2177–2192) with the text "Walking kept under 300 m". This uses the existing preference note; do not say "OKU-friendly".
2. Keep the shared-trip error `.field-error` at the top (as now).
3. `.rain-status` (L2280–2286, cloud SVG from L2282), shown only when it has true data:
   - after a plan is done: `rainText(plan.result.weather)`;
   - otherwise, with the demo switch on: `rainText({ simulated: true })`;
   - otherwise, hide it.
   - Add `is-raining` when `isRainy(weather)`. Show `.rain-status-badge` "Simulated" when the weather is simulated.
4. `<div className="place-fields">` with PlaceField "From", then a `.place-divider`, then PlaceField "To". Restructure the divider (L2306–2308) as a flex row: `.place-divider-line` on the left and the existing **Swap** button (`.small-btn`, same disabled rule) on the right.
5. `.field-hint` with `aria-live="polite"`. Text: "Tap the map to set From" / "Tap the map to set To" while `picking`, otherwise empty. The out-of-area message stays in PlaceField's own error.
6. `.demo-trips` (L2327–2334): label "Or try a trip:" and the `DEMO_TRIPS` buttons as `.demo-chip`, always shown. A chip gets `demo-chip-active` and `aria-pressed="true"` when `activeDemo(from, to) === t.label`. Clicking a chip fills From and To and stays on Home. The plan request still starts at once through the existing effect, so Find routes is usually instant.
7. `.demo-switch-row` (L2337–2346): `<p className="demo-switch-title" id={titleId}>Pretend it's raining</p>`, `<p className="demo-switch-sub">Demo tool only.</p>`. Keep the existing `<button role="switch" aria-checked={rain} aria-labelledby={titleId} className="toggle">`, holding `<span className="toggle-track"><span className="toggle-thumb"/></span>`. Port `.toggle*` (L968–1000), replacing `.toggle-input:checked + .toggle-track` with `.toggle[aria-checked="true"] .toggle-track`. Remove the "On/Off" text; `aria-checked` carries the state.
8. `<button className="btn-primary btn-find" disabled={!from || !to}>` "Find routes" with the arrow SVG (L2350). It sets `stage = "results"` and focuses the results heading. Add a `:disabled` style: `opacity: .5; box-shadow: none; transform: none; cursor: default`.
9. "Report a problem": `.btn-ghost` with the warning colours (keep the current `.btn-report` look via `background: var(--warn-bg); color: var(--warn-text); border-color: var(--warn-edge)`).
10. `.estimate-footnote` "Prices and times are estimates, not live." (L1003–1009).

**Stage rules:** a shared trip that loads (`getTrip` success) sets `stage = "results"`. If `from` or `to` becomes null while on results, go back to home.

**PlaceField.jsx** (export L2290–2321, CSS L801–900):
- Root `.place-field`. Label `.place-label` with `<span className="place-dot place-dot-start|end" aria-hidden/>`. Add a new `dot` prop (`"start" | "end"`).
- `.place-input-wrap` holds `<input className="place-input{picking ? ' is-picking' : ''}">` and `.place-actions`, which contains, in order:
  - `.small-btn` "On map" / "Tap the map", with `small-btn-on` and `aria-pressed` while picking;
  - if `showLocation`: `.small-btn.small-btn-icon` with aria-label "Use my location", `title` "Use my location" and the locate SVG (L2300);
  - if `value`: `.small-btn` "Clear" (keep its aria-label).
- Keep the placeholder "Search for a place, then press Enter": there is no type-ahead, so the export's placeholder would mislead.
- Restyle `.place-results`/`.result` with tokens: white, `1px solid #CCD9D5`, `--radius-field`, rows with at least 44 px height, hover `#F5F9F8`.
- Port the 440px rules L1426–1428.
- Delete the old `.field`, `.field-label`, `.field-row`, `.field-actions`, `.btn-field`, `.swap`, `.demo`, `.switch*` rules. `.field-input` stays as an alias of `.place-input` for Report and Share.

**Helpers + tests:**
- `geo.js`: `activeDemo(from, to)` returns the label of the `DEMO_TRIPS` entry whose from/to lat and lon both match (within 1e-6), or `null`. Test a match, a reversed pair and nulls.
- `format.js`: `isRainy(weather)` is `!!(weather?.raining || weather?.simulated)`. Test it.

**Verify:** `npm test`; `npm run build`; in the dev server:
- demo chip → Find routes → results;
- back button returns focus to Find routes;
- prefs from both stages returns focus to the button that opened it;
- report open/close returns focus;
- desktop at ≥800 px shows the side panel.

**Commit:** `feat(gomy): export app shell, map overlays and home planner`.

### Task 3: Results screen (option cards, journey strip, steps)

**Files:** `Options.jsx`, `format.js` + `format.test.js`, `style.css`, `App.jsx` (props only).

**Layout inside the results panel** (export L2408–2746):
1. `.results-head` (L2408–2414): `<h2 className="panel-title" tabIndex={-1} ref={headingRef}>Route options</h2>`, which App focuses on entering results. `.panel-sub`: `Best for <strong>{priorityLabel(prefs.priority)}</strong> priority · {n} options`, shown only when done and `n > 0`. Use "1 option" in the singular.
2. **Loading:** keep `<div role="status">` with the `MSG_LOADING` text inside `.visually-hidden`. Show the export loading card (L2358–2368) inline: spinner, `.loading-title` "Finding routes", `.loading-text` "A new trip can take about 10 seconds.", bars, all `aria-hidden`. This replaces `Skeletons`. Delete `.skeleton`/`.sk*` CSS.
3. **Error:** `.notice.notice-warning` with `role="alert"`.
4. **Done:** `.notices` (L2417–2430):
   - `.rain-status.rain-status-inline`, with `is-raining` and the Simulated badge as on Home;
   - each server notice as `.notice` with `noticeKind(n)` → `notice-mobility` or `notice-warning`, plus the info-circle SVG (L2426) as `.notice-icon`;
   - the `noRouteFallback` notice as now.
5. `.option-cards`: keep `role="radiogroup" aria-label="Route options"`, the roving `tabIndex` and `onKey` unchanged. Each option renders as:
```
<div className="option-card{sel?' option-card-selected':''}{o.over_limit?' option-card-over':''}">
  <button role="radio" aria-checked className="option-card-main" …>   // all children are <span>s with display:block/flex
    <span className="option-card-top">
      <span><span className="option-name">{o.name}</span>
            <span className="option-modes">{modeSummary(o)} as text, with <span className="line-dot" style={{"--line": color}}/> before train lines, joined by " · "</span></span>
      <span className="option-price"><span className="option-price-value">{price(o.cost)}</span><span className="option-price-label">estimate</span></span>
    </span>
    <span className="option-metrics">
      <span className="option-time"><span className="option-time-value">{round(minutes)}</span><span className="option-time-unit">min</span></span>
      <span className="option-metrics-divider" aria-hidden="true"/>
      <span className="option-metric">{walk SVG L2456}<span>{distance(walk_km)} walk</span></span>
      {covered_km > 0 && <span className="option-metric option-metric-cover">{cover SVG L2460}<span>{distance(covered_km)} covered</span></span>}
    </span>
    <Strip/>   // below
    <span className="option-badges">badges, plus over-limit .badge.badge-warn, plus problemCount as .badge.badge-warn</span>
    {i === 0 && o.why && <span className="option-why">{o.why}</span>}
  </button>
  {sel && <Steps option={o}/>}
</div>
```
   - Port the CSS for `.option-card*`, `.option-name`, `.option-modes`, `.line-dot`, `.option-price*`, `.option-metrics*`, `.option-time*` and `.option-metric*` (L1040–1147) and the 440px rule L1429.
   - Add `.option-card-main { display: block; width: 100%; text-align: left; padding: 16px 16px 14px }`.
   - Add `.option-card-over { border-left: 4px solid var(--warn-edge) }`.
   - Add `.option-why { display: block; margin-top: 10px; font-size: 13px; color: var(--secondary); font-style: italic }`.
   - Selection stays on `aria-checked`; style `.option-card-selected` per L1053–1056.
6. **`Strip`** (L1152–1231, markup L2466–2474):
   - `.journey-strip` with `aria-hidden="true"`. The `stripText` visually-hidden span stays.
   - One `.js-seg` per `stripParts` part, classed `js-walk`/`js-train`/`js-ehail`, with `style={{ flex: max(share, .02), "--line": color }}`.
   - `.js-label`: `stripLabel(part, parts.length)`.
   - Putrajaya parts (`isPutrajaya`) add `js-light`: `.js-light .js-label { color: var(--ink); text-shadow: none }` plus `box-shadow: inset 0 0 0 2px var(--ink)`. This replaces `.strip-outlined`.
   - Then `.journey-strip-legend` (`aria-hidden`), with one entry per distinct mode/line: "Walk", the line name, "Grab / Bolt", using `.legend-swatch swatch-*`.
   - Delete the `.strip*` CSS.
7. **`Steps`** (L1255–1330, markup L2483–2518; ehail icon L2572–2574): `.option-steps` → `.steps-head` ("Steps" / "In order") → `<ol className="step-list">`, rendered from `stepRows(option)`:
   - each row is `li.step-row` with `.step-icon step-icon-{kind}` (train rows get `style={{"--line": color}}`; SVGs from L2491, L2500, L2573) and `.step-body` containing `.step-action`, `.step-meta` and an optional `.step-detail`;
   - the cover text uses `<span className="cover-good">`;
   - train detail: `<span className="line-pill" style={{"--line": color}}>{lineName}</span> {from} → {to}`.
   - `color-mix()` is fine; target browsers are current.
8. **`.results-action`** (L2734–2740, CSS L1525–1537):
   - `btn-primary` "Start journey". It calls `onStartJourney`, which Task 5 wires; until then, hide the button with `hidden={!onStartJourney}`.
   - `.results-action-note`: `{o.name} · {round(minutes)} min · {price(o.cost)}`.
   - Below it, `ShareBox`, moved out of the card: a full-width `.btn-ghost` "Share trip". The status/alert regions and the manual-copy `.field-input` stay unchanged.
9. `.results-footnote` (L1332–1342, markup L2742–2745): info SVG plus the existing copy "Prices and times are estimates, not live."
10. Remove the phone `scrollIntoView` effect. Changing stage now brings the results into view.
11. Delete the old `.cards`, `.card*`, `.badges`, `.steps`, `.step-note`, `.rain-line`, `.footnote` and `.share` rules.

**New helpers in `format.js`, each with tests:**
- `modeSummary(option)` → `[{kind, label, color?}]`, one item per leg in order. Walk → "Walk". Ehail → "Grab/Bolt". Train → one item per segment: `lineName(seg.line)` with `hexColor(seg.color)`. Test: walk-train-walk, ehail-only, and a two-line train leg.
- `stripLabel(part, count)` → `""` when `part.share < 0.12`; `"{m} min"` when `count === 1`; otherwise `"{m}"`, where m is `Math.round(part.min)`.
- `stepRows(option)` → `[{kind, action, meta, cover, detail, line, color, min, end}]`:
  - **walk:** action `Walk to ${walkTarget(legs, i)}`; meta `${distance(km)} · ${round(min)} min`; cover `${pct}% covered` when `covered_share > 0`, else `""`.
  - **ehail:** action `Grab/Bolt to ${walkTarget(legs, i)}`; meta `${distance(km)} · ${round(min)} min · ${price(rm)}`.
  - **train:** one row per segment. Action `Take the ${lineName} to ${stationName(seg.to)}`; detail `{from, to}` as station names. The first segment's meta is `${round(leg.min)} min · ${price([fare, fare])} fare`, or just the minutes when `fare` is not a number. Later segments get `""`.
  - `min`: the leg minutes on a walk/ehail row; for a train leg, on its first segment row and 0 on the others.
  - `end`: the last point of the leg's or segment's `path`, or `null`.
  - Keep `walkStepText` exported unchanged; its tests still run.
  - Test with a walk-train(2 segments)-walk option and an ehail option.
- `noticeKind(text)` → `"mobility"` when text equals `MSG_MOBILITY = "Stairs, lifts and kerbs are not checked yet. Gomy only keeps walking short."` (export it), else `"warning"`.

**Verify:**
- `npm test` (new cases pass, old ones unchanged); `npm run build`;
- in dev, the arrow keys still move the selection;
- the selected card expands its steps;
- the Putrajaya strip label is readable;
- Share still copies.

**Commit:** `feat(gomy): export results screen with cards, strip and steps`.

### Task 4: Preferences, Report, Report details and map labels

**Files:** `Preferences.jsx`, `Report.jsx`, `ReportDetails.jsx`, `MapView.jsx`, `style.css`.

**Preferences** (CSS L401–565; the export has no markup for it, so build it from these classes):
- `.prefs-backdrop` stays (fixed, `z-index: 2000`, scrolls). Inside it, the dialog `div.prefs` (role, `aria-modal`, `aria-labelledby`, focus trap and Escape all unchanged) wraps `.prefs-inner.prefs-scroll` with `max-width: 520px` and the L404–406 background.
- `.prefs-top` (L407–439): `.prefs-top-icon` (46px box with the slider SVG from export L2395), `.prefs-kicker` "Preferences", `<h2 id="prefs-title" className="prefs-title" tabIndex={-1}>How do you like to travel?</h2>`, `.prefs-sub` "Gomy remembers this. You can change it any time."
- Each question is still a `<fieldset className="pref-group">`. Its `<legend>` holds the `.pref-group-head`: `.pref-group-num` (1–5, `aria-hidden`), then `.pref-group-title` = label. `q.note` and "Walking is always allowed" become `.pref-group-hint` after the legend.
- Reset the fieldset: `border: 0; margin: 0; min-width: 0; padding: 18px 0; border-top: 1px solid #DCE7E3`. Give the legend `padding: 0; float: left; width: 100%` so the head lays out like the export.
- Chips: `.chip-row`, then `.chip` with `chip-on` when pressed. Keep `aria-pressed`. Add a `.chip-check` SVG (`<path d="M5 12l5 5L19 7"/>`, 14px, `aria-hidden`).
- `.prefs-footer` (L526–528): `btn-primary` "Show routes", then, if `onCancel`, `.btn-ghost` "Cancel" with `margin-top: 10px`.
- Delete the old `.prefs-note`, `.question`, `.chips` (prefs), `.btn-main` and `.prefs-actions` rules. Update every remaining `btn-main` user (Report, ReportDetails) to `btn-primary`.

**Report / ReportDetails** (no export screen; reuse the primitives):
- Headings `.panel-title` (unchanged). Hints `.panel-sub`.
- Step titles: `.pref-group-title` look, as class `.step-title`.
- Type chips: `chip chip-big` + `chip-on`.
- `btn-field` buttons become `small-btn`.
- The privacy `warn-box` becomes `.notice.notice-warning`.
- Inputs: `.field-input` (= `.place-input`).
- `.report-actions`: `btn-primary` and `btn-ghost`. The sticky bar keeps `position: sticky` with `background: var(--surface)`.
- `ReportDetails`: votes are `btn-primary` / `btn-ghost`.
- Keep every role, message and focus behaviour.

**MapView labels** (L2101–2138):
- Start/End tooltips use `className: "map-label-you"` / `"map-label-dest"` with the text `From: ${from.name}` / `To: ${to.name}`.
- Keep the circle markers' colours: start is white with an ink ring, end is solid ink (spec D).
- Remove the old `.leaflet-tooltip` rule.
- The report markers (`.rpt-*`) keep their CSS.

**Verify:**
- `npm test`; `npm run build`;
- prefs: first visit, Escape, Tab trap and focus return;
- report: send flow, the "Report sent" focus, and the details vote.

**Commit:** `style(gomy): export preferences, report screens and map labels`.

### Task 5: Live journey screen

The export's journey screen is built in the frontend only. It uses the selected option's existing geometry and steps plus the browser Geolocation API. It makes no new API calls.

**Files:** new `Journey.jsx`, new `journey.js` + `journey.test.js`, `App.jsx`, `MapView.jsx`, `Options.jsx` (wire `onStartJourney`), `style.css`.

1. `journey.js` (pure):
   - `distanceM([lat, lon], [lat, lon])`: haversine distance in metres.
   - `endPoints(rows, to)`: fills each `null` `end` with the next row's first non-null `end`, or with `[to.lat, to.lon]` for the last row.
   - `advanceStep(index, ends, pos, radiusM = 40)`: returns `index + 1` while `distanceM(pos, ends[index]) <= radiusM`, repeating so it can skip several rows. It never goes backwards and is capped at `ends.length`.
   - `remainingMin(rows, index)`: the sum of `rows[k].min` for `k >= index`, rounded.
   - Tests: distance sanity (KL Sentral→Bukit Bintang ≈ 2.9 km ±0.2), fill-forward, advance/no-advance/skip/cap, and remaining minutes.
2. `App.jsx`:
   - "Start journey" sets `stage = "journey"`. The `.panel` gets `hidden` and `.map-area` gets `map-area-journey` (full height: `flex: 1 1 auto`).
   - Render `<Journey option={selected option} to={to} onEnd={…}/>` inside `.map-area` as the overlay layer. Hide `.map-topbar` while in the journey stage.
   - `onEnd` sets `stage = "results"` and focuses the Start journey button.
   - Pass `userPos` to MapView.
3. `MapView.jsx`: a new prop `userPos`. When it is set, draw or move one `L.marker` with `divIcon({className: "user-dot-wrap", html: '<span class="user-dot"></span>', iconSize: [22, 22]})` and pan to it with `map.panTo` (no zoom change). When it is null, remove the marker.
4. `Journey.jsx` (markup L2763–2812, CSS L1739–1933 and L2111–2125):
   - **`.live-topbar`:**
     - `.map-back-btn` with aria-label "End journey" (it calls `onEnd`);
     - `.live-pill` with `.live-pill-dot` and status text. While the location is not yet known: "Waiting for location". Once it is: "Following your location". On errors use the existing copy: "Location is blocked. Pick your start on the map." becomes just "Location is blocked", and "This browser can't share your location." stays as it is.
     - On error, show `.live-pill-action` "Enable", which restarts the watch.
     - Omit the mute button (no audio guidance exists).
   - **`.live-instruction`** with `aria-live="polite"`:
     - the icon is the step's kind SVG (Task 3 icons, 24px);
     - `.live-instruction-distance`: "Now", or "{distanceM(pos, end)} m" rounded to 10 once the position is known;
     - `.live-instruction-action`: `rows[i].action`;
     - `.live-instruction-meta`: `rows[i].meta` (+ cover).
     - When `i === rows.length`: action "You have arrived", meta `to.name`.
   - **`.live-sheet`:**
     - `.live-eta-value` `remainingMin` + "min" + dot + `.live-eta-dest` `to {to.name}`;
     - `.live-next` `Next: {rows[i+1].action}`, or empty;
     - `.live-end-btn` "End";
     - `.live-progress` with `role="progressbar" aria-valuemin=0 aria-valuemax={n} aria-valuenow={i} aria-label="Journey progress"`, the fill width `i/n`, and meta "Step {min(i+1,n)} of {n}" / "Moves when you move".
   - `.map-attribution.map-attribution-live` (L1935–1938) replaces the shared one in this stage.
   - Geolocation: `navigator.geolocation.watchPosition(…, …, { enableHighAccuracy: true, maximumAge: 5000, timeout: 20000 })`. Clear the watch on unmount. Each fix calls `onPos(pos)` (App → `userPos`) and `advanceStep`.
   - Escape calls `onEnd`.
   - Port `.user-dot`/`.user-dot-wrap` (L2101–2108). `@keyframes livePulse` stays under the reduced-motion block.

**Verify:**
- `npm test`; `npm run build`;
- in dev, with Chrome DevTools sensors (custom location near the first step end), the step advances and the ETA drops;
- with location blocked, the pill shows "Enable";
- End restores the results with focus on Start journey.

**Commit:** `feat(gomy): live journey screen from selected route`.

### Task 6: Cleanup, responsive check and dist rebuild

**Files:** `style.css`, `gomy/web/dist/**`.

1. Remove any dead CSS left from the old UI. Use grep: every class in `style.css` must appear in a `.jsx` file or in a Leaflet/`divIcon` string. Remove token aliases nobody uses.
2. Check the phone (390×800) and desktop (1280×800) in the dev server: home, results, journey, prefs, report. Check that `html` never scrolls horizontally and that the panel scrolls on its own (`min-height: 0` chain).
3. Check that the `inert` wrapper still covers the map and panel while prefs is open.
4. `npm test`, then `npm run build`. Stage `gomy/web/dist` (old hashed assets deleted, new ones added).

**Commit:** `build(gomy): rebuild web dist for UI redesign`.

## Gaps

- **Preferences has no markup in the export** (L2233 is an empty frame). It is built from the export's prefs CSS (L401–565); the kicker "Preferences" and the 1–5 numbering are the only additions.
- **Data the API lacks:** shade, sidewalk quality and OKU accessibility. So these are omitted: the "Shaded sidewalk route" card (L2659–2731), the "Most shade" / "Better sidewalks" badges, the shade strip segment, `.results-oku-note`, `.badge-oku`/`.badge-rest`, and the `body.easy-read` / `body.oku-low-vision` modes (L2140–2195). The home mobility pill reads "Walking kept under 300 m", taken from the existing preference note, and never says "OKU-friendly".
- **Rain before planning:** weather comes only with a plan response, so the Home rain line shows only after a plan or while the demo switch is on, never a guessed "No rain".
- **Journey limits:**
  - Guidance runs in the frontend only (geolocation + existing route geometry): no voice, so no mute button.
  - Train stop counts are not in the API ("2 stops" is omitted).
  - "Covered walkway ahead" becomes the step's covered percentage.
  - Advancing uses a 40 m radius around each step's end point.
- **Left out on purpose:**
  - decorative or prototype-only parts: `.map-locate-fab`, `.map-reset-btn`, `.place-pin`/`.cat-*` markers, the DM Sans font;
  - the export's `#7FB5F0` focus ring (low contrast), replaced by the existing 3px blue ring;
  - the export's "Routes follow OSM routing" footnote: parts can be straight-line estimates, so it would be false.
- **Not in the export but kept:** Swap, Clear, Report a problem, Report details, Share trip. They are restyled with the export primitives.
