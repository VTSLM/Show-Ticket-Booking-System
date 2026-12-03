"""Show scheduling rules (#265).

Two shows on the same screen must not overlap, and the screen needs a
15-minute gap between shows for cleaning and seating. Cancelled shows do not
block a slot.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException

CLEANING_GAP_MINUTES = 15
_IST = ZoneInfo("Asia/Kolkata")


def parse_time(value) -> datetime:
    """Accept a datetime or an ISO 8601 string (with "Z" or an offset)."""
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid date and time: {value}")
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def check_order(start: datetime, end: datetime) -> None:
    if end <= start:
        raise HTTPException(status_code=400, detail="The show must end after it starts.")


async def find_clash(conn, screen_id: str, start: datetime, end: datetime,
                     exclude_show_id: Optional[str] = None):
    """Return the first show on this screen that is closer than the cleaning gap, or None."""
    return await conn.fetchrow(
        """SELECT s.id, s.start_time, s.end_time, e.title
             FROM shows s
             JOIN events e ON e.id = s.event_id
            WHERE s.screen_id = $1::uuid
              AND s.status <> 'cancelled'
              AND ($4::uuid IS NULL OR s.id <> $4::uuid)
              AND s.start_time < $3::timestamptz + make_interval(mins => $5)
              AND $2::timestamptz < s.end_time + make_interval(mins => $5)
            ORDER BY s.start_time
            LIMIT 1""",
        screen_id, start, end, exclude_show_id, CLEANING_GAP_MINUTES,
    )


def _fmt(dt: datetime) -> str:
    return dt.astimezone(_IST).strftime("%d %b %Y, %I:%M %p").replace(" 0", " ").lstrip("0")


async def assert_slot_free(conn, screen_id: str, start: datetime, end: datetime,
                           exclude_show_id: Optional[str] = None) -> None:
    """Raise 409 if the screen is busy, naming the show in the way."""
    check_order(start, end)
    clash = await find_clash(conn, screen_id, start, end, exclude_show_id)
    if clash:
        raise HTTPException(
            status_code=409,
            detail=(
                f"This screen already has '{clash['title']}' from {_fmt(clash['start_time'])} "
                f"to {_fmt(clash['end_time'])} IST. Shows on the same screen need at least "
                f"{CLEANING_GAP_MINUTES} minutes between them for cleaning."
            ),
        )
