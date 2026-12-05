import { rainAdvice, ribbonCells } from "./weather.js";
import { clockLabel } from "./format.js";

const SUN = (
  <svg viewBox="0 0 48 48" width="44" height="44" aria-hidden="true">
    <circle cx="24" cy="24" r="9" fill="#FFC53D" />
    <g stroke="#FFC53D" strokeWidth="3" strokeLinecap="round">
      <path d="M24 6v5M24 37v5M6 24h5M37 24h5M11.3 11.3l3.5 3.5M33.2 33.2l3.5 3.5M11.3 36.7l3.5-3.5M33.2 14.8l3.5-3.5" />
    </g>
  </svg>
);

function Cloud({ storm }) {
  return (
    <svg viewBox="0 0 48 48" width="44" height="44" aria-hidden="true" className="rc-cloud">
      <path d="M14 30h20a8 8 0 0 0 1-15.9A11 11 0 0 0 13.5 17 7 7 0 0 0 14 30Z" fill="#fff" stroke="#9FB3C8" strokeWidth="1.5" />
      {storm && <path d="M24 30l-4 7h5l-3 7" fill="none" stroke="#FFC53D" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />}
      <g className="rc-drops" stroke="#3B82F6" strokeWidth="2.2" strokeLinecap="round">
        <path d="M16 34l-1.5 4M30 34l-1.5 4M23 38l-1.5 4M36 36l-1.5 4" />
      </g>
    </svg>
  );
}

const toTs = (iso) => {
  const t = Date.parse(iso ?? "");
  return Number.isFinite(t) ? t / 1000 : null;
};

// The rain card: a sky that matches the forecast, one line on what it means for the trip,
// and an hour-by-hour ribbon with the trip's own hours marked.
export default function RainCard({ rows, depart, arrive, simulated, serverSummary, onLeaveAt, compact }) {
  const d = toTs(depart) ?? Date.now() / 1000;
  const a = toTs(arrive) ?? d + 30 * 60;
  const advice = simulated
    ? { level: "rain", title: "Simulated rain", tip: "Demo mode: routes prefer cover and rides as if it were raining.", betterDepart: null }
    : rainAdvice(rows ?? [], d, a);
  const cells = simulated ? [] : ribbonCells(rows ?? [], d, a, compact ? 6 : 8);

  if (!advice) {
    if (!serverSummary) return null;
    return (
      <div className="rain-card rc-unknown">
        <div className="rc-sky">
          <div className="rc-text">
            <p className="rc-title">{serverSummary}</p>
          </div>
        </div>
      </div>
    );
  }

  const level = advice.level;
  const wet = level === "rain" || level === "storm";
  const max = Math.max(60, ...cells.map((c) => c.prob));

  return (
    <section className={`rain-card rc-${level}`} aria-label="Rain forecast for this trip">
      <div className="rc-sky">
        <span className="rc-icon">{wet || level === "light" ? <Cloud storm={level === "storm"} /> : SUN}</span>
        <div className="rc-text">
          <p className="rc-title">{advice.title}</p>
          <p className="rc-tip">{advice.tip}</p>
          {simulated && <span className="rain-status-badge">Demo</span>}
        </div>
      </div>
      {cells.length > 0 && (
        <div className="rc-ribbon" role="img" aria-label={`Chance of rain by hour: ${cells.map((c) => `${c.label} ${c.prob}%`).join(", ")}`}>
          {cells.map((c) => (
            <div key={c.t} className={`rc-hour rc-l-${c.level}${c.inTrip ? " is-trip" : ""}`}>
              <span className="rc-prob">{c.prob}%</span>
              <span className="rc-bar-wrap">
                <span className="rc-bar" style={{ height: `${Math.max(6, (c.prob / max) * 100)}%` }} />
              </span>
              <span className="rc-label">{c.isNow ? "Now" : c.label}</span>
            </div>
          ))}
          <p className="rc-legend">
            <span className="rc-legend-trip" /> Your trip {clockLabel(depart)}{arrive ? `–${clockLabel(arrive)}` : ""}
          </p>
        </div>
      )}
      {advice.betterDepart && onLeaveAt && (
        <button type="button" className="rc-action" onClick={() => onLeaveAt(advice.betterDepart)}>
          Plan for {clockLabel(new Date((advice.betterDepart + 8 * 3600) * 1000).toISOString())} instead
        </button>
      )}
    </section>
  );
}
