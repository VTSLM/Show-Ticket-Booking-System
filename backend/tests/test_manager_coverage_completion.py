"""
Coverage-completion tests for routers.manager.

These tests target the branches that were still missing in the manager router:
- ownership helpers
- coupon validation/list/create/update paths
- venue/screen listing and seat-tier updates
- event creation/update error paths
- show zone CRUD
- show retrieval/deletion/update error paths

The file is intentionally self-contained and uses mocked asyncpg connections.
"""

import json
import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException, UploadFile

from routers import manager as m
from services import show_schedule


def _id():
    return str(uuid.uuid4())


def _user(*roles):
    return {"id": _id(), "roles": list(roles)}


@pytest.fixture(autouse=True)
def _no_slot_check(monkeypatch):
    """The overlap check (#278) has its own tests in test_show_schedule.py."""
    monkeypatch.setattr(show_schedule, "assert_slot_free", AsyncMock())


def _conn():
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])
    conn.fetchrow = AsyncMock(return_value=None)
    conn.fetchval = AsyncMock(return_value=1)
    conn.execute = AsyncMock()
    conn.executemany = AsyncMock()

    tx = MagicMock()
    tx.__aenter__ = AsyncMock(return_value=conn)
    tx.__aexit__ = AsyncMock(return_value=False)
    conn.transaction = MagicMock(return_value=tx)
    return conn


# ---------------------------------------------------------------------------
# Ownership helpers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ownership_helpers_admin_short_circuit():
    conn = _conn()
    admin = _user("admin")

    await m._assert_owns_event(conn, admin, _id())
    await m._assert_owns_show(conn, admin, _id())
    await m._assert_owns_venue(conn, admin, _id())
    await m._assert_owns_screen(conn, admin, _id())

    conn.fetchval.assert_not_awaited()


@pytest.mark.asyncio
async def test_ownership_helpers_reject_invalid_uuid():
    conn = _conn()
    manager = _user("manager")

    for helper, label in (
        (m._assert_owns_event, "Event"),
        (m._assert_owns_show, "Show"),
        (m._assert_owns_venue, "Venue"),
        (m._assert_owns_screen, "Screen"),
    ):
        with pytest.raises(HTTPException) as exc:
            await helper(conn, manager, "not-a-uuid")
        assert exc.value.status_code == 404
        assert exc.value.detail == f"{label} not found"


@pytest.mark.asyncio
async def test_ownership_helpers_reject_unowned_rows():
    conn = _conn()
    conn.fetchval.return_value = None
    manager = _user("manager")

    for helper, label in (
        (m._assert_owns_event, "Event"),
        (m._assert_owns_show, "Show"),
        (m._assert_owns_venue, "Venue"),
        (m._assert_owns_screen, "Screen"),
    ):
        with pytest.raises(HTTPException) as exc:
            await helper(conn, manager, _id())
        assert exc.value.status_code == 404
        assert exc.value.detail == f"{label} not found"


# ---------------------------------------------------------------------------
# Coupon models
# ---------------------------------------------------------------------------


def test_coupon_code_normalization():
    body = m.CouponCreate(code="  abc_12  ", percent_off=Decimal("15.50"))
    assert body.code == "ABC_12"
    assert body.percent_off == Decimal("15.50")


def test_coupon_code_validator_rejects_invalid_code():
    with pytest.raises(ValueError, match="Use 3"):
        m.CouponCreate(code="bad code!", percent_off=Decimal("10"))


# ---------------------------------------------------------------------------
# Venues
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_venues_admin_path():
    conn = _conn()
    rows = [{"id": _id(), "name": "Admin Venue", "owned": True}]
    conn.fetch.return_value = rows

    result = await m.list_venues(_user("admin"), conn)

    assert result == rows
    assert "true AS owned" in conn.fetch.await_args.args[0]


@pytest.mark.asyncio
async def test_list_venues_manager_path():
    conn = _conn()
    rows = [
        {"id": _id(), "name": "Owned Venue", "owned": True},
        {"id": _id(), "name": "Approved Venue", "owned": False},
    ]
    conn.fetch.return_value = rows
    user = _user("manager")

    result = await m.list_venues(user, conn)

    assert result == rows
    assert user["id"] in conn.fetch.await_args.args


@pytest.mark.asyncio
async def test_create_venue_admin_starts_unverified_and_returns_row():
    conn = _conn()
    venue_id = _id()
    row = {"id": venue_id, "name": "Admin Venue", "verification_status": "unverified"}
    conn.fetchrow.return_value = row

    body = m.VenueCreate(
        latitude=23.0225,
        longitude=72.5714,
        name="Admin Venue",
        address="1 Main Street",
        city="Ahmedabad",
        state="Gujarat",
        pincode="380001",
    )

    result = await m.create_venue(body, _user("admin"), conn)

    assert result == row
    conn.fetchrow.assert_awaited_once()
    args = conn.fetchrow.await_args.args
    assert "INSERT INTO venues" in args[0]
    assert args[1:] == (
        body.latitude,
        body.longitude,
        body.name,
        body.address,
        body.city,
        body.state,
        body.pincode,
        "unverified",
    )
    # an admin's venue also gets a verification case
    conn.execute.assert_awaited_once()
    assert "INSERT INTO venue_verification_cases" in conn.execute.await_args.args[0]
    conn.transaction.assert_called_once()


@pytest.mark.asyncio
async def test_create_venue_manager_creates_verification_case():
    conn = _conn()
    venue_id = _id()
    user = _user("manager")
    row = {"id": venue_id, "name": "Manager Venue", "verification_status": "unverified"}
    conn.fetchrow.return_value = row

    body = m.VenueCreate(
        latitude=23.03,
        longitude=72.58,
        name="Manager Venue",
        address="2 Main Street",
        city="Ahmedabad",
        state="Gujarat",
        pincode="380002",
    )

    result = await m.create_venue(body, user, conn)

    assert result == row
    conn.fetchrow.assert_awaited_once()
    fetch_args = conn.fetchrow.await_args.args
    assert "INSERT INTO venues" in fetch_args[0]
    assert fetch_args[-1] == "unverified"

    conn.execute.assert_awaited_once()
    execute_args = conn.execute.await_args.args
    assert "INSERT INTO venue_verification_cases" in execute_args[0]
    assert execute_args[1:] == (venue_id, user["id"])
    conn.transaction.assert_called_once()


@pytest.mark.asyncio
async def test_list_coupons_returns_rows():
    conn = _conn()
    rows = [
        {
            "id": _id(),
            "code": "SAVE10",
            "percent_off": Decimal("10"),
            "is_active": True,
        }
    ]
    conn.fetch.return_value = rows

    result = await m.list_coupons(_user("manager"), conn)

    assert result == rows
    conn.fetch.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_coupon_success():
    conn = _conn()
    row = {
        "id": _id(),
        "code": "SAVE10",
        "percent_off": Decimal("10"),
        "is_active": True,
    }
    conn.fetchrow.return_value = row
    user = _user("manager")
    body = m.CouponCreate(code="save10", percent_off=Decimal("10"))

    result = await m.create_coupon(body, user, conn)

    assert result == row
    conn.fetchrow.assert_awaited_once()
    assert body.code == "SAVE10"


@pytest.mark.asyncio
async def test_create_coupon_duplicate_returns_409():
    conn = _conn()
    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc:
        await m.create_coupon(
            m.CouponCreate(code="SAVE10", percent_off=Decimal("10")),
            _user("manager"),
            conn,
        )

    assert exc.value.status_code == 409
    assert "already exists" in exc.value.detail


@pytest.mark.asyncio
async def test_update_coupon_status_success():
    conn = _conn()
    row = {
        "id": _id(),
        "code": "SAVE10",
        "percent_off": Decimal("10"),
        "is_active": False,
    }
    conn.fetchrow.return_value = row

    result = await m.update_coupon_status(
        "  save10  ",
        m.CouponStatusUpdate(is_active=False),
        _user("manager"),
        conn,
    )

    assert result == row
    assert conn.fetchrow.await_args.args[1] == "save10"
    assert conn.fetchrow.await_args.args[2] is False


@pytest.mark.asyncio
async def test_update_coupon_status_missing_returns_404():
    conn = _conn()
    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc:
        await m.update_coupon_status(
            "MISSING",
            m.CouponStatusUpdate(is_active=True),
            _user("manager"),
            conn,
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Coupon not found"


# ---------------------------------------------------------------------------
# Screens
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_screens_admin_path():
    conn = _conn()
    rows = [{"id": _id(), "name": "Screen 1"}]
    conn.fetch.return_value = rows

    result = await m.list_screens(_id(), _user("admin"), conn)

    assert result == rows
    conn.fetchval.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_screens_manager_visible_path():
    conn = _conn()
    conn.fetchval.return_value = 1
    rows = [{"id": _id(), "name": "Screen 1"}]
    conn.fetch.return_value = rows
    venue_id = _id()

    result = await m.list_screens(venue_id, _user("manager"), conn)

    assert result == rows
    conn.fetchval.assert_awaited_once()
    conn.fetch.assert_awaited_once()


@pytest.mark.asyncio
async def test_list_screens_manager_invisible_returns_404():
    conn = _conn()
    conn.fetchval.return_value = None

    with pytest.raises(HTTPException) as exc:
        await m.list_screens(_id(), _user("manager"), conn)

    assert exc.value.status_code == 404
    assert exc.value.detail == "Venue not found"


@pytest.mark.asyncio
async def test_create_screen_without_seat_generation():
    conn = _conn()
    screen_id = _id()
    conn.fetchrow.return_value = {"id": screen_id, "name": "Screen A"}
    user = _user("manager")

    with patch.object(m, "_assert_owns_venue", new=AsyncMock()):
        result = await m.create_screen(
            _id(),
            m.ScreenCreate(
                name="Screen A",
                capacity=100,
                layout_type="cinema",
                stage_position="front",
                layout_config=None,
                rows=None,
                cols=None,
            ),
            user,
            conn,
        )

    assert result["id"] == screen_id
    conn.executemany.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_screen_generates_standard_and_premium_seats():
    conn = _conn()
    screen_id = _id()
    conn.fetchrow.return_value = {"id": screen_id, "name": "Screen A"}
    user = _user("manager")

    with patch.object(m, "_assert_owns_venue", new=AsyncMock()):
        result = await m.create_screen(
            _id(),
            m.ScreenCreate(
                name="Screen A",
                capacity=6,
                rows=2,
                cols=3,
                premium_rows=["B"],
                layout_type=None,
                stage_position=None,
                layout_config={"layout": "grid"},
            ),
            user,
            conn,
        )

    assert result["id"] == screen_id
    conn.executemany.assert_awaited_once()

    records = conn.executemany.await_args.args[1]
    assert len(records) == 6
    assert records[0][1] == "A"
    assert records[0][3] == "standard"
    assert records[3][1] == "B"
    assert records[3][3] == "premium"
    assert json.dumps({"layout": "grid"}) in conn.fetchrow.await_args.args


# ---------------------------------------------------------------------------
# Seat tiers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_seat_tier_by_row():
    conn = _conn()

    with patch.object(m, "_assert_owns_screen", new=AsyncMock()):
        result = await m.update_seat_tier(
            _id(),
            m.UpdateSeatTierRequest(seat_type="premium", row_label="D"),
            _user("manager"),
            conn,
        )

    assert result == {"status": "success", "seat_type": "premium"}
    conn.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_seat_tier_by_seat_ids():
    conn = _conn()
    seat_ids = [_id(), _id()]

    with patch.object(m, "_assert_owns_screen", new=AsyncMock()):
        result = await m.update_seat_tier(
            _id(),
            m.UpdateSeatTierRequest(seat_type="accessible", seat_ids=seat_ids),
            _user("manager"),
            conn,
        )

    assert result["seat_type"] == "accessible"
    conn.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_seat_tier_requires_selector():
    conn = _conn()

    with patch.object(m, "_assert_owns_screen", new=AsyncMock()):
        with pytest.raises(HTTPException) as exc:
            await m.update_seat_tier(
                _id(),
                m.UpdateSeatTierRequest(seat_type="standard"),
                _user("manager"),
                conn,
            )

    assert exc.value.status_code == 400
    assert "row_label or seat_ids" in exc.value.detail


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_events_admin_and_manager_paths():
    conn = _conn()
    rows = [{"id": _id(), "title": "Movie"}]
    conn.fetch.return_value = rows

    admin = _user("admin")
    result = await m.list_events(admin, conn)
    assert result == rows
    assert conn.fetch.await_args.args[1] is True

    conn.fetch.reset_mock()
    manager = _user("manager")
    result = await m.list_events(manager, conn)
    assert result == rows
    assert conn.fetch.await_args.args[1] is False
    assert conn.fetch.await_args.args[2] == manager["id"]


@pytest.mark.asyncio
async def test_create_event_manager_without_organizer_and_no_approved_org():
    conn = _conn()
    conn.fetch.return_value = []

    body = m.EventCreate(title="Event", event_type="movie")
    with pytest.raises(HTTPException) as exc:
        await m.create_event(body, _user("manager"), conn)

    assert exc.value.status_code == 403
    assert "Organizer verification required" in exc.value.detail


@pytest.mark.asyncio
async def test_create_event_manager_without_organizer_uses_first_approved_org():
    conn = _conn()
    org_id = _id()
    conn.fetch.return_value = [{"id": org_id, "legal_name": "Approved Org"}]
    conn.fetchrow.return_value = {"id": _id(), "title": "Event"}

    user = _user("manager")
    body = m.EventCreate(
        title="Event",
        event_type="movie",
        cast_crew=[{"name": "Actor"}],
        artists=[{"name": "Artist"}],
        formats=["2D", "2D", " IMAX "],
        certificate=" UA ",
        release_date="2026-12-01",
    )

    result = await m.create_event(body, user, conn)

    assert result["title"] == "Event"
    args = conn.fetchrow.await_args.args
    # Keep these assertions independent of the exact SQL placeholder ordering.
    # The final values correspond to organizer, cast, artists, formats, certificate,
    # release date and terms in the INSERT statement.
    assert args[-7] == org_id
    assert args[-6] == json.dumps(body.cast_crew)
    assert args[-5] == json.dumps(body.artists)
    assert args[-4] == ["2D", "IMAX"]
    assert args[-3] == "UA"
    assert args[-2] == date(2026, 12, 1)


@pytest.mark.asyncio
async def test_create_event_manager_with_missing_org_returns_404():
    conn = _conn()
    conn.fetchrow.return_value = None

    user = _user("manager")
    body = m.EventCreate(title="Event", organizer_id=_id())

    with pytest.raises(HTTPException) as exc:
        await m.create_event(body, user, conn)

    assert exc.value.status_code == 404
    assert "Selected organization profile" in exc.value.detail


@pytest.mark.asyncio
async def test_create_event_manager_with_unapproved_org_returns_403():
    conn = _conn()
    conn.fetchrow.return_value = {
        "id": _id(),
        "verification_status": "PENDING",
        "legal_name": "Pending Org",
    }

    user = _user("manager")
    body = m.EventCreate(title="Event", organizer_id=_id())

    with pytest.raises(HTTPException) as exc:
        await m.create_event(body, user, conn)

    assert exc.value.status_code == 403
    assert "not approved" in exc.value.detail


@pytest.mark.asyncio
async def test_create_event_admin_bypasses_organizer_checks():
    conn = _conn()
    conn.fetchrow.return_value = {"id": _id(), "title": "Admin Event"}

    user = _user("admin")
    body = m.EventCreate(
        title="Admin Event",
        event_type="concert",
        certificate="A",
        formats=["IMAX"],
    )

    result = await m.create_event(body, user, conn)

    assert result["title"] == "Admin Event"
    args = conn.fetchrow.await_args.args
    assert args[-7] is None
    assert args[-6] == "[]"
    assert args[-5] == "[]"
    assert args[-4] == []
    assert args[-3] is None


# ---------------------------------------------------------------------------
# Event update
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_event_rejects_no_valid_fields():
    conn = _conn()

    with patch.object(m, "_assert_owns_event", new=AsyncMock()):
        with pytest.raises(HTTPException) as exc:
            await m.update_event(
                _id(),
                {"unknown_field": "ignored"},
                _user("manager"),
                conn,
            )

    assert exc.value.status_code == 400
    assert exc.value.detail == "No valid fields to update"


@pytest.mark.asyncio
async def test_update_event_missing_current_event_returns_404():
    conn = _conn()
    conn.fetchrow.return_value = None

    with patch.object(m, "_assert_owns_event", new=AsyncMock()):
        with pytest.raises(HTTPException) as exc:
            await m.update_event(
                _id(),
                {"event_type": "concert"},
                _user("manager"),
                conn,
            )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Event not found"


@pytest.mark.asyncio
async def test_update_event_formats_and_json_date_branches():
    conn = _conn()

    # First fetchrow is the current event; second is the UPDATE result.
    conn.fetchrow.side_effect = [
        {"event_type": "movie", "formats": ["2D"]},
        {"id": _id(), "title": "Updated"},
    ]

    with patch.object(m, "_assert_owns_event", new=AsyncMock()):
        result = await m.update_event(
            _id(),
            {
                "event_type": "movie",
                "formats": ["2D", "3D", "2D"],
                "cast_crew": [{"name": "Actor"}],
                "artists": {"lead": "Artist"},
                "release_date": "2026-12-02",
                "ignored": "value",
            },
            _user("manager"),
            conn,
        )

    assert result["title"] == "Updated"
    update_args = conn.fetchrow.await_args_list[-1].args
    assert json.dumps([{"name": "Actor"}]) in update_args
    assert json.dumps({"lead": "Artist"}) in update_args
    assert date(2026, 12, 2) in update_args


@pytest.mark.asyncio
async def test_update_event_empty_release_date_and_non_string_values():
    conn = _conn()
    conn.fetchrow.return_value = {"id": _id(), "title": "Updated"}

    with patch.object(m, "_assert_owns_event", new=AsyncMock()):
        result = await m.update_event(
            _id(),
            {
                "release_date": "",
                "description": None,
                "title": "New title",
            },
            _user("manager"),
            conn,
        )

    assert result["title"] == "Updated"
    update_args = conn.fetchrow.await_args.args
    assert None in update_args


@pytest.mark.asyncio
async def test_update_event_update_result_missing_returns_404():
    conn = _conn()
    conn.fetchrow.return_value = None

    with patch.object(m, "_assert_owns_event", new=AsyncMock()):
        with pytest.raises(HTTPException) as exc:
            await m.update_event(
                _id(),
                {"title": "Updated"},
                _user("manager"),
                conn,
            )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Event not found"


# ---------------------------------------------------------------------------
# Show listing / creation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_shows_admin_path():
    conn = _conn()
    rows = [{"id": _id(), "event_title": "Movie"}]
    conn.fetch.return_value = rows

    result = await m.list_shows(_user("admin"), conn)

    assert result == rows
    args = conn.fetch.await_args.args
    assert args[1] is True


@pytest.mark.asyncio
async def test_create_show_guard_row_missing_returns_404():
    conn = _conn()
    conn.fetchrow.return_value = None

    body = m.ShowCreate(
        event_id=_id(),
        screen_id=_id(),
        start_time="2026-12-10T18:00:00+05:30",
        end_time="2026-12-10T21:00:00+05:30",
        base_price=250,
    )

    with pytest.raises(HTTPException) as exc:
        await m.create_show(body, _user("manager"), conn)

    assert exc.value.status_code == 404
    assert "Selected event or venue screen" in exc.value.detail


@pytest.mark.asyncio
async def test_create_show_guard_rejects_foreign_organization():
    conn = _conn()
    manager = _user("manager")
    conn.fetchrow.return_value = {
        "event_title": "Event",
        "organizer_id": _id(),
        "org_user_id": _id(),
        "org_name": "Other Org",
        "org_status": "APPROVED",
        "venue_name": "Venue",
        "venue_status": "approved",
    }

    body = m.ShowCreate(
        event_id=_id(),
        screen_id=_id(),
        start_time="2026-12-10T18:00:00+05:30",
        end_time="2026-12-10T21:00:00+05:30",
        base_price=250,
    )

    with pytest.raises(HTTPException) as exc:
        await m.create_show(body, manager, conn)

    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_create_show_rejects_unverified_organizer():
    conn = _conn()
    manager = _user("manager")
    conn.fetchrow.return_value = {
        "event_title": "Event",
        "organizer_id": _id(),
        "org_user_id": manager["id"],
        "org_name": "Pending Org",
        "org_status": "PENDING",
        "venue_name": "Venue",
        "venue_status": "approved",
    }

    body = m.ShowCreate(
        event_id=_id(),
        screen_id=_id(),
        start_time="2026-12-10T18:00:00+05:30",
        end_time="2026-12-10T21:00:00+05:30",
        base_price=250,
    )

    with pytest.raises(HTTPException) as exc:
        await m.create_show(body, manager, conn)

    assert exc.value.status_code == 403
    assert "not verified" in exc.value.detail


@pytest.mark.asyncio
async def test_create_show_rejects_unverified_venue():
    conn = _conn()
    manager = _user("manager")
    conn.fetchrow.return_value = {
        "event_title": "Event",
        "organizer_id": _id(),
        "org_user_id": manager["id"],
        "org_name": "Approved Org",
        "org_status": "APPROVED",
        "venue_name": "Pending Venue",
        "venue_status": "pending",
    }

    body = m.ShowCreate(
        event_id=_id(),
        screen_id=_id(),
        start_time="2026-12-10T18:00:00+05:30",
        end_time="2026-12-10T21:00:00+05:30",
        base_price=250,
    )

    with pytest.raises(HTTPException) as exc:
        await m.create_show(body, manager, conn)

    assert exc.value.status_code == 403
    assert "Venue" in exc.value.detail


@pytest.mark.asyncio
async def test_create_show_rejects_no_seats_and_no_zones():
    conn = _conn()
    manager = _user("manager")
    conn.fetchrow.return_value = {
        "event_title": "Event",
        "organizer_id": _id(),
        "org_user_id": manager["id"],
        "org_name": "Approved Org",
        "org_status": "APPROVED",
        "venue_name": "Approved Venue",
        "venue_status": "approved",
    }
    conn.fetchval.return_value = 0

    body = m.ShowCreate(
        event_id=_id(),
        screen_id=_id(),
        start_time="2026-12-10T18:00:00+05:30",
        end_time="2026-12-10T21:00:00+05:30",
        base_price=250,
    )

    with pytest.raises(HTTPException) as exc:
        await m.create_show(body, manager, conn)

    assert exc.value.status_code == 400
    assert "no seats configured" in exc.value.detail


@pytest.mark.asyncio
async def test_create_show_success_populates_show_and_show_seats():
    conn = _conn()
    manager = _user("manager")
    show_id = _id()
    conn.fetchrow.side_effect = [
        {
            "event_title": "Event",
            "organizer_id": _id(),
            "org_user_id": manager["id"],
            "org_name": "Approved Org",
            "org_status": "APPROVED",
            "venue_name": "Approved Venue",
            "venue_status": "approved",
        },
        {"id": show_id, "event_id": "event", "screen_id": "screen", "status": "scheduled"},
    ]
    conn.fetchval.return_value = 12

    body = m.ShowCreate(
        event_id=_id(),
        screen_id=_id(),
        start_time="2026-12-10T18:00:00+05:30",
        end_time="2026-12-10T21:00:00+05:30",
        base_price=250,
        premium_multiplier=None,
        dynamic_pricing=True,
        status="scheduled",
        terms_and_conditions="No refunds",
    )

    result = await m.create_show(body, manager, conn)

    assert result["id"] == show_id
    assert conn.fetchrow.await_count == 2
    assert conn.execute.await_count == 1
    seat_args = conn.execute.await_args.args
    # asyncpg execute receives SQL first, then the query parameters.
    assert "INSERT INTO show_seats" in seat_args[0]
    assert seat_args[1] == show_id
    assert seat_args[2] == body.base_price
    assert seat_args[3] == 1.5


@pytest.mark.asyncio
async def test_create_show_success_creates_admission_zones():
    conn = _conn()
    manager = _user("manager")
    show_id = _id()
    conn.fetchrow.side_effect = [
        {
            "event_title": "Concert",
            "organizer_id": _id(),
            "org_user_id": manager["id"],
            "org_name": "Approved Org",
            "org_status": "APPROVED",
            "venue_name": "Approved Venue",
            "venue_status": "approved",
        },
        {"id": show_id, "event_id": "event", "screen_id": "screen", "status": "scheduled"},
    ]
    conn.fetchval.return_value = 0

    body = m.ShowCreate(
        event_id=_id(),
        screen_id=_id(),
        start_time="2026-12-11T18:00:00+05:30",
        end_time="2026-12-11T21:00:00+05:30",
        base_price=500,
        zones=[
            m.ZoneInput(
                name="VIP",
                total_capacity=100,
                price=1500,
                zone_type="seated",
                color_hex="#ff0000",
                polygon_coords=[[1, 2], [3, 4]],
                x_pos=10,
                y_pos=20,
                width=300,
                height=200,
            ),
            m.ZoneInput(
                name="General",
                total_capacity=200,
                price=700,
            ),
        ],
    )

    result = await m.create_show(body, manager, conn)

    assert result["id"] == show_id
    assert conn.execute.await_count == 3
    zone_call_1 = conn.execute.await_args_list[1].args
    zone_call_2 = conn.execute.await_args_list[2].args

    # asyncpg execute receives SQL first, then the query parameters.
    assert "INSERT INTO show_zones" in zone_call_1[0]
    assert zone_call_1[1] == show_id
    assert zone_call_1[2] == "VIP"
    assert zone_call_1[3] == "seated"
    assert zone_call_1[4] == 100
    assert zone_call_1[5] == 1500
    assert zone_call_1[6] == "#ff0000"
    assert zone_call_1[7] == 1
    assert json.loads(zone_call_1[8]) == [[1, 2], [3, 4]]
    assert zone_call_1[9:] == (10, 20, 300, 200)

    assert "INSERT INTO show_zones" in zone_call_2[0]
    assert zone_call_2[1] == show_id
    assert zone_call_2[2] == "General"
    assert zone_call_2[3] == "standing"
    assert zone_call_2[4] == 200
    assert zone_call_2[6] == "#287cff"
    assert zone_call_2[7] == 2
    assert zone_call_2[8] is None


# ---------------------------------------------------------------------------
# Zones
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_show_zones_returns_rows():
    conn = _conn()
    rows = [
        {"id": _id(), "name": "VIP", "price": 1000},
        {"id": _id(), "name": "General", "price": 500},
    ]
    conn.fetch.return_value = rows

    with patch.object(m, "_assert_owns_show", new=AsyncMock()):
        result = await m.list_show_zones(_id(), _user("manager"), conn)

    assert result == rows
    conn.fetch.assert_awaited_once()


@pytest.mark.asyncio
async def test_add_show_zone_with_defaults_and_polygon():
    conn = _conn()
    zone_id = _id()
    conn.fetchrow.return_value = {"id": zone_id, "name": "VIP"}

    body = m.ZoneInput(
        name="VIP",
        total_capacity=100,
        price=1000,
        zone_type=None,
        color_hex=None,
        polygon_coords=[[1, 2], [3, 4]],
        x_pos=10,
        y_pos=20,
        width=100,
        height=80,
    )

    with patch.object(m, "_assert_owns_show", new=AsyncMock()):
        result = await m.add_show_zone(_id(), body, _user("manager"), conn)

    assert result["id"] == zone_id
    args = conn.fetchrow.await_args.args
    assert args[3] == "standing"
    assert args[6] == "#287cff"
    assert json.loads(args[7]) == [[1, 2], [3, 4]]


@pytest.mark.asyncio
async def test_add_show_zone_with_explicit_values():
    conn = _conn()
    conn.fetchrow.return_value = {"id": _id(), "name": "Gold"}

    body = m.ZoneInput(
        name="Gold",
        total_capacity=50,
        price=750,
        zone_type="seated",
        color_hex="#123456",
    )

    with patch.object(m, "_assert_owns_show", new=AsyncMock()):
        result = await m.add_show_zone(_id(), body, _user("manager"), conn)

    assert result["name"] == "Gold"


@pytest.mark.asyncio
async def test_delete_show_zone_success():
    conn = _conn()
    show_id = _id()
    zone_id = _id()

    with patch.object(m, "_assert_owns_show", new=AsyncMock()):
        result = await m.delete_show_zone(
            show_id,
            zone_id,
            _user("manager"),
            conn,
        )

    assert result == {"deleted": True}
    conn.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_delete_show_zone_invalid_uuid():
    conn = _conn()

    with patch.object(m, "_assert_owns_show", new=AsyncMock()):
        with pytest.raises(HTTPException) as exc:
            await m.delete_show_zone(
                _id(),
                "bad-zone-id",
                _user("manager"),
                conn,
            )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Zone not found"


# ---------------------------------------------------------------------------
# Show retrieval / deletion / update
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_show_missing_returns_404():
    conn = _conn()
    conn.fetchrow.return_value = None

    with patch.object(m, "_assert_owns_show", new=AsyncMock()):
        with pytest.raises(HTTPException) as exc:
            await m.get_show(_id(), _user("manager"), conn)

    assert exc.value.status_code == 404
    assert exc.value.detail == "Show not found"


@pytest.mark.asyncio
async def test_get_show_success():
    conn = _conn()
    row = {
        "id": _id(),
        "event_title": "Dune",
        "venue_name": "Hall",
        "screen_name": "Screen 1",
    }
    conn.fetchrow.return_value = row

    with patch.object(m, "_assert_owns_show", new=AsyncMock()):
        result = await m.get_show(_id(), _user("manager"), conn)

    assert result == row


@pytest.mark.asyncio
async def test_delete_show_success():
    conn = _conn()

    with patch.object(m, "_assert_owns_show", new=AsyncMock()):
        result = await m.delete_show(_id(), _user("manager"), conn)

    assert result == {"message": "Show deleted"}
    conn.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_show_no_valid_fields():
    conn = _conn()

    with patch.object(m, "_assert_owns_show", new=AsyncMock()):
        with pytest.raises(HTTPException) as exc:
            await m.update_show(
                _id(),
                {"unknown": "ignored"},
                _user("manager"),
                conn,
            )

    assert exc.value.status_code == 400
    assert exc.value.detail == "No valid fields to update"


@pytest.mark.asyncio
async def test_update_show_rejects_non_boolean_dynamic_pricing():
    conn = _conn()

    with patch.object(m, "_assert_owns_show", new=AsyncMock()):
        with pytest.raises(HTTPException) as exc:
            await m.update_show(
                _id(),
                {"dynamic_pricing": "yes"},
                _user("manager"),
                conn,
            )

    assert exc.value.status_code == 400
    assert "dynamic_pricing" in exc.value.detail


@pytest.mark.asyncio
async def test_update_show_missing_row_returns_404():
    conn = _conn()
    conn.fetchrow.return_value = None

    with patch.object(m, "_assert_owns_show", new=AsyncMock()):
        with pytest.raises(HTTPException) as exc:
            await m.update_show(
                _id(),
                {
                    "status": "published",
                    "base_price": 300,
                    "dynamic_pricing": True,
                },
                _user("manager"),
                conn,
            )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Show not found"


@pytest.mark.asyncio
async def test_update_show_success():
    conn = _conn()
    row = {"id": _id(), "status": "published"}
    current = {
        "screen_id": _id(),
        "start_time": "2026-12-10T18:00:00+05:30",
        "end_time": "2026-12-10T21:00:00+05:30",
        "status": "scheduled",
    }
    # first the current show (for the overlap check), then the update
    conn.fetchrow.side_effect = [current, row]

    with patch.object(m, "_assert_owns_show", new=AsyncMock()):
        result = await m.update_show(
            _id(),
            {
                "status": "published",
                "base_price": 300,
                "dynamic_pricing": True,
            },
            _user("manager"),
            conn,
        )

    assert result == row
    assert conn.fetchrow.await_count == 2


@pytest.mark.asyncio
async def test_delete_event_success():
    conn = _conn()

    with patch.object(m, "_assert_owns_event", new=AsyncMock()):
        result = await m.delete_event(_id(), _user("manager"), conn)

    assert result == {"message": "Event deleted"}
    conn.execute.assert_awaited_once()


# ---------------------------------------------------------------------------
# Event image endpoint
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upload_event_image_success():
    user = _user("manager")

    fake_file = MagicMock(spec=UploadFile)
    fake_file.read = AsyncMock(return_value=b"raw-image")

    with (
        patch.object(m, "process_image", return_value=b"jpeg-data") as process,
        patch.object(
            m,
            "upload_event_image",
            new=AsyncMock(return_value="https://example.com/image.jpg"),
        ) as upload,
    ):
        result = await m.upload_event_image_file(
            kind="poster",
            file=fake_file,
            user=user,
        )

    assert result == {"url": "https://example.com/image.jpg"}
    process.assert_called_once_with(b"raw-image", "poster")
    upload.assert_awaited_once_with(
        user["id"],
        "poster",
        b"jpeg-data",
    )


@pytest.mark.asyncio
async def test_upload_event_image_error_returns_400():
    user = _user("manager")

    fake_file = MagicMock(spec=UploadFile)
    fake_file.read = AsyncMock(return_value=b"bad-image")

    with patch.object(
        m,
        "process_image",
        side_effect=m.EventImageError("invalid image"),
    ):
        with pytest.raises(HTTPException) as exc:
            await m.upload_event_image_file(
                kind="poster",
                file=fake_file,
                user=user,
            )

    assert exc.value.status_code == 400
    assert exc.value.detail == "invalid image"
