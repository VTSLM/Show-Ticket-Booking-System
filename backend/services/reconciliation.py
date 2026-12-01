"""Match bookings to gateway records (payment gateway FR-11).

Local payments are joined to Razorpay payments by payment ID (falling back to
order ID) and compared on amount, currency, order, refunds and settlement.
Each record is reported as matched, mismatched, missing at the gateway or
missing locally. Ticket-transfer test payments are listed as excluded.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Optional

import asyncpg
from starlette.concurrency import run_in_threadpool

from services.payment_audit import AuditEvent, audited

MATCHED = "matched"
MISMATCHED = "mismatched"
MISSING_AT_GATEWAY = "missing_at_gateway"
MISSING_LOCALLY = "missing_locally"
EXCLUDED = "excluded"
CATEGORIES = (MATCHED, MISMATCHED, MISSING_AT_GATEWAY, MISSING_LOCALLY, EXCLUDED)

MONEY_STATUSES = ("captured", "refunded")
MAX_RANGE_DAYS = 92
MAX_DIRECT_LOOKUPS = 50
GATEWAY_PAGE = 100
GATEWAY_MAX_PAGES = 50
IST = timezone(timedelta(hours=5, minutes=30))


def to_paise(rupees: Any) -> int:
    return int((Decimal(str(rupees or 0)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def window(start: date, end: date) -> tuple[datetime, datetime]:
    """[start 00:00 IST, end+1 00:00 IST) — the admin picks dates in Indian time."""
    lo = datetime.combine(start, time.min, tzinfo=IST)
    hi = datetime.combine(end + timedelta(days=1), time.min, tzinfo=IST)
    return lo, hi


LOCAL_SQL = """
    SELECT b.id::text AS booking_id, b.status AS booking_status,
           p.id::text AS payment_row_id,
           COALESCE(p.razorpay_payment_id, p.transaction_id) AS payment_id,
           p.amount, COALESCE(p.currency, 'INR') AS currency, p.status AS payment_status, p.paid_at,
           (SELECT po.razorpay_order_id FROM payment_orders po
             WHERE po.booking_id = b.id AND po.status = 'successful'
             ORDER BY po.created_at DESC LIMIT 1) AS order_id,
           COALESCE((SELECT SUM(r.amount) FROM refunds r
                      WHERE r.payment_id = p.id AND UPPER(r.status) IN ('PROCESSED', 'REFUNDED')), 0) AS refunded_rupees,
           COALESCE((SELECT SUM(dp.amount_paise) FROM transfer_demo_payments dp
                      WHERE dp.original_payment_id = COALESCE(p.razorpay_payment_id, p.transaction_id)
                        AND dp.refund_target = 'buyer' AND dp.refund_status = 'processed'), 0) AS transfer_refunded_paise
    FROM payments p
    JOIN bookings b ON b.id = p.booking_id
    WHERE p.paid_at >= $1 AND p.paid_at < $2
      AND COALESCE(p.razorpay_payment_id, p.transaction_id) LIKE 'pay\\_%'
    ORDER BY p.paid_at
"""

SETTLEMENT_ITEMS_SQL = """
    SELECT i.gateway_payment_id, i.entity_id, i.entity_type, i.gateway_settlement_id,
           i.amount_paise, i.fee_paise, i.tax_paise, i.settled_at, s.status AS settlement_status
    FROM payment_settlement_items i
    LEFT JOIN payment_settlements s ON s.gateway_settlement_id = i.gateway_settlement_id
    WHERE i.gateway_payment_id = ANY($1::text[])
"""

EXCLUDED_ORDERS_SQL = "SELECT razorpay_order_id FROM transfer_demo_payments"


def _local_view(row: dict) -> dict:
    return {
        "booking_id": row["booking_id"],
        "booking_status": row["booking_status"],
        "payment_id": row["payment_id"],
        "order_id": row.get("order_id"),
        "amount_paise": to_paise(row["amount"]),
        "currency": (row.get("currency") or "INR").upper(),
        "refunded_paise": to_paise(row.get("refunded_rupees")) + int(row.get("transfer_refunded_paise") or 0),
        "paid_at": row["paid_at"].isoformat() if isinstance(row.get("paid_at"), datetime) else row.get("paid_at"),
    }


def _gateway_view(p: dict) -> dict:
    return {
        "payment_id": p.get("id"),
        "order_id": p.get("order_id"),
        "status": p.get("status"),
        "amount_paise": int(p.get("amount") or 0),
        "currency": str(p.get("currency") or "").upper(),
        "refunded_paise": int(p.get("amount_refunded") or 0),
        "method": p.get("method"),
        "created_at": datetime.fromtimestamp(int(p["created_at"]), tz=timezone.utc).isoformat()
        if p.get("created_at") else None,
    }


def _settlement_view(items: list[dict]) -> dict:
    pay_items = [i for i in items if i["entity_type"] == "payment"]
    refund_items = [i for i in items if i["entity_type"] == "refund"]
    if not pay_items:
        return {"status": "unsettled", "settlement_id": None, "amount_paise": None,
                "fee_paise": None, "tax_paise": None, "refunds_settled_paise": 0}
    first = pay_items[0]
    return {
        "status": "settled",
        "settlement_id": first["gateway_settlement_id"],
        "amount_paise": int(first["amount_paise"]),
        "fee_paise": int(first["fee_paise"] or 0),
        "tax_paise": int(first["tax_paise"] or 0),
        "refunds_settled_paise": sum(int(i["amount_paise"]) for i in refund_items),
    }


def compare(local: dict, gateway: dict, settlement: dict) -> list[dict]:
    """Field-by-field differences between one local payment and its gateway record."""
    diffs: list[dict] = []

    def diff(field: str, ours: Any, theirs: Any, note: str = "") -> None:
        diffs.append({"field": field, "local": ours, "gateway": theirs, "note": note})

    if gateway["status"] not in MONEY_STATUSES:
        diff("status", "paid", gateway["status"], "Gateway has not captured this payment")
    if local["payment_id"] != gateway["payment_id"]:
        diff("payment_id", local["payment_id"], gateway["payment_id"], "Matched by order ID only")
    if local["amount_paise"] != gateway["amount_paise"]:
        diff("amount", local["amount_paise"], gateway["amount_paise"])
    if local["currency"] != gateway["currency"]:
        diff("currency", local["currency"], gateway["currency"])
    if local["order_id"] and gateway["order_id"] and local["order_id"] != gateway["order_id"]:
        diff("order_id", local["order_id"], gateway["order_id"])
    if local["refunded_paise"] != gateway["refunded_paise"]:
        diff("refund", local["refunded_paise"], gateway["refunded_paise"])
    if (gateway["refunded_paise"] >= gateway["amount_paise"] > 0
            and local["booking_status"] == "confirmed"):
        diff("booking_status", "confirmed", "fully refunded", "Booking is still confirmed after a full refund")
    if settlement["status"] == "settled":
        if settlement["amount_paise"] != gateway["amount_paise"]:
            diff("settlement_amount", gateway["amount_paise"], settlement["amount_paise"])
        if settlement["refunds_settled_paise"] > gateway["refunded_paise"]:
            diff("settled_refunds", gateway["refunded_paise"], settlement["refunds_settled_paise"],
                 "More refunds were settled than the gateway reports")
    return diffs


def reconcile(
    local_rows: list[dict],
    gateway_payments: list[dict],
    settlement_items: list[dict],
    excluded_order_ids: set[str],
    lo: datetime,
    hi: datetime,
) -> dict:
    """Pure matching logic; every input is already fetched."""
    by_payment = {p["id"]: p for p in gateway_payments if p.get("id")}
    by_order: dict[str, dict] = {}
    for p in gateway_payments:
        if p.get("order_id") and p.get("status") in MONEY_STATUSES:
            by_order.setdefault(p["order_id"], p)
    items_by_payment: dict[str, list[dict]] = {}
    for item in settlement_items:
        items_by_payment.setdefault(item["gateway_payment_id"], []).append(dict(item))

    rows: list[dict] = []
    used: set[str] = set()
    for raw in local_rows:
        local = _local_view(raw)
        gp = by_payment.get(local["payment_id"]) or (local["order_id"] and by_order.get(local["order_id"]))
        if not gp:
            rows.append({"category": MISSING_AT_GATEWAY, "local": local, "gateway": None,
                         "settlement": None, "differences": []})
            continue
        used.add(gp["id"])
        gateway = _gateway_view(gp)
        settlement = _settlement_view(items_by_payment.get(gp["id"], []))
        diffs = compare(local, gateway, settlement)
        rows.append({"category": MISMATCHED if diffs else MATCHED, "local": local, "gateway": gateway,
                     "settlement": settlement, "differences": diffs})

    lo_ts, hi_ts = lo.timestamp(), hi.timestamp()
    for p in gateway_payments:
        if p.get("id") in used or p.get("status") not in MONEY_STATUSES:
            continue
        if not (lo_ts <= int(p.get("created_at") or 0) < hi_ts):
            continue  # fetched only as a buffer around the window
        gateway = _gateway_view(p)
        notes = p.get("notes") if isinstance(p.get("notes"), dict) else {}
        is_excluded = p.get("order_id") in excluded_order_ids or "ticketflow_demo_transfer_id" in notes
        rows.append({
            "category": EXCLUDED if is_excluded else MISSING_LOCALLY,
            "local": None, "gateway": gateway,
            "settlement": _settlement_view(items_by_payment.get(p["id"], [])),
            "differences": [],
            "note": "Ticket transfer test payment" if is_excluded else "Captured at the gateway with no booking payment",
        })

    summary = {c: 0 for c in CATEGORIES}
    for r in rows:
        summary[r["category"]] += 1
    money = {
        "local_paise": sum(r["local"]["amount_paise"] for r in rows if r["local"]),
        "gateway_paise": sum(r["gateway"]["amount_paise"] for r in rows
                             if r["gateway"] and r["category"] != EXCLUDED),
        "fees_paise": sum((r["settlement"] or {}).get("fee_paise") or 0 for r in rows),
    }
    order = {MISMATCHED: 0, MISSING_LOCALLY: 1, MISSING_AT_GATEWAY: 2, MATCHED: 3, EXCLUDED: 4}
    rows.sort(key=lambda r: order[r["category"]])
    return {"summary": summary, "totals": money, "rows": rows}


def fetch_gateway_payments(client, lo: datetime, hi: datetime, extra_ids: list[str]) -> list[dict]:
    """Blocking: Razorpay payments created in a buffered window, plus named ones."""
    params = {"from": int((lo - timedelta(days=1)).timestamp()), "to": int((hi + timedelta(days=1)).timestamp())}
    found: dict[str, dict] = {}
    for page in range(GATEWAY_MAX_PAGES):
        res = client.payment.all({**params, "count": GATEWAY_PAGE, "skip": page * GATEWAY_PAGE}, timeout=15)
        batch = res.get("items") or []
        for p in batch:
            found[p["id"]] = p
        if len(batch) < GATEWAY_PAGE:
            break
    for pid in [i for i in extra_ids if i not in found][:MAX_DIRECT_LOOKUPS]:
        try:
            p = client.payment.fetch(pid, timeout=15)
            found[p["id"]] = p
        except Exception:
            continue  # reported as missing at gateway
    return list(found.values())


async def build_report(
    conn: asyncpg.Connection, client, start: date, end: date, actor_user_id: Optional[str] = None,
) -> dict:
    if end < start:
        raise ValueError("end date is before start date")
    if (end - start).days > MAX_RANGE_DAYS:
        raise ValueError(f"choose at most {MAX_RANGE_DAYS} days")
    lo, hi = window(start, end)
    event = AuditEvent("reconciliation.report", source="admin", actor_user_id=actor_user_id,
                       request={"from": start.isoformat(), "to": end.isoformat()})
    async with audited(event):
        local_rows = [dict(r) for r in await conn.fetch(LOCAL_SQL, lo, hi)]
        local_ids = [r["payment_id"] for r in local_rows]
        gateway = await run_in_threadpool(fetch_gateway_payments, client, lo, hi, local_ids)
        ids = list({*local_ids, *(p["id"] for p in gateway)})
        items = [dict(r) for r in await conn.fetch(SETTLEMENT_ITEMS_SQL, ids)] if ids else []
        excluded = {r["razorpay_order_id"] for r in await conn.fetch(EXCLUDED_ORDERS_SQL)}
        report = reconcile(local_rows, gateway, items, excluded, lo, hi)
        event.response = {"summary": report["summary"]}
    report["period"] = {"from": start.isoformat(), "to": end.isoformat(), "timezone": "Asia/Kolkata"}
    report["generated_at"] = datetime.now(timezone.utc).isoformat()
    return report
