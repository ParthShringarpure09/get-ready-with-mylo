"use client";

// "Your Wardrobe, Reimagined": a window onto the real wardrobe — the first
// few garments (Mylo's product images where they exist) and the true count.

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, Item } from "@/lib/api";
import { onWardrobeChanged } from "@/lib/events";
import { ArrowRight, Plus, Tee } from "../Icons";
import { ItemThumb } from "../ItemImage";
import { useMylo } from "../Assistant";
import { Reveal } from "./Reveal";

interface Page { items: Item[]; next_cursor: string | null }

async function loadWardrobe(): Promise<{ items: Item[]; total: number }> {
  const all: Item[] = [];
  let cursor: string | null = null;
  do {
    const q = new URLSearchParams({ limit: "100" });
    if (cursor) q.set("cursor", cursor);
    const page: Page = await api<Page>(`/wardrobe/items?${q}`);
    all.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor);
  const live = all.filter((i) => i.availability_status !== "RETIRED");
  return { items: live, total: live.length };
}

export function WardrobePreview() {
  const { setDialog } = useMylo();
  const [data, setData] = useState<{ items: Item[]; total: number } | null>(null);

  useEffect(() => {
    const load = () => loadWardrobe().then(setData).catch(() => setData({ items: [], total: 0 }));
    load();
    return onWardrobeChanged(load);
  }, []);

  // Pictures first: they show the wardrobe best.
  const shown = data
    ? [...data.items].sort((a, b) => Number(b.source === "PHOTO_CAPTURE") - Number(a.source === "PHOTO_CAPTURE")).slice(0, 4)
    : [];

  return (
    <Reveal className="hsec hsec-wardrobe" id="wardrobe-preview">
      <div className="hsec-visual wp">
        <span className="wp-count"><Tee size={17} />
          {data === null ? "Loading…" : `${data.total} ${data.total === 1 ? "item" : "items"}`}
        </span>
        {data && data.total === 0 ? (
          <div className="wp-empty">
            <p>Your wardrobe is empty for now.</p>
            <button className="hsec-btn" onClick={() => setDialog("photo")}><Plus size={17} /> Add your first photos</button>
          </div>
        ) : (
          <div className="wp-row">
            {(data ? shown : Array.from({ length: 4 }, () => null)).map((item, i) => (
              item ? (
                <Link key={item.id} href={`/wardrobe/${item.id}`} className="wp-card" style={{ "--i": i } as React.CSSProperties}>
                  <ItemThumb item={item} />
                  <span className="visually-hidden">{item.title}</span>
                </Link>
              ) : <span key={i} className="wp-card skeleton" />
            ))}
          </div>
        )}
      </div>
      <div className="hsec-copy">
        <p className="hsec-eyebrow">Your wardrobe</p>
        <h2>Your Wardrobe,<br />Reimagined</h2>
        <p>A smart, visual wardrobe that understands your clothes, keeps them organised, and makes styling effortless.</p>
        <Link href="/wardrobe" className="hsec-link">Open your wardrobe <ArrowRight size={17} /></Link>
      </div>
    </Reveal>
  );
}
