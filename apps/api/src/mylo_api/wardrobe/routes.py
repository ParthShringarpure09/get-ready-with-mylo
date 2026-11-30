"""/wardrobe/items and /categories routes. All require a signed-in user."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Query, Response, status

from mylo_api.auth.deps import Auth, DbSession
from mylo_api.core.errors import not_found
from mylo_api.media.storage import StorageDep
from mylo_api.wardrobe import basics, service
from mylo_api.wardrobe.schemas import (
    Availability,
    BasicOut,
    BasicsAdd,
    BasicsAdded,
    CategoryOut,
    ItemCreate,
    ItemOut,
    ItemPage,
    ItemPatch,
)

router = APIRouter(tags=["wardrobe"])


@router.get("/wardrobe/items", response_model=ItemPage)
def list_items(
    auth: Auth,
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=service.MAX_PAGE_SIZE),
    cursor: str | None = None,
    category_id: uuid.UUID | None = None,
    availability_status: Availability | None = None,
    ids: str | None = Query(
        default=None, description="Comma-separated garment ids: which of these still exist"
    ),
) -> Any:
    if ids is not None:
        # Live check for screens that show garments from earlier (Mylo's chat).
        wanted = []
        for raw in ids.split(",")[:100]:
            try:
                wanted.append(uuid.UUID(raw.strip()))
            except ValueError:
                continue
        found = service.items_by_ids(db, auth.user.id, wanted)
        return ItemPage(items=[ItemOut.model_validate(i) for i in found], next_cursor=None)
    items, next_cursor = service.list_items(
        db,
        auth.user.id,
        limit=limit,
        cursor=cursor,
        category_id=category_id,
        availability_status=availability_status,
    )
    return ItemPage(items=[ItemOut.model_validate(i) for i in items], next_cursor=next_cursor)


@router.post("/wardrobe/items", response_model=ItemOut, status_code=status.HTTP_201_CREATED)
def create_item(body: ItemCreate, auth: Auth, db: DbSession) -> Any:
    return service.create_item(db, auth.user.id, body)


@router.get("/wardrobe/basics", response_model=list[BasicOut])
def list_basics(auth: Auth, db: DbSession) -> Any:
    """Everyday basics to tick instead of photographing, with what you already own."""
    return basics.catalogue(db, auth.user.id)


@router.post("/wardrobe/basics", response_model=BasicsAdded, status_code=status.HTTP_201_CREATED)
def add_basics(body: BasicsAdd, auth: Auth, db: DbSession) -> Any:
    """Add the ticked basics to the wardrobe. Ones you already own are skipped."""
    created, skipped = basics.add(db, auth.user.id, [(p.key, p.colour) for p in body.picks])
    return BasicsAdded(added=[ItemOut.model_validate(i) for i in created], skipped=skipped)


@router.get("/wardrobe/items/{item_id}", response_model=ItemOut)
def get_item(item_id: uuid.UUID, auth: Auth, db: DbSession) -> Any:
    return service.get_item(db, auth.user.id, item_id)


@router.patch("/wardrobe/items/{item_id}", response_model=ItemOut)
def update_item(item_id: uuid.UUID, body: ItemPatch, auth: Auth, db: DbSession) -> Any:
    return service.update_item(db, auth.user.id, item_id, body)


@router.delete("/wardrobe/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(item_id: uuid.UUID, auth: Auth, db: DbSession, storage: StorageDep) -> Response:
    service.delete_item(db, storage, auth.user.id, item_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/wardrobe/items/{item_id}/image")
def item_image(
    item_id: uuid.UUID,
    auth: Auth,
    db: DbSession,
    storage: StorageDep,
    variant: Literal["original", "generated"] = "original",
) -> Response:
    """`original`: crop of the user's own photo. `generated`: AI-reconstructed
    product image, labelled as such in the response headers."""
    asset = service.image_asset(db, auth.user.id, item_id, variant)
    try:
        data = storage.get(asset.object_key)
    except FileNotFoundError as exc:
        raise not_found("Image") from exc
    headers = {
        "Cache-Control": "private, max-age=300",
        "X-Content-Type-Options": "nosniff",
        "X-Mylo-Image-Kind": "generated" if variant == "generated" else "photo",
    }
    return Response(content=data, media_type=asset.mime_type, headers=headers)


@router.post("/wardrobe/items/{item_id}/reconstruct", status_code=status.HTTP_202_ACCEPTED)
def reconstruct(item_id: uuid.UUID, auth: Auth, db: DbSession) -> dict:
    """Queue (re)generation of the garment's clean product image."""
    from mylo_api.captures.service import request_reconstruction

    job = request_reconstruction(db, auth.user.id, item_id)
    return {"job_id": str(job.id), "status": job.status}


@router.get("/categories", response_model=list[CategoryOut], tags=["categories"])
def list_categories(auth: Auth, db: DbSession) -> Any:
    return [
        CategoryOut(
            id=c.id,
            parent_id=c.parent_id,
            name=c.name,
            taxonomy_version=c.taxonomy_version,
            is_leaf=is_leaf,
        )
        for c, is_leaf in service.list_categories(db)
    ]
