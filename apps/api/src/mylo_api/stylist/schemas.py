"""Shapes the stylist agent returns (OpenAI Structured Outputs, strict) and
the vocabularies its tools accept.

Garment ids in an answer are checked by the server against this user's
wardrobe and the validator before anything is shown; a look that fails is
sent back once to be fixed, then dropped.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

Slot = Literal["top", "bottom", "one_piece", "outer", "shoes", "bag", "accessory"]
SLOT_NAMES: tuple[str, ...] = ("top", "bottom", "one_piece", "outer", "shoes", "bag", "accessory")
Family = Literal[
    "black", "white", "cream", "beige", "brown", "grey", "navy", "blue", "teal", "green",
    "olive", "yellow", "orange", "red", "burgundy", "pink", "purple", "gold", "silver",
    "multicolour",
]  # fmt: skip
FAMILY_NAMES: tuple[str, ...] = Family.__args__  # type: ignore[attr-defined]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StatedRules(_Strict):
    max_heel_cm: float | None
    cover_arms: bool | None
    avoid_colours: list[Family]


class Visualisation(_Strict):
    tuck: Literal["none", "full", "half", "front"]
    sleeves: Literal["as_is", "pushed", "rolled"]
    layers_open: bool  # outer layer worn open
    notes: list[str]  # other styling touches: "belt matches the boots"


class StandIn(_Strict):
    wanted: str  # the ideal piece the user doesn't have: "camel overcoat"
    used_item_id: str | None  # the garment standing in for it, or null if left out


class Look(_Strict):
    name: str  # "Warm neutrals for Wonderbar"
    item_ids: list[str]  # ids from tool results only
    why: str  # why it works, one or two sentences
    tips: list[str]  # up to four short practical tips
    how_to_wear: Visualisation
    stand_ins: list[StandIn]


class AgentAnswer(_Strict):
    message: str  # Mylo's chat message
    looks: list[Look]  # up to three, best first
    worth_adding: list[str]  # pieces that would fill a gap, at most two
    question: str | None  # one question, asked after the looks
    occasion: str | None  # short label: "Date at Wonderbar"
    tone: Literal["playful", "neutral", "serious"]
    saved_outfit_id: str | None  # a saved outfit that already suits this, if any
