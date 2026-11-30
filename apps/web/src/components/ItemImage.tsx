"use client";

import { API, Item } from "@/lib/api";
import { Hanger } from "./Icons";
import { GarmentArt } from "./GarmentArt";

/** Best available picture for a garment: the clean generated image if its
 *  colour check passed, else the crop of the real photo, else a colour swatch. */
export function itemImage(item: Item): { src: string | null; generated: boolean } {
  const rec = item.attributes?.reconstruction;
  // Always show the product image once it exists. If its colour check didn't
  // pass, the garment's page says so next to the image (and offers the photo).
  if (rec?.status === "COMPLETED") {
    return { src: `${API}/wardrobe/items/${item.id}/image?variant=generated`, generated: true };
  }
  if (item.source === "PHOTO_CAPTURE") {
    return { src: `${API}/wardrobe/items/${item.id}/image`, generated: false };
  }
  return { src: null, generated: false };
}

export function itemColour(item: Item): string | undefined {
  const a = item.attributes ?? {};
  return a.user?.primary_colour?.hex ?? a.ai?.primary_colour?.hex ?? FAMILY_HEX[item.colour_families?.[0]] ?? undefined;
}

/** Display colour for each colour family (dots, placeholders). */
export const FAMILY_HEX: Record<string, string> = {
  black: "#161616", white: "#f7f7f5", cream: "#efe6d2", beige: "#d8c3a5", brown: "#6b4226", grey: "#9a9ca1",
  navy: "#1f2a44", blue: "#3d6bb0", teal: "#1f7a7a", green: "#2e7d32", olive: "#5d6152", yellow: "#e8c547",
  orange: "#e07b28", red: "#c0392b", burgundy: "#6d1f2b", pink: "#e8a0b4", purple: "#6a4c93",
  gold: "#c9a14a", silver: "#b8bcc2",
};

/** A garment with no picture: a pale field of its colour with a hanger. */
export function SwatchField({ hex }: { hex?: string }) {
  const m = hex && /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return <div className="swatch-field" style={{ color: "var(--subtle)" }}><Hanger strokeWidth={1.3} /></div>;
  const n = parseInt(m[1], 16);
  const c = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  const tint = `rgb(${c.map((v) => Math.round(v + (255 - v) * 0.84)).join(",")})`;
  const lum = (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255;
  const ink = lum > 0.78 ? `rgb(${c.map((v) => Math.round(v * 0.6)).join(",")})` : `#${m[1]}`;
  return <div className="swatch-field" style={{ background: tint, color: ink }}><Hanger strokeWidth={1.3} /></div>;
}

/** Basics (ticked, not photographed) are drawn: their kind and colour. */
export function basicArt(item: Item): { kind: string; hex: string } | null {
  const kind = item.attributes?.basic_kind ?? item.attributes?.art_kind;
  const hex = itemColour(item);
  return typeof kind === "string" && hex ? { kind, hex } : null;
}

export function ItemThumb({ item }: { item: Item }) {
  const art = basicArt(item);
  if (art) return <GarmentArt kind={art.kind} hex={art.hex} />;
  const { src, generated } = itemImage(item);
  if (src) {
    return (
      <img src={src} className={generated ? undefined : "photo"} loading="lazy"
           alt={generated ? `${item.title} (product image made by Mylo)` : item.title} />
    );
  }
  return <SwatchField hex={itemColour(item)} />;
}
