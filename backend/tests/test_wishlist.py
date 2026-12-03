import uuid
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from routers.wishlist import (
    add_to_wishlist,
    my_wishlist,
    my_wishlist_ids,
    remove_from_wishlist,
)


@pytest.mark.asyncio
async def test_my_wishlist_maps_ids_counts_and_bookability():
    conn = AsyncMock()
    event_id = uuid.uuid4()
    conn.fetch.return_value = [
        {"event_id": event_id, "title": "Movie", "event_status": "published",
         "shows_count": 2, "added_at": "t", "next_show_time": "soon",
         "venue_name": "Hall", "city": "Ahmedabad", "latitude": 23.0, "longitude": 72.0},
        {"event_id": uuid.uuid4(), "title": "Draft", "event_status": "draft",
         "shows_count": 0, "added_at": "t", "next_show_time": None,
         "venue_name": None, "city": None, "latitude": None, "longitude": None},
    ]

    result = await my_wishlist(current_user={"id": "u1"}, conn=conn)

    assert result[0]["event_id"] == str(event_id)
    assert result[0]["shows_count"] == 2
    assert result[0]["is_bookable"] is True
    assert result[1]["is_bookable"] is False


@pytest.mark.asyncio
async def test_my_wishlist_ids_returns_string_ids():
    conn = AsyncMock()
    ids = [uuid.uuid4(), uuid.uuid4()]
    conn.fetch.return_value = [{"event_id": x} for x in ids]

    result = await my_wishlist_ids(current_user={"id": "u"}, conn=conn)

    assert result == {"event_ids": [str(x) for x in ids]}


@pytest.mark.asyncio
async def test_add_to_wishlist_rejects_unpublished_event():
    conn = AsyncMock()
    conn.fetchval.return_value = None

    with pytest.raises(HTTPException) as exc:
        await add_to_wishlist(uuid.uuid4(), current_user={"id": "u"}, conn=conn)

    assert exc.value.status_code == 404
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_to_wishlist_inserts_published_event():
    conn = AsyncMock()
    conn.fetchval.return_value = 1

    result = await add_to_wishlist(
        uuid.uuid4(), current_user={"id": "u"}, conn=conn
    )

    assert result == {"wishlisted": True}
    conn.execute.assert_awaited_once()
    assert "ON CONFLICT" in conn.execute.await_args.args[0]


@pytest.mark.asyncio
async def test_remove_from_wishlist_deletes_only_current_users_entry():
    conn = AsyncMock()
    event_id = uuid.uuid4()

    result = await remove_from_wishlist(
        event_id, current_user={"id": "u"}, conn=conn
    )

    assert result == {"wishlisted": False}
    args = conn.execute.await_args.args
    assert args[-2:] == ("u", event_id)
