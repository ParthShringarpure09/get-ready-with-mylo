"""Account deletion and data export (UK GDPR: right to erasure, right of
access / data portability).

Deletion is immediate and permanent:
1. the password is checked again (a stolen session alone cannot delete);
2. the `users` row is deleted with SQL, so the database's ON DELETE rules
   are the policy: every user-owned row cascades, and `ai_usage_events`
   keeps its cost with the user link cleared (SET NULL);
3. after the commit, every stored file under `users/<id>/` is removed.

If step 3 fails the account is already gone; the leftover prefix is logged
at ERROR with the user id (not personal data on its own) so it can be
purged by hand. A worker job running at that instant can still write one
file after the purge; that is the same leftover case.

The export is built from the schema itself: every table with a `user_id`
column, plus child tables that reach one through a foreign key. A new table
is included automatically; columns in `_NEVER_EXPORT` are left out.
"""

from __future__ import annotations

import io
import json
import logging
import uuid
import zipfile
from datetime import UTC, date, datetime
from decimal import Decimal
from tempfile import SpooledTemporaryFile
from typing import Any

from sqlalchemy import Table, delete, select
from sqlalchemy.orm import Session

from mylo_api.core import security
from mylo_api.core.errors import ApiError
from mylo_api.db.base import Base
from mylo_api.media.storage import Storage, user_prefix
from mylo_api.models.user import User

log = logging.getLogger(__name__)

# Secrets and machine-only data. Embedding vectors are derived numbers
# (useless to a person); their metadata rows are still exported.
_NEVER_EXPORT = {"password_hash", "token_hash", "csrf_token_hash", "embedding"}
# Tables that hold no user data, or are handled separately.
_SKIP_TABLES = {"users", "categories", "subscription_plans"}
# Columns that point at stored files, per table.
_FILE_COLUMNS = {
    "media_uploads": "object_key",
    "garment_assets": "object_key",
    "purchase_receipt_assets": "object_key",
}


def delete_account(db: Session, storage: Storage, user: User, password: str) -> None:
    if not security.verify_password(user.password_hash, password):
        raise ApiError(403, "password_incorrect", "Password is incorrect.")
    user_id = user.id
    db.execute(delete(User).where(User.id == user_id))
    db.commit()
    log.info("account deleted", extra={"user_id": str(user_id)})
    try:
        removed = storage.delete_prefix(user_prefix(user_id))
        log.info("account files removed", extra={"user_id": str(user_id), "files": removed})
    except Exception:  # noqa: BLE001 - the account is gone either way; flag for manual purge
        log.exception(
            "account files NOT removed; purge storage prefix by hand",
            extra={"user_id": str(user_id), "prefix": user_prefix(user_id)},
        )


# --- export --------------------------------------------------------------


def user_tables() -> list[tuple[Table, Any]]:
    """(table, where-clause builder) for every table holding a user's rows."""
    owned: dict[str, Table] = {}
    for table in Base.metadata.sorted_tables:
        if table.name not in _SKIP_TABLES and "user_id" in table.c:
            owned[table.name] = table

    result: list[tuple[Table, Any]] = [
        (t, lambda uid, t=t: t.c.user_id == uid) for t in owned.values()
    ]
    for table in Base.metadata.sorted_tables:
        if table.name in owned or table.name in _SKIP_TABLES:
            continue
        for fk in table.foreign_keys:
            parent = fk.column.table
            if parent.name in owned:
                result.append(
                    (
                        table,
                        lambda uid, col=fk.parent, parent=parent: col.in_(
                            select(parent.c.id).where(parent.c.user_id == uid)
                        ),
                    )
                )
                break
    return result


def _json_value(value: Any) -> Any:
    if isinstance(value, uuid.UUID | Decimal):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


def _rows(db: Session, table: Table, where: Any) -> list[dict[str, Any]]:
    cols = [c for c in table.c if c.name not in _NEVER_EXPORT]
    rows = db.execute(select(*cols).where(where)).mappings().all()
    return [{k: _json_value(v) for k, v in row.items()} for row in rows]


_README = """Your Get Ready With Mylo data
=============================

Exported {exported_at} (UTC) for {email}.

account.json   Your account and profile.
data/*.json    One file per kind of record (wardrobe items, photos, captures,
               processing jobs, and so on), exactly as stored.
files/         Your photos, the garment crops taken from them, and generated
               product images. A record's `object_key` "users/<id>/x" is the
               file at "files/x".

Not included: your password (only a one-way hash is stored, and it is never
exported), session tokens, and search vectors (numbers derived from your
garments, with no meaning on their own).
"""


def build_export(db: Session, storage: Storage, user: User) -> SpooledTemporaryFile:
    """A zip of everything stored about `user`. Spools to disk past 32 MB."""
    out = SpooledTemporaryFile(max_size=32 * 1024 * 1024)  # noqa: SIM115 - returned to caller
    prefix = user_prefix(user.id)
    missing: list[str] = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        account = {
            "id": str(user.id),
            "email": user.email,
            "status": user.status,
            "created_at": user.created_at.isoformat(),
        }
        zf.writestr("account.json", json.dumps(account, indent=2))
        for table, where in user_tables():
            rows = _rows(db, table, where(user.id))
            zf.writestr(f"data/{table.name}.json", json.dumps(rows, indent=2, default=str))
            key_col = _FILE_COLUMNS.get(table.name)
            for row in rows if key_col else []:
                key = row.get(key_col)
                if not key or not key.startswith(prefix):
                    continue
                try:
                    data = storage.get(key)
                except FileNotFoundError:
                    missing.append(key)
                    continue
                # Images are already compressed: store, don't deflate.
                zf.writestr(f"files/{key[len(prefix) :]}", data, zipfile.ZIP_STORED)
        readme = _README.format(
            exported_at=datetime.now(UTC).strftime("%Y-%m-%d %H:%M"), email=user.email
        )
        if missing:
            readme += f"\n{len(missing)} file(s) were listed but not found in storage.\n"
        zf.writestr("README.txt", readme)
    out.seek(0)
    return out


def iter_file(f: io.IOBase, chunk: int = 1024 * 1024):
    try:
        while data := f.read(chunk):
            yield data
    finally:
        f.close()
