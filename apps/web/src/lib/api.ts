// Thin client for the Mylo API (proxied at /api by next.config.ts).
// The session cookie is HttpOnly and sent automatically; state-changing
// requests also echo the readable mylo_csrf cookie in X-CSRF-Token.

export const API = "/api/v1";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

function csrfToken(): string | undefined {
  if (typeof document === "undefined") return undefined;
  const match = document.cookie.match(/(?:^|;\s*)mylo_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : undefined;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const method = (init.method ?? "GET").toUpperCase();
  if (method !== "GET") {
    const token = csrfToken();
    if (token) headers.set("X-CSRF-Token", token);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has("content-type")) {
    headers.set("content-type", "application/json");
  }
  const res = await fetch(`${API}${path}`, { ...init, headers, credentials: "same-origin" });
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const err = body?.error ?? {};
    throw new ApiError(res.status, err.code ?? "error", err.message ?? `Request failed (${res.status}).`);
  }
  return body as T;
}

export const json = (data: unknown) => JSON.stringify(data);

// ---- types (mirror the API's response models) ----

export type Basis = "observed" | "inferred" | "unknown";
export interface Attr { value: string | null; basis: Basis }
export interface Colour { name: string | null; hex: string | null; basis: Basis }

export interface Garment {
  name: string;
  short_name?: string; // analyses from before Dec 2026 don't have it
  category: string;
  is_accessory: boolean;
  visibility: "full" | "mostly" | "partial" | "minimal";
  cut_off_by_frame: boolean;
  occluded_by: string[];
  primary_colour: Colour;
  secondary_colours: Colour[];
  pattern: Attr;
  fabric_appearance: Attr;
  lapel: Attr;
  collar: Attr;
  neckline: Attr;
  sleeve_length: Attr;
  closure: Attr;
  buttons: Attr;
  pockets: Attr;
  fit: Attr;
  details: string[];
  formality: { level: number | null; basis: Basis };
  occasions: string[];
  seasons: string[];
  descriptions: { short: string; visual: string; construction: string; styling: string };
}

export interface Item {
  id: string;
  category_id: string;
  title: string;
  attributes: Record<string, any>;
  availability_status: Availability;
  source: "MANUAL" | "PHOTO_CAPTURE" | "SEED";
  /** "black", "olive"…: the same rules the assistant uses (computed by the API). */
  colour_families: string[];
  created_at: string;
  updated_at: string;
}

export type Availability = "AVAILABLE" | "IN_LAUNDRY" | "STORED_AWAY" | "RETIRED";
export const AVAILABILITY: Record<Availability, string> = {
  AVAILABLE: "Available",
  IN_LAUNDRY: "In the laundry",
  STORED_AWAY: "Stored away",
  RETIRED: "Retired",
};

export interface Category {
  id: string;
  parent_id: string | null;
  name: string;
  taxonomy_version: string;
  is_leaf: boolean;
}

export interface Capture {
  id: string;
  upload_id: string;
  review_status: "PENDING" | "CONFIRMED" | "REJECTED";
  needs_better_photo: boolean;
  garment: Garment;
  provenance: Record<string, string>;
  wardrobe_item_id: string | null;
  in_wardrobe: boolean | null; // live: false once the garment was deleted
  duplicate_of: { id: string; title: string } | null;
  previously_removed: boolean; // pending again: deleted earlier, offered back
  previous: { title: string; category_id: string | null } | null; // how the owner had it
  created_at: string;
}

/** The name people see: short when the analysis gave one. */
export const garmentName = (g: Garment) => g.short_name || g.name;

export interface Job {
  id: string;
  upload_id: string;
  status: "PENDING" | "QUEUED" | "PROCESSING" | "COMPLETED" | "FAILED";
  attempts: number;
  max_attempts: number;
  last_error: string | null;
  capture_record_ids: string[];
}

export interface Me {
  user: { id: string; email: string; status: string };
  profile: { locale: string; settings: Record<string, any> } | null;
}

// Grouped leaf categories for <select>s, ordered by parent.
export function groupCategories(all: Category[]) {
  const parents = all.filter((c) => !c.parent_id);
  return parents.map((p) => ({
    parent: p,
    leaves: all.filter((c) => c.parent_id === p.id && c.is_leaf),
  }));
}

// Basic wardrobe: everyday garments to tick instead of photographing.
export interface BasicColour { key: string; name: string; hex: string; title: string; owned: boolean }
export interface Basic {
  key: string;
  name: string;
  group: string;
  category_id: string;
  category: string;
  kind: string;
  fit: "men" | "women" | "unisex";
  colours: BasicColour[];
}
