"""The only ways the assistant can see a wardrobe.

The model never queries the database. It calls these tools by name with
JSON arguments; this code runs them for the signed-in user only (the owner
id comes from the session, never from the model) and returns compact JSON.
Counts are computed here, not by the model, so "you have 3" is exact.
"""

from __future__ import annotations

import json
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from mylo_api.assistant.colours import FAMILIES, garment_colour
from mylo_api.core.errors import ApiError
from mylo_api.intelligence.embeddings import TextEmbedder
from mylo_api.models.category import Category
from mylo_api.models.wardrobe import AVAILABILITY_STATUSES, WardrobeItem
from mylo_api.search import service as search_service

MAX_LISTED = 15  # garments listed in one tool result; `total` is always exact


@dataclass
class ToolContext:
    db: Session
    user_id: uuid.UUID
    text_embedder: TextEmbedder | None
    # Garment ids the tools returned during this turn: the reply may only
    # show these (so the model cannot point at an id it made up).
    seen_ids: set[str] = field(default_factory=set)


# --- helpers -------------------------------------------------------------


def _categories(db: Session) -> dict[uuid.UUID, Category]:
    return {c.id: c for c in db.scalars(select(Category))}


def category_names(db: Session) -> list[str]:
    return sorted({c.name for c in db.scalars(select(Category))})


def _facts(item: WardrobeItem) -> dict[str, Any]:
    a = item.attributes or {}
    user, ai = a.get("user") or {}, a.get("ai") or {}
    merged: dict[str, Any] = {}
    for src in (ai, user):  # user corrections win
        for k, v in src.items():
            merged[k] = v
    return merged


def _compact(item: WardrobeItem, cats: dict[uuid.UUID, Category]) -> dict[str, Any]:
    cat = cats.get(item.category_id)
    parent = cats.get(cat.parent_id) if cat and cat.parent_id else None
    colour = garment_colour(item.attributes or {})
    facts = _facts(item)
    desc = facts.get("descriptions") or {}
    return {
        "id": str(item.id),
        "title": item.title,
        "category": cat.name if cat else None,
        "group": parent.name if parent else None,
        "colour": colour["name"],
        "colour_families": colour["families"],
        "availability": item.availability_status,
        "summary": desc.get("short") or desc.get("visual"),
    }


def _owned(db: Session, user_id: uuid.UUID) -> list[WardrobeItem]:
    return list(
        db.scalars(
            select(WardrobeItem)
            .where(WardrobeItem.user_id == user_id)
            .order_by(WardrobeItem.created_at.desc())
        )
    )


def _category_ids(cats: dict[uuid.UUID, Category], name: str) -> set[uuid.UUID]:
    """A leaf name gives itself; a group name (e.g. "Tops") gives its leaves."""
    wanted = {c.id for c in cats.values() if c.name.lower() == name.lower()}
    leaves = {c.id for c in cats.values() if c.parent_id in wanted}
    return (wanted | leaves) if wanted else set()


# --- the tools -----------------------------------------------------------


def find_garments(
    ctx: ToolContext,
    category: str | None = None,
    colour: str | None = None,
    availability: str | None = None,
    text: str | None = None,
) -> dict[str, Any]:
    cats = _categories(ctx.db)
    items = _owned(ctx.db, ctx.user_id)
    if category:
        ids = _category_ids(cats, category)
        items = [i for i in items if i.category_id in ids]
    if availability:
        items = [i for i in items if i.availability_status == availability]
    if colour:
        items = [i for i in items if colour in garment_colour(i.attributes or {})["families"]]
    exact = True
    if text and text.strip() and items:
        # Rank what's left by the wardrobe search. Only word matches count as
        # matches; meaning alone ranks every garment, so it is used for
        # ordering, or (when no garment has the words) as "closest" options.
        result = search_service.search(
            ctx.db,
            ctx.user_id,
            query=text,
            like_item_id=None,
            category_ids=sorted({i.category_id for i in items}),
            availability_status=[availability] if availability else [],
            limit=len(items),
            text_embedder=ctx.text_embedder,
        )
        allowed = {i.id for i in items}
        hits = [h for h in result.hits if h.item.id in allowed]
        matched = [h.item for h in hits if "keyword" in h.signals]
        if matched:
            items = matched
        elif result.semantic_used and hits:
            items, exact = [h.item for h in hits[:5]], False
        else:
            items = []
    listed = [_compact(i, cats) for i in items[:MAX_LISTED]]
    ctx.seen_ids.update(g["id"] for g in listed)
    if not exact:
        return {
            "total": None,
            "note": "No garment mentions those words. These are the closest by meaning; "
            "say they are suggestions, not matches.",
            "garments": listed,
        }
    return {"total": len(items), "listed": len(listed), "garments": listed}


def wardrobe_summary(ctx: ToolContext) -> dict[str, Any]:
    cats = _categories(ctx.db)
    items = _owned(ctx.db, ctx.user_id)
    by_group: dict[str, Counter] = defaultdict(Counter)
    colours: Counter = Counter()
    for i in items:
        cat = cats.get(i.category_id)
        parent = cats.get(cat.parent_id) if cat and cat.parent_id else cat
        by_group[parent.name if parent else "Other"][cat.name if cat else "Other"] += 1
        fams = garment_colour(i.attributes or {})["families"]
        colours[fams[0] if fams else "unknown"] += 1
    return {
        "total": len(items),
        "by_category": {g: dict(c) for g, c in sorted(by_group.items())},
        "by_main_colour": dict(colours.most_common()),
        "by_availability": dict(Counter(i.availability_status for i in items)),
    }


def garment_details(ctx: ToolContext, garment_id: str) -> dict[str, Any]:
    try:
        gid = uuid.UUID(garment_id)
    except ValueError:
        return {"error": "No such garment."}
    item = ctx.db.scalar(
        select(WardrobeItem).where(WardrobeItem.id == gid, WardrobeItem.user_id == ctx.user_id)
    )
    if item is None:
        return {"error": "No such garment."}
    cats = _categories(ctx.db)
    out = _compact(item, cats)
    facts = _facts(item)

    def val(k: str) -> Any:
        v = facts.get(k)
        if isinstance(v, dict):
            if v.get("basis") == "unknown":
                return None
            return v.get("value") or v.get("name") or v.get("level")
        return v

    for k in ("pattern", "fabric_appearance", "collar", "neckline", "sleeve_length",
              "closure", "buttons", "pockets", "lapel", "fit"):  # fmt: skip
        if (v := val(k)) is not None:
            out[k] = v
    if (f := facts.get("formality")) and isinstance(f, dict) and f.get("level"):
        out["formality_1_to_5"] = f["level"]
    for k in ("occasions", "seasons"):
        if facts.get(k):
            out[k] = facts[k]
    desc = facts.get("descriptions") or {}
    out["description"] = desc.get("visual") or desc.get("short")
    ctx.seen_ids.add(out["id"])
    return out


# --- tool definitions for the model ---------------------------------------


def definitions(db: Session) -> list[dict[str, Any]]:
    """OpenAI function-tool schemas (strict: every field present, null = any)."""
    names = category_names(db)
    return [
        {
            "type": "function",
            "name": "find_garments",
            "description": (
                "Find the user's garments. Filters combine (AND); use null for any. "
                "Returns the exact total and up to 15 garments."
            ),
            "strict": True,
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "required": ["category", "colour", "availability", "text"],
                "properties": {
                    "category": {
                        "type": ["string", "null"],
                        "enum": [*names, None],
                        "description": "A category or a group such as Tops, Footwear.",
                    },
                    "colour": {"type": ["string", "null"], "enum": [*FAMILIES, None]},
                    "availability": {
                        "type": ["string", "null"],
                        "enum": [*AVAILABILITY_STATUSES, None],
                        "description": "AVAILABLE means clean and ready to wear.",
                    },
                    "text": {
                        "type": ["string", "null"],
                        "description": (
                            "Words for anything the filters can't express: pattern, fabric, "
                            "occasion, style (e.g. 'linen', 'striped', 'wedding')."
                        ),
                    },
                },
            },
        },
        {
            "type": "function",
            "name": "wardrobe_summary",
            "description": (
                "Counts of the user's garments by category, main colour and availability."
            ),
            "strict": True,
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {},
                "required": [],
            },
        },
        {
            "type": "function",
            "name": "garment_details",
            "description": "Full details of one of the user's garments, by id from find_garments.",
            "strict": True,
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "required": ["garment_id"],
                "properties": {"garment_id": {"type": "string"}},
            },
        },
    ]


def run(ctx: ToolContext, name: str, arguments: str) -> str:
    """Run a tool call from the model. Bad calls return an error the model can read."""
    try:
        args = json.loads(arguments or "{}")
        if not isinstance(args, dict):
            raise ValueError
    except ValueError:
        return json.dumps({"error": "Arguments must be a JSON object."})
    try:
        if name == "find_garments":
            out = find_garments(
                ctx,
                category=args.get("category"),
                colour=args.get("colour") if args.get("colour") in FAMILIES else None,
                availability=args.get("availability")
                if args.get("availability") in AVAILABILITY_STATUSES
                else None,
                text=(args.get("text") or None),
            )
        elif name == "wardrobe_summary":
            out = wardrobe_summary(ctx)
        elif name == "garment_details":
            out = garment_details(ctx, str(args.get("garment_id", "")))
        else:
            out = {"error": f"Unknown tool {name!r}."}
    except ApiError as exc:
        out = {"error": exc.message}
    return json.dumps(out, default=str)
