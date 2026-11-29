"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, ApiError, Job, json } from "@/lib/api";
import { useSession } from "@/components/Session";
import { Alert, Camera, Check, Frame, Image as ImageIcon, Info, Layers, Sun } from "@/components/Icons";

interface UploadOut { upload_id: string; job_id: string; job_status: string; duplicate: boolean }

const STEPS = ["Uploaded", "In the queue", "Finding garments", "Ready to review"];
const FILL = [12, 30, 70, 100];

function stepOf(job: Job | null, uploaded: boolean): number {
  if (!uploaded) return -1;
  if (!job || job.status === "PENDING") return 0;
  if (job.status === "QUEUED") return 1;
  if (job.status === "PROCESSING") return 2;
  return 3;
}

const TIPS = [
  { icon: Frame, title: "Keep each garment in frame", text: "Whole garments give the most accurate details and product images." },
  { icon: Layers, title: "Spread them out", text: "Lay pieces side by side rather than on top of each other." },
  { icon: Sun, title: "Use daylight", text: "Even, natural light keeps colours true." },
  { icon: Info, title: "Clothes in focus come first", text: "Bedding and furniture are ignored. Things worn at the edge of the shot are set aside for you to check." },
];

export default function UploadPage() {
  const { me, refresh } = useSession();
  const consented = me?.profile?.settings?.ai_processing_consent === true;
  const [agree, setAgree] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [upload, setUpload] = useState<UploadOut | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const camera = useRef<HTMLInputElement>(null);

  function choose(f: File | undefined) {
    setFile(f ?? null);
    setUpload(null);
    setJob(null);
    setError(null);
    setPreview(f && f.type.startsWith("image/") && !/heic|heif/i.test(f.type) ? URL.createObjectURL(f) : null);
  }

  // Poll the job until it finishes.
  useEffect(() => {
    if (!upload) return;
    let stop = false;
    const tick = async () => {
      try {
        const j = await api<Job>(`/jobs/${upload.job_id}`);
        if (stop) return;
        setJob(j);
        if (j.status !== "COMPLETED" && j.status !== "FAILED") setTimeout(tick, 2000);
      } catch (e) {
        if (!stop) setError(e instanceof ApiError ? e.message : "Lost contact with Mylo. Refresh to check progress.");
      }
    };
    tick();
    return () => { stop = true; };
  }, [upload]);

  async function send() {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      if (!consented) {
        const settings = { ...(me?.profile?.settings ?? {}), ai_processing_consent: true };
        await api("/me/profile", { method: "PATCH", body: json({ settings }) });
        await refresh();
      }
      const form = new FormData();
      form.append("file", file);
      setUpload(await api<UploadOut>("/uploads", { method: "POST", body: form }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Upload failed. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  const step = stepOf(job, !!upload);
  const running = step >= 0 && step < 3 && job?.status !== "FAILED";
  const found = job?.capture_record_ids.length ?? 0;
  const spotted = job?.incidental_capture_ids?.length ?? 0;
  const accept = "image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif";

  return (
    <>
      <title>Add a photo · Mylo</title>
      <div className="head">
        <div>
          <h1>Add a photo</h1>
          <p className="sub prose">Mylo finds each garment in the photo and describes it. You check everything before it joins your wardrobe.</p>
        </div>
      </div>

      <div className="upload">
        <div className="stack">
          <div
            className={`drop${over ? " over" : ""}${file ? " has" : ""}`}
            role={file ? undefined : "button"}
            tabIndex={file ? undefined : 0}
            aria-label={file ? undefined : "Choose a photo"}
            onClick={() => !file && picker.current?.click()}
            onKeyDown={(e) => !file && (e.key === "Enter" || e.key === " ") && picker.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setOver(true); }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); choose(e.dataTransfer.files[0]); }}
          >
            {preview ? (
              <img src={preview} alt="The photo you chose" />
            ) : file ? (
              <div className="stack s" style={{ alignItems: "center" }}>
                <ImageIcon size={32} />
                <strong>{file.name}</strong>
                <span className="muted small">HEIC photos are converted after upload.</span>
              </div>
            ) : (
              <div>
                <div className="glyph"><Camera size={28} /></div>
                <h2 style={{ fontSize: "var(--t-l)" }}>Drop a photo here</h2>
                <p className="muted small" style={{ marginTop: 6 }}>JPEG, PNG, WebP or HEIC, up to 15 MB</p>
                <div className="row" style={{ justifyContent: "center", marginTop: 20 }}>
                  <button className="btn" type="button" onClick={(e) => { e.stopPropagation(); picker.current?.click(); }}>
                    <ImageIcon size={18} /> Choose photo
                  </button>
                  <button className="btn secondary" type="button" onClick={(e) => { e.stopPropagation(); camera.current?.click(); }}>
                    <Camera size={18} /> Take photo
                  </button>
                </div>
              </div>
            )}
            <input ref={picker} type="file" hidden accept={accept} onChange={(e) => choose(e.target.files?.[0])} />
            <input ref={camera} type="file" hidden accept="image/*" capture="environment" onChange={(e) => choose(e.target.files?.[0])} />
          </div>

          {file && !upload && (
            <div className="panel stack">
              {!consented && (
                <label className="check">
                  <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
                  <span>
                    I agree that my photos are sent to OpenAI to identify and describe the garments.
                    Location data is removed before photos leave Mylo.
                  </span>
                </label>
              )}
              {error && <p className="notice error" role="alert"><Alert size={18} />{error}</p>}
              <div className="row">
                <button className="btn lg" onClick={send} disabled={busy || (!consented && !agree)}>
                  {busy ? "Uploading…" : "Find garments"}
                </button>
                <button className="btn ghost" onClick={() => choose(undefined)} disabled={busy}>Choose a different photo</button>
              </div>
            </div>
          )}

          {upload && (
            <div className="panel stack" aria-live="polite">
              <div className="row">
                <h2>
                  {job?.status === "FAILED" ? "Couldn't analyse this photo"
                    : step === 3 ? (found + spotted === 0 ? "No garments found"
                      : found === 0 ? `Found ${spotted} ${spotted === 1 ? "item" : "items"} to check`
                      : `Found ${found} ${found === 1 ? "garment" : "garments"}`)
                    : upload.duplicate ? "You've added this photo before" : "Finding garments…"}
                </h2>
                <span className="spacer" />
                {running && <span className="small muted">Usually under a minute</span>}
              </div>
              <div>
                <div className="progress-tape" role="progressbar" aria-valuemin={0} aria-valuemax={100}
                     aria-valuenow={job?.status === "FAILED" ? 0 : FILL[Math.max(step, 0)]}>
                  <div className={`fill${running ? " live" : ""}`} style={{ width: `${job?.status === "FAILED" ? 0 : FILL[Math.max(step, 0)]}%` }} />
                </div>
                <div className="steps">
                  {STEPS.map((s, i) => (
                    <span key={s} className={i < step || step === 3 ? "done" : i === step ? "now" : undefined}>
                      {(i < step || step === 3) && <Check size={12} style={{ verticalAlign: -1, marginRight: 3 }} />}{s}
                    </span>
                  ))}
                </div>
              </div>
              {job?.status === "QUEUED" && job.attempts > 0 && job.last_error && (
                <p className="notice warn"><Info size={18} />Retrying after a problem: {job.last_error}</p>
              )}
              {job?.status === "FAILED" && (
                <p className="notice error"><Alert size={18} />{job.last_error ?? "Something went wrong."} Try another photo.</p>
              )}
              {error && <p className="notice error" role="alert"><Alert size={18} />{error}</p>}
              {step === 3 && found === 0 && spotted > 0 && (
                <p className="muted small">
                  Mylo wasn&apos;t sure {spotted === 1 ? "this is" : "these are"} yours (for example, worn by someone at the
                  edge of the photo). Check on the Review page and add anything that is.
                </p>
              )}
              {step === 3 && found > 0 && spotted > 0 && (
                <p className="muted small">
                  {spotted === 1 ? "1 more item" : `${spotted} more items`} spotted that may not be yours, listed separately on Review.
                </p>
              )}
              {step === 3 && found + spotted === 0 && (
                <p className="muted small">
                  {job?.notes ? <>Mylo&apos;s note: {job.notes} </> : null}
                  Try a photo where the clothes fill more of the frame.
                </p>
              )}
              {step === 3 && (
                <div className="row">
                  {found + spotted > 0 && (
                    <Link href="/review" className="btn lg">
                      <Check size={18} /> {found > 0 ? `Review ${found === 1 ? "it" : `all ${found}`}` : "Check them"}
                    </Link>
                  )}
                  <button className="btn ghost" onClick={() => choose(undefined)}>Add another photo</button>
                </div>
              )}
            </div>
          )}
        </div>

        <aside className="panel tips" aria-label="Tips for good photos">
          <h2 style={{ fontSize: "var(--t-m)" }}>For the best results</h2>
          {TIPS.map(({ icon: Icon, title, text }) => (
            <div key={title} className="tip">
              <Icon size={20} />
              <div><strong style={{ fontWeight: 650 }}>{title}</strong><p className="muted">{text}</p></div>
            </div>
          ))}
        </aside>
      </div>
    </>
  );
}
