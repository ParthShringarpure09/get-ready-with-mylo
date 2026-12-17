// Personal Stylist: API shapes and the live stream of a styling turn.

import { useEffect, useRef } from "react";
import { API, api, json } from "./api";

export type Slot = "top" | "bottom" | "one_piece" | "outer" | "shoes" | "bag" | "accessory";

export interface OutfitSlot {
  slot: Slot; item_id: string; title: string; category: string;
  missing: boolean; availability: string | null;
}
export interface Gap {
  slot: Slot; wanted: string; used_instead: string | null; used_title: string | null;
  outcome: "not_owned" | "unavailable" | "excluded" | "rule" | "uncertain"; blocked_title: string | null;
  blocked_detail?: string | null;
}
export interface Outfit {
  id: string; name: string | null; status: string; created_at: string; saved_at: string | null;
  last_worn_at: string | null; occasion: string | null; look_name?: string | null; slots: OutfitSlot[]; missing: number;
  explanation: string | null; tips: string[]; gaps: Gap[]; notes: string[];
  visualisation: { tuck?: string; sleeves?: string; layers_open?: boolean; notes?: string[] };
  brief_id: string | null; session_id: string | null;
}
export interface StylistMessage {
  id: string; role: "user" | "mylo"; content: string; created_at: string;
  payload: {
    quick?: string[]; question?: boolean; outfit_id?: string; outfit_ids?: string[]; error?: boolean; action?: string;
    link?: { href: string; label: string }; rule_offer?: Partial<StyleRules>;
    saved_hint?: { id: string; name: string | null } | null;
  } | null;
  outfit?: Outfit | null;
  outfits?: Outfit[];  // the looks this message shows, best first
}
export interface StylistSession {
  id: string; title: string | null; updated_at: string; messages: StylistMessage[];
  turn: { id: string; status: string } | null;
}
export interface StyleRules {
  max_heel_cm: number | null; cover_arms: boolean; avoid_colours: string[];
  excluded_items: string[]; style_notes: string | null;
}

export const SLOT_LABEL: Record<Slot, string> = {
  outer: "Outer", top: "Top", one_piece: "Dress", bottom: "Bottom", shoes: "Shoes", bag: "Bag", accessory: "Accessories",
};

export const stylistApi = {
  sessions: () => api<{ id: string; title: string | null; updated_at: string }[]>("/stylist/sessions"),
  session: (id: string) => api<StylistSession>(`/stylist/sessions/${id}`),
  create: () => api<StylistSession>("/stylist/sessions", { method: "POST" }),
  send: (id: string, text: string) =>
    api<{ message: StylistMessage; turn_id: string }>(`/stylist/sessions/${id}/messages`, { method: "POST", body: json({ text }) }),
  act: (id: string, type: "another_look" | "reject") =>
    api<{ message: StylistMessage; turn_id: string }>(`/stylist/sessions/${id}/actions`, { method: "POST", body: json({ type }) }),
  swapOptions: (outfitId: string, slot: Slot) =>
    api<{ id: string; title: string; category: string; colour: string | null }[]>(`/stylist/outfits/${outfitId}/swap-options?slot=${slot}`),
  swap: (outfitId: string, slot: Slot, itemId: string) =>
    api<{ outfit: Outfit; message: StylistMessage | null }>(`/stylist/outfits/${outfitId}/swap`, { method: "POST", body: json({ slot, item_id: itemId }) }),
  saved: () => api<Outfit[]>("/outfits"),
  save: (id: string, name?: string) => api<Outfit>(`/outfits/${id}/save`, { method: "POST", body: json(name ? { name } : {}) }),
  rename: (id: string, name: string) => api<Outfit>(`/outfits/${id}`, { method: "PATCH", body: json({ name }) }),
  unsave: (id: string) => api<void>(`/outfits/${id}/unsave`, { method: "POST" }),
  remove: (id: string) => api<void>(`/outfits/${id}`, { method: "DELETE" }),
  worn: (id: string) => api<Outfit>(`/outfits/${id}/worn`, { method: "POST" }),
  rules: () => api<StyleRules>("/stylist/profile"),
  saveRules: (r: StyleRules) => api<StyleRules>("/stylist/profile", { method: "PUT", body: json(r) }),
};

export type TurnEvent =
  | { type: "status"; id: number; data: { state: string; line: string | null } }
  | { type: "delta"; id: number; data: { text: string } }
  | { type: "message"; id: number; data: StylistMessage }
  | { type: "done"; id: number; data: Record<string, never> };

/** Follow a turn's events: Server-Sent Events, resuming from the last id;
 *  falls back to polling if the stream can't be opened. Calls `onEvent` in
 *  order, once per event, and `onEnd` when the turn is done. */
export function useTurnStream(
  turnId: string | null,
  onEvent: (e: TurnEvent) => void,
  onEnd: () => void,
) {
  const handlers = useRef({ onEvent, onEnd });
  handlers.current = { onEvent, onEnd };

  useEffect(() => {
    if (!turnId) return;
    let last = 0;
    let stopped = false;
    let es: EventSource | null = null;
    let pollTimer: ReturnType<typeof setTimeout> | undefined;
    const seen = new Set<number>();
    const deliver = (e: TurnEvent) => {
      if (stopped || (e.type !== "done" && seen.has(e.id))) return;
      seen.add(e.id);
      last = Math.max(last, e.id);
      handlers.current.onEvent(e);
      if (e.type === "done") { stopped = true; es?.close(); handlers.current.onEnd(); }
    };

    const poll = async () => {
      if (stopped) return;
      try {
        const events = await api<{ id: number; type: string; data: unknown }[]>(
          `/stylist/turns/${turnId}/events?stream=false&after=${last}`,
        );
        events.forEach((e) => deliver(e as TurnEvent));
      } catch { /* try again */ }
      if (!stopped) pollTimer = setTimeout(poll, 700);
    };

    let errors = 0;
    const open = () => {
      es = new EventSource(`${API}/stylist/turns/${turnId}/events?after=${last}`, { withCredentials: true });
      for (const type of ["status", "delta", "message", "done"] as const) {
        es.addEventListener(type, (ev) => {
          const m = ev as MessageEvent;
          const id = Number(m.lastEventId) || last + 1;
          let data: unknown = {};
          try { data = JSON.parse(m.data || "{}"); } catch { /* ignore */ }
          deliver({ type, id, data } as TurnEvent);
        });
      }
      es.onerror = () => {
        es?.close();
        if (stopped) return;
        errors += 1;
        if (errors > 2) poll();  // the stream isn't getting through: poll instead
        else setTimeout(open, 800);
      };
    };
    open();
    return () => { stopped = true; es?.close(); clearTimeout(pollTimer); };
  }, [turnId]);
}
