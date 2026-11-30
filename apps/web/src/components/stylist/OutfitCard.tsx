"use client";

// The outfit, as Mylo shows it in the chat and in Saved outfits: a flat-lay
// made from your own garment pictures, slot rows, why it works, tips, and
// Save / Swap / Another look. Only garments from your wardrobe appear here;
// "worth adding" ideas are shown outside the card.

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { api, Item } from "@/lib/api";
import { Gap, Outfit, OutfitSlot, SLOT_LABEL, Slot, stylistApi } from "@/lib/stylist";
import { ItemThumb } from "../ItemImage";
import { Check, Close } from "../Icons";

const itemCache = new Map<string, Item>();

/** Garments for these ids (cached across cards). Missing ones are absent. */
export function useItems(ids: string[]): Record<string, Item> {
  const key = ids.join(",");
  const [items, setItems] = useState<Record<string, Item>>(() =>
    Object.fromEntries(ids.filter((i) => itemCache.has(i)).map((i) => [i, itemCache.get(i)!])));
  useEffect(() => {
    const need = ids.filter((i) => !itemCache.has(i));
    const done = () => setItems(Object.fromEntries(ids.filter((i) => itemCache.has(i)).map((i) => [i, itemCache.get(i)!])));
    if (!need.length) { done(); return; }
    api<{ items: Item[] }>(`/wardrobe/items?ids=${need.join(",")}`)
      .then((page) => { page.items.forEach((it) => itemCache.set(it.id, it)); done(); })
      .catch(() => done());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return items;
}

function Thumb({ slot, item }: { slot: OutfitSlot; item?: Item }) {
  if (slot.missing || !item) return <span className="oc-thumb oc-missing" title="No longer in your wardrobe">?</span>;
  return <span className="oc-thumb"><ItemThumb item={item} /></span>;
}

/** v1 visualisation: a flat-lay of your own garments, laid out by slot. */
export function FlatLay({ outfit, items }: { outfit: Outfit; items: Record<string, Item> }) {
  const by = (s: Slot) => outfit.slots.filter((x) => x.slot === s && !x.missing && items[x.item_id]);
  const vis = outfit.visualisation || {};
  const piece = (x: OutfitSlot, cls: string) => (
    <span key={x.item_id} className={`fl-piece ${cls}`}><ItemThumb item={items[x.item_id]} /></span>
  );
  const hints = [
    vis.tuck && vis.tuck !== "none" ? `${vis.tuck === "front" ? "Front" : vis.tuck === "half" ? "Half" : "Full"} tuck` : null,
    vis.sleeves && vis.sleeves !== "as_is" ? `Sleeves ${vis.sleeves}` : null,
    vis.layers_open && by("outer").length ? "Worn open" : null,
  ].filter(Boolean) as string[];
  return (
    <div className="flatlay" aria-hidden="true">
      <div className="fl-grid">
        <div className="fl-col fl-main">
          {by("outer").map((x) => piece(x, "fl-outer"))}
          {by("top").map((x, i) => piece(x, i ? "fl-layer" : "fl-top"))}
          {by("one_piece").map((x) => piece(x, "fl-dress"))}
          {by("bottom").map((x) => piece(x, "fl-bottom"))}
        </div>
        <div className="fl-col fl-side">
          {by("bag").map((x) => piece(x, "fl-bag"))}
          {by("accessory").map((x) => piece(x, "fl-acc"))}
          {by("shoes").map((x) => piece(x, "fl-shoes"))}
        </div>
      </div>
      {hints.length > 0 && <div className="fl-hints">{hints.map((h) => <span key={h}>{h}</span>)}</div>}
    </div>
  );
}

function gapNote(g: Gap): string | null {
  if (!g.used_title) return null;
  if (g.blocked_title) {
    const why = g.blocked_detail || (g.outcome === "rule" ? "against one of your style rules" : "not available");
    return `${g.blocked_title} is ${why}, so ${g.used_title} stands in.`;
  }
  return `No ${g.wanted} in your wardrobe, so ${g.used_title} stands in.`;
}

function SwapSheet({ outfit, slot, onPick, onClose }: {
  outfit: Outfit; slot: Slot; onPick: (itemId: string) => void; onClose: () => void;
}) {
  const [options, setOptions] = useState<{ id: string; title: string }[] | null>(null);
  const items = useItems(options?.map((o) => o.id) ?? []);
  useEffect(() => { stylistApi.swapOptions(outfit.id, slot).then(setOptions).catch(() => setOptions([])); }, [outfit.id, slot]);
  return (
    <div className="oc-swap" role="dialog" aria-label={`Swap the ${SLOT_LABEL[slot].toLowerCase()}`}>
      <div className="oc-swap-head">
        <b>Swap the {SLOT_LABEL[slot].toLowerCase()}</b>
        <button className="my-close" onClick={onClose} aria-label="Close"><Close size={16} /></button>
      </div>
      {options === null ? <p className="muted small">Looking through your rails…</p>
        : options.length === 0 ? <p className="muted small">Nothing else in your wardrobe works here.</p>
        : (
          <div className="oc-swap-list">
            {options.map((o) => (
              <button key={o.id} className="oc-swap-item" onClick={() => onPick(o.id)}>
                <span className="oc-thumb">{items[o.id] ? <ItemThumb item={items[o.id]} /> : null}</span>
                <span>{o.title}</span>
              </button>
            ))}
          </div>
        )}
    </div>
  );
}

export function OutfitCard({ outfit, onSave, onSwapped, onAnother, busy, compact = false }: {
  outfit: Outfit;
  onSave?: (o: Outfit) => void;
  onSwapped?: (o: Outfit) => void;
  onAnother?: () => void;
  busy?: boolean;
  compact?: boolean;
}) {
  const ids = useMemo(() => outfit.slots.map((s) => s.item_id), [outfit.slots]);
  const items = useItems(ids);
  const [swapping, setSwapping] = useState<Slot | null>(null);
  const [state, setState] = useState<"idle" | "saving" | "saved">(outfit.status === "SAVED" ? "saved" : "idle");
  const [error, setError] = useState<string | null>(null);
  const notes = [...outfit.gaps.map(gapNote).filter(Boolean) as string[], ...outfit.notes];

  const save = async () => {
    setState("saving");
    try { const o = await stylistApi.save(outfit.id); setState("saved"); onSave?.(o); }
    catch { setState("idle"); setError("Couldn't save just now. Try again."); }
  };
  const pick = async (itemId: string) => {
    if (!swapping) return;
    try { const r = await stylistApi.swap(outfit.id, swapping, itemId); setSwapping(null); onSwapped?.(r.outfit); }
    catch (e) { setError(e instanceof Error ? e.message : "That swap doesn't work."); }
  };

  return (
    <article className={`oc${compact ? " oc-compact" : ""}`} aria-label={`Outfit${outfit.name ? `: ${outfit.name}` : ""}`}>
      <FlatLay outfit={outfit} items={items} />
      <div className="oc-body">
        {outfit.name && <h3 className="oc-name">{outfit.name}</h3>}
        <ul className="oc-slots">
          {outfit.slots.map((s) => (
            <li key={s.item_id} className={s.missing ? "missing" : undefined}>
              <Thumb slot={s} item={items[s.item_id]} />
              <span className="oc-slot-text">
                <small>{SLOT_LABEL[s.slot]}</small>
                {s.missing ? <span>{s.title} <em>(no longer in your wardrobe)</em></span>
                  : <Link href={`/wardrobe/${s.item_id}`}>{s.title}</Link>}
              </span>
              {!compact && !s.missing && (
                <button className="oc-swap-btn" onClick={() => setSwapping(s.slot)} aria-label={`Swap ${s.title}`}>Swap</button>
              )}
            </li>
          ))}
        </ul>
        {swapping && <SwapSheet outfit={outfit} slot={swapping} onPick={pick} onClose={() => setSwapping(null)} />}
        {outfit.explanation && (
          <p className="oc-why"><b>Why it works</b>{outfit.explanation}</p>
        )}
        {outfit.tips.length > 0 && (
          <ul className="oc-tips">{outfit.tips.map((t) => <li key={t}>{t}</li>)}</ul>
        )}
        {notes.length > 0 && <ul className="oc-notes">{notes.map((n) => <li key={n}>{n}</li>)}</ul>}
        {error && <p className="error small" role="alert">{error}</p>}
        {!compact && (
          <div className="oc-actions">
            <button className="oc-save" onClick={save} disabled={state !== "idle" || busy}>
              {state === "saved" ? <><Check size={15} /> Saved</> : state === "saving" ? "Saving…" : "Save"}
            </button>
            {onAnother && <button className="oc-ghost" onClick={onAnother} disabled={busy}>Another look</button>}
          </div>
        )}
      </div>
    </article>
  );
}
