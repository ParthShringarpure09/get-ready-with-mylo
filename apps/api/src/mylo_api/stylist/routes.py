"""Stylist endpoints: style rules, saved outfits (chat endpoints are in
`chat_routes.py`)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field

from mylo_api.assistant.colours import FAMILIES
from mylo_api.auth.deps import Auth, DbSession
from mylo_api.core.errors import ApiError
from mylo_api.stylist import learn, outfits, rules
from mylo_api.stylist.garments import wardrobe

router = APIRouter(tags=["stylist"])


# --- style rules -------------------------------------------------------------


class RulesIO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_heel_cm: float | None = Field(default=None, ge=0, le=20)
    cover_arms: bool = False
    avoid_colours: list[str] = Field(default_factory=list, max_length=10)
    excluded_items: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    style_notes: str | None = Field(default=None, max_length=500)


@router.get("/stylist/profile", response_model=RulesIO)
def get_rules(auth: Auth, db: DbSession) -> Any:
    """Your style rules. Mylo never breaks them."""
    return rules.load(db, auth.user.id).as_dict()


@router.put("/stylist/profile", response_model=RulesIO)
def put_rules(body: RulesIO, auth: Auth, db: DbSession) -> Any:
    unknown = [c for c in body.avoid_colours if c not in FAMILIES]
    if unknown:
        raise ApiError(422, "unknown_colour", f"Unknown colour: {', '.join(unknown)}.")
    owned = {str(g.id) for g in wardrobe(db, auth.user.id)}
    excluded = [str(i) for i in body.excluded_items if str(i) in owned]
    saved = rules.save(
        db,
        auth.user.id,
        rules.StyleRules(
            max_heel_cm=body.max_heel_cm,
            cover_arms=body.cover_arms,
            avoid_colours=sorted(set(body.avoid_colours)),
            excluded_items=excluded,
            style_notes=(body.style_notes or "").strip() or None,
        ),
    )
    db.commit()
    return saved.as_dict()


# --- saved outfits -----------------------------------------------------------


class NameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=80)


@router.get("/outfits")
def list_saved(auth: Auth, db: DbSession) -> list[dict[str, Any]]:
    """Saved outfits, newest first. A garment deleted since is flagged `missing`."""
    return [outfits.view(db, o) for o in outfits.saved(db, auth.user.id)]


@router.get("/outfits/{outfit_id}")
def get_outfit(outfit_id: uuid.UUID, auth: Auth, db: DbSession) -> dict[str, Any]:
    return outfits.view(db, outfits.get(db, auth.user.id, outfit_id))


@router.post("/outfits/{outfit_id}/save")
def save_outfit(outfit_id: uuid.UUID, body: NameIn, auth: Auth, db: DbSession) -> dict[str, Any]:
    o = outfits.save(db, auth.user.id, outfit_id, body.name)
    learn.update(db, auth.user.id)
    db.commit()
    return outfits.view(db, o)


@router.patch("/outfits/{outfit_id}")
def rename_outfit(outfit_id: uuid.UUID, body: NameIn, auth: Auth, db: DbSession) -> dict[str, Any]:
    if not body.name:
        raise ApiError(422, "name_required", "Give the outfit a name.")
    o = outfits.rename(db, auth.user.id, outfit_id, body.name)
    db.commit()
    return outfits.view(db, o)


@router.post("/outfits/{outfit_id}/unsave", status_code=204)
def unsave_outfit(outfit_id: uuid.UUID, auth: Auth, db: DbSession) -> Response:
    outfits.unsave(db, auth.user.id, outfit_id)
    db.commit()
    return Response(status_code=204)


@router.delete("/outfits/{outfit_id}", status_code=204)
def delete_outfit(outfit_id: uuid.UUID, auth: Auth, db: DbSession) -> Response:
    outfits.delete_outfit(db, auth.user.id, outfit_id)
    db.commit()
    return Response(status_code=204)


@router.post("/outfits/{outfit_id}/worn")
def wear_again(outfit_id: uuid.UUID, auth: Auth, db: DbSession) -> dict[str, Any]:
    """Wore it again: recorded, and it feeds what Mylo learns."""
    o = outfits.worn(db, auth.user.id, outfit_id)
    learn.update(db, auth.user.id)
    db.commit()
    return outfits.view(db, o)
