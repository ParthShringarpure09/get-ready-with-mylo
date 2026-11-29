"""/receipts: read garments off a receipt photo, then add the ticked ones."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field

from mylo_api.auth.deps import Auth, DbSession
from mylo_api.config import get_settings
from mylo_api.core.errors import ApiError
from mylo_api.receipts import service
from mylo_api.receipts.model import OpenAIReceiptReader, ReceiptReader
from mylo_api.wardrobe.schemas import ItemOut

router = APIRouter(tags=["receipts"])


class LineOut(BaseModel):
    name: str
    category: str
    category_id: uuid.UUID
    colour_name: str | None
    colour_hex: str | None
    size: str | None
    quantity: int
    price: float | None
    currency: str | None


class ReadingOut(BaseModel):
    store: str | None
    purchase_date: str | None
    lines: list[LineOut]
    model: str


class LineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    category_id: uuid.UUID
    colour_name: str | None = Field(default=None, max_length=40)
    colour_hex: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    size: str | None = Field(default=None, max_length=20)
    price: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=3)


class AddIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    store: str | None = Field(default=None, max_length=80)
    purchase_date: str | None = Field(default=None, max_length=10)
    lines: list[LineIn] = Field(min_length=1, max_length=50)


class AddOut(BaseModel):
    added: list[ItemOut]


def receipt_reader_dep() -> ReceiptReader:
    s = get_settings()
    if not s.openai_api_key:
        raise ApiError(503, "receipts_unavailable", "Receipt reading isn't set up on this server.")
    return OpenAIReceiptReader(s.openai_api_key, s.openai_receipt_model or s.openai_vision_model)


@router.post("/receipts/read", response_model=ReadingOut)
async def read_receipt(
    auth: Auth,
    db: DbSession,
    file: Annotated[UploadFile, File()],
    reader: Annotated[ReceiptReader, Depends(receipt_reader_dep)],
) -> Any:
    """Read the wearable items off a receipt photo or screenshot. Nothing is
    stored: the result comes back for the owner to tick."""
    limit = get_settings().upload_max_bytes
    raw = await file.read(limit + 1)
    if len(raw) > limit:
        raise ApiError(413, "file_too_large", f"The file is larger than {limit // 2**20} MB.")
    return service.read(db, auth.user.id, raw, reader)


@router.post("/receipts/add", response_model=AddOut, status_code=status.HTTP_201_CREATED)
def add_from_receipt(body: AddIn, auth: Auth, db: DbSession) -> Any:
    """Add the ticked receipt lines to the wardrobe."""
    created = service.add(db, auth.user.id, body.lines, body.store, body.purchase_date)
    return AddOut(added=[ItemOut.model_validate(i) for i in created])
