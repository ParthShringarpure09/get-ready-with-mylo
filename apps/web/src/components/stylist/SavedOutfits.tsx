"use client";

// Saved outfits: view, rename, delete, wear again. A garment deleted from
// the wardrobe since is flagged on the outfit, never silently dropped.

import { useCallback, useEffect, useMemo, useState } from "react";
import { onWardrobeChanged } from "@/lib/events";
import { Outfit, stylistApi } from "@/lib/stylist";
import { ItemThumb } from "../ItemImage";
import { Close } from "../Icons";
import { OutfitCard, useItems } from "./OutfitCard";

function when(iso: string | null): string | null {
  if (!iso) return null;
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

function Tile({ outfit, onOpen }: { outfit: Outfit; onOpen: () => void }) {
  const ids = useMemo(() => outfit.slots.map((s) => s.item_id), [outfit.slots]);
  const items = useItems(ids);
  const shown = outfit.slots.filter((s) => !s.missing && items[s.item_id]).slice(0, 4);
  return (
    <button className="so-tile" onClick={onOpen}>
      <span className="so-mosaic">
        {shown.map((s) => <span key={s.item_id}><ItemThumb item={items[s.item_id]} /></span>)}
      </span>
      <span className="so-meta">
        <b>{outfit.name || "My look"}</b>
        <small>
          {outfit.missing > 0
            ? `${outfit.missing === 1 ? "A piece is" : `${outfit.missing} pieces are`} no longer in your wardrobe`
            : outfit.last_worn_at ? `Worn ${when(outfit.last_worn_at)}` : `Saved ${when(outfit.saved_at)}`}
        </small>
      </span>
    </button>
  );
}

export function SavedOutfits({ refresh = 0 }: { refresh?: number }) {
  const [list, setList] = useState<Outfit[] | null>(null);
  const [open, setOpen] = useState<Outfit | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => { stylistApi.saved().then(setList).catch(() => setList([])); }, []);
  useEffect(() => { load(); }, [load, refresh]);
  useEffect(() => onWardrobeChanged(load), [load]);
  useEffect(() => { setName(open?.name ?? ""); }, [open?.id, open?.name]);

  const update = (o: Outfit) => {
    setOpen(o);
    setList((l) => l?.map((x) => (x.id === o.id ? o : x)) ?? l);
  };
  const run = async (fn: () => Promise<void>) => { setBusy(true); try { await fn(); } finally { setBusy(false); } };

  return (
    <section className="so" aria-labelledby="saved-title">
      <div className="so-head">
        <h2 id="saved-title">Saved outfits</h2>
        {list && list.length > 0 && <span className="muted small">{list.length}</span>}
      </div>
      {list === null ? <p className="muted small">Loading…</p>
        : list.length === 0 ? <p className="muted small so-empty">Looks you save from the chat land here, ready to wear again.</p>
        : <div className="so-grid">{list.map((o) => <Tile key={o.id} outfit={o} onOpen={() => setOpen(o)} />)}</div>}

      {open && (
        <div className="dialog" onClick={() => setOpen(null)}>
          <div className="dialog-box wide so-dialog" role="dialog" aria-label={open.name || "Saved outfit"} onClick={(e) => e.stopPropagation()}>
            <div className="dialog-head">
              <form className="so-rename" onSubmit={(e) => { e.preventDefault(); if (name.trim()) run(async () => update(await stylistApi.rename(open.id, name.trim()))); }}>
                <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} aria-label="Outfit name" />
                {name.trim() && name.trim() !== open.name && <button className="small" disabled={busy}>Rename</button>}
              </form>
              <button className="my-close" onClick={() => setOpen(null)} aria-label="Close"><Close size={18} /></button>
            </div>
            <div className="dialog-body">
            {open.missing > 0 && (
              <p className="so-flag" role="status">
                {open.missing === 1 ? "One piece has" : `${open.missing} pieces have`} been removed from your wardrobe since you saved this.
              </p>
            )}
            <OutfitCard outfit={open} compact />
            <div className="so-actions">
              <button onClick={() => run(async () => update(await stylistApi.worn(open.id)))} disabled={busy}>
                Wear it again
              </button>
              <button className="oc-ghost" disabled={busy} onClick={() => run(async () => {
                await stylistApi.unsave(open.id); setOpen(null); load();
              })}>Remove from saved</button>
              <button className="link-button danger small" disabled={busy} onClick={() => run(async () => {
                if (!window.confirm("Delete this outfit for good? Your garments stay in your wardrobe.")) return;
                await stylistApi.remove(open.id); setOpen(null); load();
              })}>Delete</button>
            </div>
            {open.last_worn_at && <p className="muted small">Last worn {when(open.last_worn_at)}.</p>}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
