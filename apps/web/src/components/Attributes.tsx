"use client";

import type { Attr, Garment } from "@/lib/api";

// Shows garment facts with where each came from, so guesses never read as facts.
const BASIS_LABEL = { observed: "seen in photo", inferred: "Mylo's guess", unknown: "" } as const;

const FIELDS: [keyof Garment, string][] = [
  ["pattern", "Pattern"],
  ["fabric_appearance", "Fabric look"],
  ["lapel", "Lapel"],
  ["collar", "Collar"],
  ["neckline", "Neckline"],
  ["sleeve_length", "Sleeves"],
  ["closure", "Closure"],
  ["buttons", "Buttons"],
  ["pockets", "Pockets"],
  ["fit", "Fit"],
];

function Badge({ basis }: { basis: keyof typeof BASIS_LABEL | "you" }) {
  if (basis === "unknown") return null;
  const text = basis === "you" ? "you" : BASIS_LABEL[basis];
  return <span className={`badge ${basis}`}>{text}</span>;
}

type Facts = Partial<Garment> & Record<string, any>;

/** ai: the analysis' garment; user: the owner's corrections or entered facts. */
export function Attributes({ ai, user = {} }: { ai?: Facts; user?: Record<string, any> }) {
  const a: Facts = ai ?? {};
  const rows: React.ReactNode[] = [];

  const colourUser = user.primary_colour;
  const colour = colourUser ?? a.primary_colour;
  if (colour && (colour.name || colour.hex)) {
    rows.push(
      <tr key="colour">
        <th>Colour</th>
        <td>
          {colour.hex && <span className="dot" style={{ background: colour.hex }} />}
          {colour.name ?? colour.hex}
          <Badge basis={colourUser ? "you" : colour.basis ?? "unknown"} />
        </td>
      </tr>,
    );
  }

  for (const [key, label] of FIELDS) {
    const u = user[key as string];
    const v = (a[key] as Attr | undefined);
    if (u !== undefined) {
      rows.push(
        <tr key={key}><th>{label}</th><td>{typeof u === "object" ? u.value ?? u.name : String(u)}<Badge basis="you" /></td></tr>,
      );
    } else if (v && (v.value || v.basis === "unknown")) {
      // "Not visible" is useful for parts the garment has (a jacket's buttons),
      // noise for parts it doesn't (a tie's lapel).
      if (v.basis === "unknown" && (a.is_accessory || !["buttons", "pockets", "lapel", "closure"].includes(key))) continue;
      rows.push(
        <tr key={key}>
          <th>{label}</th>
          <td>{v.value ?? <span className="muted">Not visible</span>}<Badge basis={v.basis} /></td>
        </tr>,
      );
    }
  }

  const formality = user.formality ?? a.formality;
  if (formality?.level) {
    rows.push(
      <tr key="formality"><th>Formality</th><td>{formality.level} of 5<Badge basis={user.formality ? "you" : formality.basis} /></td></tr>,
    );
  }
  for (const [key, label] of [["occasions", "Occasions"], ["seasons", "Seasons"]] as const) {
    const list: string[] | undefined = user[key] ?? a[key];
    if (list?.length) {
      rows.push(
        <tr key={key}><th>{label}</th><td>{list.join(", ")}<Badge basis={user[key] ? "you" : "inferred"} /></td></tr>,
      );
    }
  }

  if (!rows.length) return <p className="muted">No details recorded.</p>;
  return <table className="attrs"><tbody>{rows}</tbody></table>;
}
