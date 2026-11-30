"use client";

// Mylo's shared state, above every page: the conversation, background photo
// processing, and a live view of the garments the conversation mentions.
//
// The database is the source of truth. Cards never trust what they stored
// earlier: garment rows show "Added" only while the API says the garment
// exists, and every change anywhere fires `notifyWardrobeChanged`, which
// makes the conversation and the wardrobe grid re-read.

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, ApiError, Category, Item, Job, json } from "@/lib/api";
import { notifyWardrobeChanged, onWardrobeChanged } from "@/lib/events";
import { useSession } from "./Session";

export interface ReceiptLine {
  name: string;
  category: string;
  category_id: string;
  colour_name: string | null;
  colour_hex: string | null;
  size: string | null;
  quantity: number;
  price: number | null;
  currency: string | null;
}
export interface Reading { store: string | null; purchase_date: string | null; lines: ReceiptLine[] }

export interface PhotoEntry {
  name: string;
  thumb?: string;
  jobId?: string;
  uploadId?: string;
  seenBefore?: boolean; // the same photo was uploaded earlier
  error?: string;
}

export type Card =
  | { kind: "photos"; photos: PhotoEntry[]; added?: string[] }
  | { kind: "review"; ids?: string[]; added?: string[] }
  | { kind: "receipt"; state: "reading" | "ready" | "added" | "error"; reading?: Reading; error?: string; addedIds?: string[] }
  | { kind: "consent"; next: "photo" | "receipt"; done?: boolean }
  | { kind: "removal"; ids: string[]; state?: "done" | "kept"; removed?: string[]; failed?: string[] };

export interface Msg {
  id: string;
  role: "user" | "assistant";
  content: string;
  garments?: Item[]; // as returned at the time; shown through the live `items` map
  error?: boolean;
  card?: Card;
  images?: string[]; // small data-URL thumbnails of photos the user sent
}

interface ChatOut { reply: string; garments: Item[]; pending_removal: Item[]; wardrobe_changed: boolean }

export type Dialog = "photo" | "basics" | null;
const DONE: Job["status"][] = ["COMPLETED", "FAILED"];

interface Hub {
  open: boolean;
  setOpen: (o: boolean) => void;
  messages: Msg[];
  busy: boolean;
  send: (text: string) => void;
  retry: () => void;
  reset: () => void;
  patchCard: (id: string, card: Partial<Card>) => void;
  pickPhoto: () => void;
  pickReceipt: () => void;
  showReview: () => void;
  uploadPhotos: (files: File[]) => void;
  agree: (next: "photo" | "receipt", msgId: string) => void;
  dialog: Dialog;
  setDialog: (d: Dialog) => void;
  categories: Record<string, string>;
  pending: number;
  /** Live garments: Item if it exists now, null if it's gone, undefined if not checked yet. */
  items: Record<string, Item | null>;
  jobs: Record<string, Job>;
  processing: boolean;
  notice: string | null;
  clearNotice: () => void;
  /** Open the wardrobe chat (from the homepage: on the Wardrobe page). */
  openWardrobeChat: () => void;
}

const HubContext = createContext<Hub | null>(null);
export function useMylo(): Hub {
  const h = useContext(HubContext);
  if (!h) throw new Error("useMylo outside MyloProvider");
  return h;
}
/** For pages that can also render signed out (no hub yet). */
export function useMyloOptional(): Hub | null {
  return useContext(HubContext);
}

const HISTORY = 12; // text messages sent with each question; nothing is stored on the server
const MAX_PHOTOS = 10;
const chatKey = (userId: string) => `mylo-chat:${userId}`;
const newId = () => Math.random().toString(36).slice(2, 10);

/** Forget every per-session Mylo state (chat, greeting): used on sign-out. */
export function clearMyloSession() {
  try {
    Object.keys(sessionStorage).filter((k) => k.startsWith("mylo-")).forEach((k) => sessionStorage.removeItem(k));
  } catch { /* private mode */ }
}

function loadChat(userId: string | undefined): Msg[] {
  if (!userId) return [];
  try {
    const saved = JSON.parse(sessionStorage.getItem(chatKey(userId)) ?? "[]");
    return Array.isArray(saved) ? saved.filter((m) => m && typeof m.id === "string") : [];
  } catch {
    return [];
  }
}

/** A small JPEG thumbnail for the conversation (survives a reload, unlike object URLs). */
export async function thumbnail(file: File, side = 240): Promise<string | undefined> {
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, side / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d")?.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.72);
  } catch {
    return undefined; // HEIC and friends: no preview, the upload still works
  }
}

/** Every garment id the conversation refers to (to check they still exist). */
function referencedIds(messages: Msg[]): string[] {
  const ids = new Set<string>();
  for (const m of messages) {
    m.garments?.forEach((g) => ids.add(g.id));
    if (m.card?.kind === "removal") m.card.ids.forEach((i) => ids.add(i));
    if (m.card?.kind === "receipt") m.card.addedIds?.forEach((i) => ids.add(i));
  }
  return [...ids];
}

function jobIdsOf(messages: Msg[]): string[] {
  return messages.flatMap((m) => (m.card?.kind === "photos" ? m.card.photos.map((p) => p.jobId).filter(Boolean) as string[] : []));
}

// Plain commands typed into the chat run the matching action instead of a model call.
const COMMANDS: [RegExp, "photo" | "receipt" | "basics" | "review"][] = [
  [/^(add|upload|scan|take)\b.*\b(photo|picture|pic|image|clothes|garments)s?\b/i, "photo"],
  [/^(add|upload|scan|read)\b.*\breceipts?\b/i, "receipt"],
  [/^(add |open |show )?(my )?basic( wardrobe|s)?\b/i, "basics"],
  [/^(review|check)( (my )?(garments|photos|captures|review))?\s*$/i, "review"],
];

export function MyloProvider({ children }: { children: React.ReactNode }) {
  const { me, refresh } = useSession();
  const userId = me?.user.id;
  const [open, setOpenState] = useState(false);
  const [messages, setMessages] = useState<Msg[]>(() => loadChat(userId));
  const [busy, setBusy] = useState(false);
  const [categories, setCategories] = useState<Record<string, string>>({});
  const [pending, setPending] = useState(0);
  const [items, setItems] = useState<Record<string, Item | null>>({});
  const [jobs, setJobs] = useState<Record<string, Job>>({});
  const [uploading, setUploading] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [dialog, setDialog] = useState<Dialog>(null);
  const photoInput = useRef<HTMLInputElement>(null);
  const receiptInput = useRef<HTMLInputElement>(null);
  const messagesRef = useRef(messages);
  messagesRef.current = messages;
  const openRef = useRef(open);
  openRef.current = open;
  const consented = me?.profile?.settings?.ai_processing_consent === true;

  const setOpen = useCallback((o: boolean) => { setOpenState(o); if (o) setNotice(null); }, []);

  // The homepage's Mylo is the guide, not this chat. Wardrobe work started
  // there (adding photos, a receipt, review) carries on on the Wardrobe page.
  const router = useRouter();
  const pathname = usePathname();
  const pathRef = useRef(pathname);
  pathRef.current = pathname;
  const keepOpen = useRef(false);
  const openWardrobeChat = useCallback(() => {
    if (pathRef.current === "/") { keepOpen.current = true; router.push("/wardrobe"); }
    setOpen(true);
  }, [router, setOpen]);
  // Moving between the homepage (guide) and the rest (wardrobe chat) closes
  // whichever was open, unless the move was to continue wardrobe work.
  const wasHome = useRef(pathname === "/");
  useEffect(() => {
    const isHome = pathname === "/";
    if (isHome !== wasHome.current && !keepOpen.current) setOpenState(false);
    keepOpen.current = false;
    wasHome.current = isHome;
  }, [pathname]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpenState((o) => !o);
        setNotice(null);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    api<Category[]>("/categories")
      .then((cs) => setCategories(Object.fromEntries(cs.map((c) => [c.id, c.name]))))
      .catch(() => {});
  }, []);

  /* ---- live state from the API ---- */

  const refreshPending = useCallback(() => {
    api<unknown[]>("/captures?review_status=PENDING").then((c) => setPending(c.length)).catch(() => {});
  }, []);

  const refreshItems = useCallback(async () => {
    const ids = referencedIds(messagesRef.current);
    if (!ids.length) return;
    const next: Record<string, Item | null> = {};
    for (let i = 0; i < ids.length; i += 100) {
      const chunk = ids.slice(i, i + 100);
      try {
        const page = await api<{ items: Item[] }>(`/wardrobe/items?ids=${chunk.join(",")}`);
        const found = new Map(page.items.map((it) => [it.id, it]));
        chunk.forEach((id) => { next[id] = found.get(id) ?? null; });
      } catch { return; /* keep what we had; try again on the next change */ }
    }
    setItems((old) => ({ ...old, ...next }));
  }, []);

  useEffect(() => { refreshPending(); }, [refreshPending]);
  useEffect(() => onWardrobeChanged(() => { refreshItems(); refreshPending(); }), [refreshItems, refreshPending]);
  // New garment references (a reply, a removal) are checked as they appear.
  const refCount = referencedIds(messages).length;
  useEffect(() => { refreshItems(); }, [refCount, refreshItems]);
  useEffect(() => { if (open) refreshItems(); }, [open, refreshItems]);

  // Photo jobs are followed here, not in the cards, so processing carries on
  // (and Mylo can tell you when it's done) with the chat closed.
  const jobsRef = useRef(jobs);
  jobsRef.current = jobs;
  const notified = useRef(new Set<string>());
  const jobKey = jobIdsOf(messages).join(",");
  useEffect(() => {
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      const ids = jobIdsOf(messagesRef.current).filter((id) => !DONE.includes(jobsRef.current[id]?.status));
      if (!ids.length) return;
      const fresh: Record<string, Job> = {};
      await Promise.all(ids.map((id) => api<Job>(`/jobs/${id}`).then((j) => { fresh[id] = j; }).catch(() => {})));
      if (stop) return;
      setJobs((old) => ({ ...old, ...fresh }));
      if (Object.values(fresh).some((j) => DONE.includes(j.status))) refreshPending();
      timer = setTimeout(tick, 2000);
    };
    tick();
    return () => { stop = true; clearTimeout(timer); };
  }, [jobKey, refreshPending]);

  // When a batch finishes with the chat closed, Mylo says so in the corner.
  useEffect(() => {
    for (const m of messages) {
      if (m.card?.kind !== "photos" || notified.current.has(m.id)) continue;
      const ps = m.card.photos;
      const settled = ps.every((p) => p.error || (p.jobId && DONE.includes(jobs[p.jobId]?.status)));
      if (!settled) continue;
      notified.current.add(m.id);
      if (openRef.current) continue;
      const found = ps.reduce((n, p) => n + (p.jobId ? jobs[p.jobId]?.capture_record_ids.length ?? 0 : 0), 0);
      setNotice(found ? `I've identified ${found} ${found === 1 ? "garment" : "garments"}. Take a look?` : "I've finished with your photos. Take a look?");
    }
  }, [messages, jobs]);

  // Keep the conversation for as long as this browser tab's session lasts.
  useEffect(() => {
    if (!userId) return;
    try { sessionStorage.setItem(chatKey(userId), JSON.stringify(messages.slice(-40))); } catch { /* full */ }
  }, [messages, userId]);

  /* ---- conversation helpers ---- */

  const push = useCallback((...msgs: Omit<Msg, "id">[]) => {
    const withIds = msgs.map((m) => ({ ...m, id: newId() }));
    setMessages((all) => [...all, ...withIds]);
    return withIds.map((m) => m.id);
  }, []);

  const patchCard = useCallback((id: string, card: Partial<Card>) => {
    setMessages((all) => all.map((m) => (m.id === id && m.card ? { ...m, card: { ...m.card, ...card } as Card } : m)));
  }, []);

  const patchPhoto = useCallback((id: string, index: number, entry: Partial<PhotoEntry>) => {
    setMessages((all) => all.map((m) => {
      if (m.id !== id || m.card?.kind !== "photos") return m;
      const photos = m.card.photos.map((p, i) => (i === index ? { ...p, ...entry } : p));
      return { ...m, card: { ...m.card, photos } };
    }));
  }, []);

  const giveConsent = useCallback(async () => {
    const settings = { ...(me?.profile?.settings ?? {}), ai_processing_consent: true };
    await api("/me/profile", { method: "PATCH", body: json({ settings }) });
    refresh();
  }, [me, refresh]);

  /* ---- actions ---- */

  const uploadPhotos = useCallback(async (picked: File[]) => {
    const files = picked.slice(0, MAX_PHOTOS);
    if (!files.length) return;
    openWardrobeChat();
    const thumbs = await Promise.all(files.map((f) => thumbnail(f)));
    const [, cardId] = push(
      { role: "user", content: files.length === 1 ? "Add this photo" : `Add these ${files.length} photos`, images: thumbs.filter(Boolean) as string[] },
      { role: "assistant", content: "", card: { kind: "photos", photos: files.map((f, i) => ({ name: f.name, thumb: thumbs[i] })) } },
    );
    setUploading((n) => n + files.length);
    try {
      if (!consented) await giveConsent();
    } catch { /* the upload itself reports a missing consent */ }
    for (let i = 0; i < files.length; i++) {
      try {
        const form = new FormData();
        form.append("file", files[i]);
        const out = await api<{ upload_id: string; job_id: string; duplicate: boolean }>("/uploads", { method: "POST", body: form });
        patchPhoto(cardId, i, { jobId: out.job_id, uploadId: out.upload_id, seenBefore: out.duplicate });
      } catch (e) {
        patchPhoto(cardId, i, { error: e instanceof ApiError ? e.message : "The upload didn't go through." });
      } finally {
        setUploading((n) => n - 1);
      }
    }
  }, [consented, giveConsent, patchPhoto, push, openWardrobeChat]);

  const pickPhoto = useCallback(() => {
    if (!consented) {
      openWardrobeChat();
      push({ role: "assistant", content: "", card: { kind: "consent", next: "photo" } });
      return;
    }
    photoInput.current?.click();
  }, [consented, push, openWardrobeChat]);

  const pickReceipt = useCallback(() => {
    if (!consented) {
      openWardrobeChat();
      push({ role: "assistant", content: "", card: { kind: "consent", next: "receipt" } });
      return;
    }
    receiptInput.current?.click();
  }, [consented, push, openWardrobeChat]);

  const agree = useCallback((next: "photo" | "receipt", msgId: string) => {
    // Open the file picker first, while the click still counts as the user's.
    (next === "photo" ? photoInput : receiptInput).current?.click();
    patchCard(msgId, { done: true });
    giveConsent().catch(() => {});
  }, [giveConsent, patchCard]);

  const onReceipt = useCallback(async (file: File) => {
    openWardrobeChat();
    const image = await thumbnail(file);
    const [, cardId] = push(
      { role: "user", content: "Add this receipt", images: image ? [image] : undefined },
      { role: "assistant", content: "", card: { kind: "receipt", state: "reading" } },
    );
    try {
      if (!consented) await giveConsent();
      const form = new FormData();
      form.append("file", file);
      const reading = await api<Reading>("/receipts/read", { method: "POST", body: form });
      patchCard(cardId, { state: "ready", reading });
    } catch (e) {
      const msg = e instanceof ApiError && e.status !== 500 ? e.message : "I couldn't read that receipt. Try again.";
      patchCard(cardId, { state: "error", error: msg });
    }
  }, [consented, giveConsent, patchCard, push, openWardrobeChat]);

  const showReview = useCallback(() => {
    openWardrobeChat();
    push({ role: "user", content: "Review my garments" }, { role: "assistant", content: "", card: { kind: "review" } });
  }, [push, openWardrobeChat]);

  /* ---- chat ---- */

  const ask = useCallback(async (question: string, base: Msg[]) => {
    const next: Msg[] = [...base, { id: newId(), role: "user", content: question }];
    setMessages(next);
    setBusy(true);
    try {
      const text = next.filter((m) => !m.card && !m.error && m.content).slice(-HISTORY);
      const out = await api<ChatOut>("/assistant/chat", {
        method: "POST",
        body: json({
          messages: text.map((m) => ({
            role: m.role,
            content: m.content,
            ...(m.garments?.length ? { garment_ids: m.garments.slice(0, 8).map((g) => g.id) } : {}),
          })),
        }),
      });
      const reply: Msg[] = [{ id: newId(), role: "assistant", content: out.reply, garments: out.garments }];
      if (out.pending_removal.length) {
        reply.push({ id: newId(), role: "assistant", content: "", card: { kind: "removal", ids: out.pending_removal.map((g) => g.id) } });
      }
      setItems((old) => ({ ...old, ...Object.fromEntries([...out.garments, ...out.pending_removal].map((g) => [g.id, g])) }));
      setMessages([...next, ...reply]);
      if (out.wardrobe_changed) notifyWardrobeChanged();
    } catch (e) {
      const msg = e instanceof ApiError && e.status !== 500 ? e.message : "I couldn't reach the server. Try again.";
      setMessages([...next, { id: newId(), role: "assistant", content: msg, error: true }]);
    } finally {
      setBusy(false);
    }
  }, []);

  const send = useCallback((text: string) => {
    const question = text.trim();
    if (!question || busy) return;
    const command = COMMANDS.find(([re]) => re.test(question))?.[1];
    if (command === "photo") return pickPhoto();
    if (command === "receipt") return pickReceipt();
    if (command === "basics") return setDialog("basics");
    if (command === "review") return showReview();
    ask(question, messagesRef.current.filter((m) => !m.error));
  }, [ask, busy, pickPhoto, pickReceipt, showReview]);

  const retry = useCallback(() => {
    const all = messagesRef.current;
    const lastUser = [...all].reverse().find((m) => m.role === "user" && !m.card && !m.images);
    if (!lastUser) return;
    const base = all.filter((m) => !m.error);
    ask(lastUser.content, base.slice(0, base.lastIndexOf(lastUser)));
  }, [ask]);

  const reset = useCallback(() => setMessages([]), []);

  const processing = uploading > 0 || jobIdsOf(messages).some((id) => !DONE.includes(jobs[id]?.status));

  return (
    <HubContext.Provider value={{
      open, setOpen, messages, busy, send, retry, reset, patchCard, pickPhoto, pickReceipt, showReview,
      uploadPhotos, agree, dialog, setDialog, categories, pending, items, jobs, processing,
      notice, clearNotice: () => setNotice(null), openWardrobeChat,
    }}>
      {children}
      <input ref={photoInput} type="file" hidden multiple data-testid="mylo-photo-input"
             accept="image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif"
             onChange={(e) => { const fs = [...(e.target.files ?? [])]; e.target.value = ""; if (fs.length) uploadPhotos(fs); }} />
      <input ref={receiptInput} type="file" hidden data-testid="mylo-receipt-input"
             accept="image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif"
             onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) onReceipt(f); }} />
    </HubContext.Provider>
  );
}
