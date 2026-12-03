"""Unit tests for backend/services/dynamic_pricing.py."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from services.dynamic_pricing import (
    IST,
    MAX_MULTIPLIER,
    MIN_MULTIPLIER,
    NO_CHANGE,
    apply_multiplier,
    compute_multiplier,
    get_show_pricing,
    pricing_summary,
)


def _utc_from_ist(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=IST).astimezone(timezone.utc)


def test_compute_multiplier_demand_thresholds():
    # Monday 10:00 AM IST -> off-peak for movie unless concert; use concert within 3 days (no early-bird, no last-minute, no peak/off-peak)
    now = _utc_from_ist(2026, 12, 7, 10, 0)  # Monday
    start = now + timedelta(days=3)

    # Zero total seats guard
    m, reasons = compute_multiplier(start, 0, 0, now=now, event_type="concert")
    assert m == Decimal("1.00")
    assert reasons == []

    # Just below 50% (49/100)
    m, reasons = compute_multiplier(start, 49, 100, now=now, event_type="concert")
    assert m == Decimal("1.00")
    assert reasons == []

    # Exact 50% boundary (50/100 -> +0.10 Filling fast)
    m, reasons = compute_multiplier(start, 50, 100, now=now, event_type="concert")
    assert m == Decimal("1.10")
    assert reasons == ["Filling fast"]

    # Just below 80% (79/100 -> still Filling fast)
    m, reasons = compute_multiplier(start, 79, 100, now=now, event_type="concert")
    assert m == Decimal("1.10")
    assert reasons == ["Filling fast"]

    # Exact 80% boundary (80/100 -> +0.25 High demand)
    m, reasons = compute_multiplier(start, 80, 100, now=now, event_type="concert")
    assert m == Decimal("1.25")
    assert reasons == ["High demand"]


def test_compute_multiplier_time_to_show_and_event_types():
    # Monday 10:00 AM IST, 0 sold
    now = _utc_from_ist(2026, 12, 7, 10, 0)
    far_start = now + timedelta(days=8)

    # Early-bird applies to concert/theatre/other, NOT movie
    m_concert, r_concert = compute_multiplier(far_start, 0, 100, now=now, event_type="concert")
    assert m_concert == Decimal("0.90")
    assert r_concert == ["Early-bird"]

    m_theatre, r_theatre = compute_multiplier(far_start, 0, 100, now=now, event_type="theatre")
    assert m_theatre == Decimal("0.90")
    assert r_theatre == ["Early-bird"]

    # Movie at Monday 10:00 AM IST gets Off-peak (-0.10), NOT Early-bird
    m_movie, r_movie = compute_multiplier(far_start, 0, 100, now=now, event_type="movie")
    assert m_movie == Decimal("0.90")
    assert r_movie == ["Off-peak"]

    # Exact 7 days boundary (> 7 days required for early-bird)
    exact_7d = now + timedelta(days=7)
    m_7d, r_7d = compute_multiplier(exact_7d, 0, 100, now=now, event_type="concert")
    assert m_7d == Decimal("1.00")
    assert r_7d == []

    # Last-minute exact boundaries: 0 <= time_left <= 24h
    exact_24h = now + timedelta(hours=24)
    m_24h, r_24h = compute_multiplier(exact_24h, 0, 100, now=now, event_type="concert")
    assert m_24h == Decimal("1.15")
    assert r_24h == ["Last-minute"]

    # Past show (< 0) should NOT trigger Last-minute
    past = now - timedelta(minutes=1)
    m_past, r_past = compute_multiplier(past, 0, 100, now=now, event_type="concert")
    assert m_past == Decimal("1.00")
    assert r_past == []


def test_compute_multiplier_peak_offpeak_and_clamping():
    # Friday (weekday=4) at 17:00 IST -> Peak time (+0.10)
    fri_5pm = _utc_from_ist(2026, 12, 11, 17, 0)
    now = fri_5pm - timedelta(days=2)
    m_peak, r_peak = compute_multiplier(fri_5pm, 0, 100, now=now, event_type="movie")
    assert m_peak == Decimal("1.10")
    assert r_peak == ["Peak time"]

    # Friday at 16:59 IST -> Off-peak movie (-0.10)
    fri_459pm = _utc_from_ist(2026, 12, 11, 16, 59)
    m_off, r_off = compute_multiplier(fri_459pm, 0, 100, now=now, event_type="movie")
    assert m_off == Decimal("0.90")
    assert r_off == ["Off-peak"]

    # Clamped at MAX_MULTIPLIER (1.50): High demand (+0.25) + Last-minute (+0.15) + Peak (+0.10) = 1.50
    # Add naive datetime check too
    sat_6pm = _utc_from_ist(2026, 12, 12, 18, 0)
    m_max, r_max = compute_multiplier(
        sat_6pm.replace(tzinfo=None),
        90,
        100,
        now=sat_6pm - timedelta(hours=2),
        event_type="concert",
    )
    assert m_max == MAX_MULTIPLIER
    assert set(r_max) == {"High demand", "Last-minute", "Peak time"}

    # Clamped at MIN_MULTIPLIER (0.80)
    assert MIN_MULTIPLIER == Decimal("0.80")


def test_apply_multiplier_and_pricing_summary():
    assert apply_multiplier("199.00", Decimal("1.15")) == Decimal("228.85")
    assert apply_multiplier(100, Decimal("0.805")) == Decimal("80.50")

    disabled = pricing_summary(datetime.now(timezone.utc), 50, 100, enabled=False)
    assert disabled == NO_CHANGE

    # Enabled summary
    now = _utc_from_ist(2026, 12, 7, 10, 0)
    future_tue = _utc_from_ist(2026, 12, 8, 20, 0)  # Tuesday 8pm IST -> no peak/offpeak
    summary = pricing_summary(
        future_tue,
        50,
        100,
        enabled=True,
        event_type="concert",
    )
    assert summary["dynamic"] is True
    assert summary["multiplier"] >= Decimal("1.00")
    assert isinstance(summary["change_pct"], int)
    assert now < future_tue


@pytest.mark.asyncio
async def test_get_show_pricing_db_paths():
    conn = AsyncMock()
    conn.fetchrow.return_value = None
    assert await get_show_pricing(conn, "11111111-1111-1111-1111-111111111111") == NO_CHANGE

    conn.fetchrow.return_value = {
        "start_time": datetime.now(timezone.utc) + timedelta(days=3),
        "dynamic_pricing": True,
        "event_type": "concert",
        "total_seats": 100,
        "sold_seats": 85,
    }
    res = await get_show_pricing(conn, "11111111-1111-1111-1111-111111111111")
    assert res["dynamic"] is True
    assert res["multiplier"] >= Decimal("1.25")
