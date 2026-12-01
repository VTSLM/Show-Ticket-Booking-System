from urllib import response
import uuid

from routers import tickets
from unittest.mock import AsyncMock, MagicMock, Mock
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from database import get_conn
from dependencies import get_current_user
from routers.tickets import (
    router,
    SCANNER_ROLES,
    verify_ticket,
    scan_ticket,
    scan_ticket_by_booking_id,
    TicketScanRequest,
)

SAMPLE_BOOKING_ID = "408e08d1-d2f6-4d0f-a9cb-b295f70a7b45"
SAMPLE_TICKET_ID = "99999999-9999-9999-9999-999999999999"

OWNER_MANAGER = {
    "id": "11111111-1111-1111-1111-111111111111",
    "name": "Show Manager",
    "email": "manager@org.com",
    "roles": ["manager"],
}

OTHER_MANAGER = {
    "id": "22222222-2222-2222-2222-222222222222",
    "name": "Other Manager",
    "email": "other@otherorg.com",
    "roles": ["manager"],
}

ADMIN_USER = {
    "id": "33333333-3333-3333-3333-333333333333",
    "name": "Super Admin",
    "email": "admin@ticketflow.com",
    "roles": ["admin"],
}

CUSTOMER_USER = {
    "id": "44444444-4444-4444-4444-444444444444",
    "name": "Regular Customer",
    "email": "customer@gmail.com",
    "roles": ["customer"],
}


def make_conn(fetch_rows=None, fetchrow_result=None):
    conn = AsyncMock()
    conn.transaction = MagicMock()
    conn.fetch = AsyncMock(return_value=fetch_rows or [])
    conn.fetchrow = AsyncMock(return_value=fetchrow_result)
    return conn


def _make_ticket_row(is_owner=True, is_used=False, status="valid"):
    return {
        "id": SAMPLE_TICKET_ID,
        "booking_id": SAMPLE_BOOKING_ID,
        "status": status,
        "is_used": is_used,
        "event_title": "Inception (Re-release)",
        "start_time": "2026-11-17 08:15:00+00",
        "venue_name": "PVR Icon",
        "screen_name": "Audi 1",
        "user_name": "Rahul Sharma",
        "user_email": "rahul@example.com",
        "is_owner": is_owner,
    }


# ---------------------------------------------------------------------------
# 1. Route Security & Role Checks
# ---------------------------------------------------------------------------

def test_scan_endpoints_require_scanner_roles_dependency():
    """Both scan endpoints must be protected with SCANNER_ROLES (manager, admin)."""
    scan_paths = {"/api/tickets/scan", "/api/tickets/bookings/{booking_id}/scan"}
    found = 0
    for r in router.routes:
        if isinstance(r, APIRoute) and r.path in scan_paths:
            calls = [d.call for d in r.dependant.dependencies]
            assert SCANNER_ROLES in calls, f"{r.path} is missing SCANNER_ROLES dependency"
            found += 1
    assert found == 2


def test_scan_without_token_returns_401():
    """Requests without an Authorization header are rejected with 401."""
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_conn] = lambda: None
    client = TestClient(app)

    res = client.post("/api/tickets/scan", json={"booking_id": SAMPLE_BOOKING_ID})
    assert res.status_code == 401
    assert res.json()["detail"] == "Not authenticated"


def test_scan_with_customer_role_returns_403():
    """Customers attempting to access scan endpoints must receive 403 Forbidden."""
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_conn] = lambda: None
    app.dependency_overrides[get_current_user] = lambda: CUSTOMER_USER
    client = TestClient(app)

    res = client.post("/api/tickets/scan", json={"booking_id": SAMPLE_BOOKING_ID})
    assert res.status_code == 403
    assert "Requires one of roles" in res.json()["detail"]


# ---------------------------------------------------------------------------
# 2. Organization Ownership & Scan Admission
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_manager_of_another_venue_or_organization_gets_404():
    """A manager from another venue or organization must receive 404 (does not confirm ticket existence)."""
    ticket_row = _make_ticket_row(is_owner=False)
    conn = make_conn(fetchrow_result=ticket_row)

    req = TicketScanRequest(booking_id=SAMPLE_BOOKING_ID)
    with pytest.raises(HTTPException) as exc_info:
        await scan_ticket(body=req, current_user=OTHER_MANAGER, conn=conn)

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Ticket not found for this booking"


@pytest.mark.asyncio
async def test_venue_manager_can_scan_and_admit_200():
    """The manager who owns the venue can scan and admit the ticket."""
    ticket_row = _make_ticket_row(is_owner=True, is_used=False, status="valid")
    consumed_row = {
        "id": SAMPLE_TICKET_ID,
        "booking_id": SAMPLE_BOOKING_ID,
        "status": "used",
        "is_used": True,
    }

    conn = make_conn()
    conn.fetchrow = AsyncMock(side_effect=[ticket_row, consumed_row])

    req = TicketScanRequest(qr_data=f"TICKETFLOW:{SAMPLE_BOOKING_ID}")
    result = await scan_ticket(body=req, current_user=OWNER_MANAGER, conn=conn)

    assert result["success"] is True
    assert result["valid"] is True
    assert result["status"] == "used"
    assert result["used"] is True
    assert result["attendee"]["name"] == "Rahul Sharma"
    assert result["attendee"]["email"] == "rahul@example.com"
    assert result["event"]["title"] == "Inception (Re-release)"
    assert "01:45 PM" in result["event"]["start_time"]


@pytest.mark.asyncio
async def test_shows_own_manager_can_scan_and_admit_200():
    """The manager who owns the show's organization can scan and admit the ticket."""
    ticket_row = _make_ticket_row(is_owner=True, is_used=False, status="valid")
    consumed_row = {
        "id": SAMPLE_TICKET_ID,
        "booking_id": SAMPLE_BOOKING_ID,
        "status": "used",
        "is_used": True,
    }

    conn = make_conn()
    conn.fetchrow = AsyncMock(side_effect=[ticket_row, consumed_row])

    req = TicketScanRequest(qr_data=f"TICKETFLOW:{SAMPLE_BOOKING_ID}")
    result = await scan_ticket(body=req, current_user=OWNER_MANAGER, conn=conn)

    assert result["success"] is True
    assert result["valid"] is True
    assert result["status"] == "used"
    assert result["used"] is True
    assert result["attendee"]["name"] == "Rahul Sharma"
    assert result["attendee"]["email"] == "rahul@example.com"
    assert result["event"]["title"] == "Inception (Re-release)"
    assert "01:45 PM" in result["event"]["start_time"]


@pytest.mark.asyncio
async def test_admin_can_scan_any_organizations_ticket_200():
    """Admins bypass organization ownership checks and can scan any show's ticket."""
    ticket_row = _make_ticket_row(is_owner=False, is_used=False, status="valid")
    consumed_row = {
        "id": SAMPLE_TICKET_ID,
        "booking_id": SAMPLE_BOOKING_ID,
        "status": "used",
        "is_used": True,
    }

    conn = make_conn()
    conn.fetchrow = AsyncMock(side_effect=[ticket_row, consumed_row])

    req = TicketScanRequest(booking_id=SAMPLE_BOOKING_ID)
    result = await scan_ticket(body=req, current_user=ADMIN_USER, conn=conn)

    assert result["success"] is True
    assert result["status"] == "used"


@pytest.mark.asyncio
async def test_second_scan_rejects_already_used_ticket_409():
    """Subsequent scan attempts on an already-used ticket must be rejected with 409 Conflict."""
    ticket_row = _make_ticket_row(is_owner=True, is_used=True, status="used")
    conn = make_conn(fetchrow_result=ticket_row)

    req = TicketScanRequest(booking_id=SAMPLE_BOOKING_ID)
    with pytest.raises(HTTPException) as exc_info:
        await scan_ticket(body=req, current_user=OWNER_MANAGER, conn=conn)

    assert exc_info.value.status_code == 409
    assert "already been scanned and used" in exc_info.value.detail
    assert "Duplicate entry is not permitted" in exc_info.value.detail


@pytest.mark.asyncio
async def test_scan_ticket_rejects_cancelled_ticket_400():
    """Cancelled tickets must be rejected with 400 Bad Request."""
    ticket_row = _make_ticket_row(is_owner=True, is_used=False, status="cancelled")
    conn = make_conn(fetchrow_result=ticket_row)

    req = TicketScanRequest(booking_id=SAMPLE_BOOKING_ID)
    with pytest.raises(HTTPException) as exc_info:
        await scan_ticket(body=req, current_user=OWNER_MANAGER, conn=conn)

    assert exc_info.value.status_code == 400
    assert "cancelled" in exc_info.value.detail


@pytest.mark.asyncio
async def test_scan_ticket_by_booking_id_endpoint():
    """Path parameter endpoint /bookings/{booking_id}/scan works with authorization."""
    ticket_row = _make_ticket_row(is_owner=True, is_used=False, status="valid")
    consumed_row = {
        "id": SAMPLE_TICKET_ID,
        "booking_id": SAMPLE_BOOKING_ID,
        "status": "used",
        "is_used": True,
    }

    conn = make_conn()
    conn.fetchrow = AsyncMock(side_effect=[ticket_row, consumed_row])

    result = await scan_ticket_by_booking_id(
        booking_id=SAMPLE_BOOKING_ID,
        current_user=OWNER_MANAGER,
        conn=conn,
    )
    assert result["success"] is True
    assert result["used"] is True
    assert result["status"] == "used"


# ---------------------------------------------------------------------------
# 3. Public Verify Endpoint (Strictly GET & Minimal - No PII)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_public_verify_returns_minimal_info_without_name_or_email():
    """Public GET verify must be minimal and never return attendee name or email."""
    conn = make_conn(fetchrow_result={
        "id": SAMPLE_TICKET_ID,
        "status": "valid",
        "is_used": False,
    })

    result = await verify_ticket(booking_id=SAMPLE_BOOKING_ID, conn=conn)

    assert result["valid"] is True
    assert result["used"] is False
    assert result["status"] == "valid"
    assert "ready for entry" in result["message"]
    # The public check needs no internal ids
    assert "ticket_id" not in result

    # Verify no PII leak in public response
    assert "name" not in result
    assert "email" not in result
    assert "attendee" not in result
    assert "user_name" not in result
    assert "user_email" not in result


@pytest.mark.asyncio
async def test_verify_ticket_invalid_id_format():
    conn = make_conn()
    result = await verify_ticket(booking_id="not-a-valid-uuid", conn=conn)

    assert result["valid"] is False
    assert "Invalid ticket ID format" in result["message"]


@pytest.mark.asyncio
async def test_verify_ticket_not_found():
    conn = make_conn(fetchrow_result=None)
    result = await verify_ticket(booking_id=SAMPLE_BOOKING_ID, conn=conn)

    assert result["valid"] is False
    assert result["message"] == "Ticket not found"


@pytest.mark.asyncio
async def test_verify_ticket_already_used():
    conn = make_conn(fetchrow_result={
        "id": SAMPLE_TICKET_ID,
        "status": "used",
        "is_used": True,
    })

    result = await verify_ticket(booking_id=SAMPLE_BOOKING_ID, conn=conn)

    assert result["valid"] is False
    assert result["used"] is True
    assert result["status"] == "used"
    assert "already" in result["message"].lower()


@pytest.mark.asyncio
async def test_verify_ticket_cancelled():
    conn = make_conn(fetchrow_result={
        "id": SAMPLE_TICKET_ID,
        "status": "cancelled",
        "is_used": False,
    })

    result = await verify_ticket(booking_id=SAMPLE_BOOKING_ID, conn=conn)

    assert result["valid"] is False
    assert result["status"] == "cancelled"
    assert "cancelled" in result["message"]


# ============================================================
# F06 WHITE-BOX TESTS — MISSING COVERAGE
# ============================================================


@pytest.mark.asyncio
async def test_parse_booking_id_accepts_plain_uuid():
    """F06-WB-01: Plain UUID booking ID is accepted."""
    booking_id = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc"

    result = tickets._parse_booking_id(None, booking_id)

    assert result == booking_id


@pytest.mark.asyncio
async def test_parse_booking_id_accepts_ticketflow_qr():
    """F06-WB-02: TICKETFLOW QR prefix is stripped correctly."""
    booking_id = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc"

    result = tickets._parse_booking_id(
        f"TICKETFLOW:{booking_id}",
        None,
    )

    assert result == booking_id


@pytest.mark.asyncio
async def test_parse_booking_id_rejects_missing_data():
    """F06-WB-03: Missing booking ID and QR data return 400."""
    with pytest.raises(HTTPException) as error:
        tickets._parse_booking_id(None, None)

    assert error.value.status_code == 400
    assert error.value.detail == "Missing booking_id or qr_data in request"


@pytest.mark.asyncio
async def test_parse_booking_id_rejects_invalid_uuid():
    """F06-WB-04: Invalid QR booking ID returns 400."""
    with pytest.raises(HTTPException) as error:
        tickets._parse_booking_id(
            "TICKETFLOW:not-a-valid-uuid",
            None,
        )

    assert error.value.status_code == 400
    assert error.value.detail == "Invalid booking ID format in ticket QR code"


@pytest.mark.asyncio
async def test_get_full_booking_returns_booking():
    """F06-WB-05: Full booking helper converts database row to dict."""
    conn = AsyncMock()

    row = {
        "id": "booking-1",
        "status": "confirmed",
        "total_amount": 450,
        "show_id": "show-1",
        "event_title": "Test Movie",
        "language": "English",
        "genre": "Action",
        "poster_url": "poster.jpg",
        "start_time": "2026-12-01T18:00:00",
        "venue_name": "Test Venue",
        "city": "Ahmedabad",
        "screen_name": "Screen 1",
        "user_name": "Test User",
        "user_email": "test@example.com",
    }

    conn.fetchrow.return_value = row

    result = await tickets._get_full_booking(
        "booking-1",
        "user-1",
        conn,
    )

    assert result == row
    conn.fetchrow.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_full_booking_returns_none_when_missing():
    """F06-WB-06: Missing booking returns None."""
    conn = AsyncMock()
    conn.fetchrow.return_value = None

    result = await tickets._get_full_booking(
        "booking-1",
        "user-1",
        conn,
    )

    assert result is None


@pytest.mark.asyncio
async def test_get_booking_seats_returns_seats_and_zones():
    """F06-WB-07: Booking seats helper returns normal seats and standing zones."""
    conn = AsyncMock()

    conn.fetch.return_value = [
        {
            "row_label": "A",
            "seat_number": 1,
            "seat_type": "regular",
            "price": 250,
        }
    ]

    tickets.transfers.zones_left_on_booking = AsyncMock(
        return_value=[
            {
                "name": "Fan Pit",
                "quantity": 2,
                "unit_price": 500,
            },
            {
                "name": "Empty Zone",
                "quantity": 0,
                "unit_price": 300,
            },
        ]
    )

    result = await tickets._get_booking_seats(
        "booking-1",
        conn,
    )

    assert len(result) == 2

    assert result[0] == {
        "row_label": "A",
        "seat_number": 1,
        "seat_type": "regular",
        "price": 250,
    }

    assert result[1] == {
        "row_label": "Fan Pit",
        "seat_number": " × 2",
        "seat_type": "standing",
        "price": 1000,
    }


@pytest.mark.asyncio
async def test_confirm_and_generate_ticket_rejects_missing_booking():
    """F06-WB-08: Ticket generation rejects an unknown booking."""
    conn = AsyncMock()

    tickets._get_full_booking = AsyncMock(return_value=None)

    user = {"id": "user-1"}

    with pytest.raises(HTTPException) as error:
        await tickets.confirm_and_generate_ticket(
            "booking-1",
            user,
            conn,
        )

    assert error.value.status_code == 404
    assert error.value.detail == "Booking not found"


@pytest.mark.asyncio
async def test_confirm_and_generate_ticket_rejects_unconfirmed_booking():
    """F06-WB-09: Ticket cannot be generated before payment confirmation."""
    conn = AsyncMock()

    tickets._get_full_booking = AsyncMock(
        return_value={
            "status": "pending",
        }
    )

    user = {"id": "user-1"}

    with pytest.raises(HTTPException) as error:
        await tickets.confirm_and_generate_ticket(
            "booking-1",
            user,
            conn,
        )

    assert error.value.status_code == 400
    assert error.value.detail == (
        "Payment not completed yet. Complete payment first."
    )


@pytest.mark.asyncio
async def test_confirm_and_generate_ticket_returns_existing_ticket():
    """F06-WB-10: Existing ticket is not generated twice."""
    conn = AsyncMock()

    tickets._get_full_booking = AsyncMock(
        return_value={
            "status": "confirmed",
        }
    )

    conn.fetchrow.return_value = {
        "id": "existing-ticket-id"
    }

    user = {"id": "user-1"}

    result = await tickets.confirm_and_generate_ticket(
        "booking-1",
        user,
        conn,
    )

    assert result == {
        "message": "Ticket already generated",
        "ticket_id": "existing-ticket-id",
    }


@pytest.mark.asyncio
async def test_confirm_and_generate_ticket_generates_ticket_and_emails(
    monkeypatch,
):
    """F06-WB-11: Confirmed booking generates QR, ticket and email."""
    conn = AsyncMock()

    tickets._get_full_booking = AsyncMock(
        return_value={
            "status": "confirmed",
            "show_id": "show-1",
            "event_title": "Test Movie",
            "venue_name": "Test Venue",
            "city": "Ahmedabad",
            "screen_name": "Screen 1",
            "start_time": "2026-12-01T18:00:00",
            "total_amount": 450,
            "user_name": "Test User",
            "user_email": "test@example.com",
        }
    )

    conn.fetchrow.return_value = None
    conn.fetchval.return_value = "ticket-123"

    tickets.generate_qr_bytes = Mock(return_value="QR_BYTES")
    tickets._get_booking_seats = AsyncMock(
        return_value=[
            {
                "row_label": "A",
                "seat_number": 1,
                "seat_type": "regular",
                "price": 450,
            }
        ]
    )

    tickets.format_show_datetime = Mock(
        return_value="01 Dec 2026, 06:00 PM"
    )

    send_email = AsyncMock()
    monkeypatch.setattr(
        tickets,
        "send_ticket_email",
        send_email,
    )

    result = await tickets.confirm_and_generate_ticket(
        "booking-1",
        {"id": "user-1"},
        conn,
    )

    assert result == {
        "message": "Ticket generated and emailed",
        "ticket_id": "ticket-123",
    }

    tickets.generate_qr_bytes.assert_called_once_with(
        "TICKETFLOW:booking-1"
    )

    send_email.assert_awaited_once()

    email_data = send_email.await_args.args[0]

    assert email_data["ticket_id"] == "ticket-123"
    assert email_data["booking_id"] == "booking-1"
    assert email_data["qr_b64"] == "QR_BYTES"
    assert email_data["event_title"] == "Test Movie"


@pytest.mark.asyncio
async def test_confirm_and_generate_ticket_survives_email_failure(
    monkeypatch,
):
    """F06-WB-12: Email failure is non-fatal after ticket creation."""
    conn = AsyncMock()

    tickets._get_full_booking = AsyncMock(
        return_value={
            "status": "confirmed",
            "show_id": "show-1",
            "event_title": "Test Movie",
            "venue_name": "Test Venue",
            "city": "Ahmedabad",
            "screen_name": "Screen 1",
            "start_time": "2026-12-01T18:00:00",
            "total_amount": 450,
            "user_name": "Test User",
            "user_email": "test@example.com",
        }
    )

    conn.fetchrow.return_value = None
    conn.fetchval.return_value = "ticket-123"

    tickets.generate_qr_bytes = Mock(return_value="QR_BYTES")
    tickets._get_booking_seats = AsyncMock(return_value=[])
    tickets.format_show_datetime = Mock(
        return_value="01 Dec 2026, 06:00 PM"
    )

    monkeypatch.setattr(
        tickets,
        "send_ticket_email",
        AsyncMock(side_effect=Exception("SMTP unavailable")),
    )

    result = await tickets.confirm_and_generate_ticket(
        "booking-1",
        {"id": "user-1"},
        conn,
    )

    assert result["message"] == "Ticket generated and emailed"
    assert result["ticket_id"] == "ticket-123"


@pytest.mark.asyncio
async def test_download_ticket_pdf_rejects_missing_booking():
    """F06-WB-13: PDF endpoint rejects an unknown booking."""
    conn = AsyncMock()

    tickets._get_full_booking = AsyncMock(return_value=None)

    with pytest.raises(HTTPException) as error:
        await tickets.download_ticket_pdf(
            "booking-1",
            {"id": "user-1"},
            conn,
        )

    assert error.value.status_code == 404
    assert error.value.detail == "Booking not found"


@pytest.mark.asyncio
async def test_download_ticket_pdf_rejects_unconfirmed_booking():
    """F06-WB-14: PDF is unavailable before payment confirmation."""
    conn = AsyncMock()

    tickets._get_full_booking = AsyncMock(
        return_value={"status": "pending"}
    )

    with pytest.raises(HTTPException) as error:
        await tickets.download_ticket_pdf(
            "booking-1",
            {"id": "user-1"},
            conn,
        )

    assert error.value.status_code == 403
    assert error.value.detail == (
        "Ticket PDF is only available after payment is complete"
    )


@pytest.mark.asyncio
async def test_download_ticket_pdf_returns_pdf_response():
    """F06-WB-15: Confirmed booking returns an application/pdf response."""
    conn = AsyncMock()

    tickets._get_full_booking = AsyncMock(
        return_value={
            "status": "confirmed",
            "event_title": "Test Movie",
            "venue_name": "Test Venue",
            "screen_name": "Screen 1",
            "start_time": "2026-12-01T18:00:00",
            "total_amount": 450,
            "user_name": "Test User",
        }
    )

    tickets.generate_qr_bytes = Mock(return_value="QR_BYTES")
    tickets._get_booking_seats = AsyncMock(return_value=[])

    tickets.format_show_datetime = Mock(
        return_value="01 Dec 2026, 06:00 PM"
    )

    tickets.build_ticket_pdf = Mock(
        return_value=b"%PDF-test-content"
    )

    response = await tickets.download_ticket_pdf(
        "booking-12345678",
        {"id": "user-1"},
        conn,
    )

    assert response.media_type == "application/pdf"
    assert response.headers["Content-Disposition"].startswith(
    'attachment; filename="ticket_booking-'
    )
    assert response.headers["Content-Disposition"].endswith('.pdf"')

    tickets.generate_qr_bytes.assert_called_once_with(
        "TICKETFLOW:booking-12345678"
    )

    tickets.build_ticket_pdf.assert_called_once()


@pytest.mark.asyncio
async def test_verify_ticket_rejects_invalid_booking_id():
    """F06-WB-16: Ticket verification rejects invalid UUID format."""
    conn = AsyncMock()

    result = await tickets.verify_ticket(
        "not-a-uuid",
        conn,
    )

    assert result == {
        "valid": False,
        "message": "Invalid ticket ID format",
    }

    conn.fetchrow.assert_not_awaited()


@pytest.mark.asyncio
async def test_verify_ticket_returns_not_found():
    """F06-WB-17: Ticket verification returns not found."""
    conn = AsyncMock()
    conn.fetchrow.return_value = None

    booking_id = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc"

    result = await tickets.verify_ticket(
        booking_id,
        conn,
    )

    assert result == {
        "valid": False,
        "message": "Ticket not found",
    }


@pytest.mark.asyncio
async def test_verify_ticket_returns_valid_ticket():
    """F06-WB-18: Valid unused ticket is accepted."""
    conn = AsyncMock()

    conn.fetchrow.return_value = {
        "id": "ticket-1",
        "status": "valid",
        "is_used": False,
    }

    booking_id = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc"

    result = await tickets.verify_ticket(
        booking_id,
        conn,
    )

    assert result == {
        "valid": True,
        "status": "valid",
        "used": False,
        "message": "Ticket is valid and ready for entry",
    }


@pytest.mark.asyncio
async def test_verify_ticket_returns_used_ticket():
    """F06-WB-19: Used ticket is rejected."""
    conn = AsyncMock()

    conn.fetchrow.return_value = {
        "id": "ticket-1",
        "status": "used",
        "is_used": True,
    }

    booking_id = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc"

    result = await tickets.verify_ticket(
        booking_id,
        conn,
    )

    assert result == {
        "valid": False,
        "status": "used",
        "used": True,
        "message": "Ticket has already been scanned and used",
    }


@pytest.mark.asyncio
async def test_verify_ticket_returns_cancelled_ticket():
    """F06-WB-20: Cancelled ticket is rejected."""
    conn = AsyncMock()

    conn.fetchrow.return_value = {
        "id": "ticket-1",
        "status": "cancelled",
        "is_used": False,
    }

    booking_id = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc"

    result = await tickets.verify_ticket(
        booking_id,
        conn,
    )

    assert result == {
        "valid": False,
        "status": "cancelled",
        "used": False,
        "message": "Ticket has been cancelled",
    }


@pytest.mark.asyncio
async def test_scan_ticket_rejects_missing_booking_data():
    """F06-WB-21: Scanner rejects requests without booking ID or QR."""
    conn = AsyncMock()

    with pytest.raises(HTTPException) as error:
        await tickets.scan_ticket(
            tickets.TicketScanRequest(),
            {"id": "manager-1", "roles": ["manager"]},
            conn,
        )

    assert error.value.status_code == 400
    assert error.value.detail == (
        "Missing booking_id or qr_data in request"
    )


@pytest.mark.asyncio
async def test_scan_ticket_rejects_invalid_booking_uuid():
    """F06-WB-22: Scanner rejects invalid booking UUID."""
    conn = AsyncMock()

    with pytest.raises(HTTPException) as error:
        await tickets.scan_ticket(
            tickets.TicketScanRequest(
                booking_id="not-a-uuid"
            ),
            {"id": "manager-1", "roles": ["manager"]},
            conn,
        )

    assert error.value.status_code == 400
    assert error.value.detail == (
        "Invalid booking ID format in ticket QR code"
    )


@pytest.mark.asyncio
async def test_scan_ticket_by_booking_id_rejects_invalid_uuid():
    """F06-WB-23: Booking-ID scanner rejects invalid UUID."""
    conn = AsyncMock()

    with pytest.raises(HTTPException) as error:
        await tickets.scan_ticket_by_booking_id(
            "not-a-uuid",
            {"id": "manager-1", "roles": ["manager"]},
            conn,
        )

    assert error.value.status_code == 400
    assert error.value.detail == "Invalid booking ID format"


@pytest.mark.asyncio
async def test_scan_locked_ticket_returns_404_when_ticket_missing():
    """F06-WB-24: Scanner returns 404 when ticket does not exist."""
    conn = AsyncMock()

    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as error:
        await tickets._scan_locked_ticket(
            "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc",
            {"id": "manager-1", "roles": ["manager"]},
            conn,
        )

    assert error.value.status_code == 404
    assert error.value.detail == "Ticket not found for this booking"


@pytest.mark.asyncio
async def test_scan_locked_ticket_rejects_non_owner():
    """F06-WB-25: Non-admin/non-owner cannot scan the ticket."""
    conn = AsyncMock()

    conn.fetchrow.return_value = {
        "id": "ticket-1",
        "booking_id": "booking-1",
        "status": "valid",
        "is_used": False,
        "is_owner": False,
        "user_name": "Customer",
        "user_email": "customer@example.com",
        "event_title": "Movie",
        "start_time": "2026-12-01T18:00:00",
        "venue_name": "Venue",
        "screen_name": "Screen 1",
    }

    with pytest.raises(HTTPException) as error:
        await tickets._scan_locked_ticket(
            "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc",
            {"id": "manager-1", "roles": ["manager"]},
            conn,
        )

    assert error.value.status_code == 404


@pytest.mark.asyncio
async def test_scan_locked_ticket_rejects_cancelled_ticket():
    """F06-WB-26: Cancelled ticket cannot be scanned."""
    conn = AsyncMock()

    conn.fetchrow.return_value = {
        "id": "ticket-1",
        "booking_id": "booking-1",
        "status": "cancelled",
        "is_used": False,
        "is_owner": True,
    }

    with pytest.raises(HTTPException) as error:
        await tickets._scan_locked_ticket(
            "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc",
            {"id": "manager-1", "roles": ["manager"]},
            conn,
        )

    assert error.value.status_code == 400
    assert error.value.detail == (
        "Ticket has been cancelled and cannot be used for entry"
    )


@pytest.mark.asyncio
async def test_scan_locked_ticket_rejects_already_used_ticket():
    """F06-WB-27: Already-used ticket cannot be scanned again."""
    conn = AsyncMock()

    conn.fetchrow.return_value = {
        "id": "ticket-1",
        "booking_id": "booking-1",
        "status": "used",
        "is_used": True,
        "is_owner": True,
    }

    with pytest.raises(HTTPException) as error:
        await tickets._scan_locked_ticket(
            "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc",
            {"id": "manager-1", "roles": ["manager"]},
            conn,
        )

    assert error.value.status_code == 409
    assert error.value.detail == (
        "Ticket has already been scanned and used. Duplicate entry is not permitted."
    )


@pytest.mark.asyncio
async def test_scan_locked_ticket_rejects_all_transferred_seats():
    """F06-WB-28: Booking with all seats transferred cannot be scanned."""
    conn = AsyncMock()

    conn.fetchrow.return_value = {
        "id": "ticket-1",
        "booking_id": "booking-1",
        "status": "valid",
        "is_used": False,
        "is_owner": True,
        "user_name": "Customer",
        "user_email": "customer@example.com",
        "event_title": "Movie",
        "start_time": "2026-12-01T18:00:00",
        "venue_name": "Venue",
        "screen_name": "Screen 1",
    }

    tickets.transfers.seats_left_on_booking = AsyncMock(
        return_value=(2, [])
    )
    tickets.transfers.zones_left_on_booking = AsyncMock(
        return_value=[
            {
                "booking_zone_id": "zone-1",
                "name": "Fan Pit",
                "quantity": 0,
            }
        ]
    )

    with pytest.raises(HTTPException) as error:
        await tickets._scan_locked_ticket(
            "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc",
            {"id": "manager-1", "roles": ["manager"]},
            conn,
        )

    assert error.value.status_code == 409
    assert error.value.detail == (
        "All seats on this booking were transferred. "
        "Scan the QR codes the recipients hold."
    )


@pytest.mark.asyncio
async def test_scan_locked_ticket_rejects_concurrent_consumption():
    """F06-WB-29: Concurrent scanner losing the atomic update gets 409."""
    conn = AsyncMock()

    conn.fetchrow.side_effect = [
        {
            "id": "ticket-1",
            "booking_id": "booking-1",
            "status": "valid",
            "is_used": False,
            "is_owner": True,
            "user_name": "Customer",
            "user_email": "customer@example.com",
            "event_title": "Movie",
            "start_time": "2026-12-01T18:00:00",
            "venue_name": "Venue",
            "screen_name": "Screen 1",
        },
        None,
    ]

    tickets.transfers.seats_left_on_booking = AsyncMock(
        return_value=(1, [{"seat": "A1"}])
    )
    tickets.transfers.zones_left_on_booking = AsyncMock(
        return_value=[]
    )

    with pytest.raises(HTTPException) as error:
        await tickets._scan_locked_ticket(
            "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc",
            {"id": "manager-1", "roles": ["manager"]},
            conn,
        )

    assert error.value.status_code == 409
    assert error.value.detail == (
        "Ticket was already scanned and consumed by another scanner"
    )

def test_parse_booking_id_accepts_plain_qr_data():
    """F06-WB-01b: Plain QR data is accepted as a booking ID."""
    booking_id = str(uuid.uuid4())

    result = tickets._parse_booking_id(
        qr_data=booking_id,
        booking_id=None,
    )

    assert result == booking_id

@pytest.mark.asyncio
async def test_scan_ticket_handles_transfer_qr(monkeypatch):
    """F06-WB-30: Transfer QR is delegated to the transfer scanner."""
    conn = AsyncMock()

    expected = {
        "success": True,
        "message": "Transfer QR scanned successfully",
    }

    scan_transfer_qr = AsyncMock(return_value=expected)
    monkeypatch.setattr(
        tickets.transfers,
        "scan_transfer_qr",
        scan_transfer_qr,
    )

    body = tickets.TicketScanRequest(
        qr_data=f"{tickets.transfers.TRANSFER_QR_PREFIX}transfer-123",
        booking_id=None,
    )

    result = await tickets.scan_ticket(
        body=body,
        current_user={"id": "manager-1", "role": "manager"},
        conn=conn,
    )

    assert result == expected
    scan_transfer_qr.assert_awaited_once_with(
        conn,
        {"id": "manager-1", "role": "manager"},
        "transfer-123",
    )

@pytest.mark.asyncio
async def test_scan_ticket_rejects_invalid_transfer_qr(monkeypatch):
    """F06-WB-31: Transfer scanner errors are converted to HTTP 4xx."""
    conn = AsyncMock()

    error = tickets.transfers.TransferError(
        status_code=409,
        detail="Transfer QR has already been used",
    )

    monkeypatch.setattr(
        tickets.transfers,
        "scan_transfer_qr",
        AsyncMock(side_effect=error),
    )

    body = tickets.TicketScanRequest(
        qr_data=f"{tickets.transfers.TRANSFER_QR_PREFIX}transfer-123",
        booking_id=None,
    )

    with pytest.raises(HTTPException) as exc_info:
        await tickets.scan_ticket(
            body=body,
            current_user={"id": "manager-1", "role": "manager"},
            conn=conn,
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail == "Transfer QR has already been used"