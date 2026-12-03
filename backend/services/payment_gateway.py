import asyncio
import logging
import time

import httpx

from config import RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET

logger = logging.getLogger("uvicorn.error.payment_gateway")
STATUS_TIMEOUT = 15


class GatewayUnavailable(Exception):
    pass


def log_operation(operation, outcome, started, *, order_id=None, payment_id=None, status=None,
                  amount_paise=None, currency=None):
    # Allowlisted fields only. Never log the SDK exception, authentication or payloads.
    logger.info(
        "payment operation=%s outcome=%s order_id=%s payment_id=%s provider_status=%s "
        "amount_paise=%s currency=%s elapsed_ms=%d",
        operation, outcome, order_id, payment_id, status, amount_paise, currency,
        round((time.monotonic() - started) * 1000),
    )


async def fetch_order_payments(order_id: str) -> list[dict]:
    started = time.monotonic()
    status = None
    try:
        if not RAZORPAY_KEY_ID.startswith("rzp_test_") or not RAZORPAY_KEY_SECRET:
            raise GatewayUnavailable()
        async with asyncio.timeout(STATUS_TIMEOUT):
            async with httpx.AsyncClient(auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET), timeout=10) as client:
                response = await client.get(
                    f"https://api.razorpay.com/v1/orders/{order_id}/payments",
                    params={"count": 100},
                )
                status = response.status_code
                response.raise_for_status()
                result = response.json()
                items = result.get("items") if isinstance(result, dict) else None
                if (not isinstance(items, list) or len(items) >= 100
                        or any(not isinstance(item, dict) or item.get("order_id") != order_id for item in items)):
                    raise GatewayUnavailable()
    except (httpx.HTTPError, TimeoutError, ValueError, GatewayUnavailable):
        log_operation("fetch_order_payments", "unavailable", started, order_id=order_id, status=status)
        raise GatewayUnavailable() from None

    log_operation("fetch_order_payments", "ok", started, order_id=order_id, status=status)
    return items
