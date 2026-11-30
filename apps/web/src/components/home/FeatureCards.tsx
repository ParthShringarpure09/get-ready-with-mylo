"use client";

import Link from "next/link";
import { ArrowRight, Hanger, Newspaper, Sparkles, Suitcase } from "../Icons";
import { setMood } from "./mood";

const CARDS = [
  { href: "/wardrobe", title: "Wardrobe", text: "Your digital wardrobe, beautifully organised.", icon: Hanger, tone: "#9c6b4e" },
  { href: "/stylist", title: "Personal Stylist", text: "Discover outfits that match your style.", icon: Sparkles, tone: "#9a6440" },
  { href: "/travel", title: "Travel Suitcase", text: "Pack smarter for every journey.", icon: Suitcase, tone: "#7a4a5f" },
  { href: "/news", title: "Daily Fashion News", text: "Discover what’s happening in fashion.", icon: Newspaper, tone: "#8b5a3c" },
];

export function FeatureCards() {
  return (
    <nav className="fcards" aria-label="What Mylo can do">
      {CARDS.map(({ href, title, text, icon: Icon, tone }, i) => (
        <Link key={href} href={href} className="fcard" style={{ "--delay": `${-i * 2.3}s`, "--tone": tone } as React.CSSProperties}
              onMouseEnter={() => setMood("think")} onFocus={() => setMood("think")}>
          <Icon size={34} strokeWidth={1.35} className="fcard-ico" />
          <span className="fcard-body">
            <b>{title}</b>
            <span>{text}</span>
          </span>
          <span className="fcard-go" aria-hidden="true"><ArrowRight size={18} /></span>
        </Link>
      ))}
    </nav>
  );
}
