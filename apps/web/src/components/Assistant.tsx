"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, ApiError, Item, json } from "@/lib/api";
import { itemColour, itemImage } from "./ItemImage";

interface Msg {
  role: "user" | "assistant";
  content: string;
  garments?: Item[];
  error?: boolean;
}

interface ChatOut { reply: string; garments: Item[]; model: string }

const SUGGESTIONS = [
  "Do I have a black T-shirt?",
  "How many jumpers do I have?",
  "What's in the laundry?",
  "Show me my shoes",
];
const HISTORY = 12; // messages sent with each question; nothing is stored on the server

function ChatIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M4 5.5A1.5 1.5 0 0 1 5.5 4h13A1.5 1.5 0 0 1 20 5.5v9a1.5 1.5 0 0 1-1.5 1.5H10l-4.5 4v-4h0A1.5 1.5 0 0 1 4 14.5z" />
      <path d="M8 9h8M8 12h5" />
    </svg>
  );
}

function GarmentCard({ item }: { item: Item }) {
  const { src } = itemImage(item);
  const colour = itemColour(item);
  return (
    <Link href={`/wardrobe/${item.id}`} className="ast-card">
      <span className="ast-thumb">
        {src ? <img src={src} alt="" loading="lazy" />
          : <span className="swatch" style={{ background: colour ?? "#eee", width: 28, height: 28 }} />}
      </span>
      <span className="ast-card-title">{item.title}</span>
      {item.availability_status !== "AVAILABLE" && (
        <span className="ast-card-flag">{item.availability_status === "IN_LAUNDRY" ? "In the laundry"
          : item.availability_status === "STORED_AWAY" ? "Stored away" : "Retired"}</span>
      )}
    </Link>
  );
}

export function Assistant() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const launcher = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (open) input.current?.focus();
  }, [open]);
  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" });
  }, [messages, busy]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setOpen(false); launcher.current?.focus(); }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  async function send(text: string) {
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
      const msg = e instanceof ApiError && e.status !== 500 ? e.message : "Couldn't reach Mylo. Try again.";
      setMessages([...next, { role: "assistant", content: msg, error: true }]);
    } finally {
      setBusy(false);
      input.current?.focus();
    }
  }

  const retry = () => {
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    if (!lastUser) return;
    setMessages(messages.filter((m) => !m.error).slice(0, -1));
    send(lastUser.content);
  };

  return (
    <>
      {!open && (
        <button ref={launcher} className="ast-launcher" onClick={() => setOpen(true)} aria-label="Ask Mylo about your wardrobe">
          <ChatIcon /> <span>Ask Mylo</span>
        </button>
      )}
      {open && (
        <section className="ast-panel" role="dialog" aria-label="Mylo wardrobe assistant">
          <header className="ast-head">
            <div>
              <strong>Ask Mylo</strong>
              <span className="muted small">About what&apos;s in your wardrobe</span>
            </div>
            <span className="spacer" />
            {messages.length > 0 && (
              <button className="link-button small" onClick={() => setMessages([])} disabled={busy}>New chat</button>
            )}
            <button className="ast-close" onClick={() => { setOpen(false); launcher.current?.focus(); }} aria-label="Close">×</button>
          </header>
          <div className="ast-tape" aria-hidden="true" />

          <div className="ast-list" ref={list} aria-live="polite">
            {messages.length === 0 && (
              <div className="ast-intro">
                <p>Hi! I can find things in your wardrobe and tell you what you have.</p>
                <div className="ast-suggest">
                  {SUGGESTIONS.map((s) => (
                    <button key={s} className="ast-chip" onClick={() => send(s)}>{s}</button>
                  ))}
                </div>
                <p className="muted small">Outfit ideas are coming soon.</p>
              </div>
            )}
            {messages.map((m, i) => (
              <div key={i} className={`ast-msg ${m.role}${m.error ? " error" : ""}`}>
                <p>{m.content}</p>
                {m.error && i === messages.length - 1 && (
                  <button className="link-button small" onClick={retry}>Try again</button>
                )}
                {m.garments && m.garments.length > 0 && (
                  <div className="ast-cards">
                    {m.garments.map((g) => <GarmentCard key={g.id} item={g} />)}
                  </div>
                )}
              </div>
            ))}
            {busy && (
              <div className="ast-msg assistant" aria-label="Mylo is looking">
                <span className="ast-dots"><i /><i /><i /></span>
              </div>
            )}
          </div>

          <form className="ast-form" onSubmit={(e) => { e.preventDefault(); send(draft); }}>
            <textarea
              ref={input}
              rows={1}
              value={draft}
              maxLength={2000}
              placeholder="Ask about your clothes…"
              aria-label="Message"
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(draft); }
              }}
            />
            <button type="submit" disabled={busy || !draft.trim()} aria-label="Send">Send</button>
          </form>
        </section>
      )}
    </>
  );
}
