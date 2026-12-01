"""The real TicketFlow API with a load-test login, for scripts/perf/payment_concurrency.py.

Firebase sign-in is replaced by "Authorization: Bearer loadtest:<user uuid>".
It refuses to start unless DATABASE_URL points at a local database, so it can
never run against the shared Supabase project.

    cd backend && PYTHONPATH=. .venv/bin/uvicorn --app-dir ../scripts/perf payment_load_app:app --port 8765
"""
import os
from urllib.parse import urlparse

from fastapi import HTTPException, Request

host = urlparse(os.environ.get("DATABASE_URL", "")).hostname
if host not in ("localhost", "127.0.0.1"):
    raise SystemExit("payment_load_app only runs against a local DATABASE_URL")

from dependencies import get_current_user  # noqa: E402
from main import app  # noqa: E402


async def _load_test_user(request: Request) -> dict:
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    if not token.startswith("loadtest:"):
        raise HTTPException(status_code=401, detail="load-test token required")
    return {"id": token.split(":", 1)[1], "roles": ["customer"], "role": "customer"}


app.dependency_overrides[get_current_user] = _load_test_user
