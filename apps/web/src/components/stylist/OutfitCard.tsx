"use client";

// The outfit, as Mylo shows it in the chat and in Saved outfits: the look
// on a mannequin beside your own garment pictures with their names, why it
// works, tips, and Save / Swap / Another look. The mannequin or any picture
// opens the larger view. Only garments from your wardrobe appear here;
// "worth adding" ideas are shown outside the card.

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { api, Item } from "@/lib/api";
import { Gap, Outfit, OutfitSlot, SLOT_LABEL, Slot, stylistApi } from "@/lib/stylist";
import { ItemThumb } from "../ItemImage";
import { Check, Close } from "../Icons";
import { AnimatePresence } from "framer-motion";
import { Mannequin } from "./Mannequin";
import { OutfitZoom } from "./OutfitZoom";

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

/** One garment in the outfit: a square picture, its name, its slot. */
function Piece({ slot, item, onSwap, onView }: { slot: OutfitSlot; item?: Item; onSwap?: () => void; onView?: () => void }) {
  return (
    <li className={`oc-piece${slot.missing ? " missing" : ""}`}>
      {slot.missing || !item || !onView ? (
        <span className="oc-pic">
          {slot.missing || !item ? <span className="oc-missing" title="No longer in your wardrobe">?</span> : <ItemThumb item={item} />}
        </span>
      ) : (
        <button type="button" className="oc-pic oc-pic-open" onClick={onView} aria-label={`View ${slot.title} larger`}>
          <ItemThumb item={item} />
        </button>
      )}
      <small>{SLOT_LABEL[slot.slot]}</small>
      {slot.missing ? <span className="oc-name-text">{slot.title} <em>(removed)</em></span>
        : <Link href={`/wardrobe/${slot.item_id}`} className="oc-name-text">{slot.title}</Link>}
      {onSwap && <button className="oc-swap-btn" onClick={onSwap} aria-label={`Swap ${slot.title}`}>Swap</button>}
    </li>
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
  const [zoom, setZoom] = useState<number | null>(null);  // the larger view, opened at this garment
  const [coatOn, setCoatOn] = useState(true);
  const [state, setState] = useState<"idle" | "saving" | "saved">(outfit.status === "SAVED" ? "saved" : "idle");
  const [error, setError] = useState<string | null>(null);
  const notes = [...outfit.gaps.map(gapNote).filter(Boolean) as string[], ...outfit.notes];
  const vis = outfit.visualisation || {};
  const hints = [
    vis.tuck && vis.tuck !== "none" ? `${vis.tuck === "front" ? "Front" : vis.tuck === "half" ? "Half" : "Full"} tuck` : null,
    vis.sleeves && vis.sleeves !== "as_is" ? `Sleeves ${vis.sleeves}` : null,
    vis.layers_open && outfit.slots.some((x) => x.slot === "outer") ? "Outer layer open" : null,
  ].filter(Boolean) as string[];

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
      <div className="oc-body">
        {outfit.name && <h3 className="oc-name">{outfit.name}</h3>}
        <div className="oc-top">
          <Mannequin slots={outfit.slots} items={items} label={outfit.name ?? outfit.look_name ?? undefined}
            coatOn={coatOn} onCoat={setCoatOn} onOpen={() => setZoom(0)} />
          <div className="oc-side">
            <ul className="oc-row">
              {outfit.slots.map((s, i) => (
                <Piece key={s.item_id} slot={s} item={items[s.item_id]} onView={() => setZoom(i)}
                  onSwap={!compact && !s.missing ? () => setSwapping(s.slot) : undefined} />
              ))}
            </ul>
            {hints.length > 0 && <div className="oc-hints">{hints.map((h) => <span key={h}>{h}</span>)}</div>}
          </div>
        </div>
        <AnimatePresence>
          {zoom !== null && (
            <OutfitZoom outfit={outfit} items={items} start={zoom} coatOn={coatOn} onCoat={setCoatOn}
              onClose={() => setZoom(null)} />
          )}
        </AnimatePresence>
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
