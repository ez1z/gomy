import { useEffect, useRef } from "react";
import { stationName, price, distance, stripParts, lineName, isPutrajaya, rainText, walkStepText, noRouteFallback } from "./format.js";
import { problemCount } from "./reports.js";

const MSG_LOADING = "Finding routes. A new trip can take about 10 seconds.";

function stripText(option) {
  return (option.legs ?? [])
    .map((l) => {
      const m = Math.round(l.min || 0);
      if (l.mode === "train") {
        const names = [...new Set((l.segments ?? []).map((s) => lineName(s.line)))];
        return `${names.join(" then ") || "Train"} ${m} min`;
      }
      return `${l.mode === "ehail" ? "Grab/Bolt" : "Walk"} ${m} min`;
    })
    .join(", ");
}

function Strip({ option }) {
  const parts = stripParts(option);
  return (
    <>
      <div className="strip" aria-hidden="true">
        {parts.map((p, i) => (
          <span
            key={i}
            className={`strip-part strip-${p.mode}${isPutrajaya(p.color, p.line) ? " strip-outlined" : ""}`}
            style={{ flexGrow: Math.max(p.share, 0.02), ...(p.mode === "walk" ? {} : { background: p.color }) }}
          />
        ))}
      </div>
      <span className="visually-hidden">{stripText(option)}</span>
    </>
  );
}

function Steps({ option }) {
  const steps = [];
  (option.legs ?? []).forEach((l, i) => {
    if (l.mode === "walk") {
      const pct = Math.round((l.covered_share || 0) * 100);
      steps.push(
        <li key={`w${i}`}>
          {walkStepText(option.legs, i)}
          {pct > 0 && <span className="step-note"> {pct}% covered</span>}
        </li>,
      );
    } else if (l.mode === "ehail") {
      steps.push(
        <li key={`e${i}`}>
          Grab/Bolt {distance(l.km)} ({Math.round(l.min)} min), {price(l.rm)}
        </li>,
      );
    } else if (l.mode === "train") {
      (l.segments ?? []).forEach((s, j) =>
        steps.push(
          <li key={`t${i}-${j}`}>
            Take the {lineName(s.line)} from {stationName(s.from)} to {stationName(s.to)}
          </li>,
        ),
      );
    }
  });
  return <ol className="steps">{steps}</ol>;
}

function ShareBox({ share, onShare }) {
  const linkRef = useRef(null);
  useEffect(() => {
    if (share.status === "manual") linkRef.current?.select();
  }, [share.status]);
  return (
    <div className="share">
      <button type="button" className="btn-field" disabled={share.status === "sending"} onClick={onShare}>
        {share.status === "sending" ? "Sharing..." : "Share trip"}
      </button>
      <div role="status" className="share-status">
        {share.status === "copied" && <p className="hint">Link copied</p>}
        {share.status === "manual" && (
          <>
            <label className="hint" htmlFor="share-link">Copy this link</label>
            <input id="share-link" ref={linkRef} className="field-input" readOnly value={share.link} onFocus={(e) => e.target.select()} />
          </>
        )}
      </div>
      <div role="alert">{share.status === "error" && <p className="field-error">{share.error}</p>}</div>
    </div>
  );
}

function Skeletons() {
  return (
    <div aria-hidden="true">
      {[0, 1].map((i) => (
        <div key={i} className="card skeleton">
          <span className="sk sk-time" />
          <span className="sk sk-strip" />
          <span className="sk sk-line" />
        </div>
      ))}
    </div>
  );
}

export default function Options({ plan, selected, onSelect, share, onShare }) {
  const refs = useRef([]);
  const box = useRef(null);
  const result = plan.result;
  const options = result?.options ?? [];

  // On a phone the controls fill the screen, so bring the results into view once per new plan.
  useEffect(() => {
    if (plan.status !== "loading") return;
    if (typeof window.matchMedia !== "function" || !window.matchMedia("(max-width: 799px)").matches) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    box.current?.scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
  }, [plan]);

  function onKey(e, i) {
    let n = null;
    if (e.key === "ArrowDown" || e.key === "ArrowRight") n = (i + 1) % options.length;
    else if (e.key === "ArrowUp" || e.key === "ArrowLeft") n = (i - 1 + options.length) % options.length;
    else if (e.key === "Home") n = 0;
    else if (e.key === "End") n = options.length - 1;
    else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onSelect(i);
      return;
    }
    if (n !== null) {
      e.preventDefault();
      onSelect(n);
      refs.current[n]?.focus();
    }
  }

  return (
    <div className="plan-results" ref={box}>
      <div role="status" className="plan-status">
        {plan.status === "loading" && <p className="hint">{MSG_LOADING}</p>}
      </div>
      {plan.status === "loading" && <Skeletons />}
      {plan.status === "error" && <p className="field-error" role="alert">{plan.error}</p>}
      {plan.status === "done" && result && (
        <>
          <p className="rain-line">{rainText(result.weather)}</p>
          {(result.notices ?? []).map((n, i) => (
            <p key={i} className="warn-box">{n}</p>
          ))}
          {options.length === 0 && noRouteFallback(result.notices) && (
            <p className="warn-box">{noRouteFallback(result.notices)}</p>
          )}
          {options.length > 0 && (
            <div role="radiogroup" aria-label="Route options" className="cards">
              {options.map((o, i) => {
                const sel = i === selected;
                const covered = o.covered_km > 0 ? ` · ${distance(o.covered_km)} covered` : "";
                return (
                  <div key={i} className={`card${sel ? " is-selected" : ""}${o.over_limit ? " is-over" : ""}`}>
                    <button
                      type="button"
                      role="radio"
                      aria-checked={sel}
                      tabIndex={sel ? 0 : -1}
                      ref={(el) => (refs.current[i] = el)}
                      className="card-main"
                      onClick={() => onSelect(i)}
                      onKeyDown={(e) => onKey(e, i)}
                    >
                      <span className="card-top">
                        <span className="card-time">{Math.round(o.minutes)} min</span>
                        <span className="card-price">{price(o.cost)}</span>
                      </span>
                      <Strip option={o} />
                      <span className="card-name">{o.name}</span>
                      <span className="card-walk">
                        Walk {distance(o.walk_km)}
                        {covered}
                      </span>
                      {(o.badges?.length > 0 || o.over_limit) && (
                        <span className="badges">
                          {(o.badges ?? []).map((b) => (
                            <span key={b} className="badge">{b}</span>
                          ))}
                          {o.over_limit && <span className="badge badge-warn">More walking than you chose</span>}
                        </span>
                      )}
                      {o.reports?.length > 0 && <span className="card-problem">{problemCount(o)}</span>}
                      {i === 0 && o.why && <span className="card-why">{o.why}</span>}
                    </button>
                    {sel && <Steps option={o} />}
                    {sel && <ShareBox share={share} onShare={onShare} />}
                  </div>
                );
              })}
            </div>
          )}
          {options.length > 0 && <p className="footnote">Prices and times are estimates, not live.</p>}
        </>
      )}
    </div>
  );
}
