import { useEffect, useRef, useState } from "react";
import { DEFAULT_PREFS } from "./prefs.js";

// One question per screen. Use Next to move forward; the transport step lets
// you pick several, then Finish.
export const STEPS = [
  {
    key: "priority",
    kicker: "Your priority",
    title: "What matters most on a trip?",
    choices: [
      { value: "budget", label: "Save money", sub: "Trains and walking before rides", icon: "coin" },
      { value: "fastest", label: "Get there fast", sub: "Quickest door to door", icon: "bolt" },
      { value: "mix", label: "A bit of both", sub: "Good value without long detours", icon: "balance" },
    ],
  },
  {
    key: "walk",
    kicker: "Walking",
    title: "How far are you happy to walk?",
    choices: [
      { value: "little", label: "Up to 500 m", sub: "About 6 minutes", icon: "walk1" },
      { value: "some", label: "Up to 1.2 km", sub: "About 15 minutes", icon: "walk2" },
      { value: "lots", label: "Up to 2.5 km", sub: "About 30 minutes", icon: "walk3" },
    ],
  },
  {
    key: "keep_dry",
    kicker: "Rain",
    title: "When it rains, what should Gomy do?",
    choices: [
      { value: true, label: "Keep me dry", sub: "Prefer covered walkways and rides", icon: "umbrella" },
      { value: false, label: "I don't mind rain", sub: "Rain won't change my route", icon: "cloud" },
    ],
  },
  {
    key: "mobility",
    kicker: "Access",
    title: "Travelling with a wheelchair, stroller or heavy bags?",
    note: "Yes keeps walking under 300 m. Stairs, lifts and kerbs are not checked yet.",
    choices: [
      { value: false, label: "No", sub: "Normal walking", icon: "walk2" },
      { value: true, label: "Yes", sub: "Keep walking very short", icon: "access" },
    ],
  },
  {
    key: "step_free",
    kicker: "Accessibility",
    title: "Do you need step-free access? (OKU)",
    note: "We avoid known steps and narrow or uneven paths. Accessibility data is incomplete, so check before you travel.",
    choices: [
      { value: false, label: "No", sub: "Normal walking", icon: "walk2" },
      { value: true, label: "Yes, step-free", sub: "Avoid known steps and narrow paths", icon: "access" },
    ],
  },
  {
    key: "fewer_changes",
    kicker: "Changes",
    title: "How do you feel about changing between train, bus and rides?",
    choices: [
      { value: false, label: "I don't mind", sub: "Best route, even with a change or two", icon: "swap" },
      { value: true, label: "Fewer changes", sub: "Stay on one ride, even if it's a bit slower", icon: "direct" },
    ],
  },
  {
    key: "transport",
    kicker: "Transport",
    title: "How can you get around?",
    note: "Walking is always included. Pick any you would use.",
    multi: true,
    choices: [
      { value: "train", label: "Train", sub: "LRT, MRT, Monorail and BRT", icon: "train" },
      { value: "bus", label: "Bus", sub: "Rapid KL, Rapid Penang and BAS.MY", icon: "bus" },
      { value: "ehail", label: "Grab / Bolt", sub: "E-hailing rides", icon: "car" },
    ],
  },
];

const ICONS = {
  coin: <><circle cx="12" cy="12" r="8" /><path d="M14.5 9.5c-.5-1-1.5-1.5-2.5-1.5-1.4 0-2.5.8-2.5 2s1.1 1.6 2.5 2 2.5.8 2.5 2-1.1 2-2.5 2c-1 0-2-.5-2.5-1.5M12 6.5V8M12 16v1.5" /></>,
  bolt: <path d="M13 3 5 14h6l-1 7 8-11h-6l1-7Z" />,
  balance: <><path d="M12 4v16M7 20h10M5 8h14" /><path d="M5 8l-2.5 5a2.5 2.5 0 0 0 5 0L5 8ZM19 8l-2.5 5a2.5 2.5 0 0 0 5 0L19 8Z" /></>,
  walk1: <><circle cx="12" cy="5" r="2" /><path d="M10 20l1.5-6 1.5 2v4M10.5 10l1.5-1 2 2 2 1M11.5 14l-.5-4" /></>,
  walk2: <><circle cx="13" cy="4.5" r="2" /><path d="M9 21l2.5-6.5L14 17v4M10 9.5l3-1.5 2.5 3 2.5 1M11.5 14.5 12.5 8M10 9.5 7.5 13" /></>,
  walk3: <><circle cx="14" cy="4.5" r="2" /><path d="M8 21l3-6.5 3 2.5 1 4M9.5 9l4-1.5 2.5 3.5 3 1M11 14.5 13.5 7.5M9.5 9 6 12.5M3 21h4" /></>,
  umbrella: <><path d="M3 12a9 9 0 0 1 18 0H3Z" /><path d="M12 12v6a2 2 0 0 0 4 0" /><path d="M12 3v0" /></>,
  cloud: <><path d="M7 17h10a4 4 0 0 0 .5-7.97A6 6 0 0 0 6 10a3.5 3.5 0 0 0 1 7Z" /><path d="M9 20l-.5 1.5M13 20l-.5 1.5" /></>,
  access: <><circle cx="11" cy="4.5" r="1.8" /><path d="M11 7v6h5l2 5M11 10h4" /><path d="M8.5 11.5a5 5 0 1 0 6.5 6.5" /></>,
  train: <><rect x="6" y="3.5" width="12" height="13" rx="3" /><path d="M9 16.5 7.5 20M15 16.5l1.5 3.5M9 8.5h6M9 13h.01M15 13h.01" /></>,
  bus: <><rect x="5" y="3.5" width="14" height="14" rx="2.5" /><path d="M5 11h14M8 17.5V20M16 17.5V20M8.5 14.5h.01M15.5 14.5h.01M9 7h6" /></>,
  swap: <><path d="M4 8h13l-3-3M20 16H7l3 3" /></>,
  direct: <><circle cx="5" cy="12" r="2" /><circle cx="19" cy="12" r="2" /><path d="M7 12h10" /></>,
  car: <><path d="M4.5 16.5h15V12l-2-4.5h-11l-2 4.5v4.5Z" /><circle cx="8" cy="16.5" r="1.6" /><circle cx="16" cy="16.5" r="1.6" /><path d="M4.5 12h15" /></>,
};

function Icon({ name }) {
  return (
    <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {ICONS[name]}
    </svg>
  );
}

const FOCUSABLE = "button:not([disabled]), [href], input, select, textarea";

export default function Preferences({ initial, onSave, onCancel, returnFocusTo }) {
  const [draft, setDraft] = useState(initial || DEFAULT_PREFS);
  const [step, setStep] = useState(0);
  const [dir, setDir] = useState(1);
  const root = useRef(null);
  const title = useRef(null);
  const editing = !!initial;
  const q = STEPS[step];
  const last = step === STEPS.length - 1;
  const noTransportWarning = !draft.train && !draft.bus && !draft.ehail;

  useEffect(() => {
    const back = returnFocusTo?.current;
    return () => {
      back?.focus();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Each new step starts with focus on its question, so screen readers read it.
  useEffect(() => {
    title.current?.focus();
  }, [step]);

  function go(n) {
    setDir(n > step ? 1 : -1);
    setStep(Math.max(0, Math.min(STEPS.length - 1, n)));
  }

  function pick(value) {
    setDraft((d) => ({ ...d, [q.key]: value }));
  }

  function toggle(key) {
    setDraft((d) => ({ ...d, [key]: !d[key] }));
  }

  function onKeyDown(e) {
    if (e.key === "Escape" && onCancel) {
      e.preventDefault();
      onCancel();
      return;
    }
    if (e.key !== "Tab") return;
    const items = [...root.current.querySelectorAll(FOCUSABLE)];
    const first = items[0];
    const lastEl = items[items.length - 1];
    const active = document.activeElement;
    if (e.shiftKey && (active === first || active === title.current)) {
      e.preventDefault();
      lastEl.focus();
    } else if (!e.shiftKey && active === lastEl) {
      e.preventDefault();
      first.focus();
    }
  }

  const selected = (c) => (q.multi ? !!draft[c.value] : draft[q.key] === c.value);

  return (
    <div className="prefs-backdrop">
      <div ref={root} className="prefs wiz" role="dialog" aria-modal="true" aria-labelledby="prefs-title" onKeyDown={onKeyDown}>
        <div className="wiz-top">
          <button
            type="button"
            className="wiz-icon-btn"
            aria-label="Previous question"
            disabled={step === 0}
            onClick={() => go(step - 1)}
          >
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M15 18l-6-6 6-6" /></svg>
          </button>
          <div className="wiz-progress" role="progressbar" aria-label="Question" aria-valuemin={1} aria-valuemax={STEPS.length} aria-valuenow={step + 1} aria-valuetext={`Question ${step + 1} of ${STEPS.length}`}>
            {STEPS.map((s, i) => (
              <span key={s.key} className={`wiz-progress-seg${i <= step ? " is-done" : ""}`} />
            ))}
          </div>
          {onCancel ? (
            <button type="button" className="wiz-icon-btn" aria-label="Close without saving" onClick={onCancel}>
              <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
            </button>
          ) : (
            <button type="button" className="wiz-skip" onClick={() => onSave(draft)}>
              Skip
            </button>
          )}
        </div>

        <div className="wiz-body" key={step} data-dir={dir}>
          <p className="wiz-kicker">
            <span>{step + 1} of {STEPS.length}</span>{" · "}{q.kicker}
          </p>
          <h2 id="prefs-title" className="wiz-title" tabIndex={-1} ref={title}>
            {q.title}
          </h2>
          {q.note && <p className="wiz-note">{q.note}</p>}

          <div className="wiz-choices" role="group" aria-labelledby="prefs-title">
            {q.choices.map((c) => {
              const on = selected(c);
              return (
                <button
                  type="button"
                  key={String(c.value)}
                  className={`wiz-choice${on ? " is-on" : ""}`}
                  aria-pressed={on}
                  onClick={() => (q.multi ? toggle(c.value) : pick(c.value))}
                >
                  <span className="wiz-choice-icon"><Icon name={c.icon} /></span>
                  <span className="wiz-choice-text">
                    <span className="wiz-choice-label">{c.label}</span>
                    <span className="wiz-choice-sub">{c.sub}</span>
                  </span>
                  <span className={`wiz-choice-mark${q.multi ? " is-box" : ""}`} aria-hidden="true">
                    {on && (
                      <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12l5 5L19 7" /></svg>
                    )}
                  </span>
                </button>
              );
            })}
          </div>
          {q.multi && noTransportWarning && (
            <p className="wiz-warn" role="status">Only walking: long trips may have no route.</p>
          )}
        </div>

        <div className="wiz-footer">
          {last ? (
            <button type="button" className="btn-primary" onClick={() => onSave(draft)}>
              {editing ? "Save preferences" : "Start planning"}
            </button>
          ) : (
            <>
              <button type="button" className="btn-primary" onClick={() => go(step + 1)}>
                Next
              </button>
              {editing && (
                <button type="button" className="btn-ghost" onClick={() => onSave(draft)}>
                  Save and close
                </button>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
