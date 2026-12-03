from datetime import date, datetime, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from routers.browse import (
    browse_shows,
    get_show_details,
    list_cities,
    list_event_types,
)


def make_conn(fetch_rows=None, fetchrow_result=None):
    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=fetch_rows or [])
    conn.fetchrow = AsyncMock(return_value=fetchrow_result)
    return conn


@pytest.mark.asyncio
async def test_browse_shows_returns_scheduled_published_future_shows():
    rows = [
        {
            "show_id": "show-1",
            "title": "Movie A",
            "event_type": "movie",
            "language": "English",
            "venue_name": "Venue A",
            "city": "Ahmedabad",
            "available_seats": 50,
        }
    ]

    conn = make_conn(fetch_rows=rows)

    result = await browse_shows(
        city=None,
        event_type=None,
        language=None,
        search=None,
        date=None,
        conn=conn,
    )

    assert result == [
        {
            **rows[0],
            "current_price": None,
            "price_change_pct": 0,
            "pricing_reasons": [],
            "avg_rating": None,
            "review_count": 0,
        }
    ]

    query = conn.fetch.call_args.args[0]

    assert "s.status='scheduled'" in query
    assert "e.status='published'" in query
    assert "s.start_time > now()" in query
    assert "ORDER BY MIN(s.start_time) ASC" in query
    assert "LIMIT 100" in query


@pytest.mark.asyncio
async def test_browse_shows_city_filter_is_case_insensitive():
    conn = make_conn()

    await browse_shows(
        city="Ahmedabad",
        event_type=None,
        language=None,
        search=None,
        date=None,
        conn=conn,
    )

    query, *params = conn.fetch.call_args.args

    assert "lower(v.city) = lower($1)" in query
    assert params == ["Ahmedabad"]


@pytest.mark.asyncio
async def test_browse_shows_event_type_filter():
    conn = make_conn()

    await browse_shows(
        city=None,
        event_type="movie",
        language=None,
        search=None,
        date=None,
        conn=conn,
    )

    query, *params = conn.fetch.call_args.args

    assert "lower(e.event_type::text) = lower($1)" in query
    assert params == ["movie"]


@pytest.mark.asyncio
async def test_browse_shows_language_filter_is_case_insensitive():
    conn = make_conn()

    await browse_shows(
        city=None,
        event_type=None,
        language="English",
        search=None,
        date=None,
        conn=conn,
    )

    query, *params = conn.fetch.call_args.args

    assert "lower(e.language) = lower($1)" in query
    assert params == ["English"]


@pytest.mark.asyncio
async def test_browse_shows_search_matches_title_typos_or_venue():
    start_time = datetime(2026, 11, 20, 18, tzinfo=timezone.utc)
    conn = make_conn(fetch_rows=[
        {"show_id": "movie-1", "title": "Interstellar", "venue_name": "Cinema", "start_time": start_time},
        {"show_id": "movie-2", "title": "Drama", "venue_name": "Interstelar Cinema", "start_time": start_time},
        {"show_id": "movie-3", "title": "Oppenheimer", "venue_name": "Auditorium", "start_time": start_time},
    ])

    result = await browse_shows(
        city=None,
        event_type=None,
        language=None,
        search="Interstelar",
        date=None,
        sort_by="time_asc",
        conn=conn,
    )

    assert [show["show_id"] for show in result] == ["movie-2", "movie-1"]
    assert result[0]["relevance"] == 1
    assert 0 < result[1]["relevance"] < 1


@pytest.mark.asyncio
async def test_browse_shows_date_filter():
    conn = make_conn()

    await browse_shows(
        city=None,
        event_type=None,
        language=None,
        search=None,
        date="2026-11-15",
        conn=conn,
    )

    query, *params = conn.fetch.call_args.args

    assert "date(s.start_time) = $1" in query
    assert params == [date(2026, 11, 15)]


@pytest.mark.asyncio
async def test_browse_shows_combines_multiple_filters_in_order():
    conn = make_conn()

    await browse_shows(
        city="Ahmedabad",
        event_type="movie",
        language="English",
        search="imax",
        date="2026-11-15",
        conn=conn,
    )

    query, *params = conn.fetch.call_args.args

    assert "lower(v.city) = lower($1)" in query
    assert "lower(e.event_type::text) = lower($2)" in query
    assert "lower(e.language) = lower($3)" in query
    assert "date(s.start_time) = $4" in query

    assert params == [
        "Ahmedabad",
        "movie",
        "English",
        date(2026, 11, 15),
    ]


@pytest.mark.asyncio
async def test_browse_shows_returns_empty_list_when_no_matches():
    conn = make_conn(fetch_rows=[])

    result = await browse_shows(
        city=None,
        event_type=None,
        language=None,
        search="does-not-exist",
        date=None,
        conn=conn,
    )

    assert result == []


@pytest.mark.asyncio
async def test_get_show_details_returns_show():
    row = {
        "show_id": "show-1",
        "title": "Movie A",
        "event_type": "movie",
        "venue_name": "Venue A",
        "city": "Ahmedabad",
        "available_seats": 42,
        "total_seats": 100,
    }

    conn = make_conn(fetchrow_result=row)

    result = await get_show_details("show-1", conn=conn)

    assert {key: result[key] for key in row} == row
    assert result["is_default_terms"]
    assert result["terms_and_conditions"]
    assert result["terms_hash"]
    assert result["avg_rating"] is None
    assert result["review_count"] == 0
    assert result["zones"] == []
    assert result["upcoming_shows"] == []
    conn.fetchrow.assert_awaited_once()
    assert conn.fetchrow.call_args.args[1] == "show-1"


@pytest.mark.asyncio
async def test_get_show_details_returns_404_for_unknown_show():
    conn = make_conn(fetchrow_result=None)

    with pytest.raises(HTTPException) as exc:
        await get_show_details("missing-show", conn=conn)

    assert exc.value.status_code == 404
    assert exc.value.detail == "Show not found"


@pytest.mark.asyncio
async def test_list_cities_returns_cities():
    conn = make_conn(
        fetch_rows=[
            {"city": "Ahmedabad"},
            {"city": "Mumbai"},
        ]
    )

    result = await list_cities(conn=conn)

    assert result == ["Ahmedabad", "Mumbai"]


@pytest.mark.asyncio
async def test_list_cities_only_counts_bookable_shows():
    """Venues with no upcoming published shows (test or half-made venues) are not listed."""
    conn = make_conn(fetch_rows=[])

    await list_cities(conn=conn)

    sql = conn.fetch.call_args.args[0]
    assert "JOIN shows s" in sql and "JOIN events e" in sql
    assert "s.status = 'scheduled'" in sql
    assert "e.status = 'published'" in sql
    assert "s.start_time > now()" in sql


@pytest.mark.asyncio
async def test_list_event_types_returns_event_types():
    conn = make_conn(
        fetch_rows=[
            {"event_type": "movie"},
            {"event_type": "concert"},
        ]
    )

    result = await list_event_types(conn=conn)

    assert result == ["movie", "concert"]


@pytest.mark.asyncio
async def test_browse_fuzzy_score_nearby_sorting_and_event_details():
    from decimal import Decimal
    from routers.browse import (
        _fuzzy_score,
        _with_dynamic_price,
        get_event_details,
        india_cities,
        list_languages,
    )

    assert _fuzzy_score("") == 1.0
    assert _fuzzy_score("  ") == 1.0
    assert _fuzzy_score("spiderman", None, "Spider Hero") == 0.85
    assert _fuzzy_score("man", "Spider-Man") == 1.0
    assert _fuzzy_score("zzzzz", "Alpha") < 0.55

    def _call(conn, **kw):
        defaults = dict(
            city=None, event_type=None, language=None, genre=None, search=None,
            date=None, sort_by="time_asc", lat=None, lng=None, radius_km=100.0,
        )
        defaults.update(kw)
        return browse_shows(conn=conn, **defaults)

    # Mismatched lat/lng raises 400
    with pytest.raises(HTTPException) as exc_lat:
        await _call(make_conn(), lat=23.0, lng=None)
    assert exc_lat.value.status_code == 400

    # Invalid date raises 400
    with pytest.raises(HTTPException) as exc_dt:
        await _call(make_conn(), date="15-11-2026")
    assert exc_dt.value.status_code == 400

    # Dynamic pricing + nearby distance + sort variants + genre filter
    t1 = datetime(2027, 1, 10, 18, tzinfo=timezone.utc)
    t2 = datetime(2027, 1, 10, 20, tzinfo=timezone.utc)
    conn = make_conn()
    conn.fetch.side_effect = [
        [{"id": "11111111-1111-1111-1111-111111111111", "city": "Mumbai", "latitude": 19.076, "longitude": 72.8777}],
        [
            {"event_id": "e1", "show_id": "s1", "start_time": t2, "base_price": Decimal("500.00"), "dynamic_pricing": False,
             "sold_seats": 10, "total_seats": 100, "available_seats": 90, "event_type": "movie", "title": "A", "distance_km": 12.3456},
            {"event_id": "e2", "show_id": "s2", "start_time": t1, "base_price": Decimal("200.00"), "dynamic_pricing": False,
             "sold_seats": 10, "total_seats": 100, "available_seats": 40, "event_type": "movie", "title": "B", "distance_km": 2.344},
        ],
        [{"event_id": "e1", "avg_rating": Decimal("4.2"), "review_count": 3}],
    ]
    res_dist = await _call(
        conn, genre="Action", lat=19.08, lng=72.88, radius_km=50, sort_by="distance_asc"
    )
    assert [r["event_id"] for r in res_dist] == ["e2", "e1"]
    assert res_dist[0]["distance_km"] == 2.34 and res_dist[1]["distance_km"] == 12.35
    assert res_dist[1]["avg_rating"] == 4.2 and res_dist[1]["review_count"] == 3
    assert res_dist[0]["avg_rating"] is None and res_dist[0]["review_count"] == 0

    for sort_key, first_id in [("rating_desc", "e1"), ("price_asc", "e2"), ("price_desc", "e1"), ("seats_desc", "e1")]:
        c2 = make_conn()
        c2.fetch.side_effect = [
            [
                {"event_id": "e1", "show_id": "s1", "start_time": t2, "base_price": Decimal("500.00"), "dynamic_pricing": False,
                 "sold_seats": 10, "total_seats": 100, "available_seats": 90, "event_type": "movie", "title": "A"},
                {"event_id": "e2", "show_id": "s2", "start_time": t1, "base_price": Decimal("200.00"), "dynamic_pricing": False,
                 "sold_seats": 10, "total_seats": 100, "available_seats": 40, "event_type": "movie", "title": "B"},
            ],
            [{"event_id": "e1", "avg_rating": Decimal("4.5"), "review_count": 2}],
        ]
        sorted_res = await _call(c2, sort_by=sort_key)
        assert sorted_res[0]["event_id"] == first_id

    # Dynamic price dict mutation removes internal keys cleanly
    dp_item = _with_dynamic_price({"start_time": t1, "sold_seats": 0, "dynamic_pricing": False, "base_price": Decimal("100")})
    assert "sold_seats" not in dp_item and "dynamic_pricing" not in dp_item and dp_item["current_price"] == 100.0

    # get_event_details: JSON parsing, ratings, terms, upcoming shows, and 404
    conn_ev = make_conn()
    conn_ev.fetchrow.side_effect = [
        {"id": "ev1", "title": "Show", "cast_crew": '["Actor"]', "artists": "{bad", "terms_and_conditions": None},
        {"review_count": 4, "avg_rating": Decimal("4.8")},
    ]
    conn_ev.fetch.return_value = [{"show_id": "sh1"}]
    ev_out = await get_event_details("ev1", conn=conn_ev)
    assert ev_out["cast_crew"] == ["Actor"] and ev_out["artists"] == "{bad"
    assert ev_out["review_count"] == 4 and ev_out["avg_rating"] == 4.8 and len(ev_out["upcoming_shows"]) == 1

    conn_ev404 = make_conn(fetchrow_result=None)
    with pytest.raises(HTTPException) as exc_ev:
        await get_event_details("missing", conn=conn_ev404)
    assert exc_ev.value.status_code == 404

    assert isinstance(await india_cities(), dict) or isinstance(await india_cities(), list)
    conn_lang = make_conn(fetch_rows=[{"language": "Hindi"}, {"language": "Tamil"}])
    assert await list_languages(conn=conn_lang) == ["Hindi", "Tamil"]
