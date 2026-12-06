from datetime import date, timedelta
from io import BytesIO
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException, UploadFile
from pydantic import ValidationError

from routers import profile as p


def conn_with_profile(row):
    conn = AsyncMock()
    conn.fetchrow.return_value = row
    conn.execute.return_value = "UPDATE 1"
    return conn


def user():
    return {"id": "user-1", "name": "Old Name", "email": "u@example.com", "avatar_url": "old.jpg"}


def test_profile_validators_accept_and_normalize_values():
    assert p.ProfileUpdate(name="  Vatsal   Mori  ").name == "Vatsal Mori"
    assert p.ProfileUpdate(phone="+91 98765-43210").phone == "9876543210"
    assert p.ProfileUpdate(phone="").phone is None
    assert p.ProfileUpdate(bio="  hello world  ").bio == "hello world"


@pytest.mark.parametrize("value", ["A", "123", "John@", "John_"])
def test_profile_name_validator_rejects_invalid_names(value):
    with pytest.raises(ValidationError):
        p.ProfileUpdate(name=value)


def test_profile_phone_validator_rejects_invalid_numbers():
    for value in ["1234567890", "987654321", "98765543210", "5123456789"]:
        with pytest.raises(ValidationError):
            p.ProfileUpdate(phone=value)


def test_profile_birthdate_validator_rejects_future_and_too_old():
    with pytest.raises(ValidationError):
        p.ProfileUpdate(birthdate=date.today() + timedelta(days=1))
    with pytest.raises(ValidationError):
        p.ProfileUpdate(birthdate=date(date.today().year - 121, 1, 1))


def test_profile_bio_validator_rejects_long_text_and_empty_becomes_none():
    with pytest.raises(ValidationError):
        p.ProfileUpdate(bio="x" * 301)
    assert p.ProfileUpdate(bio="   ").bio is None


@pytest.mark.asyncio
async def test_get_my_profile_returns_profile_and_normalizes_roles():
    row = {
        "id": "user-1",
        "name": "Vatsal",
        "email": "u@example.com",
        "phone": None,
        "birthdate": None,
        "bio": None,
        "avatar_url": None,
        "status": "active",
        "created_at": "now",
        "roles": ("customer", "manager"),
    }
    conn = conn_with_profile(row)

    result = await p.get_my_profile(current_user={"id": "user-1"}, conn=conn)

    assert result["roles"] == ["customer", "manager"]
    conn.fetchrow.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_my_profile_returns_404_when_profile_missing():
    conn = conn_with_profile(None)
    with pytest.raises(HTTPException) as exc:
        await p.get_my_profile(current_user={"id": "user-1"}, conn=conn)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_update_my_profile_rejects_empty_update():
    body = p.ProfileUpdate()
    with pytest.raises(HTTPException) as exc:
        await p.update_my_profile(body=body, current_user={"id": "user-1"}, conn=AsyncMock())
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_update_my_profile_updates_only_sent_fields():
    row = {
        "id": "user-1",
        "name": "New Name",
        "email": "u@example.com",
        "phone": "9876543210",
        "birthdate": None,
        "bio": "Bio",
        "avatar_url": None,
        "status": "active",
        "created_at": "now",
        "roles": None,
    }

    conn = conn_with_profile(row)

    await p.update_my_profile(
        body=p.ProfileUpdate(
            name="New Name",
            phone="9876543210",
        ),
        current_user={"id": "user-1"},
        conn=conn,
    )

    query, *args = conn.execute.await_args.args

    # Both requested fields must be included in the UPDATE.
    assert "name = $" in query
    assert "phone = $" in query

    # Fields that were not supplied must not be updated.
    assert "email =" not in query
    assert "birthdate =" not in query
    assert "bio =" not in query
    assert "avatar_url =" not in query

    # User ID is the first query parameter.
    assert args[0] == "user-1"

    # The supplied values must be passed to the query.
    assert "New Name" in args
    assert "9876543210" in args


@pytest.mark.asyncio
async def test_upload_my_photo_processes_upload_updates_url_and_deletes_old(monkeypatch):
    conn = conn_with_profile(
        {
            "id": "user-1",
            "name": "Vatsal",
            "email": "u@example.com",
            "phone": None,
            "birthdate": None,
            "bio": None,
            "avatar_url": "new.jpg",
            "status": "active",
            "created_at": "now",
            "roles": None,
        }
    )

    def process(data):
        return b"jpeg-bytes"

    upload = AsyncMock(return_value="new.jpg")
    delete = AsyncMock()
    monkeypatch.setattr(p, "process_image", process)
    monkeypatch.setattr(p, "upload_avatar", upload)
    monkeypatch.setattr(p, "delete_avatar", delete)

    file = UploadFile(filename="photo.png", file=BytesIO(b"png"))
    result = await p.upload_my_photo(file=file, current_user=user(), conn=conn)

    assert result["avatar_url"] == "new.jpg"
    upload.assert_awaited_once_with("user-1", b"jpeg-bytes")
    delete.assert_awaited_once_with("old.jpg")


@pytest.mark.asyncio
async def test_upload_my_photo_maps_avatar_error_to_400(monkeypatch):
    conn = AsyncMock()
    monkeypatch.setattr(p, "process_image", lambda _: (_ for _ in ()).throw(p.AvatarError("bad image")))
    file = UploadFile(filename="photo.png", file=BytesIO(b"bad"))

    with pytest.raises(HTTPException) as exc:
        await p.upload_my_photo(file=file, current_user=user(), conn=conn)
    assert exc.value.status_code == 400
    assert exc.value.detail == "bad image"


@pytest.mark.asyncio
async def test_remove_my_photo_clears_url_and_deletes_old(monkeypatch):
    conn = conn_with_profile(
        {
            "id": "user-1",
            "name": "Vatsal",
            "email": "u@example.com",
            "phone": None,
            "birthdate": None,
            "bio": None,
            "avatar_url": None,
            "status": "active",
            "created_at": "now",
            "roles": None,
        }
    )
    delete = AsyncMock()
    monkeypatch.setattr(p, "delete_avatar", delete)

    result = await p.remove_my_photo(current_user=user(), conn=conn)

    assert result["avatar_url"] is None
    delete.assert_awaited_once_with("old.jpg")
