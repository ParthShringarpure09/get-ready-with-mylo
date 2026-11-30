"""Wardrobe service. Every function takes the owner's user id as a required
argument; there is deliberately no way to load an item by id alone.

Items owned by someone else are reported exactly like missing items (404),
so ids can't be probed for existence.
"""

from __future__ import annotations

import base64
import uuid
from datetime import UTC, datetime

from sqlalchemy import and_, delete, exists, or_, select
from sqlalchemy.orm import Session, aliased

from mylo_api.core.errors import ApiError, not_found
from mylo_api.jobs.garment_embedding import request_embedding
from mylo_api.media.storage import Storage
from mylo_api.models.asset import GarmentAsset
from mylo_api.models.category import Category
from mylo_api.models.wardrobe import WardrobeItem
from mylo_api.wardrobe.schemas import ItemCreate, ItemPatch

MAX_PAGE_SIZE = 100
_NON_NULLABLE = {"category_id", "title", "attributes", "availability_status"}


def require_leaf_category(db: Session, category_id: uuid.UUID) -> None:
    """Friendly 422 up front; the DB trigger is the backstop."""
    child = aliased(Category)
    row = db.execute(
        select(
            Category.id,
            exists().where(child.parent_id == Category.id).label("has_children"),
        ).where(Category.id == category_id)
    ).first()
    if row is None:
        raise ApiError(422, "unknown_category", "Category does not exist.")
    if row.has_children:
        raise ApiError(422, "category_not_leaf", "Choose a specific (leaf) category.")


def get_item(db: Session, owner_id: uuid.UUID, item_id: uuid.UUID) -> WardrobeItem:
    item = db.scalar(
        select(WardrobeItem).where(WardrobeItem.id == item_id, WardrobeItem.user_id == owner_id)
    )
    if item is None:
        raise not_found("Wardrobe item")
    return item


def create_item(db: Session, owner_id: uuid.UUID, data: ItemCreate) -> WardrobeItem:
    require_leaf_category(db, data.category_id)
    item = WardrobeItem(
        user_id=owner_id,  # from the session, never from the request
        category_id=data.category_id,
        title=data.title,
        attributes=data.attributes,
        availability_status=data.availability_status,
        source="MANUAL",  # clients may only create manual items
    )
    db.add(item)
    db.flush()
    request_embedding(db, user_id=owner_id, item_id=item.id)
    db.commit()
    db.refresh(item)
    return item


def items_by_ids(db: Session, owner_id: uuid.UUID, ids: list[uuid.UUID]) -> list[WardrobeItem]:
    """The owner's garments among `ids` (missing or other people's are left out)."""
    if not ids:
        return []
    return list(
        db.scalars(
            select(WardrobeItem).where(WardrobeItem.user_id == owner_id, WardrobeItem.id.in_(ids))
        )
    )


def update_item(
    db: Session, owner_id: uuid.UUID, item_id: uuid.UUID, data: ItemPatch
) -> WardrobeItem:
    item = get_item(db, owner_id, item_id)
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if field in _NON_NULLABLE and value is None:
            raise ApiError(422, "validation_error", f"{field} cannot be null.")
    if "category_id" in changes:
        require_leaf_category(db, changes["category_id"])
    for field, value in changes.items():
        setattr(item, field, value)
    if changes.keys() & {"title", "category_id", "attributes"}:
        request_embedding(db, user_id=owner_id, item_id=item.id)
    db.commit()
    db.refresh(item)
    return item


def delete_item(db: Session, storage: Storage, owner_id: uuid.UUID, item_id: uuid.UUID) -> None:
    """Hard delete. Asset rows, embeddings and outfit links cascade in the DB;
    the asset files are removed from storage after the commit succeeds."""
    item = get_item(db, owner_id, item_id)
    keys = list(
        db.scalars(select(GarmentAsset.object_key).where(GarmentAsset.wardrobe_item_id == item.id))
    )
    _remember_on_capture(db, owner_id, item)
    # A SQL DELETE, not session.delete(): the ORM would try to null the
    # children's foreign keys. The database's ON DELETE CASCADE is the
    # deletion policy (design doc 7.6, 12.12).
    db.execute(delete(WardrobeItem).where(WardrobeItem.id == item.id))
    db.commit()
    for key in keys:
        storage.delete(key)


def _remember_on_capture(db: Session, owner_id: uuid.UUID, item: WardrobeItem) -> None:
    """A garment that came from a photo leaves a note on its capture record:
    what the owner had made of it (name, category, corrections). If the same
    photo is sent again, the garment can be added back as they left it."""
    from mylo_api.models.capture import CaptureRecord

    raw = ((item.attributes or {}).get("provenance") or {}).get("capture_record_id")
    if not raw:
        return
    try:
        record = db.scalar(
            select(CaptureRecord).where(
                CaptureRecord.id == uuid.UUID(str(raw)), CaptureRecord.user_id == owner_id
            )
        )
    except ValueError:
        return
    if record is None:
        return
    record.extracted_fields = {
        **(record.extracted_fields or {}),
        "removed_item": {
            "item_id": str(item.id),
            "title": item.title,
            "category_id": str(item.category_id),
            "user": (item.attributes or {}).get("user") or {},
            "removed_at": datetime.now(UTC).isoformat(),
        },
    }


def image_asset(db: Session, owner_id: uuid.UUID, item_id: uuid.UUID, variant: str) -> GarmentAsset:
    """`original` = crop of the user's real photo; `generated` = AI reconstruction."""
    item = get_item(db, owner_id, item_id)
    asset_type = "PROCESSED" if variant == "generated" else "ORIGINAL"
    asset = db.scalar(
        select(GarmentAsset)
        .where(GarmentAsset.wardrobe_item_id == item.id, GarmentAsset.asset_type == asset_type)
        .order_by(GarmentAsset.created_at.desc())
        .limit(1)
    )
    if asset is None:
        raise not_found("Image")
    return asset


# --- listing with keyset pagination --------------------------------------


def _encode_cursor(item: WardrobeItem) -> str:
    raw = f"{item.created_at.isoformat()}|{item.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        created, item_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        return datetime.fromisoformat(created), uuid.UUID(item_id)
    except Exception as exc:  # noqa: BLE001 - any malformed cursor is a client error
        raise ApiError(422, "invalid_cursor", "Cursor is invalid.") from exc


def list_items(
    db: Session,
    owner_id: uuid.UUID,
    *,
    limit: int,
    cursor: str | None,
    category_id: uuid.UUID | None,
    availability_status: str | None,
) -> tuple[list[WardrobeItem], str | None]:
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    query = select(WardrobeItem).where(WardrobeItem.user_id == owner_id)
    if category_id is not None:
        query = query.where(WardrobeItem.category_id == category_id)
    if availability_status is not None:
        query = query.where(WardrobeItem.availability_status == availability_status)
    if cursor:
        created, last_id = _decode_cursor(cursor)
        query = query.where(
            or_(
                WardrobeItem.created_at < created,
                and_(WardrobeItem.created_at == created, WardrobeItem.id < last_id),
            )
        )
    rows = list(
        db.scalars(
            query.order_by(WardrobeItem.created_at.desc(), WardrobeItem.id.desc()).limit(limit + 1)
        )
    )
    next_cursor = _encode_cursor(rows[limit - 1]) if len(rows) > limit else None
    return rows[:limit], next_cursor


def list_categories(db: Session) -> list[tuple[Category, bool]]:
    child = aliased(Category)
    has_children = exists().where(child.parent_id == Category.id)
    rows = db.execute(
        select(Category, ~has_children).order_by(Category.taxonomy_version, Category.name)
    ).all()
    return [(category, is_leaf) for category, is_leaf in rows]
