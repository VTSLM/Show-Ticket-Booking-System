import re

from routers.reviews import VERIFIED_ATTENDEE_SQL, VERIFIED_PENDING_SQL, WATCHED_SHOW_ORDER_SQL
from schemas.reviews import ReviewOut


def _flat(sql: str) -> str:
    return re.sub(r"\s+", " ", sql)


def test_verified_needs_review_written_after_the_show_ended():
    sql = _flat(VERIFIED_ATTENDEE_SQL)
    # the review's last edit must come after the show's end, so a ticket bought
    # before the show (or a review posted before it) is not enough
    assert "s.end_time <= r.updated_at" in sql
    assert "s.status::text <> 'cancelled'" in sql


def test_verified_still_requires_a_ticket_or_confirmed_booking_for_that_show():
    sql = _flat(VERIFIED_ATTENDEE_SQL)
    assert "t.show_id = s.id" in sql and "t.status IN ('valid', 'used')" in sql
    assert "b.show_id = s.id" in sql and "'confirmed', 'completed'" in sql


def test_pending_is_a_ticket_holder_whose_review_is_not_verified_yet():
    sql = _flat(VERIFIED_PENDING_SQL)
    assert sql.startswith("( NOT ") and "s.end_time <= r.updated_at" in sql


def test_review_schema_carries_both_flags_defaulting_to_false():
    fields = ReviewOut.model_fields
    assert fields["is_verified_attendee"].default is False
    assert fields["is_verified_pending"].default is False


def test_watched_show_prefers_the_latest_show_that_already_ended():
    sql = _flat(WATCHED_SHOW_ORDER_SQL)
    assert sql.startswith("(s.end_time <= now()) DESC")
    assert "CASE WHEN s.end_time <= now() THEN s.start_time END DESC" in sql
