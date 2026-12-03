"""Payment gateway NFR-08: peak concurrent checkout test.

N users (default 50) each hold a pending booking and pay at the same moment:
  1. double-click Pay        -> 2 concurrent POST /api/payments/orders
  2. check earlier attempts  -> GET  /api/payments/booking/{id}/attempts
  3. deliver a signed captured-payment fixture -> POST /api/payments/webhook
  4. Razorpay success handler fires twice (browser + retry)
                             -> 2 concurrent POST /api/payments/orders/{id}/verify
Orders are created in Razorpay TEST mode. Captures are simulated by the
local webhook fixture. No payment is charged. The database is checked for
duplicate orders, payments, receipts, tickets and seats.

Runs only against a LOCAL database (never the shared Supabase):
    cd backend
    DATABASE_URL=postgresql://postgres@localhost:5433/ticketflow_test DATABASE_SSL=disable \
      PYTHONPATH=. .venv/bin/python ../scripts/perf/payment_concurrency.py --users 50
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import os
import platform
import secrets
import statistics
import sys
import time
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import asyncpg
import httpx

ROOT = Path(__file__).resolve().parents[2]
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"


def _guard() -> str:
    url = os.environ.get("DATABASE_URL", "")
    if urlparse(url).hostname not in ("localhost", "127.0.0.1"):
        raise SystemExit("Refusing to run: DATABASE_URL must point at a local database.")
    from config import RAZORPAY_KEY_ID

    if not RAZORPAY_KEY_ID.startswith("rzp_test_"):
        raise SystemExit("Refusing to run: Razorpay key is not a test-mode key.")
    return url


async def seed(conn: asyncpg.Connection, users: int, run_id: str) -> list[dict]:
    """One show with a seat per user and a pending booking per user."""
    from services.terms_service import resolve_show_terms

    terms_text, terms_hash, _ = resolve_show_terms(None, None)
    venue = await conn.fetchval("INSERT INTO venues (name, city) VALUES ($1, 'Loadtest') RETURNING id", f"Load venue {run_id}")
    screen = await conn.fetchval(
        "INSERT INTO screens (venue_id, name, capacity) VALUES ($1, 'Screen 1', $2) RETURNING id", venue, users
    )
    event = await conn.fetchval(
        "INSERT INTO events (title, event_type, status) VALUES ($1, 'movie', 'published') RETURNING id",
        f"Load test {run_id}",
    )
    start = datetime.now(UTC) + timedelta(days=3)
    show = await conn.fetchval(
        "INSERT INTO shows (event_id, screen_id, start_time, end_time) VALUES ($1, $2, $3, $4) RETURNING id",
        event, screen, start, start + timedelta(hours=2),
    )
    out = []
    for n in range(users):
        user = await conn.fetchval(
            "INSERT INTO users (firebase_uid, name, email) VALUES ($1, $2, $3) RETURNING id",
            f"loadtest-{run_id}-{n}", f"Load user {n}", f"load{n}.{run_id}@example.invalid",
        )
        seat = await conn.fetchval(
            "INSERT INTO seats (screen_id, row_label, seat_number) VALUES ($1, 'A', $2) RETURNING id", screen, n + 1
        )
        show_seat = await conn.fetchval(
            """INSERT INTO show_seats (show_id, seat_id, price, status, locked_by, locked_until)
               VALUES ($1, $2, 250, 'locked', $3, now() + interval '15 minutes') RETURNING id""",
            show, seat, user,
        )
        booking = await conn.fetchval(
            """INSERT INTO bookings (booking_number, user_id, show_id, total_amount, subtotal_amount, status)
               VALUES ($1, $2, $3, 250, 250, 'pending') RETURNING id""",
            f"LT-{run_id}-{n}", user, show,
        )
        await conn.execute(
            "INSERT INTO booking_seats (booking_id, show_seat_id, unit_price) VALUES ($1, $2, 250)", booking, show_seat
        )
        await conn.execute(
            """INSERT INTO terms_acceptances (user_id, show_id, booking_id, terms_hash, terms_text)
               VALUES ($1, $2, $3, $4, $5)""",
            user, show, booking, terms_hash, terms_text,
        )
        out.append({"user": str(user), "booking": str(booking), "show_seat": str(show_seat)})
    return out


class Recorder:
    def __init__(self):
        self.calls: list[tuple[str, int, float]] = []
        self.gateway_rate_limited = 0

    async def call(self, client: httpx.AsyncClient, name: str, method: str, url: str, user: str, **kw):
        t0 = time.perf_counter()
        try:
            headers = {"Authorization": f"Bearer loadtest:{user}", **kw.pop("headers", {})}
            r = await client.request(method, url, headers=headers, **kw)
            status, body = r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else {})
            if name == "create_order" and status == 503 and "retry-after" in r.headers:
                self.gateway_rate_limited += 1
        except httpx.HTTPError as exc:
            status, body = 0, {"error": type(exc).__name__}
        self.calls.append((name, status, (time.perf_counter() - t0) * 1000))
        return status, body


async def one_user(client, rec: Recorder, u: dict, start: asyncio.Event, key_secret: str, webhook_secret: str) -> dict:
    await start.wait()
    b = u["booking"]
    orders = await asyncio.gather(*[
        rec.call(client, "create_order", "POST", "/api/payments/orders", u["user"], json={"booking_id": b})
        for _ in range(2)
    ])
    order_ids = {body.get("razorpay_order_id") for s, body in orders if s == 200}
    await rec.call(client, "attempts", "GET", f"/api/payments/booking/{b}/attempts", u["user"])
    if len(order_ids) != 1:
        return {"booking": b, "order_ids": list(order_ids), "verified": 0}
    order_id = order_ids.pop()
    order = next(body for status, body in orders if status == 200)
    payment_id = "pay_LT" + uuid.uuid4().hex[:12]
    event_id = "loadCapture" + uuid.uuid4().hex
    body = json.dumps({
        "event": "payment.captured", "created_at": int(time.time()),
        "payload": {"payment": {"entity": {
            "id": payment_id, "order_id": order_id, "status": "captured",
            "amount": order["amount"], "currency": order["currency"],
        }}},
    }).encode()
    status, delivered = await rec.call(
        client, "webhook", "POST", "/api/payments/webhook", u["user"], content=body, headers={
            "Content-Type": "application/json",
            "X-Razorpay-Event-Id": event_id,
            "X-Razorpay-Signature": hmac.new(webhook_secret.encode(), body, hashlib.sha256).hexdigest(),
        },
    )
    if status != 200 or delivered.get("status") != "queued":
        return {"booking": b, "order_ids": [order_id], "verified": 0}
    sig = hmac.new(key_secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    payload = {"razorpay_order_id": order_id, "razorpay_payment_id": payment_id, "razorpay_signature": sig}
    verifies = await asyncio.gather(*[
        rec.call(client, "verify", "POST", f"/api/payments/orders/{b}/verify", u["user"], json=payload)
        for _ in range(2)
    ])
    receipts = [body["receipt_number"] for s, body in verifies
                if s == 200 and body.get("status") == "success" and body.get("receipt_number")]
    return {"booking": b, "order_ids": [order_id], "receipts": receipts}


async def check_db(conn: asyncpg.Connection, seeded: list[dict]) -> dict:
    ids = [u["booking"] for u in seeded]
    q = lambda sql: conn.fetchval(sql, ids)
    per_booking_max = lambda table: conn.fetchval(
        f"SELECT COALESCE(max(n), 0) FROM (SELECT count(*) n FROM {table} WHERE booking_id = ANY($1::uuid[]) GROUP BY booking_id) x",
        ids,
    )
    return {
        "bookings_confirmed": await q("SELECT count(*) FROM bookings WHERE id = ANY($1::uuid[]) AND status = 'confirmed'"),
        "payment_orders": await q("SELECT count(*) FROM payment_orders WHERE booking_id = ANY($1::uuid[])"),
        "max_orders_per_booking": await per_booking_max("payment_orders"),
        "payments": await q("SELECT count(*) FROM payments WHERE booking_id = ANY($1::uuid[])"),
        "max_payments_per_booking": await per_booking_max("payments"),
        "receipts": await q("""SELECT count(*) FROM receipts r JOIN payments p ON p.id = r.payment_id
                               WHERE p.booking_id = ANY($1::uuid[])"""),
        "tickets": await q("SELECT count(*) FROM tickets WHERE booking_id = ANY($1::uuid[])"),
        "max_tickets_per_booking": await per_booking_max("tickets"),
        "seats_booked": await q("""SELECT count(*) FROM show_seats WHERE status = 'booked' AND id IN
                                   (SELECT show_seat_id FROM booking_seats WHERE booking_id = ANY($1::uuid[]))"""),
        "seats_in_two_bookings": await q("""SELECT count(*) FROM (SELECT show_seat_id FROM booking_seats
                                   WHERE booking_id = ANY($1::uuid[]) GROUP BY 1 HAVING count(*) > 1) x"""),
        "audit_rows": await q("SELECT count(*) FROM payment_audit_log WHERE booking_id = ANY($1::uuid[])"),
        "webhook_audit_rows": await q("""SELECT count(*) FROM payment_audit_log a
            JOIN payment_orders po ON po.razorpay_order_id = a.gateway_order_id
            WHERE po.booking_id = ANY($1::uuid[]) AND a.operation = 'payment.webhook'"""),
        "webhook_events": await q("""SELECT count(*) FROM payment_webhook_events e
            JOIN payment_orders po ON po.razorpay_order_id = e.razorpay_order_id
            WHERE po.booking_id = ANY($1::uuid[]) AND e.event_type = 'payment.captured'"""),
    }


def pctl(values: list[float], p: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, max(0, round(p / 100 * len(s)) - 1))]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--users", type=int, default=50)
    ap.add_argument("--fixture-orders", action="store_true",
                    help="Use local checkout order fixtures to isolate app/DB throughput from Razorpay.")
    args = ap.parse_args()
    db_url = _guard()
    from config import RAZORPAY_KEY_SECRET

    run_id = uuid.uuid4().hex[:8]
    conn = await asyncpg.connect(db_url)
    seeded = await seed(conn, args.users, run_id)
    print(f"seeded {len(seeded)} users with pending bookings (run {run_id})")

    webhook_secret = secrets.token_urlsafe(32)
    env = {**os.environ, "PYTHONPATH": str(ROOT / "backend"), "RAZORPAY_WEBHOOK_SECRET": webhook_secret,
           "PAYMENT_LOAD_FIXTURE_ORDERS": "1" if args.fixture_orders else "0"}
    server = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "uvicorn", "--app-dir", str(ROOT / "scripts/perf"), "payment_load_app:app",
        "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning",
        cwd=ROOT / "backend", env=env,
    )
    try:
        async with httpx.AsyncClient(base_url=BASE, timeout=60) as client:
            for _ in range(60):
                try:
                    if (await client.get("/health")).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                if server.returncode is not None:
                    raise RuntimeError("Load-test server exited before health check")
                await asyncio.sleep(0.5)
            else:
                raise RuntimeError("Load-test server never became healthy")
            rec = Recorder()
            start = asyncio.Event()
            tasks = [asyncio.create_task(one_user(client, rec, u, start, RAZORPAY_KEY_SECRET, webhook_secret)) for u in seeded]
            t0 = time.perf_counter()
            start.set()
            results = await asyncio.gather(*tasks)
            wall = time.perf_counter() - t0
    finally:
        if server.returncode is None:
            server.terminate()
        await asyncio.wait_for(server.wait(), timeout=10)

    db = await check_db(conn, seeded)
    await conn.close()

    by_name: dict[str, list[float]] = defaultdict(list)
    statuses: dict[str, Counter] = defaultdict(Counter)
    for name, status, ms in rec.calls:
        by_name[name].append(ms)
        statuses[name][status] += 1
    n = len(seeded)
    checks = {
        "every booking confirmed once": db["bookings_confirmed"] == n,
        "one Razorpay order per booking": db["payment_orders"] == n and db["max_orders_per_booking"] == 1,
        "one simulated payment record per booking": db["payments"] == n and db["max_payments_per_booking"] == 1,
        "one receipt per booking": db["receipts"] == n,
        "one ticket per booking": db["tickets"] == n and db["max_tickets_per_booking"] == 1,
        "one captured event and webhook audit per booking": db["webhook_events"] == n and db["webhook_audit_rows"] == n,
        "every seat booked, none twice": db["seats_booked"] == n and db["seats_in_two_bookings"] == 0,
        "double-clicks got the same order": all(len(r["order_ids"]) == 1 for r in results),
        "duplicate verify returned the same receipt": all(len(r.get("receipts", [])) == 2 and
                                                           len(set(r["receipts"])) == 1 for r in results),
        "all requests succeeded": len(rec.calls) == n * 6 and all(200 <= status < 300 for _, status, _ in rec.calls),
    }
    report = {
        "requirement": "NFR-08",
        "workload": {"concurrent_users": n, "requests_per_user": 6,
                     "pattern": "2x create order, 1x attempts check, 1x signed capture webhook, 2x verify"},
        "environment": {
            "date": datetime.now(UTC).isoformat(),
            "machine": f"{platform.system()} {platform.release()} {platform.machine()}, {os.cpu_count()} CPU",
            "server": "uvicorn, 1 worker, asyncpg pool max 10",
            "database": "local PostgreSQL 16 (all migrations applied)",
            "gateway": ("Local order and signed capture fixtures; no provider calls"
                        if args.fixture_orders else "Razorpay Test Mode orders; isolated signed capture fixtures; no charges"),
        },
        "requests": len(rec.calls),
        "wall_seconds": round(wall, 2),
        "throughput_rps": round(len(rec.calls) / wall, 1),
        "error_rate": round(sum(1 for _, s, _ in rec.calls if not 200 <= s < 300) / len(rec.calls), 4),
        "status_counts": {k: dict(v) for k, v in statuses.items()},
        "latency_ms": {k: {"p50": round(statistics.median(v)), "p95": round(pctl(v, 95)), "max": round(max(v))}
                       for k, v in by_name.items()},
        "gateway_rate_limited": rec.gateway_rate_limited,
        "database": db,
        "checks": checks,
        "passed": all(checks.values()),
    }
    out = ROOT / "docs/payment-gateway/results"
    out.mkdir(parents=True, exist_ok=True)
    mode = "fixture" if args.fixture_orders else "provider"
    timestamp = datetime.fromisoformat(report["environment"]["date"]).strftime("%Y-%m-%d_%H%M%S")
    path = out / f"nfr08_concurrency_combined_{mode}_{n}users_{timestamp}.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    print(f"saved {path}")
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
