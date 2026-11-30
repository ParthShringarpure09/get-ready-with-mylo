"use client";
import "@fontsource/caveat/600.css";

import { useSession } from "@/components/Session";
import { StylistChat } from "@/components/stylist/StylistChat";

export default function Stylist() {
  const { me } = useSession();
  if (!me) return null;
  return <StylistChat />;
}
