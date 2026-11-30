"use client";

import Link from "next/link";
import { ArrowRight } from "../Icons";
import { MyloCharacter } from "./MyloCharacter";
import { setMood } from "./mood";

export function Hero() {
  const think = { onMouseEnter: () => setMood("think"), onFocus: () => setMood("think") };
  return (
    <div className="hero">
      <div className="hero-copy">
        <p className="hero-eyebrow">Meet Mylo</p>
        <h1 className="hero-title">Hi! I&rsquo;m Mylo <span className="hero-wave" aria-hidden="true">👋</span></h1>
        <p className="hero-sub">Your personal fashion companion.</p>
        <p className="hero-text">
          Organise your wardrobe, get outfit ideas, pack for trips, and stay on top of what&rsquo;s new in fashion
          &mdash; all in one place.
        </p>
        <Link href="/wardrobe" className="hero-cta" {...think}>
          Explore My Wardrobe <ArrowRight size={18} />
        </Link>
      </div>

      <div className="hero-stage">
        <MyloCharacter />
        <div className="hero-ledge" aria-hidden="true" />
        <p className="hero-note" aria-hidden="true">
          <span>Ready to</span>
          <span className="l2">get dressed?</span>
          <svg viewBox="0 0 60 12"><path d="M2 10 C 18 4, 38 2, 58 3" /></svg>
        </p>
      </div>
    </div>
  );
}
