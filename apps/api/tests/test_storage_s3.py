"""S3Storage against a mocked S3 (moto); same contract as LocalFileStorage."""

from __future__ import annotations

import boto3
import pytest
from moto import mock_aws

from mylo_api.media.storage import S3Storage

BUCKET = "mylo-test-private"


@pytest.fixture
def s3():
    with mock_aws():
        client = boto3.client("s3", region_name="eu-west-2")
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "eu-west-2"}
        )
        yield client


def test_round_trip_and_encryption(s3) -> None:
    store = S3Storage(BUCKET, client=s3)
    store.put("users/u1/uploads/a.jpg", b"jpeg-bytes")
    assert store.get("users/u1/uploads/a.jpg") == b"jpeg-bytes"
    head = s3.head_object(Bucket=BUCKET, Key="users/u1/uploads/a.jpg")
    assert head["ServerSideEncryption"] == "AES256"
    assert head["ContentType"] == "image/jpeg"


def test_missing_object_is_file_not_found(s3) -> None:
    store = S3Storage(BUCKET, client=s3)
    with pytest.raises(FileNotFoundError):
        store.get("users/u1/uploads/missing.jpg")


def test_delete_is_idempotent(s3) -> None:
    store = S3Storage(BUCKET, client=s3)
    store.put("users/u1/generated/j.png", b"png")
    store.delete("users/u1/generated/j.png")
    store.delete("users/u1/generated/j.png")  # deleting twice is fine
    with pytest.raises(FileNotFoundError):
        store.get("users/u1/generated/j.png")


@pytest.mark.parametrize("key", ["../x.jpg", "/abs.jpg", "users/../x", "Users/x.jpg"])
def test_unsafe_keys_rejected(s3, key) -> None:
    with pytest.raises(ValueError):
        S3Storage(BUCKET, client=s3).put(key, b"x")


def test_objects_are_not_public(s3) -> None:
    store = S3Storage(BUCKET, client=s3)
    store.put("users/u1/uploads/a.jpg", b"x")
    grants = s3.get_object_acl(Bucket=BUCKET, Key="users/u1/uploads/a.jpg")["Grants"]
    assert not any("AllUsers" in g["Grantee"].get("URI", "") for g in grants)


def test_whole_photo_pipeline_runs_on_s3(api, s3, test_db_engine) -> None:
    """Upload -> analysis -> confirm -> reconstruction -> images, all on S3."""
    from sqlalchemy.orm import Session

    from api_helpers import API
    from capture_helpers import (
        FakeAnalyzer,
        FakeGenerator,
        FakeImageEmbedder,
        FakeTextEmbedder,
        make_photo,
    )
    from mylo_api.intelligence.providers import Providers
    from mylo_api.main import app
    from mylo_api.media.storage import get_storage
    from mylo_api.worker import run_once

    store = S3Storage(BUCKET, client=s3)
    app.dependency_overrides[get_storage] = lambda: store
    providers = Providers(FakeAnalyzer(), FakeGenerator(), FakeTextEmbedder(), FakeImageEmbedder())

    def drain():
        for _ in range(10):
            with Session(bind=test_db_engine, expire_on_commit=False) as db:
                if not run_once(db, providers, store, "s3-test"):
                    return

    try:
        me = api.sign_up_and_in()
        me.client.patch(f"{API}/me/profile", json={"settings": {"ai_processing_consent": True}})
        up = me.client.post(
            f"{API}/uploads", files={"file": ("a.jpg", make_photo(21), "image/jpeg")}
        ).json()
        drain()
        tie = next(
            c for c in me.client.get(f"{API}/captures").json() if c["garment"]["category"] == "Ties"
        )
        item = me.client.post(f"{API}/captures/{tie['id']}/confirm", json={}).json()
        drain()
        base = f"{API}/wardrobe/items/{item['id']}/image"
        assert me.client.get(base).status_code == 200
        assert me.client.get(base, params={"variant": "generated"}).status_code == 200
        keys = {o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET)["Contents"]}
        assert f"users/{me.user_id}/uploads/{up['upload_id']}.jpg" in keys
        assert any("/generated/" in k for k in keys) and any("/crops/" in k for k in keys)

        assert me.client.delete(f"{API}/wardrobe/items/{item['id']}").status_code == 204
        keys_after = {o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])}
        assert not any("/generated/" in k for k in keys_after)  # item's files removed
    finally:
        app.dependency_overrides.pop(get_storage, None)


def test_delete_prefix_removes_only_that_users_objects(s3) -> None:
    store = S3Storage(BUCKET, client=s3)
    for i in range(1005):  # more than one list page (1000 keys)
        store.put(f"users/u1/crops/{i}.jpg", b"x")
    store.put("users/u10/uploads/keep.jpg", b"other user, same prefix start")
    assert store.delete_prefix("users/u1/") == 1005
    assert s3.list_objects_v2(Bucket=BUCKET, Prefix="users/u1/").get("KeyCount") == 0
    assert store.get("users/u10/uploads/keep.jpg")
    with pytest.raises(ValueError):
        store.delete_prefix("users/u1")  # a prefix must end with "/"
