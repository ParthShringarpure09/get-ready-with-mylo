"use client";

import { Sparkles } from "@/components/Icons";
import { ComingSoon } from "@/components/home/ComingSoon";

export default function Stylist() {
  return (
    <ComingSoon icon={Sparkles} eyebrow="Personal stylist" title="Outfits from what you own"
      text="Mylo will put together looks from your own wardrobe for wherever you're going."
      points={["Outfits for an occasion, built from your clothes", "Matched to the weather where you'll be", "Learns which looks you actually wear"]} />
  );
}
