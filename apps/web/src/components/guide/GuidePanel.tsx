"use client";

// Mylo on the homepage: a guide to the platform, not the wardrobe chat.
//
// It has its own conversation (two, in fact: "welcome" and "for employers"),
// its own server endpoint and instructions, and no wardrobe controls or
// garment cards. The wardrobe chat lives on the other pages, untouched.

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, json } from "@/lib/api";
import { useSession } from "../Session";
import { useMylo } from "../MyloHub";
import { MyloAvatar } from "../Assistant";
import { ArrowLeft, ArrowRight, ArrowUp, Blueprint, Close, Sparkle } from "../Icons";
import { RichText } from "./RichText";

type Mode = "home" | "project";
interface GuideMsg { id: string; role: "user" | "assistant"; content: string; suggestions?: string[]; error?: boolean }
interface Saved { mode: Mode; home: GuideMsg[]; project: GuideMsg[] }

const WELCOME: Record<Mode, string> = {
  home:
    "**Hey! I'm Mylo 👋**\n\nWelcome to MYLO! I'm your personal fashion companion.\n\n" +
    "I can help you explore everything this platform has to offer, from organising your digital wardrobe and " +
    "discovering personalised outfits to planning your travel looks and keeping up with fashion trends.\n\n" +
    "Feel free to ask me anything about MYLO. Let's get started!",
  project:
    "**Hello! 👋**\n\nInterested in what's happening behind the scenes?\n\n" +
    "I can walk you through how MYLO was designed and engineered, the AI technologies powering its features, " +
    "the architecture, and the engineering challenges involved in building this platform.\n\n" +
    "Whether you're interested in the AI/ML implementation, backend architecture, intelligent garment " +
    "recognition, or the overall product engineering, feel free to ask me anything!",
};

const STARTERS: Record<Mode, string[]> = {
  home: ["What can Mylo do?", "How do I add my clothes?", "What's coming soon?"],
  project: ["How is Mylo built?", "How does garment recognition work?", "How are duplicates detected?", "What was Parth's role?"],
};

const PLACEHOLDER: Record<Mode, string> = { home: "Ask me about Mylo…", project: "Ask about the engineering…" };
const HISTORY = 12;
const AUTO_OPENED = "mylo-guide-opened";
const newId = () => Math.random().toString(36).slice(2, 10);
const key = (userId: string) => `mylo-guide:${userId}`;

function load(userId: string | undefined): Saved {
  const empty: Saved = { mode: "home", home: [], project: [] };
  if (!userId) return empty;
  try {
    const s = JSON.parse(sessionStorage.getItem(key(userId)) ?? "null");
    if (s && (s.mode === "home" || s.mode === "project") && Array.isArray(s.home) && Array.isArray(s.project)) return s;
  } catch { /* private mode */ }
  return empty;
}

function useGuide() {
  const { me } = useSession();
  const userId = me?.user.id;
  const [saved, setSaved] = useState<Saved>(() => load(userId));
  const [busy, setBusy] = useState(false);
  const ref = useRef(saved);
  ref.current = saved;

  useEffect(() => {
    if (!userId) return;
    try {
      sessionStorage.setItem(key(userId), JSON.stringify({ ...saved, home: saved.home.slice(-30), project: saved.project.slice(-30) }));
    } catch { /* full */ }
  }, [saved, userId]);

  const mode = saved.mode;
  const messages = saved[mode];

  const ask = useCallback(async (question: string) => {
    const m = ref.current.mode;
    const base = ref.current[m].filter((x) => !x.error);
    const next = [...base, { id: newId(), role: "user" as const, content: question }];
    setSaved((s) => ({ ...s, [m]: next }));
    setBusy(true);
    try {
      const out = await api<{ reply: string; suggestions: string[] }>("/guide/chat", {
        method: "POST",
        body: json({ mode: m, messages: next.slice(-HISTORY).map(({ role, content }) => ({ role, content })) }),
      });
      const reply: GuideMsg = { id: newId(), role: "assistant", content: out.reply, suggestions: out.suggestions };
      setSaved((s) => ({ ...s, [m]: [...next, reply] }));
    } catch (e) {
      const msg = e instanceof ApiError && e.status !== 500 ? e.message : "I couldn't reach the server. Try again.";
      setSaved((s) => ({ ...s, [m]: [...next, { id: newId(), role: "assistant", content: msg, error: true }] }));
    } finally {
      setBusy(false);
    }
  }, []);

  const send = useCallback((text: string) => {
    const q = text.trim();
    if (q && !busy) ask(q.slice(0, 1000));
  }, [ask, busy]);

  const retry = useCallback(() => {
    const all = ref.current[ref.current.mode];
    const lastUser = [...all].reverse().find((x) => x.role === "user");
    if (!lastUser || busy) return;
    const upTo = all.slice(0, all.lastIndexOf(lastUser));
    setSaved((s) => ({ ...s, [s.mode]: upTo }));
    ref.current = { ...ref.current, [ref.current.mode]: upTo };
    ask(lastUser.content);
  }, [ask, busy]);

  const setMode = useCallback((m: Mode) => setSaved((s) => ({ ...s, mode: m })), []);
  const reset = useCallback(() => setSaved((s) => ({ ...s, [s.mode]: [] })), []);
  return { mode, messages, busy, send, retry, setMode, reset };
}

function Reply({ text, error, onRetry }: { text: string; error?: boolean; onRetry?: () => void }) {
  return (
    <div className={error ? "my-reply error" : "my-reply"}>
      <MyloAvatar size={24} thin />
      <div className="my-reply-body">
        {error ? <p>{text}</p> : <RichText text={text} />}
        {onRetry && <button className="link-button small" onClick={onRetry}>Try again</button>}
      </div>
    </div>
  );
}

export function GuidePanel() {
  const { open, setOpen } = useMylo();
  const { mode, messages, busy, send, retry, setMode, reset } = useGuide();
  const [draft, setDraft] = useState("");
  const list = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  // First visit to the homepage this session: Mylo opens and says hello on
  // wide screens. (Phones get a small hello card in the corner instead.)
  useEffect(() => {
    let seen = false;
    try { seen = sessionStorage.getItem(AUTO_OPENED) === "1"; } catch { /* private mode */ }
    if (seen || !window.matchMedia("(min-width: 1024px)").matches) return;
    const t = setTimeout(() => {
      try { sessionStorage.setItem(AUTO_OPENED, "1"); sessionStorage.setItem("mylo-hello-closed", "1"); } catch { /* ignore */ }
      setOpen(true);
    }, 1400);
    return () => clearTimeout(t);
  }, [setOpen]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !document.querySelector(".dialog")) setOpen(false); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, setOpen]);

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" });
  }, [messages.length, busy, mode, open]);

  if (!open) return null;
  const last = messages[messages.length - 1];
  const chips = busy ? [] : last?.role === "assistant" && !last.error
    ? (last.suggestions?.length ? last.suggestions : STARTERS[mode]).slice(0, 3)
    : messages.length === 0 ? STARTERS[mode] : [];
  const go = () => { if (draft.trim() && !busy) { send(draft); setDraft(""); } };
  const switchTo = (m: Mode) => { setMode(m); setTimeout(() => input.current?.focus({ preventScroll: true }), 50); };

  return (
    <>
      <div className="my-scrim" onClick={() => setOpen(false)} aria-hidden="true" />
      <section className={`my-panel gd-panel gd-${mode}`} role="dialog"
               aria-label={mode === "home" ? "Mylo, your guide to Mylo" : "Mylo: how Mylo was built"}>
        <div className="my-grab" aria-hidden="true" />
        <header className="my-head">
          {mode === "project" && (
            <button className="gd-back" onClick={() => switchTo("home")} aria-label="Back to Mylo's welcome" title="Back">
              <ArrowLeft size={18} />
            </button>
          )}
          <MyloAvatar size={34} />
          <div className="my-who">
            <b>Mylo</b>
            <small>{mode === "home" ? "Online" : "Behind the scenes"}</small>
          </div>
          <span className="spacer" />
          {messages.length > 0 && <button className="link-button small" onClick={reset} disabled={busy}>New chat</button>}
          <button className="my-close" onClick={() => setOpen(false)} aria-label="Close Mylo"><Close size={18} /></button>
        </header>

        {mode === "home" ? (
          <button className="gd-switch glow" onClick={() => switchTo("project")}>
            <span className="glow-ico"><Blueprint size={15} /></span>
            <span className="gd-switch-text"><b>For employers</b><span>See how Mylo was designed and built</span></span>
            <ArrowRight size={16} />
          </button>
        ) : (
          <div className="gd-mode">
            <span><Blueprint size={14} /> For employers</span>
            <button className="link-button small" onClick={() => switchTo("home")}>Back to welcome</button>
          </div>
        )}

        <div className="my-thread" ref={list} aria-live="polite">
          <div className="gd-welcome" key={mode}><Reply text={WELCOME[mode]} /></div>
          {messages.map((m, i) => m.role === "user"
            ? <div key={m.id} className="my-user">{m.content}</div>
            : <Reply key={m.id} text={m.content} error={m.error} onRetry={m.error && i === messages.length - 1 ? retry : undefined} />)}
          {busy && <div className="my-thinking"><Sparkle size={15} /><span>Thinking&hellip;</span></div>}
          {chips.length > 0 && (
            <div className="my-sugg follow">
              {chips.map((s) => <button key={s} className="my-chip" onClick={() => send(s)}>{s}</button>)}
            </div>
          )}
        </div>

        <form className="my-composer" onSubmit={(e) => { e.preventDefault(); go(); }}>
          <div className="my-ask">
            <textarea
              ref={input} rows={1} value={draft} maxLength={1000} placeholder={PLACEHOLDER[mode]}
              aria-label={mode === "home" ? "Question for Mylo" : "Question about how Mylo was built"}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); go(); } }}
            />
            <button type="submit" className="my-send" disabled={busy || !draft.trim()} aria-label="Send"><ArrowUp size={17} /></button>
          </div>
        </form>
      </section>
    </>
  );
}
