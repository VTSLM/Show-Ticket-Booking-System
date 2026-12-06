"""One hour after a show ends, attendees who have not reviewed get a reminder."""
import re
from unittest.mock import AsyncMock

import pytest

from services import review_reminder_service as svc


def _sql() -> str:
    return re.sub(r"\s+", " ", svc.SEND_DUE_REMINDERS_SQL)


def test_reminder_is_sent_one_hour_after_the_show_ends():
    assert svc.REMINDER_DELAY == "1 hour"
    assert "s.end_time <= now() - interval '1 hour'" in _sql()


def test_old_shows_are_not_reminded_after_the_window():
    assert "s.end_time > now() - interval '3 days'" in _sql()


def test_only_attendees_of_shows_that_took_place_are_reminded():
    sql = _sql()
    assert "b.status::text IN ('confirmed', 'completed')" in sql
    assert "s.status::text <> 'cancelled'" in sql


def test_people_who_already_reviewed_are_skipped_even_with_a_draft():
    sql = _sql()
    assert "NOT EXISTS ( SELECT 1 FROM reviews r WHERE r.user_id = b.user_id AND r.event_id = s.event_id)" in sql


def test_a_reminder_is_never_sent_twice_for_the_same_event():
    sql = _sql()
    assert "NOT EXISTS ( SELECT 1 FROM review_reminders rr" in sql
    assert "ON CONFLICT (user_id, event_id) DO NOTHING" in sql
    # one reminder even when the user watched two shows of the event
    assert "DISTINCT ON (b.user_id, s.event_id)" in sql


def test_notification_carries_the_event_for_the_link():
    sql = _sql()
    assert "'review.reminder'" in sql
    assert "'event_id', d.event_id" in sql
    assert "'event_title', d.event_title" in sql


@pytest.mark.asyncio
async def test_send_due_reminders_returns_how_many_were_sent():
    conn = AsyncMock()
    conn.fetch.return_value = [{"id": "n1"}, {"id": "n2"}]
    assert await svc.send_due_review_reminders(conn) == 2
    conn.fetch.assert_awaited_once_with(svc.SEND_DUE_REMINDERS_SQL)


@pytest.mark.asyncio
async def test_send_due_reminders_returns_zero_when_nothing_is_due():
    conn = AsyncMock()
    conn.fetch.return_value = []
    assert await svc.send_due_review_reminders(conn) == 0


def test_background_loop_runs_the_reminders():
    import inspect
    import main

    assert "send_due_review_reminders" in inspect.getsource(main._cleanup_expired_locks)
