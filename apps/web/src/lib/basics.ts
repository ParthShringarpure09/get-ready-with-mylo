import { api, Basic, json, Me } from "./api";

export type Fit = "men" | "women" | "mix";
export const FITS: { key: Fit; label: string }[] = [
  { key: "men", label: "Men" },
  { key: "women", label: "Women" },
  { key: "mix", label: "Mix" },
];

/** A sensible first wardrobe per list, for "Pick a starter set". */
export const STARTER: Record<Fit, string[]> = {
  men: [
    "crew-tee:white", "crew-tee:black", "crew-tee:grey", "oxford:white", "crew-jumper:navy",
    "hoodie:grey", "straight-jeans:mid-blue", "chinos:stone", "trainers:white",
  ],
  women: [
    "fitted-tee:white", "fitted-tee:black", "blouse:white", "cardigan:cream", "wide-jeans:light-blue",
    "midi-skirt:black", "tee-dress:black", "trainers:white", "tote:black",
  ],
  mix: [
    "crew-tee:white", "crew-tee:black", "hoodie:grey", "crew-jumper:navy", "straight-jeans:mid-blue",
    "joggers:grey", "denim-jacket:mid-blue", "trainers:white",
  ],
};

export const pickKey = (basic: string, colour: string) => `${basic}:${colour}`;

export function shownFor(fit: Fit, basics: Basic[]): Basic[] {
  return fit === "mix" ? basics : basics.filter((b) => b.fit === fit || b.fit === "unisex");
}

export function savedFit(me: Me | null): Fit {
  const f = me?.profile?.settings?.basics_fit;
  return f === "men" || f === "women" || f === "mix" ? f : "mix";
}

/** Remember the choice on the profile (best effort). */
export async function saveFit(me: Me | null, fit: Fit) {
  const settings = { ...(me?.profile?.settings ?? {}), basics_fit: fit };
  await api("/me/profile", { method: "PATCH", body: json({ settings }) }).catch(() => {});
}

export async function addPicks(keys: Iterable<string>) {
  const picks = [...keys].map((k) => { const [key, colour] = k.split(":"); return { key, colour }; });
  return api<{ added: import("./api").Item[]; skipped: number }>("/wardrobe/basics", {
    method: "POST", body: json({ picks }),
  });
}

/** Drawing for a garment added without a photo, by leaf category (matches the API). */
export const KIND_BY_CATEGORY: Record<string, string> = {
  "T-shirts": "tshirt", "Shirts": "shirt", "Polo shirts": "polo", "Knitwear": "jumper",
  "Sweatshirts and hoodies": "hoodie", "Trousers": "trousers", "Jeans": "jeans", "Shorts": "shorts",
  "Skirts": "skirt", "Suit jackets and blazers": "coat", "Suit trousers": "trousers",
  "Dresses": "dress-tee", "Coats": "coat", "Jackets": "jacket", "Formal shoes": "shoes",
  "Trainers": "trainers", "Boots": "boots", "Sandals": "sandals", "Belts": "belt", "Bags": "tote",
  "Tops and blouses": "shirt", "Heels": "shoes",
};
