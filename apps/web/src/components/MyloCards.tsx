"use client";

// The cards Mylo shows inside the conversation. Each one finishes its job in
// place and then offers the next step, so people rarely need another page.

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { API, api, ApiError, Basic, Capture, Item, Job, json } from "@/lib/api";
import { addPicks, Fit, FITS, KIND_BY_CATEGORY, pickKey, saveFit, savedFit, STARTER } from "@/lib/basics";
import { GarmentArt } from "./GarmentArt";
import { Camera, Check, Close, Receipt, Review, Tee } from "./Icons";
import { Card, Msg, Reading, useMylo } from "./MyloHub";
import { useSession } from "./Session";

/* ---------- shared bits ---------- */

type Step = "photo" | "receipt" | "basics" | "review" | "wardrobe";

export function NextSteps({ steps }: { steps: Step[] }) {
  const { pickPhoto, pickReceipt, showBasics, showReview, setOpen } = useMylo();
  const label: Record<Step, [string, React.ReactNode]> = {
    photo: ["Add a photo", <Camera key="i" size={14} />],
    receipt: ["Add a receipt", <Receipt key="i" size={14} />],
    basics: ["Basic wardrobe", <Tee key="i" size={14} />],
    review: ["Review", <Review key="i" size={14} />],
    wardrobe: ["Open wardrobe", null],
  };
  const run: Record<Step, () => void> = {
    photo: pickPhoto, receipt: pickReceipt, basics: showBasics, review: showReview, wardrobe: () => {},
  };
  return (
    <div className="my-next">
      {steps.map((s) => s === "wardrobe" ? (
        <Link key={s} href="/wardrobe" className="my-chip" onClick={() => setOpen(false)}>{label[s][0]}</Link>
      ) : (
        <button key={s} className="my-chip" onClick={run[s]}>{label[s][1]}{label[s][0]}</button>
      ))}
    </div>
  );
}

function Thinking({ text }: { text: string }) {
  return <div className="my-thinking" role="status"><span>{text}</span></div>;
}

const money = (n: number | null, cur: string | null) => {
  if (n == null) return null;
  try { return new Intl.NumberFormat(undefined, { style: "currency", currency: cur ?? "GBP" }).format(n); }
  catch { return `${n.toFixed(2)}${cur ? ` ${cur}` : ""}`; }
};

/* ---------- reviewing garments found in a photo ---------- */

type RowState = "idle" | "busy" | "added" | "discarded";

function CaptureRow({ capture, state, error, act }: {
  capture: Capture; state: RowState; error?: string; act: (kind: "confirm" | "reject") => void;
}) {
  const g = capture.garment;
  return (
    <div className={`my-row static${state === "discarded" ? " gone" : ""}`}>
      <span className="my-thumb photo"><img src={`${API}/captures/${capture.id}/image`} alt="" loading="lazy" /></span>
      <span className="my-row-text">
        <b>{g.name}</b>
        <span>{g.category}{capture.needs_better_photo ? " · mostly hidden" : ""}</span>
        {error && <span className="bad">{error}</span>}
      </span>
      {state === "added" ? <span className="pill ok"><Check size={12} />Added</span>
        : state === "discarded" ? <span className="pill grey">Discarded</span>
        : (
          <span className="my-row-actions">
            <button className="my-icon-btn" onClick={() => act("reject")} disabled={state === "busy"}
                    aria-label={`Discard ${g.name}`} title="Discard">
              <Close size={15} />
            </button>
            <button className="my-add" onClick={() => act("confirm")} disabled={state === "busy"} aria-label={`Add ${g.name}`}>
              Add
            </button>
          </span>
        )}
    </div>
  );
}

function CaptureList({ captures, empty }: { captures: Capture[]; empty?: React.ReactNode }) {
  const { refreshPending } = useMylo();
  const [states, setStates] = useState<Record<string, RowState>>(() => Object.fromEntries(captures.map((c) => [
    c.id, c.review_status === "CONFIRMED" ? "added" : c.review_status === "REJECTED" ? "discarded" : "idle",
  ])));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [all, setAll] = useState(false);
  const open = captures.filter((c) => (states[c.id] ?? "idle") === "idle" || states[c.id] === "busy");

  async function act(c: Capture, kind: "confirm" | "reject") {
    setStates((s) => ({ ...s, [c.id]: "busy" }));
    setErrors((e) => ({ ...e, [c.id]: "" }));
    try {
      await api(`/captures/${c.id}/${kind}`, { method: "POST", ...(kind === "confirm" ? { body: json({}) } : {}) });
      setStates((s) => ({ ...s, [c.id]: kind === "confirm" ? "added" : "discarded" }));
    } catch (e) {
      setStates((s) => ({ ...s, [c.id]: "idle" }));
      setErrors((x) => ({ ...x, [c.id]: e instanceof ApiError ? e.message : "Something went wrong." }));
    }
    refreshPending();
  }

  async function addAll() {
    setAll(true);
    for (const c of open) await act(c, "confirm");
    setAll(false);
  }

  if (!captures.length) return <>{empty}</>;
  return (
    <>
      <div className="my-rows">
        {captures.map((c) => (
          <CaptureRow key={c.id} capture={c} state={states[c.id] ?? "idle"} error={errors[c.id]} act={(k) => act(c, k)} />
        ))}
      </div>
      {open.length > 1 && (
        <div className="my-card-actions">
          <button onClick={addAll} disabled={all}>{all ? "Adding…" : `Add all ${open.length}`}</button>
          <Link href="/review" className="link-button small">Edit details</Link>
        </div>
      )}
      {open.length === 0 && <NextSteps steps={["photo", "wardrobe"]} />}
    </>
  );
}

/* ---------- Add photo ---------- */

function PhotoCard({ card }: { card: Extract<Card, { kind: "photo" }> }) {
  const [job, setJob] = useState<Job | null>(null);
  const [captures, setCaptures] = useState<Capture[] | null>(null);

  useEffect(() => {
    if (!card.jobId) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      try {
        const j = await api<Job>(`/jobs/${card.jobId}`);
        if (stop) return;
        setJob(j);
        if (j.status === "COMPLETED") {
          const all = await api<Capture[]>(`/captures?upload_id=${j.upload_id}`);
          if (!stop) setCaptures(all.filter((c) => j.capture_record_ids.includes(c.id)));
        } else if (j.status !== "FAILED") timer = setTimeout(tick, 2000);
      } catch { if (!stop) timer = setTimeout(tick, 5000); }
    };
    tick();
    return () => { stop = true; clearTimeout(timer); };
  }, [card.jobId]);

  if (card.error) return <><p className="bad">{card.error}</p><NextSteps steps={["photo"]} /></>;
  if (!job || (job.status !== "COMPLETED" && job.status !== "FAILED")) {
    const label = !card.jobId ? "Uploading your photo…" : job?.status === "PROCESSING" ? "Looking at each garment…" : "Getting ready to look…";
    return (
      <>
        <Thinking text={label} />
        <p className="my-small">You can keep using Mylo meanwhile. I&apos;ll show what I find right here.</p>
      </>
    );
  }
  if (job.status === "FAILED") {
    return <><p className="bad">I couldn&apos;t analyse that photo{job.last_error ? `: ${job.last_error}` : ""}.</p><NextSteps steps={["photo"]} /></>;
  }
  if (!captures) return <Thinking text="Fetching what I found…" />;
  const n = captures.length;
  return (
    <>
      <p>{n ? `I found ${n} ${n === 1 ? "garment" : "garments"}. Add the ones that are yours.` : "I couldn't spot any garments in that photo."}</p>
      <CaptureList captures={captures} empty={<NextSteps steps={["photo", "basics"]} />} />
    </>
  );
}

/* ---------- Review ---------- */

function ReviewCard() {
  const [captures, setCaptures] = useState<Capture[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<Capture[]>("/captures?review_status=PENDING").then(setCaptures)
      .catch((e) => setError(e instanceof ApiError ? e.message : "Couldn't load garments to review."));
  }, []);
  if (error) return <p className="bad">{error}</p>;
  if (!captures) return <Thinking text="Checking what's waiting…" />;
  return (
    <>
      <p>{captures.length ? `${captures.length} ${captures.length === 1 ? "garment is" : "garments are"} waiting for you.` : "Nothing is waiting for review."}</p>
      <CaptureList captures={captures} empty={<NextSteps steps={["photo", "receipt", "basics"]} />} />
    </>
  );
}

/* ---------- Basic wardrobe ---------- */

function BasicsCard({ msg, card }: { msg: Msg; card: Extract<Card, { kind: "basics" }> }) {
  const { me } = useSession();
  const { patchCard } = useMylo();
  const [basics, setBasics] = useState<Basic[] | null>(null);
  const [fit, setFit] = useState<Fit>(card.fit ?? savedFit(me));
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { api<Basic[]>("/wardrobe/basics").then(setBasics).catch(() => setError("Couldn't load the basics.")); }, []);

  const options = useMemo(() => {
    const byKey = new Map((basics ?? []).map((b) => [b.key, b]));
    return STARTER[fit].flatMap((k) => {
      const [key, colourKey] = k.split(":");
      const b = byKey.get(key);
      const c = b?.colours.find((x) => x.key === colourKey);
      if (!b || !c) return [];
      return [{ key: pickKey(key, colourKey), name: c.title ?? `${c.name} ${b.name}`, kind: b.kind, hex: c.hex, owned: c.owned }];
    });
  }, [basics, fit]);

  // Start with the whole starter set ticked (except what's owned).
  useEffect(() => { setPicked(new Set(options.filter((o) => !o.owned).map((o) => o.key))); }, [options]);

  const choose = (f: Fit) => { setFit(f); saveFit(me, f); patchCard(msg.id, { fit: f }); };
  const toggle = (k: string) => setPicked((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });

  async function add() {
    setBusy(true);
    setError(null);
    try {
      const out = await addPicks(picked);
      patchCard(msg.id, { added: out.added.length });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't add those. Try again.");
    } finally {
      setBusy(false);
    }
  }

  if (card.added != null) {
    return (
      <>
        <p>{card.added ? `Added ${card.added} ${card.added === 1 ? "basic" : "basics"} to your wardrobe.` : "Those are already in your wardrobe."}</p>
        <NextSteps steps={["photo", "receipt", "wardrobe"]} />
      </>
    );
  }
  return (
    <>
      <p>Here&apos;s a starter set. Untick anything you don&apos;t own.</p>
      <div className="fit-switch small" role="radiogroup" aria-label="Show basics for">
        {FITS.map((f) => (
          <button key={f.key} role="radio" aria-checked={fit === f.key} onClick={() => choose(f.key)}>{f.label}</button>
        ))}
      </div>
      {!basics && !error && <Thinking text="Laying out the basics…" />}
      {error && <p className="bad">{error}</p>}
      <div className="my-picks">
        {options.map((o) => (
          <button key={o.key} className="my-pick" aria-pressed={picked.has(o.key)} disabled={o.owned}
                  onClick={() => toggle(o.key)} title={o.owned ? "Already in your wardrobe" : undefined}>
            <span className="my-pick-art"><GarmentArt kind={o.kind} hex={o.hex} /></span>
            <span className="my-pick-name">{o.name.replace(/-/g, "\u2011")}</span>
            <span className="my-pick-tick">{(picked.has(o.key) || o.owned) && <Check size={12} strokeWidth={2.6} />}</span>
          </button>
        ))}
      </div>
      <div className="my-card-actions">
        <button onClick={add} disabled={busy || picked.size === 0}>{busy ? "Adding…" : `Add ${picked.size} to wardrobe`}</button>
        <Link href="/basics" className="link-button small">Choose each piece</Link>
      </div>
    </>
  );
}

/* ---------- Add receipt ---------- */

function ReceiptCard({ msg, card }: { msg: Msg; card: Extract<Card, { kind: "receipt" }> }) {
  const { patchCard } = useMylo();
  const lines = card.reading?.lines ?? [];
  const [picked, setPicked] = useState<Set<number>>(() => new Set(lines.map((_, i) => i)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setPicked(new Set((card.reading?.lines ?? []).map((_, i) => i))); }, [card.reading]);

  if (card.state === "reading") return <Thinking text="Reading your receipt…" />;
  if (card.state === "error") return <><p className="bad">{card.error}</p><NextSteps steps={["receipt", "photo"]} /></>;
  if (card.state === "added") {
    return <><p>Added {card.added} {card.added === 1 ? "garment" : "garments"} from your receipt.</p><NextSteps steps={["receipt", "photo", "wardrobe"]} /></>;
  }
  const r = card.reading as Reading;
  if (!lines.length) return <><p>I couldn&apos;t find any clothes on that receipt.</p><NextSteps steps={["receipt", "photo"]} /></>;

  async function add() {
    setBusy(true);
    setError(null);
    try {
      const chosen = lines.filter((_, i) => picked.has(i)).map(({ name, category_id, colour_name, colour_hex, size, price, currency }) =>
        ({ name, category_id, colour_name, colour_hex, size, price, currency }));
      const out = await api<{ added: Item[] }>("/receipts/add", {
        method: "POST", body: json({ store: r.store, purchase_date: r.purchase_date, lines: chosen }),
      });
      patchCard(msg.id, { state: "added", added: out.added.length });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't add those. Try again.");
      setBusy(false);
    }
  }

  const when = r.purchase_date ? new Date(r.purchase_date).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : null;
  return (
    <>
      <p>
        {r.store ? <>From <b>{r.store}</b>{when ? `, ${when}` : ""}: </> : null}
        I found {lines.length} {lines.length === 1 ? "item" : "items"}. Untick anything that isn&apos;t clothing you kept.
      </p>
      <div className="my-rows">
        {lines.map((l, i) => {
          const kind = KIND_BY_CATEGORY[l.category];
          const on = picked.has(i);
          return (
            <button key={i} className="my-row pickable" aria-pressed={on}
                    onClick={() => setPicked((s) => { const n = new Set(s); if (n.has(i)) n.delete(i); else n.add(i); return n; })}>
              <span className="my-thumb">
                {kind && l.colour_hex ? <GarmentArt kind={kind} hex={l.colour_hex} />
                  : <span className="swatch" style={{ background: l.colour_hex ?? "#e5e5ea", width: 22, height: 22 }} />}
              </span>
              <span className="my-row-text">
                <b>{l.name}</b>
                <span>{[l.category, l.colour_name, l.size && `size ${l.size}`, money(l.price, l.currency)].filter(Boolean).join(" · ")}</span>
              </span>
              <span className="my-check" aria-hidden="true">{on && <Check size={12} strokeWidth={2.6} />}</span>
            </button>
          );
        })}
      </div>
      {error && <p className="bad">{error}</p>}
      <div className="my-card-actions">
        <button onClick={add} disabled={busy || picked.size === 0}>{busy ? "Adding…" : `Add ${picked.size} to wardrobe`}</button>
        <span className="my-small">The receipt itself isn&apos;t kept.</span>
      </div>
    </>
  );
}

/* ---------- consent ---------- */

function ConsentCard({ msg, card }: { msg: Msg; card: Extract<Card, { kind: "consent" }> }) {
  const { agree } = useMylo();
  const what = card.next === "photo" ? "photo" : "receipt";
  if (card.done) return <p>Thanks. Choose your {what} and I&apos;ll take it from there.</p>;
  return (
    <>
      <p>
        Before I look: {what === "photo" ? "photos" : "receipts"} are sent to OpenAI so I can read them.
        Location data is removed first{what === "receipt" ? ", and the receipt itself isn't kept" : ""}.
      </p>
      <div className="my-card-actions">
        <button onClick={() => agree(card.next, msg.id)}>Agree and choose a {what}</button>
      </div>
    </>
  );
}

export function CardView({ msg }: { msg: Msg }) {
  const card = msg.card!;
  switch (card.kind) {
    case "photo": return <PhotoCard card={card} />;
    case "review": return <ReviewCard />;
    case "basics": return <BasicsCard msg={msg} card={card} />;
    case "receipt": return <ReceiptCard msg={msg} card={card} />;
    case "consent": return <ConsentCard msg={msg} card={card} />;
  }
}
