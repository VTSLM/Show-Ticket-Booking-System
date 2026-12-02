"""The real TicketFlow API with a load-test login, for scripts/perf/payment_concurrency.py.

Firebase sign-in is replaced by "Authorization: Bearer loadtest:<user uuid>".
It refuses to start unless DATABASE_URL points at a local database, so it can
never run against the shared Supabase project.

    cd backend && PYTHONPATH=. .venv/bin/uvicorn --app-dir ../scripts/perf payment_load_app:app --port 8765
"""
import json
import os
from types import SimpleNamespace
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import HTTPException, Request

host = urlparse(os.environ.get("DATABASE_URL", "")).hostname
if host not in ("localhost", "127.0.0.1"):
    raise SystemExit("payment_load_app only runs against a local DATABASE_URL")

import main as application
from dependencies import get_current_user
from main import app
from routers import payments
from services import payment_recovery
from services.payment_gateway import fetch_order_payments

if not payments.RAZORPAY_KEY_ID.startswith("rzp_test_") or not os.environ.get("RAZORPAY_WEBHOOK_SECRET"):
    raise SystemExit("payment_load_app requires Test Mode keys and a disposable webhook secret")


async def _load_test_user(request: Request) -> dict:
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    if not token.startswith("loadtest:"):
        raise HTTPException(status_code=401, detail="load-test token required")
    return {"id": token.split(":", 1)[1], "roles": ["customer"], "role": "customer"}


app.dependency_overrides[get_current_user] = _load_test_user

# The real signature check and durable inbox must accept a capture before the
# local gateway adapter can report it. Production never imports this module.
_queue_webhook = payments.queue_webhook
_captures = {}
_fixture_orders = os.environ.get("PAYMENT_LOAD_FIXTURE_ORDERS") == "1"


async def _queue_fixture(conn, body, signature, secret, event_id, **kwargs):
    result = await _queue_webhook(conn, body, signature, secret, event_id, **kwargs)
    if result == "queued" and event_id.startswith("loadCapture"):
        event = json.loads(body)
        if event["event"] == "payment.captured":
            payment = event["payload"]["payment"]["entity"]
            _captures[payment["order_id"]] = payment
    return result


async def _lookup(order_id):
    if order_id in _captures:
        return [_captures[order_id]]
    if _fixture_orders and order_id.startswith("order_load"):
        return []
    return await fetch_order_payments(order_id)


async def _skip_fixture_email(*_args):
    pass


payments.queue_webhook = _queue_fixture
payments.fetch_order_payments = _lookup
payment_recovery.fetch_order_payments = _lookup
application.email_paid_booking_ticket = _skip_fixture_email

if _fixture_orders:
    def _create_fixture_order(data, *, timeout):
        return {"id": f"order_load{uuid4().hex}", "amount": data["amount"], "currency": data["currency"]}

    payments.get_razorpay = lambda: SimpleNamespace(order=SimpleNamespace(create=_create_fixture_order))
