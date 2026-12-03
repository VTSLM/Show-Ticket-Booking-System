"""Payment availability from the audit trail (payment gateway NFR-07).

Each audited payment operation counts as one attempt. Client mistakes
(``rejected``: bad signature, wrong booking, ...) are not failures of the
service. Gateway failures and our own failures are reported separately, so the
99.9% target can be judged for TicketFlow alone and end to end.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

import asyncpg

TARGET = 0.999
MIN_WINDOW_DAYS = 30
# At 99.9%, fewer than ~1000 attempts cannot tell 99.9% from 100%.
MIN_ATTEMPTS = 1000
OPERATIONS = ("payment.order.create", "payment.verify", "refund.create")
OPERATION_PREFIXES = ("webhook.",)

SQL = """
    SELECT date_trunc('day', created_at AT TIME ZONE 'Asia/Kolkata')::date AS day,
           operation, outcome, count(*) AS n,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms) AS p95_ms,
           min(created_at) AS first_at, max(created_at) AS last_at
    FROM payment_audit_log
    WHERE created_at >= $1 AND created_at < $2
      AND (operation = ANY($3::text[]) OR operation LIKE 'webhook.%')
    GROUP BY 1, 2, 3
    ORDER BY 1
"""


def _ratio(ok: int, bad: int) -> Optional[float]:
    total = ok + bad
    return round(ok / total, 6) if total else None


def summarize(rows: list[dict], start: datetime, end: datetime) -> dict:
    """Pure aggregation of grouped audit rows into the availability report."""
    totals = {"success": 0, "pending": 0, "rejected": 0, "gateway_error": 0, "app_error": 0}
    by_op: dict[str, dict] = {}
    by_day: dict[str, dict] = {}
    first: Optional[datetime] = None
    last: Optional[datetime] = None
    for r in rows:
        n = int(r["n"])
        outcome = r["outcome"] if r["outcome"] in totals else "app_error"
        totals[outcome] += n
        op = by_op.setdefault(r["operation"], {k: 0 for k in totals})
        op[outcome] += n
        day = by_day.setdefault(str(r["day"]), {k: 0 for k in totals})
        day[outcome] += n
        if r.get("first_at") and (first is None or r["first_at"] < first):
            first = r["first_at"]
        if r.get("last_at") and (last is None or r["last_at"] > last):
            last = r["last_at"]

    ok = totals["success"] + totals["pending"]
    attempts = ok + totals["gateway_error"] + totals["app_error"]
    observed_days = ((last - first).total_seconds() / 86400) if first and last else 0.0
    end_to_end = _ratio(ok, totals["gateway_error"] + totals["app_error"])
    app_only = _ratio(ok, totals["app_error"])

    reasons = []
    if observed_days < MIN_WINDOW_DAYS:
        reasons.append(f"observation window is {observed_days:.1f} days; need at least {MIN_WINDOW_DAYS}")
    if attempts < MIN_ATTEMPTS:
        reasons.append(f"{attempts} attempts recorded; need at least {MIN_ATTEMPTS}")
    verdict = "unverified" if reasons else ("met" if (app_only or 0) >= TARGET else "not_met")

    def _per(group: dict) -> dict:
        g_ok = group["success"] + group["pending"]
        return {**group, "availability": _ratio(g_ok, group["gateway_error"] + group["app_error"]),
                "app_availability": _ratio(g_ok, group["app_error"])}

    return {
        "target": TARGET,
        "window": {"from": start.isoformat(), "to": end.isoformat(),
                   "first_event": first.isoformat() if first else None,
                   "last_event": last.isoformat() if last else None,
                   "observed_days": round(observed_days, 2)},
        "attempts": attempts,
        "totals": totals,
        "availability": end_to_end,
        "app_availability": app_only,
        "gateway_failure_share": _ratio(totals["gateway_error"], ok + totals["app_error"]),
        "verdict": verdict,
        "unverified_reasons": reasons,
        "by_operation": {k: _per(v) for k, v in sorted(by_op.items())},
        "by_day": [{"day": k, **_per(v)} for k, v in sorted(by_day.items())],
        "notes": [
            "availability counts gateway and TicketFlow failures; app_availability excludes gateway failures",
            "rejected requests (bad signature, wrong booking, validation) are client errors and not counted",
        ],
    }


async def availability_report(conn: asyncpg.Connection, days: int = 30, now: Optional[datetime] = None) -> dict:
    end = now or datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    rows = [dict(r) for r in await conn.fetch(SQL, start, end, list(OPERATIONS))]
    return summarize(rows, start, end)
