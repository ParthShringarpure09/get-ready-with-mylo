"use client";

// The Personal Stylist: a centred chat card. Empty, it greets you with Mylo
// and a few suggestions; after the first message Mylo shrinks into the
// avatar beside his replies (a shared layout animation) and it becomes a
// normal chat with the input at the bottom.

import { LayoutGroup, motion, MotionConfig } from "framer-motion";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, Item } from "@/lib/api";
import { notifyWardrobeChanged, onWardrobeChanged } from "@/lib/events";
import {
  Outfit, StyleRules as Rules, StylistMessage, StylistSession, stylistApi, TurnEvent, useTurnStream,
} from "@/lib/stylist";
import { ArrowUp, Settings } from "../Icons";
import { RichText } from "../guide/RichText";
import { OutfitCard } from "./OutfitCard";
import { SavedOutfits } from "./SavedOutfits";
import { StyleRules } from "./StyleRules";

const CHIPS = ["Night out", "Uni tomorrow", "Job interview"];
// Buttons that are feedback on the looks shown (they teach Mylo); any other
// chip is sent as a message.
const ACTIONS: Record<string, "reject" | "another_look"> = {
  "Something different": "reject", "Another look": "another_look",
};
// New pose art, when it exists; the current Mylo otherwise.
const HERO = { src: "/mylo/mylo-thinking.png", fallback: "/mylo/mylo.webp" };
const FACE = "/mylo/mylo-bust.webp";
const THINKING = { src: "/mylo/mylo-idea.png", fallback: FACE };
const SPRING = { type: "spring" as const, stiffness: 260, damping: 30 };

/** An image that quietly falls back if the new art isn't there yet. */
function Art({ src, fallback, className, onFallback }: {
  src: string; fallback: string; className?: string; onFallback?: () => void;
}) {
  const [s, setS] = useState(src);
  return <img src={s} alt="" className={className} draggable={false}
    onError={() => { if (s !== fallback) { setS(fallback); onFallback?.(); } }} />;
}

/** Mylo beside a message. Only one avatar at a time carries the shared
 *  layoutId, so the big welcome Mylo flies into it. */
function Face({ shared, thinking = false }: { shared: boolean; thinking?: boolean }) {
  const [noIdeaArt, setNoIdeaArt] = useState(false);
  return (
    <motion.span layoutId={shared ? "mylo" : undefined} transition={SPRING}
      className={`sty-av${thinking ? " thinking" : ""}${thinking && noIdeaArt ? " pulse" : ""}`}>
      {thinking
        ? <Art key="idea" src={THINKING.src} fallback={THINKING.fallback} onFallback={() => setNoIdeaArt(true)} />
        : <img src={FACE} alt="" draggable={false} />}
    </motion.span>
  );
}

/** How many garments you own (not retired), for the welcome line. */
function useWardrobeCount(): number | null {
  const [count, setCount] = useState<number | null>(null);
  const load = useCallback(async () => {
    let n = 0;
    let cursor: string | null = null;
    try {
      do {
        const q = new URLSearchParams({ limit: "100" });
        if (cursor) q.set("cursor", cursor);
        const page: { items: Item[]; next_cursor: string | null } = await api(`/wardrobe/items?${q}`);
        n += page.items.filter((i) => i.availability_status !== "RETIRED").length;
        cursor = page.next_cursor;
      } while (cursor);
      setCount(n);
    } catch { setCount(null); }
  }, []);
  useEffect(() => { load(); return onWardrobeChanged(load); }, [load]);
  return count;
}

export function StylistChat() {
  const [session, setSession] = useState<StylistSession | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [turnId, setTurnId] = useState<string | null>(null);
  const [streaming, setStreaming] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [rulesOpen, setRulesOpen] = useState<null | { offer?: Partial<Rules> }>(null);
  const [savedTick, setSavedTick] = useState(0);
  const thread = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const count = useWardrobeCount();
  const busy = turnId !== null;

  const load = useCallback(async (id: string) => {
    const s = await stylistApi.session(id);
    setSession(s);
    if (s.turn) setTurnId(s.turn.id);  // refreshed mid-turn: follow it again
    return s;
  }, []);

  useEffect(() => {
    stylistApi.sessions()
      .then((list) => (list.length ? load(list[0].id) : null))
      .catch(() => null)
      .finally(() => setLoaded(true));
  }, [load]);

  const onEvent = useCallback((e: TurnEvent) => {
    if (e.type === "status") {
      if (e.data.line) setStatus(e.data.line);
    } else if (e.type === "delta") {
      setStreaming((t) => t + e.data.text);
    } else if (e.type === "message") {
      setStreaming("");
      setSession((s) => (s && !s.messages.some((m) => m.id === e.data.id) ? { ...s, messages: [...s.messages, e.data] } : s));
    }
  }, []);

  const onEnd = useCallback(() => {
    setTurnId(null);
    setStreaming("");
    setStatus(null);
    setSession((s) => { if (s) load(s.id).catch(() => undefined); return s; });
  }, [load]);

  useTurnStream(turnId, onEvent, onEnd);

  const lastLooks = session?.messages[session.messages.length - 1]?.outfits?.length ?? 0;

  // Stay pinned to the newest message as content grows (pictures loading,
  // text streaming), unless the reader has scrolled up.
  const stick = useRef(true);
  const anchored = useRef(false);  // reading a reply with looks from its top: don't pin
  const inner = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = thread.current, content = inner.current;
    if (!el || !content) return;
    const onScroll = () => { stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 140; };
    const ro = new ResizeObserver(() => { if (stick.current && !anchored.current) el.scrollTop = el.scrollHeight; });
    el.addEventListener("scroll", onScroll, { passive: true });
    ro.observe(content);
    return () => { el.removeEventListener("scroll", onScroll); ro.disconnect(); };
  });
  useEffect(() => {
    const el = thread.current;
    if (!el) return;
    // A reply with looks is long: start reading at its top (Mylo's message
    // and the look tabs), not at the bottom of the card.
    const last = session?.messages[session.messages.length - 1];
    // The live message carries the look ids; the looks themselves arrive
    // when the chat reloads at the end of the turn.
    const hasLooks = last?.role === "mylo" && !!(last.payload?.outfit_ids?.length || last.payload?.outfit_id);
    const node = hasLooks ? el.querySelector<HTMLElement>(`[data-mid="${last!.id}"]`) : null;
    if (node) {
      anchored.current = true;
      // Jump, not glide: a smooth scroll passes "near the bottom" on its way,
      // which would switch pinning back on while the pictures load.
      // Layout position (offsetTop ignores the message's slide-in transform).
      let y = 0;
      for (let n: HTMLElement | null = node; n && n !== el; n = n.offsetParent as HTMLElement | null) y += n.offsetTop;
      el.scrollTop = Math.max(0, y - 12);
      return;
    }
    anchored.current = false;
    stick.current = true;
    el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }, [session?.messages.length, busy, lastLooks]);  // eslint-disable-line react-hooks/exhaustive-deps

  // A chat being created ("New chat", or the first message): anything sent
  // meanwhile waits for it, so it never lands in the previous chat.
  const creating = useRef<Promise<StylistSession> | null>(null);
  const createSession = (): Promise<StylistSession> => {
    if (!creating.current) {
      creating.current = stylistApi.create()
        .then((s) => { setSession(s); return s; })
        .finally(() => { creating.current = null; });
    }
    return creating.current;
  };
  const ensureSession = async (): Promise<StylistSession> => {
    if (creating.current) return creating.current;
    return session ?? createSession();
  };

  const start = (msg: StylistMessage, turn: string) => {
    setSession((s) => (s ? { ...s, messages: [...s.messages, msg] } : s));
    setStatus(null);
    setTurnId(turn);
  };

  const fail = (e: unknown) => {
    setError(e instanceof ApiError ? e.message : "Couldn't reach Mylo. Check your connection and try again.");
  };

  const send = async (text: string) => {
    const t = text.trim();
    if (!t || busy) return;
    setError(null);
    setDraft("");
    try {
      const s = await ensureSession();
      const r = await stylistApi.send(s.id, t);
      start(r.message, r.turn_id);
    } catch (e) { fail(e); setDraft(t); }
  };

  const act = async (label: string) => {
    const action = ACTIONS[label];
    if (!action) return send(label);
    if (!session || busy) return;
    setError(null);
    try { const r = await stylistApi.act(session.id, action); start(r.message, r.turn_id); }
    catch (e) { fail(e); }
  };

  const newChat = async () => {
    if (busy) return;
    setError(null);
    const before = session;
    setSession(null);  // the welcome straight away
    try { await createSession(); } catch (e) { setSession(before); fail(e); }
  };

  const onSwapped = () => { if (session) load(session.id).catch(() => undefined); };

  const messages = session?.messages ?? [];
  const empty = loaded && messages.length === 0;
  const lastMylo = [...messages].reverse().find((m) => m.role === "mylo");
  // The one avatar that carries the shared layoutId: the "thinking" one
  // while Mylo works, else the latest reply's.
  const sharedId = busy ? "typing" : lastMylo?.id;

  const composer = (
    <motion.form layoutId="sty-composer" transition={SPRING} className="sty-composer"
      onSubmit={(e) => { e.preventDefault(); send(draft); }}>
      <textarea ref={input} rows={1} value={draft} maxLength={1000} disabled={busy}
        placeholder={busy ? "Mylo is styling…" : "e.g. dinner in the West End, smart casual"}
        aria-label="Message to Mylo, your stylist"
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(draft); } }} />
      <button type="submit" className="sty-send" disabled={busy || !draft.trim()} aria-label="Send"><ArrowUp size={18} /></button>
    </motion.form>
  );

  return (
    <MotionConfig reducedMotion="user">
      <div className="sty">
        <section className={`sty-card${empty ? " is-empty" : ""}`}>
          <header className="sty-head">
            <div className="sty-head-text">
              <h1>Personal Stylist</h1>
              <p>Outfits from the clothes you own.</p>
            </div>
            <span className="spacer" />
            {messages.length > 0 && <button className="link-button small" onClick={newChat} disabled={busy}>New chat</button>}
            <button className="sty-tool" onClick={() => setRulesOpen({})} aria-label="Style rules">
              <Settings size={16} /><span className="sty-tool-label">Style rules</span>
            </button>
          </header>

          <LayoutGroup>
            {empty ? (
              <div className="sty-welcome">
                <motion.div layoutId="mylo" transition={SPRING} className="sty-hero">
                  <Art src={HERO.src} fallback={HERO.fallback} className="sty-hero-img" />
                </motion.div>
                <h2>Where are we going? 👋</h2>
                <p className="sty-welcome-sub">
                  {count === null ? "I'll style you from the clothes you own."
                    : count === 0 ? "Add a few pieces to your wardrobe and I'll style you from them."
                    : `I'll style you from the ${count} ${count === 1 ? "piece" : "pieces"} you own.`}
                </p>
                <div className="sty-chips">
                  {CHIPS.map((c) => <button key={c} className="sty-chip" onClick={() => send(c)}>{c}</button>)}
                </div>
                {composer}
                {error && <p className="error small" role="alert">{error}</p>}
              </div>
            ) : (
              <>
                <div className="sty-thread" ref={thread} aria-live="polite">
                  <div className="sty-thread-in" ref={inner}>
                  {messages.map((m) => (
                    <Message key={m.id} m={m} shared={m.id === sharedId} last={m.id === lastMylo?.id && !busy} busy={busy}
                      onQuick={act} onSaved={() => { setSavedTick((t) => t + 1); notifyWardrobeChanged(); }}
                      onSwapped={onSwapped} onRules={(offer) => setRulesOpen({ offer })} />
                  ))}
                  {busy && (
                      <motion.div key="typing" className="sty-msg mylo" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
                        <Face shared={sharedId === "typing"} thinking={!streaming} />
                        <div className="sty-bubble">
                          {streaming ? <RichText text={streaming} /> : (
                            <span className="sty-typing" aria-label="Mylo is thinking">
                              <span className="dots"><i /><i /><i /></span>
                              {status && <span className="sty-status">{status}</span>}
                            </span>
                          )}
                        </div>
                      </motion.div>
                  )}
                  {error && <p className="error small sty-error" role="alert">{error}</p>}
                  </div>
                </div>
                {composer}
              </>
            )}
          </LayoutGroup>
        </section>

        <div className="sty-saved" id="saved"><SavedOutfits refresh={savedTick} /></div>
        {rulesOpen && <StyleRules offer={rulesOpen.offer} onClose={() => setRulesOpen(null)} />}
      </div>
    </MotionConfig>
  );
}

function Message({ m, shared, last, busy, onQuick, onSaved, onSwapped, onRules }: {
  m: StylistMessage; shared: boolean; last: boolean; busy: boolean;
  onQuick: (label: string) => void; onSaved: () => void; onSwapped: (o: Outfit) => void;
  onRules: (offer: Partial<Rules>) => void;
}) {
  if (m.role === "user") return <div className="sty-msg user"><div className="sty-bubble">{m.content}</div></div>;
  const p = m.payload ?? {};
  const looks = m.outfits ?? (m.outfit ? [m.outfit] : []);
  const wanted = p.outfit_ids?.length ?? (p.outfit_id ? 1 : 0);
  return (
    <div className="sty-msg mylo" data-mid={m.id}>
      <Face shared={shared} />
      <div className="sty-stack">
        <div className={`sty-bubble${p.error ? " err" : ""}`}><RichText text={m.content} /></div>
        {looks.length > 0 && <Looks looks={looks} busy={busy} onSave={onSaved} onSwapped={onSwapped} />}
        {wanted > looks.length && (
          <p className="sty-muted">{looks.length ? "One of these looks was deleted." : "This outfit was deleted."}</p>
        )}
        {p.saved_hint && <a className="sty-hint" href="#saved">Your &lsquo;{p.saved_hint.name}&rsquo; look would work here too</a>}
        {p.link && <Link className="sty-link" href={p.link.href}>{p.link.label}</Link>}
        {p.rule_offer && <button className="sty-link" onClick={() => onRules(p.rule_offer!)}>Save to my style rules</button>}
        {last && p.quick && p.quick.length > 0 && (
          <div className="sty-chips left">{p.quick.map((q) => <button key={q} className="sty-chip" disabled={busy} onClick={() => onQuick(q)}>{q}</button>)}</div>
        )}
      </div>
    </div>
  );
}

/** Up to three looks: flip between them with the tabs. */
function Looks({ looks, busy, onSave, onSwapped }: {
  looks: Outfit[]; busy: boolean; onSave: () => void; onSwapped: (o: Outfit) => void;
}) {
  const [i, setI] = useState(0);
  const at = Math.min(i, looks.length - 1);
  const label = (o: Outfit, n: number) => o.name || o.look_name || `Look ${n + 1}`;
  return (
    <div className="sty-looks">
      {looks.length > 1 && (
        <div className="sty-look-tabs" role="tablist" aria-label="Looks">
          {looks.map((o, n) => (
            <button key={o.id} role="tab" aria-selected={n === at} className={`sty-look-tab${n === at ? " on" : ""}`}
              onClick={() => setI(n)}>
              <span className="n">{n + 1}</span>{label(o, n)}
            </button>
          ))}
        </div>
      )}
      <div role={looks.length > 1 ? "tabpanel" : undefined}>
        <OutfitCard key={looks[at].id}
          outfit={{ ...looks[at], name: looks.length > 1 ? null : looks[at].name || looks[at].look_name || null }}
          busy={busy} onSave={onSave} onSwapped={onSwapped} />
      </div>
    </div>
  );
}
