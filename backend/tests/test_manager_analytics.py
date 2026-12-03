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


@pytest.mark.parametrize("start,end,message", [
    (date(2026, 9, 1), None, "Give both start and end dates"),
    (None, date(2026, 9, 1), "Give both start and end dates"),
    (date(2026, 9, 30), date(2026, 9, 1), "End date must be on or after start date"),
    (date(2023, 1, 1), date(2026, 1, 1), "Date range can be at most 2 years"),
])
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
        await manager_analytics(days=30, start=None, end=None, event_id=None,
                                user=make_user(["manager"]), conn=conn)
    owner = build.await_args.args[1]
    assert owner == MANAGER_ID
    assert build.await_args.kwargs["has_org"] is True


@pytest.mark.asyncio
async def test_admin_sees_all_organizations():
    conn = empty_conn()
    with patch("routers.manager_analytics.build_overview", new=AsyncMock(return_value={})) as build:
        await manager_analytics(days=30, start=None, end=None, event_id=None,
                                user=make_user(["manager", "admin"]), conn=conn)
    assert build.await_args.args[1] is None  # no owner filter
    conn.fetchval.assert_not_awaited()       # admins skip the organization lookup


@pytest.mark.asyncio
async def test_manager_without_organization_is_flagged():
    conn = empty_conn(has_org=False)
    with patch("routers.manager_analytics.build_overview", new=AsyncMock(return_value={})) as build:
        await manager_analytics(days=30, start=None, end=None, event_id=None,
                                user=make_user(["manager"]), conn=conn)
    assert build.await_args.kwargs["has_org"] is False


@pytest.mark.asyncio
async def test_invalid_event_id_is_rejected():
    with pytest.raises(HTTPException) as exc:
        await manager_analytics(days=30, start=None, end=None, event_id="not-a-uuid",
                                user=make_user(["manager"]), conn=empty_conn())
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_bad_custom_range_returns_400():
    with pytest.raises(HTTPException) as exc:
        await manager_analytics(days=30, start=date(2026, 9, 30), end=date(2026, 9, 1), event_id=None,
                                user=make_user(["manager"]), conn=empty_conn())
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
    assert data["range"] == {"start": "2026-11-11", "end": "2026-11-17", "days": 7,
                             "previous_start": "2026-11-04", "previous_end": "2026-11-10"}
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
        await event_analytics(event_id="nope", days=30, start=None, end=None,
                              user=make_user(["manager"]), conn=empty_conn())
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_event_of_another_organization_is_404():
    conn = empty_conn()
    conn.fetchrow = AsyncMock(return_value=None)  # event not visible to this manager
    with pytest.raises(HTTPException) as exc:
        await event_analytics(event_id=EVENT_ID, days=30, start=None, end=None,
                              user=make_user(["manager"]), conn=conn)
    assert exc.value.status_code == 404
    assert conn.fetchrow.await_args.args[1:] == (MANAGER_ID, EVENT_ID)


@pytest.mark.asyncio
async def test_event_detail_returned_for_own_event():
    detail = {"event": {"id": EVENT_ID}}
    with patch("routers.manager_analytics.build_event_detail", new=AsyncMock(return_value=detail)) as build:
        result = await event_analytics(event_id=EVENT_ID, days=30, start=None, end=None,
                                       user=make_user(["manager"]), conn=empty_conn())
    assert result == detail
    assert build.await_args.args[1:3] == (MANAGER_ID, EVENT_ID)


@pytest.mark.asyncio
async def test_overview_rich_calculations_slots_leads_and_alerts():
    from datetime import datetime, timedelta, timezone
    from services.manager_analytics import IST

    now = datetime.now(timezone.utc)
    ev1 = "33333333-3333-3333-3333-333333333333"
    ev2 = "44444444-4444-4444-4444-444444444444"
    d_from, d_to = date(2026, 11, 1), date(2026, 11, 10)

    def ist_dt(day: date, hour: int) -> datetime:
        return datetime(day.year, day.month, day.day, hour, 30, tzinfo=IST)

    # Boundaries around IST hours 12 (morning->afternoon), 17 (afternoon->evening), 21 (evening->night)
    # Mix played past shows (<= now) and upcoming hot/slow shows (> now)
    show_rows = [
        # Past played in period: Mon 11:30 IST (morning), dynamic
        {
            "id": "s1", "start_time": ist_dt(date(2026, 11, 2), 11), "status": "scheduled",
            "dynamic_pricing": True, "base_price": 250, "event_id": ev1, "title": "Rock Night",
            "event_type": "concert", "venue": "Dome", "screen": "Main",
            "capacity": 100, "sold": 50, "revenue": 10000, "tickets": 50,
        },
        # Past played in period: Tue 12:30 IST (afternoon boundary), fixed
        {
            "id": "s2", "start_time": ist_dt(date(2026, 11, 3), 12), "status": "scheduled",
            "dynamic_pricing": False, "base_price": 200, "event_id": ev2, "title": "Indie Play",
            "event_type": "theatre", "venue": "Hall", "screen": "B",
            "capacity": 100, "sold": 10, "revenue": 2000, "tickets": 10,
        },
        # Past played in period: Wed 17:30 IST (evening boundary), fixed
        {
            "id": "s3", "start_time": ist_dt(date(2026, 11, 4), 17), "status": "scheduled",
            "dynamic_pricing": False, "base_price": 200, "event_id": ev1, "title": "Rock Night",
            "event_type": "concert", "venue": "Dome", "screen": "Main",
            "capacity": 100, "sold": 80, "revenue": 8000, "tickets": 40,
        },
        # Past played in period: Thu 21:30 IST (night boundary), dynamic
        {
            "id": "s4", "start_time": ist_dt(date(2026, 11, 5), 21), "status": "scheduled",
            "dynamic_pricing": True, "base_price": 300, "event_id": ev1, "title": "Rock Night",
            "event_type": "concert", "venue": "Dome", "screen": "Main",
            "capacity": 100, "sold": 2, "revenue": 300, "tickets": 1,
        },
        # Upcoming hot show (>80%, not dynamic) + upcoming slow show (<25% within 72h)
        {
            "id": "s5", "start_time": now + timedelta(hours=24), "status": "scheduled",
            "dynamic_pricing": False, "base_price": 400, "event_id": ev1, "title": "Rock Finale",
            "event_type": "concert", "venue": "Dome", "screen": "Main",
            "capacity": 100, "sold": 85, "revenue": 34000, "tickets": 85,
        },
        {
            "id": "s6", "start_time": now + timedelta(hours=48), "status": "scheduled",
            "dynamic_pricing": True, "base_price": 200, "event_id": ev2, "title": "Slow Show",
            "event_type": "theatre", "venue": "Hall", "screen": "A",
            "capacity": 100, "sold": 10, "revenue": 2000, "tickets": 10,
        },
    ]

    conn = MagicMock()
    conn.fetchrow = AsyncMock(side_effect=[
        {"gross": 25000, "refunds": 5000},     # curr rev -> net=20000
        {"bookings": 10, "tickets": 101, "amount": 20200, "buyers": 4},  # curr tix
        {"gross": 10000, "refunds": 0},        # prev rev -> prev_net=10000 (+100%)
        {"bookings": 5, "tickets": 50, "amount": 10000, "buyers": 3},
        {"avg": 8.4, "n": 12},                 # rating
    ])
    conn.fetchval = AsyncMock(side_effect=[
        2,   # cancelled_in_period
        19,  # wishlisted
    ])
    conn.fetch = AsyncMock(side_effect=[
        [{"id": ev1, "title": "Rock Night", "event_type": "concert"},
         {"id": ev2, "title": "Indie Play", "event_type": "theatre"}],          # my_events
        [{"status": "confirmed", "n": 8}, {"status": "cancelled", "n": 2}, {"status": "expired", "n": 3}],  # outcomes (started=13, exp/started >=0.15)
        [{"status": "confirmed", "n": 9}, {"status": "cancelled", "n": 1}],     # prev_outcomes
        show_rows,                                                              # show_rows
        [{"day": date(2026, 11, 2), "revenue": 10000}, {"day": date(2026, 11, 3), "revenue": 10000}],  # rev_days
        [{"day": date(2026, 11, 2), "tickets": 60}],                            # tix_days
        [
            {"id": ev1, "title": "Rock Night", "event_type": "concert", "revenue": 18300, "gross": 23300, "paid": 18300, "tickets": 91, "rating": 8.5, "reviews": 8, "wishlisted": 12},
            {"id": ev2, "title": "Indie Play", "event_type": "theatre", "revenue": 1700, "gross": 1700, "paid": 1900, "tickets": 10, "rating": 7.0, "reviews": 4, "wishlisted": 7},
        ],                                                                      # ev_rows
        [{"days": 0.5, "t": 2}, {"days": 2.0, "t": 3}, {"days": 5.0, "t": 5}, {"days": 10.0, "t": 1}, {"days": 20.0, "t": 4}],  # lead_rows
        [{"days": 22.0, "t": 4}, {"days": 4.0, "t": 6}],                       # curve_rows
        [
            {"user_id": "u1", "first_day": date(2026, 11, 2), "in_period": 2, "before_period": 0, "types": ["concert", "theatre"]},
            {"user_id": "u2", "first_day": date(2026, 10, 1), "in_period": 1, "before_period": 1, "types": ["concert"]},
        ],                                                                      # cust_rows
    ])

    res = await build_overview(conn, MANAGER_ID, None, d_from, d_to, has_org=True)
    assert res["summary"]["revenue"] == 20000.0
    assert res["summary"]["gross_revenue"] == 25000.0
    assert res["summary"]["refunds"] == 5000.0
    assert res["summary"]["revenue_change_pct"] == 100.0
    assert res["summary"]["tickets_sold"] == 101
    assert res["summary"]["tickets_change_pct"] == 102.0
    assert res["summary"]["avg_order_value"] == 2020.0
    assert res["summary"]["avg_group_size"] == 10.1
    assert res["summary"]["avg_ticket_price"] == 200.0
    assert res["summary"]["occupancy_pct"] == 35.5
    assert res["summary"]["cancellations"] == 2
    assert res["summary"]["cancellation_rate_pct"] == 20.0
    assert res["summary"]["avg_rating"] == 8.4
    assert res["summary"]["wishlisted"] == 19

    # Verify exact time slot cutoffs: 11->morning, 12->afternoon, 17->evening, 21->night
    slots = {s["slot"]: s for s in res["by_time_slot"]}
    assert slots["Morning (before 12)"]["tickets"] == 50
    assert slots["Afternoon (12–5)"]["tickets"] == 10
    assert slots["Evening (5–9)"]["tickets"] == 40
    assert slots["Night (after 9)"]["tickets"] == 1

    # Dynamic vs fixed comparison
    assert res["pricing_comparison"]["dynamic"]["shows"] == 2
    assert res["pricing_comparison"]["dynamic"]["tickets"] == 51
    assert res["pricing_comparison"]["fixed"]["shows"] == 2
    assert res["pricing_comparison"]["fixed"]["tickets"] == 50

    # Lead time buckets + median + sales curve
    buckets = {b["label"]: b for b in res["lead_time"]["buckets"]}
    assert buckets["Same day"]["tickets"] == 2
    assert buckets["1–2 days"]["tickets"] == 3
    assert buckets["3–7 days"]["tickets"] == 5
    assert buckets["8–14 days"]["tickets"] == 1
    assert buckets["15+ days"]["tickets"] == 4
    assert res["lead_time"]["avg_days"] == 7.5
    assert res["lead_time"]["median_days"] == 5.0
    curve = {c["days_before"]: c["pct_sold"] for c in res["sales_curve"]}
    assert curve[21] == 40.0 and curve[3] == 100.0

    # Customers new/returning/repeat/cross-category
    assert res["customers"]["buyers"] == 2
    assert res["customers"]["new"] == 1
    assert res["customers"]["returning"] == 1
    assert res["customers"]["repeat_rate_pct"] == 50.0
    assert res["customers"]["top_combos"] == [{"combo": "Concert + Theatre", "customers": 1}]

    # Smart alerts triggered: hot dynamic prompt, slow show, revenue up, cancellations rose, expired abandoned, worst weekday, top earner
    alert_texts = "\n".join(a["text"] for a in res["alerts"])
    assert "Rock Finale" in alert_texts and "dynamic pricing" in alert_texts
    assert "Slow Show" in alert_texts
    assert "Revenue is up 100.0%" in alert_texts
    assert "abandoned at payment" in alert_texts


@pytest.mark.asyncio
async def test_build_event_detail_metrics_and_distribution():
    from datetime import datetime, timedelta, timezone
    from services.manager_analytics import build_event_detail

    now = datetime.now(timezone.utc)
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={
        "id": EVENT_ID, "title": "Rock Night", "event_type": "concert", "status": "published",
        "poster_url": "p.jpg", "language": "English", "genre": "Rock", "duration_minutes": 150,
    })
    conn.fetchval = AsyncMock(side_effect=[8.6, 25])  # avg rating, wishlisted
    conn.fetch = AsyncMock(side_effect=[
        [
            {"id": "s-past-1", "start_time": now - timedelta(days=2), "status": "completed", "dynamic_pricing": True,
             "base_price": 500, "venue": "Dome", "screen": "Main", "capacity": 100, "sold": 90,
             "revenue": 40000, "gross": 45000, "refunds": 5000, "paid_amount": 40000, "tickets": 80, "cancelled": 2,
             "rating": 9.0, "rating_count": 5},
            {"id": "s-up-2", "start_time": now + timedelta(days=2), "status": "scheduled", "dynamic_pricing": False,
             "base_price": 300, "venue": "Hall", "screen": "S2", "capacity": 0, "sold": 0,
             "revenue": 0, "gross": 0, "refunds": 0, "paid_amount": 0, "tickets": 0, "cancelled": 0,
             "rating": None, "rating_count": 0},
        ],
        [{"score": 9, "n": 4}, {"score": 7, "n": 1}],
        [{"rating": 9.0, "headline": "Fire", "content": "Loved it", "author": "Asha", "at": now}],
    ])
    detail = await build_event_detail(conn, MANAGER_ID, EVENT_ID, date(2026, 11, 1), date(2026, 11, 10))
    assert detail["best_show_id"] == "s-past-1"
    assert detail["totals"] == {
        "gross_revenue": 45000.0, "refunds": 5000.0, "revenue": 40000.0,
        "tickets": 80, "dynamic_shows": 1, "fixed_shows": 1,
    }
    assert detail["shows"][0]["avg_ticket_price"] == 500.0
    assert detail["shows"][0]["occupancy"] == 90.0
    assert detail["shows"][1]["avg_ticket_price"] is None
    assert detail["ratings"]["average"] == 8.6
    assert detail["ratings"]["count"] == 5
    assert detail["ratings"]["distribution"][1] == {"score": 9, "count": 4}
    assert detail["wishlisted"] == 25


@pytest.mark.asyncio
async def test_analytics_boundaries_event_filter_and_transfer_counts():
    from datetime import datetime, timezone
    from services.manager_analytics import build_event_detail, transfer_counts

    # Boundary: exact 730 days succeeds, 731 fails; start == end succeeds
    d0 = date(2024, 1, 1)
    assert resolve_range(30, d0, d0) == (d0, d0)
    assert resolve_range(30, d0, date(2025, 12, 31)) == (d0, date(2025, 12, 31))
    with pytest.raises(ValueError, match="2 years"):
        resolve_range(30, d0, date(2026, 1, 1))

    assert _pct_change(0, 100) == -100.0
    assert _pct_change(100, -50) == -300.0

    # No org -> short circuits cleanly
    c_no_org = empty_conn(has_org=False)
    empty_ov = await build_overview(c_no_org, MANAGER_ID, None, date(2026, 11, 1), date(2026, 11, 5), has_org=False)
    assert empty_ov["summary"]["revenue"] == 0.0
    assert empty_ov["summary"]["occupancy_pct"] is None
    assert empty_ov["events"] == []
    assert empty_ov["has_organization"] is False

    # build_event_detail 404 returns None
    c_404 = MagicMock()
    c_404.fetchrow = AsyncMock(return_value=None)
    assert await build_event_detail(c_404, MANAGER_ID, EVENT_ID, date(2026, 11, 1), date(2026, 11, 5)) is None

    # transfer_counts mapping with and without event_id
    c_tr = MagicMock()
    c_tr.fetch = AsyncMock(return_value=[
        {"status": "accepted", "count": 4},
        {"status": "pending", "count": 2},
    ])
    tr_out = await transfer_counts(c_tr, MANAGER_ID, EVENT_ID, date(2026, 11, 1), date(2026, 11, 5))
    assert tr_out == {
        "total": 6,
        "statuses": {"pending": 2, "accepted": 4, "declined": 0, "cancelled": 0, "expired": 0},
    }

    # build_overview with prev refunds & zero prev tix & empty outcomes
    c_ov = MagicMock()
    c_ov.fetchrow = AsyncMock(side_effect=[
        {"gross": 12000, "refunds": 2000},   # net=10000
        {"bookings": 4, "tickets": 8, "amount": 8000, "buyers": 2},
        {"gross": 6000, "refunds": 1000},    # prev net=5000 -> +100%
        {"bookings": 0, "tickets": 0, "amount": 0, "buyers": 0},
        {"avg": None, "n": 0},
    ])
    c_ov.fetchval = AsyncMock(side_effect=[0, 0])
    c_ov.fetch = AsyncMock(side_effect=[
        [{"id": EVENT_ID, "title": "Solo", "event_type": "movie"}],
        [],
        [],
        [{"id": "s1", "start_time": datetime(2026, 11, 2, 6, 30, tzinfo=timezone.utc),  # 12:00 IST (Afternoon exact boundary)
          "status": "scheduled", "dynamic_pricing": False, "base_price": 100, "event_id": EVENT_ID,
          "title": "Solo", "event_type": "movie", "venue": "V", "screen": "S1", "capacity": 100,
          "sold": 8, "revenue": 800, "tickets": 8}],
        [],
        [],
        [],
        [],
        [],
        [],
    ])
    ov = await build_overview(c_ov, MANAGER_ID, EVENT_ID, date(2026, 11, 1), date(2026, 11, 3), has_org=True)
    assert ov["summary"]["revenue_change_pct"] == 100.0
    assert ov["summary"]["tickets_change_pct"] is None
    assert ov["summary"]["avg_rating"] is None
    assert ov["summary"]["avg_ticket_price"] == 1000.0
    assert ov["summary"]["occupancy_pct"] == 8.0
    assert ov["pricing_comparison"]["fixed"] == {
        "shows": 1, "tickets": 8, "revenue": 800.0, "occupancy": 8.0, "avg_ticket_price": 100.0,
    }
    assert ov["pricing_comparison"]["dynamic"] == {
        "shows": 0, "tickets": 0, "revenue": 0.0, "occupancy": 0.0, "avg_ticket_price": 0.0,
    }
    slots = {s["slot"]: s for s in ov["by_time_slot"]}
    assert slots["Afternoon (12–5)"] == {"slot": "Afternoon (12–5)", "tickets": 8, "revenue": 800.0}
    assert slots["Morning (before 12)"] == {"slot": "Morning (before 12)", "tickets": 0, "revenue": 0.0}
    assert [w["day"] for w in ov["by_weekday"]] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert ov["by_weekday"][0] == {"day": "Mon", "tickets": 8, "revenue": 800.0}
    assert ov["by_weekday"][1] == {"day": "Tue", "tickets": 0, "revenue": 0.0}
