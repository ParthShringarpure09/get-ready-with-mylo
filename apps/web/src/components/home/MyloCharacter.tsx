"use client";

// Mylo on the homepage. The artwork is four transparent layers on one canvas
// (body, head, head with eyes closed, waving hand), so each part can move
// around its own joint: the hand at the wrist, the head at the neck.
//
// He rises in and waves hello, then idles: breathing, small head movements,
// a blink every few seconds. While you look at a card or button he tilts his
// head and thinks; after a moment he settles back to idle.

import { useEffect, useRef, useState } from "react";
import { Mood, onMood } from "./mood";

const WAVE_MS = 2600;
const THINK_MS = 2200;

export function MyloCharacter() {
  const [mood, setMoodState] = useState<Mood>("wave");
  const [blink, setBlink] = useState(false);
  const back = useRef<ReturnType<typeof setTimeout>>(undefined);

  // Wave hello on arrival, then settle.
  useEffect(() => {
    back.current = setTimeout(() => setMoodState("idle"), WAVE_MS + 500);
    return () => clearTimeout(back.current);
  }, []);

  // Other parts of the page can ask him to think or wave again.
  useEffect(() => onMood((m) => {
    clearTimeout(back.current);
    setMoodState(m);
    if (m !== "idle") back.current = setTimeout(() => setMoodState("idle"), m === "wave" ? WAVE_MS : THINK_MS);
  }), []);

  // Blink at natural, irregular intervals (sometimes twice).
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let t: ReturnType<typeof setTimeout>;
    const close = (then: () => void) => { setBlink(true); t = setTimeout(() => { setBlink(false); then(); }, 140); };
    const next = () => {
      t = setTimeout(() => close(() => {
        if (Math.random() < 0.25) t = setTimeout(() => close(next), 180);
        else next();
      }), 2400 + Math.random() * 3600);
    };
    next();
    return () => clearTimeout(t);
  }, []);

  const wave = () => {
    if (mood === "wave") return;
    clearTimeout(back.current);
    setMoodState("wave");
    back.current = setTimeout(() => setMoodState("idle"), WAVE_MS);
  };

  return (
    <div className={`mc mc-${mood}`} onMouseEnter={wave} onClick={wave} aria-hidden="true">
      <div className="mc-rise">
        <div className="mc-breathe">
          <img className="mc-layer" src="/home/mylo-body.webp" alt="" draggable={false} />
          <div className="mc-head">
            <img className="mc-layer" src="/home/mylo-head.webp" alt="" draggable={false} />
            <img className="mc-layer mc-blink" src="/home/mylo-head-blink.webp" alt="" draggable={false}
                 style={{ opacity: blink ? 1 : 0 }} />
          </div>
          <div className="mc-hand">
            <img className="mc-layer" src="/home/mylo-hand.webp" alt="" draggable={false} />
          </div>
        </div>
      </div>
      <svg className="mc-dashes" viewBox="0 0 24 44" aria-hidden="true">
        <path d="M10 6 L1 13 M13 22 L2 24 M11 38 L2 35" />
      </svg>
      <span className="mc-bubble"><i /><i /><i /></span>
    </div>
  );
}
