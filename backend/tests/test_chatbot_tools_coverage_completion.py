"""Coverage completion for services.chatbot_tools without changing production code."""

import uuid
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from services import chatbot_tools as tools


USER = {"id": "11111111-1111-1111-1111-111111111111"}
NOW = datetime.now(timezone.utc)


def row(**kwargs):
    base = {
        "show_id": uuid.uuid4(),
        "start_time": NOW + timedelta(days=2),
        "dynamic_pricing": False,
        "event_id": uuid.uuid4(),
        "title": "Example Event",
        "event_type": "movie",
        "language": "Hindi",
        "genre": "Action, Sci-Fi",
        "duration_minutes": 120,
        "poster_url": "poster.jpg",
        "venue_name": "PVR",
        "city": "Ahmedabad",
        "address": "SG Highway",
        "base_price": 300,
        "available_seats": 20,
        "sold_seats": 5,
        "total_seats": 25,
    }
    base.update(kwargs)
    return base


@pytest.mark.parametrize(
    "value,expected",
    [
        (str(uuid.uuid4()), True),
        ("not-a-uuid", False),
        (None, False),
    ],
)
def test_helper_uuid(value, expected):
    assert tools._is_uuid(value) is expected


def test_helper_format_date_money_clip_and_genre():
    dt = datetime(2026, 1, 2, 18, 30, tzinfo=timezone.utc)
    assert tools._fmt_time(None) is None
    assert tools._fmt_time(dt).endswith("IST")
    assert tools._parse_date(None) is None
    assert tools._parse_date("2026-02-03junk") == date(2026, 2, 3)
    assert tools._parse_date("bad-date") is None
    assert tools._money(None) is None
    assert tools._money("12.345") == 12.35
    assert tools._clip(None) is None
    assert tools._clip("") == ""
    assert tools._clip("  hello   world  ") == "hello world"
    assert tools._clip("x" * 301, 300).endswith("…")
    assert tools._genre_words("Action, Sci-Fi drama") == {"action", "sci", "drama"}
    assert tools._genre_words(None) == set()


@pytest.mark.asyncio
async def test_upcoming_shows_builds_all_optional_filters(monkeypatch):
    conn = MagicMock()
    raw = row()
    conn.fetch = AsyncMock(return_value=[raw])
    monkeypatch.setattr(tools, "_with_dynamic_price", lambda item: {**item, "current_price": 333})

    out = await tools._upcoming_shows(
        conn,
        city=" Ahmedabad ",
        event_type="MOVIE",
        date_from=date(2026, 1, 1),
        date_to=date(2026, 1, 5),
        event_id=str(raw["event_id"]),
    )

    sql, *params = conn.fetch.call_args.args
    assert "lower(v.city) = lower($1)" in sql
    assert "e.event_type::text = $2" in sql
    assert "AT TIME ZONE 'Asia/Kolkata'" in sql
    assert "e.id = $5::uuid" in sql
    assert params == ["Ahmedabad", "movie", date(2026, 1, 1), date(2026, 1, 5), str(raw["event_id"])]
    assert out[0]["current_price"] == 333


@pytest.mark.asyncio
async def test_search_shows_valid_max_price_and_sort_paths(monkeypatch):
    conn = MagicMock()
    cheap = row(title="Cheap", current_price=100)
    expensive = row(title="Expensive", current_price=500)
    conn.fetch = AsyncMock(return_value=[cheap, expensive])
    monkeypatch.setattr(tools, "_with_dynamic_price", lambda item: item)

    # search_shows calls _with_ratings after grouping. Stub it for the
    # cheapest-sort case so this test exercises the sort branch without
    # requiring review-stat rows from the mocked connection.
    async def ratings(_conn, events):
        for event in events:
            event["avg_rating"] = None
            event["review_count"] = 0

    monkeypatch.setattr(tools, "_with_ratings", ratings)

    out = await tools.search_shows(conn, None, max_price=250, sort="cheapest")
    assert out["total_events"] == 1
    assert out["events"][0]["title"] == "Cheap"

    async def ratings_top(_conn, events):
        for event in events:
            event["avg_rating"] = 9.0 if event["title"] == "Cheap" else 7.0

    conn.fetch = AsyncMock(return_value=[cheap, expensive])
    monkeypatch.setattr(tools, "_with_ratings", ratings_top)
    out = await tools.search_shows(conn, None, sort="top_rated")
    assert out["events"][0]["title"] == "Cheap"


@pytest.mark.asyncio
async def test_upcoming_shows_ignores_invalid_event_type_and_empty_filters(monkeypatch):
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])
    monkeypatch.setattr(tools, "_with_dynamic_price", lambda item: item)
    assert await tools._upcoming_shows(conn, event_type="invalid", city="") == []
    sql, *params = conn.fetch.call_args.args
    assert "AND e.event_type::text = $" not in sql
    assert params == []


def test_show_card_and_group_by_event_limits_cards_and_handles_no_prices(monkeypatch):
    eid = uuid.uuid4()
    shows = [row(event_id=eid, title="Same", current_price=None, available_seats=None) for _ in range(4)]
    shows.append(row(event_id=uuid.uuid4(), title="No Price", current_price=None))
    grouped = tools._group_by_event(shows)
    first = next(e for e in grouped if e["event_id"] == str(eid))
    assert len(first["shows"]) == tools.SHOWS_PER_EVENT
    assert first["price_from"] is None
    assert first["upcoming_show_count"] == 4
    card = tools._show_card(shows[0])
    assert card["price_from"] is None
    assert card["seats_left"] == 0


@pytest.mark.asyncio
async def test_with_ratings_delegates(monkeypatch):
    seen = {}

    async def fake(conn, events):
        seen["conn"] = conn
        seen["events"] = events

    monkeypatch.setattr(tools, "_attach_ratings", fake)
    events = [{"event_id": "1"}]
    conn = MagicMock()
    assert await tools._with_ratings(conn, events) is None
    assert seen == {"conn": conn, "events": events}


@pytest.mark.asyncio
async def test_search_shows_language_query_invalid_price_and_top_rated(monkeypatch):
    shows = [
        row(title="Hindi Hit", language="Hindi", current_price=400),
        row(title="English Hit", language="English", current_price=100),
    ]

    async def upcoming(*args, **kwargs):
        return list(shows)

    async def ratings(conn, events):
        for e in events:
            e["avg_rating"] = 8.5 if e["title"] == "Hindi Hit" else None
            e["review_count"] = 2

    monkeypatch.setattr(tools, "_upcoming_shows", upcoming)
    monkeypatch.setattr(tools, "_with_ratings", ratings)

    out = await tools.search_shows(
        MagicMock(), None, language=" Hindi ", query="Hit", max_price="bad", sort="top_rated"
    )
    assert out["total_events"] == 1
    assert out["events"][0]["title"] == "Hindi Hit"


@pytest.mark.asyncio
async def test_search_shows_filters_date_and_event_type_and_empty_query(monkeypatch):
    seen = {}

    async def upcoming(conn, city, event_type, date_from, date_to):
        seen.update(city=city, event_type=event_type, date_from=date_from, date_to=date_to)
        return [row(title="A")]

    monkeypatch.setattr(tools, "_upcoming_shows", upcoming)
    monkeypatch.setattr(tools, "_with_ratings", AsyncMock())
    out = await tools.search_shows(
        MagicMock(),
        None,
        city="Ahmedabad",
        event_type="movie",
        date_from="2026-01-01",
        date_to="2026-01-02",
        query="   ",
    )
    assert out["total_events"] == 1
    assert seen == {
        "city": "Ahmedabad",
        "event_type": "movie",
        "date_from": date(2026, 1, 1),
        "date_to": date(2026, 1, 2),
    }


@pytest.mark.asyncio
async def test_resolve_event_uuid_hit_title_hit_and_misses(monkeypatch):
    conn = MagicMock()
    eid = uuid.uuid4()
    event = {"id": eid, "title": "Avengers", "event_type": "movie", "genre": "Action"}
    conn.fetchrow = AsyncMock(return_value=event)
    assert await tools._resolve_event(conn, event_id=str(eid)) == event

    conn.fetchrow = AsyncMock(return_value=None)
    conn.fetch = AsyncMock(return_value=[event, {"id": uuid.uuid4(), "title": "Comedy"}])
    monkeypatch.setattr(tools, "_fuzzy_score", lambda q, title, *rest: 0.8 if title == "Avengers" else 0.1)
    assert await tools._resolve_event(conn, title="avengers") == event

    monkeypatch.setattr(tools, "_fuzzy_score", lambda *args: 0.2)
    assert await tools._resolve_event(conn, title="unknown") is None
    assert await tools._resolve_event(conn, event_id="bad", title="") is None


@pytest.mark.asyncio
async def test_get_event_details_success_and_not_found(monkeypatch):
    eid = uuid.uuid4()
    event = {
        "id": eid,
        "title": "Film",
        "event_type": "movie",
        "genre": "Drama",
        "language": "Hindi",
        "duration_minutes": 120,
        "certificate": "U/A",
        "description": "hello",
    }
    monkeypatch.setattr(tools, "_resolve_event", AsyncMock(return_value=event))
    monkeypatch.setattr(tools, "_upcoming_shows", AsyncMock(return_value=[row(event_id=eid, address="A")]))
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"avg_rating": 8.2, "review_count": 4})
    out = await tools.get_event_details(conn, None, event_id=str(eid))
    assert out["age_rating"] == "U/A"
    assert out["avg_rating"] == 8.2
    assert out["review_count"] == 4
    assert out["upcoming_show_count"] == 1
    monkeypatch.setattr(tools, "_resolve_event", AsyncMock(return_value=None))
    assert await tools.get_event_details(conn, None) == tools.NOT_FOUND


@pytest.mark.asyncio
async def test_get_event_details_handles_missing_rating_and_description_clip(monkeypatch):
    eid = uuid.uuid4()
    event = {
        "id": eid,
        "title": "Film",
        "event_type": "movie",
        "genre": None,
        "language": None,
        "duration_minutes": None,
        "age_rating": None,
        "certificate": None,
        "description": "x" * 301,
    }
    monkeypatch.setattr(tools, "_resolve_event", AsyncMock(return_value=event))
    monkeypatch.setattr(tools, "_upcoming_shows", AsyncMock(return_value=[]))
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    out = await tools.get_event_details(conn, None)
    assert out["avg_rating"] is None
    assert out["review_count"] == 0
    assert out["age_rating"] is None
    assert out["description"].endswith("…")


@pytest.mark.asyncio
async def test_review_summary_handles_json_strings_lists_bad_json_and_empty_cache(monkeypatch):
    eid = uuid.uuid4()
    event = {"id": eid, "title": "Film"}
    monkeypatch.setattr(tools, "_resolve_event", AsyncMock(return_value=event))
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        side_effect=[
            {"avg_rating": 8.1, "review_count": 3},
            {
                "overall_summary": "great",
                "audience_liked": '["story", "cast", "music", "extra"]',
                "audience_disliked": "not json",
            },
        ]
    )
    out = await tools.get_review_summary(conn, None)
    assert out["people_liked"] == ["story", "cast", "music"]
    assert out["people_disliked"] == []
    assert out["summary"] == "great"

    conn.fetchrow = AsyncMock(side_effect=[None, None])
    out = await tools.get_review_summary(conn, None)
    assert out["avg_rating_out_of_10"] is None
    assert out["review_count"] == 0
    assert out["summary"] is None
    assert out["people_liked"] == []
    assert out["people_disliked"] == []


@pytest.mark.asyncio
async def test_review_summary_not_found_and_top_handles_list(monkeypatch):
    monkeypatch.setattr(tools, "_resolve_event", AsyncMock(return_value=None))
    assert await tools.get_review_summary(MagicMock(), None) == tools.NOT_FOUND

    eid = uuid.uuid4()
    monkeypatch.setattr(tools, "_resolve_event", AsyncMock(return_value={"id": eid, "title": "X"}))
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        side_effect=[
            {"avg_rating": None, "review_count": 0},
            {"overall_summary": None, "audience_liked": ["a", 2], "audience_disliked": []},
        ]
    )
    out = await tools.get_review_summary(conn, None)
    assert out["people_liked"] == ["a", "2"]


@pytest.mark.asyncio
async def test_recommend_user_personalization_and_default(monkeypatch):
    e1, e2, booked_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    shows = [
        row(event_id=e1, title="Action One", genre="Action", event_type="movie"),
        row(event_id=e2, title="Drama", genre="Drama", event_type="theatre"),
    ]
    monkeypatch.setattr(tools, "_upcoming_shows", AsyncMock(return_value=shows))

    async def ratings(conn, events):
        for e in events:
            e["avg_rating"] = 9 if e["event_id"] == str(e1) else 5

    monkeypatch.setattr(tools, "_with_ratings", ratings)
    conn = MagicMock()
    conn.fetch = AsyncMock(
        side_effect=[
            [{"id": e1, "genre": "Action", "event_type": "movie"}],
            [{"event_id": booked_id}],
        ]
    )
    out = await tools.recommend_events(conn, USER)
    assert out["based_on"] == ["your wishlist and past bookings"]
    assert out["events"]

    out2 = await tools.recommend_events(conn, None, genre="Comedy", event_type="other")
    assert out2["based_on"] == ["ratings and what is on soon"]


@pytest.mark.asyncio
async def test_recommend_event_type_and_like_title_paths(monkeypatch):
    eid = uuid.uuid4()
    shows = [
        row(event_id=eid, title="Liked", genre="Action", event_type="movie"),
        row(title="Other", genre="Action", event_type="movie"),
    ]
    monkeypatch.setattr(tools, "_upcoming_shows", AsyncMock(return_value=shows))
    monkeypatch.setattr(tools, "_with_ratings", AsyncMock())
    monkeypatch.setattr(
        tools,
        "_resolve_event",
        AsyncMock(return_value={"id": eid, "title": "Liked", "genre": "Action", "event_type": "movie"}),
    )
    out = await tools.recommend_events(MagicMock(), None, like_title="Liked", event_type="movie", genre="Action")
    assert out["based_on"] == ["similar to Liked"]
    assert all(e["event_id"] != str(eid) for e in out["events"])


def booking_row(status="confirmed", start=None):
    return {
        "id": uuid.uuid4(),
        "booking_number": "BK123",
        "event_title": "Movie",
        "start_time": start or NOW + timedelta(days=2),
        "venue_name": "PVR",
        "city": "Ahmedabad",
        "seats": "A1, A2",
        "status": status,
        "payment_status": "paid",
        "total_amount": 499.567,
    }


def test_booking_card_and_cancel_variants():
    r = booking_row("confirmed")
    card = tools._booking_card(r)
    assert card["amount"] == 499.57
    assert card["venue"] == "PVR, Ahmedabad"
    assert card["link"].startswith("/bookings/")
    r2 = booking_row("cancelled")
    assert tools._booking_card(r2)["cancel_before"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("which", ["upcoming", "past", "all"])
async def test_my_bookings_builds_each_order_clause(which):
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[booking_row()])
    out = await tools.get_my_bookings(conn, USER, which=which)
    assert out["which"] == which
    assert out["count"] == 1
    sql = conn.fetch.call_args.args[0]
    if which == "upcoming":
        assert "s.start_time ASC" in sql
    elif which == "past":
        assert "s.start_time DESC" in sql
    else:
        assert "b.created_at DESC" in sql


@pytest.mark.asyncio
async def test_booking_status_number_path_and_missing_path():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=booking_row())
    out = await tools.get_booking_status(conn, USER, booking_number="  bk123 ")
    assert out["booking_number"] == "BK123"
    assert "upper(b.booking_number)" in conn.fetchrow.call_args.args[0]

    conn.fetchrow = AsyncMock(return_value=None)
    out = await tools.get_booking_status(conn, USER)
    assert out["error"] == "not_found"


@pytest.mark.asyncio
async def test_my_wishlist_success_and_empty():
    conn = MagicMock()
    conn.fetch = AsyncMock(
        return_value=[
            {"id": uuid.uuid4(), "title": "Film", "event_type": "movie", "next_show": NOW + timedelta(days=1)}
        ]
    )
    out = await tools.get_my_wishlist(conn, USER)
    assert out["count"] == 1
    assert out["items"][0]["link"].startswith("/events/")
    conn.fetch = AsyncMock(return_value=[])
    out = await tools.get_my_wishlist(conn, USER)
    assert out["count"] == 0
    assert out["items"] == []


@pytest.mark.asyncio
async def test_run_tool_empty_arguments_and_non_dict_arguments():
    conn = MagicMock()
    original = tools.TOOLS["get_my_wishlist"]
    fake = AsyncMock(return_value={"ok": True})
    tools.TOOLS["get_my_wishlist"] = fake
    try:
        assert await tools.run_tool("get_my_wishlist", "", conn, USER) == {"ok": True}
        assert await tools.run_tool("get_my_wishlist", "[]", conn, USER) == {"error": "bad_arguments"}
    finally:
        tools.TOOLS["get_my_wishlist"] = original


@pytest.mark.asyncio
async def test_resolve_event_uuid_miss_then_title_miss():
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    conn.fetch = AsyncMock(return_value=[])
    assert await tools._resolve_event(conn, event_id=str(uuid.uuid4()), title="missing") is None


@pytest.mark.asyncio
async def test_recommend_events_logged_in_but_no_personal_rows(monkeypatch):
    eid = uuid.uuid4()
    monkeypatch.setattr(
        tools,
        "_upcoming_shows",
        AsyncMock(return_value=[row(event_id=eid, title="Only Event")]),
    )
    monkeypatch.setattr(tools, "_with_ratings", AsyncMock())
    conn = MagicMock()
    conn.fetch = AsyncMock(side_effect=[[], []])

    out = await tools.recommend_events(conn, USER)
    assert out["based_on"] == ["ratings and what is on soon"]
    assert len(out["events"]) == 1


@pytest.mark.asyncio
async def test_login_required_paths_and_booking_uuid_lookup():
    conn = MagicMock()

    assert await tools.get_my_bookings(conn, None) == tools.LOGIN_REQUIRED
    assert await tools.get_my_wishlist(conn, None) == tools.LOGIN_REQUIRED
    assert await tools.get_booking_status(conn, None) == tools.LOGIN_REQUIRED

    booking_id = uuid.uuid4()
    conn.fetchrow = AsyncMock(return_value=booking_row())
    out = await tools.get_booking_status(conn, USER, booking_id=str(booking_id))
    assert out["booking_number"] == "BK123"
    assert str(booking_id) in conn.fetchrow.call_args.args[1]


@pytest.mark.asyncio
async def test_run_tool_unknown_tool():
    assert await tools.run_tool("does_not_exist", "{}", MagicMock(), USER) == {"error": "unknown_tool"}
