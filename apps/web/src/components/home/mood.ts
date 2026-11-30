// Lets anything on the homepage tell Mylo what to do ("think" while you look
// at a card, "wave" to say hello again) without threading props everywhere.

export type Mood = "idle" | "wave" | "think";
const EVENT = "mylo:mood";

export function setMood(mood: Mood) {
  window.dispatchEvent(new CustomEvent<Mood>(EVENT, { detail: mood }));
}

export function onMood(fn: (mood: Mood) => void): () => void {
  const handler = (e: Event) => fn((e as CustomEvent<Mood>).detail);
  window.addEventListener(EVENT, handler);
  return () => window.removeEventListener(EVENT, handler);
}
