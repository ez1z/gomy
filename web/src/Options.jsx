import { Fragment, useEffect, useRef } from "react";
import { price, distance, stripParts, coverSplitText, lineName, isPutrajaya, noRouteFallback, modeSummary, stripLabel, stepRows, noticeKind, legendEntries, departLabel, hazardBadges, klLocalIso } from "./format.js";
import { problemCount } from "./reports.js";

const MSG_LOADING = "Finding routes. A new trip can take about 10 seconds.";

export const ICON = {
  walk: (
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="5" r="2" /><path d="M9 20l2-5 1-3 2 2 1 4M10 12l-2 2M12 12l2-2" /></svg>
  ),
  train: (
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" aria-hidden="true"><rect x="6" y="4" width="12" height="13" rx="3" /><path d="M9 17l-1 2M15 17l1 2M9 9h6" /></svg>
  ),
  bus: (
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" aria-hidden="true"><rect x="5" y="4" width="14" height="13" rx="2.5" /><path d="M5 11h14M8 17v2.5M16 17v2.5M9 7.5h6" /></svg>
  ),
  ehail: (
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 17h14v-5l-2-4H7l-2 4v5Z" /><circle cx="8.5" cy="17" r="1.5" /><circle cx="15.5" cy="17" r="1.5" /></svg>
  ),
};

const INFO_ICON = (
  <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path d="M12 7v5l.01 0M12 16h.01" /></svg>
);

const NOTICE_ICON = (
  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path d="M12 7v5l.01 0M12 16h.01" /></svg>
);

function stripText(option) {
  return (option.legs ?? [])
    .map((l) => {
      const m = Math.round(l.min || 0);
      if (l.mode === "bus") return `Bus ${l.segments?.[0]?.line ?? l.route ?? ""} ${m} min`;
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
      <span className="journey-strip" aria-hidden="true">
        {parts.map((p, i) => (
          <span
            key={i}
            className={`js-seg js-${p.mode}${p.covered ? " js-covered" : ""}${isPutrajaya(p.color, p.line) ? " js-light" : ""}`}
            style={{ flex: Math.max(p.share, 0.02), "--line": p.color }}
          >
            <span className="js-label">{stripLabel(p, parts.length)}</span>
          </span>
        ))}
      </span>
      <span className="visually-hidden">{stripText(option)}</span>
      <span className="journey-strip-legend" aria-hidden="true">
        {legendEntries(parts).map(([label, p]) => (
          <span key={label}>
            <span
              className={`legend-swatch swatch-${p.mode}${p.covered ? " swatch-covered" : ""}`}
              style={p.mode === "train" || p.mode === "bus" ? { "--line": p.color } : undefined}
            />
            {label}
          </span>
        ))}
      </span>
    </>
  );
}

function Steps({ option }) {
  return (
    <div className="option-steps">
      <div className="steps-head">
        <p className="steps-title">Steps</p>
        <p className="steps-sub">In order</p>
      </div>
      <ol className="step-list">
        {stepRows(option).map((r, i) => (
          <li key={i} className="step-row">
            <span
              className={`step-icon step-icon-${r.kind}`}
              style={r.kind === "train" || r.kind === "bus" ? { "--line": r.color } : undefined}
              aria-hidden="true"
            >
              {ICON[r.kind]}
            </span>
            <div className="step-body">
              <p className="step-action">{r.action}</p>
              {(r.meta || r.cover) && (
                <p className="step-meta">
                  {r.meta}
                  {r.meta && r.cover && " · "}
                  {r.cover && <span className="cover-good">{r.cover}</span>}
                </p>
              )}
              {r.detail && (
                <p className="step-detail">
                  <span className="line-pill" style={{ "--line": r.color }}>{lineName(r.line)}</span>
                  {` ${r.detail.from} → ${r.detail.to}`}
                </p>
              )}
              {r.hazards.map((h, j) => (
                <p key={j} className={`notice step-hazard ${h.level === "warning" ? "notice-warning" : "notice-mobility"}`}>
                  <span className="visually-hidden">{h.level === "warning" ? "Weather warning: " : "Weather: "}</span>
                  {h.text}
                </p>
              ))}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

function ShareBox({ share, onShare }) {
  const linkRef = useRef(null);
  useEffect(() => {
    if (share.status === "manual") linkRef.current?.select();
  }, [share.status]);
  return (
    <div className="share-box">
      <button type="button" className="btn-ghost" disabled={share.status === "sending"} onClick={onShare}>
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

function Loading() {
  return (
    <div className="loading-card" aria-hidden="true">
      <div className="loading-spinner">
        <span /><span /><span />
      </div>
      <p className="loading-title">Finding routes</p>
      <p className="loading-text">A new trip can take about 10 seconds.</p>
      <div className="loading-bars">
        <div className="loading-bar" />
        <div className="loading-bar loading-bar-short" />
      </div>
    </div>
  );
}

function Notice({ kind, children }) {
  return (
    <div className={`notice notice-${kind}`}>
      <span className="notice-icon">{NOTICE_ICON}</span>
      <p>{children}</p>
    </div>
  );
}

export default function Options({ plan, selected, onSelect, priority, share, onShare, onStartJourney, startRef, weatherSlot, wetMinutes, tipsSlot }) {
  const refs = useRef([]);
  const result = plan.result;
  const options = result?.options ?? [];
  const chosen = options[selected] ?? options[0];
  const fallback = result ? noRouteFallback(result.notices) : "";
  const today = klLocalIso(new Date()).slice(0, 10);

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
    <div className="plan-results">
      <div role="status" className="plan-status">
        {plan.status === "loading" && <span className="visually-hidden">{MSG_LOADING}</span>}
      </div>
      {plan.status === "loading" && <Loading />}
      {plan.status === "error" && (
        <div role="alert" className="notice notice-warning">
          <span className="notice-icon">{NOTICE_ICON}</span>
          <p>{plan.error}</p>
        </div>
      )}
      {plan.status === "done" && result && (
        <>
          {options.length > 0 && (
            <p className="panel-sub">
              Best for <strong>{priority}</strong> priority · {options.length} {options.length === 1 ? "option" : "options"}
            </p>
          )}
          <div className="notices">
            {weatherSlot}
            {(result.notices ?? []).map((n, i) => (
              <Notice key={i} kind={noticeKind(n)}>{n}</Notice>
            ))}
            {options.length === 0 && fallback && <Notice kind="warning">{fallback}</Notice>}
          </div>

          {options.length > 0 && (() => {
            // when every option is over the walking limit the notice above already says so
            const overTag = !options.every((o) => o.over_limit);
            return (
            <div role="radiogroup" aria-label="Route options" className="option-cards">
              {options.map((o, i) => {
                const sel = i === selected;
                const times = departLabel(result.depart, o.arrive, today);
                const coverSplit = coverSplitText(o);
                const weatherBadges = hazardBadges(o);
                const wet = wetMinutes ? wetMinutes(o) : 0;
                const modes = modeSummary(o);
                const showModes = !(modes.length === 1 && modes[0].label.replace(/\s/g, "") === o.name.replace(/\s/g, ""));
                return (
                  <div
                    key={i}
                    className={`option-card${sel ? " option-card-selected" : ""}${o.over_limit ? " option-card-over" : ""}`}
                  >
                    <button
                      type="button"
                      role="radio"
                      aria-checked={sel}
                      tabIndex={sel ? 0 : -1}
                      ref={(el) => (refs.current[i] = el)}
                      className="option-card-main"
                      onClick={() => onSelect(i)}
                      onKeyDown={(e) => onKey(e, i)}
                    >
                      <span className="option-card-top">
                        <span>
                          <span className="option-name">{o.name}</span>
                          <span className="option-modes" hidden={!showModes}>
                            {modes.map((m, j) => (
                              <Fragment key={j}>
                                {j > 0 && <span aria-hidden="true">·</span>}
                                {m.color && <span className="line-dot" style={{ "--line": m.color }} />}
                                <span>{m.label}</span>
                              </Fragment>
                            ))}
                          </span>
                        </span>
                        <span className="option-price">
                          <span className="option-price-value">{price(o.cost)}</span>
                          <span className="option-price-label">estimate</span>
                        </span>
                      </span>
                      <span className="option-metrics">
                        <span className="option-time">
                          <span className="option-time-value">{Math.round(o.minutes)}</span>
                          <span className="option-time-unit">min</span>
                        </span>
                        <span className="option-metrics-divider" aria-hidden="true" />
                        <span className="option-metric">
                          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="7" r="3" /><path d="M5.5 20a6.5 6.5 0 0 1 13 0" /></svg>
                          <span>{distance(o.walk_km)} walk</span>
                        </span>
                      </span>
                      {coverSplit && (
                        <span className="option-metric option-metric-cover option-cover-split">
                          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><path d="M4 14 12 6l8 8" /><path d="M12 6v14" /></svg>
                          <span>{coverSplit}</span>
                        </span>
                      )}
                      {times && <span className="option-times">{times}</span>}
                      <Strip option={o} />
                      {(o.badges?.length > 0 || o.breaks?.length > 0 || weatherBadges.length > 0 || wet > 0 || (overTag && o.over_limit) || o.reports?.length > 0) && (
                        <span className="option-badges">
                          {(o.badges ?? []).map((b) => (
                            <span key={b} className="badge">{b}</span>
                          ))}
                          {(o.breaks ?? []).map((b) => (
                            <span key={`break-${b}`} className="badge badge-warn">
                              <span className="visually-hidden">Outside your settings: </span>{b}
                            </span>
                          ))}
                          {weatherBadges.map((b) => (
                            <span key={`weather-${b.label}`} className={`badge ${b.level === "warning" ? "badge-warn" : "badge-weather"}`}>{b.label}</span>
                          ))}
                          {wet > 0 && <span className="badge badge-weather">{wet} min walk in rain</span>}
                          {overTag && o.over_limit && !(o.breaks?.length > 0) && <span className="badge badge-warn">More walking than you chose</span>}
                          {o.reports?.length > 0 && <span className="badge badge-warn">{problemCount(o)}</span>}
                        </span>
                      )}
                      {i === 0 && o.why && <span className="option-why">{o.why}</span>}
                    </button>
                    {sel && <Steps option={o} />}
                  </div>
                );
              })}
            </div>
            );
          })()}

          {chosen && tipsSlot}
          {chosen && (
            <>
              <div className="results-action">
                <button type="button" ref={startRef} className="btn-primary btn-start" hidden={!onStartJourney} onClick={onStartJourney}>
                  <span className="btn-start-text">
                    <span>Start journey</span>
                    <span className="btn-start-sub">{`${chosen.name} · ${Math.round(chosen.minutes)} min · ${price(chosen.cost)}`}</span>
                  </span>
                  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
                </button>
              </div>
              {onShare && <ShareBox share={share} onShare={onShare} />}
            </>
          )}
          {options.length > 0 && (
            <p className="results-footnote">
              {INFO_ICON}
              <span>Prices and times are estimates, not live.</span>
            </p>
          )}
        </>
      )}
    </div>
  );
}
