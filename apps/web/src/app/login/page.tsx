"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError, json } from "@/lib/api";
import { useSession } from "@/components/Session";

export default function LoginPage() {
  const [mode, setMode] = useState<"in" | "up">("in");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { refresh } = useSession();
  const router = useRouter();
  const [deleted, setDeleted] = useState(false);

  useEffect(() => {
    setDeleted(new URLSearchParams(window.location.search).get("deleted") === "1");
  }, []);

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
      setError(e instanceof ApiError ? e.message : "Couldn't reach the Mylo API. Is it running?");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <title>{mode === "in" ? "Sign in · Mylo" : "Create account · Mylo"}</title>
      <div className="auth-card">
        <img className="mylo-fig" src="/mylo/mylo-sm.webp" alt="" width={132} />
        <div className="panel">
          <h1 style={{ margin: "0 0 4px" }}>{mode === "in" ? "Welcome back" : "Meet Mylo"}</h1>
          <p className="muted" style={{ margin: "0 0 20px" }}>
            {mode === "in" ? "Sign in to your wardrobe." : "Photograph your clothes and Mylo catalogues every piece."}
          </p>
          {deleted && <p className="notice ok" role="status">Your account and all its data have been deleted.</p>}
          <form onSubmit={submit}>
            <div className="field">
              <label htmlFor="email">Email</label>
              <input id="email" type="email" autoComplete="email" required value={email}
                     onChange={(e) => setEmail(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="password">Password</label>
              <input id="password" type="password" required minLength={mode === "up" ? 12 : 1}
                     autoComplete={mode === "in" ? "current-password" : "new-password"}
                     value={password} onChange={(e) => setPassword(e.target.value)} />
              {mode === "up" && <p className="muted small">At least 12 characters.</p>}
            </div>
            {error && <p className="notice error" role="alert">{error}</p>}
            <div className="stack" style={{ gap: 10, marginTop: 4 }}>
              <button type="submit" disabled={busy} style={{ width: "100%" }}>
                {busy ? "Please wait…" : mode === "in" ? "Sign in" : "Create account"}
              </button>
              <button type="button" className="link-button" style={{ display: "block", margin: "12px auto 0" }}
                      onClick={() => { setMode(mode === "in" ? "up" : "in"); setError(null); }}>
                {mode === "in" ? "Create an account" : "I already have an account"}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
