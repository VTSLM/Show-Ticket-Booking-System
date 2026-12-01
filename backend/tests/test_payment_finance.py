"""FR-11 reconciliation, FR-14 settlement import and NFR-07 availability."""
import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from services import payment_availability, reconciliation, settlements

LO, HI = reconciliation.window(date(2026, 12, 1), date(2026, 12, 1))
IN_WINDOW = int((LO + timedelta(hours=3)).timestamp())
BEFORE_WINDOW = int((LO - timedelta(hours=3)).timestamp())


# ── FR-14: settlement import ─────────────────────────────────────────────────

def test_parse_settlement_keeps_gross_deductions_and_net():
    row = settlements.parse_settlement(
        {"id": "setl_1", "amount": 97640, "fees": 2360, "tax": 360, "status": "processed", "utr": "U1", "created_at": IN_WINDOW}
    )
    assert row["gateway_settlement_id"] == "setl_1"
    assert (row["gross_paise"], row["fees_paise"], row["tax_paise"], row["net_paise"]) == (100000, 2360, 360, 97640)
    assert row["settled_at"].tzinfo is not None


def test_unsettled_recon_rows_are_skipped():
    assert settlements.parse_recon_item({"entity_id": "pay_1", "settlement_id": None}) is None
    item = settlements.parse_recon_item({"entity_id": "rfnd_1", "type": "refund", "payment_id": "pay_1", "amount": 200, "settlement_id": "setl_1"})
    assert item["gateway_payment_id"] == "pay_1" and item["entity_type"] == "refund"


class _UpsertConn:
    """Fake connection that behaves like ON CONFLICT ... RETURNING (xmax = 0)."""

    def __init__(self):
        self.settlements: dict = {}
        self.items: dict = {}
        tx = MagicMock()
        tx.__aenter__ = AsyncMock(return_value=None)
        tx.__aexit__ = AsyncMock(return_value=False)
        self.transaction = MagicMock(return_value=tx)

    async def fetchval(self, sql, *args):
        if "INSERT INTO payment_settlements" in sql:
            new = args[0] not in self.settlements
            self.settlements[args[0]] = args
            return new
        key = args[:3]
        new = key not in self.items
        self.items[key] = args
        return new


def test_reimporting_fixture_creates_no_duplicates():
    conn = _UpsertConn()
    raw_s, raw_i = settlements.load_fixture()

    first = asyncio.run(settlements.store(conn, raw_s, raw_i, "fixture"))
    second = asyncio.run(settlements.store(conn, raw_s, raw_i, "fixture"))

    assert first["settlements_new"] == 2  # the fixture repeats one settlement
    assert first["items_new"] == 4 and first["items_skipped"] == 2  # one duplicate, one unsettled
    assert second["settlements_new"] == 0 and second["settlements_updated"] == 2
    assert second["items_new"] == 0 and second["items_updated"] == 4
    assert len(conn.settlements) == 2 and len(conn.items) == 4


def test_import_fetches_every_page_and_every_day(audit_rows):
    client = MagicMock()
    page = [{"id": f"setl_{i}", "amount": 1, "fees": 0} for i in range(settlements.PAGE_SIZE)]
    client.settlement.all.side_effect = [{"items": page}, {"items": [{"id": "setl_last", "amount": 1}]}]
    client.settlement.report.return_value = {"items": []}
    conn = _UpsertConn()

    res = asyncio.run(settlements.import_settlements(conn, client, date(2026, 11, 1), date(2026, 11, 3), "admin-1"))

    assert res["fetched_settlements"] == settlements.PAGE_SIZE + 1
    assert client.settlement.report.call_count == 3
    assert audit_rows[-1].operation == "settlement.import" and audit_rows[-1].outcome == "success"


def test_import_rejects_long_ranges():
    with pytest.raises(ValueError):
        asyncio.run(settlements.import_settlements(MagicMock(), MagicMock(), date(2026, 1, 1), date(2026, 3, 1)))


# ── FR-11: reconciliation ────────────────────────────────────────────────────

def _local(payment_id="pay_1", amount="500.00", order_id="order_1", refunded="0", booking_status="confirmed", transfer=0):
    return {"booking_id": "b-" + payment_id, "booking_status": booking_status, "payment_row_id": "r",
            "payment_id": payment_id, "amount": Decimal(amount), "currency": "INR", "payment_status": "successful",
            "paid_at": LO + timedelta(hours=3), "order_id": order_id, "refunded_rupees": Decimal(refunded),
            "transfer_refunded_paise": transfer}


def _gw(payment_id="pay_1", amount=50000, order_id="order_1", status="captured", refunded=0, created=IN_WINDOW, notes=None):
    return {"id": payment_id, "order_id": order_id, "amount": amount, "currency": "INR", "status": status,
            "amount_refunded": refunded, "created_at": created, "notes": notes or {}}


def _item(payment_id="pay_1", amount=50000, kind="payment", entity=None):
    return {"gateway_payment_id": payment_id, "entity_id": entity or payment_id, "entity_type": kind,
            "gateway_settlement_id": "setl_1", "amount_paise": amount, "fee_paise": 1180, "tax_paise": 180}


def _run(local, gateway, items=(), excluded=()):
    return reconciliation.reconcile(list(local), list(gateway), list(items), set(excluded), LO, HI)


def test_matching_record_with_settlement():
    rep = _run([_local()], [_gw()], [_item()])
    row = rep["rows"][0]
    assert row["category"] == "matched"
    assert row["settlement"]["status"] == "settled" and row["settlement"]["fee_paise"] == 1180
    assert rep["summary"]["matched"] == 1


@pytest.mark.parametrize(
    "local, gateway, items, field",
    [
        (_local(amount="400.00"), _gw(), [], "amount"),
        (_local(), {**_gw(), "currency": "USD"}, [], "currency"),
        (_local(order_id="order_X"), _gw(), [], "order_id"),
        (_local(), _gw(refunded=20000), [], "refund"),
        (_local(), _gw(status="authorized"), [], "status"),
        (_local(), _gw(), [_item(amount=40000)], "settlement_amount"),
        (_local(refunded="500"), _gw(status="refunded", refunded=50000), [], "booking_status"),
    ],
)
def test_each_field_difference_is_reported(local, gateway, items, field):
    row = _run([local], [gateway], items)["rows"][0]
    assert row["category"] == "mismatched"
    assert field in [d["field"] for d in row["differences"]]


def test_refunds_count_ticket_transfer_refunds_on_the_original_payment():
    row = _run([_local(refunded="100", transfer=10000)], [_gw(refunded=20000)])["rows"][0]
    assert row["category"] == "matched"


def test_falls_back_to_order_id_when_payment_id_differs():
    row = _run([_local(payment_id="pay_old")], [_gw(payment_id="pay_new")])["rows"][0]
    assert row["category"] == "mismatched"
    assert row["gateway"]["payment_id"] == "pay_new"


def test_missing_on_each_side_and_excluded_transfer_payments():
    rep = _run(
        [_local(payment_id="pay_local_only", order_id="order_L")],
        [
            _gw(payment_id="pay_gw_only", order_id="order_G"),
            _gw(payment_id="pay_failed", order_id="order_F", status="failed"),
            _gw(payment_id="pay_outside", order_id="order_O", created=BEFORE_WINDOW),
            _gw(payment_id="pay_transfer", order_id="order_T"),
            _gw(payment_id="pay_transfer2", order_id="order_T2", notes={"ticketflow_demo_transfer_id": "x"}),
        ],
        excluded={"order_T"},
    )
    assert rep["summary"] == {"matched": 0, "mismatched": 0, "missing_at_gateway": 1, "missing_locally": 1, "excluded": 2}
    assert rep["rows"][0]["category"] == "missing_locally"  # most urgent first


def test_report_rejects_long_ranges():
    with pytest.raises(ValueError):
        asyncio.run(reconciliation.build_report(MagicMock(), MagicMock(), date(2026, 1, 1), date(2026, 6, 1)))


def test_build_report_looks_up_local_payments_the_gateway_list_missed(audit_rows):
    conn = MagicMock()
    conn.fetch = AsyncMock(side_effect=[[_local()], [_item()], []])
    client = MagicMock()
    client.payment.all.return_value = {"items": []}
    client.payment.fetch.return_value = _gw()

    rep = asyncio.run(reconciliation.build_report(conn, client, date(2026, 12, 1), date(2026, 12, 1), "admin-1"))

    client.payment.fetch.assert_called_once()
    assert rep["summary"]["matched"] == 1
    assert rep["period"]["timezone"] == "Asia/Kolkata"


# ── NFR-07: availability ─────────────────────────────────────────────────────

def _rows(success, gateway=0, app=0, rejected=0, days=40):
    first = datetime(2026, 10, 1, tzinfo=timezone.utc)
    last = first + timedelta(days=days)
    out = []
    for outcome, n in (("success", success), ("gateway_error", gateway), ("app_error", app), ("rejected", rejected)):
        if n:
            out.append({"day": "2026-10-01", "operation": "payment.verify", "outcome": outcome, "n": n,
                        "first_at": first, "last_at": last})
    return out


def test_gateway_and_app_failures_are_separate():
    rep = payment_availability.summarize(_rows(9990, gateway=8, app=2, rejected=50), datetime.now(timezone.utc), datetime.now(timezone.utc))
    assert rep["attempts"] == 10000  # rejected requests are client errors, not counted
    assert rep["availability"] == 0.999
    assert rep["app_availability"] == pytest.approx(9990 / 9992, abs=1e-6)
    assert rep["verdict"] == "met"


def test_short_window_is_unverified():
    rep = payment_availability.summarize(_rows(5000, days=3), datetime.now(timezone.utc), datetime.now(timezone.utc))
    assert rep["verdict"] == "unverified"
    assert "observation window" in rep["unverified_reasons"][0]


def test_few_attempts_are_unverified_and_low_availability_is_not_met():
    assert payment_availability.summarize(_rows(10), datetime.now(timezone.utc), datetime.now(timezone.utc))["verdict"] == "unverified"
    rep = payment_availability.summarize(_rows(9900, app=100), datetime.now(timezone.utc), datetime.now(timezone.utc))
    assert rep["verdict"] == "not_met"


# ── Admin-only endpoints ─────────────────────────────────────────────────────

def test_finance_endpoints_require_admin():
    from dependencies import get_current_user
    from main import app

    app.dependency_overrides[get_current_user] = lambda: {"id": "u1", "roles": ["customer"]}
    try:
        client = TestClient(app)
        for method, url in (
            ("get", "/api/admin/payments/reconciliation?from=2026-12-01&to=2026-12-01"),
            ("get", "/api/admin/payments/settlements"),
            ("post", "/api/admin/payments/settlements/import"),
            ("get", "/api/admin/payments/availability"),
            ("get", "/api/admin/payments/audit"),
        ):
            assert getattr(client, method)(url).status_code == 403, url
    finally:
        app.dependency_overrides.clear()


def test_bad_date_range_is_a_400(monkeypatch):
    from routers import payment_admin

    monkeypatch.setattr(payment_admin, "get_razorpay", lambda: MagicMock())
    with pytest.raises(HTTPException) as exc:
        asyncio.run(payment_admin.get_reconciliation(date(2026, 12, 2), date(2026, 12, 1), {"id": "a"}, MagicMock()))
    assert exc.value.status_code == 400
