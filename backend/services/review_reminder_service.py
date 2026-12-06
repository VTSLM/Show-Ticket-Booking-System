"""
"How was the show?" reminders.

One hour after a show ends, everyone who attended it and has not reviewed the
event yet gets an in-app notification with a link to the review page. A review
written after the show is the one that earns the TF Verified badge.

``send_due_review_reminders`` is called from the background loop in ``main.py``.
It is safe to run as often as you like: ``review_reminders`` has one row per
user and event, so nobody is reminded twice.
"""
import asyncpg

REMINDER_DELAY = "1 hour"      # how long after the show ends the reminder is sent
REMINDER_WINDOW = "3 days"     # shows that ended longer ago than this are not reminded

# Attendee = booking is confirmed or completed, and the show was not cancelled.
# Skipped: anyone who already has a review (a draft counts) for the event.
SEND_DUE_REMINDERS_SQL = f"""
WITH due AS (
    SELECT DISTINCT ON (b.user_id, s.event_id)
           b.user_id, s.event_id, s.id AS show_id, e.title AS event_title
    FROM bookings b
    JOIN shows  s ON s.id = b.show_id
    JOIN events e ON e.id = s.event_id
    WHERE b.status::text IN ('confirmed', 'completed')
      AND s.status::text <> 'cancelled'
      AND s.end_time <= now() - interval '{REMINDER_DELAY}'
      AND s.end_time >  now() - interval '{REMINDER_WINDOW}'
      AND NOT EXISTS (
            SELECT 1 FROM reviews r
            WHERE r.user_id = b.user_id AND r.event_id = s.event_id)
      AND NOT EXISTS (
            SELECT 1 FROM review_reminders rr
            WHERE rr.user_id = b.user_id AND rr.event_id = s.event_id)
    ORDER BY b.user_id, s.event_id, s.end_time DESC
),
marked AS (
    INSERT INTO review_reminders (user_id, event_id, show_id)
    SELECT user_id, event_id, show_id FROM due
    ON CONFLICT (user_id, event_id) DO NOTHING
    RETURNING user_id, event_id
)
INSERT INTO notifications (user_id, event_name, payload)
SELECT d.user_id,
       'review.reminder',
       jsonb_build_object(
           'event_id', d.event_id,
           'show_id', d.show_id,
           'event_title', d.event_title)
FROM due d
JOIN marked m ON m.user_id = d.user_id AND m.event_id = d.event_id
RETURNING id
"""


async def send_due_review_reminders(conn: asyncpg.Connection) -> int:
    """Create the reminders that are due now. Returns how many were sent."""
    rows = await conn.fetch(SEND_DUE_REMINDERS_SQL)
    return len(rows)
