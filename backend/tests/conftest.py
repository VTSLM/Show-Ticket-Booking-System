"""Shared test setup: tests must not reach a real database or network."""
import pytest

from services import payment_audit


@pytest.fixture(autouse=True)
def audit_rows(monkeypatch):
    """Capture payment audit rows in memory instead of writing them to Postgres."""
    rows: list = []

    async def _write(event):
        rows.append(event)

    monkeypatch.setattr(payment_audit, "_write", _write)
    return rows
