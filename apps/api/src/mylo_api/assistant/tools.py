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
    # Garments the user must confirm before they are deleted (never deleted here).
    pending_removal: list[str] = field(default_factory=list)
    # Whether a tool changed the wardrobe this turn (the app then refreshes).
    changed: bool = False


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


SEASONS = ("spring", "summer", "autumn", "winter")


def _seasons(item: WardrobeItem) -> set[str]:
    """Seasons a garment is for; "all year" counts as every season."""
    raw = _facts(item).get("seasons") or []
    found = set()
    for s in raw if isinstance(raw, list) else []:
        s = str(s).lower()
        if "all" in s or "year" in s:
            return set(SEASONS)
        found |= {x for x in SEASONS if x in s or (x == "autumn" and "fall" in s)}
    return found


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
    season: str | None = None,
) -> dict[str, Any]:
    cats = _categories(ctx.db)
    items = _owned(ctx.db, ctx.user_id)
    if season:
        items = [i for i in items if season in _seasons(i)]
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

    for k in ("pattern", "fabric_appearance", "collar", "neckline", "sleeve_length", "heel_height",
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


def _own_item(ctx: ToolContext, garment_id: str) -> WardrobeItem | None:
    try:
        gid = uuid.UUID(str(garment_id))
    except ValueError:
        return None
    return ctx.db.scalar(
        select(WardrobeItem).where(WardrobeItem.id == gid, WardrobeItem.user_id == ctx.user_id)
    )


def update_garment(
    ctx: ToolContext,
    garment_id: str,
    title: str | None = None,
    colour: str | None = None,
    category: str | None = None,
    availability: str | None = None,
) -> dict[str, Any]:
    """Change one garment through the same service the app uses, then read it
    back from the database so the reply reports what was actually saved."""
    from mylo_api.assistant.colours import families_from_name, reference_hex
    from mylo_api.wardrobe import service as wardrobe_service
    from mylo_api.wardrobe.schemas import ItemPatch

    item = _own_item(ctx, garment_id)
    if item is None:
        return {"error": "No such garment in this wardrobe."}
    cats = _categories(ctx.db)
    patch: dict[str, Any] = {}
    if title and title.strip():
        patch["title"] = title.strip()[:120]
    if category:
        leaf = [c for c in cats.values() if c.name.lower() == category.lower() and c.parent_id]
        if not leaf:
            return {"error": f"{category} isn't a garment category."}
        patch["category_id"] = leaf[0].id
    if availability:
        if availability not in AVAILABILITY_STATUSES:
            return {"error": "Unknown availability."}
        patch["availability_status"] = availability
    if colour and colour.strip():
        families = families_from_name(colour)
        if not families:
            return {"error": f"I don't know the colour {colour!r}. Use a common colour name."}
        new_colour = colour.strip().lower()[:40]
        attrs = json.loads(json.dumps(item.attributes or {}))
        attrs.setdefault("user", {})["primary_colour"] = {
            "name": new_colour,
            "hex": reference_hex(families[0]),
        }
        patch["attributes"] = attrs
        # Keep the name truthful: "Champagne silk tie" -> "Dark blue silk tie".
        if "title" not in patch:
            renamed = _recolour_title(
                item.title, garment_colour(item.attributes or {})["name"], new_colour
            )
            if renamed != item.title:
                patch["title"] = renamed
    if not patch:
        return {"error": "Nothing to change."}
    wardrobe_service.update_item(ctx.db, ctx.user_id, item.id, ItemPatch(**patch))
    ctx.changed = True
    saved = _own_item(ctx, garment_id)  # re-read: report the stored state
    if saved is None:
        return {"error": "The change could not be confirmed."}
    out = _compact(saved, _categories(ctx.db))
    ctx.seen_ids.add(out["id"])
    result: dict[str, Any] = {"saved": True, "garment": out}
    if "attributes" in patch and saved.source == "PHOTO_CAPTURE":
        result["picture_note"] = (
            "The garment's picture still shows the old colour. A new picture can be "
            "made from the garment's page (Regenerate)."
        )
    return result


def _recolour_title(title: str, old: str | None, new: str) -> str:
    """Swap the old colour words in a name for the new ones, if they're there."""
    if not old or not title:
        return title
    i = title.lower().find(old.lower())
    if i < 0:
        return title
    out = title[:i] + new + title[i + len(old) :]
    return out[0].upper() + out[1:] if i == 0 else out


def request_removal(ctx: ToolContext, garment_ids: list[str]) -> dict[str, Any]:
    """Ask the user to confirm removing garments. Nothing is deleted here: the
    app shows Remove / Keep buttons and deletes only after the user taps."""
    cats = _categories(ctx.db)
    found = []
    for gid in garment_ids[:10]:
        item = _own_item(ctx, gid)
        if item is not None and str(item.id) not in ctx.pending_removal:
            found.append(_compact(item, cats))
            ctx.pending_removal.append(str(item.id))
    if not found:
        return {"error": "None of those garments are in this wardrobe."}
    ctx.seen_ids.update(g["id"] for g in found)
    return {
        "removed": False,
        "awaiting_confirmation": found,
        "note": "Not removed yet. The app shows Remove and Keep buttons. Ask the user to confirm.",
    }


# --- tool definitions for the model ---------------------------------------


def definitions(db: Session) -> list[dict[str, Any]]:
    """OpenAI function-tool schemas (strict: every field present, null = any)."""
    names = category_names(db)
    leaves = sorted({c.name for c in db.scalars(select(Category)) if c.parent_id})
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
                "required": ["category", "colour", "availability", "text", "season"],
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
                    "season": {
                        "type": ["string", "null"],
                        "enum": [*SEASONS, None],
                        "description": "Garments for this season (all-year garments count).",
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
        {
            "type": "function",
            "name": "update_garment",
            "description": (
                "Change one of the user's garments (name, main colour, category or "
                "availability). null leaves a field as it is. Returns what was saved."
            ),
            "strict": True,
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "required": ["garment_id", "title", "colour", "category", "availability"],
                "properties": {
                    "garment_id": {"type": "string"},
                    "title": {"type": ["string", "null"]},
                    "colour": {
                        "type": ["string", "null"],
                        "description": "A colour name such as 'dark blue' or 'olive'.",
                    },
                    "category": {"type": ["string", "null"], "enum": [*leaves, None]},
                    "availability": {
                        "type": ["string", "null"],
                        "enum": [*AVAILABILITY_STATUSES, None],
                    },
                },
            },
        },
        {
            "type": "function",
            "name": "request_removal",
            "description": (
                "Ask to remove garments from the wardrobe. Does NOT delete: the app "
                "asks the user to confirm with a button."
            ),
            "strict": True,
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "required": ["garment_ids"],
                "properties": {"garment_ids": {"type": "array", "items": {"type": "string"}}},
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
                season=args.get("season") if args.get("season") in SEASONS else None,
            )
        elif name == "wardrobe_summary":
            out = wardrobe_summary(ctx)
        elif name == "garment_details":
            out = garment_details(ctx, str(args.get("garment_id", "")))
        elif name == "update_garment":
            out = update_garment(
                ctx,
                str(args.get("garment_id", "")),
                title=args.get("title"),
                colour=args.get("colour"),
                category=args.get("category"),
                availability=args.get("availability"),
            )
        elif name == "request_removal":
            ids = args.get("garment_ids")
            out = request_removal(ctx, [str(i) for i in ids] if isinstance(ids, list) else [])
        else:
            out = {"error": f"Unknown tool {name!r}."}
    except ApiError as exc:
        out = {"error": exc.message}
    return json.dumps(out, default=str)
