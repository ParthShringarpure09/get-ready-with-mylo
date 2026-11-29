"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  api, ApiError, AVAILABILITY, Availability, Category, groupCategories, Item, json,
} from "@/lib/api";
import { ItemThumb } from "@/components/ItemImage";

interface Page { items: Item[]; next_cursor: string | null }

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

  if (!open) return <button className="secondary" onClick={() => setOpen(true)}>Add by hand</button>;
  return (
    <form className="panel" onSubmit={add} style={{ width: "100%" }}>
      <div className="row">
        <div style={{ flex: "2 1 220px" }}>
          <label htmlFor="new-title">Name</label>
          <input id="new-title" type="text" required value={title} onChange={(e) => setTitle(e.target.value)}
                 placeholder="e.g. White linen shirt" />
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
          <label htmlFor="new-colour">Colour</label>
          <input id="new-colour" type="text" value={colour} onChange={(e) => setColour(e.target.value)} placeholder="optional" />
        </div>
      </div>
      {error && <p className="notice error" role="alert">{error}</p>}
      <div className="row" style={{ marginTop: 12 }}>
        <button type="submit">Add garment</button>
        <button type="button" className="secondary" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  );
}

export default function WardrobePage() {
  const [items, setItems] = useState<Item[] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [availability, setAvailability] = useState<Availability | "">("");
  const [categoryId, setCategoryId] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (after?: string) => {
    const q = new URLSearchParams({ limit: "60" });
    if (availability) q.set("availability_status", availability);
    if (categoryId) q.set("category_id", categoryId);
    if (after) q.set("cursor", after);
    try {
      const page = await api<Page>(`/wardrobe/items?${q}`);
      setItems((prev) => (after && prev ? [...prev, ...page.items] : page.items));
      setCursor(page.next_cursor);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load your wardrobe.");
    }
  }, [availability, categoryId]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { api<Category[]>("/categories").then(setCategories).catch(() => {}); }, []);

  const names = useMemo(() => Object.fromEntries(categories.map((c) => [c.id, c.name])), [categories]);

  return (
    <>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <div>
          <h1>Wardrobe</h1>
          <p className="lede" style={{ marginBottom: 0 }}>
            {items ? `${items.length}${cursor ? "+" : ""} garments` : "Loading…"}
          </p>
        </div>
        <span className="spacer" />
        <Link href="/upload" className="button">Add photo</Link>
      </div>

      <div className="row" style={{ margin: "20px 0" }}>
        <select aria-label="Filter by category" value={categoryId} onChange={(e) => setCategoryId(e.target.value)} style={{ width: "auto" }}>
          <option value="">All categories</option>
          {groupCategories(categories).map(({ parent, leaves }) => (
            <optgroup key={parent.id} label={parent.name}>
              {leaves.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </optgroup>
          ))}
        </select>
        <select aria-label="Filter by availability" value={availability} onChange={(e) => setAvailability(e.target.value as Availability | "")} style={{ width: "auto" }}>
          <option value="">Any availability</option>
          {Object.entries(AVAILABILITY).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <AddByHand categories={categories} onAdded={(i) => setItems((all) => [i, ...(all ?? [])])} />
      </div>

      {error && <p className="notice error" role="alert">{error}</p>}
      {items?.length === 0 && (
        <div className="panel">
          <p style={{ margin: 0 }}>
            {availability || categoryId ? "No garments match these filters." : <>Your wardrobe is empty. <Link href="/upload">Add a photo</Link> of some clothes to start.</>}
          </p>
        </div>
      )}

      <div className="grid">
        {items?.map((item) => (
          <Link key={item.id} href={`/wardrobe/${item.id}`} className="tile">
            <div className="tile-img"><ItemThumb item={item} /></div>
            <div className="tile-body">
              <h3>{item.title}</h3>
              <span className="muted small">
                {names[item.category_id] ?? ""}
                {item.availability_status !== "AVAILABLE" ? `, ${AVAILABILITY[item.availability_status].toLowerCase()}` : ""}
              </span>
            </div>
          </Link>
        ))}
      </div>
      {cursor && (
        <div className="row" style={{ marginTop: 24 }}>
          <button className="secondary" onClick={() => load(cursor)}>Show more</button>
        </div>
      )}
    </>
  );
}
