"""Direct unit tests for Supabase Storage, verification workflow state machine, trust tiers, and document routes."""

from __future__ import annotations

import io
import json
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException, UploadFile

from models.verification import CaseType, DocumentType
from routers.verification_documents import (
    list_case_documents as vdoc_list,
    upload_case_document as vdoc_upload,
    view_document_signed_url,
)
from services.supabase_storage import (
    StorageError,
    StorageSignedUrlError,
    StorageUploadError,
    _get_storage_headers,
    create_signed_url,
    ensure_bucket_exists,
    upload_file_to_storage,
)
from services.trust_tier_service import (
    check_live_show_limit,
    evaluate_payout_eligibility,
    get_trust_tier_rules,
)
from services.verification import ALLOWED_TRANSITIONS, claim_case, log_action, transition_case


def _conn() -> AsyncMock:
    conn = AsyncMock()

    @asynccontextmanager
    async def _tx():
        yield

    conn.transaction = _tx
    return conn


def _mock_httpx_client(responses: list[MagicMock]):
    client = MagicMock()
    client.get = AsyncMock(side_effect=responses)
    client.post = AsyncMock(side_effect=responses)

    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=client)
    cm.__aexit__ = AsyncMock(return_value=False)
    return cm, client


@pytest.mark.asyncio
async def test_supabase_storage_bucket_upload_and_signed_url(monkeypatch):
    import services.supabase_storage as ss

    monkeypatch.setattr(ss, "SUPABASE_URL", "https://proj.supabase.co/")
    monkeypatch.setattr(ss, "SUPABASE_SERVICE_KEY", "srv-secret-key")

    assert _get_storage_headers() == {
        "Authorization": "Bearer srv-secret-key",
        "apiKey": "srv-secret-key",
    }
    assert _get_storage_headers("application/pdf")["Content-Type"] == "application/pdf"

    # Missing config short-circuits / raises typed errors
    monkeypatch.setattr(ss, "SUPABASE_URL", "")
    assert await ensure_bucket_exists("priv") is False
    with pytest.raises(StorageUploadError):
        await upload_file_to_storage("/a/b.pdf", b"123", "application/pdf")
    with pytest.raises(StorageSignedUrlError):
        await create_signed_url("a/b.pdf")

    monkeypatch.setattr(ss, "SUPABASE_URL", "https://proj.supabase.co/")

    # Bucket exists -> True
    r_ok = MagicMock(status_code=200, text="ok")
    cm, client = _mock_httpx_client([r_ok])
    with patch("services.supabase_storage.httpx.AsyncClient", return_value=cm):
        assert await ensure_bucket_exists("verification-docs") is True

    # Bucket missing (404) -> created (201) -> True
    r_404 = MagicMock(status_code=404, text="not found")
    r_201 = MagicMock(status_code=201, text="created")
    client_create = MagicMock()
    client_create.get = AsyncMock(return_value=r_404)
    client_create.post = AsyncMock(return_value=r_201)
    cm_create = MagicMock()
    cm_create.__aenter__ = AsyncMock(return_value=client_create)
    cm_create.__aexit__ = AsyncMock(return_value=False)
    with patch("services.supabase_storage.httpx.AsyncClient", return_value=cm_create):
        assert await ensure_bucket_exists("verification-docs") is True
    assert client_create.post.await_args.kwargs["json"]["public"] is False

    # Bucket create failure & unexpected check status raise StorageError
    r_500 = MagicMock(status_code=500, text="boom")
    cm_err, _ = _mock_httpx_client([r_500])
    with patch("services.supabase_storage.httpx.AsyncClient", return_value=cm_err):
        with pytest.raises(StorageError):
            await ensure_bucket_exists("verification-docs")

    # upload_file_to_storage: strips leading slash, sets x-upsert=false, raises on non-200/201
    r_up_ok = MagicMock(status_code=201, text="ok")
    cm_up, client_up = _mock_httpx_client([r_up_ok])
    with patch("services.supabase_storage.httpx.AsyncClient", return_value=cm_up):
        path = await upload_file_to_storage("/cases/doc.pdf", b"%PDF", "application/pdf", "bkt")
    assert path == "cases/doc.pdf"
    assert client_up.post.await_args.kwargs["headers"]["x-upsert"] == "false"

    cm_up_fail, _ = _mock_httpx_client([MagicMock(status_code=409, text="exists")])
    with patch("services.supabase_storage.httpx.AsyncClient", return_value=cm_up_fail):
        with pytest.raises(StorageUploadError):
            await upload_file_to_storage("cases/doc.pdf", b"%PDF", "application/pdf", "bkt")

    # create_signed_url: relative /object/... vs /storage/v1/... vs full URL + missing field error
    r_sign1 = MagicMock(status_code=200)
    r_sign1.json.return_value = {"signedURL": "/object/sign/bkt/a.pdf?token=x"}
    cm_s1, _ = _mock_httpx_client([r_sign1])
    with patch("services.supabase_storage.httpx.AsyncClient", return_value=cm_s1):
        signed1 = await create_signed_url("/a.pdf", expires_in=300, bucket_name="bkt")
    assert signed1["signed_url"] == "https://proj.supabase.co/storage/v1/object/sign/bkt/a.pdf?token=x"
    assert signed1["expires_in"] == 300

    r_sign2 = MagicMock(status_code=200)
    r_sign2.json.return_value = {"signedURL": "/storage/v1/object/sign/bkt/a.pdf?token=y"}
    cm_s2, _ = _mock_httpx_client([r_sign2])
    with patch("services.supabase_storage.httpx.AsyncClient", return_value=cm_s2):
        signed2 = await create_signed_url("a.pdf", expires_in=120, bucket_name="bkt")
    assert signed2["signed_url"] == "https://proj.supabase.co/storage/v1/object/sign/bkt/a.pdf?token=y"

    r_sign_bad = MagicMock(status_code=200)
    r_sign_bad.json.return_value = {}
    cm_sb, _ = _mock_httpx_client([r_sign_bad])
    with patch("services.supabase_storage.httpx.AsyncClient", return_value=cm_sb):
        with pytest.raises(StorageSignedUrlError):
            await create_signed_url("a.pdf")

    cm_s400, _ = _mock_httpx_client([MagicMock(status_code=400, text="bad")])
    with patch("services.supabase_storage.httpx.AsyncClient", return_value=cm_s400):
        with pytest.raises(StorageSignedUrlError):
            await create_signed_url("a.pdf")


@pytest.mark.asyncio
async def test_verification_state_machine_and_claim():
    conn = _conn()
    cid = uuid.uuid4()
    sid = uuid.uuid4()
    uid = uuid.uuid4()

    assert ALLOWED_TRANSITIONS[("IN_REVIEW", "approve")] == "APPROVED"

    # transition_case input checks
    with pytest.raises(HTTPException) as exc_act:
        await transition_case(conn, case_id=cid, action="unknown", actor_id=uid, actor_role="admin")
    assert exc_act.value.status_code == 400

    for req_reason in ("request_changes", "reject", "suspend"):
        with pytest.raises(HTTPException) as exc_r:
            await transition_case(conn, case_id=cid, action=req_reason, actor_id=uid, actor_role="admin", reason="  ")
        assert exc_r.value.status_code == 422

    # 404, 409 version mismatch, 409 status != IN_REVIEW, 409 wrong claimer, 409 expired claim
    conn.fetchrow.side_effect = [None]
    with pytest.raises(HTTPException) as e404:
        await transition_case(conn, case_id=cid, action="approve", actor_id=uid, actor_role="admin")
    assert e404.value.status_code == 404

    base_row = {
        "id": cid,
        "case_type": "VENUE",
        "subject_id": sid,
        "applicant_user_id": uuid.uuid4(),
        "status": "IN_REVIEW",
        "claimed_by": uid,
        "claim_expires_at": datetime.now(timezone.utc),
        "row_version": 3,
    }
    conn.fetchrow.side_effect = [base_row]
    with pytest.raises(HTTPException) as e_ver:
        await transition_case(conn, case_id=cid, action="approve", actor_id=uid, actor_role="admin", expected_version=2)
    assert e_ver.value.status_code == 409

    conn.fetchrow.side_effect = [dict(base_row, status="SUBMITTED")]
    with pytest.raises(HTTPException) as e_st:
        await transition_case(conn, case_id=cid, action="approve", actor_id=uid, actor_role="admin")
    assert e_st.value.status_code == 409

    conn.fetchrow.side_effect = [dict(base_row, claimed_by=uuid.uuid4())]
    with pytest.raises(HTTPException) as e_cl:
        await transition_case(conn, case_id=cid, action="approve", actor_id=uid, actor_role="admin")
    assert e_cl.value.status_code == 409

    conn.fetchrow.side_effect = [base_row]
    conn.fetchval.return_value = False
    with pytest.raises(HTTPException) as e_exp:
        await transition_case(conn, case_id=cid, action="approve", actor_id=uid, actor_role="admin")
    assert e_exp.value.status_code == 409

    # Valid transition updates VENUE status and logs action
    conn.fetchrow.side_effect = [
        base_row,
        {"id": cid, "case_type": "VENUE", "subject_id": sid, "status": "APPROVED", "row_version": 4},
    ]
    conn.fetchval.return_value = True
    out = await transition_case(
        conn, case_id=cid, action="approve", actor_id=uid, actor_role="platform_admin", reason="  Verified ", expected_version=3
    )
    assert out["status"] == "APPROVED" and out["row_version"] == 4
    assert conn.execute.await_count == 2  # update venues + log_action

    # claim_case bounds, 404, 409 not claimable, 409 active claim, happy path
    with pytest.raises(HTTPException) as e_min:
        await claim_case(conn, case_id=cid, actor_id=uid, actor_role="admin", claim_minutes=0)
    assert e_min.value.status_code == 422
    with pytest.raises(HTTPException) as e_max:
        await claim_case(conn, case_id=cid, actor_id=uid, actor_role="admin", claim_minutes=61)
    assert e_max.value.status_code == 422

    conn.fetchrow.side_effect = [None]
    with pytest.raises(HTTPException) as e_c404:
        await claim_case(conn, case_id=cid, actor_id=uid, actor_role="admin")
    assert e_c404.value.status_code == 404

    conn.fetchrow.side_effect = [dict(base_row, status="APPROVED")]
    with pytest.raises(HTTPException) as e_c409a:
        await claim_case(conn, case_id=cid, actor_id=uid, actor_role="admin")
    assert e_c409a.value.status_code == 409

    conn.fetchrow.side_effect = [base_row]
    conn.fetchval.return_value = True
    with pytest.raises(HTTPException) as e_c409b:
        await claim_case(conn, case_id=cid, actor_id=uid, actor_role="admin")
    assert e_c409b.value.status_code == 409

    conn.fetchrow.side_effect = [
        dict(base_row, status="SUBMITTED", claimed_by=None, claim_expires_at=None),
        {"id": cid, "status": "IN_REVIEW", "claimed_by": uid, "row_version": 4},
    ]
    claimed = await claim_case(conn, case_id=cid, actor_id=uid, actor_role="admin", claim_minutes=30)
    assert claimed["status"] == "IN_REVIEW" and claimed["row_version"] == 4

    # log_action direct check
    conn.execute.reset_mock()
    await log_action(conn, actor_id=uid, actor_role="admin", action="claim", entity_type="case", entity_id=cid)
    assert conn.execute.await_count == 1


@pytest.mark.asyncio
async def test_trust_tier_rules_payout_and_live_show_limits():
    conn = _conn()
    org_id = uuid.uuid4()
    uid = uuid.uuid4()

    # get_trust_tier_rules: parses JSON string or falls back cleanly
    conn.fetchrow.return_value = {
        "tier": "TIER_2",
        "max_live_shows": 10,
        "payout_hold_days": 3,
        "rules": json.dumps({"instant_payout": True, "ticket_price_limit": 25000}),
        "description": "Trusted",
    }
    rules = await get_trust_tier_rules(conn, "TIER_2")
    assert rules["max_live_shows"] == 10 and rules["rules"]["instant_payout"] is True

    conn.fetchrow.return_value = None
    fallback = await get_trust_tier_rules(conn, "TIER_1")
    assert fallback["max_live_shows"] == 2 and fallback["payout_hold_days"] == 14

    # evaluate_payout_eligibility: not found, suspended, inactive+unverified bank, eligible instant payout
    conn.fetchrow.side_effect = [None]
    nf = await evaluate_payout_eligibility(conn, org_id)
    assert nf["eligible"] is False and nf["verification_status"] == "NOT_FOUND"

    conn.fetchrow.side_effect = [
        {"id": org_id, "user_id": uid, "legal_name": "Acme", "verification_status": "SUSPENDED", "trust_tier": "TIER_1", "suspension_reason": "Audit", "user_status": "suspended"},
        {"id": uuid.uuid4(), "holder_name": "Acme", "ifsc": "HDFC0001234", "account_masked": "****1234", "verified": False},
        None,
    ]
    susp = await evaluate_payout_eligibility(conn, org_id)
    assert susp["eligible"] is False
    assert len(susp["reasons"]) == 3

    conn.fetchrow.side_effect = [
        {"id": org_id, "user_id": uid, "legal_name": "Acme", "verification_status": "APPROVED", "trust_tier": "TIER_2", "suspension_reason": None, "user_status": "active"},
        {"id": uuid.uuid4(), "holder_name": "Acme", "ifsc": "HDFC0001234", "account_masked": "****1234", "verified": True},
        {"tier": "TIER_2", "max_live_shows": 10, "payout_hold_days": 1, "rules": {"instant_payout": True, "ticket_price_limit": 50000}, "description": "T2"},
    ]
    ok = await evaluate_payout_eligibility(conn, org_id)
    assert ok["eligible"] is True and ok["instant_payout"] is True and ok["bank_account_masked"] == "****1234"

    # check_live_show_limit: unapproved, at quota, under quota
    conn.fetchrow.side_effect = [{"id": org_id, "user_id": uid, "verification_status": "PENDING", "trust_tier": "TIER_1"}]
    lim_un = await check_live_show_limit(conn, org_id)
    assert lim_un["allowed"] is False and lim_un["max_live_shows"] == 0

    conn.fetchrow.side_effect = [
        {"id": org_id, "user_id": uid, "verification_status": "APPROVED", "trust_tier": "TIER_1"},
        None,  # fallback max_live_shows = 2
    ]
    conn.fetchval.return_value = 2
    lim_full = await check_live_show_limit(conn, org_id)
    assert lim_full["allowed"] is False and lim_full["remaining_slots"] == 0

    conn.fetchrow.side_effect = [
        {"id": org_id, "user_id": uid, "verification_status": "APPROVED", "trust_tier": "TIER_1"},
        None,
    ]
    conn.fetchval.return_value = 1
    lim_ok = await check_live_show_limit(conn, org_id)
    assert lim_ok["allowed"] is True and lim_ok["remaining_slots"] == 1


@pytest.mark.asyncio
async def test_verification_documents_router_endpoints():
    conn = _conn()
    cid = uuid.uuid4()
    did = uuid.uuid4()
    uid = uuid.uuid4()
    user = {"id": uid, "roles": ["manager"]}
    up = UploadFile(filename="pan.pdf", file=io.BytesIO(b"%PDF-1.4"), headers={"content-type": "application/pdf"})

    # Invalid valid_to raises 400
    with pytest.raises(HTTPException) as exc_dt:
        await vdoc_upload(
            case_id=cid, file=up, doc_type=DocumentType.PAN, case_type=CaseType.ORGANIZER,
            valid_to="not-a-date", current_user=user, conn=conn
        )
    assert exc_dt.value.status_code == 400

    # Valid upload passes parsed date to upload_document
    up2 = UploadFile(filename="pan.pdf", file=io.BytesIO(b"%PDF-1.4"), headers={"content-type": "application/pdf"})
    with patch("routers.verification_documents.upload_document", new=AsyncMock(return_value={"id": str(did)})) as up_mock:
        res = await vdoc_upload(
            case_id=cid, file=up2, doc_type=DocumentType.PAN, case_type=CaseType.ORGANIZER,
            doc_number="ABCDE1234F", issued_by="ITD", valid_to="2028-05-01", current_user=user, conn=conn
        )
    assert res["id"] == str(did)
    assert up_mock.await_args.kwargs["valid_to"] == date(2028, 5, 1)

    with patch("routers.verification_documents.get_view_url", new=AsyncMock(return_value={"signed_url": "https://s/1"})):
        view = await view_document_signed_url(document_id=did, current_user=user, conn=conn)
    assert view["signed_url"] == "https://s/1"

    # list_case_documents: 403 when denied, serializes UUID/date rows when allowed
    with patch("routers.verification_documents.verify_case_access", new=AsyncMock(return_value=False)):
        with pytest.raises(HTTPException) as exc_403:
            await vdoc_list(case_id=cid, current_user=user, conn=conn)
    assert exc_403.value.status_code == 403

    now = datetime.now(timezone.utc)
    conn.fetch.return_value = [{
        "id": did,
        "case_id": cid,
        "case_type": "ORGANIZER",
        "doc_type": "PAN",
        "version": 1,
        "doc_number_masked": "******234F",
        "issued_by": "ITD",
        "valid_to": date(2028, 5, 1),
        "review_status": "PENDING",
        "reviewer_comment": None,
        "uploaded_by": uid,
        "uploaded_at": now,
        "reviewed_by": None,
        "reviewed_at": None,
    }]
    with patch("routers.verification_documents.verify_case_access", new=AsyncMock(return_value=True)):
        docs = await vdoc_list(case_id=cid, current_user=user, conn=conn)
    assert len(docs) == 1 and docs[0]["id"] == str(did) and docs[0]["valid_to"] == "2028-05-01"
