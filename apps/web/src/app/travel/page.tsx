"use client";

import { Suitcase } from "@/components/Icons";
import { ComingSoon } from "@/components/home/ComingSoon";

export default function Travel() {
  return (
    <ComingSoon icon={Suitcase} eyebrow="Travel suitcase" title="Pack smarter for every journey"
      text="Give Mylo your dates and destination and he'll build a packing list from clothes you already have."
      points={["A list sized to the length of the trip", "Pieces that work together, so you pack less", "Ticks off as you pack"]} />
  );
}
