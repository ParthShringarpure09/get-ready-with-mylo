"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { API, api, ApiError, AVAILABILITY, Availability, Category, Item, json } from "@/lib/api";
import { Attributes } from "@/components/Attributes";
import { basicArt, itemColour } from "@/components/ItemImage";
import { notifyWardrobeChanged } from "@/lib/events";
import { GarmentArt } from "@/components/GarmentArt";

const SOURCE: Record<Item["source"], string> = {
  MANUAL: "Added by hand",
  PHOTO_CAPTURE: "Added from a photo",
  SEED: "Sample garment",
};

export default function ItemPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [item, setItem] = useState<Item | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [view, setView] = useState<"photo" | "generated">("photo");
  const [title, setTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const it = await api<Item>(`/wardrobe/items/${id}`);
      setItem(it);
      setTitle(it.title);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load this garment.");
    }
  }, [id]);

  useEffect(() => { load(); api<Category[]>("/categories").then(setCategories).catch(() => {}); }, [load]);

  const rec = item?.attributes?.reconstruction;
  const hasGenerated = rec?.status === "COMPLETED";
  const busyGenerating = rec?.status === "QUEUED" || rec?.status === "PROCESSING";

  // While an image is being generated, check back every few seconds.
  useEffect(() => {
    if (!busyGenerating) return;
    const t = setTimeout(load, 4000);
    return () => clearTimeout(t);
  }, [busyGenerating, load, item]);

  useEffect(() => {
    if (hasGenerated && rec?.fidelity?.status === "pass") setView("generated");
  }, [hasGenerated, rec?.fidelity?.status]);

  async function patch(body: Record<string, unknown>, done: string) {
    setError(null);
    try {
      const it = await api<Item>(`/wardrobe/items/${id}`, { method: "PATCH", body: json(body) });
      setItem(it);
      setMessage(done);
      notifyWardrobeChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't save.");
    }
  }

  async function regenerate() {
    setError(null);
    try {
      await api(`/wardrobe/items/${id}/reconstruct`, { method: "POST" });
      setMessage("Generating a new product image.");
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't start image generation.");
    }
  }

  async function remove() {
    if (!item || !window.confirm(`Delete “${item.title}” and its images? This can't be undone.`)) return;
    try {
      await api(`/wardrobe/items/${id}`, { method: "DELETE" });
      notifyWardrobeChanged(); // Mylo's chat and the grid re-read straight away
      router.replace("/wardrobe");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't delete.");
    }
  }

  if (error && !item) return <p className="notice error">{error} <Link href="/wardrobe">Back to wardrobe</Link></p>;
  if (!item) return <p className="muted">Loading…</p>;

  const attrs = item.attributes ?? {};
  const ai = attrs.ai;
  const user = attrs.user ?? (ai ? {} : Object.fromEntries(
    Object.entries(attrs).filter(([k]) => !["schema_version", "provenance", "reconstruction", "seed_key", "basic_key", "basic_kind", "art_kind", "purchase"].includes(k)),
  ));
  const descriptions = { ...(ai?.descriptions ?? {}), ...(user?.descriptions ?? {}) };
  const category = categories.find((c) => c.id === item.category_id)?.name;
  const colour = itemColour(item);
  const fidelity = rec?.fidelity;

  return (
    <>
      <p className="small"><Link href="/wardrobe">Wardrobe</Link></p>
      <div className="detail">
        <div className="stack">
          <div className="viewer">
            {item.source === "PHOTO_CAPTURE" ? (
              <img
                src={`${API}/wardrobe/items/${item.id}/image${view === "generated" ? "?variant=generated" : ""}`}
                alt={view === "generated" ? `${item.title}, product image made by Mylo` : `${item.title}, from your photo`}
              />
            ) : (
              <div style={{ aspectRatio: "3 / 4", display: "grid", placeItems: "center" }}>
                {basicArt(item) ? <GarmentArt kind={basicArt(item)!.kind} hex={basicArt(item)!.hex} className="garment-art big" />
                  : colour ? <span className="swatch" style={{ background: colour, width: 120, height: 120 }} /> : <span className="muted">No photo</span>}
              </div>
            )}
          </div>
          {item.source === "PHOTO_CAPTURE" && (
            <div className="row">
              <div className="toggle" role="group" aria-label="Image">
                <button aria-pressed={view === "photo"} onClick={() => setView("photo")}>Your photo</button>
                <button aria-pressed={view === "generated"} onClick={() => setView("generated")} disabled={!hasGenerated}>
                  Generated
                </button>
              </div>
              <span className="spacer" />
              <button className="secondary" onClick={regenerate} disabled={busyGenerating}>
                {busyGenerating ? "Generating…" : hasGenerated ? "Regenerate" : "Generate image"}
              </button>
            </div>
          )}
          {view === "generated" && hasGenerated && (
            <p className={fidelity?.status === "pass" ? "notice small" : "notice warn small"}>
              Product image made by Mylo from your photo, not a photograph.{" "}
              {fidelity?.status === "pass"
                ? "Its colour matches your photo."
                : `Its colour may look ${fidelity?.lightness_shift > 0 ? "lighter" : "darker or a different shade"} than the real garment.`}
            </p>
          )}
          {rec?.status === "FAILED" && <p className="notice error small">Mylo couldn&apos;t make a product image this time. Try again.</p>}
          {rec?.status === "NOT_QUEUED" && rec.reason === "needs_better_photo" && (
            <p className="notice warn small">No product image yet: the garment was mostly hidden in the photo. Use &ldquo;Generate image&rdquo; to make one anyway.</p>
          )}
          {rec?.status === "NOT_QUEUED" && rec.reason === "daily_limit" && (
            <p className="notice warn small">No product image yet: today's image limit was reached. Generate it tomorrow.</p>
          )}
          {rec?.status === "NOT_QUEUED" && rec.reason === "ai_paused" && (
            <p className="notice warn small">No product image yet: image generation is paused. Try again later.</p>
          )}
        </div>

        <div className="stack">
          <form className="row" onSubmit={(e) => { e.preventDefault(); patch({ title }, "Name saved."); }}>
            <input aria-label="Name" type="text" value={title} onChange={(e) => setTitle(e.target.value)}
                   style={{ fontSize: "1.5rem", fontWeight: 700, flex: 1 }} />
            {title !== item.title && <button type="submit">Save</button>}
          </form>
          <p className="muted" style={{ margin: 0 }}>{category}{category ? ", " : ""}{(item.attributes?.basic_key ? "Added from basics" : item.attributes?.provenance?.source === "receipt" ? "Added from a receipt" : SOURCE[item.source]).toLowerCase()}</p>

          {message && <p className="notice ok" role="status">{message}</p>}
          {error && <p className="notice error" role="alert">{error}</p>}

          <div className="field" style={{ maxWidth: 260 }}>
            <label htmlFor="avail">Availability</label>
            <select id="avail" value={item.availability_status}
                    onChange={(e) => patch({ availability_status: e.target.value as Availability }, "Availability updated.")}>
              {Object.entries(AVAILABILITY).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </div>

          {(descriptions.visual || descriptions.short) && <p>{descriptions.visual ?? descriptions.short}</p>}
          <Attributes ai={ai} user={user} />
          {descriptions.styling && <p className="muted">{descriptions.styling}</p>}

          {attrs.needs_better_photo && (
            <p className="notice warn small">This garment was mostly hidden in its photo, so some details are unknown.</p>
          )}
          {attrs.purchase && (
            <p className="muted small">
              Bought{attrs.purchase.store ? ` at ${attrs.purchase.store}` : ""}
              {attrs.purchase.date ? `, ${new Date(attrs.purchase.date).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}` : ""}
              {attrs.purchase.size ? ` · size ${attrs.purchase.size}` : ""}
            </p>
          )}
          <div className="row" style={{ marginTop: 24 }}>
            <button className="danger" onClick={remove}>Delete garment</button>
          </div>
        </div>
      </div>
    </>
  );
}
