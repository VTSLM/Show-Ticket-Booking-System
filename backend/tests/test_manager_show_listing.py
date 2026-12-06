"""
F02 - Manager Show Listing / Scheduling

Additional unit tests for branches not covered by the existing manager tests:
- retrieving an owned show
- returning manager show-list rows
- creating a show on a normal seat-based screen and populating show_seats

Existing tests already cover:
- manager/admin authorization
- ownership isolation
- foreign-event scheduling rejection
- verified organizer/venue guards
- deletion
- no-seat/no-zone rejection
- zone-based shows
- admin verification bypass
"""

import uuid
from unittest.mock import AsyncMock

import pytest

from routers import manager as m
from services import show_schedule


def _user(*roles):
    return {"id": str(uuid.uuid4()), "roles": list(roles)}


def _id():
    return str(uuid.uuid4())


@pytest.mark.asyncio
async def test_manager_can_get_own_show():
    """An owner should be able to retrieve the complete show record."""
    conn = AsyncMock()
    show_id = _id()

    conn.fetchval.return_value = 1
    conn.fetchrow.return_value = {
        "id": show_id,
        "event_id": _id(),
        "screen_id": _id(),
        "event_title": "Dune: Part Two",
        "venue_name": "Ravi Hall",
        "screen_name": "Screen 1",
        "start_time": "2026-12-10T18:00:00+05:30",
        "end_time": "2026-12-10T21:00:00+05:30",
        "base_price": 250,
        "status": "scheduled",
    }

    result = await m.get_show(
        show_id=show_id,
        user=_user("manager"),
        conn=conn,
    )

    assert result["id"] == show_id
    assert result["event_title"] == "Dune: Part Two"
    assert result["venue_name"] == "Ravi Hall"
    conn.fetchval.assert_awaited_once()
    conn.fetchrow.assert_awaited_once()


@pytest.mark.asyncio
async def test_manager_show_list_returns_database_rows():
    """The manager dashboard should receive the shows returned by the DB."""
    conn = AsyncMock()
    rows = [
        {
            "id": _id(),
            "event_title": "Dune: Part Two",
            "venue_name": "Ravi Hall",
            "screen_name": "Screen 1",
            "base_price": 250,
            "status": "scheduled",
        },
        {
            "id": _id(),
            "event_title": "Coldplay Live",
            "venue_name": "Arena",
            "screen_name": "Main Stage",
            "base_price": 3000,
            "status": "scheduled",
        },
    ]
    conn.fetch.return_value = rows

    result = await m.list_shows(
        user=_user("manager"),
        conn=conn,
    )

    assert len(result) == 2
    assert result[0]["event_title"] == "Dune: Part Two"
    assert result[1]["event_title"] == "Coldplay Live"
    assert result[0]["base_price"] == 250
    assert result[1]["base_price"] == 3000
    conn.fetch.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_show_with_normal_seats_populates_show_seats(monkeypatch):
    """
    A normal seat-based screen should create the show and then populate
    show_seats from the screen's configured seats.

    This complements the existing tests for:
    - zero seats + no zones -> rejected
    - zero seats + zones -> allowed
    """
    conn = AsyncMock()
    # the overlap check (#278) has its own tests in test_show_schedule.py
    monkeypatch.setattr(show_schedule, "assert_slot_free", AsyncMock())

    show_id = _id()
    event_id = _id()
    screen_id = _id()

    manager_user = _user("manager")

    # Screen has configured seats.
    conn.fetchval.return_value = 12

    # First fetchrow = verification/ownership guard.
    # Second fetchrow = INSERT INTO shows ... RETURNING *
    conn.fetchrow.side_effect = [
        {
            "event_title": "Dune: Part Two",
            "organizer_id": _id(),
            "org_user_id": manager_user["id"],
            "org_name": "Verified Events LLP",
            "org_status": "APPROVED",
            "venue_name": "Ravi Hall",
            "venue_status": "approved",
        },
        {
            "id": show_id,
            "event_id": event_id,
            "screen_id": screen_id,
            "base_price": 250,
            "status": "scheduled",
        },
    ]

    body = m.ShowCreate(
        event_id=event_id,
        screen_id=screen_id,
        start_time="2026-12-10T18:00:00+05:30",
        end_time="2026-12-10T21:00:00+05:30",
        base_price=250,
    )

    result = await m.create_show(
        body=body,
        user=manager_user,
        conn=conn,
    )

    assert result["id"] == show_id

    # The show itself is inserted.
    assert any("INSERT INTO shows" in call.args[0] for call in conn.fetchrow.await_args_list)

    # The normal seat path must populate show_seats.
    assert any("INSERT INTO show_seats" in call.args[0] for call in conn.execute.await_args_list)
