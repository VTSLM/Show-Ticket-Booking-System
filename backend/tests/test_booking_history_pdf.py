from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from database import get_conn
from dependencies import get_current_user
import routers.bookings as bookings_router
from routers.bookings import export_booking_history_pdf, router


CUSTOMER = {
    "id": "44444444-4444-4444-4444-444444444444",
    "roles": ["customer"],
}

BOOKING = {
    "id": "408e08d1-d2f6-4d0f-a9cb-b295f70a7b45",
    "booking_number": "TF-20261202-ABC123",
    "status": "confirmed",
    "total_amount": 1200,
    "created_at": None,
    "event_title": "Sample Event",
    "start_time": None,
    "venue_name": "Sample Venue",
    "city": "Ahmedabad",
    "seat_count": 2,
    "zone_ticket_count": 0,
    "refund_amount": None,
    "refund_status": None,
}

PERIODS = [
    "1_week",
    "1_month",
    "3_months",
    "6_months",
    "1_year",
]

PERIOD_LABELS = {
    "1_week": "1 week",
    "1_month": "1 month",
    "3_months": "3 months",
    "6_months": "6 months",
    "1_year": "1 year",
}


@pytest.mark.asyncio
@pytest.mark.parametrize("period", PERIODS)
async def test_export_filters_current_users_bookings_by_selected_period(
    period, monkeypatch
):
    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=[BOOKING])

    period_labels = []
    original_builder = bookings_router.build_booking_history_pdf

    def capture_period_label(bookings, period_label="selected period"):
        period_labels.append(period_label)
        return original_builder(bookings, period_label=period_label)

    monkeypatch.setattr(
        bookings_router,
        "build_booking_history_pdf",
        capture_period_label,
    )

    response = await export_booking_history_pdf(CUSTOMER, conn, period)

    query, user_id, selected_period = conn.fetch.await_args.args
    assert "WHERE b.user_id = $1::uuid" in query
    assert "b.created_at >= CASE $2::text" in query
    assert user_id == CUSTOMER["id"]
    assert selected_period == period
    for interval in ("1 week", "1 month", "3 months", "6 months", "1 year"):
        assert f"INTERVAL '{interval}'" in query
    assert period_labels == [PERIOD_LABELS[period]]

    assert response.media_type == "application/pdf"
    assert response.headers["content-disposition"] == (
        'attachment; filename="ticketflow-booking-history.pdf"'
    )

    pdf_content = b"".join(
        [chunk async for chunk in response.body_iterator]
    )
    assert pdf_content.startswith(b"%PDF-")


@pytest.mark.asyncio
async def test_export_defaults_to_one_month():
    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=[BOOKING])

    await export_booking_history_pdf(CUSTOMER, conn)

    _, user_id, selected_period = conn.fetch.await_args.args
    assert user_id == CUSTOMER["id"]
    assert selected_period == "1_month"


@pytest.mark.asyncio
async def test_export_returns_404_when_period_has_no_bookings():
    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=[])

    with pytest.raises(HTTPException) as exc_info:
        await export_booking_history_pdf(CUSTOMER, conn, "1_month")

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == (
        "No booking history found for the selected period"
    )
    conn.fetch.assert_awaited_once()


def test_export_rejects_unsupported_period():
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: CUSTOMER
    app.dependency_overrides[get_conn] = lambda: None

    response = TestClient(app).get(
        "/api/bookings/export/pdf?period=2_months"
    )

    assert response.status_code == 422