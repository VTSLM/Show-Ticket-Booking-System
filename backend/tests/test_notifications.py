import json
from unittest.mock import AsyncMock

import pytest

from routers.notifications import (
    get_my_notifications,
    mark_all_notifications_as_read,
    mark_notification_as_read,
)


@pytest.mark.asyncio
async def test_get_my_notifications_decodes_json_payload_and_handles_invalid_json():
    conn = AsyncMock()
    conn.fetch.return_value = [
        {"id": "1", "event_name": "booking", "payload": '{"booking_id":"b1"}',
         "read_at": None, "created_at": "t1"},
        {"id": "2", "event_name": "other", "payload": "{not-json",
         "read_at": None, "created_at": "t2"},
        {"id": "3", "event_name": "empty", "payload": {"x": 1},
         "read_at": "t3", "created_at": "t3"},
    ]
    conn.fetchval.return_value = 2

    result = await get_my_notifications(
        limit=10, current_user={"id": "user-1"}, conn=conn
    )

    assert result["unread_count"] == 2
    assert result["notifications"][0]["payload"] == {"booking_id": "b1"}
    assert result["notifications"][1]["payload"] == {}
    assert result["notifications"][2]["payload"] == {"x": 1}
    conn.fetch.assert_awaited_once()
    assert conn.fetch.await_args.args[1:] == ("user-1", 10)


@pytest.mark.asyncio
async def test_get_my_notifications_defaults_unread_count_to_zero():
    conn = AsyncMock()
    conn.fetch.return_value = []
    conn.fetchval.return_value = None

    result = await get_my_notifications(current_user={"id": "u"}, conn=conn)

    assert result == {"notifications": [], "unread_count": 0}


@pytest.mark.asyncio
async def test_mark_notification_as_read_scopes_to_current_user():
    conn = AsyncMock()
    result = await mark_notification_as_read(
        notification_id="n1", current_user={"id": "u1"}, conn=conn
    )
    assert result == {"status": "success"}
    args = conn.execute.await_args.args
    assert args[-2:] == ("n1", "u1")


@pytest.mark.asyncio
async def test_mark_all_notifications_as_read_scopes_to_current_user():
    conn = AsyncMock()
    result = await mark_all_notifications_as_read(
        current_user={"id": "u1"}, conn=conn
    )
    assert result == {"status": "success"}
    assert conn.execute.await_args.args[-1] == "u1"
