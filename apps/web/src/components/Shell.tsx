"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useSession } from "./Session";
import { clearMyloSession, MyloAvatar, MyloGreeting, MyloPanel, MyloProvider, useFirstName, useMylo } from "./Assistant";
import { Hanger, Home, Plus, Review, Settings, SignOut, Sparkle, User } from "./Icons";
import { UploadProvider, useUpload } from "./Uploads";

const NAV = [
  { href: "/home", label: "Home", icon: Home },
  { href: "/wardrobe", label: "Wardrobe", icon: Hanger },
];

function MeCard({ email, onSignOut }: { email: string; onSignOut: () => void }) {
  const [open, setOpen] = useState(false);
  const name = useFirstName();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  return (
    <div className="me-card" ref={ref}>
      {open && (
        <div className="me-menu" role="menu">
          <Link href="/account" role="menuitem" onClick={() => setOpen(false)}><User size={16} />Account and data</Link>
          <button role="menuitem" onClick={onSignOut}><SignOut size={16} />Sign out</button>
        </div>
      )}
      <button className="me-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <span className="ini">{(name ?? email)[0]?.toUpperCase()}</span>
        <span style={{ minWidth: 0, flex: 1 }}>
          <span className="me-name">{name ?? email}</span>
          <small className="me-name">{name ? email : "Account"}</small>
        </span>
        <Settings size={16} />
      </button>
    </div>
  );
}

function Frame({ children }: { children: React.ReactNode }) {
  const { me, signOut } = useSession();
  const path = usePathname();
  const router = useRouter();
  const { running } = useUpload();
  const { pending, pickPhoto, showReview } = useMylo();
  if (!me) return null;
  const leave = () => { clearMyloSession(); signOut(); };
  const current = (href: string) => (path.startsWith(href) ? "page" : undefined);
  const onHome = path === "/home";
  // Mylo's actions run in the conversation on Home.
  const goHome = (run: () => void) => () => { run(); if (!onHome) router.push("/home"); };

  return (
    <>
      <a href="#main" className="visually-hidden">Skip to content</a>
      <div className="app">
        <aside className="side" aria-label="Main">
          <Link href="/home" className="brand"><span className="mark">M</span>Mylo</Link>
          {NAV.map(({ href, label, icon: Icon }) => (
            <Link key={href} href={href} className="nav-item" aria-current={current(href)}>
              <Icon size={18} />{label}
              {href === "/home" && running && <span className="busy" aria-label="Analysing a photo" title="Analysing your photo" />}
              {href === "/home" && !running && pending > 0 && <span className="n" aria-label={`${pending} to review`}>{pending}</span>}
            </Link>
          ))}
          <div className="sec">Coming soon</div>
          <span className="nav-item dim" aria-disabled="true"><Sparkle size={16} />Outfits<span className="soon">Soon</span></span>
          <MeCard email={me.user.email} onSignOut={leave} />
        </aside>

        <div>
          <header className="phone-top">
            <Link href="/home" className="brand" style={{ padding: 0 }}><span className="mark">M</span>Mylo</Link>
            <Link href="/account" className="ini" aria-label="Account" style={{ textDecoration: "none" }}>{me.user.email[0]?.toUpperCase()}</Link>
          </header>
          <main className={onHome ? "page home-page" : "page"} id="main">{children}</main>
        </div>
      </div>

      <nav className="tabs" aria-label="Main">
        <Link href="/home" aria-current={current("/home")}><MyloAvatar size={21} thin />Home</Link>
        <Link href="/wardrobe" aria-current={current("/wardrobe")}><Hanger size={22} />Wardrobe</Link>
        <button onClick={goHome(pickPhoto)} aria-label={running ? "Add photo, analysing" : "Add photo"}>
          <span className="plus">{running ? <span className="busy light" /> : <Plus size={22} />}</span>
        </button>
        <button onClick={goHome(showReview)}>
          <Review size={22} />Review
          {pending > 0 && <span className="n">{pending}</span>}
        </button>
        <Link href="/account" aria-current={current("/account")}><User size={22} />You</Link>
      </nav>

      {!onHome && <MyloPanel />}
      {!onHome && <MyloGreeting />}
    </>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const { me } = useSession();
  // Signed out: the sign-in page draws its own full-screen layout.
  if (!me) return <main>{children}</main>;
  return <UploadProvider><MyloProvider><Frame>{children}</Frame></MyloProvider></UploadProvider>;
}
