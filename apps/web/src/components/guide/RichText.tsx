// The guide's replies use a little formatting: paragraphs, "- " and "1. "
// lists, **bold** and `code`. Rendered as React elements, never as HTML.

import { Fragment } from "react";

function inline(text: string): React.ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).filter(Boolean).map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**")) return <b key={i}>{part.slice(2, -2)}</b>;
    if (part.startsWith("`") && part.endsWith("`")) return <code key={i}>{part.slice(1, -1)}</code>;
    return <Fragment key={i}>{part}</Fragment>;
  });
}

const BULLET = /^\s*[-*•] /;
const NUMBER = /^\s*\d+[.)] /;

/** Lines into paragraphs and lists. A line that isn't a list item, right
 *  after one, continues that item (models sometimes wrap long items). */
function parse(text: string) {
  type Block = { kind: "p"; text: string } | { kind: "ul" | "ol"; items: string[] };
  const blocks: Block[] = [];
  let gap = true;
  for (const raw of text.trim().split("\n")) {
    const line = raw.trim();
    if (!line) { gap = true; continue; }
    const kind = BULLET.test(line) ? "ul" : NUMBER.test(line) ? "ol" : null;
    const last = blocks[blocks.length - 1];
    if (kind) {
      const item = line.replace(BULLET, "").replace(NUMBER, "");
      if (last && last.kind === kind) last.items.push(item);
      else blocks.push({ kind, items: [item] });
    } else if (last && last.kind !== "p" && !gap) {
      last.items[last.items.length - 1] += " " + line;
    } else if (last && last.kind === "p" && !gap) {
      last.text += "\n" + line;
    } else {
      blocks.push({ kind: "p", text: line });
    }
    gap = false;
  }
  return blocks;
}

export function RichText({ text }: { text: string }) {
  return (
    <div className="rt">
      {parse(text).map((b, i) => {
        if (b.kind === "p") return <p key={i}>{inline(b.text)}</p>;
        const Tag = b.kind;
        return <Tag key={i}>{b.items.map((it, j) => <li key={j}>{inline(it)}</li>)}</Tag>;
      })}
    </div>
  );
}
