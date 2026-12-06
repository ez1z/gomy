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
import { DEMO_TRIPS, activeDemo, inServiceArea, MSG_OUTSIDE } from "./geo.js";
import { DEPART_CHOICES, departBounds, departError, departKey, resolveDepart, departOptions, klLocalIso, clockLabel } from "./format.js";
import RainCard from "./RainCard.jsx";
import TripTips from "./TripTips.jsx";
import { fetchHourly, chipRain, wetWalkMinutes } from "./weather.js";
import { firstFocusable } from "./focus.js";
import { PEEK_PX, sheetHeights, snapSheet, tapSheet } from "./sheet.js";
import { price } from "./format.js";
import { DEFAULT_STAY_MIN, MAX_STOPS, STAY_CHOICES, bestOrder, departAfter, moveStop, stayLabel, tripMinutes } from "./stops.js";

const IDLE_PLAN = { status: "idle", result: null, error: null };
const LOADING_PLAN = { status: "loading", result: null, error: null };
const BUS_RETRIES = 4;
const BUS_RETRY_MS = 5000;
const sleep = (ms, signal) =>
  new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new DOMException("Aborted", "AbortError"));
    const t = setTimeout(resolve, ms);
    signal?.addEventListener("abort", () => {
      clearTimeout(t);
      reject(new DOMException("Aborted", "AbortError"));
    }, { once: true });
  });
const MSG_LEG_BEFORE = "The part of the trip before this one has no route yet, so this part can't be timed.";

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
  const [step, setStep] = useState("from"); // from | to | when
  const [wxRows, setWxRows] = useState([]);
  const [pickMsg, setPickMsg] = useState({ field: null, text: "" });
  const [rain, setRain] = useState(false);
  // Departure for this trip only (not saved): a DEPART_CHOICES id, plus the picked KL time for "pick".
  const [departChoice, setDepartChoice] = useState("now");
  const [departPick, setDepartPick] = useState("");
  const departId = useId();
  const departInputId = useId();
  // Stops on the way: [{ id, place, stay }] in the user's order. Gomy picks the order
  // ("auto") until the user moves a stop ("manual").
  const [stops, setStops] = useState([]);
  const [orderMode, setOrderMode] = useState("auto");
  const [stopDraft, setStopDraft] = useState({ place: null, stay: DEFAULT_STAY_MIN });
  const stopSeq = useRef(0);
  const stayId = useId();
  // One plan per part of the trip (start to stop 1, stop 1 to stop 2, ... to the end).
  const [leg, setLeg] = useState(0);
  const [legPlans, setLegPlans] = useState([]);
  const [legSel, setLegSel] = useState([]);
  const chainCtrl = useRef(null);
  const requestId = useRef(0);
  const pendingOption = useRef(null);
  const [tripError, setTripError] = useState("");

  const ordered = orderMode === "auto" ? bestOrder(from, stops, to) : stops;
  const points = from && to ? [from, ...ordered.map((st) => st.place), to] : [];
  const legCount = Math.max(1, points.length - 1);
  const legI = Math.min(leg, legCount - 1);
  const legFrom = points.length ? points[legI] : from;
  const legTo = points.length ? points[legI + 1] : to;
  const plan = legPlans[legI] ?? IDLE_PLAN;
  const selected = legSel[legI] ?? 0;

  const [view, setView] = useState("plan"); // plan | report | details
  // Phone bottom sheet: peek (map nearly full screen), mid, or full.
  const [sheet, setSheet] = useState("mid");
  const [dragH, setDragH] = useState(null);
  const panelRef = useRef(null);
  const sheetDrag = useRef(null);
  const sheetMid = useRef(0);
  const sheetDragged = useRef(false);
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
        setStops([]);
        setFrom(st.from);
        setTo(st.to);
        setStep("when");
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

  // Plan each part of the trip in turn: the next part leaves a stop after the stay, so its
  // times and rain check are for when you will really be walking it. A newer plan cancels an older one.
  const depKey = departKey(departChoice, departPick);

  async function runChain(pts, stays, start, firstDepart) {
    const id = ++requestId.current;
    chainCtrl.current?.abort();
    const ctrl = new AbortController();
    chainCtrl.current = ctrl;
    const n = pts.length - 1;
    const failFrom = (k, error) =>
      setLegPlans((old) =>
        old.map((p, j) => (j === k ? { status: "error", result: null, error } : j > k ? { status: "error", result: null, error: MSG_LEG_BEFORE } : p)),
      );
    setLegPlans((old) => Array.from({ length: n }, (_, k) => (k < start ? old[k] ?? IDLE_PLAN : LOADING_PLAN)));
    setLegSel((old) => Array.from({ length: n }, (_, k) => (k < start ? old[k] ?? 0 : 0)));
    let depart = firstDepart;
    for (let k = start; k < n; k++) {
      let result;
      // Bus times for a new area can still be loading on the server. Show what came back,
      // then ask again a few times so the buses appear without another tap.
      for (let attempt = 0; ; attempt++) {
        try {
          result = await planTrip(pts[k], pts[k + 1], prefs ?? DEFAULT_PREFS, rain, ctrl.signal, depart);
        } catch (e) {
          if (e?.name === "AbortError" || id !== requestId.current) return;
          if (result) break; // keep the answer we have
          if (k === 0) pendingOption.current = null;
          failFrom(k, e.message);
          return;
        }
        if (id !== requestId.current) return;
        if (!result?.bus_loading || attempt >= BUS_RETRIES) break;
        const shown = result;
        setLegPlans((old) => old.map((p, j) => (j === k ? { status: "done", result: shown, error: null } : p)));
        try {
          await sleep(BUS_RETRY_MS, ctrl.signal);
        } catch {
          return;
        }
        if (id !== requestId.current) return;
      }
      let sel = 0;
      if (k === 0 && pendingOption.current) {
        const want = pendingOption.current;
        pendingOption.current = null;
        const idx = (result?.options ?? []).findIndex((o) => o.name === want);
        if (idx >= 0) sel = idx;
      }
      setLegPlans((old) => old.map((p, j) => (j === k ? { status: "done", result, error: null } : p)));
      setLegSel((old) => old.map((v, j) => (j === k ? sel : v)));
      if (k < n - 1) {
        depart = departAfter(result?.options?.[sel]?.arrive, stays[k]);
        if (!depart) {
          failFrom(k + 1, MSG_LEG_BEFORE);
          return;
        }
      }
    }
  }

  const tripKey = points.length
    ? JSON.stringify([points.map((p) => [p.lat, p.lon]), ordered.map((st) => st.stay), prefs, rain, depKey])
    : "";
  useEffect(() => {
    setLeg(0);
    if (!tripKey) {
      ++requestId.current;
      chainCtrl.current?.abort();
      setLegPlans([]);
      setLegSel([]);
      return;
    }
    setTripError("");
    runChain(points, ordered.map((st) => st.stay), 0, resolveDepart(departChoice, departPick, new Date()));
    return () => chainCtrl.current?.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tripKey]);

  // Picking another route on one part re-times the parts after it.
  function selectOption(i) {
    if (i === selected) return;
    setLegSel((old) => old.map((v, j) => (j === legI ? i : v)));
    if (legI >= legCount - 1) return;
    const depart = departAfter(plan.result?.options?.[i]?.arrive, ordered[legI].stay);
    if (depart) runChain(points, ordered.map((st) => st.stay), legI + 1, depart);
  }

  function moveTo(i, dir) {
    setStops(moveStop(ordered, i, dir));
    setOrderMode("manual");
  }

  function removeStop(id) {
    setStops((list) => list.filter((st) => st.id !== id));
  }

  function openStop() {
    setPicking(null);
    setPickMsg({ field: null, text: "" });
    setStopDraft({ place: null, stay: DEFAULT_STAY_MIN });
    setStep("stop");
  }

  function addStop() {
    if (!stopDraft.place) return;
    stopSeq.current += 1;
    const id = `s${stopSeq.current}`;
    setStops((list) => [...list, { id, place: stopDraft.place, stay: stopDraft.stay }]);
    setPicking(null);
    setStep("when");
  }

  const priority = prefs ? priorityLabel(prefs.priority) : "";
  const prefsLabel = `Priority: ${priority}. Change travel preferences`;
  const activeLabel = activeDemo(from, to);
  const departNow = new Date();
  const pickBounds = departBounds(departNow);
  const pickError = departChoice === "pick" ? departError(departPick, departNow) : "";
  const chips = departOptions(departNow);
  const departIso = (() => {
    const local = resolveDepart(departChoice, departPick, departNow) ?? klLocalIso(departNow);
    return `${local}:00+08:00`;
  })();
  const chosenOption = plan.status === "done" ? plan.result?.options?.[selected] : null;
  // The planner's rain card follows the time picked now and covers the whole trip, stops and
  // stays included. Parts whose routes are back lend their length; the rest are guessed.
  const plannerArrive = (() => {
    const legMin = legPlans.map((lp, k) => {
      const o = lp?.status === "done" ? lp.result?.options?.[legSel[k] ?? 0] : null;
      const s = Date.parse(o?.legs?.[0]?.start ?? ""), e = Date.parse(o?.arrive ?? "");
      return Number.isFinite(s) && Number.isFinite(e) && e > s ? (e - s) / 60000 : null;
    });
    const min = tripMinutes(points, ordered.map((st) => st.stay), legMin);
    if (!min) return undefined;
    return `${klLocalIso(new Date(Date.parse(departIso) + min * 60000))}:00+08:00`;
  })();
  const weatherKnown = plan.status === "done" && plan.result?.weather?.known;

  // Hourly rain where this part of the trip starts, fetched by this device (works even when the server can't).
  const wxAt = stage === "results" && legFrom ? legFrom : from;
  useEffect(() => {
    if (!wxAt) {
      setWxRows([]);
      return;
    }
    const ctrl = new AbortController();
    fetchHourly(wxAt.lat, wxAt.lon, ctrl.signal)
      .then(setWxRows)
      .catch(() => {});
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wxAt?.lat, wxAt?.lon]);

  // Keep the step in line with what is filled in.
  useEffect(() => {
    if (!from) setStep("from");
    else if (!to && (step === "when" || step === "stop")) setStep("to");
  }, [from, to, step]);

  function leaveAt(ts) {
    setDepartPick(klLocalIso(new Date(ts * 1000)));
    setDepartChoice("pick");
  }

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
    if (field === "stop") {
      setStopDraft((d) => ({ ...d, place }));
      setPicking(null);
      setPickMsg({ field: null, text: "" });
      return;
    }
    (field === "from" ? setFrom : setTo)(place);
    setPicking(null);
    setPickMsg({ field: null, text: "" });
    if (!place) return;
    if (field === "from") setStep(to ? "when" : "to");
    else setStep(from ? "when" : "from");
  }

  function onPick({ lat, lon }) {
    const field = picking;
    if (!inServiceArea(lat, lon)) {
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

  // A new stage, view or set of results starts with the sheet at its middle height.
  useEffect(() => {
    setSheet("mid");
    setDragH(null);
  }, [stage, view, plan.result]);

  const isPhone = () => !window.matchMedia?.("(min-width: 800px)").matches;
  const heightsNow = () => sheetHeights(window.innerHeight, sheetMid.current);

  function onSheetDown(e) {
    if (!isPhone() || !panelRef.current) return;
    const h = panelRef.current.getBoundingClientRect().height;
    if (sheet === "mid") sheetMid.current = h;
    sheetDrag.current = { y: e.clientY, h, lastY: e.clientY, lastT: e.timeStamp, v: 0, moved: false };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  }

  function onSheetMove(e) {
    const d = sheetDrag.current;
    if (!d) return;
    const dy = e.clientY - d.y;
    if (!d.moved && Math.abs(dy) < 6) return;
    d.moved = true;
    const dt = e.timeStamp - d.lastT;
    if (dt > 0) d.v = (e.clientY - d.lastY) / dt;
    d.lastY = e.clientY;
    d.lastT = e.timeStamp;
    const hs = heightsNow();
    setDragH(Math.min(hs.full, Math.max(hs.peek, d.h - dy)));
  }

  function onSheetUp(e) {
    const d = sheetDrag.current;
    sheetDrag.current = null;
    if (!d || !d.moved) return;
    sheetDragged.current = true; // the click that follows a drag is not a tap
    const hs = heightsNow();
    const h = Math.min(hs.full, Math.max(hs.peek, d.h - (e.clientY - d.y)));
    setDragH(null);
    setSheet(snapSheet(h, hs, d.v, sheet));
  }

  function onSheetClick() {
    if (sheetDragged.current) {
      sheetDragged.current = false;
      return;
    }
    if (sheet === "mid" && panelRef.current) sheetMid.current = panelRef.current.getBoundingClientRect().height;
    setSheet(tapSheet(sheet));
  }

  const peekOption = stage === "results" ? plan.result?.options?.[selected] : null;
  const sheetPx = dragH ?? (sheet === "peek" ? PEEK_PX : sheet === "full" ? heightsNow().full : null);
  const peeking = sheet === "peek" && dragH === null;

  return (
    <>
      <div className={`app${stage === "results" && view === "plan" ? " is-results" : ""}${sheetPx !== null ? " has-sheet-h" : ""}${dragH !== null ? " is-dragging" : ""}${peeking ? " sheet-peek" : ""}`} inert={editing} aria-hidden={editing || undefined}>
        <div className={`map-area${stage === "journey" ? " map-area-journey" : ""}`}>
          <MapView
            from={stage === "home" ? from : legFrom}
            to={stage === "home" ? to : legTo}
            stops={ordered.map((st) => st.place)}
            picking={picking}
            onPick={onPick}
            option={stage === "home" ? null : plan.result?.options?.[selected] ?? null}
            userPos={userPos}
            reportPin={view === "report" ? reportPin : null}
            onReportPin={setReportPin}
            onViewChange={(v) => (mapView.current = v)}
            onSelectReport={stage === "journey" ? undefined : openDetails}
            reportsVersion={reportsVersion}
          />

          {stage === "journey" && to && (
            <Journey option={plan.result?.options?.[selected] ?? null} to={legTo} onEnd={endJourney} onPos={setUserPos} />
          )}

          <div className="map-topbar" hidden={stage === "journey"}>
            {stage === "results" && from && to ? (
              <>
                <div className="map-trip-pill">
                  <span className="map-trip-pill-dot" aria-hidden="true" />
                  <span className="map-trip-pill-text">
                    {from.name} <span className="map-trip-arrow" aria-hidden="true">→</span> {to.name}
                    {ordered.length > 0 && <span className="map-trip-stops"> · {ordered.length} {ordered.length === 1 ? "stop" : "stops"}</span>}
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
                  <img className="map-brand-logo" src="/logo-128.png" alt="" width="28" height="28" />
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

        <section
          className="panel"
          aria-label="Plan your trip"
          hidden={stage === "journey"}
          ref={panelRef}
          style={sheetPx !== null ? { "--sheet-h": `${Math.round(sheetPx)}px` } : undefined}
        >
          <button
            type="button"
            className="panel-handle"
            aria-label={sheet === "peek" ? (stage === "results" ? "Show route options" : "Show the planner") : "Show more of the map"}
            onPointerDown={onSheetDown}
            onPointerMove={onSheetMove}
            onPointerUp={onSheetUp}
            onPointerCancel={onSheetUp}
            onClick={onSheetClick}
          >
            <span className="panel-handle-bar" aria-hidden="true" />
          </button>
          {peeking && (
            <button type="button" className="sheet-peek-bar" onClick={() => setSheet("mid")}>
              <span className="sheet-peek-text">
                {peekOption
                  ? `${peekOption.name} · ${peekOption.minutes} min · ${peekOption.cost?.[1] > 0 ? price(peekOption.cost) : "free"}`
                  : "Plan your trip"}
              </span>
              <span className="sheet-peek-more">{stage === "results" ? "Show options" : "Open"}</span>
            </button>
          )}
          <div className="panel-scroll" ref={scrollRef} hidden={peeking}>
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

            <div hidden={view !== "plan" || stage !== "home"} className="planner">
              {tripError && !from && !to && <p className="field-error" role="alert">{tripError}</p>}

              <div className="step-head">
                <ol className="step-dots" aria-label={`Step ${(step === "stop" ? 2 : ["from", "to", "when"].indexOf(step)) + 1} of 3`}>
                  {["from", "to", "when"].map((k, i) => {
                    const idx = step === "stop" ? 2 : ["from", "to", "when"].indexOf(step);
                    return <li key={k} className={i < idx ? "is-done" : i === idx ? "is-on" : ""} aria-hidden="true" />;
                  })}
                </ol>
                {step !== "from" && (
                  <button
                    type="button"
                    className="step-back"
                    onClick={() => {
                      setPicking(null);
                      setStep(step === "stop" ? "when" : step === "when" ? "to" : "from");
                    }}
                  >
                    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M15 18l-6-6 6-6" /></svg>
                    Back
                  </button>
                )}
              </div>

              {(from || to) && step !== "from" && (
                <div className="trip-summary">
                  <button type="button" className="trip-summary-row" onClick={() => setStep("from")} aria-label={`From ${from?.name ?? "not set"}. Change`}>
                    <span className="place-dot place-dot-start" aria-hidden="true" />
                    <span className="trip-summary-label">From</span>
                    <span className="trip-summary-name">{from?.name ?? "Choose a start"}</span>
                    <span className="trip-summary-edit" aria-hidden="true">Change</span>
                  </button>
                  {(step === "when" || step === "stop") && (
                    <button type="button" className="trip-summary-row" onClick={() => setStep("to")} aria-label={`To ${to?.name ?? "not set"}. Change`}>
                      <span className="place-dot place-dot-end" aria-hidden="true" />
                      <span className="trip-summary-label">To</span>
                      <span className="trip-summary-name">{to?.name}</span>
                      <span className="trip-summary-edit" aria-hidden="true">Change</span>
                    </button>
                  )}
                  {step === "when" && (
                    <button
                      type="button"
                      className="trip-swap"
                      aria-label="Swap start and destination"
                      onClick={() => {
                        setFrom(to);
                        setTo(from);
                        setStops((list) => [...list].reverse());
                        setPicking(null);
                      }}
                    >
                      <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M7 4v16M7 4 4 7M7 4l3 3M17 20V4M17 20l-3-3M17 20l3-3" /></svg>
                    </button>
                  )}
                </div>
              )}

              {step === "when" && (
                <div className="stops-box">
                  {ordered.length > 0 && (
                    <ol className="stops-list" aria-label="Stops on the way">
                      {ordered.map((st, i) => (
                        <li key={st.id} className="stop-row">
                          <span className="stop-num" aria-hidden="true">{i + 1}</span>
                          <span className="stop-text">
                            <span className="stop-name">{st.place.name}</span>
                            <span className="stop-stay">Stay {stayLabel(st.stay)}</span>
                          </span>
                          <span className="stop-actions">
                            <button type="button" className="stop-btn" aria-label={`Move ${st.place.name} earlier`} disabled={i === 0} onClick={() => moveTo(i, -1)}>
                              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 15l6-6 6 6" /></svg>
                            </button>
                            <button type="button" className="stop-btn" aria-label={`Move ${st.place.name} later`} disabled={i === ordered.length - 1} onClick={() => moveTo(i, 1)}>
                              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
                            </button>
                            <button type="button" className="stop-btn" aria-label={`Remove ${st.place.name}`} onClick={() => removeStop(st.id)}>
                              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
                            </button>
                          </span>
                        </li>
                      ))}
                    </ol>
                  )}
                  {ordered.length > 1 &&
                    (orderMode === "auto" ? (
                      <p className="stops-note">Gomy put your stops in the order with the least travel. Use the arrows to change it.</p>
                    ) : (
                      <p className="stops-note">
                        Your own order.{" "}
                        <button type="button" className="link-btn" onClick={() => setOrderMode("auto")}>Use Gomy's order</button>
                      </p>
                    ))}
                  {ordered.length < MAX_STOPS && (
                    <button type="button" className="stops-add" onClick={openStop}>
                      <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
                      {ordered.length ? "Add another stop" : "Add a stop on the way"}
                    </button>
                  )}
                </div>
              )}

              {step === "stop" && (
                <>
                  <PlaceField
                    label="Stop"
                    canSave={false}
                    question="Where do you want to stop on the way?"
                    value={stopDraft.place}
                    onChange={(p) => setPlace("stop", p)}
                    picking={picking === "stop"}
                    onTogglePicking={() => togglePicking("stop")}
                    autoFocus
                    externalMessage={pickMsg.field === "stop" ? pickMsg.text : ""}
                  />
                  <div className="stay-picker" role="group" aria-labelledby={stayId}>
                    <p className="step-question" id={stayId}>How long will you stay there?</p>
                    <div className="demo-chips">
                      {STAY_CHOICES.map((c) => {
                        const on = stopDraft.stay === c.min;
                        return (
                          <button
                            key={c.min}
                            type="button"
                            className={`demo-chip${on ? " demo-chip-active" : ""}`}
                            aria-pressed={on}
                            onClick={() => setStopDraft((d) => ({ ...d, stay: c.min }))}
                          >
                            {c.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                  <button type="button" className="btn-primary btn-next" disabled={!stopDraft.place} onClick={addStop}>
                    Add stop
                  </button>
                </>
              )}

              {step === "from" && (
                <>
                  <div className="planner-intro">
                    <img className="planner-intro-logo" src="/logo-128.png" alt="" width="56" height="56" />
                    <div>
                    <p className="planner-intro-title">Get around on foot, by bus, train or Grab</p>
                    <p className="planner-intro-sub">Three quick questions. We mix walking, trains, buses and rides, keep you under cover when rain is coming, and show the price.</p>
                    </div>
                  </div>
                  <PlaceField
                    label="From"
                    question="Where are you starting?"
                    value={from}
                    onChange={(p) => setPlace("from", p)}
                    picking={picking === "from"}
                    onTogglePicking={() => togglePicking("from")}
                    avoid={to}
                    showLocation
                    autoFocus
                    externalMessage={pickMsg.field === "from" ? pickMsg.text : ""}
                  />
                  {from && (
                    <button type="button" className="btn-primary btn-next" onClick={() => setStep(to ? "when" : "to")}>
                      Next: destination
                    </button>
                  )}
                  <div className="demo-trips">
                    <p className="demo-trips-label">No place in mind? Try a demo trip</p>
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
                              setStops([]);
                              setFrom(t.from);
                              setTo(t.to);
                              setPicking(null);
                              setStep("when");
                            }}
                          >
                            {t.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </>
              )}

              {step === "to" && (
                <>
                  <PlaceField
                    label="To"
                    question="Where are you going?"
                    value={to}
                    onChange={(p) => setPlace("to", p)}
                    picking={picking === "to"}
                    onTogglePicking={() => togglePicking("to")}
                    avoid={from}
                    autoFocus
                    externalMessage={pickMsg.field === "to" ? pickMsg.text : ""}
                  />
                  {to && (
                    <button type="button" className="btn-primary btn-next" onClick={() => setStep("when")}>
                      Next: when
                    </button>
                  )}
                </>
              )}

              {step === "when" && (
                <>
                  <div className="depart-picker" role="group" aria-labelledby={departId}>
                    <p className="step-question" id={departId}>When are you leaving?</p>
                    <div className="time-grid">
                      {chips.map((c) => {
                        const on = departChoice === c.id;
                        const at = c.id === "pick" ? departPick : c.depart;
                        const ts = c.id === "now" ? departNow.getTime() / 1000 : at ? Date.parse(`${at}:00+08:00`) / 1000 : null;
                        const wx = ts ? chipRain(wxRows, ts) : { level: "unknown", text: "" };
                        const time = c.id === "pick" ? (departPick ? clockLabel(departPick) : "Choose") : clockLabel(`${c.depart ?? klLocalIso(departNow)}`);
                        return (
                          <button
                            key={c.id}
                            type="button"
                            className={`time-tile${on ? " is-on" : ""}`}
                            aria-pressed={on}
                            onClick={() => setDepartChoice(c.id)}
                          >
                            <span className="time-tile-label">{c.label}</span>
                            <span className="time-tile-time">{time}</span>
                            {wx.text && (
                              <span className={`time-tile-wx wx-${wx.level}`}>
                                <span className="wx-dot" aria-hidden="true" />
                                {wx.text}
                              </span>
                            )}
                          </button>
                        );
                      })}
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

                  <RainCard
                    rows={wxRows}
                    depart={departIso}
                    arrive={plannerArrive}
                    simulated={rain}
                    compact
                    onLeaveAt={leaveAt}
                  />

                  <button
                    type="button"
                    ref={findBtn}
                    className="btn-primary btn-find"
                    disabled={!from || !to || !!pickError}
                    onClick={() => {
                      pendingFocus.current = resultsHeading.current;
                      setStage("results");
                    }}
                  >
                    <span>Find routes</span>
                    <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
                  </button>

                  <div className="demo-switch-row">
                    <div className="demo-switch-text">
                      <p className="demo-switch-title" id={titleId}>Pretend it's raining</p>
                      <p className="demo-switch-sub">Demo tool: see how routes change in rain.</p>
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
                </>
              )}

              <div className="panel-foot">
                {prefs?.mobility && <span className="oku-home-pill"><span className="oku-home-pill-dot" aria-hidden="true" />Walking kept under 300 m</span>}
                <button type="button" ref={reportBtnHome} className="link-btn" onClick={startReport}>
                  Report a problem on the map
                </button>
                <p className="estimate-footnote">Prices and times are estimates, not live.</p>
              </div>
            </div>

            <div hidden={view !== "plan" || stage !== "results"}>
              <div className="results-head">
                <button
                  type="button"
                  className="map-back-btn"
                  aria-label="Back to planner"
                  onClick={() => {
                    pendingFocus.current = findBtn.current;
                    setStep("when");
                    setStage("home");
                  }}
                >
                  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><path d="M15 18l-6-6 6-6" /></svg>
                </button>
                <h2 className="panel-title" tabIndex={-1} ref={resultsHeading}>Route options</h2>
              </div>
              {legCount > 1 && (
                <div className="leg-tabs" role="group" aria-label="Parts of your trip">
                  {points.slice(0, -1).map((p, k) => {
                    const lp = legPlans[k];
                    const o = lp?.result?.options?.[legSel[k] ?? 0];
                    const meta =
                      lp?.status === "loading"
                        ? "Planning..."
                        : o
                          ? `${clockLabel(o.legs?.[0]?.start)} to ${clockLabel(o.arrive)}`
                          : lp?.status === "error" || lp?.status === "done"
                            ? "No route"
                            : "";
                    return (
                      <button key={k} type="button" className={`leg-tab${k === legI ? " is-on" : ""}`} aria-pressed={k === legI} onClick={() => setLeg(k)}>
                        <span className="leg-tab-num" aria-hidden="true">{k + 1}</span>
                        <span className="leg-tab-text">
                          <span className="leg-tab-route">{p.name} → {points[k + 1].name}</span>
                          <span className="leg-tab-meta">{meta}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
              {legI > 0 && ordered[legI - 1] && (
                <p className="leg-stay">You leave {ordered[legI - 1].place.name} after {stayLabel(ordered[legI - 1].stay)} there. Times and rain are for then.</p>
              )}
              <Options
                weatherSlot={
                  plan.status === "done" && (
                    <RainCard
                      rows={wxRows}
                      depart={chosenOption?.legs?.[0]?.start ?? plan.result?.depart}
                      arrive={chosenOption?.arrive}
                      simulated={plan.result?.weather?.simulated}
                      serverSummary={plan.result?.weather?.summary}
                      onLeaveAt={(ts) => {
                        leaveAt(ts);
                      }}
                    />
                  )
                }
                tipsSlot={
                  <TripTips
                    option={chosenOption}
                    others={(plan.status === "done" ? plan.result?.options ?? [] : []).filter((o) => o !== chosenOption)}
                    from={legFrom}
                    to={legTo}
                    weather={plan.result?.weather}
                    prefs={prefs ?? DEFAULT_PREFS}
                  />
                }
                wetMinutes={weatherKnown ? null : (o) => wetWalkMinutes(o, wxRows)}
                plan={plan}
                selected={selected}
                onSelect={selectOption}
                priority={priority}
                share={share}
                onShare={ordered.length ? null : onShare}
                onStartJourney={startJourney}
                startRef={startBtn}
              />
              <button type="button" ref={reportBtnResults} className="link-btn" onClick={startReport}>
                Report a problem on the map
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
