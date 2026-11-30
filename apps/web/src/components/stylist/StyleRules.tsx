"use client";

// Your style rules: hard limits Mylo never breaks (heel height, covered
// arms, colours to avoid) and a note about your style.

import { useEffect, useState } from "react";
import { StyleRules as Rules, stylistApi } from "@/lib/stylist";
import { FAMILY_HEX } from "../ItemImage";
import { Close } from "../Icons";

const COLOURS = Object.keys(FAMILY_HEX);

export function StyleRules({ onClose, offer }: { onClose: () => void; offer?: Partial<Rules> }) {
  const [rules, setRules] = useState<Rules | null>(null);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    stylistApi.rules().then((r) => setRules({
      ...r,
      ...(offer?.max_heel_cm != null ? { max_heel_cm: offer.max_heel_cm } : {}),
      ...(offer?.cover_arms ? { cover_arms: true } : {}),
      avoid_colours: Array.from(new Set([...r.avoid_colours, ...(offer?.avoid_colours ?? [])])),
    })).catch(() => setRules(null));
  }, [offer]);

  const save = async () => {
    if (!rules) return;
    setBusy(true);
    try { setRules(await stylistApi.saveRules(rules)); setSaved(true); setTimeout(onClose, 700); }
    finally { setBusy(false); }
  };

  return (
    <div className="dialog" onClick={onClose}>
      <div className="dialog-box sr" role="dialog" aria-label="Your style rules" onClick={(e) => e.stopPropagation()}>
        <div className="dialog-head">
          <div><h2>Your style rules</h2><p className="muted small">Mylo never breaks these.</p></div>
          <button className="my-close" onClick={onClose} aria-label="Close"><Close size={18} /></button>
        </div>
        <div className="dialog-body">
        {!rules ? <p className="muted small">Loading…</p> : (
          <div className="stack">
            <label className="sr-row">
              <span>Highest heel</span>
              <span className="sr-heel">
                <input type="number" min={0} max={20} step={0.5} inputMode="decimal" aria-label="Highest heel in centimetres"
                  value={rules.max_heel_cm ?? ""} placeholder="Any"
                  onChange={(e) => setRules({ ...rules, max_heel_cm: e.target.value === "" ? null : Number(e.target.value) })} />
                <span className="muted">cm</span>
              </span>
            </label>
            <label className="sr-row">
              <span>Keep my arms covered</span>
              <input type="checkbox" checked={rules.cover_arms} onChange={(e) => setRules({ ...rules, cover_arms: e.target.checked })} />
            </label>
            <div>
              <span className="sr-label">Colours I avoid</span>
              <div className="sr-colours">
                {COLOURS.map((c) => {
                  const on = rules.avoid_colours.includes(c);
                  return (
                    <button key={c} type="button" className={on ? "on" : undefined} aria-pressed={on}
                      onClick={() => setRules({ ...rules, avoid_colours: on ? rules.avoid_colours.filter((x) => x !== c) : [...rules.avoid_colours, c] })}>
                      <i style={{ background: FAMILY_HEX[c] }} />{c}
                    </button>
                  );
                })}
              </div>
            </div>
            <label className="sr-notes">
              <span className="sr-label">Anything else about your style</span>
              <textarea rows={2} maxLength={500} value={rules.style_notes ?? ""} placeholder="e.g. I like clean lines and earthy colours"
                onChange={(e) => setRules({ ...rules, style_notes: e.target.value || null })} />
            </label>
            <div className="sr-actions">
              <button onClick={save} disabled={busy}>{saved ? "Saved" : busy ? "Saving…" : "Save rules"}</button>
            </div>
          </div>
        )}
        </div>
      </div>
    </div>
  );
}
