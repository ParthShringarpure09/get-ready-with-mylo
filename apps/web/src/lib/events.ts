// One signal for "the wardrobe changed" (garment added, edited or deleted,
// from any screen or from Mylo). Screens that show garments listen and
// re-read from the API, so the database stays the single source of truth.

const EVENT = "mylo:wardrobe-changed";

export function notifyWardrobeChanged() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(EVENT));
}

export function onWardrobeChanged(fn: () => void): () => void {
  window.addEventListener(EVENT, fn);
  return () => window.removeEventListener(EVENT, fn);
}
