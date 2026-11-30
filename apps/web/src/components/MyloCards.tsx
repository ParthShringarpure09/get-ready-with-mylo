"use client";

// The cards Mylo shows in the conversation. Every status a card shows comes
// from the API (re-read after each action and whenever the wardrobe
// changes), never from what the card remembers: a garment is "Added" only
// while the database says it's in the wardrobe.

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { API, api, ApiError, Capture, garmentName, Item, Job, json } from "@/lib/api";
import { KIND_BY_CATEGORY } from "@/lib/basics";
import { notifyWardrobeChanged, onWardrobeChanged } from "@/lib/events";
import { GarmentArt } from "./GarmentArt";
import { basicArt, itemColour, itemImage } from "./ItemImage";
import { Camera, Check, Close, Receipt, Review } from "./Icons";
import { Card, Msg, Reading, useMylo } from "./MyloHub";

/* ---------- shared bits ---------- */

type Step = "photo" | "receipt" | "review" | "wardrobe";

export function NextSteps({ steps }: { steps: Step[] }) {
  const { pickPhoto, pickReceipt, showReview, setOpen } = useMylo();
  const label: Record<Step, [string, React.ReactNode]> = {
    photo: ["Add photos", <Camera key="i" size={14} />],
    receipt: ["Add a receipt", <Receipt key="i" size={14} />],
    review: ["Review", <Review key="i" size={14} />],
    wardrobe: ["Open wardrobe", null],
  };
  const run: Record<Step, () => void> = { photo: pickPhoto, receipt: pickReceipt, review: showReview, wardrobe: () => {} };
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

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const words = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
const count = (n: number) => words[n] ?? String(n);

/** A garment the conversation mentions, shown from the live database view. */
export function LiveGarment({ id, fallback, onOpen }: { id: string; fallback?: Item; onOpen?: () => void }) {
  const { items, categories } = useMylo();
  const live = items[id];
  const item = live ?? fallback;
  if (live === null) {
    return (
      <div className="my-row static gone">
        <span className="my-thumb" />
        <span className="my-row-text"><b>{fallback?.title ?? "A garment"}</b><span>No longer in your wardrobe</span></span>
        <span className="pill grey">Removed</span>
      </div>
    );
  }
  if (!item) return null;
  const { src } = itemImage(item);
  const art = basicArt(item);
  const [label, tone] = ({
    AVAILABLE: ["Clean", "ok"], IN_LAUNDRY: ["Laundry", "warn"], STORED_AWAY: ["Stored", "grey"], RETIRED: ["Retired", "grey"],
  } as const)[item.availability_status];
  return (
    <Link href={`/wardrobe/${item.id}`} className="my-row" onClick={onOpen}>
      <span className="my-thumb">
        {art ? <GarmentArt kind={art.kind} hex={art.hex} />
          : src ? <img src={src} alt="" loading="lazy" />
          : <span className="swatch" style={{ background: itemColour(item) ?? "#e5e5ea", width: 22, height: 22 }} />}
      </span>
      <span className="my-row-text"><b>{item.title}</b><span>{categories[item.category_id]}</span></span>
      <span className={`pill ${tone}`}>{label}</span>
    </Link>
  );
}

/* ---------- garments found in photos ---------- */

type RowNote = { busy?: boolean; error?: string };

function CaptureRow({ c, note, addedHere, act }: {
  c: Capture; note: RowNote; addedHere: boolean; act: (kind: "confirm" | "reject") => void;
}) {
  const name = garmentName(c.garment);
  let status: React.ReactNode = null;
  if (c.review_status === "CONFIRMED") {
    status = c.in_wardrobe === false
      ? <span className="pill grey">Removed</span>
      : <Link href={`/wardrobe/${c.wardrobe_item_id}`} className="pill ok"><Check size={12} />{addedHere ? "Added" : "In wardrobe"}</Link>;
  } else if (c.review_status === "REJECTED") {
    status = <span className="pill grey">Not added</span>;
  }
  return (
    <div className={`my-row static${c.review_status === "REJECTED" || c.in_wardrobe === false ? " gone" : ""}`} aria-label={name}>
      <span className="my-thumb photo"><img src={`${API}/captures/${c.id}/image`} alt="" loading="lazy" /></span>
      <span className="my-row-text">
        <b>{name}</b>
        <span>{c.garment.category}{c.needs_better_photo ? " · mostly hidden" : ""}</span>
        {c.review_status === "PENDING" && c.duplicate_of && (
          <span className="my-dupe">You may already have this: {c.duplicate_of.title}</span>
        )}
        {c.review_status === "PENDING" && c.previously_removed && !c.duplicate_of && (
          <span className="my-back">You removed this earlier</span>
        )}
        {note.error && <span className="bad">{note.error}</span>}
      </span>
      {status ?? (
        <span className="my-row-actions">
          <button className="my-icon-btn" onClick={() => act("reject")} disabled={note.busy}
                  aria-label={`Not mine: ${name}`} title="Not mine"><Close size={15} /></button>
          <button className="my-add" onClick={() => act("confirm")} disabled={note.busy}
                  aria-label={`${c.previously_removed && !c.duplicate_of ? "Add back" : "Add"} ${name}`}>
            {c.duplicate_of ? "Add anyway" : c.previously_removed ? "Add back" : "Add"}
          </button>
        </span>
      )}
    </div>
  );
}

/** Captures as the API sees them now, re-read after every action and change. */
function useCaptures(load: () => Promise<Capture[]>, ready: boolean, key: string) {
  const [captures, setCaptures] = useState<Capture[] | null>(null);
  const reload = useCallback(async () => {
    try { setCaptures(await load()); } catch { /* keep the last view */ }
  }, [load]);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { if (ready) reload(); }, [ready, key]);
  useEffect(() => onWardrobeChanged(() => { if (ready) reload(); }), [ready, reload]);
  return { captures, reload };
}

function CaptureList({ captures, reload, intro, added, onAdded }: {
  captures: Capture[]; reload: () => Promise<void>; intro: (summary: Summary) => React.ReactNode;
  added: string[]; onAdded: (ids: string[]) => void; // captures added from this card (kept in the chat)
}) {
  const [notes, setNotes] = useState<Record<string, RowNote>>({});
  const addedHere = new Set(added);
  const [adding, setAdding] = useState(false);
  const note = (id: string, n: RowNote) => setNotes((all) => ({ ...all, [id]: { ...all[id], ...n } }));

  async function act(c: Capture, kind: "confirm" | "reject") {
    note(c.id, { busy: true, error: undefined });
    try {
      await api(`/captures/${c.id}/${kind}`, { method: "POST", ...(kind === "confirm" ? { body: json({}) } : {}) });
      note(c.id, { busy: false });
      if (kind === "confirm") return c.id;
    } catch (e) {
      note(c.id, { busy: false, error: e instanceof ApiError ? e.message : "That didn't save. Try again." });
    }
    return null;
  }

  async function addAll(open: Capture[]) {
    setAdding(true);
    const done: string[] = [];
    for (const c of open) { const id = await act(c, "confirm"); if (id) done.push(id); }
    onAdded([...added, ...done]);
    await reload(); // report what the database says, not what we asked for
    notifyWardrobeChanged();
    setAdding(false);
  }

  async function one(c: Capture, kind: "confirm" | "reject") {
    const id = await act(c, kind);
    if (id) onAdded([...added, id]);
    await reload();
    if (kind === "confirm") notifyWardrobeChanged();
  }

  const open = captures.filter((c) => c.review_status === "PENDING");
  const summary: Summary = {
    total: captures.length,
    open: open.length,
    added: captures.filter((c) => c.review_status === "CONFIRMED" && c.in_wardrobe !== false && addedHere.has(c.id)).length,
    inWardrobe: captures.filter((c) => c.review_status === "CONFIRMED" && c.in_wardrobe !== false).length,
    removed: captures.filter((c) => c.review_status === "CONFIRMED" && c.in_wardrobe === false).length,
    rejected: captures.filter((c) => c.review_status === "REJECTED").length,
    back: open.filter((c) => c.previously_removed).length,
    adding,
  };
  return (
    <>
      {intro(summary)}
      <div className="my-rows">
        {captures.map((c) => <CaptureRow key={c.id} c={c} note={notes[c.id] ?? {}} addedHere={addedHere.has(c.id)} act={(k) => one(c, k)} />)}
      </div>
      {open.length > 1 && (
        <div className="my-card-actions">
          <button onClick={() => addAll(open)} disabled={adding}>{adding ? "Adding…" : `Add all ${open.length}`}</button>
          <Link href="/review" className="link-button small">Edit details</Link>
        </div>
      )}
      {open.length === 0 && <NextSteps steps={["photo", "wardrobe"]} />}
    </>
  );
}

interface Summary { total: number; open: number; added: number; inWardrobe: number; removed: number; rejected: number; back: number; adding: boolean }

function summaryText(s: Summary, photos: number): string {
  const where = photos > 1 ? "in your photos" : "in your photo";
  if (s.adding) return "Your garments are being added to your wardrobe…";
  if (s.back > 0) {
    // The photo was sent again after some of its garments were deleted.
    const offer = s.back === 1
      ? "One garment you removed earlier is here. Want it back in your wardrobe?"
      : `${cap(count(s.back))} garments you removed earlier are here. Want them back in your wardrobe?`;
    const already = s.inWardrobe;
    const newOnes = s.open - s.back;
    const rest: string[] = [];
    if (newOnes > 0) rest.push(`${cap(count(newOnes))} more ${newOnes === 1 ? "garment is" : "garments are"} new to check.`);
    if (already > 0) rest.push(`${cap(count(already))} ${already === 1 ? "is" : "are"} still in your wardrobe.`);
    return [offer, ...rest].join(" ");
  }
  if (s.open > 0 && s.open === s.total) {
    if (s.total === 1) return `I found a garment ${where}. Is it yours?`;
    if (s.total === 2) return `I found two garments ${where}. Are both yours?`;
    return `I've identified ${count(s.total)} garments ${where}. Are they yours?`;
  }
  if (s.open > 0) return `${plural(s.open, "garment")} still to check.`;
  // Everything decided: say what the database now holds.
  if (s.added === s.total && s.total > 1) return `All ${count(s.total)} garments have been added to your wardrobe!`;
  if (s.added === 1 && s.total === 1) return "Added to your wardrobe!";
  const parts: string[] = [];
  if (s.added) parts.push(`I added ${plural(s.added, "garment")} to your wardrobe.`);
  const already = s.inWardrobe - s.added;
  if (already > 0) parts.push(`${cap(plural(already, "was", "were").replace(/^\d+/, count(already)))} already there.`);
  if (s.rejected) parts.push(`${cap(count(s.rejected))} ${s.rejected === 1 ? "wasn't" : "weren't"} yours.`);
  if (s.removed) parts.push(`${cap(count(s.removed))} ${s.removed === 1 ? "has" : "have"} since been removed from your wardrobe.`);
  return parts.length ? parts.join(" ") : "All done.";
}

const cap = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);

/* ---------- Add photos ---------- */

const DONE: Job["status"][] = ["COMPLETED", "FAILED"];

function PhotosCard({ msg, card }: { msg: Msg; card: Extract<Card, { kind: "photos" }> }) {
  const { jobs, patchCard } = useMylo();
  const photos = card.photos;
  const uploaded = photos.every((p) => p.jobId || p.error);
  const settled = photos.every((p) => p.error || (p.jobId && DONE.includes(jobs[p.jobId]?.status)));
  const done = photos.filter((p) => p.jobId && jobs[p.jobId]?.status === "COMPLETED");
  const failed = photos.filter((p) => p.error || (p.jobId && jobs[p.jobId]?.status === "FAILED"));
  const key = done.map((p) => p.jobId).join(",");

  const load = useCallback(async () => {
    const lists = await Promise.all(done.map(async (p) => {
      const all = await api<Capture[]>(`/captures?upload_id=${p.uploadId}`);
      const ids = jobs[p.jobId!]?.capture_record_ids ?? [];
      return all.filter((c) => ids.includes(c.id));
    }));
    return lists.flat();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  const { captures, reload } = useCaptures(load, settled && done.length > 0, key);
  const n = photos.length;
  const yours = n === 1 ? "your photo" : `your ${count(n)} photos`;

  const status = (p: (typeof photos)[number]) => {
    if (p.error) return "Couldn't upload";
    const j = p.jobId ? jobs[p.jobId] : undefined;
    if (!p.jobId) return "Uploading…";
    if (!j || j.status === "PENDING" || j.status === "QUEUED") return "Waiting…";
    if (j.status === "PROCESSING") return "Looking…";
    if (j.status === "FAILED") return "Couldn't read";
    return plural(j.capture_record_ids.length, "garment");
  };

  return (
    <>
      <p>I&apos;ve received {yours}!{" "}
        {!uploaded ? "Uploading…" : !settled ? "I'm identifying the garments…" : null}
      </p>
      {!settled && (
        <>
          <div className="my-photo-strip">
            {photos.map((p, i) => (
              <div key={i} className="my-photo">
                <span className="my-photo-img">{p.thumb ? <img src={p.thumb} alt="" /> : <Camera size={16} />}</span>
                <small className={p.error ? "bad" : undefined}>{status(p)}</small>
              </div>
            ))}
          </div>
          <Thinking text="This usually takes under a minute. You can close me meanwhile." />
        </>
      )}
      {failed.length > 0 && settled && (
        <p className="bad my-small">
          {failed.map((p) => {
            const why = p.error ?? (p.jobId ? jobs[p.jobId]?.last_error : null);
            return `I couldn't process ${p.name}${why ? ` (${why})` : ""}.`;
          }).join(" ")}
        </p>
      )}
      {settled && photos.some((p) => p.seenBefore) && <p className="my-small">You&apos;ve sent {n === 1 ? "this photo" : "some of these photos"} before.</p>}
      {settled && done.length > 0 && !captures && <Thinking text="Fetching what I found…" />}
      {settled && captures && captures.length > 0 && (
        <CaptureList captures={captures} reload={reload} intro={(s) => <p>{summaryText(s, done.length)}</p>}
                     added={card.added ?? []} onAdded={(ids) => patchCard(msg.id, { added: ids })} />
      )}
      {settled && captures && captures.length === 0 && (
        <><p>I couldn&apos;t spot any garments {n === 1 ? "in that photo" : "in those photos"}.</p><NextSteps steps={["photo"]} /></>
      )}
      {settled && done.length === 0 && <NextSteps steps={["photo"]} />}
    </>
  );
}

/* ---------- Review ---------- */

function ReviewCard({ msg, card }: { msg: Msg; card: Extract<Card, { kind: "review" }> }) {
  const { patchCard } = useMylo();
  // The card is about the garments waiting when it was opened; it remembers
  // them, then always shows their current state from the API.
  useEffect(() => {
    if (card.ids) return;
    api<Capture[]>("/captures?review_status=PENDING")
      .then((cs) => patchCard(msg.id, { ids: cs.map((c) => c.id) }))
      .catch(() => patchCard(msg.id, { ids: [] }));
  }, [card.ids, msg.id, patchCard]);
  const ids = card.ids;
  const load = useCallback(async () => {
    const all = await Promise.all((ids ?? []).map((id) => api<Capture>(`/captures/${id}`).catch(() => null)));
    return all.filter(Boolean) as Capture[];
  }, [ids]);
  const { captures, reload } = useCaptures(load, !!ids?.length, (ids ?? []).join(","));

  if (!ids || (ids.length && !captures)) return <Thinking text="Checking what's waiting…" />;
  if (!ids.length || !captures?.length) return <><p>Nothing is waiting for review.</p><NextSteps steps={["photo", "receipt"]} /></>;
  return (
    <CaptureList captures={captures} reload={reload}
                 added={card.added ?? []} onAdded={(added) => patchCard(msg.id, { added })}
                 intro={(s) => <p>{s.open === s.total ? `${plural(s.open, "garment is", "garments are")} waiting for you.` : summaryText(s, 2)}</p>} />
  );
}

/* ---------- removal (asked for in chat) ---------- */

function RemovalCard({ msg, card }: { msg: Msg; card: Extract<Card, { kind: "removal" }> }) {
  const { items, patchCard } = useMylo();
  const [busy, setBusy] = useState(false);
  const names = (ids: string[]) => ids.map((id) => items[id]?.title ?? "that garment").join(", ");

  async function remove() {
    setBusy(true);
    const targets = card.ids.filter((id) => items[id]);
    await Promise.all(targets.map((id) => api(`/wardrobe/items/${id}`, { method: "DELETE" }).catch(() => {})));
    // Check with the database before saying anything was removed.
    let still: string[] = targets;
    try {
      const page = await api<{ items: Item[] }>(`/wardrobe/items?ids=${targets.join(",")}`);
      still = page.items.map((i) => i.id);
    } catch { /* unknown: report as not removed */ }
    patchCard(msg.id, { state: "done", removed: targets.filter((id) => !still.includes(id)), failed: still });
    notifyWardrobeChanged();
    setBusy(false);
  }

  if (card.state === "kept") return <p>Okay, I&apos;ll keep {card.ids.length === 1 ? "it" : "them"}.</p>;
  if (card.state === "done") {
    const removed = card.removed ?? [];
    const failed = card.failed ?? [];
    return (
      <>
        {removed.length > 0 && <p>Done. {removed.length === 1 ? "It's" : `${count(removed.length)} garments are`} no longer in your wardrobe.</p>}
        {failed.length > 0 && <p className="bad">I couldn&apos;t remove {names(failed)}. Try again from {failed.length === 1 ? "its" : "their"} page.</p>}
      </>
    );
  }
  const live = card.ids.filter((id) => items[id] !== null);
  if (!live.length) return <p>{card.ids.length === 1 ? "That garment is" : "Those garments are"} already gone.</p>;
  return (
    <>
      <div className="my-rows" style={{ marginTop: 0 }}>{card.ids.map((id) => <LiveGarment key={id} id={id} />)}</div>
      <div className="my-card-actions">
        <button className="danger-solid" onClick={remove} disabled={busy}>{busy ? "Removing…" : live.length === 1 ? "Remove" : `Remove ${live.length}`}</button>
        <button className="secondary" onClick={() => patchCard(msg.id, { state: "kept" })} disabled={busy}>Keep</button>
      </div>
    </>
  );
}

/* ---------- Add receipt ---------- */

const money = (n: number | null, cur: string | null) => {
  if (n == null) return null;
  try { return new Intl.NumberFormat(undefined, { style: "currency", currency: cur ?? "GBP" }).format(n); }
  catch { return `${n.toFixed(2)}${cur ? ` ${cur}` : ""}`; }
};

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
    const ids = card.addedIds ?? [];
    return (
      <>
        <p>Added {plural(ids.length, "garment")} from your receipt.</p>
        <div className="my-rows">{ids.map((id) => <LiveGarment key={id} id={id} />)}</div>
        <NextSteps steps={["receipt", "photo", "wardrobe"]} />
      </>
    );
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
      patchCard(msg.id, { state: "added", addedIds: out.added.map((i) => i.id) });
      notifyWardrobeChanged();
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
        I found {plural(lines.length, "item")}. Untick anything that isn&apos;t clothing you kept.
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
  const what = card.next === "photo" ? "photos" : "receipt";
  if (card.done) return <p>Thanks! Choose your {what} and I&apos;ll take it from there.</p>;
  return (
    <>
      <p>
        Before I look: to read your {what}, Mylo sends {card.next === "photo" ? "them" : "it"} securely to our
        image service. Location data is removed first{card.next === "receipt" ? ", and the receipt itself isn't kept" : ""}.
      </p>
      <div className="my-card-actions">
        <button onClick={() => agree(card.next, msg.id)}>Agree and choose {card.next === "photo" ? "photos" : "a receipt"}</button>
      </div>
    </>
  );
}

export function CardView({ msg }: { msg: Msg }) {
  const card = msg.card!;
  switch (card.kind) {
    case "photos": return <PhotosCard msg={msg} card={card} />;
    case "review": return <ReviewCard msg={msg} card={card} />;
    case "receipt": return <ReceiptCard msg={msg} card={card} />;
    case "consent": return <ConsentCard msg={msg} card={card} />;
    case "removal": return <RemovalCard msg={msg} card={card} />;
  }
}
