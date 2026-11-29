"use client";

import { useState } from "react";
import { api, API, ApiError, json } from "@/lib/api";
import { useSession } from "@/components/Session";

export default function AccountPage() {
  const { me } = useSession();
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
      setError(err instanceof ApiError ? err.message : "Could not delete the account. Try again.");
      setBusy(false);
    }
  }

  return (
    <div className="stack" style={{ maxWidth: 560 }}>
      <h1>Account</h1>
      <p className="muted" style={{ margin: 0 }}>Signed in as {me?.user.email}</p>

      <section className="panel stack">
        <h2 style={{ margin: 0 }}>Download your data</h2>
        <p style={{ margin: 0 }}>
          A zip of everything Mylo stores about you: your account, wardrobe, photo analyses,
          your photos and the generated product images. You can download it once every 10 minutes.
        </p>
        <div>
          <a className="button secondary" href={`${API}/me/export`} download>
            Download my data
          </a>
        </div>
      </section>

      <section className="panel stack">
        <h2 style={{ margin: 0 }}>Delete your account</h2>
        <p style={{ margin: 0 }}>
          Deletes your account, every garment, photo and generated image, straight away.
          This can&apos;t be undone. Download your data first if you want to keep it.
        </p>
        <form className="stack" onSubmit={deleteAccount}>
          <div className="field">
            <label htmlFor="pw">Password</label>
            <input id="pw" type="password" autoComplete="current-password" required
                   value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
          <label className="check">
            <input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} />
            I understand my wardrobe and photos will be deleted permanently.
          </label>
          {error && <p className="notice error" role="alert">{error}</p>}
          <div>
            <button type="submit" className="danger" disabled={!sure || !password || busy}>
              {busy ? "Deleting…" : "Delete my account"}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
