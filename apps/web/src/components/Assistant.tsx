"use client";

import Link from "next/link";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, ApiError, Category, Item, json } from "@/lib/api";
import { useSession } from "./Session";
import { basicArt, itemColour, itemImage } from "./ItemImage";
import { GarmentArt } from "./GarmentArt";
import { ArrowUp, Close, Sparkle } from "./Icons";

/* ---------- open/close, shared by the sidebar, tabs and ⌘K ---------- */

const MyloContext = createContext<{ open: boolean; setOpen: (o: boolean) => void }>({
  open: false,
  setOpen: () => {},
});
export const useMylo = () => useContext(MyloContext);

export function MyloProvider({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((o) => !o);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  return <MyloContext.Provider value={{ open, setOpen }}>{children}</MyloContext.Provider>;
}

export function MyloAvatar({ size = 32, thin = false }: { size?: number; thin?: boolean }) {
  return (
    <span className={thin ? "ring thin" : "ring"}>
      <span className="avatar" style={{ width: size, height: size }}>
        <img src="/mylo/mylo-bust.webp" alt="" />
      </span>
    </span>
  );
}

/** First name for greetings: the one saved in Account, else none. */
export function useFirstName(): string | null {
  const { me } = useSession();
  const name = me?.profile?.settings?.display_name;
  return typeof name === "string" && name.trim() ? name.trim().split(/\s+/)[0] : null;
}

/* ---------- the chat ---------- */

interface Msg { role: "user" | "assistant"; content: string; garments?: Item[]; error?: boolean }
interface ChatOut { reply: string; garments: Item[]; model: string }

const SUGGESTIONS = ["Do I have a black T-shirt?", "What's in the laundry?", "How many jumpers do I have?"];
const HISTORY = 12; // messages sent with each question; nothing is stored on the server

const STATUS: Record<Item["availability_status"], [string, string]> = {
  AVAILABLE: ["Clean", "ok"],
  IN_LAUNDRY: ["Laundry", "warn"],
  STORED_AWAY: ["Stored", "grey"],
  RETIRED: ["Retired", "grey"],
};

function GarmentRow({ item, category, onOpen }: { item: Item; category?: string; onOpen: () => void }) {
  const { src } = itemImage(item);
  const art = basicArt(item);
  const [label, tone] = STATUS[item.availability_status];
  return (
    <Link href={`/wardrobe/${item.id}`} className="my-row" onClick={onOpen}>
      <span className="my-thumb">
        {art ? <GarmentArt kind={art.kind} hex={art.hex} />
          : src ? <img src={src} alt="" loading="lazy" />
          : <span className="swatch" style={{ background: itemColour(item) ?? "#e5e5ea", width: 22, height: 22 }} />}
      </span>
      <span className="my-row-text"><b>{item.title}</b>{category && <span>{category}</span>}</span>
      <span className={`pill ${tone}`}>{label}</span>
    </Link>
  );
}

function Hello({ name }: { name: string | null }) {
  return (
    <div className="my-hello">
      <b>Hi {name ?? "there"} <span aria-hidden="true">👋</span></b>
      <p>I&apos;m Mylo. Ask me anything about what&apos;s in your wardrobe.</p>
      <img src="/mylo/mylo-sm.webp" alt="" />
    </div>
  );
}

const chatKey = (userId: string) => `mylo-chat:${userId}`;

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
    return Array.isArray(saved) ? saved : [];
  } catch {
    return [];
  }
}

export function MyloPanel() {
  const { open, setOpen } = useMylo();
  const { me } = useSession();
  const userId = me?.user.id;
  const name = useFirstName();
  const [messages, setMessages] = useState<Msg[]>(() => loadChat(userId));
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [categories, setCategories] = useState<Record<string, string>>({});
  const input = useRef<HTMLTextAreaElement>(null);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    input.current?.focus();
    if (!Object.keys(categories).length) {
      api<Category[]>("/categories")
        .then((cs) => setCategories(Object.fromEntries(cs.map((c) => [c.id, c.name]))))
        .catch(() => {});
    }
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, setOpen, categories]);

  // Keep the conversation for as long as this browser tab's session lasts.
  useEffect(() => {
    if (!userId) return;
    try { sessionStorage.setItem(chatKey(userId), JSON.stringify(messages.slice(-40))); } catch { /* full or private */ }
  }, [messages, userId]);

  useEffect(() => {
    if (open) list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [open]);

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" });
  }, [messages, busy]);

  const send = useCallback(async (text: string) => {
    const question = text.trim();
    if (!question || busy) return;
    const next: Msg[] = [...messages.filter((m) => !m.error), { role: "user", content: question }];
    setMessages(next);
    setDraft("");
    setBusy(true);
    try {
      const out = await api<ChatOut>("/assistant/chat", {
        method: "POST",
        body: json({
          messages: next.slice(-HISTORY).map((m) => ({
            role: m.role,
            content: m.content,
            ...(m.garments?.length ? { garment_ids: m.garments.slice(0, 8).map((g) => g.id) } : {}),
          })),
        }),
      });
      setMessages([...next, { role: "assistant", content: out.reply, garments: out.garments }]);
    } catch (e) {
      const msg = e instanceof ApiError && e.status !== 500 ? e.message : "I couldn't reach the server. Try again.";
      setMessages([...next, { role: "assistant", content: msg, error: true }]);
    } finally {
      setBusy(false);
      input.current?.focus();
    }
  }, [busy, messages]);

  const retry = () => {
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    if (!lastUser) return;
    setMessages(messages.filter((m) => !m.error).slice(0, -1));
    send(lastUser.content);
  };

  if (!open) return null;
  const last = messages[messages.length - 1];

  return (
    <>
      <div className="my-scrim" onClick={() => setOpen(false)} aria-hidden="true" />
      <section className="my-panel" role="dialog" aria-label="Mylo, your wardrobe assistant">
        <div className="my-grab" aria-hidden="true" />
        <header className="my-head">
          <MyloAvatar size={34} />
          <div className="my-who"><b>Mylo</b><small>Wardrobe assistant</small></div>
          <span className="spacer" />
          {messages.length > 0 && (
            <button className="link-button small" onClick={() => setMessages([])} disabled={busy}>New chat</button>
          )}
          <button className="my-close" onClick={() => setOpen(false)} aria-label="Close Mylo"><Close size={18} /></button>
        </header>

        <div className="my-thread" ref={list} aria-live="polite">
          <Hello name={name} />
          {messages.length === 0 && (
            <div className="my-sugg">
              {SUGGESTIONS.map((s) => <button key={s} className="my-chip" onClick={() => send(s)}>{s}</button>)}
            </div>
          )}
          {messages.map((m, i) =>
            m.role === "user" ? (
              <div key={i} className="my-user">{m.content}</div>
            ) : (
              <div key={i} className={m.error ? "my-reply error" : "my-reply"}>
                <MyloAvatar size={24} thin />
                <div className="my-reply-body">
                  <p>{m.content}</p>
                  {m.error && i === messages.length - 1 && <button className="link-button small" onClick={retry}>Try again</button>}
                  {m.garments && m.garments.length > 0 && (
                    <div className="my-rows">
                      {m.garments.map((g) => (
                        <GarmentRow key={g.id} item={g} category={categories[g.category_id]}
                                    onOpen={() => window.matchMedia("(max-width: 820px)").matches && setOpen(false)} />
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ),
          )}
          {busy && (
            <div className="my-thinking"><Sparkle size={15} /><span>Looking through your rails&hellip;</span></div>
          )}
          {!busy && last?.role === "assistant" && !last.error && (
            <div className="my-sugg follow">
              {["What's in the laundry?", "Any black ones?", "Show my knitwear"].map((s) => (
                <button key={s} className="my-chip" onClick={() => send(s)}>{s}</button>
              ))}
            </div>
          )}
        </div>

        <form className="my-composer" onSubmit={(e) => { e.preventDefault(); send(draft); }}>
          <div className="my-ask">
            <Sparkle size={17} className="my-spark" />
            <textarea
              ref={input} rows={1} value={draft} maxLength={2000} placeholder="Ask about your clothes…" aria-label="Message to Mylo"
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(draft); } }}
            />
            <button type="submit" className="my-send" disabled={busy || !draft.trim()} aria-label="Send"><ArrowUp size={17} /></button>
          </div>
          <small>Mylo answers from your wardrobe only. Outfit ideas are coming soon.</small>
        </form>
      </section>
    </>
  );
}

/* ---------- Mylo in the corner ---------- */

const HELLO_CLOSED = "mylo-hello-closed";

/**
 * Mylo always stands in the bottom-right corner. On a new visit he says hello
 * in a card that stays until you close it or start a chat; after that he stays
 * as a small button that opens the chat. (On phones the Mylo tab does that job.)
 */
export function MyloGreeting() {
  const { open, setOpen } = useMylo();
  const name = useFirstName();
  const [hello, setHello] = useState(false);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let closed = false;
    try { closed = sessionStorage.getItem(HELLO_CLOSED) === "1"; } catch { /* private mode */ }
    if (closed) { setReady(true); return; }
    const t = setTimeout(() => { setHello(true); setReady(true); }, 900);
    return () => clearTimeout(t);
  }, []);

  const closeHello = () => {
    setHello(false);
    try { sessionStorage.setItem(HELLO_CLOSED, "1"); } catch { /* ignore */ }
  };

  if (open || !ready) return null;
  if (hello) {
    return (
      <div className="my-greet" role="status">
        <div className="my-greet-inner">
          <img className="my-greet-fig" src="/mylo/mylo-sm.webp" alt="" />
          <div className="my-greet-text">
            <b>Hi {name ?? "there"} <span aria-hidden="true">👋</span></b>
            <span>Need something? Just ask.</span>
          </div>
          <button className="my-greet-go" onClick={() => { closeHello(); setOpen(true); }}>Ask Mylo</button>
          <button className="my-greet-x" onClick={closeHello} aria-label="Hide greeting"><Close size={14} /></button>
        </div>
      </div>
    );
  }
  return (
    <button className="my-fab" onClick={() => setOpen(true)} aria-label="Ask Mylo">
      <span className="my-fab-tip">Ask Mylo</span>
      <span className="my-fab-ring"><img src="/mylo/mylo-bust.webp" alt="" /></span>
    </button>
  );
}
