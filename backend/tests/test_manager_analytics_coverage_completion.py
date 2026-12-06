from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from routers.manager_analytics import event_analytics, manager_analytics
from services.manager_analytics import _pct_change, build_overview, resolve_range

MANAGER_ID = "11111111-1111-1111-1111-111111111111"
EVENT_ID = "22222222-2222-2222-2222-222222222222"
TODAY = date(2026, 11, 17)


class ZeroRow(dict):
    """asyncpg-like row where every column is 0 (an organization with no sales yet)."""

    def __missing__(self, key):
        return 0


def make_user(roles):
    return {"id": MANAGER_ID, "name": "Test", "email": "t@example.com", "roles": roles}


def empty_conn(has_org=True):
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])
    conn.fetchrow = AsyncMock(return_value=ZeroRow())
    conn.fetchval = AsyncMock(return_value=1 if has_org else None)
    return conn


# ---------------------------------------------------------------------------
# Date range and helpers
# ---------------------------------------------------------------------------


def test_resolve_range_last_n_days_includes_today():
    assert resolve_range(30, None, None, today=TODAY) == (date(2026, 10, 19), TODAY)
    assert resolve_range(1, None, None, today=TODAY) == (TODAY, TODAY)


def test_resolve_range_custom_dates():
    assert resolve_range(30, date(2026, 9, 1), date(2026, 9, 30)) == (date(2026, 9, 1), date(2026, 9, 30))


@pytest.mark.parametrize(
    "start,end,message",
    [
        (date(2026, 9, 1), None, "Give both start and end dates"),
        (None, date(2026, 9, 1), "Give both start and end dates"),
        (date(2026, 9, 30), date(2026, 9, 1), "End date must be on or after start date"),
        (date(2023, 1, 1), date(2026, 1, 1), "Date range can be at most 2 years"),
    ],
)
def test_resolve_range_rejects_bad_custom_ranges(start, end, message):
    with pytest.raises(ValueError, match=message):
        resolve_range(30, start, end)


def test_pct_change():
    assert _pct_change(150, 100) == 50.0
    assert _pct_change(50, 100) == -50.0
    assert _pct_change(10, 0) is None  # no previous period to compare with


# ---------------------------------------------------------------------------
# Overview endpoint: access and validation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_manager_sees_only_own_organization():
    conn = empty_conn()
    with patch("routers.manager_analytics.build_overview", new=AsyncMock(return_value={})) as build:
        await manager_analytics(days=30, start=None, end=None, event_id=None, user=make_user(["manager"]), conn=conn)
    owner = build.await_args.args[1]
    assert owner == MANAGER_ID
    assert build.await_args.kwargs["has_org"] is True


@pytest.mark.asyncio
async def test_admin_sees_all_organizations():
    conn = empty_conn()
    with patch("routers.manager_analytics.build_overview", new=AsyncMock(return_value={})) as build:
        await manager_analytics(
            days=30, start=None, end=None, event_id=None, user=make_user(["manager", "admin"]), conn=conn
        )
    assert build.await_args.args[1] is None  # no owner filter
    conn.fetchval.assert_not_awaited()  # admins skip the organization lookup


@pytest.mark.asyncio
async def test_manager_without_organization_is_flagged():
    conn = empty_conn(has_org=False)
    with patch("routers.manager_analytics.build_overview", new=AsyncMock(return_value={})) as build:
        await manager_analytics(days=30, start=None, end=None, event_id=None, user=make_user(["manager"]), conn=conn)
    assert build.await_args.kwargs["has_org"] is False


@pytest.mark.asyncio
async def test_invalid_event_id_is_rejected():
    with pytest.raises(HTTPException) as exc:
        await manager_analytics(
            days=30, start=None, end=None, event_id="not-a-uuid", user=make_user(["manager"]), conn=empty_conn()
        )
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_bad_custom_range_returns_400():
    with pytest.raises(HTTPException) as exc:
        await manager_analytics(
            days=30,
            start=date(2026, 9, 30),
            end=date(2026, 9, 1),
            event_id=None,
            user=make_user(["manager"]),
            conn=empty_conn(),
        )
    assert exc.value.status_code == 400
    assert "End date" in exc.value.detail


# ---------------------------------------------------------------------------
# Overview calculations with no data
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_overview_with_no_sales_returns_zeroes():
    conn = empty_conn()
    data = await build_overview(conn, MANAGER_ID, None, date(2026, 11, 11), TODAY)

    assert data["scope"] == "your organization"
    assert data["range"] == {
        "start": "2026-11-11",
        "end": "2026-11-17",
        "days": 7,
        "previous_start": "2026-11-04",
        "previous_end": "2026-11-10",
    }
    summary = data["summary"]
    assert summary["revenue"] == 0
    assert summary["tickets_sold"] == 0
    assert summary["revenue_change_pct"] is None
    assert summary["occupancy_pct"] is None
    assert data["trend"] == []  # one row per day comes from SQL generate_series
    assert [d["day"] for d in data["by_weekday"]] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert len(data["by_time_slot"]) == 4
    assert data["upcoming_shows"] == []

    # every query is scoped to the manager's own organization ($1 = owner)
    for call in conn.fetch.await_args_list + conn.fetchrow.await_args_list:
        if "my_events" in call.args[0]:
            assert call.args[1] == MANAGER_ID


@pytest.mark.asyncio
async def test_overview_scope_for_admin():
    data = await build_overview(empty_conn(), None, None, TODAY, TODAY)
    assert data["scope"] == "all organizations"


# ---------------------------------------------------------------------------
# Per-event endpoint
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_event_detail_invalid_id_is_404():
    with pytest.raises(HTTPException) as exc:
        await event_analytics(
            event_id="nope", days=30, start=None, end=None, user=make_user(["manager"]), conn=empty_conn()
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_event_of_another_organization_is_404():
    conn = empty_conn()
    conn.fetchrow = AsyncMock(return_value=None)  # event not visible to this manager
    with pytest.raises(HTTPException) as exc:
        await event_analytics(event_id=EVENT_ID, days=30, start=None, end=None, user=make_user(["manager"]), conn=conn)
    assert exc.value.status_code == 404
    assert conn.fetchrow.await_args.args[1:] == (MANAGER_ID, EVENT_ID)


@pytest.mark.asyncio
async def test_event_detail_returned_for_own_event():
    detail = {"event": {"id": EVENT_ID}}
    with patch("routers.manager_analytics.build_event_detail", new=AsyncMock(return_value=detail)) as build:
        result = await event_analytics(
            event_id=EVENT_ID, days=30, start=None, end=None, user=make_user(["manager"]), conn=empty_conn()
        )
    assert result == detail
    assert build.await_args.args[1:3] == (MANAGER_ID, EVENT_ID)


from datetime import date, datetime, timedelta, timezone  # noqa: E402

import pytest  # noqa: E402

from services import manager_analytics as ma  # noqa: E402

MANAGER_ID = "11111111-1111-1111-1111-111111111111"
EVENT_ID = "22222222-2222-2222-2222-222222222222"
EVENT2_ID = "33333333-3333-3333-3333-333333333333"
SHOW1 = "44444444-4444-4444-4444-444444444444"
SHOW2 = "55555555-5555-5555-5555-555555555555"
SHOW3 = "66666666-6666-6666-6666-666666666666"
SHOW4 = "77777777-7777-7777-7777-777777777777"

D_FROM = date(2026, 11, 11)
D_TO = date(2026, 11, 17)


def row(**kwargs):
    return kwargs


def overview_conn():
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])
    conn.fetchrow = AsyncMock(
        return_value={
            "gross": 0,
            "refunds": 0,
            "bookings": 0,
            "tickets": 0,
            "amount": 0,
            "buyers": 0,
            "avg": None,
            "n": 0,
        }
    )
    conn.fetchval = AsyncMock(return_value=0)
    return conn


def test_resolve_range_covers_default_and_valid_custom_paths():
    assert ma.resolve_range(3, None, None, today=D_TO) == (date(2026, 11, 15), D_TO)
    assert ma.resolve_range(3, D_FROM, D_TO) == (D_FROM, D_TO)


def test_resolve_range_invalid_custom_paths_cover_all_errors():
    with pytest.raises(ValueError, match="Give both"):
        ma.resolve_range(3, D_FROM, None, today=D_TO)
    with pytest.raises(ValueError, match="End date"):
        ma.resolve_range(3, D_TO, D_FROM, today=D_TO)
    with pytest.raises(ValueError, match="at most 2 years"):
        ma.resolve_range(3, date(2023, 1, 1), date(2026, 1, 1), today=D_TO)


@pytest.mark.asyncio
async def test_build_overview_covers_populated_calculations_alerts_and_branches(monkeypatch):
    conn = overview_conn()

    # current revenue/tickets, previous revenue/tickets, rating
    conn.fetchrow.side_effect = [
        {"gross": 1000, "refunds": 100},
        {"bookings": 12, "tickets": 24, "amount": 600, "buyers": 8},
        {"gross": 500, "refunds": 0},
        {"bookings": 5, "tickets": 8, "amount": 300, "buyers": 4},
        {"avg": 8.5, "n": 17},
    ]
    conn.fetchval.side_effect = [3, 11]

    past = datetime(2026, 11, 11, 10, 0, tzinfo=timezone.utc)
    past2 = datetime(2026, 11, 12, 14, 0, tzinfo=timezone.utc)
    past3 = datetime(2026, 11, 13, 18, 0, tzinfo=timezone.utc)
    past4 = datetime(2026, 11, 14, 22, 0, tzinfo=timezone.utc)

    # 4 in-period shows exercise all time slots, dynamic/fixed groups, weekday
    # aggregation, occupancy, and per-event aggregation.
    in_shows = [
        row(
            id=SHOW1,
            start_time=past,
            status="published",
            dynamic_pricing=True,
            base_price=100,
            event_id=EVENT_ID,
            title="Alpha",
            event_type="movie",
            venue="V1",
            screen="S1",
            capacity=100,
            sold=90,
            revenue=900,
            tickets=10,
        ),
        row(
            id=SHOW2,
            start_time=past2,
            status="published",
            dynamic_pricing=False,
            base_price=80,
            event_id=EVENT_ID,
            title="Alpha",
            event_type="movie",
            venue="V1",
            screen="S1",
            capacity=100,
            sold=10,
            revenue=100,
            tickets=2,
        ),
        row(
            id=SHOW3,
            start_time=past3,
            status="published",
            dynamic_pricing=True,
            base_price=120,
            event_id=EVENT2_ID,
            title="Beta",
            event_type="concert",
            venue="V2",
            screen="S2",
            capacity=0,
            sold=0,
            revenue=0,
            tickets=0,
        ),
        row(
            id=SHOW4,
            start_time=past4,
            status="published",
            dynamic_pricing=False,
            base_price=90,
            event_id=EVENT2_ID,
            title="Beta",
            event_type="concert",
            venue="V2",
            screen="S2",
            capacity=50,
            sold=5,
            revenue=50,
            tickets=1,
        ),
    ]

    now = datetime.now(timezone.utc)
    upcoming = [
        row(
            id="u1",
            start_time=now + timedelta(hours=10),
            status="published",
            dynamic_pricing=False,
            base_price=100,
            event_id=EVENT_ID,
            title="Hot A",
            event_type="movie",
            venue="V",
            screen="S",
            capacity=100,
            sold=90,
            revenue=0,
            tickets=0,
        ),
        row(
            id="u2",
            start_time=now + timedelta(hours=20),
            status="published",
            dynamic_pricing=True,
            base_price=100,
            event_id=EVENT_ID,
            title="Hot B",
            event_type="movie",
            venue="V",
            screen="S",
            capacity=100,
            sold=90,
            revenue=0,
            tickets=0,
        ),
        row(
            id="u3",
            start_time=now + timedelta(hours=30),
            status="published",
            dynamic_pricing=False,
            base_price=100,
            event_id=EVENT_ID,
            title="Hot C",
            event_type="movie",
            venue="V",
            screen="S",
            capacity=100,
            sold=90,
            revenue=0,
            tickets=0,
        ),
        row(
            id="u4",
            start_time=now + timedelta(hours=40),
            status="published",
            dynamic_pricing=False,
            base_price=100,
            event_id=EVENT_ID,
            title="Slow A",
            event_type="movie",
            venue="V",
            screen="S",
            capacity=100,
            sold=10,
            revenue=0,
            tickets=0,
        ),
        row(
            id="u5",
            start_time=now + timedelta(hours=50),
            status="published",
            dynamic_pricing=False,
            base_price=100,
            event_id=EVENT_ID,
            title="Slow B",
            event_type="movie",
            venue="V",
            screen="S",
            capacity=100,
            sold=10,
            revenue=0,
            tickets=0,
        ),
        row(
            id="u6",
            start_time=now + timedelta(hours=60),
            status="published",
            dynamic_pricing=False,
            base_price=100,
            event_id=EVENT_ID,
            title="Slow C",
            event_type="movie",
            venue="V",
            screen="S",
            capacity=100,
            sold=10,
            revenue=0,
            tickets=0,
        ),
        row(
            id="u7",
            start_time=now + timedelta(hours=100),
            status="published",
            dynamic_pricing=False,
            base_price=100,
            event_id=EVENT_ID,
            title="Far",
            event_type="movie",
            venue="V",
            screen="S",
            capacity=100,
            sold=10,
            revenue=0,
            tickets=0,
        ),
        row(
            id="u8",
            start_time=now + timedelta(hours=20),
            status="published",
            dynamic_pricing=False,
            base_price=100,
            event_id=EVENT_ID,
            title="No Cap",
            event_type="movie",
            venue="V",
            screen="S",
            capacity=0,
            sold=0,
            revenue=0,
            tickets=0,
        ),
    ]

    # fetch order: events, outcomes, previous outcomes, shows, revenue days,
    # ticket days, event rows, lead rows, sales curve, customer rows.
    conn.fetch.side_effect = [
        [
            row(id=EVENT_ID, title="Alpha", event_type="movie"),
            row(id=EVENT2_ID, title="Beta", event_type="concert"),
            row(id="99999999-9999-9999-9999-999999999999", title="Gamma", event_type="theatre"),
        ],
        [
            row(status="confirmed", n=8),
            row(status="cancelled", n=4),
            row(status="pending", n=2),
            row(status="expired", n=3),
        ],
        [row(status="confirmed", n=9), row(status="cancelled", n=1)],
        in_shows + upcoming,
        [row(day=D_FROM, revenue=100), row(day=D_TO, revenue=50)],
        [row(day=D_FROM, tickets=4), row(day=D_TO, tickets=2)],
        [
            row(
                id="88888888-8888-8888-8888-888888888888",
                title="Empty",
                event_type="other",
                revenue=0,
                gross=0,
                paid=0,
                tickets=0,
                rating=None,
                reviews=0,
                wishlisted=0,
            ),
            row(
                id=EVENT_ID,
                title="Alpha",
                event_type="movie",
                revenue=800,
                gross=900,
                paid=600,
                tickets=10,
                rating=8.0,
                reviews=5,
                wishlisted=7,
            ),
            row(
                id="99999999-9999-9999-9999-999999999999",
                title="Gamma",
                event_type="theatre",
                revenue=1,
                gross=1,
                paid=1,
                tickets=1,
                rating=7.0,
                reviews=1,
                wishlisted=1,
            ),
        ],
        [
            row(days=0.2, t=2),
            row(days=1.5, t=3),
            row(days=5.0, t=4),
            row(days=10.0, t=5),
            row(days=20.0, t=6),
            row(days=float("nan"), t=1),
        ],
        [row(days=21.0, t=4), row(days=7.0, t=3), row(days=1.0, t=2)],
        [
            row(user_id="u1", first_day=D_FROM, in_period=2, before_period=0, types=["movie", "concert"]),
            row(user_id="u2", first_day=date(2026, 11, 1), in_period=1, before_period=2, types=["movie"]),
            row(user_id="u3", first_day=D_FROM, in_period=1, before_period=0, types=["concert", None]),
        ],
    ]

    data = await ma.build_overview(conn, MANAGER_ID, None, D_FROM, D_TO, has_org=True)

    assert data["scope"] == "your organization"
    assert data["has_organization"] is True
    assert data["summary"]["revenue"] == 900.0
    assert data["summary"]["gross_revenue"] == 1000.0
    assert data["summary"]["refunds"] == 100.0
    assert data["summary"]["tickets_sold"] == 24
    assert data["summary"]["occupancy_pct"] == 42.0
    assert data["pricing_comparison"]["dynamic"]["shows"] == 2
    assert data["pricing_comparison"]["fixed"]["shows"] == 2
    assert len(data["trend"]) == 2
    assert data["customers"]["cross_category"] == 1
    assert data["customers"]["repeat_buyers"] == 1
    assert data["lead_time"]["avg_days"] is not None
    assert len(data["sales_curve"]) == 9
    assert data["by_event"][0]["title"] == "Alpha"
    assert any(a["level"] == "warn" for a in data["alerts"])
    assert any(a["level"] == "good" for a in data["alerts"])


@pytest.mark.asyncio
async def test_build_overview_empty_lead_curve_and_no_alert_branches(monkeypatch):
    conn = overview_conn()
    conn.fetchrow.side_effect = [
        {"gross": 0, "refunds": 0},
        {"bookings": 0, "tickets": 0, "amount": 0, "buyers": 0},
        {"gross": 0, "refunds": 0},
        {"bookings": 0, "tickets": 0, "amount": 0, "buyers": 0},
        {"avg": None, "n": 0},
    ]
    conn.fetchval.side_effect = [0, 0]
    conn.fetch.side_effect = [[], [], [], [], [], [], [], [], [], []]
    data = await ma.build_overview(conn, None, None, D_FROM, D_TO, has_org=False)
    assert data["scope"] == "all organizations"
    assert data["has_organization"] is False
    assert data["customers"]["repeat_rate_pct"] == 0.0
    assert data["customers"]["cross_category_pct"] == 0.0
    assert data["lead_time"]["avg_days"] is None
    assert data["lead_time"]["median_days"] is None
    assert all(x["pct_sold"] == 0.0 for x in data["sales_curve"])
    assert data["alerts"] == []


@pytest.mark.asyncio
async def test_build_overview_weekday_average_without_weak_day_and_no_event_metrics():
    conn = overview_conn()
    conn.fetchrow.side_effect = [
        {"gross": 100, "refunds": 0},
        {"bookings": 3, "tickets": 30, "amount": 300, "buyers": 3},
        {"gross": 100, "refunds": 0},
        {"bookings": 3, "tickets": 30, "amount": 300, "buyers": 3},
        {"avg": None, "n": 0},
    ]
    conn.fetchval.side_effect = [0, 0]
    times = [
        datetime(2026, 11, 11, 10, tzinfo=timezone.utc),
        datetime(2026, 11, 12, 14, tzinfo=timezone.utc),
        datetime(2026, 11, 13, 18, tzinfo=timezone.utc),
    ]
    shows = [
        row(
            id=str(i),
            start_time=t,
            status="published",
            dynamic_pricing=False,
            base_price=100,
            event_id=EVENT_ID,
            title="Same",
            event_type="movie",
            venue="V",
            screen="S",
            capacity=100,
            sold=10,
            revenue=100,
            tickets=10,
        )
        for i, t in enumerate(times)
    ]
    conn.fetch.side_effect = [
        [row(id=EVENT_ID, title="Same", event_type="movie")],
        [],
        [],
        shows,
        [],
        [],
        [
            row(
                id=EVENT_ID,
                title="Same",
                event_type="movie",
                revenue=0,
                gross=0,
                paid=0,
                tickets=0,
                rating=None,
                reviews=0,
                wishlisted=0,
            )
        ],
        [],
        [],
        [],
    ]
    data = await ma.build_overview(conn, MANAGER_ID, None, D_FROM, D_TO)
    assert data["alerts"] == []
    assert data["summary"]["shows_in_period"] == 3


@pytest.mark.asyncio
async def test_build_event_detail_populated_and_empty_rating_paths():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "id": EVENT_ID,
            "title": "Alpha",
            "event_type": "movie",
            "status": "published",
            "poster_url": "poster.jpg",
            "language": "English",
            "genre": "Drama",
            "duration_minutes": 120,
        }
    )
    past = datetime.now(timezone.utc) - timedelta(days=1)
    future = datetime.now(timezone.utc) + timedelta(days=1)
    conn.fetch = AsyncMock()
    conn.fetchval = AsyncMock()
    conn.fetch.side_effect = [
        [
            row(
                id=SHOW1,
                start_time=past,
                status="published",
                dynamic_pricing=True,
                base_price=100,
                venue="V1",
                screen="S1",
                capacity=100,
                sold=50,
                revenue=400,
                gross=500,
                refunds=100,
                paid_amount=450,
                tickets=5,
                cancelled=1,
                rating=8.5,
                rating_count=4,
            ),
            row(
                id=SHOW2,
                start_time=future,
                status="published",
                dynamic_pricing=False,
                base_price=80,
                venue="V2",
                screen="S2",
                capacity=0,
                sold=0,
                revenue=0,
                gross=0,
                refunds=0,
                paid_amount=0,
                tickets=0,
                cancelled=0,
                rating=None,
                rating_count=0,
            ),
        ],
        [row(score=10, n=2), row(score=8, n=3), row(score=1, n=1)],
        [
            row(
                rating=9,
                headline="Great",
                content="Excellent",
                at=datetime(2026, 11, 15, tzinfo=timezone.utc),
                author="A",
            ),
            row(rating=7, headline="Okay", content="Fine", at=None, author="B"),
        ],
    ]
    conn.fetchval.side_effect = [8.2, 4]

    data = await ma.build_event_detail(conn, MANAGER_ID, EVENT_ID, D_FROM, D_TO)
    assert data["event"]["id"] == EVENT_ID
    assert len(data["shows"]) == 2
    assert data["shows"][0]["avg_ticket_price"] == 90.0
    assert data["shows"][0]["occupancy"] == 50.0
    assert data["shows"][1]["avg_ticket_price"] is None
    assert data["shows"][1]["occupancy"] == 0.0
    assert data["totals"]["dynamic_shows"] == 1
    assert data["totals"]["fixed_shows"] == 1
    assert data["best_show_id"] == SHOW1
    assert data["ratings"]["average"] == 8.2
    assert data["ratings"]["count"] == 6
    assert data["ratings"]["distribution"][0] == {"score": 10, "count": 2}
    assert data["latest_reviews"][0]["at"] is not None
    assert data["latest_reviews"][1]["at"] is None
    assert data["wishlisted"] == 4


@pytest.mark.asyncio
async def test_build_event_detail_no_event_returns_none():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    conn.fetch = AsyncMock()
    conn.fetchval = AsyncMock()
    assert await ma.build_event_detail(conn, MANAGER_ID, EVENT_ID, D_FROM, D_TO) is None
    conn.fetch.assert_not_awaited()
    conn.fetchval.assert_not_awaited()


@pytest.mark.asyncio
async def test_transfer_counts_all_statuses_and_zero_rows():
    conn = MagicMock()
    conn.fetch = AsyncMock(
        return_value=[
            row(status="pending", count=2),
            row(status="accepted", count=3),
            row(status="declined", count=1),
            row(status="cancelled", count=4),
            row(status="expired", count=5),
        ]
    )
    result = await ma.transfer_counts(conn, MANAGER_ID, EVENT_ID, D_FROM, D_TO)
    assert result == {
        "total": 15,
        "statuses": {
            "pending": 2,
            "accepted": 3,
            "declined": 1,
            "cancelled": 4,
            "expired": 5,
        },
    }

    conn.fetch.return_value = []
    result = await ma.transfer_counts(conn, None, None, D_FROM, D_TO)
    assert result["total"] == 0
    assert all(v == 0 for v in result["statuses"].values())
