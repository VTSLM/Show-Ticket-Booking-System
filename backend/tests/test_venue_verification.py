"""Unit tests covering venue verification lifecycle endpoints (manager & admin)."""

from __future__ import annotations

import io
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException, UploadFile

from routers.venue_verification import (
    DecisionRequest,
    VenueDraft,
    _check_case_access,
    audit_history,
    claim_case,
    create_application,
    decide_case,
    download_case_document,
    list_case_documents,
    my_applications,
    review_details,
    review_queue,
    submit_application,
    update_draft,
    upload_case_document,
    validate_decision,
)


def _conn() -> AsyncMock:
    conn = AsyncMock()

    @asynccontextmanager
    async def _tx():
        yield

    conn.transaction = _tx
    return conn


def _user(*roles: str, uid: uuid.UUID | None = None) -> dict:
    return {"id": uid or uuid.uuid4(), "roles": list(roles), "email": "u@ticketflow.test"}


def test_validate_decision_and_draft_constraints():
    validate_decision("approved", None)
    validate_decision("rejected", "Missing fire NOC")
    validate_decision("changes_requested", "Upload clear scan")

    with pytest.raises(HTTPException) as exc1:
        validate_decision("invalid", "ok")
    assert exc1.value.status_code == 422

    for dec in ("rejected", "changes_requested"):
        with pytest.raises(HTTPException) as exc2:
            validate_decision(dec, "   ")
        assert exc2.value.status_code == 422


@pytest.mark.asyncio
async def test_venue_application_crud_submit_and_access():
    conn = _conn()
    mgr_id = uuid.uuid4()
    mgr = _user("manager", uid=mgr_id)
    other = _user("manager")
    admin = _user("admin")
    cid = uuid.uuid4()
    vid = uuid.uuid4()
    now = datetime.now(timezone.utc)

    # create_application
    conn.fetchrow.side_effect = [
        {"id": vid},
        {"id": cid, "venue_id": vid, "status": "draft", "version": 1, "created_at": now},
    ]
    draft = VenueDraft(
        name="  IMAX Hall ",
        address=" 12 Main Rd ",
        city=" Ahmedabad ",
        state=" GJ ",
        pincode=" 380001 ",
        licensed_capacity=200,
        license_expiry=date(2028, 1, 1),
    )
    created = await create_application(body=draft, user=mgr, conn=conn)
    assert created["status"] == "draft" and created["version"] == 1
    assert conn.fetchrow.await_args_list[0].args[1] == "IMAX Hall"

    # my_applications
    conn.fetch.return_value = [{"id": cid, "status": "draft", "name": "IMAX Hall"}]
    assert await my_applications(user=mgr, conn=conn) == [{"id": cid, "status": "draft", "name": "IMAX Hall"}]

    # update_draft: 404, 409, and happy path
    conn.fetchrow.side_effect = [None]
    with pytest.raises(HTTPException) as exc404:
        await update_draft(case_id=cid, body=draft, user=mgr, conn=conn)
    assert exc404.value.status_code == 404

    conn.fetchrow.side_effect = [{"id": cid, "venue_id": vid, "status": "approved"}]
    with pytest.raises(HTTPException) as exc409:
        await update_draft(case_id=cid, body=draft, user=mgr, conn=conn)
    assert exc409.value.status_code == 409

    conn.fetchrow.side_effect = [
        {"id": cid, "venue_id": vid, "status": "changes_requested"},
        {"id": cid, "venue_id": vid, "status": "changes_requested", "version": 3, "updated_at": now},
    ]
    upd = await update_draft(case_id=cid, body=draft, user=mgr, conn=conn)
    assert upd["version"] == 3

    # submit_application: 404, 409, happy path increments version
    conn.fetchrow.side_effect = [None]
    with pytest.raises(HTTPException) as exc_s404:
        await submit_application(case_id=cid, user=mgr, conn=conn)
    assert exc_s404.value.status_code == 404

    conn.fetchrow.side_effect = [{"id": cid, "venue_id": vid, "status": "submitted", "version": 2}]
    with pytest.raises(HTTPException) as exc_s409:
        await submit_application(case_id=cid, user=mgr, conn=conn)
    assert exc_s409.value.status_code == 409

    conn.fetchrow.side_effect = [{"id": cid, "venue_id": vid, "status": "draft", "version": 1}]
    sub = await submit_application(case_id=cid, user=mgr, conn=conn)
    assert sub == {"case_id": str(cid), "status": "submitted", "version": 2}

    # _check_case_access: missing, non-owner denied (404), owner & admin allowed
    conn.fetchrow.side_effect = [None]
    with pytest.raises(HTTPException) as exc_acc1:
        await _check_case_access(conn, cid, mgr)
    assert exc_acc1.value.status_code == 404

    conn.fetchrow.side_effect = [{"applicant_id": mgr_id}]
    with pytest.raises(HTTPException) as exc_acc2:
        await _check_case_access(conn, cid, other)
    assert exc_acc2.value.status_code == 404

    conn.fetchrow.side_effect = [{"applicant_id": mgr_id}, {"applicant_id": mgr_id}]
    await _check_case_access(conn, cid, mgr)
    await _check_case_access(conn, cid, admin)


@pytest.mark.asyncio
async def test_venue_document_upload_list_and_download(tmp_path, monkeypatch):
    import routers.venue_verification as vv

    monkeypatch.setattr(vv, "PRIVATE_UPLOAD_DIR", tmp_path)
    conn = _conn()
    mgr_id = uuid.uuid4()
    mgr = _user("manager", uid=mgr_id)
    cid = uuid.uuid4()
    did = uuid.uuid4()

    def _file(name: str, ctype: str, data: bytes) -> UploadFile:
        return UploadFile(filename=name, file=io.BytesIO(data), headers={"content-type": ctype})

    # Invalid kind (422)
    with pytest.raises(HTTPException) as exc_k:
        await upload_case_document(
            case_id=cid, kind="passport", file=_file("a.jpg", "image/jpeg", b"123"), user=mgr, conn=conn
        )
    assert exc_k.value.status_code == 422

    # Missing case (404) & wrong status (409)
    conn.fetchrow.side_effect = [None]
    with pytest.raises(HTTPException) as exc_m:
        await upload_case_document(
            case_id=cid, kind="venue_photo", file=_file("a.jpg", "image/jpeg", b"123"), user=mgr, conn=conn
        )
    assert exc_m.value.status_code == 404

    conn.fetchrow.side_effect = [{"id": cid, "status": "approved"}]
    with pytest.raises(HTTPException) as exc_st:
        await upload_case_document(
            case_id=cid, kind="venue_photo", file=_file("a.jpg", "image/jpeg", b"123"), user=mgr, conn=conn
        )
    assert exc_st.value.status_code == 409

    # Bad MIME (415), empty file (400), > 8MB (413)
    conn.fetchrow.side_effect = None
    conn.fetchrow.return_value = {"id": cid, "status": "draft"}
    with pytest.raises(HTTPException) as exc_mime:
        await upload_case_document(
            case_id=cid, kind="venue_photo", file=_file("a.exe", "application/octet-stream", b"12"), user=mgr, conn=conn
        )
    assert exc_mime.value.status_code == 415

    with pytest.raises(HTTPException) as exc_emp:
        await upload_case_document(
            case_id=cid, kind="venue_photo", file=_file("a.png", "image/png", b""), user=mgr, conn=conn
        )
    assert exc_emp.value.status_code == 400

    with pytest.raises(HTTPException) as exc_big:
        await upload_case_document(
            case_id=cid,
            kind="seating_plan",
            file=_file("plan.pdf", "application/pdf", b"x" * (vv.MAX_UPLOAD_BYTES + 1)),
            user=mgr,
            conn=conn,
        )
    assert exc_big.value.status_code == 413

    # Happy upload
    res = await upload_case_document(
        case_id=cid, kind="venue_photo", file=_file("front.jpg", "image/jpeg", b"\xff\xd8jpgdata"), user=mgr, conn=conn
    )
    assert res["kind"] == "venue_photo" and res["message"] == "File uploaded"
    stored_files = list(tmp_path.iterdir())
    assert len(stored_files) == 1

    # DB failure cleans up stored file
    conn.execute.side_effect = RuntimeError("db err")
    with pytest.raises(RuntimeError):
        await upload_case_document(
            case_id=cid, kind="seating_plan", file=_file("p.pdf", "application/pdf", b"%PDF"), user=mgr, conn=conn
        )
    assert len(list(tmp_path.iterdir())) == 1

    # list_case_documents & download_case_document
    conn.fetchrow.side_effect = [{"applicant_id": mgr_id}]
    conn.fetch.return_value = [{"id": did, "kind": "venue_photo", "original_filename": "front.jpg"}]
    docs = await list_case_documents(case_id=cid, user=mgr, conn=conn)
    assert len(docs) == 1

    # Missing document row (404), missing file on disk (404), valid FileResponse
    conn.fetchrow.side_effect = [{"applicant_id": mgr_id}, None]
    with pytest.raises(HTTPException) as exc_doc:
        await download_case_document(case_id=cid, document_id=did, user=mgr, conn=conn)
    assert exc_doc.value.status_code == 404

    conn.fetchrow.side_effect = [
        {"applicant_id": mgr_id},
        {"storage_key": "missing.jpg", "original_filename": "missing.jpg", "content_type": "image/jpeg"},
    ]
    with pytest.raises(HTTPException) as exc_disk:
        await download_case_document(case_id=cid, document_id=did, user=mgr, conn=conn)
    assert exc_disk.value.status_code == 404

    conn.fetchrow.side_effect = [
        {"applicant_id": mgr_id},
        {"storage_key": stored_files[0].name, "original_filename": "front.jpg", "content_type": "image/jpeg"},
    ]
    dl = await download_case_document(case_id=cid, document_id=did, user=mgr, conn=conn)
    assert dl.media_type == "image/jpeg"


@pytest.mark.asyncio
async def test_venue_admin_queue_claim_details_decide_and_audit():
    conn = _conn()
    admin_id = uuid.uuid4()
    admin = _user("admin", uid=admin_id)
    cid = uuid.uuid4()
    vid = uuid.uuid4()

    # queue
    conn.fetch.return_value = [{"id": cid, "status": "submitted"}]
    assert len(await review_queue(_=admin, conn=conn)) == 1

    # claim: success, 404, 409
    conn.fetchrow.side_effect = [{"id": cid, "status": "in_review", "reviewer_id": admin_id}]
    assert (await claim_case(case_id=cid, admin=admin, conn=conn))["status"] == "in_review"

    conn.fetchrow.side_effect = [None]
    conn.fetchval.return_value = False
    with pytest.raises(HTTPException) as exc_c404:
        await claim_case(case_id=cid, admin=admin, conn=conn)
    assert exc_c404.value.status_code == 404

    conn.fetchrow.side_effect = [None]
    conn.fetchval.return_value = True
    with pytest.raises(HTTPException) as exc_c409:
        await claim_case(case_id=cid, admin=admin, conn=conn)
    assert exc_c409.value.status_code == 409

    # review_details: 404 and screen capacity_mismatch calculation
    conn.fetchrow.side_effect = [None]
    with pytest.raises(HTTPException) as exc_d404:
        await review_details(case_id=cid, _=admin, conn=conn)
    assert exc_d404.value.status_code == 404

    conn.fetchrow.side_effect = [{"id": cid, "venue_id": vid, "status": "in_review"}]
    conn.fetch.return_value = [
        {"id": uuid.uuid4(), "name": "S1", "licensed_capacity": 100, "actual_seat_count": 90},
        {"id": uuid.uuid4(), "name": "S2", "licensed_capacity": 50, "actual_seat_count": 50},
    ]
    det = await review_details(case_id=cid, _=admin, conn=conn)
    assert det["screens"][0]["capacity_mismatch"] is True
    assert det["screens"][1]["capacity_mismatch"] is False

    # decide_case: 404, stale version 409, missing active claim 409, valid approve
    conn.fetchrow.side_effect = [None]
    with pytest.raises(HTTPException) as exc_dec404:
        await decide_case(case_id=cid, body=DecisionRequest(expected_version=1, decision="approved"), admin=admin, conn=conn)
    assert exc_dec404.value.status_code == 404

    conn.fetchrow.side_effect = [{"id": cid, "venue_id": vid, "status": "in_review", "reviewer_id": admin_id, "claim_expires_at": None, "version": 2, "claim_active": True}]
    with pytest.raises(HTTPException) as exc_ver:
        await decide_case(case_id=cid, body=DecisionRequest(expected_version=1, decision="approved"), admin=admin, conn=conn)
    assert exc_ver.value.status_code == 409

    conn.fetchrow.side_effect = [{"id": cid, "venue_id": vid, "status": "in_review", "reviewer_id": uuid.uuid4(), "claim_expires_at": None, "version": 2, "claim_active": True}]
    with pytest.raises(HTTPException) as exc_claim:
        await decide_case(case_id=cid, body=DecisionRequest(expected_version=2, decision="approved"), admin=admin, conn=conn)
    assert exc_claim.value.status_code == 409

    conn.fetchrow.side_effect = [{"id": cid, "venue_id": vid, "status": "in_review", "reviewer_id": admin_id, "claim_expires_at": None, "version": 2, "claim_active": True}]
    decided = await decide_case(
        case_id=cid,
        body=DecisionRequest(expected_version=2, decision="rejected", reason="  Expired license  "),
        admin=admin,
        conn=conn,
    )
    assert decided == {"case_id": str(cid), "status": "rejected", "version": 3}

    # audit_history
    conn.fetch.return_value = [{"case_version": 1, "action": "submitted"}]
    assert await audit_history(case_id=cid, _=admin, conn=conn) == [{"case_version": 1, "action": "submitted"}]
