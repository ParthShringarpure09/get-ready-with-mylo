"use client";

// Mylo's shared state: one conversation used by the Home screen and the
// corner pop-up, plus the actions that run inside it (add a photo, read a
// receipt, basics, review). Actions add "cards" to the conversation instead
// of sending people to other pages.

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, ApiError, Category, Item, json } from "@/lib/api";
import type { Fit } from "@/lib/basics";
import { useSession } from "./Session";
import { useUpload } from "./Uploads";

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

export type Card =
  | { kind: "photo"; jobId?: string; error?: string }
  | { kind: "review" }
  | { kind: "basics"; fit?: Fit; added?: number }
  | { kind: "receipt"; state: "reading" | "ready" | "added" | "error"; reading?: Reading; error?: string; added?: number }
  | { kind: "consent"; next: "photo" | "receipt"; done?: boolean };

export interface Msg {
  id: string;
  role: "user" | "assistant";
  content: string;
  garments?: Item[];
  error?: boolean;
  card?: Card;
  image?: string; // small data-URL thumbnail of a photo or receipt the user sent
}

interface ChatOut { reply: string; garments: Item[]; model: string }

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
  showBasics: () => void;
  showReview: () => void;
  agree: (next: "photo" | "receipt", msgId: string) => void;
  categories: Record<string, string>;
  pending: number;
  refreshPending: () => void;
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
const chatKey = (userId: string) => `mylo-chat:${userId}`;
const newId = () => Math.random().toString(36).slice(2, 10);

/** Forget every per-session Mylo state (chat, greeting, upload): used on sign-out. */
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
async function thumbnail(file: File): Promise<string | undefined> {
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, 240 / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d")?.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.72);
  } catch {
    return undefined; // HEIC and friends: no preview, the upload still works
  }
}

// Plain commands typed into the chat run the matching action instead of a model call.
const COMMANDS: [RegExp, "photo" | "receipt" | "basics" | "review"][] = [
  [/^(add|upload|scan|take)\b.*\b(photo|picture|pic|image)s?\b/i, "photo"],
  [/^(add|upload|scan|read)\b.*\breceipts?\b/i, "receipt"],
  [/^(add |open |show )?(my )?basic( wardrobe|s)?\b/i, "basics"],
  [/^(review|check)( (my )?(garments|photos|captures|review))?\s*$/i, "review"],
];

export function MyloProvider({ children }: { children: React.ReactNode }) {
  const { me, refresh } = useSession();
  const userId = me?.user.id;
  const upload = useUpload();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Msg[]>(() => loadChat(userId));
  const [busy, setBusy] = useState(false);
  const [categories, setCategories] = useState<Record<string, string>>({});
  const [pending, setPending] = useState(0);
  const photoInput = useRef<HTMLInputElement>(null);
  const receiptInput = useRef<HTMLInputElement>(null);
  const messagesRef = useRef(messages);
  messagesRef.current = messages;
  const consented = me?.profile?.settings?.ai_processing_consent === true;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (window.location.pathname === "/home") {
          document.querySelector<HTMLTextAreaElement>(".home textarea")?.focus();
        } else setOpen((o) => !o);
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

  const refreshPending = useCallback(() => {
    api<unknown[]>("/captures?review_status=PENDING").then((c) => setPending(c.length)).catch(() => {});
  }, []);
  useEffect(() => { refreshPending(); }, [refreshPending, upload.job?.status]);

  // Keep the conversation for as long as this browser tab's session lasts.
  useEffect(() => {
    if (!userId) return;
    try { sessionStorage.setItem(chatKey(userId), JSON.stringify(messages.slice(-40))); } catch { /* full */ }
  }, [messages, userId]);

  const push = useCallback((...msgs: Omit<Msg, "id">[]) => {
    const withIds = msgs.map((m) => ({ ...m, id: newId() }));
    setMessages((all) => [...all, ...withIds]);
    return withIds.map((m) => m.id);
  }, []);

  const patchCard = useCallback((id: string, card: Partial<Card>) => {
    setMessages((all) => all.map((m) => (m.id === id && m.card ? { ...m, card: { ...m.card, ...card } as Card } : m)));
  }, []);

  /* ---- actions ---- */

  const pickPhoto = useCallback(() => {
    if (!consented) {
      push({ role: "assistant", content: "", card: { kind: "consent", next: "photo" } });
      return;
    }
    photoInput.current?.click();
  }, [consented, push]);

  const pickReceipt = useCallback(() => {
    if (!consented) {
      push({ role: "assistant", content: "", card: { kind: "consent", next: "receipt" } });
      return;
    }
    receiptInput.current?.click();
  }, [consented, push]);

  const agree = useCallback((next: "photo" | "receipt", msgId: string) => {
    // Open the file picker first, while the click still counts as the user's.
    (next === "photo" ? photoInput : receiptInput).current?.click();
    patchCard(msgId, { done: true });
    const settings = { ...(me?.profile?.settings ?? {}), ai_processing_consent: true };
    api("/me/profile", { method: "PATCH", body: json({ settings }) }).then(() => refresh()).catch(() => {});
  }, [me, patchCard, refresh]);

  const onPhoto = useCallback(async (file: File) => {
    const image = await thumbnail(file);
    const [, cardId] = push(
      { role: "user", content: "Add this photo", image },
      { role: "assistant", content: "", card: { kind: "photo" } },
    );
    const jobId = await upload.start(file);
    patchCard(cardId, jobId ? { jobId } : { error: "I couldn't upload that photo. Try another one." });
  }, [push, patchCard, upload]);

  const onReceipt = useCallback(async (file: File) => {
    const image = await thumbnail(file);
    const [, cardId] = push(
      { role: "user", content: "Add this receipt", image },
      { role: "assistant", content: "", card: { kind: "receipt", state: "reading" } },
    );
    try {
      if (!consented) {
        const settings = { ...(me?.profile?.settings ?? {}), ai_processing_consent: true };
        await api("/me/profile", { method: "PATCH", body: json({ settings }) });
      }
      const form = new FormData();
      form.append("file", file);
      const reading = await api<Reading>("/receipts/read", { method: "POST", body: form });
      patchCard(cardId, { state: "ready", reading });
    } catch (e) {
      const msg = e instanceof ApiError && e.status !== 500 ? e.message : "I couldn't read that receipt. Try again.";
      patchCard(cardId, { state: "error", error: msg });
    }
  }, [consented, me, patchCard, push]);

  const showBasics = useCallback(() => {
    push({ role: "user", content: "Basic wardrobe" }, { role: "assistant", content: "", card: { kind: "basics" } });
  }, [push]);

  const showReview = useCallback(() => {
    push({ role: "user", content: "Review my garments" }, { role: "assistant", content: "", card: { kind: "review" } });
  }, [push]);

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
      setMessages([...next, { id: newId(), role: "assistant", content: out.reply, garments: out.garments }]);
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
    if (command === "basics") return showBasics();
    if (command === "review") return showReview();
    // The last user message must be the question; a trailing card is fine.
    ask(question, messagesRef.current.filter((m) => !m.error));
  }, [ask, busy, pickPhoto, pickReceipt, showBasics, showReview]);

  const retry = useCallback(() => {
    const all = messagesRef.current;
    const lastUser = [...all].reverse().find((m) => m.role === "user" && !m.card);
    if (!lastUser) return;
    const base = all.filter((m) => !m.error);
    const cut = base.lastIndexOf(lastUser);
    ask(lastUser.content, base.slice(0, cut));
  }, [ask]);

  const reset = useCallback(() => setMessages([]), []);

  return (
    <HubContext.Provider value={{
      open, setOpen, messages, busy, send, retry, reset, patchCard, pickPhoto, pickReceipt,
      showBasics, showReview, agree, categories, pending, refreshPending,
    }}>
      {children}
      <input ref={photoInput} type="file" hidden data-testid="mylo-photo-input"
             accept="image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif"
             onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) onPhoto(f); }} />
      <input ref={receiptInput} type="file" hidden data-testid="mylo-receipt-input"
             accept="image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif"
             onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) onReceipt(f); }} />
    </HubContext.Provider>
  );
}
