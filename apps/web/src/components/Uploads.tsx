"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { api, ApiError, Job, json } from "@/lib/api";
import { useSession } from "./Session";
import { useToast } from "./Toast";

export interface UploadOut { upload_id: string; job_id: string; job_status: string; duplicate: boolean }

interface UploadState {
  file: File | null;
  fileName: string | null;
  preview: string | null;
  upload: UploadOut | null;
  job: Job | null;
  busy: boolean;
  error: string | null;
  /** True from "Analyse photo" until the job finishes. */
  running: boolean;
  choose: (f: File | undefined) => void;
  send: () => Promise<void>;
  /** Choose and upload in one step (Mylo's "Add photo"). Resolves to the job id. */
  start: (f: File) => Promise<string | null>;
}

const Ctx = createContext<UploadState | null>(null);
export function useUpload(): UploadState {
  const c = useContext(Ctx);
  if (!c) throw new Error("useUpload outside UploadProvider");
  return c;
}

const KEY = "mylo-upload";
const done = (j: Job | null) => j?.status === "COMPLETED" || j?.status === "FAILED";

/**
 * Holds the current photo upload above the pages, so the analysis keeps going
 * (and its progress stays visible) when you switch tabs. The job id is kept in
 * sessionStorage, so a reload picks the progress back up too.
 */
export function UploadProvider({ children }: { children: React.ReactNode }) {
  const { me, refresh } = useSession();
  const toast = useToast();
  const path = usePathname();
  const pathRef = useRef(path);
  pathRef.current = path;

  const [file, setFile] = useState<File | null>(null);
  const [fileName, setFileName] = useState<string | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [upload, setUpload] = useState<UploadOut | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Pick up an analysis that was running before a reload.
  useEffect(() => {
    try {
      const saved = JSON.parse(sessionStorage.getItem(KEY) ?? "null");
      if (saved?.upload) { setUpload(saved.upload); setFileName(saved.fileName ?? null); }
    } catch { /* nothing saved */ }
  }, []);

  useEffect(() => {
    try {
      if (upload && !done(job)) sessionStorage.setItem(KEY, JSON.stringify({ upload, fileName }));
      else sessionStorage.removeItem(KEY);
    } catch { /* private mode */ }
  }, [upload, job, fileName]);

  // Poll the job until it finishes, whichever page is open.
  useEffect(() => {
    if (!upload) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      try {
        const j = await api<Job>(`/jobs/${upload.job_id}`);
        if (stop) return;
        setJob(j);
        if (!done(j)) { timer = setTimeout(tick, 2000); return; }
        // On Add photo and Home the progress is already on screen.
        if (pathRef.current !== "/upload" && pathRef.current !== "/home") {
          const n = j.capture_record_ids.length;
          if (j.status === "FAILED") toast("Photo analysis failed. Open Add photo to try again.", "error");
          else toast(n ? `Mylo found ${n} ${n === 1 ? "garment" : "garments"}. They're waiting in Review.` : "Mylo didn't find any garments in that photo.");
        }
      } catch (e) {
        if (stop) return;
        setError(e instanceof ApiError ? e.message : "Lost contact with the API. Retrying…");
        timer = setTimeout(tick, 5000);
      }
    };
    tick();
    return () => { stop = true; clearTimeout(timer); };
  }, [upload, toast]);

  const choose = useCallback((f: File | undefined) => {
    setFile(f ?? null);
    setFileName(f?.name ?? null);
    setUpload(null);
    setJob(null);
    setError(null);
    setPreview((old) => {
      if (old) URL.revokeObjectURL(old);
      return f && f.type.startsWith("image/") && !/heic|heif/i.test(f.type) ? URL.createObjectURL(f) : null;
    });
  }, []);

  const upload_ = useCallback(async (f: File): Promise<string | null> => {
    setBusy(true);
    setError(null);
    try {
      if (me?.profile?.settings?.ai_processing_consent !== true) {
        const settings = { ...(me?.profile?.settings ?? {}), ai_processing_consent: true };
        await api("/me/profile", { method: "PATCH", body: json({ settings }) });
        await refresh();
      }
      const form = new FormData();
      form.append("file", f);
      setJob(null);
      const out = await api<UploadOut>("/uploads", { method: "POST", body: form });
      setUpload(out);
      return out.job_id;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Upload failed. Check the API is running.");
      return null;
    } finally {
      setBusy(false);
    }
  }, [me, refresh]);

  const send = useCallback(async () => { if (file) await upload_(file); }, [file, upload_]);

  const start = useCallback((f: File) => { choose(f); return upload_(f); }, [choose, upload_]);

  const running = busy || (!!upload && !done(job));
  return (
    <Ctx.Provider value={{ file, fileName, preview, upload, job, busy, error, running, choose, send, start }}>
      {children}
    </Ctx.Provider>
  );
}
