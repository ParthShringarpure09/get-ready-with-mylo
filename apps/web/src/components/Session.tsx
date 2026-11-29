"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, ApiError, Me } from "@/lib/api";
import { Refresh } from "./Icons";

interface SessionValue {
  me: Me | null;
  refresh: () => Promise<void>;
  signOut: () => Promise<void>;
}

const SessionContext = createContext<SessionValue>({
  me: null,
  refresh: async () => {},
  signOut: async () => {},
});

export const useSession = () => useContext(SessionContext);

const PUBLIC = ["/login"];

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [checked, setChecked] = useState(false);
  const [unreachable, setUnreachable] = useState(false);
  const router = useRouter();
  const path = usePathname();

  const refresh = useCallback(async () => {
    try {
      setMe(await api<Me>("/auth/me"));
      setUnreachable(false);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        setMe(null);
        setUnreachable(false);
      } else {
        // Network error or the API is down: say so instead of a blank page.
        setUnreachable(true);
      }
    } finally {
      setChecked(true);
    }
  }, []);

  const signOut = useCallback(async () => {
    await api("/auth/logout", { method: "POST" }).catch(() => {});
    setMe(null);
    router.replace("/login");
  }, [router]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (checked && !unreachable && !me && !PUBLIC.includes(path)) router.replace("/login");
  }, [checked, unreachable, me, path, router]);

  if (!checked) return null;
  if (unreachable) {
    return (
      <div className="state">
        <div className="stack">
          <h1 style={{ fontSize: "var(--t-xl)" }}>Can&apos;t reach Mylo</h1>
          <p className="muted">
            The app couldn&apos;t connect to its server. Check your connection, then try again.
          </p>
          <button className="btn" onClick={() => { setChecked(false); refresh(); }}>
            <Refresh size={18} /> Try again
          </button>
        </div>
      </div>
    );
  }
  if (!me && !PUBLIC.includes(path)) return null;

  return (
    <SessionContext.Provider value={{ me, refresh, signOut }}>{children}</SessionContext.Provider>
  );
}
