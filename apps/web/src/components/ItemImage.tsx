"use client";

import { API, Item } from "@/lib/api";

/** Best available picture for a garment: the clean generated image if its
 *  colour check passed, else the crop of the real photo, else a colour swatch. */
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
  return a.user?.primary_colour?.hex ?? a.ai?.primary_colour?.hex ?? undefined;
}

export function ItemThumb({ item }: { item: Item }) {
  const { src, generated } = itemImage(item);
  if (src) {
    return <img src={src} alt={generated ? `${item.title} (AI-generated product image)` : item.title} loading="lazy" />;
  }
  const colour = itemColour(item);
  return colour ? <span className="swatch" style={{ background: colour }} aria-hidden="true" /> : <span className="muted small">No photo</span>;
}
