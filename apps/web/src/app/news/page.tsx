"use client";

import { Newspaper } from "@/components/Icons";
import { ComingSoon } from "@/components/home/ComingSoon";

export default function News() {
  return (
    <ComingSoon icon={Newspaper} eyebrow="Daily fashion news" title="What's happening in fashion"
      text="A short daily read on trends, drops and the season ahead."
      points={["A few stories a day, not a feed", "Notes on how a trend fits clothes you own", "Sources linked on every story"]} />
  );
}
