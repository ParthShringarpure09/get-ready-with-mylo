"use client";

// Mylo on the Stylist page. Shows the pose for the current state; each state
// is held for at least MIN_HOLD_MS so quick steps don't flicker, and queued
// states play in order (so "searching" never shows after the result).

import { useEffect, useRef, useState } from "react";
import { MascotState, MIN_HOLD_MS, POSES } from "@/lib/mascot";

const LAYERS = ["/home/mylo-body.webp", "/home/mylo-head.webp", "/home/mylo-head-blink.webp", "/home/mylo-hand.webp"];

/** Hold each state for at least MIN_HOLD_MS so fast steps don't flicker,
 *  then jump straight to the latest one: states that were overtaken while
 *  holding are dropped, so a step that has finished is never shown late. */
export function useHeldState(target: MascotState): MascotState {
  const [shown, setShown] = useState<MascotState>(target);
  const since = useRef(Date.now());
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => {
    clearTimeout(timer.current);
    const apply = () => {
      setShown((cur) => {
        if (cur !== target) since.current = Date.now();
        return target;
      });
    };
    const wait = MIN_HOLD_MS - (Date.now() - since.current);
    if (wait > 0) timer.current = setTimeout(apply, wait);
    else apply();
    return () => clearTimeout(timer.current);
  }, [target]);
  return shown;
}

function Prop({ kind }: { kind: NonNullable<(typeof POSES)[MascotState]["prop"]> }) {
  const common = { fill: "none", stroke: "currentColor", strokeWidth: 1.6, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  switch (kind) {
    case "phone":
      return <svg viewBox="0 0 24 24" {...common}><rect x="7" y="2.5" width="10" height="19" rx="2.5" /><path d="M10.5 5h3M12 18.5h.01" /><path d="M9.5 10.5l2 2 3-4" /></svg>;
    case "notepad":
      return <svg viewBox="0 0 24 24" {...common}><rect x="5" y="3.5" width="14" height="17" rx="2" /><path d="M8 8h8M8 11.5h8M8 15h5" /><path d="M16.5 13.5l3.5-3.5 1.5 1.5-3.5 3.5h-1.5z" /></svg>;
    case "hanger":
      return <svg viewBox="0 0 24 24" {...common}><path d="M12 7a2 2 0 1 1 2-2" /><path d="M12 7v1.5L3.5 15a1.2 1.2 0 0 0 .8 2.1h15.4a1.2 1.2 0 0 0 .8-2.1L12 8.5" /></svg>;
    case "bulb":
      return <svg viewBox="0 0 24 24" {...common}><path d="M9 18h6M10 21h4" /><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z" /></svg>;
    case "pin":
      return <svg viewBox="0 0 24 24" {...common}><circle cx="9" cy="8" r="3" /><path d="M11 10l9 9" /><path d="M4 20c3-1 5-3 6-6" /></svg>;
    case "sparkles":
      return <svg viewBox="0 0 24 24" {...common}><path d="M12 3l1.6 4.4L18 9l-4.4 1.6L12 15l-1.6-4.4L6 9l4.4-1.6z" /><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z" /></svg>;
    case "thumbs":
      return <svg viewBox="0 0 24 24" {...common}><path d="M7 11v9H4v-9z" /><path d="M7 11l4-7c1.5 0 2.5 1 2 3l-1 3h6a2 2 0 0 1 2 2.3l-1.2 6A2 2 0 0 1 16.8 20H7" /></svg>;
    case "sweat":
      return <svg viewBox="0 0 24 24" {...common}><path d="M12 3s5 6 5 10a5 5 0 0 1-10 0c0-4 5-10 5-10z" /></svg>;
  }
}

export function MascotStage({ state, lines = {}, compact = false }: {
  state: MascotState; lines?: Partial<Record<MascotState, string | null>>; compact?: boolean;
}) {
  const shown = useHeldState(state);
  const pose = POSES[shown];
  const [blink, setBlink] = useState(false);

  // Preload every layer and any final pose images.
  useEffect(() => {
    [...LAYERS, ...Object.values(POSES).map((p) => p.image).filter(Boolean)].forEach((src) => {
      const img = new Image();
      img.src = src as string;
    });
  }, []);

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let t: ReturnType<typeof setTimeout>;
    const next = () => { t = setTimeout(() => { setBlink(true); t = setTimeout(() => { setBlink(false); next(); }, 140); }, 2500 + Math.random() * 3500); };
    next();
    return () => clearTimeout(t);
  }, []);

  return (
    <div className={`ms ms-${shown}${compact ? " ms-compact" : ""}`} role="img" aria-label={pose.gesture}>
      <div className="ms-figure" key={pose.image ? shown : "layers"}>
        {pose.image ? (
          <img className="ms-pose" src={pose.image} alt="" />
        ) : (
          <div className="ms-layers">
            <img src={LAYERS[0]} alt="" draggable={false} />
            <div className="ms-head">
              <img src={LAYERS[1]} alt="" draggable={false} />
              <img src={LAYERS[2]} alt="" draggable={false} style={{ opacity: blink ? 1 : 0 }} />
            </div>
            <div className="ms-hand"><img src={LAYERS[3]} alt="" draggable={false} /></div>
          </div>
        )}
        {pose.prop && <span className={`ms-prop ms-prop-${pose.prop}`} key={shown}><Prop kind={pose.prop} /></span>}
        {shown === "reveal" && <span className="ms-sparkle" aria-hidden="true"><i /><i /><i /><i /></span>}
      </div>
      {!compact && (
        <p className="ms-line" aria-live="polite">{shown === "idle" || shown === "listening" ? "\u00a0" : (lines[shown] || pose.line)}</p>
      )}
    </div>
  );
}
