"use client";

import { useEffect, useState } from "react";
import { api, ApiError, Availability, Category, Item, json } from "@/lib/api";
import { ItemTile, TileSkeletons } from "@/components/ItemImage";
import { Alert, Search as SearchIcon, Similar } from "@/components/Icons";

interface Hit { item: Item; score: number; signals: Record<string, number> }
interface Result { results: Hit[]; semantic_used: boolean; notes: string[] }

const SIGNAL: Record<string, string> = { keyword: "words", semantic: "meaning", similar: "looks" };
const EXAMPLES = ["something navy for a wedding", "warm knit for the weekend", "smart shoes", "summer holiday"];

export default function SearchPage() {
  const [query, setQuery] = useState("");
  const [label, setLabel] = useState<string | null>(null);
  const [onlyAvailable, setOnlyAvailable] = useState(true);
  const [result, setResult] = useState<Result | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { api<Category[]>("/categories").then(setCategories).catch(() => {}); }, []);
  const names = Object.fromEntries(categories.map((c) => [c.id, c.name]));

  async function run(body: Record<string, unknown>, what: string) {
    setBusy(true);
    setError(null);
    setLabel(what);
    try {
      const filters = onlyAvailable ? { availability_status: ["AVAILABLE" as Availability] } : {};
      setResult(await api<Result>("/search", { method: "POST", body: json({ ...body, filters, limit: 24 }) }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Search failed.");
    } finally {
      setBusy(false);
    }
  }

  const search = (q: string) => { setQuery(q); if (q.trim()) run({ query: q.trim() }, `“${q.trim()}”`); };

  return (
    <>
      <title>Search · Mylo</title>
      <div className="head"><h1>Search</h1></div>

      <form onSubmit={(e) => { e.preventDefault(); search(query); }} className="stack">
        <div className="searchbox">
          <SearchIcon size={20} />
          <input type="search" aria-label="Search your wardrobe" value={query} onChange={(e) => setQuery(e.target.value)}
                 placeholder="Describe what you're looking for" />
          <button type="submit" className="btn" disabled={busy || !query.trim()}>{busy ? "Searching…" : "Search"}</button>
        </div>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div className="chips" aria-label="Example searches">
            {EXAMPLES.map((ex) => (
              <button key={ex} type="button" className="chip" onClick={() => search(ex)}>{ex}</button>
            ))}
          </div>
          <label className="check" style={{ alignItems: "center" }}>
            <input type="checkbox" checked={onlyAvailable} onChange={(e) => setOnlyAvailable(e.target.checked)} />
            <span>Available only</span>
          </label>
        </div>
      </form>

      <div style={{ marginTop: 32 }}>
        {error && <p className="notice error" role="alert"><Alert size={18} />{error}</p>}
        {busy && !result && <TileSkeletons count={5} />}
        {result && (
          <div className="row" style={{ marginBottom: 20 }}>
            <h2 style={{ fontSize: "var(--t-m)" }}>
              {result.results.length === 0 ? `Nothing matches ${label}` : `${result.results.length} for ${label}`}
            </h2>
            <span className="spacer" />
            {!result.semantic_used && <span className="xsmall faint">Matching on words only right now</span>}
          </div>
        )}
        {result && result.results.length > 0 && (
          <div className="grid">
            {result.results.map(({ item, signals }) => (
              <ItemTile
                key={item.id}
                item={item}
                category={names[item.category_id]}
                footer={
                  <div className="match">
                    <span className="why">Matched on {Object.keys(signals).map((s) => SIGNAL[s] ?? s).join(" and ")}</span>
                    <button className="btn ghost sm" style={{ height: 26, padding: "0 8px" }}
                            onClick={() => run({ like_item_id: item.id }, `things like “${item.title}”`)}>
                      <Similar size={14} /> Similar
                    </button>
                  </div>
                }
              />
            ))}
          </div>
        )}
      </div>
    </>
  );
}
