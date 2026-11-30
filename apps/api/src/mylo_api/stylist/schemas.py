"""Structured outputs for the styling steps. The model must return exactly
these shapes (OpenAI Structured Outputs, strict), validated by Pydantic.

Garment ids are never free text: the style step's schema is built per
request with an enum of the ids retrieval actually found for each slot, so
the model cannot name a garment that isn't in the user's wardrobe (and the
validator checks again regardless).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, create_model

from mylo_api.intelligence.schemas import LeafCategory

Slot = Literal["top", "bottom", "one_piece", "outer", "shoes", "bag", "accessory"]
Family = Literal[
    "black", "white", "cream", "beige", "brown", "grey", "navy", "blue", "teal", "green",
    "olive", "yellow", "orange", "red", "burgundy", "pink", "purple", "gold", "silver",
    "multicolour",
]  # fmt: skip
Intent = Literal[
    "new_request",  # a new occasion to dress for
    "answer",  # answers Mylo's question
    "accept",  # yes to the pitched direction: build it
    "reject",  # doesn't like the pitch or the look
    "another_look",  # wants a different outfit for the same occasion
    "change",  # adjust ("more casual", "no jeans", "use the blazer")
    "rule",  # states a lasting rule ("I never wear heels over 5 cm")
    "smalltalk",
    "other",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Question(_Strict):
    about: Literal["time", "place", "theme", "dress_code", "other"]
    text: str


class StatedRules(_Strict):
    max_heel_cm: float | None
    cover_arms: bool | None
    avoid_colours: list[Family]


class Understanding(_Strict):
    intent: Intent
    occasion: str | None  # "date", "girls' night", "funeral", "uni"
    label: str | None  # short title for the occasion: "Date at Wonderbar"
    venue: str | None  # a named place, exactly as given
    area: str | None  # neighbourhood or district ("Merchant City")
    city: str | None
    when_local: str | None  # ISO local date-time if the date and time are known or clear
    date_local: str | None  # ISO date if only the day is known
    time_known: bool
    vibe_cues: list[str]
    dress_code: Literal["casual", "smart casual", "smart", "formal", "black tie", "unknown"]
    tone: Literal["playful", "neutral", "serious"]
    question: Question | None  # at most one, only for what can't be looked up or inferred
    change_request: str | None
    exclusions: list[str]  # garments ruled out, in the user's words ("the blazer")
    stated_rules: StatedRules | None


class SlotTarget(_Strict):
    slot: Slot
    garment: str  # the ideal piece: "camel overcoat"
    categories: list[LeafCategory]  # acceptable categories, best first
    colours: list[Family]  # colour families, best first
    priority: Literal["must", "nice"]
    styling: str | None  # "tucked", "sleeves pushed", "belted"


class Brief(_Strict):
    title: str
    vibe: str
    palette: list[Family]
    formality: int  # 1-5
    structure: Literal["separates", "one_piece", "either"]
    slots: list[SlotTarget]
    fallbacks: list[str]  # the plan B chain in words, in order
    rules: list[str]  # profile rules and positive proportion notes that apply
    extras: list[str]  # tips to offer: "offer the coat", "take an umbrella"
    pitch: str  # the direction in words, for the chat
    suggest_saved_id: str | None  # a saved outfit that already fits, if any


class Visualisation(_Strict):
    tuck: Literal["none", "full", "half", "front"]
    sleeves: Literal["as_is", "pushed", "rolled"]
    layers_open: bool  # outer layer worn open
    notes: list[str]  # other styling touches: "belt matches the boots"


def style_schema(candidates: dict[str, list[str]]) -> type[BaseModel]:
    """The style step's output, with one pick field per slot restricted to
    that slot's retrieved ids (or "none")."""
    fields: dict = {}
    for slot, ids in candidates.items():
        choices = tuple(ids) + ("none",)
        if slot in ("top", "accessory"):
            fields[f"{slot}_ids"] = (list[Literal[choices]], ...)  # type: ignore[valid-type]
        else:
            fields[f"{slot}_id"] = (Literal[choices], ...)  # type: ignore[valid-type]
    fields.update(
        explanation=(str, ...),  # "Why it works"
        tips=(list[str], ...),
        visualisation=(Visualisation, ...),
        revise_brief=(str | None, ...),  # set only if every fallback makes the look worse
    )
    return create_model("StyleResult", __config__=ConfigDict(extra="forbid"), **fields)
