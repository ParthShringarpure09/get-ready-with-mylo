"""Development seed: two users with separate sample wardrobes.

    MYLO_SEED_PASSWORD='a long dev password' uv run python -m mylo_api.seed

- Refuses to run when MYLO_ENVIRONMENT=production.
- No hardcoded credentials: the password comes from MYLO_SEED_PASSWORD.
- Repeatable: users are matched by email and garments by `seed_key`, so a
  second run updates rather than duplicates. Running it never touches
  garments without a seed key (anything you added yourself).
- Queues embedding jobs; run the worker to compute vectors.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mylo_api.config import get_settings
from mylo_api.core.security import hash_password
from mylo_api.jobs.garment_embedding import request_embedding
from mylo_api.models.category import Category
from mylo_api.models.profile import UserProfile
from mylo_api.models.user import User
from mylo_api.models.wardrobe import WardrobeItem
from mylo_api.seed_data import SEED_VERSION, USERS

ATTRS_VERSION = "garment-attrs-v1"


@dataclass
class SeedReport:
    users_created: int = 0
    items_created: int = 0
    items_updated: int = 0
    items_unchanged: int = 0


def _attributes(row: tuple) -> dict:
    key, _title, _cat, colour, hex_, pattern, fabric, formality, occasions, seasons, short = row
    return {
        "schema_version": ATTRS_VERSION,
        "seed_key": key,
        # Entered facts, not AI output: stored as the owner's data.
        "user": {
            "primary_colour": {"name": colour, "hex": hex_},
            "pattern": {"value": pattern},
            "fabric_appearance": {"value": fabric},
            "formality": {"level": formality},
            "occasions": occasions,
            "seasons": seasons,
            "descriptions": {"short": short},
        },
        "provenance": {"source": "seed", "seed_version": SEED_VERSION},
    }


def seed(db: Session, password: str) -> SeedReport:
    if get_settings().environment == "production":
        raise SystemExit("Refusing to seed a production environment.")
    if len(password) < 12:
        raise SystemExit("MYLO_SEED_PASSWORD must be at least 12 characters.")

    leaf = dict(
        db.execute(
            select(Category.name, Category.id).where(
                Category.taxonomy_version == "v1", Category.parent_id.is_not(None)
            )
        ).all()
    )
    report = SeedReport()

    for email, rows in USERS.items():
        user = db.scalar(select(User).where(func.lower(User.email) == email))
        if user is None:
            user = User(email=email, password_hash=hash_password(password), status="ACTIVE")
            db.add(user)
            db.flush()
            db.add(UserProfile(user_id=user.id, locale="en-GB", settings={}))
            report.users_created += 1

        existing = {
            item.attributes.get("seed_key"): item
            for item in db.scalars(
                select(WardrobeItem).where(
                    WardrobeItem.user_id == user.id,
                    WardrobeItem.attributes["seed_key"].astext.is_not(None),
                )
            )
        }
        for row in rows:
            key, title, category = row[0], row[1], row[2]
            if category not in leaf:
                raise SystemExit(f"{key}: unknown leaf category {category!r}")
            attrs = _attributes(row)
            item = existing.get(key)
            if item is None:
                item = WardrobeItem(
                    user_id=user.id,
                    category_id=leaf[category],
                    title=title,
                    attributes=attrs,
                    availability_status="AVAILABLE",
                    source="SEED",
                )
                db.add(item)
                db.flush()
                report.items_created += 1
            elif (item.title, item.category_id, item.attributes) != (title, leaf[category], attrs):
                item.title, item.category_id, item.attributes = title, leaf[category], attrs
                report.items_updated += 1
            else:
                report.items_unchanged += 1
                continue
            request_embedding(db, user_id=user.id, item_id=item.id)
    db.commit()
    return report


def main() -> None:
    password = os.environ.get("MYLO_SEED_PASSWORD")
    if not password:
        sys.exit("Set MYLO_SEED_PASSWORD (12+ characters) for the dev accounts.")
    from mylo_api.db.session import SessionLocal

    with SessionLocal() as db:
        report = seed(db, password)
    print(
        f"Seed {SEED_VERSION}: {report.users_created} users created, "
        f"{report.items_created} garments created, {report.items_updated} updated, "
        f"{report.items_unchanged} unchanged. Accounts: {', '.join(USERS)}"
    )
    print("Run the worker to compute embeddings: uv run python -m mylo_api.worker")


if __name__ == "__main__":
    main()
