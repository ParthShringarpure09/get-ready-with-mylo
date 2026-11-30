"use client";

// The page for a section that is still being built: what it will do, in the
// homepage's style, and a way back to what works today.

import Link from "next/link";
import { ArrowRight } from "../Icons";
import { useMylo } from "../Assistant";

export function ComingSoon({ eyebrow, title, text, points, icon: Icon }: {
  eyebrow: string; title: string; text: string; points: string[];
  icon: (p: { size?: number; strokeWidth?: number }) => React.ReactElement;
}) {
  const { setOpen } = useMylo();
  return (
    <div className="soon-page">
      <div className="soon-card">
        <span className="soon-ico"><Icon size={30} strokeWidth={1.4} /></span>
        <p className="hsec-eyebrow">{eyebrow}</p>
        <h1>{title}</h1>
        <p className="soon-text">{text}</p>
        <ul>{points.map((p) => <li key={p}>{p}</li>)}</ul>
        <span className="soon">Coming soon</span>
        <div className="soon-actions">
          <Link href="/wardrobe" className="hero-cta">Explore My Wardrobe <ArrowRight size={18} /></Link>
          <button className="soon-ask" onClick={() => setOpen(true)}>Ask Mylo</button>
        </div>
      </div>
    </div>
  );
}
