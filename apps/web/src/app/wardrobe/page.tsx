"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  api, ApiError, AVAILABILITY, Availability, Category, groupCategories, Item, json,
} from "@/lib/api";
import { ItemTile, TileSkeletons } from "@/components/ItemImage";
import { Alert, Camera, Hanger, Plus } from "@/components/Icons";
import { useToast } from "@/components/Toast";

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
  const dialog = useRef<HTMLDialogElement>(null);
  const [title, setTitle] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [colour, setColour] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const attributes = colour ? { user: { primary_colour: { name: colour } } } : {};
      const item = await api<Item>("/wardrobe/items", {
        method: "POST", body: json({ title, category_id: categoryId, attributes }),
      });
      onAdded(item);
      setTitle(""); setColour(""); setCategoryId("");
      dialog.current?.close();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't add the garment.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button className="btn secondary" onClick={() => dialog.current?.showModal()}>
        <Plus size={18} /> Add by hand
      </button>
      <dialog ref={dialog} className="dialog" aria-labelledby="add-title">
        <form onSubmit={add} className="stack">
          <div className="stack s">
            <h2 id="add-title">Add a garment by hand</h2>
            <p className="muted small">For things you&apos;d rather not photograph. You can add a photo later.</p>
          </div>
          <div>
            <label htmlFor="new-title">Name</label>
            <input id="new-title" type="text" required value={title} onChange={(e) => setTitle(e.target.value)}
                   placeholder="White linen shirt" autoFocus />
          </div>
          <div className="review-form">
            <div>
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
            <div>
              <label htmlFor="new-colour">Colour <span className="faint">(optional)</span></label>
              <input id="new-colour" type="text" value={colour} onChange={(e) => setColour(e.target.value)} placeholder="White" />
            </div>
          </div>
          {error && <p className="notice error" role="alert"><Alert size={18} />{error}</p>}
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button type="button" className="btn ghost" onClick={() => dialog.current?.close()}>Cancel</button>
            <button type="submit" className="btn" disabled={busy}>{busy ? "Adding…" : "Add garment"}</button>
          </div>
        </form>
      </dialog>
    </>
  );
}

export default function WardrobePage() {
  const [items, setItems] = useState<Item[] | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [group, setGroup] = useState<string>("");
  const [availability, setAvailability] = useState<Availability | "">("");
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();

  const load = useCallback(async () => {
    setError(null);
    try {
      setItems(await loadAll());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load your wardrobe.");
    }
  }, []);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { api<Category[]>("/categories").then(setCategories).catch(() => {}); }, []);

  const byId = useMemo(() => Object.fromEntries(categories.map((c) => [c.id, c])), [categories]);
  const parentOf = useCallback((leafId: string) => byId[leafId]?.parent_id ?? leafId, [byId]);

  const groups = useMemo(() => {
    const counts = new Map<string, number>();
    for (const it of items ?? []) counts.set(parentOf(it.category_id), (counts.get(parentOf(it.category_id)) ?? 0) + 1);
    return categories
      .filter((c) => !c.parent_id && counts.has(c.id))
      .map((c) => ({ id: c.id, name: c.name, n: counts.get(c.id)! }));
  }, [items, categories, parentOf]);

  const shown = useMemo(
    () => (items ?? []).filter((it) =>
      (!group || parentOf(it.category_id) === group) && (!availability || it.availability_status === availability)),
    [items, group, availability, parentOf],
  );

  const total = items?.length ?? 0;
  const away = (items ?? []).filter((i) => i.availability_status !== "AVAILABLE").length;

  return (
    <>
      <title>Wardrobe · Mylo</title>
      <div className="head">
        <div>
          <h1>Wardrobe</h1>
          <p className="sub num">
            {items === null ? "Loading…" : total === 1 ? "1 garment" : `${total} garments`}
            {away > 0 && `, ${away} not available right now`}
          </p>
        </div>
        <span className="spacer" />
        <div className="row tight">
          <AddByHand
            categories={categories}
            onAdded={(i) => { setItems((all) => [i, ...(all ?? [])]); toast(`Added “${i.title}”.`); }}
          />
          <Link href="/upload" className="btn"><Camera size={18} /> Add photo</Link>
        </div>
      </div>

      {total > 0 && (
        <div className="filters">
          <div className="chips" role="group" aria-label="Filter by category">
            <button className="chip" aria-pressed={group === ""} onClick={() => setGroup("")}>
              All <span className="n">{total}</span>
            </button>
            {groups.map((g) => (
              <button key={g.id} className="chip" aria-pressed={group === g.id} onClick={() => setGroup(g.id)}>
                {g.name} <span className="n">{g.n}</span>
              </button>
            ))}
          </div>
          <select className="auto" aria-label="Filter by availability" value={availability}
                  onChange={(e) => setAvailability(e.target.value as Availability | "")}>
            <option value="">Any availability</option>
            {Object.entries(AVAILABILITY).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
      )}

      {error && (
        <div className="notice error" role="alert" style={{ marginBottom: 24 }}>
          <Alert size={18} /><span>{error} <button className="link" onClick={load}>Try again</button></span>
        </div>
      )}

      {items === null && !error && <TileSkeletons />}

      {items?.length === 0 && (
        <div className="empty">
          <Hanger size={44} strokeWidth={1.2} />
          <h2>Your wardrobe is empty</h2>
          <p className="muted prose">Photograph a few garments and Mylo will catalogue each one for you.</p>
          <Link href="/upload" className="btn lg" style={{ marginTop: 8 }}><Camera size={18} /> Add your first photo</Link>
        </div>
      )}

      {items && items.length > 0 && shown.length === 0 && (
        <div className="empty">
          <p className="muted">Nothing matches these filters.</p>
          <button className="btn secondary" onClick={() => { setGroup(""); setAvailability(""); }}>Show everything</button>
        </div>
      )}

      {shown.length > 0 && (
        <div className="grid">
          {shown.map((item) => <ItemTile key={item.id} item={item} category={byId[item.category_id]?.name} />)}
        </div>
      )}
    </>
  );
}
