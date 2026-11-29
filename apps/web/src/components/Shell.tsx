"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useSession } from "./Session";
import { api, Capture } from "@/lib/api";
import { clearMyloSession, MyloAvatar, MyloGreeting, MyloPanel, MyloProvider, useFirstName, useMylo } from "./Assistant";
import { Camera, Hanger, Plus, Review, Settings, SignOut, Sparkle, Tee, User } from "./Icons";
import { UploadProvider, useUpload } from "./Uploads";

const NAV = [
  { href: "/wardrobe", label: "Wardrobe", icon: Hanger },
  { href: "/basics", label: "Basic wardrobe", icon: Tee },
  { href: "/upload", label: "Add photo", icon: Camera },
  { href: "/review", label: "Review", icon: Review },
];

function usePending(me: unknown, path: string, jobStatus: string | undefined) {
  const [pending, setPending] = useState(0);
  useEffect(() => {
    if (!me) return;
    api<Capture[]>("/captures?review_status=PENDING")
      .then((c) => setPending(c.length))
      .catch(() => setPending(0));
  }, [me, path, jobStatus]);
  return pending;
}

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
  const { running, job } = useUpload();
  const pending = usePending(me, path, job?.status);
  const { open, setOpen } = useMylo();
  if (!me) return null;
  const leave = () => { clearMyloSession(); signOut(); };
  const current = (href: string) => (path.startsWith(href) ? "page" : undefined);

  return (
    <>
      <a href="#main" className="visually-hidden">Skip to content</a>
      <div className="app">
        <aside className="side" aria-label="Main">
          <Link href="/wardrobe" className="brand"><span className="mark">M</span>Mylo</Link>
          {NAV.map(({ href, label, icon: Icon }) => (
            <Link key={href} href={href} className="nav-item" aria-current={current(href)}>
              <Icon size={18} />{label}
              {href === "/review" && pending > 0 && <span className="n" aria-label={`${pending} waiting`}>{pending}</span>}
              {href === "/upload" && running && <span className="busy" aria-label="Analysing a photo" title="Analysing your photo" />}
            </Link>
          ))}
          <div className="sec">Assistant</div>
          <button className={open ? "nav-item on" : "nav-item"} onClick={() => setOpen(!open)} aria-expanded={open}>
            <MyloAvatar size={20} thin />Ask Mylo<span className="kbd">⌘K</span>
          </button>
          <span className="nav-item dim" aria-disabled="true"><Sparkle size={16} />Outfits<span className="soon">Soon</span></span>
          <MeCard email={me.user.email} onSignOut={leave} />
        </aside>

        <div>
          <header className="phone-top">
            <Link href="/wardrobe" className="brand" style={{ padding: 0 }}><span className="mark">M</span>Mylo</Link>
            <span className="row" style={{ gap: 8 }}>
              {pending > 0 && <Link href="/review" className="pill grey" style={{ textDecoration: "none", padding: "4px 10px" }}>{pending} to review</Link>}
              <Link href="/account" className="ini" aria-label="Account" style={{ textDecoration: "none" }}>{me.user.email[0]?.toUpperCase()}</Link>
            </span>
          </header>
          <main className="page" id="main">{children}</main>
        </div>
      </div>

      <nav className="tabs" aria-label="Main">
        <Link href="/wardrobe" aria-current={current("/wardrobe")}><Hanger size={22} />Wardrobe</Link>
        <Link href="/review" aria-current={current("/review")}>
          <Review size={22} />Review
          {pending > 0 && <span className="n">{pending}</span>}
        </Link>
        <Link href="/upload" aria-current={current("/upload")} aria-label={running ? "Add photo, analysing" : "Add photo"}>
          <span className="plus">{running ? <span className="busy light" /> : <Plus size={22} />}</span>
        </Link>
        <button className={open ? "on" : undefined} onClick={() => setOpen(!open)}>
          <MyloAvatar size={21} thin />Mylo
        </button>
        <Link href="/account" aria-current={current("/account")}><User size={22} />You</Link>
      </nav>

      <MyloPanel />
      <MyloGreeting />
    </>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const { me } = useSession();
  // Signed out: the sign-in page draws its own full-screen layout.
  if (!me) return <main>{children}</main>;
  return <MyloProvider><UploadProvider><Frame>{children}</Frame></UploadProvider></MyloProvider>;
}
