import { useEffect, useMemo, useRef, useState } from "react";
import { ICON } from "./Options.jsx";
import { stepRows } from "./format.js";
import { advanceStep, distanceM, endPoints, remainingMin } from "./journey.js";

const GEO_OPTIONS = { enableHighAccuracy: true, maximumAge: 5000, timeout: 20000 };

const PILL_TEXT = {
  waiting: "Waiting for location",
  following: "Following your location",
  blocked: "Location is blocked",
  failed: "Can't find your location",
  unavailable: "This browser can't share your location.",
};

// Live guidance over the map for the selected option. Position comes from the browser;
// the steps and their end points come from the option already on screen (no API calls).
export default function Journey({ option, to, onEnd, onPos }) {
  const rows = useMemo(() => stepRows(option), [option]);
  const ends = useMemo(() => endPoints(rows, to), [rows, to]);
  const n = rows.length;

  const [index, setIndex] = useState(0);
  const [pos, setPos] = useState(null);
  const [status, setStatus] = useState(() => ("geolocation" in navigator ? "waiting" : "unavailable"));
  const [watchKey, setWatchKey] = useState(0);
  const endBtn = useRef(null);
  const latest = useRef({ ends, onPos, onEnd });
  latest.current = { ends, onPos, onEnd };

  // Watch the position; restarting (the Enable button) bumps watchKey to re-run this effect.
  useEffect(() => {
    if (!("geolocation" in navigator)) return undefined;
    const id = navigator.geolocation.watchPosition(
      (p) => {
        const here = [p.coords.latitude, p.coords.longitude];
        setStatus("following");
        setPos(here);
        latest.current.onPos?.(here);
        setIndex((i) => advanceStep(i, latest.current.ends, here));
      },
      (err) => setStatus(err.code === 1 ? "blocked" : "failed"),
      GEO_OPTIONS,
    );
    return () => navigator.geolocation.clearWatch(id);
  }, [watchKey]);

  useEffect(() => {
    endBtn.current?.focus();
    function onKey(e) {
      if (e.key === "Escape") latest.current.onEnd();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  function retry() {
    setStatus("waiting");
    setWatchKey((k) => k + 1);
  }

  const arrived = index >= n;
  const cur = rows[Math.min(index, Math.max(n - 1, 0))];
  const kind = cur?.kind ?? "walk";
  const distance = pos && !arrived ? `${Math.round(distanceM(pos, ends[index]) / 10) * 10} m` : "Now";
  const action = arrived ? "You have arrived" : cur.action;
  const meta = arrived ? to.name : [cur.meta, cur.cover].filter(Boolean).join(" · ");
  const next = !arrived && index + 1 < n ? rows[index + 1].action : "";
  const pct = n ? (index / n) * 100 : 0;

  return (
    <>
      <div className="live-topbar">
        <button ref={endBtn} type="button" className="map-back-btn" aria-label="End journey" onClick={onEnd}>
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><path d="M15 18l-6-6 6-6" /></svg>
        </button>
        <div className="live-pill">
          <span className="live-pill-dot" aria-hidden="true" />
          <span>{PILL_TEXT[status]}</span>
          {(status === "blocked" || status === "failed") && (
            <button type="button" className="live-pill-action" onClick={retry}>Enable</button>
          )}
        </div>
      </div>

      <div className="live-instruction" aria-live="polite">
        <div className="live-instruction-icon">{ICON[kind]}</div>
        <div className="live-instruction-text">
          <p className="live-instruction-distance">{distance}</p>
          <p className="live-instruction-action">{action}</p>
          <p className="live-instruction-meta">{meta}</p>
        </div>
      </div>

      <div className="live-sheet">
        <div className="live-sheet-handle" aria-hidden="true" />
        <div className="live-sheet-main">
          <div className="live-sheet-left">
            <div className="live-eta-row">
              <span className="live-eta-value">{remainingMin(rows, index)}</span>
              <span className="live-eta-unit">min</span>
              <span className="live-eta-dot" aria-hidden="true" />
              <span className="live-eta-dest">to {to.name}</span>
            </div>
            <p className="live-next">{next ? `Next: ${next}` : ""}</p>
          </div>
          <button type="button" className="live-end-btn" onClick={onEnd}>End</button>
        </div>
        <div className="live-progress" role="progressbar" aria-valuemin={0} aria-valuemax={n} aria-valuenow={index} aria-label="Journey progress">
          <div className="live-progress-bar">
            <span className="live-progress-fill" style={{ width: `${pct}%` }} />
          </div>
          <div className="live-progress-meta">
            <span>{`Step ${Math.min(index + 1, n)} of ${n}`}</span>
            <span>Moves when you move</span>
          </div>
        </div>
      </div>
    </>
  );
}
