"""Tests for venue-verification document uploads and removal."""

import asyncio
import io
from uuid import UUID

import pytest
from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.datastructures import UploadFile

from routers import venue_verification


CASE_ID = UUID("00000000-0000-0000-0000-000000000001")
DOCUMENT_ID = UUID("00000000-0000-0000-0000-000000000002")
USER_ID = UUID("00000000-0000-0000-0000-000000000003")


class FakeConn:
    def __init__(self, status="draft", document=None):
        self.status = status
        self.document = document
        self.executed = []

    async def fetchrow(self, query, *args):
        if "FROM venue_verification_cases" in query:
            return {"id": CASE_ID, "status": self.status}
        if "FROM venue_case_documents" in query:
            return self.document
        raise AssertionError(f"Unexpected query: {query}")

    async def execute(self, query, *args):
        self.executed.append((query, args))


def _upload(filename):
    return UploadFile(
        filename=filename,
        file=io.BytesIO(b"image data"),
        headers=Headers({"content-type": "image/png"}),
    )


def test_multiple_attachments_of_same_kind_are_stored_separately(
    tmp_path, monkeypatch
):
    async def run():
        monkeypatch.setattr(venue_verification, "PRIVATE_UPLOAD_DIR", tmp_path)
        conn = FakeConn()

        await venue_verification.upload_case_document(
            CASE_ID, "venue_photo", _upload("front.png"), {"id": USER_ID}, conn
        )
        await venue_verification.upload_case_document(
            CASE_ID, "venue_photo", _upload("entrance.png"), {"id": USER_ID}, conn
        )

        inserts = [
            (query, args)
            for query, args in conn.executed
            if "INSERT INTO venue_case_documents" in query
        ]

        assert len(inserts) == 2
        assert all("ON CONFLICT" not in query.upper() for query, _ in inserts)
        assert inserts[0][1][-1] != inserts[1][1][-1]

    asyncio.run(run())


def test_manager_can_remove_attachment(tmp_path, monkeypatch):
    async def run():
        monkeypatch.setattr(venue_verification, "PRIVATE_UPLOAD_DIR", tmp_path)
        stored_file = tmp_path / "stored.png"
        stored_file.write_bytes(b"image data")
        conn = FakeConn(document={"storage_key": "stored.png"})

        result = await venue_verification.delete_case_document(
            CASE_ID, DOCUMENT_ID, {"id": USER_ID}, conn
        )

        assert result == {"message": "Attachment removed"}
        assert not stored_file.exists()
        assert any(
            "DELETE FROM venue_case_documents" in query
            for query, _ in conn.executed
        )

    asyncio.run(run())


def test_attachment_cannot_be_removed_after_submission(tmp_path, monkeypatch):
    async def run():
        monkeypatch.setattr(venue_verification, "PRIVATE_UPLOAD_DIR", tmp_path)
        stored_file = tmp_path / "stored.png"
        stored_file.write_bytes(b"image data")
        conn = FakeConn(status="submitted", document={"storage_key": "stored.png"})

        with pytest.raises(HTTPException) as exc:
            await venue_verification.delete_case_document(
                CASE_ID, DOCUMENT_ID, {"id": USER_ID}, conn
            )

        assert exc.value.status_code == 409
        assert stored_file.exists()
        assert conn.executed == []

    asyncio.run(run())