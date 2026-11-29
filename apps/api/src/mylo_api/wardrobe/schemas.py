from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from mylo_api.models.wardrobe import AVAILABILITY_STATUSES

Availability = Literal["AVAILABLE", "IN_LAUNDRY", "STORED_AWAY", "RETIRED"]
assert set(AVAILABILITY_STATUSES) == set(Availability.__args__)  # keep in sync with the DB CHECK

# The attribute structure is a separate design task (design doc §3.5), so
# any JSON object is accepted for now -- but bounded in size.
MAX_ATTRIBUTES_BYTES = 32_000


def _check_attributes(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value is not None and len(json.dumps(value)) > MAX_ATTRIBUTES_BYTES:
        raise ValueError(f"attributes must be under {MAX_ATTRIBUTES_BYTES} bytes as JSON")
    return value


class ItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")  # rejects user_id, source, id, ...

    category_id: uuid.UUID
    title: str = Field(min_length=1, max_length=255)
    attributes: dict[str, Any] = Field(default_factory=dict)
    availability_status: Availability = "AVAILABLE"

    _attrs = field_validator("attributes")(_check_attributes)


class ItemPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: uuid.UUID | None = None
    title: str | None = Field(default=None, min_length=1, max_length=255)
    attributes: dict[str, Any] | None = None
    availability_status: Availability | None = None

    _attrs = field_validator("attributes")(_check_attributes)


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category_id: uuid.UUID
    title: str
    attributes: dict[str, Any]
    availability_status: str
    source: str
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def colour_families(self) -> list[str]:
        """Colour families ("black", "olive"...), same rules as the assistant's."""
        from mylo_api.assistant.colours import garment_colour

        return garment_colour(self.attributes or {})["families"]


class ItemPage(BaseModel):
    items: list[ItemOut]
    next_cursor: str | None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    taxonomy_version: str
    is_leaf: bool


# --- Basic wardrobe (tick everyday garments instead of photographing them) ---


class BasicColourOut(BaseModel):
    key: str
    name: str
    hex: str
    title: str  # the garment's name once added: "White crew-neck T-shirt"
    owned: bool


class BasicOut(BaseModel):
    key: str
    name: str
    group: str
    category_id: uuid.UUID
    category: str
    kind: str
    fit: Literal["men", "women", "unisex"]
    colours: list[BasicColourOut]


class BasicPick(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(max_length=40)
    colour: str = Field(max_length=40)


class BasicsAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")

    picks: list[BasicPick] = Field(min_length=1, max_length=60)


class BasicsAdded(BaseModel):
    added: list[ItemOut]
    skipped: int
