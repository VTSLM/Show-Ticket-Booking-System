"""Mocked unit tests for backend/routers/wishlist.py and backend/routers/profile.py."""

import io
import uuid
from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from PIL import Image
from pydantic import ValidationError

from routers import profile, wishlist

USER = {"id": str(uuid.uuid4()), "email": "user@example.com", "avatar_url": "https://old/avatar.jpg"}
EVENT_ID = uuid.uuid4()


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), color=(255, 0, 0)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_wishlist_crud_routes():
    conn = AsyncMock()
    conn.fetch.return_value = [
        {
            "event_id": EVENT_ID,
            "title": "Coldplay Live",
            "event_type": "concert",
            "language": "English",
            "genre": "Pop",
            "duration_minutes": 150,
            "poster_url": None,
            "event_status": "published",
            "added_at": None,
            "next_show_time": None,
            "shows_count": 2,
            "venue_name": "NMS",
            "city": "Ahmedabad",
            "latitude": 23.0,
            "longitude": 72.5,
        },
        {
            "event_id": uuid.uuid4(),
            "title": "Draft Show",
            "event_type": "movie",
            "language": "Hindi",
            "genre": "Drama",
            "duration_minutes": 120,
            "poster_url": None,
            "event_status": "draft",
            "added_at": None,
            "next_show_time": None,
            "shows_count": 0,
            "venue_name": None,
            "city": None,
            "latitude": None,
            "longitude": None,
        },
    ]

    items = await wishlist.my_wishlist(USER, conn)
    assert len(items) == 2
    assert items[0]["event_id"] == str(EVENT_ID)
    assert items[0]["is_bookable"] is True
    assert items[1]["is_bookable"] is False

    conn.fetch.return_value = [{"event_id": EVENT_ID}]
    ids_res = await wishlist.my_wishlist_ids(USER, conn)
    assert ids_res == {"event_ids": [str(EVENT_ID)]}

    conn.fetchval.return_value = None
    with pytest.raises(HTTPException) as err:
        await wishlist.add_to_wishlist(EVENT_ID, USER, conn)
    assert err.value.status_code == 404

    conn.fetchval.return_value = 1
    assert await wishlist.add_to_wishlist(EVENT_ID, USER, conn) == {"wishlisted": True}
    assert await wishlist.remove_from_wishlist(EVENT_ID, USER, conn) == {"wishlisted": False}


def test_profile_update_validation_rules():
    ok = profile.ProfileUpdate(
        name="  Rishi   Joshi  ",
        phone="+91 98765-43210",
        birthdate=date(2002, 5, 1),
        bio="  Movie buff  ",
    )
    assert ok.name == "Rishi Joshi"
    assert ok.phone == "9876543210"
    assert ok.bio == "Movie buff"

    cleared = profile.ProfileUpdate(phone="  ", bio="   ")
    assert cleared.phone is None
    assert cleared.bio is None

    with pytest.raises(ValidationError):
        profile.ProfileUpdate(name=None)
    with pytest.raises(ValidationError):
        profile.ProfileUpdate(name="A")
    with pytest.raises(ValidationError):
        profile.ProfileUpdate(name="123Bad!")
    with pytest.raises(ValidationError):
        profile.ProfileUpdate(phone="1234567890")  # must start 6-9
    with pytest.raises(ValidationError):
        profile.ProfileUpdate(birthdate=None)
    with pytest.raises(ValidationError):
        profile.ProfileUpdate(birthdate=date.today() + timedelta(days=1))
    with pytest.raises(ValidationError):
        profile.ProfileUpdate(birthdate=date(date.today().year - 121, 1, 1))
    with pytest.raises(ValidationError):
        profile.ProfileUpdate(bio="x" * (profile.BIO_MAX + 1))


@pytest.mark.asyncio
async def test_profile_routes_load_patch_photo(monkeypatch):
    conn = AsyncMock()
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as err:
        await profile.get_my_profile(USER, conn)
    assert err.value.status_code == 404

    row = {
        "id": USER["id"],
        "name": "Rishi",
        "email": USER["email"],
        "phone": "9876543210",
        "birthdate": None,
        "bio": None,
        "avatar_url": None,
        "status": "active",
        "created_at": None,
        "roles": ["customer"],
    }
    conn.fetchrow.return_value = row
    loaded = await profile.get_my_profile(USER, conn)
    assert loaded["roles"] == ["customer"]

    # Empty patch rejected
    with pytest.raises(HTTPException) as err:
        await profile.update_my_profile(profile.ProfileUpdate(), USER, conn)
    assert err.value.status_code == 400

    # Valid patch updates only sent fields
    updated = await profile.update_my_profile(profile.ProfileUpdate(bio="Hello"), USER, conn)
    assert updated["name"] == "Rishi"
    assert "UPDATE users SET bio = $2" in conn.execute.await_args.args[0]

    # Photo upload & delete
    fake_file = MagicMock()
    fake_file.read = AsyncMock(return_value=_png_bytes())
    monkeypatch.setattr(profile, "upload_avatar", AsyncMock(return_value="https://new/avatar.jpg"))
    del_mock = AsyncMock()
    monkeypatch.setattr(profile, "delete_avatar", del_mock)
    await profile.upload_my_photo(fake_file, USER, conn)
    del_mock.assert_awaited_once_with("https://old/avatar.jpg")

    bad_file = MagicMock()
    bad_file.read = AsyncMock(return_value=b"not-an-image")
    with pytest.raises(HTTPException) as err:
        await profile.upload_my_photo(bad_file, USER, conn)
    assert err.value.status_code == 400

    await profile.remove_my_photo(USER, conn)
    assert del_mock.await_count == 2
