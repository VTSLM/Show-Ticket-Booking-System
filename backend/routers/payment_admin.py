"""Admin payment finance endpoints: reconciliation, settlements, availability, audit trail."""
import json
from datetime import date
from typing import Optional

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from database import get_conn
from dependencies import require_role
from routers.payments import get_razorpay
from services import payment_availability, reconciliation, settlements

router = APIRouter(prefix="/api/admin/payments", tags=["admin-payments"])
require_admin = require_role("admin")


class SettlementImportRequest(BaseModel):
    from_date: date
    to_date: date
    use_fixture: bool = False


@router.get("/reconciliation")
async def get_reconciliation(
    from_date: date = Query(..., alias="from"),
    to_date: date = Query(..., alias="to"),
    admin: dict = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
):
    try:
        return await reconciliation.build_report(conn, get_razorpay(), from_date, to_date, str(admin["id"]))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Razorpay records could not be loaded. Try again shortly.") from exc


@router.post("/settlements/import")
async def import_settlements(
    req: SettlementImportRequest,
    admin: dict = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
):
    try:
        return await settlements.import_settlements(
            conn, get_razorpay(), req.from_date, req.to_date, str(admin["id"]), use_fixture=req.use_fixture,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Settlements could not be imported. Try again shortly.") from exc


@router.get("/settlements")
async def list_settlements(
    limit: int = Query(50, ge=1, le=200),
    admin: dict = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
):
    rows = await conn.fetch(
        """SELECT s.gateway_settlement_id, s.status, s.gross_paise, s.fees_paise, s.tax_paise,
                  s.net_paise, s.currency, s.utr, s.settled_at, s.source, s.imported_at, s.updated_at,
                  (SELECT count(*) FROM payment_settlement_items i
                    WHERE i.gateway_settlement_id = s.gateway_settlement_id) AS item_count
           FROM payment_settlements s
           ORDER BY s.settled_at DESC NULLS LAST
           LIMIT $1""",
        limit,
    )
    return [dict(r) for r in rows]


@router.get("/availability")
async def get_availability(
    days: int = Query(30, ge=1, le=365),
    admin: dict = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
):
    return await payment_availability.availability_report(conn, days)


@router.get("/audit")
async def list_audit(
    booking_id: Optional[str] = None,
    payment_id: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    admin: dict = Depends(require_admin),
    conn: asyncpg.Connection = Depends(get_conn),
):
    conditions, params = [], []
    if booking_id:
        params.append(booking_id)
        conditions.append(f"booking_id::text = ${len(params)}")
    if payment_id:
        params.append(payment_id)
        conditions.append(f"gateway_payment_id = ${len(params)}")
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    params.append(limit)
    rows = await conn.fetch(
        f"""SELECT id, created_at, operation, source, outcome, booking_id, gateway_order_id,
                   gateway_payment_id, gateway_refund_id, gateway_settlement_id, gateway_event_id,
                   amount_paise, currency, http_status, duration_ms, request, response, error
            FROM payment_audit_log {where}
            ORDER BY created_at DESC LIMIT ${len(params)}""",
        *params,
    )
    out = []
    for r in rows:
        row = dict(r)
        for key in ("request", "response"):
            if isinstance(row.get(key), str):
                row[key] = json.loads(row[key])
        out.append(row)
    return out
