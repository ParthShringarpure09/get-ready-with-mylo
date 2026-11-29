"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, ApiError, Job, json } from "@/lib/api";
import { useSession } from "@/components/Session";

interface UploadOut { upload_id: string; job_id: string; job_status: string; duplicate: boolean }

const STEPS = ["Uploaded", "Queued", "Analysing garments", "Ready to review"];

function stepOf(job: Job | null, uploaded: boolean): number {
  if (!uploaded) return -1;
  if (!job || job.status === "PENDING") return 0;
  if (job.status === "QUEUED") return 1;
  if (job.status === "PROCESSING") return 2;
  return 3;
}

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
  const input = useRef<HTMLInputElement>(null);

  function choose(f: File | undefined) {
    if (!f) return;
    setFile(f);
    setUpload(null);
    setJob(null);
    setError(null);
    setPreview(f.type.startsWith("image/") && !/heic|heif/i.test(f.type) ? URL.createObjectURL(f) : null);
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
        if (!stop) setError(e instanceof ApiError ? e.message : "Lost contact with the API.");
      }
    };
    tick();
    return () => { stop = true; };
  }, [upload]);

  async function giveConsent() {
    const settings = { ...(me?.profile?.settings ?? {}), ai_processing_consent: true };
    await api("/me/profile", { method: "PATCH", body: json({ settings }) });
    await refresh();
  }

  async function send() {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      if (!consented) await giveConsent();
      const form = new FormData();
      form.append("file", file);
      setUpload(await api<UploadOut>("/uploads", { method: "POST", body: form }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Upload failed. Check the API is running.");
    } finally {
      setBusy(false);
    }
  }

  const step = stepOf(job, !!upload);
  const found = job?.capture_record_ids.length ?? 0;

  return (
    <>
      <h1>Add a photo</h1>
      <p className="lede">
        Photograph one or more garments: on a hanger, laid flat or worn. Mylo finds each item and
        describes it, then you check the result before anything joins your wardrobe.
      </p>

      <div className="panel stack">
        <div
          className={over ? "drop over" : "drop"}
          role="button"
          tabIndex={0}
          onClick={() => input.current?.click()}
          onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); choose(e.dataTransfer.files[0]); }}
        >
          {preview ? (
            <img src={preview} alt="Selected photo" style={{ maxHeight: 320, margin: "0 auto" }} />
          ) : (
            <p style={{ margin: 0 }}>
              <strong>{file ? file.name : "Choose a photo"}</strong>
              <br />
              <span className="muted small">JPEG, PNG, WebP or HEIC, up to 15 MB. Or drop it here.</span>
            </p>
          )}
          <input ref={input} type="file" hidden accept="image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif"
                 onChange={(e) => choose(e.target.files?.[0])} />
        </div>

        {!consented && (
          <label className="check">
            <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
            <span>
              I agree that my photos are sent to OpenAI to identify and describe the garments.
              Location data is removed from photos before they leave Mylo.
            </span>
          </label>
        )}

        {error && <p className="notice error" role="alert">{error}</p>}

        <div className="row">
          <button onClick={send} disabled={!file || busy || (!consented && !agree) || (step >= 0 && step < 3)}>
            {busy ? "Uploading…" : "Analyse photo"}
          </button>
          {file && <button className="secondary" onClick={() => choose(undefined)} disabled={busy}>Clear</button>}
        </div>
      </div>

      {upload && (
        <div className="panel" style={{ marginTop: 18 }} aria-live="polite">
          <h2 style={{ marginTop: 0 }}>{upload.duplicate ? "You've uploaded this photo before" : "Progress"}</h2>
          <ol className="steps">
            {STEPS.map((s, i) => (
              <li key={s} className={i < step || step === 3 ? "done" : i === step ? "now" : ""}>
                {i < step || step === 3 ? "✓ " : ""}{s}
              </li>
            ))}
          </ol>
          {job?.status === "QUEUED" && job.attempts > 0 && job.last_error && (
            <p className="notice warn">Retrying after a problem: {job.last_error}</p>
          )}
          {job?.status === "FAILED" && (
            <p className="notice error">Analysis failed: {job.last_error ?? "unknown error"}. Try another photo.</p>
          )}
          {job?.status === "COMPLETED" && (
            <div className="row">
              <p className="notice ok" style={{ margin: 0 }}>
                Found {found} {found === 1 ? "garment" : "garments"}.
              </p>
              {found > 0 && <Link href="/review" className="button">Review garments</Link>}
            </div>
          )}
          {step >= 0 && step < 3 && (
            <p className="muted small">This usually takes under a minute. The background worker must be running.</p>
          )}
        </div>
      )}
    </>
  );
}
