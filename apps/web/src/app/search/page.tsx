"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, ApiError, AVAILABILITY, Availability, Category, Item, json } from "@/lib/api";
import { ItemThumb } from "@/components/ItemImage";

interface Hit { item: Item; score: number; signals: Record<string, number> }
interface Result { results: Hit[]; semantic_used: boolean; notes: string[] }

const SIGNAL: Record<string, string> = {
  keyword: "words",
  semantic: "meaning",
  similar: "looks similar",
};

export default function SearchPage() {
  const [query, setQuery] = useState("");
  const [onlyAvailable, setOnlyAvailable] = useState(true);
  const [result, setResult] = useState<Result | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { api<Category[]>("/categories").then(setCategories).catch(() => {}); }, []);
  const names = Object.fromEntries(categories.map((c) => [c.id, c.name]));

  async function run(body: Record<string, unknown>) {
    setBusy(true);
    setError(null);
    try {
      const filters = onlyAvailable ? { availability_status: ["AVAILABLE" as Availability] } : {};
      setResult(await api<Result>("/search", { method: "POST", body: json({ ...body, filters, limit: 24 }) }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Search failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>Search</h1>
      <p className="lede">Describe what you're looking for, like “something navy for a wedding” or “warm knit for the weekend”.</p>
      <form className="row" onSubmit={(e) => { e.preventDefault(); if (query.trim()) run({ query }); }}>
        <input type="search" aria-label="Search your wardrobe" value={query} onChange={(e) => setQuery(e.target.value)}
               placeholder="Search your wardrobe" style={{ flex: "1 1 320px" }} />
        <button type="submit" disabled={busy || !query.trim()}>{busy ? "Searching…" : "Search"}</button>
        <label className="check" style={{ margin: 0 }}>
          <input type="checkbox" checked={onlyAvailable} onChange={(e) => setOnlyAvailable(e.target.checked)} />
          <span>{AVAILABILITY.AVAILABLE} only</span>
        </label>
      </form>

      {error && <p className="notice error" role="alert" style={{ marginTop: 16 }}>{error}</p>}
      {result?.notes.map((n) => <p key={n} className="notice warn small" style={{ marginTop: 16 }}>{n}</p>)}
      {result && result.results.length === 0 && <p className="muted" style={{ marginTop: 20 }}>Nothing in your wardrobe matches that.</p>}

      <div className="grid" style={{ marginTop: 24 }}>
        {result?.results.map(({ item, signals }) => (
          <div key={item.id}>
            <Link href={`/wardrobe/${item.id}`} className="tile">
              <div className="tile-img"><ItemThumb item={item} /></div>
              <div className="tile-body">
                <h3>{item.title}</h3>
                <span className="muted small">{names[item.category_id]}</span>
              </div>
            </Link>
            <p className="small muted" style={{ margin: "4px 2px 0" }}>
              Matched on {Object.keys(signals).map((s) => SIGNAL[s] ?? s).join(" and ")}.{" "}
              <button className="link-button small" onClick={() => run({ like_item_id: item.id })}>More like this</button>
            </p>
          </div>
        ))}
      </div>
    </>
  );
}
