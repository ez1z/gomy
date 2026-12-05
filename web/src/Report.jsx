import { useEffect, useId, useRef, useState } from "react";
import { createReport, MSG_PHOTO_BIG } from "./api.js";
import { getDeviceId } from "./device.js";
import { inServiceArea, MSG_OUTSIDE } from "./geo.js";
import { REPORT_TYPES, NOTE_MAX, PHOTO_MAX_BYTES } from "./reports.js";

const MSG_NO_TYPE = "Choose what is wrong first.";
const MSG_NO_PIN = "Tap the map to place the pin.";
const MSG_LOCATION = "Couldn't get your location. Tap the map to place the pin.";

export default function Report({ pin, onPin, onUseCenter, onClose, onSent }) {
  const [type, setType] = useState(null);
  const [photo, setPhoto] = useState(null);
  const [note, setNote] = useState("");
  const [status, setStatus] = useState("idle"); // idle | sending | sent
  const [error, setError] = useState("");
  const [locMsg, setLocMsg] = useState("");
  const heading = useRef(null);
  const fileRef = useRef(null);
  const noteId = useId();
  const sendingRef = useRef(false);

  useEffect(() => {
    heading.current?.focus();
  }, [status]);

  function locate() {
    setLocMsg("");
    if (!("geolocation" in navigator)) {
      setLocMsg(MSG_LOCATION);
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const p = { lat: pos.coords.latitude, lon: pos.coords.longitude };
        if (!inServiceArea(p.lat, p.lon)) setLocMsg(MSG_OUTSIDE);
        else onPin(p);
      },
      () => setLocMsg(MSG_LOCATION),
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 },
    );
  }

  function onFile(e) {
    const f = e.target.files?.[0] ?? null;
    setError("");
    if (f && f.size > PHOTO_MAX_BYTES) {
      setPhoto(null);
      e.target.value = "";
      setError(MSG_PHOTO_BIG);
      return;
    }
    setPhoto(f);
  }

  function clearPhoto() {
    setPhoto(null);
    if (fileRef.current) fileRef.current.value = "";
  }

  async function submit(e) {
    e.preventDefault();
    if (sendingRef.current) return;
    setError("");
    if (!type) return setError(MSG_NO_TYPE);
    if (!pin) return setError(MSG_NO_PIN);
    if (!inServiceArea(pin.lat, pin.lon)) return setError(MSG_OUTSIDE);
    sendingRef.current = true;
    setStatus("sending");
    try {
      await createReport({ type, lat: pin.lat, lon: pin.lon, note: note.trim(), deviceId: getDeviceId(), photo });
      setStatus("sent");
      onSent();
    } catch (err) {
      setStatus("idle");
      setError(err.message);
    } finally {
      sendingRef.current = false;
    }
  }

  if (status === "sent") {
    return (
      <section className="report" aria-label="Report a problem">
        <h2 className="panel-title" tabIndex={-1} ref={heading}>Report sent</h2>
        <p className="report-thanks" role="status">Thanks. Your report is on the map.</p>
        <div className="report-actions">
          <button type="button" className="btn-primary" onClick={onClose}>Done</button>
        </div>
      </section>
    );
  }

  const sending = status === "sending";
  return (
    <form className="report" aria-label="Report a problem" onSubmit={submit} noValidate>
      <h2 className="panel-title" tabIndex={-1} ref={heading}>Report a problem</h2>
      <p className="panel-sub">This takes about 20 seconds. Other people will see it on the map.</p>

      <div className="report-step">
        <h3 className="step-title">1. Where is it?</h3>
        <p className="panel-sub">Tap the map or drag the pin. It starts at the map centre.</p>
        <div className="chip-row">
          <button type="button" className="small-btn" onClick={onUseCenter}>Move pin to map centre</button>
          <button type="button" className="small-btn" onClick={locate}>Use my location</button>
        </div>
        <p className="field-status" role="status">{locMsg}</p>
      </div>

      <fieldset className="report-step">
        <legend className="step-title">2. What is wrong?</legend>
        <div className="chip-row">
          {REPORT_TYPES.map((t) => (
            <button
              key={t.value}
              type="button"
              className={type === t.value ? "chip chip-big chip-on" : "chip chip-big"}
              aria-pressed={type === t.value}
              onClick={() => setType(t.value)}
            >
              {t.label}
              {t.hint && <span className="chip-hint">{t.hint}</span>}
            </button>
          ))}
        </div>
      </fieldset>

      <div className="report-step">
        <h3 className="step-title">3. Add details (optional)</h3>
        <label className="place-label" htmlFor={`${noteId}-photo`}>Photo</label>
        <input
          id={`${noteId}-photo`}
          ref={fileRef}
          className="file-input"
          type="file"
          accept="image/*"
          capture="environment"
          onChange={onFile}
        />
        <p className="notice notice-warning">Please don't photograph faces or number plates.</p>
        {photo && (
          <p className="panel-sub">
            {photo.name}{" "}
            <button type="button" className="link-btn" onClick={clearPhoto}>Remove photo</button>
          </p>
        )}
        <label className="place-label" htmlFor={noteId}>Note</label>
        <textarea
          id={noteId}
          className="field-input note-input"
          rows={3}
          maxLength={NOTE_MAX}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          aria-describedby={`${noteId}-count`}
        />
        <p className="panel-sub" id={`${noteId}-count`}>{note.length}/{NOTE_MAX}</p>
      </div>

      <div role="alert">{error && <p className="field-error">{error}</p>}</div>

      <div className="report-actions sticky-actions">
        <button type="submit" className="btn-primary" disabled={sending}>
          {sending ? "Sending..." : "Send report"}
        </button>
        <button type="button" className="btn-ghost" onClick={onClose} disabled={sending}>Cancel</button>
      </div>
    </form>
  );
}
