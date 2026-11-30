"use client";

import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useSession } from "./Session";
import { ArrowUp, Camera, Close, Receipt, Review, Sparkle } from "./Icons";
import { CardView, LiveGarment } from "./MyloCards";
import { Msg, useMylo } from "./MyloHub";

export { clearMyloSession, MyloProvider, useMylo, useMyloOptional } from "./MyloHub";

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

/* ---------- quick actions under the conversation ---------- */

function MyloActions() {
  const { pickPhoto, pickReceipt, showReview, pending, processing } = useMylo();
  const actions = [
    { label: "Add photos", icon: Camera, run: pickPhoto, busy: processing },
    { label: "Add receipt", icon: Receipt, run: pickReceipt },
    { label: "Review", icon: Review, run: showReview, count: pending },
  ];
  return (
    <div className="my-actions" role="group" aria-label="Things Mylo can do">
      {actions.map(({ label, icon: Icon, run, count, busy }, i) => (
        <button key={label} className="glow" onClick={run} style={{ "--delay": `${-i * 2}s` } as React.CSSProperties}>
          <span className="glow-ico">{busy ? <span className="busy" /> : <Icon size={15} />}</span>
          <b>{label}</b>
          {!!count && <span className="glow-n" aria-label={`${count} waiting`}>{count}</span>}
        </button>
      ))}
    </div>
  );
}

/* ---------- the conversation ---------- */

function Bubble({ m, last }: { m: Msg; last: boolean }) {
  const { retry, setOpen } = useMylo();
  if (m.role === "user") {
    return (
      <div className="my-user">
        {!!m.images?.length && (
          <span className={`my-user-imgs n${Math.min(m.images.length, 4)}`}>
            {m.images.slice(0, 4).map((src, i) => <img key={i} src={src} alt="" />)}
            {m.images.length > 4 && <span className="more">+{m.images.length - 4}</span>}
          </span>
        )}
        {m.content}
      </div>
    );
  }
  return (
    <div className={m.error ? "my-reply error" : m.card ? "my-reply card" : "my-reply"}>
      <MyloAvatar size={24} thin />
      <div className="my-reply-body">
        {m.card ? <CardView msg={m} /> : <p>{m.content}</p>}
        {m.error && last && <button className="link-button small" onClick={retry}>Try again</button>}
        {m.garments && m.garments.length > 0 && (
          <div className="my-rows">
            {m.garments.map((g) => (
              <LiveGarment key={g.id} id={g.id} fallback={g}
                           onOpen={() => window.matchMedia("(max-width: 820px)").matches && setOpen(false)} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function MyloThread({ scrollRef }: { scrollRef: React.RefObject<HTMLDivElement | null> }) {
  const { messages, busy, send } = useMylo();
  const last = messages[messages.length - 1];
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages.length, busy, scrollRef]);
  return (
    <>
      {messages.map((m, i) => <Bubble key={m.id} m={m} last={i === messages.length - 1} />)}
      {busy && <div className="my-thinking"><Sparkle size={15} /><span>Looking through your rails&hellip;</span></div>}
      {!busy && last?.role === "assistant" && !last.error && !last.card && (
        <div className="my-sugg follow">
          {["What's in the laundry?", "Show my jackets", "Find my winter clothes"].map((s) => (
            <button key={s} className="my-chip" onClick={() => send(s)}>{s}</button>
          ))}
        </div>
      )}
    </>
  );
}

function MyloComposer() {
  const { send, busy, pickPhoto, open } = useMylo();
  const [draft, setDraft] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { if (open && !busy) input.current?.focus({ preventScroll: true }); }, [open, busy]);
  const go = () => { if (draft.trim() && !busy) { send(draft); setDraft(""); } };
  return (
    <form className="my-composer" onSubmit={(e) => { e.preventDefault(); go(); }}>
      <div className="my-ask">
        <button type="button" className="my-attach" onClick={pickPhoto} aria-label="Add photos of your clothes" title="Add photos">
          <Camera size={17} />
        </button>
        <textarea
          ref={input} rows={1} value={draft} maxLength={2000} placeholder="Ask Mylo or add clothes…" aria-label="Message to Mylo"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); go(); } }}
        />
        <button type="submit" className="my-send" disabled={busy || !draft.trim()} aria-label="Send"><ArrowUp size={17} /></button>
      </div>
    </form>
  );
}

function Hello({ name }: { name: string | null }) {
  return (
    <div className="my-hello">
      <b>Hi{name ? ` ${name}` : ""}! <span aria-hidden="true">👋</span></b>
      <p>You can add your clothes here, ask me anything about your wardrobe, or let me help you organise it.</p>
      <img src="/mylo/mylo-sm.webp" alt="" />
    </div>
  );
}

/* ---------- the floating chat ---------- */

export function MyloPanel() {
  const { open, setOpen, messages, busy, reset } = useMylo();
  const name = useFirstName();
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    list.current?.scrollTo({ top: list.current.scrollHeight });
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !document.querySelector(".dialog")) setOpen(false); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, setOpen]);

  if (!open) return null;
  return (
    <>
      <div className="my-scrim" onClick={() => setOpen(false)} aria-hidden="true" />
      <section className="my-panel" role="dialog" aria-label="Mylo, your wardrobe assistant">
        <div className="my-grab" aria-hidden="true" />
        <header className="my-head">
          <MyloAvatar size={34} />
          <div className="my-who"><b>Mylo</b><small>Online</small></div>
          <span className="spacer" />
          {messages.length > 0 && (
            <button className="link-button small" onClick={reset} disabled={busy}>New chat</button>
          )}
          <button className="my-close" onClick={() => setOpen(false)} aria-label="Close Mylo"><Close size={18} /></button>
        </header>
        <div className="my-thread" ref={list} aria-live="polite">
          <Hello name={name} />
          <MyloThread scrollRef={list} />
        </div>
        <div className="my-panel-actions"><MyloActions /></div>
        <MyloComposer />
      </section>
    </>
  );
}

/* ---------- Mylo in the corner ---------- */

const HELLO_CLOSED = "mylo-hello-closed";

/**
 * Mylo stands in the bottom-right corner on every page. On a new visit he
 * says hello in a card that stays until closed; when photos finish while the
 * chat is closed, the card tells you. Otherwise he's a small round button.
 */
export function MyloGreeting() {
  const { open, setOpen, notice, clearNotice, processing, openWardrobeChat } = useMylo();
  const name = useFirstName();
  // On the homepage, Mylo is the guide: on wide screens it opens by itself
  // (see GuidePanel); on phones this card says hello instead.
  const onHome = usePathname() === "/";
  const [hello, setHello] = useState(false);
  const [ready, setReady] = useState(false);
  const [wide, setWide] = useState(true);

  useEffect(() => {
    setWide(window.matchMedia("(min-width: 1024px)").matches);
    let closed = false;
    try { closed = sessionStorage.getItem(HELLO_CLOSED) === "1"; } catch { /* private mode */ }
    if (closed) { setReady(true); return; }
    const t = setTimeout(() => { setHello(true); setReady(true); }, 900);
    return () => clearTimeout(t);
  }, []);

  const closeHello = () => {
    setHello(false);
    clearNotice();
    try { sessionStorage.setItem(HELLO_CLOSED, "1"); } catch { /* ignore */ }
  };

  if (open || !ready) return null;
  if ((hello && (!onHome || !wide)) || notice) {
    const homeHello = onHome && !notice;
    return (
      <div className="my-greet" role="status">
        <div className="my-greet-inner">
          <img className="my-greet-fig" src="/mylo/mylo-sm.webp" alt="" />
          <div className="my-greet-text">
            {notice ? <b>{notice}</b> : homeHello
              ? <><b>Hey! I&apos;m Mylo <span aria-hidden="true">👋</span></b><span>Ask me anything about Mylo.</span></>
              : <><b>Hi{name ? ` ${name}` : ""}! <span aria-hidden="true">👋</span></b><span>Add clothes or ask me anything.</span></>}
          </div>
          <button className="my-greet-go" onClick={() => { closeHello(); if (notice) openWardrobeChat(); else setOpen(true); }}>
            {notice ? "Open" : homeHello ? "Chat" : "Ask Mylo"}
          </button>
          <button className="my-greet-x" onClick={closeHello} aria-label="Hide"><Close size={14} /></button>
        </div>
      </div>
    );
  }
  return (
    <button className="my-fab" onClick={() => setOpen(true)} aria-label="Ask Mylo">
      <span className="my-fab-tip">{processing ? "Working on your photos…" : onHome ? "Ask me about Mylo" : "Ask Mylo"}</span>
      <span className="my-fab-ring">
        <img src="/mylo/mylo-bust.webp" alt="" />
        {processing && <span className="my-fab-busy" aria-hidden="true" />}
      </span>
    </button>
  );
}
