import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from routers import manager
from routers.manager import EventCreate

ADMIN = {"id": str(uuid.uuid4()), "roles": ["admin"]}
EVENT_ID = str(uuid.uuid4())


@pytest.mark.asyncio
async def test_create_event_saves_trailer_url():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"id": EVENT_ID})
    conn.fetch = AsyncMock(return_value=[])

    trailer_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    await manager.create_event(
        EventCreate(title="Trailer Test Event", trailer_url=trailer_url),
        user=ADMIN,
        conn=conn,
    )

    insert = next(
        call for call in conn.fetchrow.await_args_list
        if "INSERT INTO events" in call.args[0]
    )
    assert "trailer_url" in insert.args[0]
    assert insert.args[9] == trailer_url


@pytest.mark.asyncio
async def test_update_event_saves_trailer_url(monkeypatch):
    monkeypatch.setattr(manager, "_assert_owns_event", AsyncMock())
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"id": EVENT_ID})

    trailer_url = "https://youtu.be/dQw4w9WgXcQ"
    await manager.update_event(
        EVENT_ID,
        {"trailer_url": trailer_url},
        user=ADMIN,
        conn=conn,
    )

    update = next(
        call for call in conn.fetchrow.await_args_list
        if call.args[0].startswith("UPDATE events")
    )
    assert "trailer_url" in update.args[0]
    assert update.args[2] == trailer_url