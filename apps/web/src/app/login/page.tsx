"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError, json } from "@/lib/api";
import { useSession } from "@/components/Session";
import { Alert, Check } from "@/components/Icons";

export default function LoginPage() {
  const [mode, setMode] = useState<"in" | "up">("in");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [deleted, setDeleted] = useState(false);
  const { me, refresh } = useSession();
  const router = useRouter();

  useEffect(() => {
    setDeleted(new URLSearchParams(window.location.search).get("deleted") === "1");
  }, []);
  useEffect(() => {
    if (me) router.replace("/wardrobe");
  }, [me, router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "up") {
        await api("/auth/register", { method: "POST", body: json({ email, password }) });
      }
      await api("/auth/login", { method: "POST", body: json({ email, password }) });
      await refresh();
      router.replace("/wardrobe");
    } catch (e) {
      setError(e instanceof ApiError && e.status < 500 ? e.message : "Couldn't reach Mylo. Try again in a moment.");
    } finally {
      setBusy(false);
    }
  }

  const signingUp = mode === "up";

  return (
    <div className="auth">
      <title>{signingUp ? "Create account · Mylo" : "Sign in · Mylo"}</title>
      <section className="auth-brand" aria-label="About Mylo">
        <div style={{ position: "relative", zIndex: 1, paddingRight: 48 }}>
          <span className="wordmark">Mylo<i>.</i></span>
          <h1 style={{ marginTop: 56 }}>Your wardrobe, from your own photos.</h1>
          <ol>
            <li><span className="k">1</span><span><b>Photograph your clothes</b>On a hanger, laid flat or worn.</span></li>
            <li><span className="k">2</span><span><b>Check what Mylo found</b>Every detail is marked as seen in the photo or guessed.</span></li>
            <li><span className="k">3</span><span><b>See it all in one place</b>Clean product images, searchable by what you need.</span></li>
          </ol>
        </div>
        <div className="ruler" aria-hidden="true" />
      </section>

      <section className="auth-form">
        <form onSubmit={submit} noValidate={false}>
          <div className="stack s">
            <h2 style={{ fontSize: "var(--t-xl)" }}>{signingUp ? "Create your account" : "Welcome back"}</h2>
            <p className="muted">{signingUp ? "It takes a few seconds." : "Sign in to see your wardrobe."}</p>
          </div>
          {deleted && (
            <p className="notice ok" role="status"><Check size={18} />Your account and all its data have been deleted.</p>
          )}
          <div>
            <label htmlFor="email">Email</label>
            <input id="email" type="email" autoComplete="email" required value={email}
                   onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div>
            <label htmlFor="password">Password</label>
            <input id="password" type="password" required minLength={signingUp ? 12 : 1}
                   autoComplete={signingUp ? "new-password" : "current-password"}
                   value={password} onChange={(e) => setPassword(e.target.value)} />
            {signingUp && <p className="hint">At least 12 characters. A short phrase is easiest to remember.</p>}
          </div>
          {error && <p className="notice error" role="alert"><Alert size={18} />{error}</p>}
          <button className="btn lg block" type="submit" disabled={busy}>
            {busy ? "One moment…" : signingUp ? "Create account" : "Sign in"}
          </button>
          <p className="small muted" style={{ textAlign: "center" }}>
            {signingUp ? "Already have an account? " : "New to Mylo? "}
            <button type="button" className="link" onClick={() => { setMode(signingUp ? "in" : "up"); setError(null); }}>
              {signingUp ? "Sign in" : "Create an account"}
            </button>
          </p>
        </form>
      </section>
    </div>
  );
}
