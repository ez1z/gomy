import { useEffect, useRef, useState } from "react";
import { voteReport } from "./api.js";
import { getDeviceId } from "./device.js";
import { reportType, relativeTime } from "./reports.js";

export default function ReportDetails({ report, onClose, onChanged }) {
  const [current, setCurrent] = useState(report);
  const [voted, setVoted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const heading = useRef(null);

  useEffect(() => {
    setCurrent(report);
    setVoted(false);
    setError("");
    heading.current?.focus();
  }, [report]);

  async function vote(stillThere) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const updated = await voteReport(current.id, getDeviceId(), stillThere);
      setCurrent(updated);
      setVoted(true);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
      onChanged();
    }
  }

  const t = reportType(current.type);
  const when = relativeTime(current.created_at);
  const still = current.still_there_count ?? 0;
  const gone = current.gone_count ?? 0;
  return (
    <section className="report" aria-label="Report details">
      <h2 className="panel-title" tabIndex={-1} ref={heading}>{t.label}</h2>
      {when && <p className="report-when">Reported {when}</p>}
      {current.photo_url && (
        <img className="report-photo" src={current.photo_url} alt={`Photo of the problem: ${t.label}`} loading="lazy" />
      )}
      {current.note && <p className="report-note">{current.note}</p>}

      <div className="report-step">
        <h3 className="step-title" id="still-there">Still there?</h3>
        <div className="vote-row" role="group" aria-labelledby="still-there">
          <button type="button" className="btn-primary" disabled={busy} onClick={() => vote(true)}>Yes, still there</button>
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => vote(false)}>No, it's gone</button>
        </div>
        <div role="status">
          {voted && (
            <p className="panel-sub">
              Thanks. Still there: {still}. Gone: {gone}.
            </p>
          )}
        </div>
        <div role="alert">{error && <p className="field-error">{error}</p>}</div>
      </div>

      <div className="report-actions sticky-actions">
        <button type="button" className="btn-ghost" onClick={onClose}>Close</button>
      </div>
    </section>
  );
}
