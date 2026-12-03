from datetime import date, datetime, timezone
from io import BytesIO
import uuid
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException, UploadFile

from models.verification import CaseType, DocumentType
from routers import verification_documents as v


@pytest.mark.asyncio
async def test_upload_case_document_parses_valid_date_and_delegates(monkeypatch):
    conn = AsyncMock()
    expected = {"id": "doc-1", "version": 1}
    upload = AsyncMock(return_value=expected)
    monkeypatch.setattr(v, "upload_document", upload)

    file = UploadFile(filename="pan.pdf", file=BytesIO(b"pdf"))
    result = await v.upload_case_document(
        case_id=uuid.uuid4(),
        file=file,
        doc_type=DocumentType.PAN,
        case_type=CaseType.ORGANIZER,
        doc_number="ABCDE1234F",
        issued_by="Govt",
        valid_to="2030-01-02",
        current_user={"id": "u1"},
        conn=conn,
    )

    assert result == expected
    kwargs = upload.await_args.kwargs
    assert kwargs["valid_to"] == date(2030, 1, 2)
    assert kwargs["file_bytes"] == b"pdf"
    assert kwargs["filename"] == "pan.pdf"


@pytest.mark.asyncio
async def test_upload_case_document_rejects_invalid_date():
    conn = AsyncMock()
    file = UploadFile(filename="pan.pdf", file=BytesIO(b"pdf"))

    with pytest.raises(HTTPException) as exc:
        await v.upload_case_document(
            case_id=uuid.uuid4(), file=file,
            doc_type=DocumentType.PAN, case_type=CaseType.ORGANIZER,
            current_user={"id": "u1"}, conn=conn, valid_to="02-01-2030"
        )
    assert exc.value.status_code == 400
    assert "YYYY-MM-DD" in exc.value.detail


@pytest.mark.asyncio
async def test_upload_case_document_uses_default_filename_and_optional_date(monkeypatch):
    conn = AsyncMock()

    expected = {"id": "doc-2", "version": 1}

    upload = AsyncMock(return_value=expected)
    monkeypatch.setattr(v, "upload_document", upload)

    file = UploadFile(
        filename=None,
        file=BytesIO(b"test document"),
    )

    result = await v.upload_case_document(
        case_id=uuid.uuid4(),
        file=file,
        doc_type=DocumentType.OTHER,
        case_type=CaseType.VENUE,
        valid_to=None,
        current_user={"id": "u1"},
        conn=conn,
    )

    assert result == expected
    upload.assert_awaited_once()

    kwargs = upload.await_args.kwargs

    assert kwargs["valid_to"] is None
    assert kwargs["file_bytes"] == b"test document"

@pytest.mark.asyncio
async def test_view_document_signed_url_delegates(monkeypatch):
    conn = AsyncMock()
    view = AsyncMock(return_value={"url": "https://signed.example/doc"})
    monkeypatch.setattr(v, "get_view_url", view)
    doc_id = uuid.uuid4()

    result = await v.view_document_signed_url(
        doc_id, current_user={"id": "u1"}, conn=conn
    )

    assert result == {"url": "https://signed.example/doc"}
    view.assert_awaited_once_with(conn=conn, document_id=doc_id, user={"id": "u1"})


@pytest.mark.asyncio
async def test_list_case_documents_rejects_without_case_access(monkeypatch):
    conn = AsyncMock()
    monkeypatch.setattr(v, "verify_case_access", AsyncMock(return_value=False))

    with pytest.raises(HTTPException) as exc:
        await v.list_case_documents(
            uuid.uuid4(), current_user={"id": "u1"}, conn=conn
        )

    assert exc.value.status_code == 403
    conn.fetch.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_case_documents_serializes_uuid_and_dates(monkeypatch):
    conn = AsyncMock()
    monkeypatch.setattr(v, "verify_case_access", AsyncMock(return_value=True))
    ids = uuid.uuid4()
    case_id = uuid.uuid4()
    now = datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc)
    conn.fetch.return_value = [{
        "id": ids, "case_id": case_id, "case_type": "ORGANIZER",
        "doc_type": "PAN", "version": 2, "doc_number_masked": "XXXX1234",
        "issued_by": "Govt", "valid_to": date(2030, 1, 2),
        "review_status": "PENDING", "reviewer_comment": None,
        "uploaded_by": uuid.uuid4(), "uploaded_at": now,
        "reviewed_by": None, "reviewed_at": None,
    }]

    result = await v.list_case_documents(
        case_id, current_user={"id": "u1"}, conn=conn
    )

    assert result[0]["id"] == str(ids)
    assert result[0]["case_id"] == str(case_id)
    assert result[0]["valid_to"] == "2030-01-02"
    assert result[0]["uploaded_at"] == now.isoformat()
    assert isinstance(result[0]["uploaded_by"], str)
