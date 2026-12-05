import { useEffect, useRef, useState } from "react";
import { DEFAULT_PREFS } from "./prefs.js";

const QUESTIONS = [
  {
    key: "priority",
    label: "What matters most?",
    choices: [
      ["budget", "Save money"],
      ["fastest", "Get there fast"],
      ["mix", "A mix"],
    ],
  },
  {
    key: "walk",
    label: "How far will you walk?",
    choices: [
      ["little", "Up to 500 m"],
      ["some", "Up to 1.2 km"],
      ["lots", "Up to 2.5 km"],
    ],
  },
  {
    key: "keep_dry",
    label: "Rain",
    choices: [
      [true, "Keep me dry"],
      [false, "I don't mind"],
    ],
  },
  {
    key: "mobility",
    label: "Wheelchair, stroller, heavy bags",
    choices: [
      [false, "No"],
      [true, "Yes"],
    ],
    note: "Yes caps walking at 300 m. Stairs, lifts and kerbs are not checked yet.",
  },
];

const FOCUSABLE = "button:not([disabled]), [href], input, select, textarea";

function CheckIcon() {
  return (
    <svg className="chip-check" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M5 12l5 5L19 7" />
    </svg>
  );
}

export default function Preferences({ initial, onSave, onCancel, returnFocusTo }) {
  const [draft, setDraft] = useState(initial || DEFAULT_PREFS);
  const root = useRef(null);
  const title = useRef(null);

  useEffect(() => {
    title.current?.focus();
    const back = returnFocusTo?.current;
    return () => back?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function onKeyDown(e) {
    if (e.key === "Escape" && onCancel) {
      e.preventDefault();
      onCancel();
      return;
    }
    if (e.key !== "Tab") return;
    const items = [...root.current.querySelectorAll(FOCUSABLE)];
    const first = items[0];
    const last = items[items.length - 1];
    const active = document.activeElement;
    if (e.shiftKey && (active === first || active === title.current)) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && active === last) {
      e.preventDefault();
      first.focus();
    }
  }

  const set = (key, value) => setDraft((d) => ({ ...d, [key]: value }));

  return (
    <div className="prefs-backdrop">
      <div
        ref={root}
        className="prefs"
        role="dialog"
        aria-modal="true"
        aria-labelledby="prefs-title"
        onKeyDown={onKeyDown}
      >
        <div className="prefs-inner prefs-scroll">
          <div className="prefs-top">
            <div className="prefs-top-icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><path d="M4 7h10M18 7h2M4 17h2M10 17h10M14 7a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM8 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z" /></svg>
            </div>
            <p className="prefs-kicker">Preferences</p>
            <h2 id="prefs-title" className="prefs-title" tabIndex={-1} ref={title}>
              How do you like to travel?
            </h2>
            <p className="prefs-sub">Gomy remembers this. You can change it any time.</p>
          </div>

          {QUESTIONS.map((q, i) => (
            <fieldset className="pref-group" key={q.key}>
              <legend>
                <span className="pref-group-head">
                  <span className="pref-group-num" aria-hidden="true">{i + 1}</span>
                  <span className="pref-group-title">{q.label}</span>
                </span>
              </legend>
              {q.note && <p className="pref-group-hint">{q.note}</p>}
              <div className="chip-row">
                {q.choices.map(([value, text]) => {
                  const on = draft[q.key] === value;
                  return (
                    <button
                      type="button"
                      key={text}
                      className={on ? "chip chip-on" : "chip"}
                      aria-pressed={on}
                      onClick={() => set(q.key, value)}
                    >
                      <CheckIcon />
                      {text}
                    </button>
                  );
                })}
              </div>
            </fieldset>
          ))}

          <fieldset className="pref-group">
            <legend>
              <span className="pref-group-head">
                <span className="pref-group-num" aria-hidden="true">5</span>
                <span className="pref-group-title">Transport</span>
              </span>
            </legend>
            <p className="pref-group-hint">Walking is always allowed</p>
            <div className="chip-row">
              <button
                type="button"
                className={draft.train ? "chip chip-on" : "chip"}
                aria-pressed={draft.train}
                onClick={() => set("train", !draft.train)}
              >
                <CheckIcon />
                Train
              </button>
              <button
                type="button"
                className={draft.ehail ? "chip chip-on" : "chip"}
                aria-pressed={draft.ehail}
                onClick={() => set("ehail", !draft.ehail)}
              >
                <CheckIcon />
                Grab / Bolt
              </button>
            </div>
          </fieldset>

          <div className="prefs-footer">
            <button type="button" className="btn-primary" onClick={() => onSave(draft)}>
              Show routes
            </button>
            {onCancel && (
              <button type="button" className="btn-ghost" onClick={onCancel}>
                Cancel
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
