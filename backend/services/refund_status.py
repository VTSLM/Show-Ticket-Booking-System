"""One mapping for refund statuses, shared by the customer and admin views.

Older code wrote several spellings (PROCESSED, REFUNDED, PROCESSING, REFUND_FAILED,
lowercase variants). Every API response goes through ``normalize`` so both
views show the same four states, and new writes use ``BOOKING_VALUE``.
"""
from typing import Optional

PENDING = "pending"
REFUNDED = "refunded"
FAILED = "failed"
NOT_APPLICABLE = "not_applicable"

CANONICAL = (PENDING, REFUNDED, FAILED, NOT_APPLICABLE)

LABELS = {
    PENDING: "Refund pending",
    REFUNDED: "Refunded",
    FAILED: "Refund failed",
    NOT_APPLICABLE: "No refund",
}

# Every raw value we have seen in bookings.refund_status / refunds.status.
_RAW_TO_CANONICAL = {
    "PENDING": PENDING,
    "INITIATED": PENDING,
    "PROCESSING": PENDING,
    "RETRY_SCHEDULED": PENDING,
    "CREATED": PENDING,
    "PROCESSED": REFUNDED,
    "REFUNDED": REFUNDED,
    "SUCCESSFUL": REFUNDED,
    "COMPLETED": REFUNDED,
    "FAILED": FAILED,
    "REFUND_FAILED": FAILED,
    "NOT_APPLICABLE": NOT_APPLICABLE,
    "NON_REFUNDABLE": NOT_APPLICABLE,
}

# What we store in bookings.refund_status from now on.
BOOKING_VALUE = {
    PENDING: "PENDING",
    REFUNDED: "REFUNDED",
    FAILED: "REFUND_FAILED",
    NOT_APPLICABLE: "NOT_APPLICABLE",
}

# What we store in refunds.status from now on.
REFUND_ROW_VALUE = {
    PENDING: "PENDING",
    REFUNDED: "PROCESSED",
    FAILED: "FAILED",
    NOT_APPLICABLE: "NOT_APPLICABLE",
}


def normalize(raw: Optional[str]) -> str:
    """Map any stored or gateway spelling to one of the four canonical states."""
    if not raw:
        return NOT_APPLICABLE
    key = str(raw).strip().upper()
    if key.lower() in CANONICAL:
        return key.lower()
    return _RAW_TO_CANONICAL.get(key, PENDING)


def raw_values_for(canonical_or_raw: str) -> list[str]:
    """All stored spellings that mean the same thing (for SQL filters)."""
    target = normalize(canonical_or_raw)
    values = [raw for raw, canon in _RAW_TO_CANONICAL.items() if canon == target]
    values.append(target.upper())
    return sorted(set(values))


def from_gateway(razorpay_status: Optional[str]) -> str:
    """Razorpay refund entity status: pending | processed | failed."""
    return normalize(razorpay_status or "pending")


def with_status_fields(row: dict, key: str = "refund_status") -> dict:
    """Return a copy of ``row`` with a canonical status and a display label."""
    out = dict(row)
    canon = normalize(out.get(key))
    out[key] = canon
    out[f"{key}_label"] = LABELS[canon]
    return out
