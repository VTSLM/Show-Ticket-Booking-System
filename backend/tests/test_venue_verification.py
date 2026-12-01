from datetime import date, datetime, timezone
from io import BytesIO
from pathlib import Path
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException, UploadFile

from routers import venue_verification as v


def manager():
    return {"id": uuid.uuid4(), "roles": ["manager"]}


def admin():
    return {"id": uuid.uuid4(), "roles": ["admin"]}


def tx_conn():
    conn = MagicMock()
    conn.fetch = AsyncMock()
    conn.fetchrow = AsyncMock()
    conn.fetchval = AsyncMock()
    conn.execute = AsyncMock()
    tx = MagicMock()
    tx.__aenter__ = AsyncMock(return_value=None)
    tx.__aexit__ = AsyncMock(return_value=None)
    conn.transaction.return_value = tx
    return conn


def draft_body():
    return v.VenueDraft(
        name="Ravi Cinema", address="Main Road", city="Ahmedabad",
        state="Gujarat", pincode="380001", licensed_capacity=100,
        license_expiry=date(2030, 1, 1), noc_expiry=date(2030, 1, 1),
        latitude=23.03, longitude=72.58
    )


@pytest.mark.asyncio
async def test_create_application_inserts_venue_and_case_transactionally():
    conn = tx_conn()
    venue_id = uuid.uuid4()
    case_id = uuid.uuid4()
    conn.fetchrow.side_effect = [
        {"id": venue_id},
        {"id": case_id, "venue_id": venue_id, "status": "draft", "version": 1, "created_at": "t"},
    ]
    u = manager()

    result = await v.create_application(draft_body(), user=u, conn=conn)

    assert result["id"] == case_id
    assert conn.fetchrow.await_count == 2
    assert "verification_status" in conn.fetchrow.await_args_list[0].args[0]


@pytest.mark.asyncio
async def test_my_applications_returns_database_rows():
    conn = tx_conn()
    rows = [{"id": uuid.uuid4(), "venue_id": uuid.uuid4(), "status": "draft"}]
    conn.fetch.return_value = rows
    assert await v.my_applications(user=manager(), conn=conn) == rows


@pytest.mark.asyncio
async def test_update_draft_rejects_missing_or_non_editable_case():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await v.update_draft(uuid.uuid4(), draft_body(), user=manager(), conn=conn)
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = {"id": uuid.uuid4(), "venue_id": uuid.uuid4(), "status": "submitted"}
    with pytest.raises(HTTPException) as exc:
        await v.update_draft(uuid.uuid4(), draft_body(), user=manager(), conn=conn)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_update_draft_updates_venue_and_bumps_version():
    conn = tx_conn()
    case_id = uuid.uuid4()
    venue_id = uuid.uuid4()
    conn.fetchrow.side_effect = [
        {"id": case_id, "venue_id": venue_id, "status": "changes_requested"},
        {"id": case_id, "venue_id": venue_id, "status": "changes_requested", "version": 2},
    ]

    result = await v.update_draft(case_id, draft_body(), user=manager(), conn=conn)

    assert result["version"] == 2
    assert any("UPDATE venues" in c.args[0] for c in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_submit_application_rejects_non_editable_case():
    conn = tx_conn()
    conn.fetchrow.return_value = {"id": uuid.uuid4(), "venue_id": uuid.uuid4(), "status": "approved", "version": 2}
    with pytest.raises(HTTPException) as exc:
        await v.submit_application(uuid.uuid4(), user=manager(), conn=conn)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_submit_application_updates_status_and_audit():
    conn = tx_conn()
    case_id = uuid.uuid4()
    venue_id = uuid.uuid4()
    conn.fetchrow.return_value = {
        "id": case_id, "venue_id": venue_id, "status": "draft", "version": 2
    }

    result = await v.submit_application(case_id, user=manager(), conn=conn)

    assert result["status"] == "submitted"
    assert result["version"] == 3
    assert conn.execute.await_count == 3
    assert "verification_status = 'pending'" in conn.execute.await_args_list[1].args[0]


@pytest.mark.asyncio
async def test_upload_case_document_validates_kind_type_empty_and_size(monkeypatch, tmp_path):
    monkeypatch.setattr(v, "PRIVATE_UPLOAD_DIR", tmp_path)
    conn = tx_conn()
    case_id = uuid.uuid4()
    conn.fetchrow.return_value = {"id": case_id, "status": "draft"}

    bad_kind = UploadFile(filename="x.pdf", file=BytesIO(b"x"))
    with pytest.raises(HTTPException) as exc:
        await v.upload_case_document(case_id, kind="bad", file=bad_kind, user=manager(), conn=conn)
    assert exc.value.status_code == 422

    bad_type = UploadFile(filename="x.txt", file=BytesIO(b"x"), headers={"content-type": "text/plain"})
    with pytest.raises(HTTPException) as exc:
        await v.upload_case_document(case_id, kind="venue_photo", file=bad_type, user=manager(), conn=conn)
    assert exc.value.status_code == 415

    empty = UploadFile(filename="x.pdf", file=BytesIO(b""), headers={"content-type": "application/pdf"})
    with pytest.raises(HTTPException) as exc:
        await v.upload_case_document(case_id, kind="venue_photo", file=empty, user=manager(), conn=conn)
    assert exc.value.status_code == 400

    oversized = UploadFile(filename="x.pdf", file=BytesIO(b"x" * (v.MAX_UPLOAD_BYTES + 1)), headers={"content-type": "application/pdf"})
    with pytest.raises(HTTPException) as exc:
        await v.upload_case_document(case_id, kind="venue_photo", file=oversized, user=manager(), conn=conn)
    assert exc.value.status_code == 413


@pytest.mark.asyncio
async def test_upload_case_document_writes_file_and_records_metadata(monkeypatch, tmp_path):
    monkeypatch.setattr(v, "PRIVATE_UPLOAD_DIR", tmp_path)
    conn = tx_conn()
    case_id = uuid.uuid4()
    conn.fetchrow.return_value = {"id": case_id, "status": "draft"}

    file = UploadFile(filename="plan.pdf", file=BytesIO(b"abc"), headers={"content-type": "application/pdf"})
    result = await v.upload_case_document(case_id, kind="seating_plan", file=file, user=manager(), conn=conn)

    assert result["case_id"] == str(case_id)
    assert result["kind"] == "seating_plan"
    assert "INSERT INTO venue_case_documents" in conn.execute.await_args.args[0]
    assert list(tmp_path.iterdir())


@pytest.mark.asyncio
async def test_upload_case_document_cleans_up_when_database_insert_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(v, "PRIVATE_UPLOAD_DIR", tmp_path)
    conn = tx_conn()
    case_id = uuid.uuid4()
    conn.fetchrow.return_value = {"id": case_id, "status": "draft"}
    conn.execute.side_effect = RuntimeError("db failed")
    file = UploadFile(filename="plan.pdf", file=BytesIO(b"abc"), headers={"content-type": "application/pdf"})

    with pytest.raises(RuntimeError):
        await v.upload_case_document(case_id, kind="seating_plan", file=file, user=manager(), conn=conn)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.asyncio
async def test_list_case_documents_rejects_unauthorized_and_returns_rows_for_authorized(monkeypatch):
    conn = tx_conn()
    case_id = uuid.uuid4()
    other = manager()
    conn.fetchrow.return_value = {"applicant_id": uuid.uuid4()}

    with pytest.raises(HTTPException) as exc:
        await v.list_case_documents(case_id, user=other, conn=conn)
    assert exc.value.status_code == 404

    applicant = manager()
    conn.fetchrow.return_value = {"applicant_id": applicant["id"]}
    rows = [{"id": uuid.uuid4(), "kind": "venue_photo"}]
    conn.fetch.return_value = rows
    assert await v.list_case_documents(case_id, user=applicant, conn=conn) == rows


@pytest.mark.asyncio
async def test_download_case_document_returns_404_when_record_or_file_missing(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(v, "PRIVATE_UPLOAD_DIR", tmp_path)

    conn = tx_conn()
    case_id = uuid.uuid4()
    document_id = uuid.uuid4()
    user = manager()

    # Case does not exist
    conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc:
        await v.download_case_document(
            case_id,
            document_id,
            user=user,
            conn=conn,
        )

    assert exc.value.status_code == 404

    # Case exists and user has access, but document file is missing
    conn.fetchrow.side_effect = [
        {
            "applicant_id": user["id"],
        },
        {
            "storage_key": "missing.pdf",
            "original_filename": "x.pdf",
            "content_type": "application/pdf",
        },
    ]

    with pytest.raises(HTTPException) as exc:
        await v.download_case_document(
            case_id,
            document_id,
            user=user,
            conn=conn,
        )

    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_download_case_document_returns_file_for_authorized_user(monkeypatch, tmp_path):
    monkeypatch.setattr(v, "PRIVATE_UPLOAD_DIR", tmp_path)
    conn = tx_conn()
    case_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    user = manager()
    conn.fetchrow.side_effect = [
        {"applicant_id": user["id"]},
        {"storage_key": "doc.pdf", "original_filename": "license.pdf", "content_type": "application/pdf"},
    ]
    (tmp_path / "doc.pdf").write_bytes(b"pdf")
    response = await v.download_case_document(case_id, doc_id, user=user, conn=conn)
    assert response.filename == "license.pdf"


@pytest.mark.asyncio
async def test_review_queue_returns_rows():
    conn = tx_conn()
    rows = [{"id": uuid.uuid4(), "status": "submitted"}]
    conn.fetch.return_value = rows
    assert await v.review_queue(_=admin(), conn=conn) == rows


@pytest.mark.asyncio
async def test_claim_case_success_conflict_and_missing(monkeypatch):
    conn = tx_conn()
    case_id = uuid.uuid4()
    conn.fetchrow.return_value = {"id": case_id, "status": "in_review", "reviewer_id": uuid.uuid4(), "version": 2}
    assert (await v.claim_case(case_id, admin=admin(), conn=conn))["status"] == "in_review"

    conn.fetchrow.return_value = None
    conn.fetchval.return_value = False
    with pytest.raises(HTTPException) as exc:
        await v.claim_case(case_id, admin=admin(), conn=conn)
    assert exc.value.status_code == 404

    conn.fetchval.return_value = True
    with pytest.raises(HTTPException) as exc:
        await v.claim_case(case_id, admin=admin(), conn=conn)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_review_details_calculates_capacity_mismatch():
    conn = tx_conn()
    case = {"id": uuid.uuid4(), "venue_id": uuid.uuid4(), "status": "in_review"}
    conn.fetchrow.return_value = case
    conn.fetch.return_value = [
        {"id": uuid.uuid4(), "name": "Screen 1", "licensed_capacity": 100, "actual_seat_count": 98},
        {"id": uuid.uuid4(), "name": "Screen 2", "licensed_capacity": 50, "actual_seat_count": 50},
    ]

    result = await v.review_details(uuid.uuid4(), _=admin(), conn=conn)
    assert result["screens"][0]["capacity_mismatch"] is True
    assert result["screens"][1]["capacity_mismatch"] is False


@pytest.mark.asyncio
async def test_review_details_returns_404():
    conn = tx_conn()
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await v.review_details(uuid.uuid4(), _=admin(), conn=conn)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_decide_case_rejects_invalid_decision_and_stale_or_unclaimed_cases():
    with pytest.raises(HTTPException):
        v.validate_decision("bad", None)

    conn = tx_conn()
    conn.fetchrow.return_value = None
    with pytest.raises(HTTPException) as exc:
        await v.decide_case(uuid.uuid4(), v.DecisionRequest(expected_version=1, decision="approved"), admin=admin(), conn=conn)
    assert exc.value.status_code == 404

    conn.fetchrow.return_value = {"version": 2}
    with pytest.raises(HTTPException) as exc:
        await v.decide_case(uuid.uuid4(), v.DecisionRequest(expected_version=1, decision="approved"), admin=admin(), conn=conn)
    assert exc.value.status_code == 409

    conn.fetchrow.return_value = {
        "version": 1, "status": "submitted", "reviewer_id": None, "claim_active": False,
        "venue_id": uuid.uuid4(),
    }
    with pytest.raises(HTTPException) as exc:
        await v.decide_case(uuid.uuid4(), v.DecisionRequest(expected_version=1, decision="approved"), admin=admin(), conn=conn)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_decide_case_updates_case_venue_and_audit():
    conn = tx_conn()
    case_id = uuid.uuid4()
    venue_id = uuid.uuid4()
    admin_user = admin()
    conn.fetchrow.return_value = {
        "version": 1, "status": "in_review", "reviewer_id": admin_user["id"],
        "claim_active": True, "venue_id": venue_id,
    }

    result = await v.decide_case(
        case_id,
        v.DecisionRequest(expected_version=1, decision="changes_requested", reason="Fix the NOC"),
        admin=admin_user,
        conn=conn,
    )

    assert result == {"case_id": str(case_id), "status": "changes_requested", "version": 2}
    assert conn.execute.await_count == 3
    assert "verification_status = $2" in conn.execute.await_args_list[1].args[0]


@pytest.mark.asyncio
async def test_audit_history_returns_rows():
    conn = tx_conn()
    rows = [{"case_version": 1, "action": "submitted"}]
    conn.fetch.return_value = rows
    assert await v.audit_history(uuid.uuid4(), _=admin(), conn=conn) == rows
