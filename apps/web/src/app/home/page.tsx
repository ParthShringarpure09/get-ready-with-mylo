"use client";

import { useEffect, useState } from "react";
import { MyloActions, MyloAvatar, MyloComposer, MyloThread, useFirstName, useMyloOptional } from "@/components/Assistant";

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? "Good evening" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

/** Home: Mylo is the main screen. Everything (photos, receipts, basics,
 * review, questions) happens in one conversation. */
export default function HomePage() {
  const hub = useMyloOptional();
  const name = useFirstName();
  const [hello, setHello] = useState("Hello");
  useEffect(() => setHello(greeting()), []);
  if (!hub) return null; // signed out: Session sends people to sign in

  const empty = hub.messages.length === 0;
  return (
    <div className={empty ? "home empty" : "home"}>
      <title>Mylo</title>
      {empty ? (
        <div className="home-hero">
          <div className="home-fig" aria-hidden="true"><img src="/mylo/mylo-sm.webp" alt="" /></div>
          <h1>{hello}{name ? `, ${name}` : ""}</h1>
          <p className="home-sub">What shall we do with your wardrobe today?</p>
          <MyloComposer placeholder="Ask Mylo about your clothes…" />
          <MyloActions size="large" />
        </div>
      ) : (
        <>
          <header className="home-head">
            <MyloAvatar size={28} />
            <b>Mylo</b>
            <span className="spacer" />
            <button className="link-button small" onClick={hub.reset} disabled={hub.busy}>New chat</button>
          </header>
          <div className="home-thread" aria-live="polite"><MyloThread /></div>
          <div className="home-dock">
            <MyloActions size="small" />
            <MyloComposer />
          </div>
        </>
      )}
    </div>
  );
}
