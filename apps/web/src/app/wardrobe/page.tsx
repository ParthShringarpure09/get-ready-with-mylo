"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  api, ApiError, AVAILABILITY, Availability, Category, groupCategories, Item, json,
} from "@/lib/api";
import { FAMILY_HEX, itemImage, ItemThumb } from "@/components/ItemImage";
import { Camera, Plus, Sparkle, Tee } from "@/components/Icons";
import { useMyloOptional } from "@/components/MyloHub";
import { onWardrobeChanged } from "@/lib/events";

interface Page { items: Item[]; next_cursor: string | null }

async function loadAll(): Promise<Item[]> {
  const all: Item[] = [];
  let cursor: string | null = null;
  do {
    const q = new URLSearchParams({ limit: "100" });
    if (cursor) q.set("cursor", cursor);
    const page: Page = await api<Page>(`/wardrobe/items?${q}`);
    all.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor);
  return all;
}

function AddByHand({ categories, onAdded }: { categories: Category[]; onAdded: (i: Item) => void }) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [colour, setColour] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const attributes = colour ? { user: { primary_colour: { name: colour } } } : {};
      const item = await api<Item>("/wardrobe/items", {
        method: "POST", body: json({ title, category_id: categoryId, attributes }),
      });
      onAdded(item);
      setTitle(""); setColour(""); setOpen(false);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't add the garment.");
    }
  }

  if (!open) return <button className="secondary" onClick={() => setOpen(true)}><Plus size={16} />Add by hand</button>;
  return (
    <form className="panel" onSubmit={add} style={{ width: "100%", marginTop: 4 }}>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <div style={{ flex: "2 1 220px" }}>
          <label htmlFor="new-title">Name</label>
          <input id="new-title" type="text" required value={title} onChange={(e) => setTitle(e.target.value)}
                 placeholder="White linen shirt" autoFocus />
        </div>
        <div style={{ flex: "1 1 180px" }}>
          <label htmlFor="new-cat">Category</label>
          <select id="new-cat" required value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
            <option value="">Choose…</option>
            {groupCategories(categories).map(({ parent, leaves }) => (
              <optgroup key={parent.id} label={parent.name}>
                {leaves.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </optgroup>
            ))}
          </select>
        </div>
        <div style={{ flex: "1 1 140px" }}>
          <label htmlFor="new-colour">Colour <span className="muted" style={{ fontWeight: 400 }}>(optional)</span></label>
          <input id="new-colour" type="text" value={colour} onChange={(e) => setColour(e.target.value)} placeholder="White" />
        </div>
        <button type="submit">Add garment</button>
        <button type="button" className="secondary" onClick={() => setOpen(false)}>Cancel</button>
      </div>
      {error && <p className="notice error" role="alert" style={{ margin: "12px 0 0" }}>{error}</p>}
    </form>
  );
}

const SHORT: Partial<Record<Availability, string>> = { IN_LAUNDRY: "In the laundry", STORED_AWAY: "Stored away", RETIRED: "Retired" };

export default function WardrobePage() {
  const hub = useMyloOptional();
  const openDialog = (d: "photo" | "basics") => () => hub?.setDialog(d);
  const [items, setItems] = useState<Item[] | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [group, setGroup] = useState("");
  const [colour, setColour] = useState("");
  const [availability, setAvailability] = useState<Availability | "">("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setItems(await loadAll());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load your wardrobe.");
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  // Added, edited or removed anywhere (Mylo, a pop-up, another page): re-read.
  useEffect(() => onWardrobeChanged(() => { load(); }), [load]);
  useEffect(() => { api<Category[]>("/categories").then(setCategories).catch(() => {}); }, []);

  const byId = useMemo(() => Object.fromEntries(categories.map((c) => [c.id, c])), [categories]);
  const parentOf = useCallback((leafId: string) => byId[leafId]?.parent_id ?? leafId, [byId]);

  const groups = useMemo(() => {
    const counts = new Map<string, number>();
    for (const it of items ?? []) counts.set(parentOf(it.category_id), (counts.get(parentOf(it.category_id)) ?? 0) + 1);
    return categories.filter((c) => !c.parent_id && counts.has(c.id)).map((c) => ({ ...c, n: counts.get(c.id)! }));
  }, [items, categories, parentOf]);

  const colours = useMemo(() => {
    const counts = new Map<string, number>();
    for (const it of items ?? []) for (const f of it.colour_families ?? []) counts.set(f, (counts.get(f) ?? 0) + 1);
    return [...counts.entries()].filter(([f]) => FAMILY_HEX[f]).sort((a, b) => b[1] - a[1]).slice(0, 8).map(([f]) => f);
  }, [items]);

  const shown = useMemo(() => (items ?? []).filter((it) =>
    (!group || parentOf(it.category_id) === group)
    && (!colour || it.colour_families?.includes(colour))
    && (!availability || it.availability_status === availability)), [items, group, colour, availability, parentOf]);

  const total = items?.length ?? 0;
  const away = (items ?? []).filter((i) => i.availability_status === "IN_LAUNDRY").length;

  return (
    <>
      <title>Wardrobe · Mylo</title>
      <div className="head">
        <div>
          <h1>Wardrobe</h1>
          <div className="sub">
            {items === null ? "Loading…" : `${total} ${total === 1 ? "garment" : "garments"}`}
            {away > 0 && `, ${away} in the laundry`}
            <Link href="/stylist#saved" className="sub-link">Saved outfits</Link>
          </div>
        </div>
        <span className="spacer" />
        <div className="row" style={{ gap: 8 }}>
          <AddByHand categories={categories} onAdded={(i) => setItems((all) => [i, ...(all ?? [])])} />
          <button className="secondary" onClick={openDialog("basics")}><Tee size={16} />Add basics</button>
          <button onClick={openDialog("photo")}><Camera size={16} />Add photo</button>
        </div>
      </div>

      {total > 0 && (
        <div className="row" style={{ marginBottom: 18, gap: 8 }}>
          <div className="chips" role="group" aria-label="Filter by category">
            <button className="chip" aria-pressed={group === ""} onClick={() => setGroup("")}>All <span className="c">{total}</span></button>
            {groups.map((g) => (
              <button key={g.id} className="chip" aria-pressed={group === g.id} onClick={() => setGroup(group === g.id ? "" : g.id)}>
                {g.name} <span className="c">{g.n}</span>
              </button>
            ))}
          </div>
          {colours.length > 1 && (
            <div className="colour-dots" role="group" aria-label="Filter by colour">
              {colours.map((f) => (
                <button key={f} aria-pressed={colour === f} aria-label={f} title={f}
                        style={{ background: FAMILY_HEX[f] }} onClick={() => setColour(colour === f ? "" : f)} />
              ))}
            </div>
          )}
          <span className="spacer" />
          <select aria-label="Filter by availability" value={availability} style={{ width: "auto", height: 32 }}
                  onChange={(e) => setAvailability(e.target.value as Availability | "")}>
            <option value="">Any availability</option>
            {Object.entries(AVAILABILITY).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
      )}

      {error && <p className="notice error" role="alert">{error} <button className="link-button" onClick={load}>Try again</button></p>}

      {items === null && !error && (
        <div className="grid" aria-hidden="true">
          {Array.from({ length: 12 }, (_, i) => <div key={i} className="skeleton" style={{ aspectRatio: "4 / 5.6" }} />)}
        </div>
      )}

      {items?.length === 0 && (
        <div className="panel" style={{ textAlign: "center", padding: "48px 24px" }}>
          <h2 style={{ margin: "0 0 6px" }}>Your wardrobe is empty</h2>
          <p className="muted">Start with the basics: tick the everyday pieces you own. Or photograph a garment and Mylo catalogues it.</p>
          <div className="row" style={{ justifyContent: "center" }}>
            <button onClick={openDialog("basics")}><Tee size={16} />Add basics</button>
            <button className="secondary" onClick={openDialog("photo")}><Camera size={16} />Add a photo</button>
          </div>
        </div>
      )}

      {items && items.length > 0 && shown.length === 0 && (
        <div className="panel" style={{ textAlign: "center" }}>
          <p className="muted">Nothing matches these filters.</p>
          <button className="secondary" onClick={() => { setGroup(""); setColour(""); setAvailability(""); }}>Show everything</button>
        </div>
      )}

      {shown.length > 0 && (
        <div className="grid">
          {shown.map((item) => (
            <Link key={item.id} href={`/wardrobe/${item.id}`} className="tile">
              <div className="tile-img">
                {SHORT[item.availability_status] && <span className={`pill ${item.availability_status === "IN_LAUNDRY" ? "warn" : "grey"} flag`}>{SHORT[item.availability_status]}</span>}
                {itemImage(item).generated && <span className="gen" title="Product image made by Mylo"><Sparkle size={13} /></span>}
                <ItemThumb item={item} />
              </div>
              <div className="tile-body">
                <h3>{item.title.replace(/-/g, "\u2011")}</h3>
                <span className="muted">{byId[item.category_id]?.name ?? ""}</span>
              </div>
            </Link>
          ))}
          {!group && !colour && !availability && (
            <button className="tile add" onClick={openDialog("photo")}>
              <div className="tile-img"><Camera size={24} /><span>Add a photo</span></div>
              <div className="tile-body"><span className="muted">Mylo catalogues it for you</span></div>
            </button>
          )}
        </div>
      )}
    </>
  );
}
