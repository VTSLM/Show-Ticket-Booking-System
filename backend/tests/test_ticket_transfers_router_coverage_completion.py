"""Coverage-completion tests for routers.ticket_transfers.

These tests exercise only the router layer. Existing service-level tests remain
unchanged; all external/service calls are mocked so no production code or
real database/payment/email system is touched.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import BackgroundTasks, HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from routers import ticket_transfers as tr
from services import ticket_transfer as svc


USER = {"id": "11111111-1111-1111-1111-111111111111", "email": "asha@example.com"}
RECIPIENT = {"id": "22222222-2222-2222-2222-222222222222", "email": "ravi@example.com"}
TRANSFER_ID = "44444444-4444-4444-4444-444444444444"
BOOKING_ID = "33333333-3333-3333-3333-333333333333"
SEAT_ID = "55555555-5555-5555-5555-555555555555"


def conn_double(*, fetchrow=None):
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=fetchrow)
    return conn


# ---------------------------------------------------------------------------
# Small helper
# ---------------------------------------------------------------------------

def test_http_maps_transfer_error():
    err = svc.TransferError(409, "conflict")
    exc = tr._http(err)
    assert isinstance(exc, HTTPException)
    assert exc.status_code == 409
    assert exc.detail == "conflict"


# ---------------------------------------------------------------------------
# GET /admin
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_admin_transfers_delegates_pagination():
    conn = MagicMock()
    expected = [{"id": TRANSFER_ID}]
    admin_mock = AsyncMock(return_value=expected)
    with patch.object(tr.svc, "list_admin_transfers", new=admin_mock):
        response = await tr.admin_transfers(page=2, page_size=50, conn=conn)

    assert response == expected
    admin_mock.assert_awaited_once_with(conn, 2, 50)


# ---------------------------------------------------------------------------
# GET /booking/{booking_id}
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_booking_transfers_success_and_demo_flag(monkeypatch):
    result = {"seats": ["B4"], "transfers": []}
    monkeypatch.setattr(tr.svc, "booking_transfer_view", AsyncMock(return_value=result))
    monkeypatch.setattr(tr.demo, "enabled", lambda: True)

    conn = MagicMock()
    response = await tr.booking_transfers(BOOKING_ID, USER, conn)

    assert response == {
        "seats": ["B4"],
        "transfers": [],
        "demo_payment_available": True,
    }
    tr.svc.booking_transfer_view.assert_awaited_once_with(conn, USER["id"], BOOKING_ID)


@pytest.mark.asyncio
async def test_booking_transfers_maps_service_error():
    conn = MagicMock()
    with patch.object(
        tr.svc,
        "booking_transfer_view",
        new=AsyncMock(side_effect=svc.TransferError(404, "Booking not found")),
    ):
        with pytest.raises(HTTPException) as exc:
            await tr.booking_transfers(BOOKING_ID, USER, conn)
    assert exc.value.status_code == 404
    assert exc.value.detail == "Booking not found"


# ---------------------------------------------------------------------------
# POST /api/transfers
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_create_transfer_rejects_demo_when_disabled():
    body = tr.TransferCreate(
        booking_id=BOOKING_ID,
        request_demo_payment=True,
        seat_ids=[SEAT_ID],
        recipient="ravi@example.com",
    )
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(tr.demo, "enabled", lambda: False)
    try:
        with pytest.raises(HTTPException) as exc:
            await tr.create_transfer(body, BackgroundTasks(), USER, MagicMock())
    finally:
        monkeypatch.undo()
    assert exc.value.status_code == 409
    assert exc.value.detail == "Test payments are unavailable"


@pytest.mark.asyncio
async def test_create_transfer_demo_requested_when_enabled():
    transfer = {
        "id": TRANSFER_ID,
        "status": "pending",
        "recipient_name": "Ravi",
        "seats": ["B4"],
        "invited": False,
    }
    body = tr.TransferCreate(
        booking_id=BOOKING_ID,
        request_demo_payment=True,
        seat_ids=[SEAT_ID],
        recipient="ravi@example.com",
    )
    conn = MagicMock()
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(tr.demo, "enabled", lambda: True)
    try:
        with patch.object(tr.svc, "create_transfer", new=AsyncMock(return_value=transfer)) as create:
            await tr.create_transfer(body, BackgroundTasks(), USER, conn)
    finally:
        monkeypatch.undo()
    assert create.await_args.kwargs["request_demo_payment"] is True


@pytest.mark.asyncio
async def test_create_transfer_success_for_existing_recipient_message_and_tasks():
    transfer = {
        "id": TRANSFER_ID,
        "status": "pending",
        "recipient_name": "Ravi",
        "seats": ["B4"],
        "invited": False,
    }
    tasks = BackgroundTasks()
    body = tr.TransferCreate(
        booking_id=BOOKING_ID,
        request_demo_payment=False,
        seat_ids=[SEAT_ID],
        recipient="ravi@example.com",
    )
    conn = MagicMock()
    with patch.object(tr.svc, "create_transfer", new=AsyncMock(return_value=transfer)) as create:
        response = await tr.create_transfer(body, tasks, USER, conn)

    create.assert_awaited_once_with(
        conn,
        USER,
        BOOKING_ID,
        [SEAT_ID],
        "ravi@example.com",
        [],
        request_demo_payment=False,
    )
    assert response["message"] == (
        "Transfer created for Ravi. They need to accept before the seats move."
    )
    assert [task.func for task in tasks.tasks] == [
        tr.send_transfer_received_email,
        tr.deliver_in_background,
    ]


@pytest.mark.asyncio
async def test_create_transfer_success_for_invited_recipient_message():
    transfer = {
        "id": TRANSFER_ID,
        "status": "pending",
        "recipient_name": "New User",
        "seats": ["B4"],
        "invited": True,
    }
    body = tr.TransferCreate(
        booking_id=BOOKING_ID,
        seat_ids=[SEAT_ID],
        recipient="new@example.com",
    )
    tasks = BackgroundTasks()
    with patch.object(tr.svc, "create_transfer", new=AsyncMock(return_value=transfer)):
        response = await tr.create_transfer(body, tasks, USER, MagicMock())
    assert response["message"] == (
        "Transfer created. They must sign up and verify their email to receive the tickets."
    )


@pytest.mark.asyncio
async def test_create_transfer_maps_service_error():
    body = tr.TransferCreate(
        booking_id=BOOKING_ID,
        seat_ids=[SEAT_ID],
        recipient="bad@example.com",
    )
    with patch.object(
        tr.svc,
        "create_transfer",
        new=AsyncMock(side_effect=svc.TransferError(400, "invalid recipient")),
    ):
        with pytest.raises(HTTPException) as exc:
            await tr.create_transfer(body, BackgroundTasks(), USER, MagicMock())
    assert exc.value.status_code == 400
    assert exc.value.detail == "invalid recipient"


# ---------------------------------------------------------------------------
# GET /overview
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [True, False])
async def test_tickets_overview_covers_qr_present_and_missing(enabled, monkeypatch):
    conn = MagicMock()
    result = {
        "available": [],
        "split": [],
        "received": [
            {"qr_data": "TICKETFLOW-T:abc"},
            {"qr_data": None},
        ],
    }
    monkeypatch.setattr(tr.svc, "tickets_overview", AsyncMock(return_value=result))
    monkeypatch.setattr(tr.demo, "enabled", lambda: enabled)
    monkeypatch.setattr(tr, "generate_qr_bytes", lambda value: b"qr:" + value.encode())

    response = await tr.tickets_overview(user=USER, conn=conn)

    assert response["received"][0]["demo_payment_available"] is enabled
    assert response["received"][0]["qr_image"] == b"qr:TICKETFLOW-T:abc"
    assert response["received"][1]["demo_payment_available"] is enabled
    assert response["received"][1]["qr_image"] is None
    tr.svc.tickets_overview.assert_awaited_once_with(conn, USER["id"])


# ---------------------------------------------------------------------------
# POST /{transfer_id}/forward
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_forward_transfer_success_and_tasks():
    transfer = {
        "id": TRANSFER_ID,
        "status": "pending",
        "recipient_name": "Ravi",
        "seats": ["B4"],
    }
    body = tr.ForwardCreate(seat_ids=[SEAT_ID], recipient="ravi@example.com")
    tasks = BackgroundTasks()
    conn = MagicMock()
    with patch.object(tr.svc, "forward_transfer", new=AsyncMock(return_value=transfer)) as forward:
        response = await tr.forward_transfer(TRANSFER_ID, body, tasks, USER, conn)

    forward.assert_awaited_once_with(
        conn, USER, TRANSFER_ID, [SEAT_ID], "ravi@example.com"
    )
    assert response == {
        "id": TRANSFER_ID,
        "status": "pending",
        "recipient_name": "Ravi",
        "seats": ["B4"],
        "message": "Forwarded to Ravi. Your QR keeps working until they accept.",
    }
    assert [task.func for task in tasks.tasks] == [
        tr.send_transfer_received_email,
        tr.deliver_in_background,
    ]


@pytest.mark.asyncio
async def test_forward_transfer_maps_service_error():
    body = tr.ForwardCreate(seat_ids=[SEAT_ID], recipient="ravi@example.com")
    with patch.object(
        tr.svc,
        "forward_transfer",
        new=AsyncMock(side_effect=svc.TransferError(404, "transfer not found")),
    ):
        with pytest.raises(HTTPException) as exc:
            await tr.forward_transfer(TRANSFER_ID, body, BackgroundTasks(), USER, MagicMock())
    assert exc.value.status_code == 404
    assert exc.value.detail == "transfer not found"


# ---------------------------------------------------------------------------
# GET /received
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_received_transfers_verified_email_claims_invitation_and_qr():
    conn = MagicMock()
    conn.fetchrow = AsyncMock()
    items = [
        {"qr_data": "TICKETFLOW-T:abc"},
        {"qr_data": None},
    ]
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="firebase-token")
    claims = {"email": "ASHA@EXAMPLE.COM", "email_verified": True}

    monkeypatch = pytest.MonkeyPatch()
    claim_mock = AsyncMock()
    list_mock = AsyncMock(return_value=items)
    monkeypatch.setattr(tr, "verify_firebase_token", lambda token: claims)
    monkeypatch.setattr(tr.svc, "claim_verified_invitations", claim_mock)
    monkeypatch.setattr(tr.svc, "list_received", list_mock)
    monkeypatch.setattr(tr.demo, "enabled", lambda: True)
    monkeypatch.setattr(tr, "generate_qr_bytes", lambda value: b"qr")
    try:
        response = await tr.received_transfers(
            user=USER, conn=conn, credentials=credentials
        )
    finally:
        monkeypatch.undo()

    claim_mock.assert_awaited_once_with(conn, USER["id"], claims["email"])
    list_mock.assert_awaited_once_with(conn, USER["id"])
    assert response[0]["demo_payment_available"] is True
    assert response[0]["qr_image"] == b"qr"
    assert response[1]["qr_image"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "claims,user_email",
    [
        ({"email": "asha@example.com", "email_verified": False}, "asha@example.com"),
        ({"email": "asha@example.com", "email_verified": True}, "other@example.com"),
        ({"email": "", "email_verified": True}, "asha@example.com"),
        ({"email_verified": True}, "asha@example.com"),
    ],
)
async def test_received_transfers_does_not_claim_unverified_or_mismatched_email(
    claims, user_email, monkeypatch
):
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="firebase-token")
    monkeypatch.setattr(tr, "verify_firebase_token", lambda token: claims)
    claim = AsyncMock()
    monkeypatch.setattr(tr.svc, "claim_verified_invitations", claim)
    monkeypatch.setattr(tr.svc, "list_received", AsyncMock(return_value=[]))

    result = await tr.received_transfers(
        user={"id": RECIPIENT["id"], "email": user_email},
        conn=MagicMock(),
        credentials=credentials,
    )
    assert result == []
    claim.assert_not_awaited()


# ---------------------------------------------------------------------------
# POST /{transfer_id}/demo-checkout
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_demo_checkout_success_adds_background_task():
    result = {"checkout_url": "https://example.test/checkout"}
    tasks = BackgroundTasks()
    conn = MagicMock()
    with patch.object(tr.demo, "open_checkout", new=AsyncMock(return_value=result)) as checkout:
        response = await tr.demo_checkout(TRANSFER_ID, tasks, USER, conn)

    checkout.assert_awaited_once_with(conn, TRANSFER_ID, USER["id"])
    assert response == result
    assert [task.func for task in tasks.tasks] == [tr.deliver_in_background]


@pytest.mark.asyncio
async def test_demo_checkout_maps_transfer_error():
    with patch.object(
        tr.demo,
        "open_checkout",
        new=AsyncMock(side_effect=svc.TransferError(409, "already paid")),
    ):
        with pytest.raises(HTTPException) as exc:
            await tr.demo_checkout(TRANSFER_ID, BackgroundTasks(), USER, MagicMock())
    assert exc.value.status_code == 409
    assert exc.value.detail == "already paid"


# ---------------------------------------------------------------------------
# POST /{transfer_id}/demo-checkout/check
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "enabled,transfer_id",
    [(False, TRANSFER_ID), (True, "not-a-uuid")],
)
async def test_check_demo_checkout_rejects_disabled_or_invalid_id(enabled, transfer_id, monkeypatch):
    monkeypatch.setattr(tr.demo, "enabled", lambda: enabled)
    with pytest.raises(HTTPException) as exc:
        await tr.check_demo_checkout(transfer_id, BackgroundTasks(), USER, MagicMock())
    assert exc.value.status_code == 404
    assert exc.value.detail == "Demo payment not found"


@pytest.mark.asyncio
async def test_check_demo_checkout_missing_row():
    conn = conn_double(fetchrow=None)
    with patch.object(tr.demo, "enabled", return_value=True), \
         patch.object(tr.svc, "is_uuid", return_value=True):
        with pytest.raises(HTTPException) as exc:
            await tr.check_demo_checkout(TRANSFER_ID, BackgroundTasks(), USER, conn)
    assert exc.value.status_code == 404
    assert exc.value.detail == "Demo payment not found"


@pytest.mark.asyncio
async def test_check_demo_checkout_reconcile_error():
    row = {"transfer_id": TRANSFER_ID}
    conn = conn_double(fetchrow=row)
    with patch.object(tr.demo, "enabled", return_value=True), \
         patch.object(tr.svc, "is_uuid", return_value=True), \
         patch.object(
             tr.demo,
             "reconcile",
             new=AsyncMock(side_effect=svc.TransferError(502, "gateway error")),
         ):
        with pytest.raises(HTTPException) as exc:
            await tr.check_demo_checkout(TRANSFER_ID, BackgroundTasks(), USER, conn)
    assert exc.value.status_code == 502
    assert exc.value.detail == "gateway error"


@pytest.mark.asyncio
async def test_check_demo_checkout_success_adds_background_task():
    row = {"transfer_id": TRANSFER_ID}
    conn = conn_double(fetchrow=row)
    tasks = BackgroundTasks()
    with patch.object(tr.demo, "enabled", return_value=True), \
         patch.object(tr.svc, "is_uuid", return_value=True), \
         patch.object(tr.demo, "reconcile", new=AsyncMock(return_value="buyer_refund_processed")):
        result = await tr.check_demo_checkout(TRANSFER_ID, tasks, USER, conn)

    assert result == {"status": "buyer_refund_processed"}
    assert [task.func for task in tasks.tasks] == [tr.deliver_in_background]


# ---------------------------------------------------------------------------
# _respond / accept / decline
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_respond_maps_service_error():
    with patch.object(
        tr.svc,
        "respond_to_transfer",
        new=AsyncMock(side_effect=svc.TransferError(404, "not found")),
    ):
        with pytest.raises(HTTPException) as exc:
            await tr.accept_transfer(TRANSFER_ID, BackgroundTasks(), USER, MagicMock())
    assert exc.value.status_code == 404
    assert exc.value.detail == "not found"


@pytest.mark.asyncio
async def test_accept_ignores_ticket_email_failure():
    tasks = BackgroundTasks()
    with patch.object(
        tr.svc,
        "respond_to_transfer",
        new=AsyncMock(return_value={"status": "accepted"}),
    ), patch.object(
        tr.svc,
        "received_ticket_data",
        new=AsyncMock(side_effect=svc.TransferError(404, "ticket unavailable")),
    ):
        result = await tr.accept_transfer(TRANSFER_ID, tasks, USER, MagicMock())

    assert result == {"id": TRANSFER_ID, "status": "accepted"}
    assert [task.func for task in tasks.tasks] == [
        tr.send_transfer_response_email,
        tr.deliver_in_background,
    ]


# ---------------------------------------------------------------------------
# POST /{transfer_id}/cancel
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_cancel_transfer_success():
    tasks = BackgroundTasks()
    conn = MagicMock()
    with patch.object(
        tr.svc,
        "cancel_transfer",
        new=AsyncMock(return_value={"status": "cancelled"}),
    ) as cancel:
        result = await tr.cancel_transfer(TRANSFER_ID, tasks, USER, conn)

    cancel.assert_awaited_once_with(conn, USER["id"], TRANSFER_ID)
    assert result == {"id": TRANSFER_ID, "status": "cancelled"}
    assert [task.func for task in tasks.tasks] == [tr.deliver_in_background]


@pytest.mark.asyncio
async def test_cancel_transfer_maps_service_error():
    with patch.object(
        tr.svc,
        "cancel_transfer",
        new=AsyncMock(side_effect=svc.TransferError(400, "cannot cancel")),
    ):
        with pytest.raises(HTTPException) as exc:
            await tr.cancel_transfer(TRANSFER_ID, BackgroundTasks(), USER, MagicMock())
    assert exc.value.status_code == 400
    assert exc.value.detail == "cannot cancel"


# ---------------------------------------------------------------------------
# GET /{transfer_id}/pdf
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_received_ticket_pdf_maps_service_error():
    with patch.object(
        tr.svc,
        "received_ticket_data",
        new=AsyncMock(side_effect=svc.TransferError(404, "ticket not found")),
    ):
        with pytest.raises(HTTPException) as exc:
            await tr.received_ticket_pdf(TRANSFER_ID, USER, MagicMock())
    assert exc.value.status_code == 404
    assert exc.value.detail == "ticket not found"


@pytest.mark.asyncio
async def test_received_ticket_pdf_builds_streaming_response():
    ticket = {"booking_id": BOOKING_ID, "seats": [], "qr_data": "TICKETFLOW-T:abc"}
    with patch.object(tr.svc, "received_ticket_data", new=AsyncMock(return_value=ticket)), \
         patch.object(tr, "ticket_pdf", return_value=b"%PDF-test"):
        response = await tr.received_ticket_pdf(TRANSFER_ID, USER, MagicMock())

    assert response.media_type == "application/pdf"
    assert response.headers["content-disposition"] == (
        f'attachment; filename="ticket_{TRANSFER_ID[:8]}.pdf"'
    )
