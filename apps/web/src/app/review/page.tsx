"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { API, api, ApiError, Capture, Category, groupCategories, Item, json } from "@/lib/api";
import { BasisKey, factGroups, FactList } from "@/components/Attributes";
import { CAPTURES_CHANGED } from "@/components/Shell";
import { Alert, Camera, Check, Chevron, Info, Review as ReviewIcon } from "@/components/Icons";
import { useToast } from "@/components/Toast";

interface Draft { title: string; categoryId: string }

function CaptureCard({
  capture, categories, draft, setDraft, busy, onAct,
}: {
  capture: Capture; categories: Category[]; draft: Draft; setDraft: (d: Draft) => void;
  busy: boolean; onAct: (kind: "confirm" | "reject") => void;
}) {
  const g = capture.garment;
  const rows = factGroups(g).flatMap((grp) => grp.rows);
  const first = rows.slice(0, 4);
  const rest = rows.slice(4);
  const partly = !capture.needs_better_photo && (g.visibility === "partial" || g.cut_off_by_frame);

  return (
    <article className="panel review" aria-label={g.name}>
      <div className="review-img">
        <img src={`${API}/captures/${capture.id}/image`} alt={`${g.name}, cropped from your photo`} />
      </div>
      <div className="stack">
        {capture.needs_better_photo && (
          <p className="notice warn">
            <Info size={18} />
            <span>Mostly hidden in this photo, so details may be incomplete and no product image will be made automatically. You can still make one later.</span>
          </p>
        )}
        <div className="review-form">
          <div>
            <label htmlFor={`t-${capture.id}`}>Name</label>
            <input id={`t-${capture.id}`} type="text" value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
          </div>
          <div>
            <label htmlFor={`c-${capture.id}`}>Category</label>
            <select id={`c-${capture.id}`} value={draft.categoryId} onChange={(e) => setDraft({ ...draft, categoryId: e.target.value })}>
              {!draft.categoryId && <option value="">Choose…</option>}
              {groupCategories(categories).map(({ parent, leaves }) => (
                <optgroup key={parent.id} label={parent.name}>
                  {leaves.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </optgroup>
              ))}
            </select>
          </div>
        </div>
        <p className="prose">{g.descriptions.visual}</p>
        {partly && (
          <p className="xsmall muted">
            Partly {g.cut_off_by_frame ? "outside the photo" : "hidden"}: anything not visible is marked so, and the product image fills in the rest.
          </p>
        )}
        <FactList rows={first} />
        {rest.length > 0 && (
          <details className="more">
            <summary><Chevron size={16} /> {rest.length} more details</summary>
            <div style={{ marginTop: 8 }}><FactList rows={rest} /></div>
          </details>
        )}
        <div className="card-actions">
          <button className="btn" onClick={() => onAct("confirm")} disabled={busy || !draft.categoryId || !draft.title.trim()}>
            <Check size={18} /> Add to wardrobe
          </button>
          <button className="btn ghost" onClick={() => onAct("reject")} disabled={busy}>Discard</button>
          <span className="spacer" />
          <span className="xsmall faint">Analysed by {capture.provenance.model}</span>
        </div>
      </div>
    </article>
  );
}

export default function ReviewPage() {
  const [captures, setCaptures] = useState<Capture[] | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [busy, setBusy] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();

  useEffect(() => {
    Promise.all([api<Capture[]>("/captures?review_status=PENDING"), api<Category[]>("/categories")])
      .then(([caps, cats]) => {
        setCaptures(caps);
        setCategories(cats);
        setDrafts(Object.fromEntries(caps.map((c) => [c.id, {
          title: c.garment.name,
          categoryId: cats.find((x) => x.is_leaf && x.name === c.garment.category)?.id ?? "",
        }])));
      })
      .catch((e) => setError(e instanceof ApiError ? e.message : "Couldn't load garments to review."));
  }, []);

  async function act(capture: Capture, kind: "confirm" | "reject", quiet = false): Promise<boolean> {
    const d = drafts[capture.id];
    setBusy((b) => new Set(b).add(capture.id));
    try {
      if (kind === "confirm") {
        const item = await api<Item>(`/captures/${capture.id}/confirm`, {
          method: "POST", body: json({ title: d.title.trim(), category_id: d.categoryId || undefined }),
        });
        if (!quiet) toast(`Added “${item.title}” to your wardrobe.`);
      } else {
        await api(`/captures/${capture.id}/reject`, { method: "POST" });
        if (!quiet) toast(`Discarded “${capture.garment.name}”.`);
      }
      setCaptures((all) => all?.filter((x) => x.id !== capture.id) ?? null);
      window.dispatchEvent(new Event(CAPTURES_CHANGED));
      return true;
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "Something went wrong.", "error");
      return false;
    } finally {
      setBusy((b) => { const n = new Set(b); n.delete(capture.id); return n; });
    }
  }

  async function addAll() {
    const ready = (captures ?? []).filter((c) => drafts[c.id]?.categoryId && drafts[c.id]?.title.trim());
    let added = 0;
    for (const c of ready) if (await act(c, "confirm", true)) added++;
    if (added) toast(`Added ${added} ${added === 1 ? "garment" : "garments"} to your wardrobe.`);
  }

  const n = captures?.length ?? 0;

  return (
    <>
      <title>Review · Mylo</title>
      <div className="head">
        <div>
          <h1>Review</h1>
          <p className="sub prose">
            {n > 0
              ? `${n} ${n === 1 ? "garment is" : "garments are"} waiting. Fix a name or category if needed, then add each one to your wardrobe.`
              : "Garments Mylo finds in your photos wait here for you to check."}
          </p>
        </div>
        <span className="spacer" />
        {n > 1 && <button className="btn" onClick={addAll} disabled={busy.size > 0}><Check size={18} /> Add all {n}</button>}
      </div>

      {error && <p className="notice error" role="alert"><Alert size={18} />{error}</p>}
      {captures === null && !error && <div className="skeleton" style={{ height: 320 }} />}

      {captures?.length === 0 && (
        <div className="empty">
          <ReviewIcon size={44} strokeWidth={1.2} />
          <h2>All caught up</h2>
          <p className="muted">Nothing waiting for review.</p>
          <Link href="/upload" className="btn" style={{ marginTop: 8 }}><Camera size={18} /> Add a photo</Link>
        </div>
      )}

      {n > 0 && (
        <div className="stack">
          <BasisKey />
          {captures!.map((c) => (
            <CaptureCard
              key={c.id}
              capture={c}
              categories={categories}
              draft={drafts[c.id] ?? { title: c.garment.name, categoryId: "" }}
              setDraft={(d) => setDrafts((all) => ({ ...all, [c.id]: d }))}
              busy={busy.has(c.id)}
              onAct={(kind) => act(c, kind)}
            />
          ))}
        </div>
      )}
    </>
  );
}
