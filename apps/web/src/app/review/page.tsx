"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { API, api, ApiError, Capture, Category, groupCategories, Item, json } from "@/lib/api";
import { Attributes } from "@/components/Attributes";
import { useMyloOptional } from "@/components/MyloHub";
import { notifyWardrobeChanged } from "@/lib/events";

function CaptureCard({
  capture, categories, onDone,
}: { capture: Capture; categories: Category[]; onDone: (msg: string) => void }) {
  const g = capture.garment;
  const aiCategory = categories.find((c) => c.is_leaf && c.name === g.category);
  // Added back after being deleted: start from how the owner had it.
  const prev = capture.previous;
  const prevCategory = categories.find((c) => c.is_leaf && c.id === prev?.category_id);
  const [title, setTitle] = useState(prev?.title || g.short_name || g.name);
  const [categoryId, setCategoryId] = useState(prevCategory?.id ?? aiCategory?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function act(kind: "confirm" | "reject") {
    setBusy(true);
    setError(null);
    try {
      if (kind === "confirm") {
        const item = await api<Item>(`/captures/${capture.id}/confirm`, {
          method: "POST",
          body: json({ title, category_id: categoryId || undefined }),
        });
        notifyWardrobeChanged();
        onDone(`Added “${item.title}” to your wardrobe.`);
      } else {
        await api(`/captures/${capture.id}/reject`, { method: "POST" });
        onDone(`Discarded “${g.name}”.`);
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong.");
      setBusy(false);
    }
  }

  return (
    <article className="panel review" aria-label={g.name}>
      <img className="review-img" src={`${API}/captures/${capture.id}/image`} alt={`Crop of ${g.name} from your photo`} />
      <div className="stack">
        {capture.previously_removed && (
          <p className="muted small" style={{ margin: 0 }}>You removed this earlier. Add it back, or discard it.</p>
        )}
        {capture.needs_better_photo ? (
          <p className="notice warn" style={{ margin: 0 }}>
            Mostly hidden in this photo, so no product image will be made automatically. Details below may be
            incomplete. You can still make one from the garment&apos;s page, or upload a clearer photo.
          </p>
        ) : (g.visibility === "partial" || g.cut_off_by_frame) && (
          <p className="muted small" style={{ margin: 0 }}>
            Partly {g.cut_off_by_frame ? "outside the photo" : "hidden"}: anything not visible is marked
            &ldquo;Not visible&rdquo;, and the product image fills in the hidden parts.
          </p>
        )}
        <div className="row">
          <div style={{ flex: "2 1 220px" }}>
            <label htmlFor={`t-${capture.id}`}>Name</label>
            <input id={`t-${capture.id}`} type="text" value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div style={{ flex: "1 1 180px" }}>
            <label htmlFor={`c-${capture.id}`}>Category</label>
            <select id={`c-${capture.id}`} value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
              {!aiCategory && <option value="">Choose…</option>}
              {groupCategories(categories).map(({ parent, leaves }) => (
                <optgroup key={parent.id} label={parent.name}>
                  {leaves.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </optgroup>
              ))}
            </select>
          </div>
        </div>
        <p style={{ margin: 0 }}>{g.descriptions.visual}</p>
        <Attributes ai={g} />
        {error && <p className="notice error" role="alert">{error}</p>}
        <div className="row">
          <button onClick={() => act("confirm")} disabled={busy || !categoryId || !title.trim()}>
            {capture.previously_removed ? "Add back to wardrobe" : "Add to wardrobe"}
          </button>
          <button className="secondary" onClick={() => act("reject")} disabled={busy}>Discard</button>
          <span className="spacer" />
        </div>
      </div>
    </article>
  );
}

export default function ReviewPage() {
  const [captures, setCaptures] = useState<Capture[] | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const hub = useMyloOptional();
  const running = hub?.processing ?? false;

  useEffect(() => {
    Promise.all([api<Capture[]>("/captures?review_status=PENDING"), api<Category[]>("/categories")])
      .then(([c, cats]) => { setCaptures(c); setCategories(cats); })
      .catch((e) => setError(e instanceof ApiError ? e.message : "Couldn't load garments to review."));
  }, [running]); // reload when a running analysis finishes

  return (
    <div className="col wide">
      <title>Review · Mylo</title>
      <div className="head center">
        <div>
          <h1>Review</h1>
          <p className="sub">
            Check what Mylo found in your photos. Fix the name or category if needed, then add each garment
            to your wardrobe or discard it. “Seen in photo” details were visible; “Mylo's guess” details were inferred.
          </p>
        </div>
      </div>
      {running && (
        <p className="notice" role="status">Mylo is still analysing your photo. New garments will appear here when it finishes.</p>
      )}
      {message && <p className="notice ok" role="status">{message}</p>}
      {error && <p className="notice error" role="alert">{error}</p>}
      {captures?.length === 0 && !running && (
        <div className="panel">
          <p style={{ margin: 0 }}>Nothing waiting for review. <button className="link-button" onClick={() => hub?.setDialog("photo")}>Add photos</button> to catalogue more garments.</p>
        </div>
      )}
      {captures?.map((c) => (
        <CaptureCard
          key={c.id}
          capture={c}
          categories={categories}
          onDone={(msg) => { setMessage(msg); setCaptures((all) => all?.filter((x) => x.id !== c.id) ?? null); }}
        />
      ))}
    </div>
  );
}
