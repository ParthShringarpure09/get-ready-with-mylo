"use client";

// The outfit on a fixed mannequin: your own garments, layered like a paper
// doll (trousers, shoes, top, a layer, belt, coat, bag). A garment with a
// Mylo product image is cut out of its white background in the browser and
// shows as itself; anything else is drawn as its illustration in its colour.

import { useEffect, useState } from "react";
import { Item } from "@/lib/api";
import { OutfitSlot } from "@/lib/stylist";
import { basicArt, itemColour, itemImage } from "../ItemImage";
import { GarmentArt } from "../GarmentArt";

// Boxes on a 200 x 480 figure: [left, top, width, height].
type Box = [number, number, number, number];
const W = 200, H = 480;

// Cut-out pictures are trimmed to the garment, so they fit their box
// (centred, from the top; shoes sit on the floor).
const PHOTO_BOX: Record<string, Box> = {
  top: [32, 76, 136, 150], layer: [30, 74, 140, 156], one_piece: [38, 76, 124, 330],
  bottom: [55, 184, 90, 252], outer: [24, 70, 152, 262], shoes: [58, 418, 84, 56],
  bag: [146, 226, 52, 72], belt: [70, 176, 60, 22],
};
// Illustrations are drawn in a 100 x 100 square; these boxes line their
// shapes up with the figure (some are stretched to the body's length).
const ART_BOX: Record<string, { box: Box; stretch?: boolean }> = {
  top: { box: [25, 62, 150, 150] },
  layer: { box: [23, 60, 154, 154] },
  outer: { box: [20, 66, 160, 196], stretch: true },
  "outer-long": { box: [20, 66, 160, 276], stretch: true },
  one_piece: { box: [25, 62, 150, 300], stretch: true },
  bottom: { box: [30, 168, 140, 284], stretch: true },
  "bottom-short": { box: [32, 168, 136, 120], stretch: true },
  "bottom-skirt": { box: [36, 168, 128, 170], stretch: true },
  bag: { box: [146, 226, 54, 70] },
  belt: { box: [66, 170, 68, 34] },
};

// Illustration for a category, for garments with no cut-out picture.
const ART_KIND: Record<string, string> = {
  "T-shirts": "tshirt", Shirts: "shirt", "Polo shirts": "polo", "Tops and blouses": "blouse",
  Knitwear: "jumper", "Sweatshirts and hoodies": "sweatshirt", Waistcoats: "jacket",
  Trousers: "trousers", "Suit trousers": "trousers", Jeans: "jeans", Shorts: "shorts", Skirts: "skirt",
  Dresses: "dress-tee", Jumpsuits: "dress-tee", Coats: "coat", Jackets: "jacket",
  "Suit jackets and blazers": "jacket", "Formal shoes": "shoes", Heels: "shoes", Trainers: "trainers",
  Boots: "boots", Sandals: "sandals", Bags: "tote", Belts: "belt",
};
const LONG = new Set(["coat", "trench"]);
const SHORT = new Set(["shorts", "skirt-mini"]);

function artKind(slot: OutfitSlot, item?: Item): string | null {
  const own = item && basicArt(item)?.kind;
  if (own) return own;
  const kind = ART_KIND[slot.category];
  if (kind === "blouse" && /cami|vest|strap/i.test(slot.title)) return "cami";
  return kind ?? null;
}

// --- cutting a product picture out of its white background ---------------

const cutCache = new Map<string, Promise<string | null>>();

/** Clear the white background (flood fill from the edges, so a white shirt
 *  keeps its white), soften the rim, and trim to the garment. */
function cutOut(src: string): Promise<string | null> {
  const hit = cutCache.get(src);
  if (hit) return hit;
  const job = new Promise<string | null>((resolve) => {
    const img = new Image();
    img.decoding = "async";
    img.onerror = () => resolve(null);
    img.onload = () => {
      try {
        const scale = Math.min(1, 1024 / Math.max(img.naturalWidth, img.naturalHeight));
        const w = Math.max(1, Math.round(img.naturalWidth * scale));
        const h = Math.max(1, Math.round(img.naturalHeight * scale));
        const c = document.createElement("canvas");
        c.width = w; c.height = h;
        const ctx = c.getContext("2d", { willReadFrequently: true });
        if (!ctx) return resolve(null);
        ctx.drawImage(img, 0, 0, w, h);
        const data = ctx.getImageData(0, 0, w, h);
        const px = data.data;
        const white = (i: number, min: number) => {
          const r = px[i], g = px[i + 1], b = px[i + 2];
          return r >= min && g >= min && b >= min && Math.max(r, g, b) - Math.min(r, g, b) <= 14;
        };
        const seen = new Uint8Array(w * h);
        const stack: number[] = [];
        for (let x = 0; x < w; x++) stack.push(x, (h - 1) * w + x);
        for (let y = 0; y < h; y++) stack.push(y * w, y * w + w - 1);
        while (stack.length) {
          const p = stack.pop()!;
          if (seen[p] || !white(p * 4, 238)) continue;
          seen[p] = 1;
          px[p * 4 + 3] = 0;
          const x = p % w, y = (p - x) / w;
          if (x > 0) stack.push(p - 1);
          if (x < w - 1) stack.push(p + 1);
          if (y > 0) stack.push(p - w);
          if (y < h - 1) stack.push(p + w);
        }
        // Soften the rim: pale pixels touching the cleared background.
        let x0 = w, y0 = h, x1 = -1, y1 = -1;
        for (let y = 0; y < h; y++) {
          for (let x = 0; x < w; x++) {
            const p = y * w + x;
            if (seen[p]) continue;
            const edge = (x > 0 && seen[p - 1]) || (x < w - 1 && seen[p + 1]) || (y > 0 && seen[p - w]) || (y < h - 1 && seen[p + w]);
            if (edge && white(p * 4, 222)) px[p * 4 + 3] = 110;
            if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
          }
        }
        if (x1 < 0) return resolve(null);  // nothing left: not a usable cut-out
        ctx.putImageData(data, 0, 0);
        const out = document.createElement("canvas");
        out.width = x1 - x0 + 1; out.height = y1 - y0 + 1;
        out.getContext("2d")!.drawImage(c, x0, y0, out.width, out.height, 0, 0, out.width, out.height);
        resolve(out.toDataURL("image/png"));
      } catch { resolve(null); }  // e.g. a picture the browser won't let us read
    };
    img.src = src;
  });
  cutCache.set(src, job);
  return job;
}

function useCutOut(src: string | null): string | null | undefined {
  const [url, setUrl] = useState<string | null | undefined>(src ? undefined : null);
  useEffect(() => {
    if (!src) { setUrl(null); return; }
    let live = true;
    cutOut(src).then((u) => { if (live) setUrl(u); });
    return () => { live = false; };
  }, [src]);
  return url;  // undefined: still cutting; null: draw the illustration
}

// --- the figure ----------------------------------------------------------

function pct([l, t, w, h]: Box): React.CSSProperties {
  return { left: `${(l / W) * 100}%`, top: `${(t / H) * 100}%`, width: `${(w / W) * 100}%`, height: `${(h / H) * 100}%` };
}

function Figure() {
  return (
    <svg className="mq-figure" viewBox={`0 0 ${W} ${H}`} aria-hidden="true">
      <ellipse cx="100" cy="474" rx="58" ry="5" fill="rgba(80,55,40,.10)" />
      <g fill="#ece4de" stroke="#ddd1c8" strokeWidth="1.4" strokeLinejoin="round">
        <path d="M58 92 Q46 96 45 114 L41 250 Q41 262 49 262 Q56 262 56 250 L60 130" />
        <path d="M142 92 Q154 96 155 114 L159 250 Q159 262 151 262 Q144 262 144 250 L140 130" />
        <path d="M92 58 H108 V76 Q130 78 142 88 Q148 94 146 112 L138 176 Q136 186 132 196 Q140 214 138 236
                 L132 330 L128 440 Q128 448 120 448 H106 L102 250 H98 L94 448 H80 Q72 448 72 440 L68 330
                 L62 236 Q60 214 68 196 Q64 186 62 176 L54 112 Q52 94 58 88 Q70 78 92 76 Z" />
        <ellipse cx="100" cy="34" rx="20" ry="25" />
        <path d="M78 448 H96 L97 462 H76 Q74 455 78 448 Z M104 448 H122 Q126 455 124 462 H103 Z" />
      </g>
    </svg>
  );
}

type Layer = { key: string; slot: OutfitSlot; item?: Item; role: string; z: number };

function Piece({ layer }: { layer: Layer }) {
  const { slot, item, role } = layer;
  const pic = item ? itemImage(item) : { src: null, generated: false };
  const cut = useCutOut(pic.generated && !(item && basicArt(item)) ? pic.src : null);
  const kind = artKind(slot, item);
  const hex = (item && itemColour(item)) || "#b9b2ad";

  if (cut) {
    const box = PHOTO_BOX[role] ?? PHOTO_BOX.top;
    return (
      <div className={`mq-layer mq-${role}`} style={{ ...pct(box), zIndex: layer.z }}>
        <img src={cut} alt="" draggable={false} />
      </div>
    );
  }
  if (cut === undefined || !kind) return null;  // still cutting, or nothing to draw
  if (role === "shoes") {
    return (
      <>
        <div className="mq-layer mq-shoe left" style={{ ...pct([52, 432, 50, 44]), zIndex: layer.z }}>
          <GarmentArt kind={kind} hex={hex} className="mq-art" />
        </div>
        <div className="mq-layer mq-shoe" style={{ ...pct([98, 432, 50, 44]), zIndex: layer.z }}>
          <GarmentArt kind={kind} hex={hex} className="mq-art" />
        </div>
      </>
    );
  }
  const key = role === "outer" && LONG.has(kind) ? "outer-long"
    : role === "bottom" && SHORT.has(kind) ? "bottom-short"
    : role === "bottom" && kind.startsWith("skirt") ? "bottom-skirt" : role;
  const spec = ART_BOX[key] ?? ART_BOX.top;
  return (
    <div className={`mq-layer mq-${role}`} style={{ ...pct(spec.box), zIndex: layer.z }}>
      <GarmentArt kind={kind} hex={hex} className="mq-art" stretch={spec.stretch} />
    </div>
  );
}

const Z: Record<string, number> = { bottom: 1, shoes: 2, one_piece: 3, top: 4, layer: 5, belt: 6, outer: 7, bag: 8 };

/** Which word to use for the outer layer ("coat", "blazer", "jacket"). */
export function outerWord(slots: OutfitSlot[]): string {
  const coat = slots.find((s) => s.slot === "outer" && !s.missing);
  return !coat ? "" : coat.category === "Coats" ? "coat"
    : coat.category === "Suit jackets and blazers" ? "blazer" : "jacket";
}

export function Mannequin({ slots, items, label, coatOn: coatOnProp, onCoat, focus, onOpen, large = false, bare = false }: {
  slots: OutfitSlot[]; items: Record<string, Item>; label?: string;
  /** Shared jacket state (the card and its larger view stay in step). */
  coatOn?: boolean; onCoat?: (on: boolean) => void;
  /** Spotlight one garment: the others fade back. */
  focus?: string | null;
  /** Make the figure a button that opens the larger view. */
  onOpen?: () => void;
  large?: boolean;
  /** Leave out the jacket button (the larger view has its own). */
  bare?: boolean;
}) {
  const [coatOnOwn, setCoatOnOwn] = useState(true);
  const coatOn = coatOnProp ?? coatOnOwn;
  const setCoat = (v: boolean) => { setCoatOnOwn(v); onCoat?.(v); };
  const worn = slots.filter((s) => !s.missing);
  const tops = worn.filter((s) => s.slot === "top");
  const layers: Layer[] = [];
  for (const s of worn) {
    let role: string = s.slot;
    if (s.slot === "top" && tops.length > 1 && s.item_id === tops[tops.length - 1].item_id) role = "layer";
    if (s.slot === "accessory") {
      if (s.category !== "Belts") continue;  // jewellery and the like are too small to draw
      role = "belt";
    }
    layers.push({ key: s.item_id, slot: s, item: items[s.item_id], role, z: Z[role] ?? 4 });
  }
  const word = outerWord(slots);
  const shown = layers.filter((l) => coatOn || l.role !== "outer");
  const lit = focus && shown.some((l) => l.key === focus) ? focus : null;
  const stage = (
    <div className={`mq-stage${lit ? " spotlit" : ""}`}>
      <Figure />
      {shown.map((l) => (
        <div key={l.key} style={{ zIndex: l.z }} className={`mq-piece${lit && l.key !== lit ? " dim" : ""}${lit === l.key ? " lit" : ""}`}>
          <Piece layer={l} />
        </div>
      ))}
    </div>
  );
  return (
    <figure className={`mq${large ? " mq-large" : ""}`} aria-label={label ? `${label} on a mannequin` : "The outfit on a mannequin"}>
      {onOpen ? (
        <button type="button" className="mq-open" onClick={onOpen} aria-label="View the outfit larger" title="View larger">
          {stage}
          <span className="mq-open-badge" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <path d="M14 4h6v6M10 20H4v-6M20 4l-6.5 6.5M4 20l6.5-6.5" />
            </svg>
          </span>
        </button>
      ) : stage}
      {word && !bare && (
        <button type="button" className="mq-toggle" onClick={() => setCoat(!coatOn)}>
          {coatOn ? `Take the ${word} off` : `Put the ${word} on`}
        </button>
      )}
    </figure>
  );
}
