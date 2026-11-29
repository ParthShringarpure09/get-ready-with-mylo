"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { API, api, ApiError, AVAILABILITY, Availability, Category, Item, json } from "@/lib/api";
import { Attributes, BasisKey } from "@/components/Attributes";
import { itemColour, SwatchField } from "@/components/ItemImage";
import { Alert, Back, Info, Pencil, Refresh, Sparkle, Trash } from "@/components/Icons";
import { useToast } from "@/components/Toast";

const SOURCE: Record<Item["source"], string> = {
  MANUAL: "added by hand",
  PHOTO_CAPTURE: "added from a photo",
  SEED: "sample garment",
};

function ConfirmDelete({ title, onConfirm }: { title: string; onConfirm: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  return (
    <>
      <button className="btn danger sm" onClick={() => ref.current?.showModal()}><Trash size={16} /> Delete garment</button>
      <dialog ref={ref} className="dialog" aria-labelledby="del-title">
        <div className="stack">
          <h2 id="del-title">Delete “{title}”?</h2>
          <p className="muted">This removes the garment, its photo crop and its generated image. It can&apos;t be undone.</p>
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button className="btn ghost" onClick={() => ref.current?.close()}>Cancel</button>
            <button className="btn danger solid" onClick={() => { ref.current?.close(); onConfirm(); }}>Delete</button>
          </div>
        </div>
      </dialog>
    </>
  );
}

export default function ItemPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const toast = useToast();
  const [item, setItem] = useState<Item | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [view, setView] = useState<"photo" | "generated">("photo");
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState("");
  const [loadError, setLoadError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const it = await api<Item>(`/wardrobe/items/${id}`);
      setItem(it);
      setTitle(it.title);
    } catch (e) {
      setLoadError(e instanceof ApiError ? e.message : "Couldn't load this garment.");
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
    try {
      const it = await api<Item>(`/wardrobe/items/${id}`, { method: "PATCH", body: json(body) });
      setItem(it);
      toast(done);
      return true;
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "Couldn't save.", "error");
      return false;
    }
  }

  async function regenerate() {
    try {
      await api(`/wardrobe/items/${id}/reconstruct`, { method: "POST" });
      toast("Making a new product image. This takes about a minute.");
      await load();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "Couldn't start image generation.", "error");
    }
  }

  async function remove() {
    try {
      await api(`/wardrobe/items/${id}`, { method: "DELETE" });
      toast(`Deleted “${item?.title}”.`);
      router.replace("/wardrobe");
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "Couldn't delete.", "error");
    }
  }

  if (loadError && !item) {
    return (
      <div className="empty">
        <p>{loadError}</p>
        <Link href="/wardrobe" className="btn secondary">Back to wardrobe</Link>
      </div>
    );
  }
  if (!item) {
    return (
      <div className="detail" aria-busy="true">
        <div className="skeleton" style={{ aspectRatio: "4 / 5" }} />
        <div className="stack">
          <div className="skeleton" style={{ height: 36, width: "60%" }} />
          <div className="skeleton" style={{ height: 16, width: "30%" }} />
          <div className="skeleton" style={{ height: 220 }} />
        </div>
      </div>
    );
  }

  const attrs = item.attributes ?? {};
  const ai = attrs.ai;
  const user = attrs.user ?? (ai ? {} : Object.fromEntries(
    Object.entries(attrs).filter(([k]) => !["schema_version", "provenance", "reconstruction", "seed_key"].includes(k)),
  ));
  const descriptions = { ...(ai?.descriptions ?? {}), ...(user?.descriptions ?? {}) };
  const category = categories.find((c) => c.id === item.category_id)?.name;
  const fidelity = rec?.fidelity;
  const fromPhoto = item.source === "PHOTO_CAPTURE";

  return (
    <>
      <title>{`${item.title} · Mylo`}</title>
      <Link href="/wardrobe" className="crumb"><Back size={16} /> Wardrobe</Link>
      <div className="detail">
        <div className="detail-media">
          <div className="viewer">
            {fromPhoto ? (
              <img
                className={view === "generated" ? undefined : "photo"}
                src={`${API}/wardrobe/items/${item.id}/image${view === "generated" ? "?variant=generated" : ""}`}
                alt={view === "generated" ? `${item.title}, AI-generated product image` : `${item.title}, from your photo`}
              />
            ) : (
              <SwatchField hex={itemColour(item)} />
            )}
          </div>

          {fromPhoto && (
            <div className="row">
              <div className="seg" role="group" aria-label="Image">
                <button aria-pressed={view === "photo"} onClick={() => setView("photo")}>Your photo</button>
                <button aria-pressed={view === "generated"} onClick={() => setView("generated")} disabled={!hasGenerated}>
                  Generated
                </button>
              </div>
              <span className="spacer" />
              <button className="btn secondary sm" onClick={regenerate} disabled={busyGenerating}>
                <Refresh size={16} />
                {busyGenerating ? "Generating…" : hasGenerated ? "Regenerate" : "Generate image"}
              </button>
            </div>
          )}

          {view === "generated" && hasGenerated && (
            <p className="caption">
              <Sparkle size={16} />
              <span>
                AI-generated product image, not a photograph.{" "}
                {fidelity?.status === "pass"
                  ? <>Colour matches your photo <span className="num">(ΔE {fidelity.delta_e})</span>.</>
                  : <>Colour differs from your photo <span className="num">(ΔE {fidelity?.delta_e})</span>: it may look {fidelity?.lightness_shift > 0 ? "lighter" : "darker or a different shade"} than the real garment.</>}
              </span>
            </p>
          )}
          {busyGenerating && <p className="caption"><Sparkle size={16} />Making a clean product image from your photo. This takes about a minute.</p>}
          {rec?.status === "FAILED" && <p className="notice error"><Alert size={18} />Image generation failed. Try again with Regenerate.</p>}
          {rec?.status === "NOT_QUEUED" && rec.reason === "needs_better_photo" && (
            <p className="notice warn"><Info size={18} />No product image yet: the garment was mostly hidden in your photo. Generate one anyway, or add a clearer photo.</p>
          )}
          {rec?.status === "NOT_QUEUED" && rec.reason === "daily_limit" && (
            <p className="notice warn"><Info size={18} />No product image yet: today&apos;s image limit was reached. Generate it tomorrow.</p>
          )}
          {rec?.status === "NOT_QUEUED" && rec.reason === "ai_paused" && (
            <p className="notice warn"><Info size={18} />No product image yet: image generation is paused. Try again later.</p>
          )}
        </div>

        <div className="stack l">
          <div className="stack s">
            {editing ? (
              <form className="title-edit" onSubmit={async (e) => {
                e.preventDefault();
                if (title.trim() && (await patch({ title: title.trim() }, "Name saved."))) setEditing(false);
              }}>
                <input aria-label="Name" type="text" value={title} autoFocus onChange={(e) => setTitle(e.target.value)}
                       onKeyDown={(e) => { if (e.key === "Escape") { setTitle(item.title); setEditing(false); } }} />
                <button type="submit" className="btn" disabled={!title.trim()}>Save</button>
                <button type="button" className="btn ghost" onClick={() => { setTitle(item.title); setEditing(false); }}>Cancel</button>
              </form>
            ) : (
              <div className="title-show">
                <h1>{item.title}</h1>
                <button className="btn ghost sm" onClick={() => setEditing(true)} aria-label="Rename" title="Rename" style={{ marginTop: 4 }}>
                  <Pencil size={16} />
                </button>
              </div>
            )}
            <p className="muted">{category}{category ? ", " : ""}{SOURCE[item.source]}</p>
          </div>

          <div>
            <span className="label" id="avail-label">Availability</span>
            <div className="chips" role="group" aria-labelledby="avail-label" style={{ flexWrap: "wrap" }}>
              {(Object.entries(AVAILABILITY) as [Availability, string][]).map(([v, l]) => (
                <button key={v} className="chip" aria-pressed={item.availability_status === v}
                        onClick={() => item.availability_status !== v && patch({ availability_status: v }, `Marked as ${l.toLowerCase()}.`)}>
                  {l}
                </button>
              ))}
            </div>
          </div>

          {(descriptions.visual || descriptions.short || descriptions.styling) && (
            <div className="stack s prose">
              {(descriptions.visual || descriptions.short) && <p style={{ fontSize: "1.0625rem" }}>{descriptions.visual ?? descriptions.short}</p>}
              {descriptions.styling && <p className="muted">{descriptions.styling}</p>}
            </div>
          )}

          <Attributes ai={ai} user={user} />

          <div className="stack s" style={{ borderTop: "1px solid var(--seam)", paddingTop: 20 }}>
            <BasisKey />
            {attrs.provenance?.model && (
              <p className="xsmall faint">
                Described by {attrs.provenance.model} ({attrs.provenance.prompt_version}).
              </p>
            )}
            <div style={{ marginTop: 8 }}><ConfirmDelete title={item.title} onConfirm={remove} /></div>
          </div>
        </div>
      </div>
    </>
  );
}
