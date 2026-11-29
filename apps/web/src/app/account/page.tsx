"use client";

import { useState } from "react";
import { api, API, ApiError, json } from "@/lib/api";
import { useSession } from "@/components/Session";
import { Alert, Download, SignOut, Trash } from "@/components/Icons";

export default function AccountPage() {
  const { me, signOut } = useSession();
  const [password, setPassword] = useState("");
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function deleteAccount(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/me", { method: "DELETE", body: json({ password }) });
      // Full page load: drops every bit of client state from the old account.
      window.location.assign("/login?deleted=1");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't delete the account. Try again.");
      setBusy(false);
    }
  }

  return (
    <>
      <title>Account · Mylo</title>
      <div className="head">
        <div>
          <h1>Account</h1>
          <p className="sub">Signed in as {me?.user.email}</p>
        </div>
      </div>

      <div className="settings">
        <section className="panel">
          <div className="stack s">
            <h2>Download your data</h2>
            <p className="muted small">
              A zip of everything Mylo stores about you: your account, wardrobe, photo analyses, your photos
              and the generated product images. Available once every 10 minutes.
            </p>
          </div>
          <a className="btn secondary" href={`${API}/me/export`} download><Download size={18} /> Download my data</a>
        </section>

        <section className="panel">
          <div className="stack s">
            <h2>Sign out</h2>
            <p className="muted small">Signs you out on this device.</p>
          </div>
          <button className="btn secondary" onClick={signOut}><SignOut size={18} /> Sign out</button>
        </section>

        <section className="panel" style={{ borderColor: "var(--bad-line)", display: "block" }}>
          <div className="stack">
            <div className="stack s">
              <h2>Delete your account</h2>
              <p className="muted small prose">
                Permanently deletes your account, every garment, photo and generated image, straight away.
                This can&apos;t be undone, so download your data first if you want to keep it.
              </p>
            </div>
            <form className="stack" onSubmit={deleteAccount} style={{ maxWidth: 420 }}>
              <div>
                <label htmlFor="pw">Password</label>
                <input id="pw" type="password" autoComplete="current-password" required
                       value={password} onChange={(e) => setPassword(e.target.value)} />
              </div>
              <label className="check">
                <input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} />
                I understand my wardrobe and photos will be deleted permanently.
              </label>
              {error && <p className="notice error" role="alert"><Alert size={18} />{error}</p>}
              <div>
                <button type="submit" className="btn danger solid" disabled={!sure || !password || busy}>
                  <Trash size={18} /> {busy ? "Deleting…" : "Delete my account"}
                </button>
              </div>
            </form>
          </div>
        </section>
      </div>
    </>
  );
}
