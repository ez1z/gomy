import { useEffect, useId, useRef, useState } from "react";
import { searchPlaces } from "./api.js";
import { inServiceArea, MSG_OUTSIDE } from "./geo.js";
import { suggestPlaces } from "./places.js";
import { isSavedPlace, loadSaved, samePlace, setSaved } from "./saved.js";

const MSG_NONE = "No place found. Try another name or pick it on the map.";

const PIN = (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11Z" /><circle cx="12" cy="10" r="2.3" /></svg>
);
const TRAIN = (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><rect x="6" y="4" width="12" height="13" rx="3" /><path d="M9 17l-1 2M15 17l1 2M9 9h6" /></svg>
);
const HOME = (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 11 12 4l8 7M6 9.5V20h12V9.5" /></svg>
);
const CAMPUS = (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M3 9l9-5 9 5-9 5-9-5ZM7 11.2V16c2.8 2 7.2 2 10 0v-4.8" /></svg>
);
const SEARCH = (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="m20 20-4.2-4.2" /></svg>
);

// A place picker for one step: type to see local matches at once, search the whole
// Klang Valley with the button (or Enter), use your location, or tap the map.
// `avoid` is the place at the other end of the trip: a saved place that matches it is not
// offered, so From and To can't be set to the same place by one tap.
export default function PlaceField({ label, question, value, onChange, picking, onTogglePicking, showLocation, externalMessage, autoFocus, avoid, canSave = true }) {
  const id = useId();
  const inputRef = useRef(null);
  const [text, setText] = useState(value?.name ?? "");
  const [state, setState] = useState("idle"); // idle | searching | results | none | error | locating
  const [results, setResults] = useState([]);
  const [message, setMessage] = useState("");
  const counter = useRef(0);
  const [saved, setSavedPlaces] = useState(loadSaved);
  const [savedMsg, setSavedMsg] = useState("");

  // Keep the box in step when the place is set from outside (demo, swap, map, clear).
  useEffect(() => {
    setText(value?.name ?? "");
    counter.current++;
    setResults([]);
    setState("idle");
    setMessage("");
    setSavedMsg("");
  }, [value]);

  useEffect(() => {
    if (autoFocus && window.matchMedia?.("(min-width: 800px)").matches) inputRef.current?.focus();
  }, [autoFocus]);

  function choose(place) {
    setState("idle");
    if (!inServiceArea(place.lat, place.lon)) {
      setMessage(MSG_OUTSIDE);
      return;
    }
    setMessage("");
    onChange({ name: place.name, lat: place.lat, lon: place.lon });
  }

  async function runSearch() {
    const q = text.trim();
    if (q.length < 2) {
      setMessage("Type at least 2 letters.");
      return;
    }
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
    setState("locating");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        if (my !== counter.current) return;
        choose({ name: "My location", lat: pos.coords.latitude, lon: pos.coords.longitude });
      },
      (err) => {
        if (my !== counter.current) return;
        setState("idle");
        setMessage(
          err.code === 1
            ? "Location is blocked. Search or pick the place on the map."
            : "Can't find your location. Search or pick the place on the map.",
        );
      },
      { timeout: 10000 },
    );
  }

  const typed = text.trim();
  const showLocal = typed.length >= 2 && typed !== value?.name && state !== "results";
  const local = showLocal ? suggestPlaces(typed) : [];
  const shown = message || externalMessage || "";

  return (
    <div className="place-step">
      <label className="step-question" htmlFor={id}>{question}</label>
      <div className="search-box">
        <span className="search-box-icon" aria-hidden="true">{SEARCH}</span>
        <input
          id={id}
          ref={inputRef}
          className={`search-input${picking ? " is-picking" : ""}`}
          type="search"
          value={text}
          autoComplete="off"
          maxLength={80}
          enterKeyHint="search"
          aria-label={label}
          placeholder="Station, mall, campus or address"
          onChange={(e) => {
            setText(e.target.value);
            if (state === "results" || state === "none") setState("idle");
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              if (local.length && local[0].name.toLowerCase() === typed.toLowerCase()) choose(local[0]);
              else runSearch();
            }
          }}
        />
        {text && (
          <button
            type="button"
            className="search-clear"
            aria-label={`Clear ${label}`}
            onClick={() => {
              counter.current++;
              setText("");
              setState("idle");
              setMessage("");
              if (value) onChange(null);
              inputRef.current?.focus();
            }}
          >
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><path d="M7 7l10 10M17 7 7 17" /></svg>
          </button>
        )}
      </div>

      <div className="quick-row">
        {showLocation && (
          <button type="button" className="quick-btn" onClick={locate} disabled={state === "locating"}>
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="12" r="7" /><circle cx="12" cy="12" r="2" fill="currentColor" stroke="none" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3" /></svg>
            {state === "locating" ? "Finding you…" : "My location"}
          </button>
        )}
        {saved.home && !samePlace(saved.home, avoid) && (
          <button type="button" className="quick-btn" onClick={() => choose(saved.home)}>
            {HOME}
            Home
          </button>
        )}
        {saved.campus && !samePlace(saved.campus, avoid) && (
          <button type="button" className="quick-btn" onClick={() => choose(saved.campus)}>
            {CAMPUS}
            Campus
          </button>
        )}
        <button type="button" className={`quick-btn${picking ? " is-on" : ""}`} aria-pressed={picking} onClick={onTogglePicking}>
          {PIN}
          {picking ? "Tap the map…" : "Pick on map"}
        </button>
      </div>

      <div className="field-status" role="status">
        {state === "searching" && <p className="hint">Searching…</p>}
        {state === "none" && <p className="hint">{MSG_NONE}</p>}
        {picking && <p className="hint">Tap anywhere on the map to set this place.</p>}
        {savedMsg && <p className="hint">{savedMsg}</p>}
      </div>
      {canSave && value && !isSavedPlace(saved, value) && (
        <div className="save-row">
          {[["home", "Home"], ["campus", "Campus"]].map(([key, word]) => (
            <button
              key={key}
              type="button"
              className="link-btn save-home"
              onClick={() => {
                setSavedPlaces(setSaved(key, value));
                setSavedMsg(`Saved ${value.name} as your ${word} on this device. Only you see it.`);
              }}
            >
              {saved[key] ? `Make this my ${word}` : `Save as ${word}`}
            </button>
          ))}
        </div>
      )}

      {(local.length > 0 || (showLocal && state !== "searching")) && (
        <ul className="suggest-list" aria-label="Suggestions">
          {local.map((r) => (
            <li key={`${r.name}-${r.lat}`}>
              <button type="button" className="suggest" onClick={() => choose(r)}>
                <span className="suggest-icon" aria-hidden="true">{/station/i.test(r.detail) ? TRAIN : PIN}</span>
                <span className="suggest-text">
                  <span className="suggest-name">{r.name}</span>
                  <span className="suggest-detail">{r.detail}</span>
                </span>
              </button>
            </li>
          ))}
          {showLocal && state !== "searching" && (
            <li>
              <button type="button" className="suggest suggest-more" onClick={runSearch}>
                <span className="suggest-icon" aria-hidden="true">{SEARCH}</span>
                <span className="suggest-text">
                  <span className="suggest-name">Search everywhere for “{typed}”</span>
                  <span className="suggest-detail">Addresses, shops and buildings</span>
                </span>
              </button>
            </li>
          )}
        </ul>
      )}

      {state === "results" && (
        <ul className="suggest-list" aria-label="Search results">
          {results.map((r, i) => (
            <li key={`${r.lat},${r.lon},${i}`}>
              <button type="button" className="suggest" onClick={() => choose(r)}>
                <span className="suggest-icon" aria-hidden="true">{PIN}</span>
                <span className="suggest-text">
                  <span className="suggest-name">{r.name}</span>
                  {r.detail && <span className="suggest-detail">{r.detail}</span>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {shown && <p className="field-error" role="alert">{shown}</p>}
    </div>
  );
}
