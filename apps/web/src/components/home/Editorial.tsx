"use client";

// Stylist (live), Travel and News (still being built: each says plainly what
// it will do and that it is on its way, with no invented trips or headlines).

import Link from "next/link";
import { ArrowRight, Newspaper, Sparkles, Suitcase } from "../Icons";
import { GarmentArt } from "../GarmentArt";
import { Reveal } from "./Reveal";

function Soon() { return <span className="soon">Coming soon</span>; }

export function StylistSection() {
  return (
    <Reveal className="hsec hsec-flip">
      <div className="hsec-visual ed ed-stylist">
        <Sparkles size={26} strokeWidth={1.4} className="ed-mark" />
        <div className="ed-outfit">
          <span className="ed-piece p1"><GarmentArt kind="shirt" hex="#e9dfcf" /></span>
          <span className="ed-piece p2"><GarmentArt kind="trousers" hex="#5b5048" /></span>
          <span className="ed-piece p3"><GarmentArt kind="trainers" hex="#f4f1ec" /></span>
        </div>
      </div>
      <div className="hsec-copy">
        <p className="hsec-eyebrow">Personal stylist</p>
        <h2>Outfits from<br />what you own</h2>
        <p>Tell Mylo where you&rsquo;re going. He checks the weather there, sketches a look and builds it from your own wardrobe, saying honestly when a piece is a stand-in.</p>
        <Link href="/stylist" className="hsec-link">Get styled <ArrowRight size={17} /></Link>
      </div>
    </Reveal>
  );
}

export function TravelSection() {
  return (
    <Reveal className="hsec">
      <div className="hsec-visual ed ed-travel">
        <Suitcase size={26} strokeWidth={1.4} className="ed-mark" />
        <div className="ed-case">
          <span className="ed-fold"><GarmentArt kind="jumper" hex="#c9b49a" /></span>
          <span className="ed-fold"><GarmentArt kind="jeans" hex="#5f7fa8" /></span>
          <span className="ed-fold"><GarmentArt kind="tshirt" hex="#f3ead8" /></span>
          <span className="ed-fold"><GarmentArt kind="boots" hex="#6b4a35" /></span>
        </div>
      </div>
      <div className="hsec-copy">
        <p className="hsec-eyebrow">Travel suitcase</p>
        <h2>Pack smarter for<br />every journey</h2>
        <p>Give Mylo your dates and destination and he&rsquo;ll build a packing list from clothes you already have &mdash; nothing forgotten, nothing extra.</p>
        <Soon />
        <Link href="/travel" className="hsec-link">See what&rsquo;s planned <ArrowRight size={17} /></Link>
      </div>
    </Reveal>
  );
}

export function NewsSection() {
  return (
    <Reveal className="hsec hsec-flip">
      <div className="hsec-visual ed ed-news">
        <Newspaper size={26} strokeWidth={1.4} className="ed-mark" />
        <div className="ed-paper">
          <span className="ed-mast">The Daily Edit</span>
          <span className="ed-rule" />
          <span className="ed-lines"><i /><i /><i /><i /></span>
          <span className="ed-lines short"><i /><i /><i /></span>
        </div>
      </div>
      <div className="hsec-copy">
        <p className="hsec-eyebrow">Daily fashion news</p>
        <h2>What&rsquo;s happening<br />in fashion</h2>
        <p>A short daily read on trends, drops and the season ahead, with notes on how it fits the clothes you own.</p>
        <Soon />
        <Link href="/news" className="hsec-link">See what&rsquo;s planned <ArrowRight size={17} /></Link>
      </div>
    </Reveal>
  );
}
