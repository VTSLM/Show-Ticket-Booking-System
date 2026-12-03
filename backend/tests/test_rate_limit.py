import re

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from rate_limit import Rule, RateLimiter, RateLimitMiddleware


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def make_app(rules, clock=None, **kwargs):
    app = FastAPI()

    @app.post("/api/things")
    def things():
        return {"ok": True}

    @app.get("/api/other")
    def other():
        return {"ok": True}

    @app.get("/health")
    def health():
        return {"ok": True}

    app.add_middleware(
        RateLimitMiddleware, rules=rules, clock=clock or FakeClock(), enabled=True, **kwargs
    )
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000"], allow_methods=["*"], allow_headers=["*"])
    return app


THINGS = Rule("things", "POST", re.compile(r"^/api/things$"), 3, 60, "user")


def test_limiter_blocks_after_limit_and_recovers():
    clock = FakeClock()
    limiter = RateLimiter(clock)
    assert [limiter.check("k", 2, 60)[0] for _ in range(2)] == [True, True]
    allowed, retry = limiter.check("k", 2, 60)
    assert allowed is False and retry >= 1
    clock.now += 61
    assert limiter.check("k", 2, 60)[0] is True


def test_limiter_keys_are_independent():
    limiter = RateLimiter(FakeClock())
    assert limiter.check("a", 1, 60)[0] is True
    assert limiter.check("a", 1, 60)[0] is False
    assert limiter.check("b", 1, 60)[0] is True


def test_endpoint_returns_429_with_message_and_retry_after():
    client = TestClient(make_app([THINGS]))
    for _ in range(3):
        assert client.post("/api/things").status_code == 200
    res = client.post("/api/things")
    assert res.status_code == 429
    assert "Too many requests" in res.json()["detail"]
    assert int(res.headers["Retry-After"]) >= 1


def test_429_still_carries_cors_headers():
    client = TestClient(make_app([THINGS]))
    for _ in range(3):
        client.post("/api/things", headers={"Origin": "http://localhost:3000"})
    res = client.post("/api/things", headers={"Origin": "http://localhost:3000"})
    assert res.status_code == 429
    assert res.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_window_reopens_after_time_passes():
    clock = FakeClock()
    client = TestClient(make_app([THINGS], clock))
    for _ in range(3):
        client.post("/api/things")
    assert client.post("/api/things").status_code == 429
    clock.now += 61
    assert client.post("/api/things").status_code == 200


def test_logged_in_users_are_counted_separately():
    client = TestClient(make_app([THINGS]))
    for _ in range(3):
        assert client.post("/api/things", headers={"Authorization": "Bearer token-a"}).status_code == 200
    assert client.post("/api/things", headers={"Authorization": "Bearer token-a"}).status_code == 429
    # another user on the same IP is not affected
    assert client.post("/api/things", headers={"Authorization": "Bearer token-b"}).status_code == 200


def test_ip_rule_is_shared_by_everyone_on_that_ip():
    rule = Rule("things", "POST", re.compile(r"^/api/things$"), 2, 60, "ip")
    client = TestClient(make_app([rule]))
    assert client.post("/api/things", headers={"Authorization": "Bearer a"}).status_code == 200
    assert client.post("/api/things", headers={"Authorization": "Bearer b"}).status_code == 200
    assert client.post("/api/things", headers={"Authorization": "Bearer c"}).status_code == 429


def test_global_limit_applies_to_unmatched_routes():
    client = TestClient(make_app([], global_per_min=2))
    assert client.get("/api/other").status_code == 200
    assert client.get("/api/other").status_code == 200
    assert client.get("/api/other").status_code == 429


def test_global_limit_is_per_user_when_logged_in():
    # two logged-in users on the same IP do not share the global limit
    client = TestClient(make_app([], global_per_min=2))
    for _ in range(2):
        assert client.get("/api/other", headers={"Authorization": "Bearer user-a"}).status_code == 200
    assert client.get("/api/other", headers={"Authorization": "Bearer user-a"}).status_code == 429
    assert client.get("/api/other", headers={"Authorization": "Bearer user-b"}).status_code == 200


def test_ip_backstop_stops_floods_of_fake_tokens():
    client = TestClient(make_app([], global_per_min=100, ip_backstop_per_min=3))
    for i in range(3):
        assert client.get("/api/other", headers={"Authorization": f"Bearer fake-{i}"}).status_code == 200
    # a 4th brand-new token from the same IP is stopped by the IP backstop
    assert client.get("/api/other", headers={"Authorization": "Bearer fake-new"}).status_code == 429


def test_health_and_preflight_are_never_limited():
    client = TestClient(make_app([], global_per_min=1))
    for _ in range(5):
        assert client.get("/health").status_code == 200
    for _ in range(5):
        res = client.options(
            "/api/things",
            headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"},
        )
        assert res.status_code == 200


def test_x_forwarded_for_only_trusted_when_enabled():
    rule = Rule("things", "POST", re.compile(r"^/api/things$"), 1, 60, "ip")
    # not trusted: a faked header cannot create new buckets
    client = TestClient(make_app([rule], trust_proxy=False))
    assert client.post("/api/things", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 200
    assert client.post("/api/things", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 429
    # trusted: each forwarded client has its own bucket
    client = TestClient(make_app([rule], trust_proxy=True))
    assert client.post("/api/things", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 200
    assert client.post("/api/things", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 200
    assert client.post("/api/things", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 429
    # a client cannot dodge the limit by putting a fake address in front of the proxy's
    assert client.post("/api/things", headers={"X-Forwarded-For": "9.9.9.9, 1.1.1.1"}).status_code == 429


def test_disabled_switch_lets_everything_through():
    app = FastAPI()

    @app.post("/api/things")
    def things():
        return {"ok": True}

    app.add_middleware(RateLimitMiddleware, rules=[THINGS], enabled=False)
    client = TestClient(app)
    for _ in range(10):
        assert client.post("/api/things").status_code == 200


def test_limiter_exact_retry_after_sweep_and_header_guards():
    import asyncio
    from rate_limit import MAX_WINDOW, _env_bool

    clock = FakeClock()
    limiter = RateLimiter(clock)

    assert limiter.check("k1", 1, 60) == (True, 0)
    clock.now += 10.0
    allowed, retry = limiter.check("k1", 1, 60)
    assert allowed is False
    # remaining = (1000 + 60 - 1010) = 50 -> int(50) + 1 = 51
    assert retry == 51

    # Exact expiry boundary: hits[0] == now - window (1000 == 1060 - 60)
    clock.now = 1060.0
    assert limiter.check("k1", 1, 60) == (True, 0)

    # Sweep removes keys idle >= MAX_WINDOW after 60s sweep interval
    clock.now = 1060.0 + MAX_WINDOW + 1.0
    assert limiter.check("k2", 1, 60) == (True, 0)
    assert "k1" not in limiter._hits
    assert "k2" in limiter._hits

    # _user_key rejects non-Bearer or empty Bearer and matches rule method/path strictly
    assert RateLimitMiddleware._user_key({b"authorization": b"Basic abcdefghijk"}) is None
    assert RateLimitMiddleware._user_key({b"authorization": b"Bearer "}) is None
    assert RateLimitMiddleware._user_key({b"authorization": b"Bearer tok"}) is not None

    mw = RateLimitMiddleware(lambda s, r, se: None, rules=[THINGS], enabled=True)
    assert mw._match("GET", "/api/things") is None
    assert mw._match("POST", "/api/other") is None
    assert mw._match("POST", "/api/things") == THINGS
    assert mw._client_ip({}, {}) == "unknown"
    assert _env_bool("DEFINITELY_UNSET_ENV_VAR_XYZ", True) is True

    # Non-HTTP ASGI scope bypasses limiter directly
    called = False

    async def dummy_app(scope, receive, send):
        nonlocal called
        called = True

    ws_mw = RateLimitMiddleware(dummy_app, rules=[THINGS], enabled=True)
    asyncio.run(ws_mw({"type": "websocket"}, None, None))
    assert called is True


def test_default_rules_env_bool_sweep_and_rate_limit_headers(monkeypatch):
    from rate_limit import DEFAULT_RULES, EXEMPT_PATHS, MAX_WINDOW, MIN, TEN_MIN, _env_bool

    assert MIN == 60 and TEN_MIN == 600 and MAX_WINDOW == 600
    assert EXEMPT_PATHS == {"/", "/health", "/docs", "/redoc", "/openapi.json"}
    assert [(r.name, r.method, r.limit, r.window, r.by) for r in DEFAULT_RULES] == [
        ("register", "POST", 10, 600, "ip"),
        ("verify-token", "POST", 30, 60, "ip"),
        ("review-create", "POST", 10, 600, "user"),
        ("review-edit", "PATCH", 20, 60, "user"),
        ("review-comment", "POST", 10, 60, "user"),
        ("review-report", "POST", 10, 600, "user"),
        ("review-upvote", "POST", 30, 60, "user"),
        ("booking-create", "POST", 10, 60, "user"),
        ("booking-cancel", "POST", 5, 60, "user"),
        ("payment-order", "POST", 10, 60, "user"),
        ("payment-verify", "POST", 20, 60, "user"),
        ("seat-lock", "POST", 60, 60, "user"),
        ("support-create", "POST", 5, 600, "user"),
        ("support-message", "POST", 20, 60, "user"),
        ("wishlist-write", "*", 60, 60, "user"),
        ("profile-photo", "POST", 10, 600, "user"),
        ("verification-upload", "POST", 20, 600, "user"),
        ("browse-search", "GET", 180, 60, "user"),
        ("chat", "POST", 20, 60, "user"),
        ("recommendations", "GET", 30, 60, "user"),
        ("event-view", "POST", 60, 60, "user"),
        ("preferences-write", "PUT", 20, 60, "user"),
    ]

    for val, expected in [("1", True), (" True ", True), ("YES", True), ("on", True), ("0", False), ("false", False), ("no", False)]:
        monkeypatch.setenv("RL_TEST_BOOL", val)
        assert _env_bool("RL_TEST_BOOL", not expected) is expected

    # Exact response headers on rejection
    client = TestClient(make_app([Rule("strict", "POST", re.compile(r"^/api/things$"), 1, 120, "ip")], trust_proxy=True))
    assert client.post("/api/things", headers={"X-Forwarded-For": "  "}).status_code == 200
    res = client.post("/api/things", headers={"X-Forwarded-For": "  "})
    assert res.status_code == 429
    assert res.headers["X-RateLimit-Limit"] == "1"
    assert res.headers["X-RateLimit-Window"] == "120"
    assert f"in {res.headers['Retry-After']} seconds." in res.json()["detail"]

    # Sweep does NOT run before 60s elapsed
    clock = FakeClock()
    limiter = RateLimiter(clock)
    limiter.check("old", 5, 60)
    clock.now += 59.0
    limiter._hits["old"].append(1000.0 - MAX_WINDOW - 5)
    limiter._hits["old"] = limiter._hits["old"]
    limiter.check("new", 5, 60)
    assert "old" in limiter._hits  # 59s < 60s -> no sweep yet

    # Middleware env defaults
    monkeypatch.setenv("RATE_LIMIT_GLOBAL_PER_MIN", "12")
    monkeypatch.setenv("RATE_LIMIT_IP_BACKSTOP_PER_MIN", "34")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("RATE_LIMIT_TRUST_PROXY", "true")
    mw_def = RateLimitMiddleware(lambda s, r, se: None)
    assert mw_def.global_per_min == 12
    assert mw_def.ip_backstop_per_min == 34
    assert mw_def.enabled is False
    assert mw_def.trust_proxy is True
    assert mw_def.rules is DEFAULT_RULES
