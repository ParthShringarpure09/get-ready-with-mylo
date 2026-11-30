"use client";

// The two small pop-ups behind the Wardrobe page's Add photo and Add basics
// buttons. Add photo hands the files to Mylo and closes straight away:
// processing carries on in the background and Mylo reports in the chat.

import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, Basic } from "@/lib/api";
import { addPicks, Fit, FITS, pickKey, saveFit, savedFit, shownFor, STARTER } from "@/lib/basics";
import { notifyWardrobeChanged } from "@/lib/events";
import { GarmentArt } from "./GarmentArt";
import { Camera, Check, Close } from "./Icons";
import { useMylo } from "./MyloHub";
import { useSession } from "./Session";
import { useToast } from "./Toast";

const MAX = 10;

/** Light colours get a dark tick, so it shows on white and cream. */
const isLight = (hex: string) => {
  const n = parseInt(hex.replace("#", ""), 16);
  return (0.2126 * ((n >> 16) & 255) + 0.7152 * ((n >> 8) & 255) + 0.0722 * (n & 255)) / 255 > 0.72;
};

function Dialog({ title, sub, onClose, children, footer, wide }: {
  title: string; sub?: string; onClose: () => void; children: React.ReactNode; footer: React.ReactNode; wide?: boolean;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="dialog" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <section className={wide ? "dialog-box wide" : "dialog-box"} role="dialog" aria-modal="true" aria-label={title}>
        <header className="dialog-head">
          <div><h2>{title}</h2>{sub && <p>{sub}</p>}</div>
          <button className="my-close" onClick={onClose} aria-label="Close"><Close size={18} /></button>
        </header>
        <div className="dialog-body">{children}</div>
        <footer className="dialog-foot">{footer}</footer>
      </section>
    </div>
  );
}

/* ---------- Add photos ---------- */

function AddPhotoDialog({ onClose }: { onClose: () => void }) {
  const { me } = useSession();
  const { uploadPhotos } = useMylo();
  const consented = me?.profile?.settings?.ai_processing_consent === true;
  const [files, setFiles] = useState<File[]>([]);
  const [agree, setAgree] = useState(false);
  const [over, setOver] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const previews = useMemo(() => files.map((f) => (/heic|heif/i.test(f.type) ? null : URL.createObjectURL(f))), [files]);
  useEffect(() => () => previews.forEach((u) => u && URL.revokeObjectURL(u)), [previews]);

  const add = (list: FileList | File[] | null) => {
    const images = [...(list ?? [])].filter((f) => f.type.startsWith("image/") || /\.(heic|heif)$/i.test(f.name));
    const next = [...files, ...images].slice(0, MAX);
    setNote(files.length + images.length > MAX ? `Up to ${MAX} photos at a time.` : null);
    setFiles(next);
  };

  const submit = () => {
    uploadPhotos(files); // Mylo takes it from here, in the background
    onClose();
  };

  return (
    <Dialog
      title="Add photos"
      sub="Hangers, laid flat or worn. Mylo finds each garment."
      onClose={onClose}
      footer={
        <>
          <small className="muted">You can close this: Mylo keeps going and shows you the results.</small>
          <span className="spacer" />
          <button className="secondary" onClick={onClose}>Cancel</button>
          <button onClick={submit} disabled={!files.length || (!consented && !agree)}>
            {files.length > 1 ? `Add ${files.length} photos` : "Add photo"}
          </button>
        </>
      }
    >
      <div
        className={over ? "drop over" : "drop"} role="button" tabIndex={0} aria-label="Choose photos"
        onClick={() => input.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files); }}
      >
        <span className="drop-ico"><Camera size={22} /></span>
        <strong>Choose photos or drop them here</strong>
        <span className="muted small">JPEG, PNG, WebP or HEIC · up to {MAX} at a time</span>
        <input ref={input} type="file" hidden multiple aria-label="Photos"
               accept="image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif"
               onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
      </div>
      {note && <p className="muted small">{note}</p>}
      {files.length > 0 && (
        <div className="dialog-thumbs">
          {files.map((f, i) => (
            <span key={`${f.name}-${i}`} className="dialog-thumb" title={f.name}>
              {previews[i] ? <img src={previews[i]!} alt={f.name} /> : <Camera size={18} />}
              <button onClick={() => setFiles(files.filter((_, j) => j !== i))} aria-label={`Remove ${f.name}`}><Close size={12} /></button>
            </span>
          ))}
        </div>
      )}
      {!consented && (
        <label className="check" style={{ marginTop: 14 }}>
          <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
          <span className="small">
            I agree that Mylo sends my photos securely to its image service to identify the garments.
            Location data is removed first.
          </span>
        </label>
      )}
    </Dialog>
  );
}

/* ---------- Add basics ---------- */

function AddBasicsDialog({ onClose }: { onClose: () => void }) {
  const { me } = useSession();
  const toast = useToast();
  const [basics, setBasics] = useState<Basic[] | null>(null);
  const [fit, setFit] = useState<Fit>(() => savedFit(me));
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { api<Basic[]>("/wardrobe/basics").then(setBasics).catch(() => setError("Couldn't load the basics.")); }, []);
  const shown = useMemo(() => shownFor(fit, basics ?? []), [basics, fit]);
  const owned = useMemo(() => new Set((basics ?? []).flatMap((b) => b.colours.filter((c) => c.owned).map((c) => pickKey(b.key, c.key)))), [basics]);
  const toggle = (k: string) => setPicked((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const chooseFit = (f: Fit) => { setFit(f); saveFit(me, f); };

  async function add() {
    setBusy(true);
    setError(null);
    try {
      const out = await addPicks(picked); // the saved items, as stored
      const n = out.added.length;
      toast(n ? `Added ${n} ${n === 1 ? "basic" : "basics"} to your wardrobe.` : "Those are already in your wardrobe.");
      notifyWardrobeChanged();
      onClose();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't add those. Try again.");
      setBusy(false);
    }
  }

  return (
    <Dialog
      title="Add basics"
      sub="Tick the everyday pieces you own. No photos needed."
      onClose={onClose}
      wide
      footer={
        <>
          <button className="link-button" onClick={() => setPicked(new Set(STARTER[fit].filter((k) => !owned.has(k))))}>
            Pick a starter set
          </button>
          <span className="spacer" />
          {error && <span className="bad small">{error}</span>}
          <button className="secondary" onClick={onClose}>Cancel</button>
          <button onClick={add} disabled={busy || picked.size === 0}>
            {busy ? "Adding…" : picked.size ? `Add ${picked.size}` : "Add"}
          </button>
        </>
      }
    >
      <div className="fit-switch" role="radiogroup" aria-label="Show basics for" style={{ marginTop: 0 }}>
        {FITS.map((f) => (
          <button key={f.key} role="radio" aria-checked={fit === f.key} onClick={() => chooseFit(f.key)}>{f.label}</button>
        ))}
      </div>
      {!basics && !error && <p className="muted">Loading…</p>}
      <div className="basic-list">
        {shown.map((b) => {
          const chosen = b.colours.filter((c) => picked.has(pickKey(b.key, c.key)));
          const art = chosen[chosen.length - 1] ?? b.colours.find((c) => !c.owned) ?? b.colours[0];
          return (
            <div key={b.key} className={chosen.length ? "basic-line on" : "basic-line"} role="group" aria-label={`${b.name} colours`}>
              <span className="basic-line-art"><GarmentArt kind={b.kind} hex={art.hex} /></span>
              <b>{b.name}</b>
              <span className="basic-dots">
                {b.colours.map((c) => {
                  const on = picked.has(pickKey(b.key, c.key));
                  return (
                    <button key={c.key} style={{ background: c.hex }} aria-pressed={on} disabled={c.owned}
                            className={[c.owned && "owned", isLight(c.hex) && "light"].filter(Boolean).join(" ") || undefined}
                            onClick={() => toggle(pickKey(b.key, c.key))}
                            aria-label={c.owned ? `${c.name}, already in your wardrobe` : c.name}
                            title={c.owned ? `${c.title}: already in your wardrobe` : c.title}>
                      {(on || c.owned) && <Check size={12} strokeWidth={2.6} />}
                    </button>
                  );
                })}
              </span>
            </div>
          );
        })}
      </div>
    </Dialog>
  );
}

export function WardrobeDialogs() {
  const { dialog, setDialog } = useMylo();
  const close = () => setDialog(null);
  if (dialog === "photo") return <AddPhotoDialog onClose={close} />;
  if (dialog === "basics") return <AddBasicsDialog onClose={close} />;
  return null;
}
