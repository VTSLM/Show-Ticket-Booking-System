"""#265: shows on the same screen may not overlap and need a 15-minute cleaning gap."""
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from routers import manager as m
from services import show_schedule as ss

T0 = datetime(2030, 1, 10, 14, 0, tzinfo=timezone.utc)
CLASH = {"id": uuid.uuid4(), "title": "Dune: Part Two", "start_time": T0, "end_time": T0 + timedelta(hours=3)}


def _conn(clash=None, current=None, owned=1):
    conn = AsyncMock()
    conn.fetchrow.side_effect = lambda sql, *a: (
        current if sql.lstrip().startswith("SELECT screen_id") else clash
    )
    conn.fetchval.return_value = owned
    return conn


@pytest.mark.asyncio
async def test_clash_query_uses_the_cleaning_gap_and_skips_cancelled_shows():
    conn = AsyncMock()
    conn.fetchrow.return_value = None
    await ss.find_clash(conn, "screen", T0, T0 + timedelta(hours=2), "show-1")
    sql, *args = conn.fetchrow.call_args.args
    assert "status <> 'cancelled'" in sql
    assert "make_interval(mins => $5)" in sql
    assert args == ["screen", T0, T0 + timedelta(hours=2), "show-1", 15]


@pytest.mark.asyncio
async def test_overlapping_show_is_refused_with_a_clear_message():
    with pytest.raises(HTTPException) as e:
        await ss.assert_slot_free(_conn(clash=CLASH), "screen", T0 + timedelta(hours=1), T0 + timedelta(hours=4))
    assert e.value.status_code == 409
    assert "Dune: Part Two" in e.value.detail and "15 minutes" in e.value.detail
    assert "7:30 PM" in e.value.detail  # shown in IST


@pytest.mark.asyncio
async def test_free_slot_passes():
    await ss.assert_slot_free(_conn(clash=None), "screen", T0, T0 + timedelta(hours=2))


@pytest.mark.asyncio
async def test_end_before_start_is_refused():
    with pytest.raises(HTTPException) as e:
        await ss.assert_slot_free(_conn(), "screen", T0, T0 - timedelta(minutes=1))
    assert e.value.status_code == 400


def test_parse_time_accepts_z_and_offsets():
    assert ss.parse_time("2030-01-10T14:00:00Z") == T0
    assert ss.parse_time("2030-01-10T19:30:00+05:30") == T0
    with pytest.raises(HTTPException):
        ss.parse_time("not a date")


@pytest.mark.asyncio
async def test_moving_a_show_onto_another_is_refused():
    current = {"screen_id": uuid.uuid4(), "start_time": T0 + timedelta(hours=5),
               "end_time": T0 + timedelta(hours=7), "status": "scheduled"}
    conn = _conn(clash=CLASH, current=current)
    with pytest.raises(HTTPException) as e:
        await m.update_show(show_id=str(uuid.uuid4()), body={"start_time": "2030-01-10T15:00:00Z"},
                            user={"id": "u", "roles": ["admin"]}, conn=conn)
    assert e.value.status_code == 409


@pytest.mark.asyncio
async def test_price_change_does_not_run_the_overlap_check():
    conn = _conn(clash=CLASH)
    conn.fetchrow.side_effect = None
    conn.fetchrow.return_value = {"id": "x", "base_price": 300}
    await m.update_show(show_id=str(uuid.uuid4()), body={"base_price": 300},
                        user={"id": "u", "roles": ["admin"]}, conn=conn)
    assert "make_interval" not in conn.fetchrow.call_args.args[0]


@pytest.mark.asyncio
async def test_cancelling_a_show_never_clashes():
    current = {"screen_id": uuid.uuid4(), "start_time": T0, "end_time": T0 + timedelta(hours=2), "status": "scheduled"}
    conn = _conn(clash=CLASH, current=current)
    conn.fetchrow.side_effect = lambda sql, *a: current if sql.lstrip().startswith("SELECT screen_id") else (
        CLASH if "make_interval" in sql else {"id": "x", "status": "cancelled"})
    await m.update_show(show_id=str(uuid.uuid4()), body={"status": "cancelled"},
                        user={"id": "u", "roles": ["admin"]}, conn=conn)
    assert not any("make_interval" in c.args[0] for c in conn.fetchrow.call_args_list)
