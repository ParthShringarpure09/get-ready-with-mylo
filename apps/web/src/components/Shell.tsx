"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { useSession } from "./Session";
import { api, Capture } from "@/lib/api";
import { Camera, Hanger, Review, Search, SignOut, User } from "./Icons";

const NAV = [
  { href: "/wardrobe", label: "Wardrobe", icon: Hanger },
  { href: "/upload", label: "Add photo", icon: Camera },
  { href: "/review", label: "Review", icon: Review },
  { href: "/search", label: "Search", icon: Search },
];

/** Fired after a capture is confirmed or discarded, so the Review count updates. */
export const CAPTURES_CHANGED = "mylo:captures-changed";

function AccountMenu({ email, onSignOut }: { email: string; onSignOut: () => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", close); };
  }, [open]);

  return (
    <div className="menu" ref={ref}>
      <button className="avatar" aria-haspopup="menu" aria-expanded={open} aria-label="Account menu"
              onClick={() => setOpen((o) => !o)}>
        {email[0]?.toUpperCase()}
      </button>
      {open && (
        <div className="menu-pop" role="menu">
          <div className="who">
            <div className="small muted">Signed in as</div>
            <div style={{ fontWeight: 600, overflowWrap: "anywhere" }}>{email}</div>
          </div>
          <Link href="/account" role="menuitem" onClick={() => setOpen(false)}><User size={18} /> Account and data</Link>
          <button role="menuitem" onClick={onSignOut}><SignOut size={18} /> Sign out</button>
        </div>
      )}
    </div>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const { me, signOut } = useSession();
  const path = usePathname();
  const [pending, setPending] = useState(0);

  const loadPending = useCallback(() => {
    api<Capture[]>("/captures?review_status=PENDING")
      .then((c) => setPending(c.filter((x) => !x.incidental).length))
      .catch(() => setPending(0));
  }, []);

  useEffect(() => {
    if (me) loadPending();
  }, [me, path, loadPending]);
  useEffect(() => {
    window.addEventListener(CAPTURES_CHANGED, loadPending);
    return () => window.removeEventListener(CAPTURES_CHANGED, loadPending);
  }, [loadPending]);

  // Signed out: the sign-in page draws its own full-screen layout.
  if (!me) return <main>{children}</main>;

  const current = (href: string) => (path.startsWith(href) ? "page" : undefined);

  return (
    <>
      <a href="#main" className="visually-hidden">Skip to content</a>
      <header className="bar">
        <div className="bar-inner">
          <Link href="/wardrobe" className="wordmark" aria-label="Mylo, your wardrobe">Mylo<i>.</i></Link>
          <nav className="nav" aria-label="Main">
            {NAV.map((n) => (
              <Link key={n.href} href={n.href} aria-current={current(n.href)}>
                {n.label}
                {n.href === "/review" && pending > 0 && (
                  <span className="count" aria-label={`${pending} waiting`}>{pending}</span>
                )}
              </Link>
            ))}
          </nav>
          <div className="bar-end">
            <AccountMenu email={me.user.email} onSignOut={signOut} />
          </div>
        </div>
        <div className="tape" aria-hidden="true" />
      </header>
      <main className="page" id="main">{children}</main>

      <nav className="tabs" aria-label="Main">
        <Link href="/wardrobe" aria-current={current("/wardrobe")}><Hanger size={22} />Wardrobe</Link>
        <Link href="/search" aria-current={current("/search")}><Search size={22} />Search</Link>
        <Link href="/upload" className="add" aria-current={current("/upload")}>
          <span className="disc"><Camera size={22} /></span>Add
        </Link>
        <Link href="/review" aria-current={current("/review")}>
          <Review size={22} />Review
          {pending > 0 && <span className="count">{pending}</span>}
        </Link>
        <Link href="/account" aria-current={current("/account")}><User size={22} />Account</Link>
      </nav>
    </>
  );
}
