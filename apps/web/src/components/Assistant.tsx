"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Item } from "@/lib/api";
import { useSession } from "./Session";
import { basicArt, itemColour, itemImage } from "./ItemImage";
import { GarmentArt } from "./GarmentArt";
import { ArrowUp, Camera, Close, Receipt, Review, Sparkle, Tee } from "./Icons";
import { CardView } from "./MyloCards";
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

/* ---------- the four things Mylo can do from anywhere ---------- */

export function MyloActions({ size = "large" }: { size?: "large" | "small" }) {
  const { pickPhoto, pickReceipt, showBasics, showReview, pending } = useMylo();
  const actions = [
    { label: "Add photo", hint: "Snap any garment", icon: Camera, run: pickPhoto },
    { label: "Add receipt", hint: "Shops and orders", icon: Receipt, run: pickReceipt },
    { label: "Basic wardrobe", hint: "Everyday pieces", icon: Tee, run: showBasics },
    { label: "Review", hint: pending ? `${pending} waiting` : "Nothing waiting", icon: Review, run: showReview, count: pending },
  ];
  return (
    <div className={`my-actions ${size}`} role="group" aria-label="Things Mylo can do">
      {actions.map(({ label, hint, icon: Icon, run, count }, i) => (
        <button key={label} className="glow" onClick={run} style={{ "--delay": `${-i * 1.6}s` } as React.CSSProperties}>
          <span className="glow-ico"><Icon size={size === "large" ? 19 : 15} /></span>
          <span className="glow-text">
            <b>{label}</b>
            {size === "large" && <small>{hint}</small>}
          </span>
          {!!count && <span className="glow-n" aria-label={`${count} waiting`}>{count}</span>}
        </button>
      ))}
    </div>
  );
}

/* ---------- the conversation ---------- */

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

function Bubble({ m, last }: { m: Msg; last: boolean }) {
  const { retry, setOpen, categories } = useMylo();
  if (m.role === "user") {
    return (
      <div className="my-user">
        {m.image && <img src={m.image} alt="" className="my-user-img" />}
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
              <GarmentRow key={g.id} item={g} category={categories[g.category_id]}
                          onOpen={() => window.matchMedia("(max-width: 820px)").matches && setOpen(false)} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export function MyloThread({ scrollRef }: { scrollRef?: React.RefObject<HTMLDivElement | null> }) {
  const { messages, busy, send } = useMylo();
  const last = messages[messages.length - 1];
  useEffect(() => {
    const el = scrollRef?.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
    else window.scrollTo({ top: document.documentElement.scrollHeight, behavior: "smooth" });
  }, [messages.length, busy, scrollRef]);
  return (
    <>
      {messages.map((m, i) => <Bubble key={m.id} m={m} last={i === messages.length - 1} />)}
      {busy && <div className="my-thinking"><Sparkle size={15} /><span>Looking through your rails&hellip;</span></div>}
      {!busy && last?.role === "assistant" && !last.error && !last.card && (
        <div className="my-sugg follow">
          {["What's in the laundry?", "Any black ones?", "Show my knitwear"].map((s) => (
            <button key={s} className="my-chip" onClick={() => send(s)}>{s}</button>
          ))}
        </div>
      )}
    </>
  );
}

export function MyloComposer({ autoFocus = false, placeholder = "Ask about your clothes…" }: { autoFocus?: boolean; placeholder?: string }) {
  const { send, busy } = useMylo();
  const [draft, setDraft] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { if (autoFocus) input.current?.focus(); }, [autoFocus]);
  useEffect(() => { if (!busy) input.current?.focus({ preventScroll: true }); }, [busy]);
  const go = () => { if (draft.trim() && !busy) { send(draft); setDraft(""); } };
  return (
    <form className="my-composer" onSubmit={(e) => { e.preventDefault(); go(); }}>
      <div className="my-ask">
        <Sparkle size={17} className="my-spark" />
        <textarea
          ref={input} rows={1} value={draft} maxLength={2000} placeholder={placeholder} aria-label="Message to Mylo"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); go(); } }}
        />
        <button type="submit" className="my-send" disabled={busy || !draft.trim()} aria-label="Send"><ArrowUp size={17} /></button>
      </div>
      <small>Mylo answers from your wardrobe only. Outfit ideas are coming soon.</small>
    </form>
  );
}

function Hello({ name }: { name: string | null }) {
  return (
    <div className="my-hello">
      <b>Hi {name ?? "there"} <span aria-hidden="true">👋</span></b>
      <p>I&apos;m Mylo. Ask me about your wardrobe, or add clothes below.</p>
      <img src="/mylo/mylo-sm.webp" alt="" />
    </div>
  );
}

/* ---------- the corner pop-up (every page except Home) ---------- */

export function MyloPanel() {
  const { open, setOpen, messages, busy, reset } = useMylo();
  const name = useFirstName();
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    list.current?.scrollTo({ top: list.current.scrollHeight });
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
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
          <div className="my-who"><b>Mylo</b><small>Wardrobe assistant</small></div>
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
        <div className="my-panel-actions"><MyloActions size="small" /></div>
        <MyloComposer autoFocus />
      </section>
    </>
  );
}

/* ---------- Mylo in the corner ---------- */

const HELLO_CLOSED = "mylo-hello-closed";

/**
 * Mylo always stands in the bottom-right corner. On a new visit he says hello
 * in a card that stays until you close it or start a chat; after that he stays
 * as a small button that opens the chat. (Home is Mylo's own page, so he isn't
 * shown there; on phones the tab bar does this job.)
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
