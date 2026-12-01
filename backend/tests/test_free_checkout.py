from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from services import free_checkout

BOOKING_ID = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc"
USER_ID = "270baccb-3b2a-45ae-a3ad-75aa64426d66"


@pytest.fixture
def checkout(monkeypatch):
    conn = AsyncMock()
    conn.fetchrow.return_value = {
        "status": "pending",
        "total_amount": Decimal("0.00"),
        "show_id": "show-id",
        "show_open": True,
        "show_terms": None,
        "event_terms": None,
    }
    conn.fetch.return_value = [{"id": "seat-id", "held": True}]
    terms = AsyncMock(return_value=True)
    monkeypatch.setattr(free_checkout, "check_terms_acceptance", terms)
    return conn, terms


@pytest.mark.asyncio
async def test_free_checkout_books_held_seats_and_confirms(checkout):
    conn, terms = checkout

    await free_checkout.confirm_free_booking(conn, BOOKING_ID, USER_ID)

    terms.assert_awaited_once()
    seat_update, booking_update = conn.execute.await_args_list
    assert "UPDATE show_seats" in seat_update.args[0]
    assert seat_update.args[1] == ["seat-id"]
    assert "status = 'confirmed'" in booking_update.args[0]


@pytest.mark.asyncio
async def test_free_checkout_confirms_a_reserved_standing_allocation(checkout):
    conn, _ = checkout
    conn.fetch.return_value = []
    conn.fetchval.return_value = True

    await free_checkout.confirm_free_booking(conn, BOOKING_ID, USER_ID)

    conn.execute.assert_awaited_once()
    assert "status = 'confirmed'" in conn.execute.await_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"total_amount": Decimal("0.01")}, 400),
        ({"total_amount": Decimal("-0.01")}, 400),
        ({"status": "cancelled"}, 409),
        ({"show_open": False}, 409),
        (None, 404),
    ],
)
async def test_free_checkout_rejects_ineligible_bookings(checkout, changes, code):
    conn, _ = checkout
    if changes is None:
        conn.fetchrow.return_value = None
    else:
        conn.fetchrow.return_value.update(changes)

    with pytest.raises(HTTPException) as error:
        await free_checkout.confirm_free_booking(conn, BOOKING_ID, USER_ID)

    assert error.value.status_code == code
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("obstacle", ["expired seat", "no allocation", "outdated terms"])
async def test_free_checkout_requires_current_terms_and_inventory(checkout, obstacle):
    conn, terms = checkout
    if obstacle == "expired seat":
        conn.fetch.return_value = [{"id": "seat-id", "held": False}]
    elif obstacle == "no allocation":
        conn.fetch.return_value = []
        conn.fetchval.return_value = False
    else:
        terms.return_value = False

    with pytest.raises(HTTPException) as error:
        await free_checkout.confirm_free_booking(conn, BOOKING_ID, USER_ID)

    assert error.value.status_code == (403 if obstacle == "outdated terms" else 409)
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_retry_does_not_rebook_confirmed_inventory(checkout):
    conn, _ = checkout
    conn.fetchrow.return_value["status"] = "confirmed"

    await free_checkout.confirm_free_booking(conn, BOOKING_ID, USER_ID)

    conn.fetch.assert_not_awaited()
    conn.execute.assert_not_awaited()
