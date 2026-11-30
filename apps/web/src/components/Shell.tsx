"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useSession } from "./Session";
import { MyloAvatar, MyloGreeting, MyloPanel, MyloProvider, useMylo } from "./Assistant";
import { Hanger, Home, Plus, User } from "./Icons";
import { isCurrent, TopNav } from "./TopNav";
import { WardrobeDialogs } from "./WardrobeDialogs";
import { GuidePanel } from "./guide/GuidePanel";

function Frame({ children }: { children: React.ReactNode }) {
  const { me } = useSession();
  const path = usePathname();
  const { open, setOpen, processing, pending, setDialog } = useMylo();
  if (!me) return null;
  const current = (href: string) => (isCurrent(path, href) ? "page" : undefined);

  return (
    <>
      <a href="#main" className="visually-hidden">Skip to content</a>
      <TopNav />
      <main className={path === "/" ? "page-home" : "page"} id="main">{children}</main>

      <nav className="tabs" aria-label="Sections">
        <Link href="/" aria-current={current("/")}><Home size={22} />Home</Link>
        <Link href="/wardrobe" aria-current={current("/wardrobe")}><Hanger size={22} />Wardrobe</Link>
        <button onClick={() => setDialog("photo")} aria-label="Add photos">
          <span className="plus">{processing ? <span className="busy light" /> : <Plus size={22} />}</span>
        </button>
        <button className={open ? "on" : undefined} onClick={() => setOpen(!open)}>
          <MyloAvatar size={21} thin />Mylo
          {pending > 0 && <span className="n">{pending}</span>}
        </button>
        <Link href="/account" aria-current={current("/account")}><User size={22} />You</Link>
      </nav>

      {/* The homepage has its own Mylo (a guide to the platform); the wardrobe chat is everywhere else. */}
      {path === "/" ? <GuidePanel /> : path === "/stylist" ? null : <MyloPanel />}
      {path !== "/stylist" && <MyloGreeting />}
      <WardrobeDialogs />
    </>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const { me } = useSession();
  // Signed out: the sign-in page draws its own full-screen layout.
  if (!me) return <main>{children}</main>;
  return <MyloProvider><Frame>{children}</Frame></MyloProvider>;
}
