"""Import gateway settlement reports (payment gateway FR-14).

Settlements come from Razorpay's ``/settlements`` API; the transactions inside
each settlement come from the settlement recon report. Both are upserted on the
gateway IDs, so importing the same period twice never creates duplicates.
"""
from __future__ import annotations

import json
import pathlib
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Optional

import asyncpg
from starlette.concurrency import run_in_threadpool

from services.payment_audit import AuditEvent, audited

PAGE_SIZE = 100
MAX_PAGES = 50
FIXTURE_PATH = pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "razorpay_settlements_sample.json"


def _ts(value: Any) -> Optional[datetime]:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromtimestamp(int(value), tz=timezone.utc)


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def parse_settlement(item: dict) -> dict:
    """Razorpay settlement entity -> row for payment_settlements."""
    net = _int(item.get("amount"))
    fees = _int(item.get("fees"))
    return {
        "gateway_settlement_id": item["id"],
        "status": str(item.get("status") or "unknown"),
        "gross_paise": net + fees,
        "fees_paise": fees,
        "tax_paise": _int(item.get("tax")),
        "net_paise": net,
        "currency": item.get("currency") or "INR",
        "utr": item.get("utr"),
        "settled_at": _ts(item.get("settled_at") or item.get("created_at")),
    }


def parse_recon_item(item: dict) -> Optional[dict]:
    """One row of the settlement recon report -> row for payment_settlement_items."""
    settlement_id = item.get("settlement_id")
    entity_id = item.get("entity_id") or item.get("id")
    if not settlement_id or not entity_id:
        return None  # not settled yet
    entity_type = str(item.get("type") or "payment")
    payment_id = item.get("payment_id") or (entity_id if str(entity_id).startswith("pay_") else None)
    return {
        "gateway_settlement_id": settlement_id,
        "entity_id": entity_id,
        "entity_type": entity_type,
        "gateway_order_id": item.get("order_id"),
        "gateway_payment_id": payment_id,
        "amount_paise": _int(item.get("amount")),
        "fee_paise": _int(item.get("fee")),
        "tax_paise": _int(item.get("tax")),
        "credit_paise": _int(item.get("credit")),
        "debit_paise": _int(item.get("debit")),
        "currency": item.get("currency") or "INR",
        "settled_at": _ts(item.get("settled_at")),
    }


def _paged(fetch: Callable[[dict], dict], params: dict) -> list[dict]:
    items: list[dict] = []
    for page in range(MAX_PAGES):
        res = fetch({**params, "count": PAGE_SIZE, "skip": page * PAGE_SIZE})
        batch = res.get("items") or []
        items.extend(batch)
        if len(batch) < PAGE_SIZE:
            break
    return items


def _days(start: date, end: date) -> Iterable[date]:
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)


def fetch_from_gateway(client, start: date, end: date) -> tuple[list[dict], list[dict]]:
    """Blocking: settlements created in [start, end] and the transactions in them."""
    lo = int(datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc).timestamp())
    hi = int(datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc).timestamp()) - 1
    settlements = _paged(lambda p: client.settlement.all(p, timeout=15), {"from": lo, "to": hi})
    recon: list[dict] = []
    for day in _days(start, end):
        recon.extend(_paged(
            lambda p, d=day: client.settlement.report(p, timeout=15),
            {"year": day.year, "month": day.month, "day": day.day},
        ))
    return settlements, recon


def load_fixture(path: pathlib.Path = FIXTURE_PATH) -> tuple[list[dict], list[dict]]:
    data = json.loads(path.read_text())
    return data["settlements"], data["recon_items"]


_UPSERT_SETTLEMENT = """
    INSERT INTO payment_settlements (
        gateway_settlement_id, status, gross_paise, fees_paise, tax_paise, net_paise,
        currency, utr, settled_at, source
    ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
    ON CONFLICT (gateway, gateway_settlement_id) DO UPDATE SET
        status = EXCLUDED.status, gross_paise = EXCLUDED.gross_paise,
        fees_paise = EXCLUDED.fees_paise, tax_paise = EXCLUDED.tax_paise,
        net_paise = EXCLUDED.net_paise, currency = EXCLUDED.currency,
        utr = EXCLUDED.utr, settled_at = EXCLUDED.settled_at, updated_at = now()
    RETURNING (xmax = 0) AS inserted
"""

_UPSERT_ITEM = """
    INSERT INTO payment_settlement_items (
        gateway_settlement_id, entity_id, entity_type, gateway_order_id, gateway_payment_id,
        amount_paise, fee_paise, tax_paise, credit_paise, debit_paise, currency, settled_at
    ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
    ON CONFLICT (gateway_settlement_id, entity_id, entity_type) DO UPDATE SET
        gateway_order_id = EXCLUDED.gateway_order_id, gateway_payment_id = EXCLUDED.gateway_payment_id,
        amount_paise = EXCLUDED.amount_paise, fee_paise = EXCLUDED.fee_paise,
        tax_paise = EXCLUDED.tax_paise, credit_paise = EXCLUDED.credit_paise,
        debit_paise = EXCLUDED.debit_paise, currency = EXCLUDED.currency,
        settled_at = EXCLUDED.settled_at
    RETURNING (xmax = 0) AS inserted
"""


async def store(conn: asyncpg.Connection, settlements: list[dict], recon: list[dict], source: str) -> dict:
    """Upsert parsed settlements and their items in one transaction."""
    counts = {"settlements_new": 0, "settlements_updated": 0, "items_new": 0, "items_updated": 0, "items_skipped": 0}
    seen_settlements: set[str] = set()
    seen_items: set[tuple] = set()
    async with conn.transaction():
        for raw in settlements:
            row = parse_settlement(raw)
            if row["gateway_settlement_id"] in seen_settlements:
                continue
            seen_settlements.add(row["gateway_settlement_id"])
            inserted = await conn.fetchval(
                _UPSERT_SETTLEMENT,
                row["gateway_settlement_id"], row["status"], row["gross_paise"], row["fees_paise"],
                row["tax_paise"], row["net_paise"], row["currency"], row["utr"], row["settled_at"], source,
            )
            counts["settlements_new" if inserted else "settlements_updated"] += 1
        for raw in recon:
            item = parse_recon_item(raw)
            key = item and (item["gateway_settlement_id"], item["entity_id"], item["entity_type"])
            if not item or key in seen_items:
                counts["items_skipped"] += 1
                continue
            seen_items.add(key)
            inserted = await conn.fetchval(
                _UPSERT_ITEM,
                item["gateway_settlement_id"], item["entity_id"], item["entity_type"],
                item["gateway_order_id"], item["gateway_payment_id"], item["amount_paise"],
                item["fee_paise"], item["tax_paise"], item["credit_paise"], item["debit_paise"],
                item["currency"], item["settled_at"],
            )
            counts["items_new" if inserted else "items_updated"] += 1
    return counts


async def import_settlements(
    conn: asyncpg.Connection, client, start: date, end: date, actor_user_id: Optional[str] = None,
    use_fixture: bool = False,
) -> dict:
    """Fetch settlements for a period (or the sample fixture) and store them."""
    if end < start:
        raise ValueError("end date is before start date")
    if (end - start).days > 31:
        raise ValueError("import at most 31 days at a time")
    event = AuditEvent(
        "settlement.import", source="admin", actor_user_id=actor_user_id,
        request={"from": start.isoformat(), "to": end.isoformat(), "fixture": use_fixture},
    )
    async with audited(event):
        if use_fixture:
            settlements, recon = load_fixture()
        else:
            settlements, recon = await run_in_threadpool(fetch_from_gateway, client, start, end)
        counts = await store(conn, settlements, recon, "fixture" if use_fixture else "api")
        counts.update(fetched_settlements=len(settlements), fetched_items=len(recon),
                      source="fixture" if use_fixture else "api")
        event.response = counts
    return counts
