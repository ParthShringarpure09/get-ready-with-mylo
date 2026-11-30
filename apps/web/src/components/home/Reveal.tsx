"use client";

// Fades a section in as it scrolls into view (once). Without JavaScript, or
// with reduced motion, the content is simply shown.

import { useEffect, useRef, useState } from "react";

export function Reveal({ children, className = "", as: Tag = "section", id }:
  { children: React.ReactNode; className?: string; as?: "section" | "div"; id?: string }) {
  const ref = useRef<HTMLElement>(null);
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || !("IntersectionObserver" in window)) { setShown(true); return; }
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting) { setShown(true); io.disconnect(); }
    }, { rootMargin: "0px 0px -12% 0px", threshold: 0.12 });
    io.observe(el);
    return () => io.disconnect();
  }, []);
  return (
    // @ts-expect-error -- ref type is the same for both tags
    <Tag ref={ref} id={id} className={`reveal ${shown ? "in" : ""} ${className}`}>{children}</Tag>
  );
}
