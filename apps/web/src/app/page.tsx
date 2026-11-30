"use client";
import "@fontsource/caveat/600.css";

import { useSession } from "@/components/Session";
import { ChevronDown } from "@/components/Icons";
import { Hero } from "@/components/home/Hero";
import { FeatureCards } from "@/components/home/FeatureCards";
import { WardrobePreview } from "@/components/home/WardrobePreview";
import { NewsSection, StylistSection, TravelSection } from "@/components/home/Editorial";

export default function Home() {
  const { me } = useSession();
  if (!me) return null;
  return (
    <div className="home">
      <div className="home-decor" aria-hidden="true">
        <img className="hd-rail" src="/home/rail.webp" alt="" />
        <img className="hd-plant-l" src="/home/plant-left.webp" alt="" />
        <img className="hd-plant-r" src="/home/plant-right.webp" alt="" />
      </div>
      <div className="home-in">
        <Hero />
        <FeatureCards />
        <a className="home-more" href="#wardrobe-preview" aria-label="Scroll to your wardrobe"><ChevronDown size={18} /></a>
        <WardrobePreview />
        <StylistSection />
        <TravelSection />
        <NewsSection />
      </div>
    </div>
  );
}
