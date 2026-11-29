"use client";

import Link from "next/link";
import { API, AVAILABILITY, Item } from "@/lib/api";
import { Hanger } from "./Icons";

/** Best available picture for a garment: the clean generated image if its
 *  colour check passed, else the crop of the real photo, else none. */
export function itemImage(item: Item): { src: string | null; generated: boolean } {
  const rec = item.attributes?.reconstruction;
  if (rec?.status === "COMPLETED" && rec?.fidelity?.status === "pass") {
    return { src: `${API}/wardrobe/items/${item.id}/image?variant=generated`, generated: true };
  }
  if (item.source === "PHOTO_CAPTURE") {
    return { src: `${API}/wardrobe/items/${item.id}/image`, generated: false };
  }
  return { src: null, generated: false };
}

export function itemColour(item: Item): string | undefined {
  const a = item.attributes ?? {};
  return a.user?.primary_colour?.hex ?? a.ai?.primary_colour?.hex ?? a.primary_colour?.hex ?? undefined;
}

function rgb(hex: string): [number, number, number] | null {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return null;
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/** A pale field of the garment's colour, with a hanger drawn in the colour itself
 *  (darkened when the colour is too light to see). */
export function SwatchField({ hex }: { hex?: string }) {
  const c = hex ? rgb(hex) : null;
  if (!c) {
    return <div className="swatch-field" style={{ color: "var(--thread-2)" }}><Hanger strokeWidth={1.2} /></div>;
  }
  const mix = (t: number) => `rgb(${c.map((v) => Math.round(v + (255 - v) * t)).join(",")})`;
  const lum = (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255;
  const ink = lum > 0.78 ? `rgb(${c.map((v) => Math.round(v * 0.62)).join(",")})` : hex;
  return (
    <div className="swatch-field" style={{ background: mix(0.82), color: ink }}>
      <Hanger strokeWidth={1.2} />
    </div>
  );
}

export function ItemPicture({ item, eager = false }: { item: Item; eager?: boolean }) {
  const { src, generated } = itemImage(item);
  if (!src) return <SwatchField hex={itemColour(item)} />;
  return (
    <img
      src={src}
      className={generated ? undefined : "photo"}
      alt={generated ? `${item.title}, AI-generated product image` : `${item.title}, from your photo`}
      loading={eager ? "eager" : "lazy"}
    />
  );
}

export function ItemTile({ item, category, footer }: { item: Item; category?: string; footer?: React.ReactNode }) {
  const away = item.availability_status !== "AVAILABLE";
  return (
    <div>
      <Link href={`/wardrobe/${item.id}`} className="tile">
        <div className="tile-img">
          {away && <span className="tile-flag">{AVAILABILITY[item.availability_status]}</span>}
          <ItemPicture item={item} />
        </div>
        <div className="tile-body">
          <span className="tile-title">{item.title}</span>
          {category && <span className="tile-meta">{category}</span>}
        </div>
      </Link>
      {footer}
    </div>
  );
}

export function TileSkeletons({ count = 10 }: { count?: number }) {
  return (
    <div className="grid" aria-hidden="true">
      {Array.from({ length: count }, (_, i) => (
        <div key={i}>
          <div className="skeleton" style={{ aspectRatio: "4 / 5" }} />
          <div className="skeleton" style={{ height: 14, width: "70%", marginTop: 12, borderRadius: 4 }} />
          <div className="skeleton" style={{ height: 11, width: "40%", marginTop: 8, borderRadius: 4 }} />
        </div>
      ))}
    </div>
  );
}
