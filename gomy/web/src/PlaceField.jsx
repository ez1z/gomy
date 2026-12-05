import { useEffect, useId, useRef, useState } from "react";
import { searchPlaces } from "./api.js";
import { inKlangValley, MSG_OUTSIDE } from "./geo.js";

const MSG_NONE = "No place found. Try another name or pick it on the map.";

export default function PlaceField({ label, value, onChange, picking, onTogglePicking, showLocation, externalMessage }) {
  const id = useId();
  const [text, setText] = useState(value?.name ?? "");
  const [state, setState] = useState("idle"); // idle | searching | results | none | error
  const [results, setResults] = useState([]);
  const [message, setMessage] = useState("");
  const counter = useRef(0);

  // Keep the box in step when the place is set from outside (demo, swap, map, clear).
  useEffect(() => {
    setText(value?.name ?? "");
    counter.current++;
    setResults([]);
    setState("idle");
    setMessage("");
  }, [value]);

  function choose(place) {
    setState("idle");
    if (!inKlangValley(place.lat, place.lon)) {
      setMessage(MSG_OUTSIDE);
      return;
    }
    setMessage("");
    onChange({ name: place.name, lat: place.lat, lon: place.lon });
  }

  async function runSearch() {
    const q = text.trim();
    if (q.length < 2) return;
    const my = ++counter.current;
    setMessage("");
    setState("searching");
    try {
      const found = await searchPlaces(q);
      if (my !== counter.current) return;
      setResults(found);
      setState(found.length ? "results" : "none");
    } catch (e) {
      if (my !== counter.current) return;
      setMessage(e.message);
      setState("error");
    }
  }

  function locate() {
    setMessage("");
    if (!("geolocation" in navigator)) {
      setMessage("This browser can't share your location.");
      return;
    }
    const my = ++counter.current;
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        if (my !== counter.current) return;
        choose({ name: "My location", lat: pos.coords.latitude, lon: pos.coords.longitude });
      },
      (err) => {
        if (my !== counter.current) return;
        setMessage(
          err.code === 1
            ? "Location is blocked. Pick your start on the map."
            : "Can't find your location. Pick your start on the map.",
        );
      },
      { timeout: 10000 },
    );
  }

  function clear() {
    counter.current++;
    setText("");
    setState("idle");
    setMessage("");
    onChange(null);
  }

  const shown = message || externalMessage || "";

  return (
    <div className="field">
      <label className="field-label" htmlFor={id}>{label}</label>
      <div className="field-row">
        <input
          id={id}
          className="field-input"
          type="text"
          value={text}
          autoComplete="off"
          maxLength={80}
          enterKeyHint="search"
          placeholder="Search for a place, then press Enter"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              runSearch();
            }
          }}
        />
        {value && (
          <button type="button" className="btn-field" aria-label={`Clear ${label}`} onClick={clear}>
            Clear
          </button>
        )}
      </div>
      <div className="field-actions">
        <button type="button" className="btn-field" aria-pressed={picking} onClick={onTogglePicking}>
          {picking ? "Tap the map" : "On map"}
        </button>
        {showLocation && (
          <button type="button" className="btn-field" onClick={locate}>My location</button>
        )}
      </div>
      <div className="field-status" role="status">
        {state === "searching" && <p className="hint">Searching…</p>}
        {state === "none" && <p className="hint">{MSG_NONE}</p>}
      </div>
      {state === "results" && (
        <ul className="place-results">
          {results.map((r, i) => (
            <li key={`${r.lat},${r.lon},${i}`}>
              <button type="button" className="result" onClick={() => choose(r)}>
                <span className="result-name">{r.name}</span>
                {r.detail && <span className="result-detail">{r.detail}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
      {shown && <p className="field-error" role="alert">{shown}</p>}
    </div>
  );
}
