"use client";

// The floating top navigation (from the homepage design), used on every
// signed-in page: logo, the five sections in a soft translucent pill, then
// search (asks Mylo), notifications and the profile menu.

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useSession } from "./Session";
import { clearMyloSession, useFirstName, useMylo } from "./Assistant";
import { Bell, Hanger, Home, Newspaper, Search, SignOut, Stylist, Suitcase, User } from "./Icons";

export const SECTIONS = [
  { href: "/", label: "Home", icon: Home },
  { href: "/wardrobe", label: "Wardrobe", icon: Hanger },
  { href: "/stylist", label: "Stylist", icon: Stylist },
  { href: "/travel", label: "Travel", icon: Suitcase },
  { href: "/news", label: "Fashion News", icon: Newspaper },
];

export const isCurrent = (path: string, href: string) => (href === "/" ? path === "/" : path.startsWith(href));

/** A small menu that closes on outside click or Escape. */
function usePopover() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const click = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", click);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", click); document.removeEventListener("keydown", key); };
  }, [open]);
  return { open, setOpen, ref };
}

function Notifications() {
  const { pending, processing, showReview } = useMylo();
  const pop = usePopover();
  const unread = pending > 0 || processing;
  return (
    <div className="tn-pop" ref={pop.ref}>
      <button className="tn-icon" aria-label={unread ? "Notifications, new" : "Notifications"} aria-expanded={pop.open}
              onClick={() => pop.setOpen(!pop.open)}>
        <Bell size={20} />
        {unread && <span className="tn-dot" aria-hidden="true" />}
      </button>
      {pop.open && (
        <div className="tn-menu" role="menu">
          <b className="tn-menu-title">Notifications</b>
          {processing && <p className="tn-note">Mylo is working on your photos…</p>}
          {pending > 0 && (
            <button role="menuitem" onClick={() => { pop.setOpen(false); showReview(); }}>
              {pending} {pending === 1 ? "garment is" : "garments are"} waiting for you to check
            </button>
          )}
          {!unread && <p className="tn-note">You&apos;re all caught up.</p>}
        </div>
      )}
    </div>
  );
}

function Profile() {
  const { me, signOut } = useSession();
  const name = useFirstName();
  const pop = usePopover();
  if (!me) return null;
  const label = name ?? me.user.email;
  return (
    <div className="tn-pop" ref={pop.ref}>
      <button className="tn-avatar" aria-label="Your account" aria-expanded={pop.open} onClick={() => pop.setOpen(!pop.open)}>
        {label[0]?.toUpperCase()}
      </button>
      {pop.open && (
        <div className="tn-menu" role="menu">
          <span className="tn-who"><b>{name ?? "Your account"}</b><small>{me.user.email}</small></span>
          <Link href="/account" role="menuitem" onClick={() => pop.setOpen(false)}><User size={16} />Account and data</Link>
          <button role="menuitem" onClick={() => { clearMyloSession(); signOut(); }}><SignOut size={16} />Sign out</button>
        </div>
      )}
    </div>
  );
}

export function TopNav() {
  const path = usePathname();
  const { openWardrobeChat } = useMylo();
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 8);
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);
  return (
    <header className={scrolled ? "topnav scrolled" : "topnav"}>
      <div className="topnav-in">
        <Link href="/" className="tn-brand" aria-label="Mylo, home"><span className="tn-mark">M</span>Mylo</Link>
        <nav className="tn-links" aria-label="Main">
          {SECTIONS.map(({ href, label, icon: Icon }) => (
            <Link key={href} href={href} aria-current={isCurrent(path, href) ? "page" : undefined}>
              <Icon size={16} />{label}
            </Link>
          ))}
        </nav>
        <div className="tn-right">
          <button className="tn-icon" aria-label="Search your wardrobe with Mylo" onClick={openWardrobeChat}>
            <Search size={20} />
          </button>
          <Notifications />
          <Profile />
        </div>
      </div>
    </header>
  );
}
