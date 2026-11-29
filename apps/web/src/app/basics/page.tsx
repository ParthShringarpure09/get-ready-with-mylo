"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { api, ApiError, Basic } from "@/lib/api";
import { addPicks, Fit, FITS, pickKey as pick, saveFit, savedFit, shownFor, STARTER } from "@/lib/basics";
import { GarmentArt } from "@/components/GarmentArt";
import { useSession } from "@/components/Session";
import { useToast } from "@/components/Toast";
import { Check } from "@/components/Icons";

function BasicCard({ basic, picked, toggle }: {
  basic: Basic; picked: Set<string>; toggle: (key: string) => void;
}) {
  const chosen = basic.colours.filter((c) => picked.has(pick(basic.key, c.key)));
  const [hover, setHover] = useState<string | null>(null);
  const shown = basic.colours.find((c) => c.key === hover) ?? chosen[chosen.length - 1]
    ?? basic.colours.find((c) => !c.owned) ?? basic.colours[0];
  const allOwned = basic.colours.every((c) => c.owned);

  return (
    <article className={chosen.length ? "basic on" : "basic"} aria-label={basic.name}>
      <button className="basic-art" onClick={() => !shown.owned && toggle(pick(basic.key, shown.key))}
              disabled={shown.owned} aria-label={`${shown.name} ${basic.name}`} tabIndex={-1}>
        <GarmentArt kind={basic.kind} hex={shown.hex} />
        {chosen.length > 0 && <span className="basic-n">{chosen.length}</span>}
      </button>
      <div className="basic-body">
        <h3>{basic.name.replace(/-/g, "\u2011")}</h3>
        <div className="basic-dots" role="group" aria-label={`${basic.name} colours`}>
          {basic.colours.map((c) => {
            const on = picked.has(pick(basic.key, c.key));
            return (
              <button
                key={c.key}
                className={c.owned ? "owned" : undefined}
                style={{ background: c.hex }}
                aria-pressed={on}
                aria-label={c.owned ? `${c.name}, already in your wardrobe` : c.name}
                title={c.owned ? `${c.name}: already in your wardrobe` : c.name}
                disabled={c.owned}
                onClick={() => toggle(pick(basic.key, c.key))}
                onMouseEnter={() => setHover(c.key)}
                onMouseLeave={() => setHover(null)}
              >
                {(on || c.owned) && <Check size={12} strokeWidth={2.6} />}
              </button>
            );
          })}
        </div>
        <p className="basic-note">
          {allOwned ? "All in your wardrobe"
            : chosen.length ? chosen.map((c) => c.name).join(", ")
            : hover ? basic.colours.find((c) => c.key === hover)?.name
            : `${basic.colours.length} ${basic.colours.length === 1 ? "colour" : "colours"}`}
        </p>
      </div>
    </article>
  );
}

export default function BasicsPage() {
  const [basics, setBasics] = useState<Basic[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { me } = useSession();
  const [fit, setFit] = useState<Fit>(() => savedFit(me));
  const toast = useToast();
  const router = useRouter();

  const chooseFit = (f: Fit) => { setFit(f); saveFit(me, f); };

  useEffect(() => {
    api<Basic[]>("/wardrobe/basics").then(setBasics)
      .catch((e) => setError(e instanceof ApiError ? e.message : "Couldn't load the basics."));
  }, []);

  const groups = useMemo(() => {
    const out = new Map<string, Basic[]>();
    for (const b of shownFor(fit, basics ?? [])) out.set(b.group, [...(out.get(b.group) ?? []), b]);
    return [...out.entries()];
  }, [basics, fit]);

  const owned = useMemo(() => new Set((basics ?? []).flatMap((b) =>
    b.colours.filter((c) => c.owned).map((c) => pick(b.key, c.key)))), [basics]);

  const toggle = (key: string) => setPicked((s) => {
    const next = new Set(s);
    if (next.has(key)) next.delete(key); else next.add(key);
    return next;
  });

  const starter = () => setPicked(new Set(STARTER[fit].filter((k) => !owned.has(k))));

  async function add() {
    setBusy(true);
    setError(null);
    try {
      const out = await addPicks(picked);
      const n = out.added.length;
      toast(n ? `Added ${n} ${n === 1 ? "basic" : "basics"} to your wardrobe.` : "Those are already in your wardrobe.");
      router.push("/wardrobe");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't add those. Try again.");
      setBusy(false);
    }
  }

  const n = picked.size;
  return (
    <div className="col wide">
      <title>Basic wardrobe · Mylo</title>
      <div className="head center">
        <div>
          <h1>Basic wardrobe</h1>
          <p className="sub">
            Tick the everyday pieces you own and pick their colours. They join your wardrobe straight away, no photos needed.
          </p>
          <div className="fit-switch" role="radiogroup" aria-label="Show basics for">
            {FITS.map((f) => (
              <button key={f.key} role="radio" aria-checked={fit === f.key} onClick={() => chooseFit(f.key)}>
                {f.label}
              </button>
            ))}
          </div>
          {basics && (
            <div><button className="secondary" style={{ marginTop: 12 }} onClick={starter}>Pick a starter set</button></div>
          )}
        </div>
      </div>

      {error && <p className="notice error" role="alert">{error}</p>}
      {basics === null && !error && (
        <div className="basics-grid" aria-hidden="true">
          {Array.from({ length: 8 }, (_, i) => <div key={i} className="skeleton" style={{ height: 250 }} />)}
        </div>
      )}

      {groups.map(([group, items]) => (
        <section key={group} className="basics-group">
          <h2>{group}</h2>
          <div className="basics-grid">
            {items.map((b) => <BasicCard key={b.key} basic={b} picked={picked} toggle={toggle} />)}
          </div>
        </section>
      ))}

      {n > 0 && (
        <div className="basics-bar" role="region" aria-label="Selected basics">
          <span><b>{n}</b> {n === 1 ? "piece" : "pieces"} selected</span>
          <span className="spacer" />
          <button className="link-button" onClick={() => setPicked(new Set())} disabled={busy}>Clear</button>
          <button onClick={add} disabled={busy}>{busy ? "Adding…" : `Add ${n} to wardrobe`}</button>
        </div>
      )}
    </div>
  );
}
