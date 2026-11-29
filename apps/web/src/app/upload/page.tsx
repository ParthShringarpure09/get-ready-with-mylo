"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { Job } from "@/lib/api";
import { useSession } from "@/components/Session";
import { useUpload } from "@/components/Uploads";

const STEPS = ["Uploaded", "Queued", "Analysing garments", "Ready to review"];

function stepOf(job: Job | null, uploaded: boolean): number {
  if (!uploaded) return -1;
  if (!job || job.status === "PENDING") return 0;
  if (job.status === "QUEUED") return 1;
  if (job.status === "PROCESSING") return 2;
  return 3;
}

export default function UploadPage() {
  const { me } = useSession();
  const consented = me?.profile?.settings?.ai_processing_consent === true;
  const [agree, setAgree] = useState(false);
  const [over, setOver] = useState(false);
  const { file, fileName, preview, upload, job, busy, error, running, choose, send } = useUpload();
  const input = useRef<HTMLInputElement>(null);

  const step = stepOf(job, !!upload);
  const found = job?.capture_record_ids.length ?? 0;

  return (
    <div className="col roomy">
      <title>Add a photo · Mylo</title>
      <div className="head center">
        <div>
          <h1>Add a photo</h1>
          <p className="sub">
            Photograph one or more garments: on a hanger, laid flat or worn. Mylo finds each item and
            describes it, then you check the result before anything joins your wardrobe.
          </p>
        </div>
      </div>

      <div className="panel stack">
        <div
          className={over ? "drop over" : "drop"}
          role="button"
          tabIndex={0}
          aria-disabled={running}
          onClick={() => !running && input.current?.click()}
          onKeyDown={(e) => !running && (e.key === "Enter" || e.key === " ") && input.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); if (!running) choose(e.dataTransfer.files[0]); }}
        >
          {preview ? (
            <img src={preview} alt="Selected photo" style={{ maxHeight: 320, margin: "0 auto" }} />
          ) : (
            <p style={{ margin: 0 }}>
              <strong>{fileName ?? "Choose a photo"}</strong>
              <br />
              <span className="muted small">JPEG, PNG, WebP or HEIC, up to 15 MB. Or drop it here.</span>
            </p>
          )}
          <input ref={input} type="file" hidden accept="image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif"
                 onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }} />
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

        <div className="row" style={{ justifyContent: "center" }}>
          <button onClick={send} disabled={!file || running || (!consented && !agree) || step === 3}>
            {busy ? "Uploading…" : "Analyse photo"}
          </button>
          {(file || upload) && !running && (
            <button className="secondary" onClick={() => choose(undefined)}>
              {step === 3 ? "Add another photo" : "Clear"}
            </button>
          )}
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
            <p className="muted small">
              This usually takes under a minute. You can keep using Mylo; the analysis carries on in the background.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
