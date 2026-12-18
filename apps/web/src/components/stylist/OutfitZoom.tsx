"use client";

// The outfit, larger: a fitting-room view that opens from the card. The look
// stands on a tall mannequin (click it for a closer look, then move around);
// beside it, each garment at full size. Pointing at a garment fades the rest
// of the outfit back so you can see where it sits.

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion, MotionConfig } from "framer-motion";
import { Item } from "@/lib/api";
import { Outfit, SLOT_LABEL } from "@/lib/stylist";
import { ItemThumb } from "../ItemImage";
import { ArrowLeft, ArrowRight, Close } from "../Icons";
import { Mannequin, outerWord } from "./Mannequin";

const CLOSER = 2.1;
const EASE = [0.2, 0.8, 0.2, 1] as const;

export function OutfitZoom({ outfit, items, start = 0, coatOn, onCoat, onClose }: {
  outfit: Outfit;
  items: Record<string, Item>;
  start?: number;
  coatOn: boolean;
  onCoat: (on: boolean) => void;
  onClose: () => void;
}) {
  const pieces = outfit.slots;
  const [sel, setSel] = useState(Math.min(Math.max(start, 0), pieces.length - 1));
  const [hot, setHot] = useState<number | null>(null);  // the garment being pointed at
  const [closer, setCloser] = useState<{ x: number; y: number } | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  const closeBtn = useRef<HTMLButtonElement>(null);
  const piece = pieces[sel];
  const item = piece ? items[piece.item_id] : undefined;
  const word = outerWord(pieces);
  const title = outfit.name ?? outfit.look_name ?? "Your outfit";
  const step = useCallback((d: number) => setSel((i) => (i + d + pieces.length) % pieces.length), [pieces.length]);

  // Page underneath stays put; focus comes in, and goes back where it was.
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeBtn.current?.focus();
    return () => { document.body.style.overflow = overflow; before?.focus?.(); };
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); if (closer) setCloser(null); else onClose(); return; }
      const typing = (e.target as HTMLElement)?.closest?.("input, textarea");
      if (!typing && e.key === "ArrowRight") { e.preventDefault(); step(1); }
      if (!typing && e.key === "ArrowLeft") { e.preventDefault(); step(-1); }
      if (e.key === "Tab" && panel.current) {
        const all = panel.current.querySelectorAll<HTMLElement>("a[href], button:not([disabled])");
        if (!all.length) return;
        const first = all[0], last = all[all.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [closer, onClose, step]);

  const at = (e: React.PointerEvent<HTMLElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return {
      x: Math.min(100, Math.max(0, ((e.clientX - r.left) / r.width) * 100)),
      y: Math.min(100, Math.max(0, ((e.clientY - r.top) / r.height) * 100)),
    };
  };

  const view = (
    <MotionConfig reducedMotion="user">
      <motion.div className="oz-backdrop" onClick={onClose}
        initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }}>
        <motion.div ref={panel} className="oz" role="dialog" aria-modal="true" aria-labelledby="oz-title"
          onClick={(e) => e.stopPropagation()}
          initial={{ opacity: 0, y: 18, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={{ opacity: 0, y: 12, scale: 0.98 }} transition={{ duration: 0.32, ease: EASE }}>

          <div className="oz-stage">
            <button type="button" className={`oz-lens${closer ? " closer" : ""}`}
              aria-label={closer ? "Step back to the whole outfit" : "Take a closer look"}
              onClick={(e) => {
                if (closer) { setCloser(null); return; }
                // From the keyboard there's no pointer: look closer at the middle.
                setCloser(e.detail === 0 ? { x: 50, y: 40 } : at(e as unknown as React.PointerEvent<HTMLElement>));
              }}
              onPointerMove={(e) => { if (closer) setCloser(at(e)); }}>
              <div className="oz-zoomer"
                style={{ transform: closer ? `scale(${CLOSER})` : "none", transformOrigin: closer ? `${closer.x}% ${closer.y}%` : "50% 50%" }}>
                <Mannequin slots={pieces} items={items} label={title} large coatOn={coatOn} onCoat={onCoat}
                  focus={hot !== null ? pieces[hot]?.item_id : null} bare />
              </div>
            </button>
            <div className="oz-stage-foot">
              <span className="oz-hint" aria-live="polite">
                {closer ? "Move to look around. Click to step back." : "Click the figure for a closer look."}
              </span>
              {word && (
                <button type="button" className="mq-toggle" onClick={() => onCoat(!coatOn)}>
                  {coatOn ? `Take the ${word} off` : `Put the ${word} on`}
                </button>
              )}
            </div>
          </div>

          <div className="oz-side" onMouseLeave={() => setHot(null)} onBlur={() => setHot(null)}>
            <header className="oz-head">
              <div>
                <h2 id="oz-title">{title}</h2>
                <p>{pieces.length} {pieces.length === 1 ? "piece" : "pieces"} from your wardrobe</p>
              </div>
              <button ref={closeBtn} type="button" className="oz-close" onClick={onClose} aria-label="Close the larger view">
                <Close size={16} />
              </button>
            </header>

            {piece && (
              <div className="oz-viewer" onMouseEnter={() => setHot(sel)}>
                <div className="oz-pic">
                  <AnimatePresence mode="popLayout" initial={false}>
                    <motion.div key={piece.item_id} className="oz-pic-in"
                      initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 1.02 }}
                      transition={{ duration: 0.24, ease: EASE }}>
                      {piece.missing || !item ? <span className="oc-missing">?</span> : <ItemThumb item={item} />}
                    </motion.div>
                  </AnimatePresence>
                  {pieces.length > 1 && (
                    <>
                      <button type="button" className="oz-step prev" onClick={() => { step(-1); setHot(null); }} aria-label="Previous garment"><ArrowLeft size={16} /></button>
                      <button type="button" className="oz-step next" onClick={() => { step(1); setHot(null); }} aria-label="Next garment"><ArrowRight size={16} /></button>
                    </>
                  )}
                </div>
                <div className="oz-meta">
                  <small>{SLOT_LABEL[piece.slot]}<span>{sel + 1} of {pieces.length}</span></small>
                  <b>{piece.title}{piece.missing && <em> (removed)</em>}</b>
                  {!piece.missing && <Link href={`/wardrobe/${piece.item_id}`} className="oz-link">Open in your wardrobe</Link>}
                </div>
              </div>
            )}

            <ul className="oz-strip" aria-label="Garments in this outfit">
              {pieces.map((s, i) => (
                <li key={s.item_id}>
                  <button type="button" className={`oz-thumb${i === sel ? " on" : ""}`} aria-pressed={i === sel}
                    aria-label={`${SLOT_LABEL[s.slot]}: ${s.title}`}
                    onClick={() => { setSel(i); setHot(i); }}
                    onMouseEnter={() => setHot(i)}
                    onFocus={() => setHot(i)}>
                    {s.missing || !items[s.item_id] ? <span className="oc-missing">?</span> : <ItemThumb item={items[s.item_id]} />}
                  </button>
                </li>
              ))}
            </ul>

            {outfit.explanation && <p className="oz-why"><b>Why it works</b>{outfit.explanation}</p>}
          </div>
        </motion.div>
      </motion.div>
    </MotionConfig>
  );
  return createPortal(view, document.body);
}
