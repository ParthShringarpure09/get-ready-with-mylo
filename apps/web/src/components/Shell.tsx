"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { useSession } from "./Session";
import { api, Capture } from "@/lib/api";
import { Assistant } from "./Assistant";

const NAV = [
  { href: "/wardrobe", label: "Wardrobe" },
  { href: "/upload", label: "Add photo" },
  { href: "/review", label: "Review" },
  { href: "/search", label: "Search" },
];

export function Shell({ children }: { children: React.ReactNode }) {
  const { me, signOut } = useSession();
  const path = usePathname();
  const [pending, setPending] = useState<number | null>(null);

  useEffect(() => {
    if (!me) return;
    api<Capture[]>("/captures?review_status=PENDING")
      .then((c) => setPending(c.length))
      .catch(() => setPending(null));
  }, [me, path]);

  if (!me) return <main className="page narrow">{children}</main>;

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <Link href="/wardrobe" className="wordmark">
            Mylo
          </Link>
          <nav aria-label="Main">
            {NAV.map((n) => (
              <Link
                key={n.href}
                href={n.href}
                className={path.startsWith(n.href) ? "nav-link active" : "nav-link"}
                aria-current={path.startsWith(n.href) ? "page" : undefined}
              >
                {n.label}
                {n.href === "/review" && pending ? <span className="count">{pending}</span> : null}
              </Link>
            ))}
          </nav>
          <div className="account">
            <Link href="/account" className="muted" aria-current={path === "/account" ? "page" : undefined}>
              {me.user.email}
            </Link>
            <button className="link-button" onClick={signOut}>
              Sign out
            </button>
          </div>
        </div>
        <div className="tape" aria-hidden="true" />
      </header>
      <main className="page">{children}</main>
      <Assistant />
    </>
  );
}
