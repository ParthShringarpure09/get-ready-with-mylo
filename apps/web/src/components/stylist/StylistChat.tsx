"use client";

// The Personal Stylist: a full-page chat with Mylo, who builds outfits from
// your own wardrobe. Mylo (large on desktop, small on phones) follows what
// the stylist is actually doing, from the server's events.

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/api";
import { notifyWardrobeChanged } from "@/lib/events";
import { fromServer, MascotState } from "@/lib/mascot";
import {
  Outfit, StyleRules as Rules, StylistMessage, StylistSession, stylistApi, TurnEvent, useTurnStream,
} from "@/lib/stylist";
import { MyloAvatar } from "../Assistant";
import { ArrowUp, Settings } from "../Icons";
import { RichText } from "../guide/RichText";
import { MascotStage } from "./MascotStage";
import { OutfitCard } from "./OutfitCard";
import { SavedOutfits } from "./SavedOutfits";
import { StyleRules } from "./StyleRules";

const STARTERS = ["Date at Wonderbar on Friday", "Girls' night in Merchant City", "Uni tomorrow", "Job interview next week"];
const ACTIONS: Record<string, "accept" | "reject" | "another_look"> = {
  "Yes, build it": "accept", "Something different": "reject", "Another look": "another_look",
};

export function StylistChat() {
  const [session, setSession] = useState<StylistSession | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [turnId, setTurnId] = useState<string | null>(null);
  const [streaming, setStreaming] = useState("");
  const [mascot, setMascot] = useState<MascotState>("idle");
  const [lines, setLines] = useState<Partial<Record<MascotState, string | null>>>({});
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [rulesOpen, setRulesOpen] = useState<null | { offer?: Partial<Rules> }>(null);
  const [savedTick, setSavedTick] = useState(0);
  const thread = useRef<HTMLDivElement>(null);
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
      const st = fromServer(e.data.state);
      setMascot(st);
      if (e.data.line) setLines((l) => ({ ...l, [st]: e.data.line }));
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
    setSession((s) => { if (s) load(s.id).catch(() => undefined); return s; });
    setMascot((m) => (m === "reveal" || m === "oops" ? m : "idle"));
  }, [load]);

  useTurnStream(turnId, onEvent, onEnd);

  // Back to idle a little after the reveal (the look is on screen by then).
  useEffect(() => {
    if (mascot !== "reveal" && mascot !== "celebrate" && mascot !== "oops") return;
    const t = setTimeout(() => setMascot((m) => (m === mascot ? "idle" : m)), 3500);
    return () => clearTimeout(t);
  }, [mascot]);

  useEffect(() => {
    thread.current?.scrollTo({ top: thread.current.scrollHeight, behavior: "smooth" });
  }, [session?.messages.length, streaming, busy]);

  const ensureSession = async (): Promise<StylistSession> => {
    if (session) return session;
    const s = await stylistApi.create();
    setSession(s);
    return s;
  };

  const start = (msg: StylistMessage, turn: string) => {
    setSession((s) => (s ? { ...s, messages: [...s.messages, msg] } : s));
    setLines({});
    setTurnId(turn);
    setMascot("researching");
  };

  const fail = (e: unknown) => {
    setError(e instanceof ApiError ? e.message : "Couldn't reach Mylo. Check your connection and try again.");
    setMascot("oops");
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
    try { setSession(await stylistApi.create()); setMascot("idle"); } catch (e) { fail(e); }
  };

  const onSwapped = (o: Outfit) => {
    if (session) load(session.id).catch(() => undefined);
    void o;
  };

  const messages = session?.messages ?? [];
  const lastMylo = [...messages].reverse().find((m) => m.role === "mylo");
  const status = busy ? (lines[mascot] ?? null) : null;

  return (
    <div className="sty">
      <div className="sty-main">
        <header className="sty-head">
          <span className="sty-head-mylo"><MascotStage state={mascot} lines={lines} compact /></span>
          <div className="sty-head-text">
            <h1>Personal Stylist</h1>
            <p className="muted small">Outfits from the clothes you own.</p>
          </div>
          <span className="spacer" />
          <button className="sty-tool" onClick={() => setRulesOpen({})} aria-label="Style rules"><Settings size={16} /><span className="sty-tool-label">Style rules</span></button>
          {messages.length > 0 && <button className="link-button small" onClick={newChat} disabled={busy}>New chat</button>}
        </header>

        <div className="sty-thread" ref={thread} aria-live="polite">
          {loaded && messages.length === 0 && (
            <div className="sty-msg mylo sty-welcome">
              <MyloAvatar size={30} />
              <div className="sty-bubble">
                <p><b>Where are we going?</b> 👗</p>
                <p>Tell me the occasion and I&apos;ll style you from your own wardrobe. Every piece I pick is something you already own.</p>
                <div className="sty-chips">{STARTERS.map((s) => <button key={s} className="my-chip" onClick={() => send(s)}>{s}</button>)}</div>
              </div>
            </div>
          )}
          {messages.map((m) => (
            <Message key={m.id} m={m} last={m.id === lastMylo?.id && !busy} busy={busy}
              onQuick={act} onSaved={() => { setMascot("celebrate"); setSavedTick((t) => t + 1); notifyWardrobeChanged(); }}
              onSwapped={onSwapped} onRules={(offer) => setRulesOpen({ offer })} />
          ))}
          {busy && (
            <div className="sty-msg mylo">
              <MyloAvatar size={30} />
              <div className="sty-bubble">
                {streaming ? <RichText text={streaming} /> : (
                  <span className="sty-typing"><span className="dots"><i /><i /><i /></span>{status || "Mylo is thinking…"}</span>
                )}
              </div>
            </div>
          )}
          {error && <p className="error small sty-error" role="alert">{error}</p>}
        </div>

        <form className="sty-composer" onSubmit={(e) => { e.preventDefault(); send(draft); }}>
          <textarea rows={1} value={draft} maxLength={1000} disabled={busy}
            placeholder={busy ? "Mylo is styling…" : "Where are you going?"}
            aria-label="Message to Mylo, your stylist"
            onFocus={() => { if (!busy && mascot === "idle") setMascot("listening"); }}
            onBlur={() => { if (!busy && mascot === "listening") setMascot("idle"); }}
            onChange={(e) => { setDraft(e.target.value); if (!busy && mascot !== "listening") setMascot("listening"); }}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(draft); } }} />
          <button type="submit" className="sty-send" disabled={busy || !draft.trim()} aria-label="Send"><ArrowUp size={18} /></button>
        </form>
      </div>

      <aside className="sty-side" aria-label="Mylo">
        <MascotStage state={mascot} lines={lines} />
      </aside>

      <div className="sty-saved" id="saved"><SavedOutfits refresh={savedTick} /></div>

      {rulesOpen && <StyleRules offer={rulesOpen.offer} onClose={() => setRulesOpen(null)} />}
    </div>
  );
}

function Message({ m, last, busy, onQuick, onSaved, onSwapped, onRules }: {
  m: StylistMessage; last: boolean; busy: boolean;
  onQuick: (label: string) => void; onSaved: () => void; onSwapped: (o: Outfit) => void;
  onRules: (offer: Partial<Rules>) => void;
}) {
  if (m.role === "user") return <div className="sty-msg user"><div className="sty-bubble">{m.content}</div></div>;
  const p = m.payload ?? {};
  return (
    <div className="sty-msg mylo">
      <MyloAvatar size={30} />
      <div className="sty-stack">
        <div className={`sty-bubble${p.error ? " err" : ""}`}><RichText text={m.content} /></div>
        {m.outfit && (
          <OutfitCard outfit={m.outfit} busy={busy} onSave={onSaved} onSwapped={onSwapped}
            onAnother={last ? () => onQuick("Another look") : undefined} />
        )}
        {p.outfit_id && m.outfit === null && <p className="muted small">This outfit was deleted.</p>}
        {p.saved_hint && (
          <a className="sty-hint" href="#saved">Your &lsquo;{p.saved_hint.name}&rsquo; look would work here too</a>
        )}
        {p.link && <Link className="sty-link" href={p.link.href}>{p.link.label}</Link>}
        {p.rule_offer && <button className="sty-link" onClick={() => onRules(p.rule_offer!)}>Save to my style rules</button>}
        {last && p.quick && p.quick.length > 0 && !m.outfit && (
          <div className="sty-chips">{p.quick.map((q) => <button key={q} className="my-chip" onClick={() => onQuick(q)}>{q}</button>)}</div>
        )}
      </div>
    </div>
  );
}
