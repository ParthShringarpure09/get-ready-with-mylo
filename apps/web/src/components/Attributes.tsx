"use client";

import { Fragment } from "react";
import type { Attr, Garment } from "@/lib/api";

// Garment facts, each labelled with where it came from, so a guess never
// reads as a fact: "seen" in the photo, an AI "guess", or entered by "you".
const BASIS_LABEL = { observed: "seen", inferred: "guess", you: "you" } as const;
type BasisKey = keyof typeof BASIS_LABEL | "unknown";

export const FORMALITY = ["", "Very casual", "Casual", "Smart casual", "Smart", "Formal"];

const GROUPS: { title: string; fields: [string, string][] }[] = [
  { title: "Appearance", fields: [["pattern", "Pattern"], ["fabric_appearance", "Fabric look"]] },
  {
    title: "Construction",
    fields: [
      ["lapel", "Lapel"], ["collar", "Collar"], ["neckline", "Neckline"], ["sleeve_length", "Sleeves"],
      ["closure", "Closure"], ["buttons", "Buttons"], ["pockets", "Pockets"], ["fit", "Fit"],
    ],
  },
];

function Basis({ basis }: { basis: BasisKey }) {
  if (basis === "unknown") return null;
  const title = basis === "observed" ? "Seen in your photo" : basis === "inferred" ? "AI guess, not visible in the photo" : "Entered by you";
  return <span className={`basis ${basis}`} title={title}>{BASIS_LABEL[basis]}</span>;
}

export function Meter({ level }: { level: number }) {
  return (
    <span className="meter" role="img" aria-label={`Formality ${level} of 5`}>
      {[1, 2, 3, 4, 5].map((i) => <span key={i} className={i <= level ? "on" : undefined} />)}
    </span>
  );
}

type Facts = Partial<Garment> & Record<string, any>;
export interface Row { key: string; label: string; value: React.ReactNode; basis: BasisKey }
export interface Group { title: string; rows: Row[] }

/** ai: the analysis' garment; user: the owner's corrections or entered facts. */
export function factGroups(ai?: Facts, user: Record<string, any> = {}): Group[] {
  const a: Facts = ai ?? {};
  const groups: Group[] = [];

  for (const g of GROUPS) {
    const rows: Row[] = [];
    if (g.title === "Appearance") {
      const cu = user.primary_colour;
      const colour = cu ?? a.primary_colour;
      if (colour && (colour.name || colour.hex)) {
        rows.push({
          key: "colour", label: "Colour", basis: cu ? "you" : colour.basis ?? "unknown",
          value: <>{colour.hex && <span className="dot" style={{ background: colour.hex }} />}<span>{colour.name ?? colour.hex}</span></>,
        });
      }
    }
    for (const [key, label] of g.fields) {
      const u = user[key];
      const v = a[key] as Attr | undefined;
      if (u !== undefined) {
        rows.push({ key, label, basis: "you", value: typeof u === "object" ? u.value ?? u.name : String(u) });
      } else if (v && (v.value || v.basis === "unknown")) {
        // "Not visible" helps for parts the garment has (a jacket's buttons),
        // and is noise for parts it doesn't (a tie's lapel).
        if (v.basis === "unknown" && (a.is_accessory || !["buttons", "pockets", "lapel", "closure"].includes(key))) continue;
        rows.push({ key, label, basis: v.basis, value: v.value ?? <span className="faint">Not visible</span> });
      }
    }
    if (rows.length) groups.push({ title: g.title, rows });
  }

  const wearing: Row[] = [];
  const formality = user.formality ?? a.formality;
  if (formality?.level) {
    wearing.push({
      key: "formality", label: "Formality", basis: user.formality ? "you" : formality.basis,
      value: <><Meter level={formality.level} /><span>{FORMALITY[formality.level]}</span></>,
    });
  }
  for (const [key, label] of [["occasions", "Occasions"], ["seasons", "Seasons"]] as const) {
    const list: string[] | undefined = user[key] ?? a[key];
    if (list?.length) {
      wearing.push({
        key, label, basis: user[key] ? "you" : "inferred",
        value: <span className="tags">{list.map((t) => <span key={t} className="tag">{t}</span>)}</span>,
      });
    }
  }
  if (wearing.length) groups.push({ title: "Wearing", rows: wearing });
  return groups;
}

export function FactList({ rows }: { rows: Row[] }) {
  return (
    <dl className="facts">
      {rows.map((r) => (
        <Fragment key={r.key}>
          <dt>{r.label}</dt>
          <dd>{r.value}<Basis basis={r.basis} /></dd>
        </Fragment>
      ))}
    </dl>
  );
}

export function Attributes({ ai, user }: { ai?: Facts; user?: Record<string, any> }) {
  const groups = factGroups(ai, user);
  if (!groups.length) return <p className="muted">No details recorded yet.</p>;
  return (
    <div className="stack l">
      {groups.map((g) => (
        <section key={g.title}>
          <h3 className="section-title">{g.title}</h3>
          <FactList rows={g.rows} />
        </section>
      ))}
    </div>
  );
}

export function BasisKey() {
  return (
    <p className="xsmall muted row tight" style={{ gap: 6 }}>
      <Basis basis="observed" /> seen in your photo
      <Basis basis="inferred" /> AI guess
      <Basis basis="you" /> entered by you
    </p>
  );
}
