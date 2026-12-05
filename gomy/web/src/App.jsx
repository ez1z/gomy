import { useEffect, useId, useRef, useState } from "react";
import Preferences from "./Preferences.jsx";
import MapView from "./MapView.jsx";
import Options from "./Options.jsx";
import PlaceField from "./PlaceField.jsx";
import Report from "./Report.jsx";
import ReportDetails from "./ReportDetails.jsx";
import Journey from "./Journey.jsx";
import { loadPrefs, savePrefs, priorityLabel, DEFAULT_PREFS } from "./prefs.js";
import { planTrip, createTrip, getTrip } from "./api.js";
import { buildTripBody, shareUrl, tripIdFromSearch, tripState } from "./reports.js";
import { DEMO_TRIPS, activeDemo, inKlangValley, MSG_OUTSIDE } from "./geo.js";
import { isRainy, rainText, DEPART_CHOICES, departBounds, departError, departKey, resolveDepart } from "./format.js";
import { firstFocusable } from "./focus.js";

// The element that had focus before a dialog or report opened, or null.
function currentFocus() {
  const a = document.activeElement;
  return a && a !== document.body ? a : null;
}

export default function App() {
  const [initial] = useState(() => loadPrefs());
  const [prefs, setPrefs] = useState(initial);
  // A shared link brings its own preferences, so it skips the first-visit screen.
  const [tripId] = useState(() => tripIdFromSearch(window.location.search));
  const [editing, setEditing] = useState(initial === null && !tripId);
  const prefsOpener = useRef(null);
  const homePrefsBtn = useRef(null);
  const wasEditing = useRef(editing);

  const [stage, setStage] = useState("home"); // home | results | journey
  const scrollRef = useRef(null);
  const findBtn = useRef(null);
  const resultsHeading = useRef(null);
  const startBtn = useRef(null);
  const reportBtnHome = useRef(null);
  const reportBtnResults = useRef(null);
  const [userPos, setUserPos] = useState(null); // [lat, lon] during a journey, else null
  const pendingFocus = useRef(null);
  const titleId = useId();

  const [from, setFrom] = useState(null);
  const [to, setTo] = useState(null);
  const [picking, setPicking] = useState(null);
  const [pickMsg, setPickMsg] = useState({ field: null, text: "" });
  const [rain, setRain] = useState(false);
  // Departure for this trip only (not saved): a DEPART_CHOICES id, plus the picked KL time for "pick".
  const [departChoice, setDepartChoice] = useState("now");
  const [departPick, setDepartPick] = useState("");
  const departId = useId();
  const departInputId = useId();
  const [plan, setPlan] = useState({ status: "idle", result: null, error: null });
  const [selected, setSelected] = useState(0);
  const requestId = useRef(0);
  const pendingOption = useRef(null);
  const [tripError, setTripError] = useState("");

  const [view, setView] = useState("plan"); // plan | report | details
  const [reportPin, setReportPin] = useState(null);
  const [detail, setDetail] = useState(null);
  const [reportsVersion, setReportsVersion] = useState(0);
  const [share, setShare] = useState({ status: "idle", link: "", error: "" });
  const mapView = useRef({ center: null });
  const reportOpener = useRef(null);
  const prevView = useRef("plan");

  // Load a shared trip once: apply its places and preferences for this session only
  // (no savePrefs), then drop ?trip from the URL so a reload does not re-apply it.
  useEffect(() => {
    if (!tripId) return;
    const ctrl = new AbortController();
    const clearParam = () => {
      const u = new URL(window.location.href);
      u.searchParams.delete("trip");
      window.history.replaceState(null, "", u.pathname + u.search + u.hash);
    };
    getTrip(tripId, ctrl.signal)
      .then((trip) => {
        const st = tripState(trip);
        pendingOption.current = st.optionName;
        setPrefs(st.prefs);
        setFrom(st.from);
        setTo(st.to);
        setStage("results");
        clearParam();
      })
      .catch((e) => {
        if (e?.name === "AbortError") return;
        setTripError(e.message);
        clearParam();
        if (loadPrefs() === null) setEditing(true);
      });
    return () => ctrl.abort();
  }, [tripId]);

  // Going back to the planner: return focus to whatever opened the report. If that element is gone
  // (a vote redraws the map markers), fall back to the stage's entry point, then to a Report button.
  useEffect(() => {
    if (prevView.current !== "plan" && view === "plan") {
      const el = reportOpener.current;
      reportOpener.current = null;
      if (el?.isConnected) el.focus();
      else
        firstFocusable(
          stage === "results"
            ? [resultsHeading.current, reportBtnResults.current]
            : [findBtn.current, reportBtnHome.current],
        )?.focus();
    }
    prevView.current = view;
  }, [view]);

  // Each stage change starts at the top of the panel and moves focus to the requested target.
  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = 0;
    const target = pendingFocus.current;
    pendingFocus.current = null;
    target?.focus();
  }, [stage]);

  // Without both places there is nothing to show on results.
  useEffect(() => {
    if (stage === "results" && (!from || !to)) setStage("home");
  }, [from, to, stage]);

  useEffect(() => {
    setShare({ status: "idle", link: "", error: "" });
  }, [selected, plan.result, from, to]);

  // After the dialog closes, focus the button that opened it. On a first visit, or after a
  // failed shared-trip load, there is no opener, so fall back to the home preferences button.
  useEffect(() => {
    if (wasEditing.current && !editing) {
      const opener = prefsOpener.current;
      (opener?.isConnected ? opener : homePrefsBtn.current)?.focus();
    }
    wasEditing.current = editing;
  }, [editing]);

  // Plan whenever both places (or prefs, the rain demo or the departure) change; ignore stale replies.
  // Relative departures ("In 30 min") are worked out here, when the plan starts.
  const depKey = departKey(departChoice, departPick);
  useEffect(() => {
    const id = ++requestId.current;
    if (!from || !to) {
      setPlan({ status: "idle", result: null, error: null });
      return;
    }
    setPlan({ status: "loading", result: null, error: null });
    setSelected(0);
    setTripError("");
    const ctrl = new AbortController();
    const depart = resolveDepart(departChoice, departPick, new Date());
    planTrip(from, to, prefs ?? DEFAULT_PREFS, rain, ctrl.signal, depart)
      .then((result) => {
        if (id !== requestId.current) return;
        setPlan({ status: "done", result, error: null });
        const want = pendingOption.current;
        pendingOption.current = null;
        if (want) {
          const idx = (result?.options ?? []).findIndex((o) => o.name === want);
          if (idx >= 0) setSelected(idx);
        }
      })
      .catch((e) => {
        if (e?.name === "AbortError") return;
        if (id !== requestId.current) return;
        pendingOption.current = null;
        setPlan({ status: "error", result: null, error: e.message });
      });
    return () => ctrl.abort();
  }, [from, to, prefs, rain, depKey]);

  const priority = prefs ? priorityLabel(prefs.priority) : "";
  const prefsLabel = `Priority: ${priority}. Change travel preferences`;
  const activeLabel = activeDemo(from, to);
  // Rain line: the planned trip's weather, else the demo switch, else nothing.
  const weather = plan.status === "done" ? plan.result?.weather : null;
  const rainInfo = weather ?? (rain ? { simulated: true } : null);
  const departNow = new Date();
  const pickBounds = departBounds(departNow);
  const pickError = departChoice === "pick" ? departError(departPick, departNow) : "";

  function openPrefs(e) {
    prefsOpener.current = e.currentTarget;
    setEditing(true);
  }

  function save(next) {
    savePrefs(next);
    setPrefs(next);
    setEditing(false);
  }

  function setPlace(field, place) {
    (field === "from" ? setFrom : setTo)(place);
    setPicking(null);
    setPickMsg({ field: null, text: "" });
  }

  function onPick({ lat, lon }) {
    const field = picking;
    if (!inKlangValley(lat, lon)) {
      setPickMsg({ field, text: MSG_OUTSIDE });
      setPicking(null);
      return;
    }
    setPlace(field, { name: "Pinned on map", lat, lon });
  }

  function togglePicking(field) {
    setPickMsg({ field: null, text: "" });
    setPicking((p) => (p === field ? null : field));
  }

  async function onShare() {
    const option = plan.result?.options?.[selected];
    if (!option || !from || !to) return;
    setShare({ status: "sending", link: "", error: "" });
    try {
      const { id } = await createTrip(buildTripBody(from, to, prefs ?? DEFAULT_PREFS, option.name));
      const link = shareUrl(window.location.origin, id);
      try {
        await navigator.clipboard.writeText(link);
        setShare({ status: "copied", link, error: "" });
      } catch {
        setShare({ status: "manual", link, error: "" });
      }
    } catch (e) {
      setShare({ status: "error", link: "", error: e.message });
    }
  }

  function startJourney() {
    setPicking(null);
    setUserPos(null);
    setStage("journey");
  }

  // Ending a journey returns to the results with focus on Start journey.
  function endJourney() {
    pendingFocus.current = startBtn.current;
    setUserPos(null);
    setStage("results");
  }

  function startReport() {
    reportOpener.current = currentFocus();
    setPicking(null);
    setDetail(null);
    const c = mapView.current.center;
    setReportPin(c ? { lat: c.lat, lon: c.lng } : null);
    setView("report");
  }

  function useCentre() {
    const c = mapView.current.center;
    if (c) setReportPin({ lat: c.lat, lon: c.lng });
  }

  function backToPlan() {
    setReportPin(null);
    setDetail(null);
    setView("plan");
  }

  function openDetails(r) {
    if (view === "report") return;
    if (view === "plan") reportOpener.current = currentFocus();
    setDetail(r);
    setView("details");
  }

  const bump = () => setReportsVersion((v) => v + 1);

  return (
    <>
      <div className="app" inert={editing} aria-hidden={editing || undefined}>
        <div className={`map-area${stage === "journey" ? " map-area-journey" : ""}`}>
          <MapView
            from={from}
            to={to}
            picking={picking}
            onPick={onPick}
            option={plan.result?.options?.[selected] ?? null}
            userPos={userPos}
            reportPin={view === "report" ? reportPin : null}
            onReportPin={setReportPin}
            onViewChange={(v) => (mapView.current = v)}
            onSelectReport={stage === "journey" ? undefined : openDetails}
            reportsVersion={reportsVersion}
          />

          {stage === "journey" && to && (
            <Journey option={plan.result?.options?.[selected] ?? null} to={to} onEnd={endJourney} onPos={setUserPos} />
          )}

          <div className="map-topbar" hidden={stage === "journey"}>
            {stage === "results" && from && to ? (
              <>
                <button
                  type="button"
                  className="map-back-btn"
                  aria-label="Back to planner"
                  onClick={() => {
                    pendingFocus.current = findBtn.current;
                    setStage("home");
                  }}
                >
                  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><path d="M15 18l-6-6 6-6" /></svg>
                </button>
                <div className="map-trip-pill">
                  <span className="map-trip-pill-dot" aria-hidden="true" />
                  <span className="map-trip-pill-text">
                    {from.name} <span className="map-trip-arrow" aria-hidden="true">→</span> {to.name}
                  </span>
                </div>
                {prefs && (
                  <button
                    type="button"
                    className="pref-summary-btn pref-summary-btn-compact"
                    aria-label={prefsLabel}
                    onClick={openPrefs}
                  >
                    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><path d="M4 7h10M18 7h2M4 17h2M10 17h10M14 7a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM8 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z" /></svg>
                  </button>
                )}
              </>
            ) : (
              <>
                <h1 className="map-brand">
                  <span className="map-brand-dot" aria-hidden="true" />
                  <span className="map-brand-name">Gomy</span>
                </h1>
                {prefs && (
                  <button type="button" ref={homePrefsBtn} className="pref-summary-btn" aria-label={prefsLabel} onClick={openPrefs}>
                    <span>{priority}</span>
                    <span className="pref-summary-sep" aria-hidden="true">·</span>
                    <span className="pref-summary-change">change</span>
                  </button>
                )}
              </>
            )}
          </div>

          <p className={`map-attribution${stage === "journey" ? " map-attribution-live" : ""}`}>© OpenStreetMap contributors</p>
        </div>

        <section className="panel" aria-label="Plan your trip" hidden={stage === "journey"}>
          <div className="panel-handle" aria-hidden="true" />
          <div className="panel-scroll" ref={scrollRef}>
            {view === "report" && (
              <Report
                pin={reportPin}
                onPin={setReportPin}
                onUseCenter={useCentre}
                onClose={backToPlan}
                onSent={() => {
                  bump();
                  setReportPin(null);
                }}
              />
            )}
            {view === "details" && detail && <ReportDetails report={detail} onClose={backToPlan} onChanged={bump} />}

            <div hidden={view !== "plan" || stage !== "home"}>
              <div className="panel-head">
                <p className="panel-title">Plan a trip</p>
                <p className="panel-sub">Walking, trains and e-hailing across the Klang Valley.</p>
                {prefs?.mobility && (
                  <div className="oku-home-pill">
                    <span className="oku-home-pill-dot" aria-hidden="true" />
                    Walking kept under 300 m
                  </div>
                )}
              </div>

              {tripError && !from && !to && <p className="field-error" role="alert">{tripError}</p>}

              {rainInfo && (
                <div className={`rain-status${isRainy(rainInfo) ? " is-raining" : ""}`}>
                  <span className="rain-status-icon" aria-hidden="true">
                    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M8 19v2M8 13v2M16 19v2M16 13v2M12 21v2M12 15v2" /><path d="M20 16.6A5 5 0 0 0 18 7h-1.26A8 8 0 1 0 4 15.25" /></svg>
                  </span>
                  <span className="rain-status-text">{rainText(rainInfo)}</span>
                  {rainInfo.simulated && <span className="rain-status-badge">Simulated</span>}
                </div>
              )}

              <div className="place-fields">
                <PlaceField
                  label="From"
                  dot="start"
                  value={from}
                  onChange={(p) => setPlace("from", p)}
                  picking={picking === "from"}
                  onTogglePicking={() => togglePicking("from")}
                  showLocation
                  externalMessage={pickMsg.field === "from" ? pickMsg.text : ""}
                />
                <div className="place-divider">
                  <div className="place-divider-line" aria-hidden="true" />
                  <button
                    type="button"
                    className="small-btn"
                    disabled={!from && !to}
                    onClick={() => {
                      setFrom(to);
                      setTo(from);
                      setPicking(null);
                    }}
                  >
                    Swap
                  </button>
                </div>
                <PlaceField
                  label="To"
                  dot="end"
                  value={to}
                  onChange={(p) => setPlace("to", p)}
                  picking={picking === "to"}
                  onTogglePicking={() => togglePicking("to")}
                  externalMessage={pickMsg.field === "to" ? pickMsg.text : ""}
                />
              </div>

              <p className="field-hint" aria-live="polite">
                {picking === "from" && "Tap the map to set From"}
                {picking === "to" && "Tap the map to set To"}
              </p>

              <div className="depart-picker" role="group" aria-labelledby={departId}>
                <p className="depart-title" id={departId}>Leave</p>
                <div className="chip-row depart-chips">
                  {DEPART_CHOICES.map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      className={`chip${departChoice === c.id ? " chip-on" : ""}`}
                      aria-pressed={departChoice === c.id}
                      onClick={() => setDepartChoice(c.id)}
                    >
                      {c.label}
                    </button>
                  ))}
                </div>
                {departChoice === "pick" && (
                  <div className="depart-pick">
                    <label className="depart-pick-label" htmlFor={departInputId}>Leave at (Kuala Lumpur time)</label>
                    <input
                      id={departInputId}
                      type="datetime-local"
                      className="field-input depart-input"
                      min={pickBounds.min}
                      max={pickBounds.max}
                      value={departPick}
                      aria-describedby={`${departInputId}-hint`}
                      onChange={(e) => setDepartPick(e.target.value)}
                    />
                    <p
                      className={pickError ? "field-error depart-pick-hint" : "depart-pick-hint"}
                      id={`${departInputId}-hint`}
                      aria-live="polite"
                    >
                      {pickError || (departPick ? "" : "Until you pick a time, routes are for leaving now.")}
                    </p>
                  </div>
                )}
              </div>

              <div className="demo-trips">
                <p className="demo-trips-label">Or try a trip:</p>
                <div className="demo-chips">
                  {DEMO_TRIPS.map((t) => {
                    const on = activeLabel === t.label;
                    return (
                      <button
                        key={t.label}
                        type="button"
                        className={`demo-chip${on ? " demo-chip-active" : ""}`}
                        aria-pressed={on}
                        onClick={() => {
                          setFrom(t.from);
                          setTo(t.to);
                          setPicking(null);
                        }}
                      >
                        {t.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="demo-switch-row">
                <div className="demo-switch-text">
                  <p className="demo-switch-title" id={titleId}>Pretend it's raining</p>
                  <p className="demo-switch-sub">Demo tool only.</p>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={rain}
                  aria-labelledby={titleId}
                  className="toggle"
                  onClick={() => setRain((r) => !r)}
                >
                  <span className="toggle-track"><span className="toggle-thumb" /></span>
                </button>
              </div>

              <button
                type="button"
                ref={findBtn}
                className="btn-primary btn-find"
                disabled={!from || !to}
                onClick={() => {
                  pendingFocus.current = resultsHeading.current;
                  setStage("results");
                }}
              >
                <span>Find routes</span>
                <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
              </button>

              <button type="button" ref={reportBtnHome} className="btn-ghost btn-report" onClick={startReport}>
                Report a problem
              </button>
              <p className="estimate-footnote">Prices and times are estimates, not live.</p>
            </div>

            <div hidden={view !== "plan" || stage !== "results"}>
              <div className="results-head">
                <h2 className="panel-title" tabIndex={-1} ref={resultsHeading}>Route options</h2>
              </div>
              <Options
                plan={plan}
                selected={selected}
                onSelect={setSelected}
                priority={priority}
                share={share}
                onShare={onShare}
                onStartJourney={startJourney}
                startRef={startBtn}
              />
              <button type="button" ref={reportBtnResults} className="btn-ghost btn-report" onClick={startReport}>
                Report a problem
              </button>
            </div>
          </div>
        </section>
      </div>

      {editing && (
        <Preferences
          initial={prefs}
          onSave={save}
          onCancel={prefs ? () => setEditing(false) : null}
          returnFocusTo={prefsOpener}
        />
      )}
    </>
  );
}
