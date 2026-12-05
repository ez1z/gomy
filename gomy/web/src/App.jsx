import { useEffect, useRef, useState } from "react";
import Preferences from "./Preferences.jsx";
import MapView from "./MapView.jsx";
import Options from "./Options.jsx";
import PlaceField from "./PlaceField.jsx";
import Report from "./Report.jsx";
import ReportDetails from "./ReportDetails.jsx";
import { loadPrefs, savePrefs, priorityLabel, DEFAULT_PREFS } from "./prefs.js";
import { planTrip, createTrip, getTrip } from "./api.js";
import { buildTripBody, shareUrl, tripIdFromSearch, tripState } from "./reports.js";
import { DEMO_TRIPS, inKlangValley, MSG_OUTSIDE } from "./geo.js";

export default function App() {
  const [initial] = useState(() => loadPrefs());
  const [prefs, setPrefs] = useState(initial);
  // A shared link brings its own preferences, so it skips the first-visit screen.
  const [tripId] = useState(() => tripIdFromSearch(window.location.search));
  const [editing, setEditing] = useState(initial === null && !tripId);
  const headerBtn = useRef(null);
  const wasEditing = useRef(editing);

  const [from, setFrom] = useState(null);
  const [to, setTo] = useState(null);
  const [picking, setPicking] = useState(null);
  const [pickMsg, setPickMsg] = useState({ field: null, text: "" });
  const [rain, setRain] = useState(false);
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
  const reportBtn = useRef(null);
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

  useEffect(() => {
    if (prevView.current !== "plan" && view === "plan") reportBtn.current?.focus();
    prevView.current = view;
  }, [view]);

  useEffect(() => {
    setShare({ status: "idle", link: "", error: "" });
  }, [selected, plan.result, from, to]);

  // After the dialog closes, put focus on the header button (it may not exist
  // yet at mount on the first visit, so Preferences cannot do this alone).
  useEffect(() => {
    if (wasEditing.current && !editing) headerBtn.current?.focus();
    wasEditing.current = editing;
  }, [editing]);

  // Plan whenever both places (or prefs, or the rain demo) change; ignore stale replies.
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
    planTrip(from, to, prefs ?? DEFAULT_PREFS, rain, ctrl.signal)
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
  }, [from, to, prefs, rain]);

  const visible = prefs ? `Priority: ${priorityLabel(prefs.priority)}` : "";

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

  function startReport() {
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
    setDetail(r);
    setView("details");
  }

  const bump = () => setReportsVersion((v) => v + 1);

  return (
    <>
      <header className="app-header" inert={editing} aria-hidden={editing || undefined}>
        <h1 className="brand">Gomy</h1>
        {prefs && (
          <button
            type="button"
            ref={headerBtn}
            className="btn-small"
            aria-label={`${visible}. Change travel preferences`}
            onClick={() => setEditing(true)}
          >
            {visible}
          </button>
        )}
      </header>

      <main className="layout" inert={editing} aria-hidden={editing || undefined}>
        <section className="panel" aria-label="Plan your trip">
          <div hidden={view !== "plan"}>
          {tripError && !from && !to && <p className="field-error" role="alert">{tripError}</p>}
          <PlaceField
            label="From"
            value={from}
            onChange={(p) => setPlace("from", p)}
            picking={picking === "from"}
            onTogglePicking={() => togglePicking("from")}
            showLocation
            externalMessage={pickMsg.field === "from" ? pickMsg.text : ""}
          />
          <button
            type="button"
            className="btn-field swap"
            disabled={!from && !to}
            onClick={() => {
              setFrom(to);
              setTo(from);
              setPicking(null);
            }}
          >
            Swap
          </button>
          <PlaceField
            label="To"
            value={to}
            onChange={(p) => setPlace("to", p)}
            picking={picking === "to"}
            onTogglePicking={() => togglePicking("to")}
            externalMessage={pickMsg.field === "to" ? pickMsg.text : ""}
          />

          {(!from || !to) && (
            <div className="demo">
              <p className="demo-title">Or try a trip:</p>
              <div className="chips">
                {DEMO_TRIPS.map((t) => (
                  <button
                    key={t.label}
                    type="button"
                    className="chip"
                    onClick={() => {
                      setFrom(t.from);
                      setTo(t.to);
                      setPicking(null);
                    }}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          <button
            type="button"
            role="switch"
            aria-checked={rain}
            className="switch"
            onClick={() => setRain((r) => !r)}
          >
            <span className="switch-track" aria-hidden="true"><span className="switch-thumb" /></span>
            <span>Pretend it's raining (demo)</span>
            <span className="switch-state">{rain ? "On" : "Off"}</span>
          </button>

          <button type="button" ref={reportBtn} className="btn-field btn-report" onClick={startReport}>
            Report a problem
          </button>

          <Options plan={plan} selected={selected} onSelect={setSelected} share={share} onShare={onShare} />
          </div>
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
        </section>
        <MapView
          from={from}
          to={to}
          picking={picking}
          onPick={onPick}
          option={plan.result?.options?.[selected] ?? null}
          reportPin={view === "report" ? reportPin : null}
          onReportPin={setReportPin}
          onViewChange={(v) => (mapView.current = v)}
          onSelectReport={openDetails}
          reportsVersion={reportsVersion}
        />
      </main>

      {editing && (
        <Preferences
          initial={prefs}
          onSave={save}
          onCancel={prefs ? () => setEditing(false) : null}
          returnFocusTo={headerBtn}
        />
      )}
    </>
  );
}
