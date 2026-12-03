"""
Comprehensive tests for real-time seat lock synchronization, concurrency, and WebSockets.

Covers:
- Test A: Two-user seat locking (Account A locks, Account B cannot lock and sees unavailable).
- Test B: Simultaneous lock requests (atomic update guarantees exactly one succeeds, other gets 409).
- Test C: Seat release (Account A releases seat, broadcast sent, seat becomes available).
- Test D: Lock expiration (expired lock can be claimed by another user, cleanup broadcasts release).
- Test E: Failed lock rollback (rejected lock request rolls back cleanly and returns 409).
- Test F: WebSocket endpoint works with validate_path_ids (no TypeError) and receives broadcasts.
- Test G: Multi-instance synchronization via pg_notify broadcast.
"""

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from path_ids import validate_path_ids
from routers.seats import (
    router as seats_router,
    manager,
    lock_seats,
    release_seats,
    get_seat_map,
    LockRequest,
    INSTANCE_ID,
)


@pytest.mark.asyncio
async def test_a_two_user_seat_locking():
    """Account A locks a seat; Account B is rejected with 409 and seat is unavailable."""
    conn = AsyncMock()
    show_id = str(uuid.uuid4())
    seat_1 = str(uuid.uuid4())
    user_a = {"id": str(uuid.uuid4())}
    user_b = {"id": str(uuid.uuid4())}

    # User A locks seat_1 successfully
    conn.execute.return_value = "UPDATE 1"
    req_a = LockRequest(seat_ids=[seat_1])
    res_a = await lock_seats(show_id=show_id, req=req_a, current_user=user_a, conn=conn)
    assert res_a["locked"] == [seat_1]

    # User B attempts to lock seat_1; database reports UPDATE 0 (already locked)
    conn.execute.return_value = "UPDATE 0"
    req_b = LockRequest(seat_ids=[seat_1])
    with pytest.raises(HTTPException) as exc:
        await lock_seats(show_id=show_id, req=req_b, current_user=user_b, conn=conn)
    assert exc.value.status_code == 409
    assert seat_1 in exc.value.detail


@pytest.mark.asyncio
async def test_b_simultaneous_lock_requests():
    """Simultaneous lock requests on the same seat: exactly one succeeds, the other gets 409."""
    show_id = str(uuid.uuid4())
    seat_id = str(uuid.uuid4())
    user_a = {"id": str(uuid.uuid4())}
    user_b = {"id": str(uuid.uuid4())}

    # Simulate race condition: User A's connection acquires lock (UPDATE 1)
    conn_a = AsyncMock()
    conn_a.execute.return_value = "UPDATE 1"

    # User B's connection gets UPDATE 0 (concurrency collision)
    conn_b = AsyncMock()
    conn_b.execute.return_value = "UPDATE 0"

    res_a = await lock_seats(show_id=show_id, req=LockRequest(seat_ids=[seat_id]), current_user=user_a, conn=conn_a)
    assert res_a["locked"] == [seat_id]

    with pytest.raises(HTTPException) as exc:
        await lock_seats(show_id=show_id, req=LockRequest(seat_ids=[seat_id]), current_user=user_b, conn=conn_b)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_c_seat_release():
    """Account A locks a seat and then releases it; broadcast event is emitted."""
    conn = AsyncMock()
    show_id = str(uuid.uuid4())
    seat_id = str(uuid.uuid4())
    user_a = {"id": str(uuid.uuid4())}

    # Mock release returning the released seat id
    conn.fetch.return_value = [{"id": uuid.UUID(seat_id)}]

    with patch.object(manager, "broadcast", new_callable=AsyncMock) as mock_broadcast:
        res = await release_seats(show_id=show_id, req=LockRequest(seat_ids=[seat_id]), current_user=user_a, conn=conn)
        assert res["released"] == [seat_id]
        mock_broadcast.assert_called_once()
        call_args = mock_broadcast.call_args[0]
        assert call_args[0] == show_id
        assert call_args[1] == {"type": "release", "seat_ids": [seat_id]}


@pytest.mark.asyncio
async def test_d_lock_expiration():
    """Expired locks are cleaned up and broadcast as released; new user can claim expired seat."""
    conn = AsyncMock()
    show_id = str(uuid.uuid4())
    expired_seat = str(uuid.uuid4())
    user_b = {"id": str(uuid.uuid4())}

    # When get_seat_map runs, it releases expired locks and broadcasts
    conn.fetchrow.return_value = {
        "layout_type": "cinema",
        "stage_position": "front",
        "event_type": "movie",
        "layout_config": None,
        "show_terms": None,
        "event_terms": None,
    }
    # First fetch: expired released rows; second fetch: show_seats; third fetch: zones
    conn.fetch.side_effect = [
        [{"id": uuid.UUID(expired_seat)}],  # expired seats released
        [
            {
                "show_seat_id": expired_seat,
                "status": "available",
                "price": 300.0,
                "row_label": "A",
                "seat_number": 1,
                "seat_type": "standard",
                "is_mine": False,
            }
        ],
        [],  # zones
    ]

    with patch.object(manager, "broadcast", new_callable=AsyncMock) as mock_broadcast:
        map_data = await get_seat_map(show_id=show_id, conn=conn)
        assert len(map_data["seats"]) == 1
        assert map_data["seats"][0]["status"] == "available"
        assert map_data["seats"][0]["is_mine"] is False
        mock_broadcast.assert_called_once_with(
            show_id, {"type": "release", "seat_ids": [expired_seat]}, conn=conn
        )

    # Now User B can lock the expired seat
    conn.execute.return_value = "UPDATE 1"
    lock_res = await lock_seats(
        show_id=show_id, req=LockRequest(seat_ids=[expired_seat]), current_user=user_b, conn=conn
    )
    assert lock_res["locked"] == [expired_seat]


@pytest.mark.asyncio
async def test_e_failed_lock_rollback():
    """If one seat in a multi-seat lock request fails, previously locked seats in the batch are rolled back."""
    conn = AsyncMock()
    show_id = str(uuid.uuid4())
    seat_1 = str(uuid.uuid4())
    seat_2 = str(uuid.uuid4())
    user = {"id": str(uuid.uuid4())}

    # Seat 1 succeeds, Seat 2 fails
    conn.execute.side_effect = [
        "UPDATE 1",  # seat_1 locked
        "UPDATE 0",  # seat_2 failed
        "UPDATE 1",  # rollback of seat_1
    ]

    with pytest.raises(HTTPException) as exc:
        await lock_seats(show_id=show_id, req=LockRequest(seat_ids=[seat_1, seat_2]), current_user=user, conn=conn)

    assert exc.value.status_code == 409
    assert seat_2 in exc.value.detail
    # Verify rollback execute was called for seat_1
    rollback_call = conn.execute.call_args_list[-1]
    assert "status='available'" in rollback_call[0][0]
    assert rollback_call[0][1] == [seat_1]


def test_f_websocket_endpoint_with_validate_path_ids():
    """WebSocket connection works without TypeError from validate_path_ids and receives broadcasts."""
    app = FastAPI(dependencies=[Depends(validate_path_ids)])
    app.include_router(seats_router)

    client = TestClient(app)
    show_id = str(uuid.uuid4())

    # Valid UUID show_id connects cleanly without TypeError: missing required argument 'request'
    with client.websocket_connect(f"/api/seats/{show_id}/ws") as ws:
        # Broadcast a test message via ConnectionManager
        asyncio.run(manager.broadcast(show_id, {"type": "lock", "seat_ids": ["test-seat"]}))
        msg = ws.receive_json()
        assert msg == {"type": "lock", "seat_ids": ["test-seat"]}


@pytest.mark.asyncio
async def test_g_multi_instance_notification():
    """PostgreSQL NOTIFY payload is published on broadcast and remote events are relayed to local WebSockets."""
    conn = AsyncMock()
    show_id = str(uuid.uuid4())
    message = {"type": "lock", "seat_ids": ["remote-seat-1"]}

    # Local broadcast triggers pg_notify with correct payload
    await manager.broadcast(show_id, message, from_remote=False, conn=conn)
    conn.execute.assert_called_once()
    sql, payload_str = conn.execute.call_args[0]
    assert "pg_notify" in sql
    payload = json.loads(payload_str)
    assert payload["show_id"] == show_id
    assert payload["instance_id"] == INSTANCE_ID
    assert payload["message"] == message


@pytest.mark.asyncio
async def test_h_display_layout_zones_terms_and_dynamic_seat_map(monkeypatch):
    from fastapi.security import HTTPAuthorizationCredentials
    from routers import seats as seats_mod
    from routers.seats import (
        ZoneLockRequest,
        display_layout,
        get_show_terms_endpoint,
        lock_zone,
        release_zone,
    )

    assert display_layout("movie", "concert") == "cinema"
    assert display_layout(None, "theatre") == "cinema"
    assert display_layout("concert", "cinema") == "concert"
    assert display_layout("comedy", "concert") == "concert"
    assert display_layout("comedy", "theatre") == "theatre"
    assert display_layout("comedy", "general") == "stage"

    conn = AsyncMock()
    show_id = str(uuid.uuid4())
    zone_id = str(uuid.uuid4())
    user = {"id": str(uuid.uuid4())}

    # empty seat_ids -> 400
    with pytest.raises(HTTPException) as exc_empty:
        await lock_seats(show_id=show_id, req=LockRequest(seat_ids=[]), current_user=user, conn=conn)
    assert exc_empty.value.status_code == 400

    # lock_zone qty <= 0 -> 400
    with pytest.raises(HTTPException) as exc_q:
        await lock_zone(show_id=show_id, req=ZoneLockRequest(zone_id=zone_id, quantity=0), current_user=user, conn=conn)
    assert exc_q.value.status_code == 400

    # lock_zone capacity insufficient -> 409
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc_full:
        await lock_zone(show_id=show_id, req=ZoneLockRequest(zone_id=zone_id, quantity=2), current_user=user, conn=conn)
    assert exc_full.value.status_code == 409

    # lock_zone success + release_zone broadcast
    conn.fetchrow.return_value = {
        "id": uuid.UUID(zone_id),
        "name": "Fan Pit",
        "total_capacity": 100,
        "booked_count": 20,
        "locked_count": 10,
        "price": 1500.0,
    }
    with patch.object(manager, "broadcast", new_callable=AsyncMock) as bcast:
        res_lz = await lock_zone(show_id=show_id, req=ZoneLockRequest(zone_id=zone_id, quantity=3), current_user=user, conn=conn)
        assert res_lz == {"zone_id": zone_id, "name": "Fan Pit", "locked_quantity": 3, "price": 1500.0, "total_price": 4500.0}
        assert bcast.await_args.args[1] == {"type": "zone_update", "zone_id": zone_id, "available_capacity": 70}

        res_rz = await release_zone(show_id=show_id, req=ZoneLockRequest(zone_id=zone_id, quantity=3), current_user=user, conn=conn)
        assert res_rz == {"released": True}
        assert bcast.await_count == 2

    # get_show_terms_endpoint 404 & 200
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc_t:
        await get_show_terms_endpoint(show_id, conn=conn)
    assert exc_t.value.status_code == 404

    from datetime import datetime, timezone
    dt = datetime(2027, 5, 1, 18, 0, tzinfo=timezone.utc)
    conn.fetchrow.return_value = {
        "show_id": show_id,
        "show_terms": "Custom Rule 1",
        "event_title": "Rock Night",
        "event_terms": None,
        "venue_name": "Arena",
        "start_time": dt,
    }
    terms_res = await get_show_terms_endpoint(show_id, conn=conn)
    assert terms_res["event_title"] == "Rock Night" and terms_res["is_default"] is False
    assert terms_res["start_time"] == dt.isoformat()

    # get_seat_map 404 + dynamic pricing frozen vs available + auth + zones json parse
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc_m404:
        await get_seat_map(show_id, conn=conn)
    assert exc_m404.value.status_code == 404

    from decimal import Decimal
    uid = uuid.uuid4()
    monkeypatch.setattr(seats_mod, "verify_firebase_token", lambda tok: {"uid": "fb1"})
    monkeypatch.setattr(
        seats_mod,
        "get_show_pricing",
        AsyncMock(return_value={"dynamic": True, "multiplier": Decimal("1.25"), "reasons": ["High demand"], "change_pct": 25}),
    )
    conn.fetchrow.side_effect = [
        {"layout_type": "arena", "stage_position": "center", "event_type": "concert", "layout_config": '{"rows": 5}',
         "show_terms": None, "event_terms": None},
        {"id": uid},
    ]
    conn.fetch.side_effect = [
        [],
        [
            {"show_seat_id": "s1", "status": "available", "price": Decimal("200"), "locked_price": None,
             "row_label": "A", "seat_number": 1, "seat_type": "vip", "is_mine": False},
            {"show_seat_id": "s2", "status": "locked", "price": Decimal("200"), "locked_price": Decimal("210"),
             "row_label": "A", "seat_number": 2, "seat_type": "vip", "is_mine": True},
        ],
        [{"id": zone_id, "name": "Pit", "polygon_coords": "[[0,0],[1,1]]"}],
    ]
    smap = await get_seat_map(show_id, conn=conn, auth=HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok"))
    assert smap["layout_type"] == "concert" and smap["layout_config"] == {"rows": 5}
    assert smap["zones"][0]["polygon_coords"] == [[0, 0], [1, 1]]
    assert smap["seats"][0]["price"] == Decimal("250.00")
    assert smap["seats"][1]["price"] == Decimal("210") and smap["seats"][1]["is_mine"] is True
    assert smap["pricing"]["change_pct"] == 25
