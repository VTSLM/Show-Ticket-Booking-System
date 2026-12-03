"""
Tests for issue #109: creating a venue failed for everyone, and admins were
treated as managers.

get_current_user returns roles as a list ({"roles": ["admin"]}), never a
single "role" key, so these tests build users the same way.
"""

import uuid
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from routers.manager import (
    EventCreate,
    ShowCreate,
    VenueCreate,
    _is_admin,
    create_event,
    create_show,
    create_venue,
)


def _conn():
    conn = AsyncMock()

    @asynccontextmanager
    async def _tx():
        yield

    conn.transaction = MagicMock(side_effect=_tx)
    # The screen-clash lookup (#265) finds no other show; every other query
    # gets whatever the test set as fetchrow.return_value.
    conn.fetchrow.side_effect = lambda sql, *a: (
        None if "make_interval" in sql else conn.fetchrow.return_value
    )
    return conn


def _user(*roles):
    return {"id": str(uuid.uuid4()), "roles": list(roles)}


def test_is_admin_reads_roles_list():
    assert _is_admin({"roles": ["admin"]})
    assert _is_admin({"roles": ["manager", "admin"]})
    assert not _is_admin({"roles": ["manager"]})
    assert not _is_admin({"roles": None})
    assert not _is_admin({"role": "admin"})  # the old, never-set key


@pytest.mark.asyncio
async def test_manager_creates_unverified_venue_with_draft_case():
    conn = _conn()
    venue_id = str(uuid.uuid4())
    conn.fetchrow.return_value = {"id": venue_id, "verification_status": "unverified"}
    manager = _user("manager")

    res = await create_venue(body=VenueCreate(name="Ravi Hall", city="Ahmedabad"), user=manager, conn=conn)

    assert res["id"] == venue_id
    assert conn.fetchrow.await_args.args[-1] == "unverified"

    # A verification case is opened, and it relies on the column default
    # ('draft'). The old code sent 'DRAFT', which the check constraint rejects.
    conn.execute.assert_awaited_once()
    sql, *params = conn.execute.await_args.args
    assert "venue_verification_cases" in sql
    assert "DRAFT" not in sql
    assert params == [venue_id, manager["id"]]


@pytest.mark.asyncio
async def test_admin_creates_unverified_venue_with_draft_case():
    conn = _conn()
    venue_id = str(uuid.uuid4())
    conn.fetchrow.return_value = {"id": venue_id, "verification_status": "unverified"}
    admin = _user("admin")

    res = await create_venue(
        body=VenueCreate(name="Admin Arena", city="Surat"),
        user=admin,
        conn=conn,
    )

    assert res["id"] == venue_id
    assert conn.fetchrow.await_args.args[-1] == "unverified"

    conn.execute.assert_awaited_once()
    sql, *params = conn.execute.await_args.args
    assert "venue_verification_cases" in sql
    assert "DRAFT" not in sql
    assert params == [venue_id, admin["id"]]


@pytest.mark.asyncio
async def test_admin_creates_event_without_organizer_profile():
    conn = _conn()
    event_id = str(uuid.uuid4())
    conn.fetchrow.return_value = {"id": event_id, "title": "Admin Showcase"}

    res = await create_event(body=EventCreate(title="Admin Showcase"), user=_user("admin"), conn=conn)

    assert res["id"] == event_id
    conn.fetch.assert_not_awaited()  # no organizer lookup for admins


@pytest.mark.asyncio
async def test_admin_creates_show_without_verification_guards():
    conn = _conn()
    show_id = str(uuid.uuid4())
    conn.fetchrow.return_value = {"id": show_id}
    body = ShowCreate(
        event_id=str(uuid.uuid4()),
        screen_id=str(uuid.uuid4()),
        start_time="2026-12-01T18:00:00+05:30",
        end_time="2026-12-01T21:00:00+05:30",
        base_price=250,
    )

    res = await create_show(body=body, user=_user("admin"), conn=conn)

    assert res["id"] == show_id
    # The organizer/venue guard query was skipped; only the screen-clash
    # check (#265) and the INSERT ran.
    sqls = [c.args[0] for c in conn.fetchrow.await_args_list]
    assert len(sqls) == 2
    assert "make_interval" in sqls[0]
    assert "INSERT INTO shows" in sqls[1]
    assert not any("organizer_profiles" in q for q in sqls)


@pytest.mark.asyncio
async def test_create_show_rejected_when_screen_has_no_seats_and_no_zones():
    conn = _conn()
    conn.fetchval.return_value = 0  # 0 seats on the screen
    body = ShowCreate(
        event_id=str(uuid.uuid4()),
        screen_id=str(uuid.uuid4()),
        start_time="2026-12-01T18:00:00+05:30",
        end_time="2026-12-01T21:00:00+05:30",
        base_price=250,
    )
    with pytest.raises(HTTPException) as exc_info:
        await create_show(body=body, user=_user("admin"), conn=conn)
    assert exc_info.value.status_code == 400
    assert "no seats configured and no admission zones" in exc_info.value.detail


@pytest.mark.asyncio
async def test_create_show_allowed_when_screen_has_no_seats_but_has_zones():
    conn = _conn()
    show_id = str(uuid.uuid4())
    conn.fetchval.return_value = 0  # 0 seats
    conn.fetchrow.return_value = {"id": show_id}
    from routers.manager import ZoneInput
    body = ShowCreate(
        event_id=str(uuid.uuid4()),
        screen_id=str(uuid.uuid4()),
        start_time="2026-12-01T18:00:00+05:30",
        end_time="2026-12-01T21:00:00+05:30",
        base_price=250,
        zones=[ZoneInput(name="Fan Pit", price=500, total_capacity=50)]
    )
    res = await create_show(body=body, user=_user("admin"), conn=conn)
    assert res["id"] == show_id


@pytest.mark.asyncio
async def test_manager_venues_coupons_screens_events_and_shows_full_paths():
    from unittest.mock import patch
    from fastapi import UploadFile
    import io
    from routers.manager import (
        CouponCreate,
        CouponStatusUpdate,
        ScreenCreate,
        UpdateSeatTierRequest,
        ZoneInput,
        add_show_zone,
        create_coupon,
        create_screen,
        delete_event,
        delete_show,
        delete_show_zone,
        event_certificate,
        event_formats,
        get_show,
        list_coupons,
        list_screens,
        list_show_zones,
        list_shows,
        list_venues,
        update_coupon_status,
        update_event,
        update_seat_tier,
        update_show,
        upload_event_image_file,
    )
    from services.event_images import EventImageError

    conn = _conn()
    admin = _user("admin")
    mgr = _user("manager")
    vid = str(uuid.uuid4())
    sid = str(uuid.uuid4())
    eid = str(uuid.uuid4())
    shid = str(uuid.uuid4())
    zid = str(uuid.uuid4())

    # Coupons: validation, create happy + 409, status update + 404
    with pytest.raises(ValueError):
        CouponCreate(code="bad code!", percent_off=10)
    c_valid = CouponCreate(code=" save20 ", percent_off=20)
    assert c_valid.code == "SAVE20"

    conn.fetch.return_value = [{"id": uuid.uuid4(), "code": "SAVE20", "percent_off": 20, "is_active": True}]
    assert len(await list_coupons(user=mgr, conn=conn)) == 1

    conn.fetchrow.side_effect = [None, {"id": uuid.uuid4(), "code": "SAVE20", "percent_off": 20, "is_active": True}]
    with pytest.raises(HTTPException) as exc_dup:
        await create_coupon(body=c_valid, user=mgr, conn=conn)
    assert exc_dup.value.status_code == 409
    assert (await create_coupon(body=c_valid, user=mgr, conn=conn))["code"] == "SAVE20"

    conn.fetchrow.side_effect = [None, {"id": uuid.uuid4(), "code": "SAVE20", "is_active": False}]
    with pytest.raises(HTTPException) as exc_cn:
        await update_coupon_status(code="MISSING", body=CouponStatusUpdate(is_active=False), user=mgr, conn=conn)
    assert exc_cn.value.status_code == 404
    assert (await update_coupon_status(code=" save20 ", body=CouponStatusUpdate(is_active=False), user=mgr, conn=conn))["is_active"] is False

    # list_venues & list_screens admin vs manager
    conn.fetch.return_value = [{"id": vid, "name": "Grand", "owned": True}]
    assert len(await list_venues(user=admin, conn=conn)) == 1
    assert len(await list_venues(user=mgr, conn=conn)) == 1
    assert len(await list_screens(venue_id=vid, user=admin, conn=conn)) == 1
    conn.fetchval.return_value = None
    with pytest.raises(HTTPException) as exc_v404:
        await list_screens(venue_id=vid, user=mgr, conn=conn)
    assert exc_v404.value.status_code == 404

    # create_screen generates 28 rows, wraps labels through AA/AB, and leaves positions unset
    conn.fetchrow.side_effect = [{"id": sid, "name": "IMAX", "capacity": 56}]
    scr = await create_screen(
        venue_id=vid,
        body=ScreenCreate(name="IMAX", capacity=56, rows=28, cols=2, premium_rows=[" ab "], layout_type=None, stage_position=None),
        user=admin,
        conn=conn,
    )
    assert scr["id"] == sid
    inserted_seats = conn.executemany.await_args.args[1]
    assert len(inserted_seats) == 56
    assert inserted_seats[0] == (sid, "A", 1, "standard", "Main Seating")
    assert inserted_seats[1] == (sid, "A", 2, "standard", "Main Seating")
    assert inserted_seats[-1] == (sid, "AB", 2, "premium", "Main Seating")

    # update_seat_tier: row_label, seat_ids, missing -> 400
    assert await update_seat_tier(sid, UpdateSeatTierRequest(seat_type="premium", row_label="A"), admin, conn) == {
        "status": "success", "seat_type": "premium"
    }
    assert await update_seat_tier(sid, UpdateSeatTierRequest(seat_type="accessible", seat_ids=[str(uuid.uuid4())]), admin, conn) == {
        "status": "success", "seat_type": "accessible"
    }
    with pytest.raises(HTTPException) as exc_tier:
        await update_seat_tier(sid, UpdateSeatTierRequest(seat_type="premium"), admin, conn)
    assert exc_tier.value.status_code == 400

    # event_formats, event_certificate, upload_event_image_file, update_event
    assert event_formats("concert", ["2D"]) == []
    assert event_formats("movie", []) == ["2D"]
    assert event_formats("movie", [" IMAX ", "3D", "IMAX"]) == ["IMAX", "3D"]
    assert event_certificate("concert", "U") is None
    assert event_certificate("movie", " a ") == "a"

    up_file = UploadFile(filename="p.jpg", file=io.BytesIO(b"jpg"), headers={"content-type": "image/jpeg"})
    with patch("routers.manager.process_image", return_value=b"jpeg"), patch(
        "routers.manager.upload_event_image", new=AsyncMock(return_value="https://cdn/p.jpg")
    ):
        assert await upload_event_image_file("poster", up_file, mgr) == {"url": "https://cdn/p.jpg"}
    up_bad = UploadFile(filename="p.jpg", file=io.BytesIO(b"bad"), headers={"content-type": "image/jpeg"})
    with patch("routers.manager.process_image", side_effect=EventImageError("Too large")):
        with pytest.raises(HTTPException) as exc_img:
            await upload_event_image_file("poster", up_bad, mgr)
        assert exc_img.value.status_code == 400

    with pytest.raises(HTTPException) as exc_ue:
        await update_event(eid, {"unknown": 1}, admin, conn)
    assert exc_ue.value.status_code == 400
    conn.fetchrow.side_effect = [
        {"event_type": "movie", "formats": ["2D"]},
        {"id": eid, "title": "Updated", "release_date": None},
    ]
    upd_ev = await update_event(eid, {"title": "Updated", "release_date": "", "artists": [{"name": "A"}], "formats": ["3D"]}, admin, conn)
    assert upd_ev["title"] == "Updated"

    # shows / zones CRUD + get_show / update_show / delete_show / delete_event
    conn.fetch.return_value = [{"id": shid}]
    assert len(await list_shows(admin, conn)) == 1
    assert len(await list_show_zones(shid, admin, conn)) == 1
    conn.fetchrow.side_effect = [{"id": zid, "name": "VIP"}]
    assert (await add_show_zone(shid, ZoneInput(name="VIP", total_capacity=30, price=999), admin, conn))["name"] == "VIP"
    assert await delete_show_zone(shid, zid, admin, conn) == {"deleted": True}

    conn.fetchrow.side_effect = [None, {"id": shid, "event_title": "Rock"}]
    with pytest.raises(HTTPException) as exc_gs:
        await get_show(shid, admin, conn)
    assert exc_gs.value.status_code == 404
    assert (await get_show(shid, admin, conn))["event_title"] == "Rock"

    with pytest.raises(HTTPException) as exc_us1:
        await update_show(shid, {"foo": 1}, admin, conn)
    assert exc_us1.value.status_code == 400
    with pytest.raises(HTTPException) as exc_us2:
        await update_show(shid, {"dynamic_pricing": "yes"}, admin, conn)
    assert exc_us2.value.status_code == 400
    conn.fetchrow.side_effect = [{"id": shid, "dynamic_pricing": True}]
    assert (await update_show(shid, {"dynamic_pricing": True}, admin, conn))["dynamic_pricing"] is True
    assert await delete_show(shid, admin, conn) == {"message": "Show deleted"}
    assert await delete_event(eid, admin, conn) == {"message": "Event deleted"}