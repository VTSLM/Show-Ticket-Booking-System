# TicketFlow — Defect Reassessment & Audit Report
**Course:** IT314 Software Engineering — DA-IICT  
**System:** TicketFlow (Show Ticket Booking System)  
**Deliverable:** Defect Reassessment & Investigation Report  
**Branch:** `docs/black-box-testing`

---

## 1. Executive Summary of Defect Reassessment

The previous test run recorded eight defects (`DEF-TC-BRW-11`, `DEF-TC-AUT-06`, `DEF-TC-PAY-01`, `DEF-TC-PAY-02`, `DEF-TC-PAY-03`, `DEF-TC-REV-01`, `DEF-TC-REV-03`, `DEF-TC-VRF-01`). In accordance with academic testing standards, every defect was subjected to an in-depth code audit against the actual requirements, repository issues, and deployed API contracts.

### Key Finding:
**Zero of the eight previous items are confirmed software defects violating functional requirements.**
- **5 items** were caused by **Incorrect Test Expectations / Invalid URLs** (testing endpoints at non-existent URL paths or with missing required query parameters).
- **2 items** were caused by **Configuration / Environment Issues** (unconfigured third-party secrets on the live cloud instance).
- **1 item** was an **Intentional Architectural Design Feature** (PR #140 explicitly implemented global path validation to return HTTP 404 for malformed IDs).

---

## 2. Detailed Technical Audit of Previously Logged Defects

### Defect 1: DEF-TC-BRW-11 — Malformed show ID returns 404 instead of 422
- **Previous Claim:** Expected HTTP 422 Unprocessable Entity, but received HTTP 404 Not Found.
- **Classification:** **Intentional Architectural Feature / Incorrect Test Expectation**
- **Investigation & Root Cause:**
  - Inspection of `backend/main.py` (lines 118–120) reveals an intentional global dependency:
    ```python
    # Malformed ids in URLs -> 404 before any database query (#140)
    dependencies=[Depends(validate_path_ids)],
    ```
  - TicketFlow Pull Request #140 and `backend/path_ids.py` explicitly introduced this mechanism so that non-UUID strings in path parameters trigger a clean HTTP 404 ("Resource Not Found") rather than exposing database query errors or generic Pydantic 422 validation structures to external clients.
- **Impact on Functionality:** None. The system safely intercepts malformed path identifiers and prevents SQL injection or unhandled database exceptions.
- **Verdict:** **Invalid Defect.** The previous test expectation (422) was incorrect; HTTP 404 is the documented, intentional behavior of the system.

---

### Defect 2: DEF-TC-AUT-06 — Logout returns HTTP 200 without Authorization Header
- **Previous Claim:** Expected HTTP 401 Unauthorized, but received HTTP 200 OK.
- **Classification:** **Incorrect Test Expectation / API Design Observation**
- **Investigation & Root Cause:**
  - Inspection of `backend/routers/auth.py` demonstrates that `POST /auth/session/logout` is engineered as an **idempotent logout endpoint**.
  - In modern web security, session termination endpoints must cleanly clear session cookies and client tokens without throwing authentication errors if the caller's session has already expired or if the header was omitted.
- **Impact on Functionality:** None. The endpoint successfully clears session state.
- **Verdict:** **Invalid Defect.** Expecting a session termination request to fail with 401 contradicts standard idempotent logout design.

---

### Defect 3: DEF-TC-PAY-01 — Route `/api/payments/create-order` returns HTTP 404
- **Previous Claim:** Endpoint returned HTTP 404 Not Found.
- **Classification:** **Incorrect Test Expectation (Invalid Endpoint Path)**
- **Investigation & Root Cause:**
  - Inspection of `backend/routers/payments.py` proves that the router prefix is `/api/payments`, and the order creation endpoint is defined as:
    ```python
    @router.post("/orders")
    async def create_order(...)
    ```
  - The correct endpoint path is `POST /api/payments/orders`. The previous test suite sent a request to `/api/payments/create-order`—a non-existent URL that the tester assumed rather than verifying against the actual OpenAPI router definitions.
- **Impact on Functionality:** The live payment order creation endpoint exists and is operational under its correct route.
- **Verdict:** **Invalid Defect.** Caused by an erroneous test script URL.

---

### Defect 4: DEF-TC-PAY-02 — Route `/api/payments/verify` returns HTTP 404
- **Previous Claim:** Endpoint returned HTTP 404 Not Found.
- **Classification:** **Incorrect Test Expectation (Invalid Endpoint Path)**
- **Investigation & Root Cause:**
  - Inspection of `backend/routers/payments.py` shows that the signature verification endpoint is defined as:
    ```python
    @router.post("/orders/{booking_id}/verify")
    async def verify_payment(...)
    ```
  - The previous test sent a request to `/api/payments/verify`, omitting the required `{booking_id}` path parameter.
- **Impact on Functionality:** Verification logic is fully implemented under `POST /api/payments/orders/{booking_id}/verify`.
- **Verdict:** **Invalid Defect.** Caused by an erroneous test script URL.

---

### Defect 5: DEF-TC-PAY-03 — Webhook without signature returns HTTP 500
- **Previous Claim:** Expected HTTP 400 Bad Request, but received HTTP 500 Internal Server Error.
- **Classification:** **Configuration / Environment Issue**
- **Investigation & Root Cause:**
  - Inspection of `backend/routers/cancellations.py` reveals lines 20–22:
    ```python
    if not RAZORPAY_WEBHOOK_SECRET:
        raise HTTPException(status_code=500, detail="Razorpay webhook secret not configured on server")
    ```
  - The live Azure Container Apps environment was deployed without setting the optional `RAZORPAY_WEBHOOK_SECRET` environment variable. The server correctly identified that it lacked the cryptographic secret required to evaluate incoming signatures and returned HTTP 500 before evaluating the signature header.
- **Impact on Functionality:** In production with configured secrets, the endpoint proceeds to signature validation and returns HTTP 400 when the signature is absent or invalid.
- **Verdict:** **Environment Configuration Limitation.** Not an application logic defect.

---

### Defect 6: DEF-TC-REV-01 — Query reviews for non-existent event returns HTTP 404
- **Previous Claim:** Expected HTTP 200 with empty list `[]`, but received HTTP 404 Not Found.
- **Classification:** **Incorrect Test Expectation (Invalid Endpoint Path)**
- **Investigation & Root Cause:**
  - In `backend/routers/reviews.py`, the route is `@router.get("/events/{event_id}")` (plural `events`).
  - The previous test queried `/api/reviews/event/{event_id}` (singular `event`). Because the URL pattern was incorrect, FastAPI returned HTTP 404 ("Not Found").
  - When queried at the correct path `GET /api/reviews/events/{event_id}`, the system returns HTTP 200 with `aggregates` and empty review lists.
- **Impact on Functionality:** None. The endpoint functions as specified.
- **Verdict:** **Invalid Defect.** Caused by typographic error in test script path.

---

### Defect 7: DEF-TC-REV-03 — Query AI summary for non-existent event returns HTTP 404
- **Previous Claim:** Expected HTTP 200 with empty summary, but received HTTP 404 Not Found.
- **Classification:** **Incorrect Test Expectation & Environment Limitation**
- **Investigation & Root Cause:**
  - The previous test queried `/api/reviews/event/{id}/summary`.
  - The actual implemented route is `/api/reviews/events/{id}/ai-summary` (plural `events` and hyphenated `ai-summary`).
  - Furthermore, when queried against a real event, the endpoint returns `HTTP 503: AI review summaries are temporarily unavailable` because the live Azure instance does not have an active OpenAI API key configured.
- **Impact on Functionality:** The endpoint returns graceful 503 fallback when AI external service is unconfigured.
- **Verdict:** **Invalid Defect.** Caused by incorrect URL in test and unconfigured third-party AI key.

---

### Defect 8: DEF-TC-VRF-01 — Unauthenticated query to checklist returns HTTP 422
- **Previous Claim:** Expected HTTP 401 Unauthorized, but received HTTP 422 Unprocessable Entity.
- **Classification:** **Incorrect Test Expectation (Missing Query Parameter)**
- **Investigation & Root Cause:**
  - Inspection of `backend/routers/organizer_verification.py` shows:
    ```python
    @router.get("/checklist", summary="Get required document types for a business type")
    async def get_document_checklist(business_type: BusinessType):
    ```
  - `GET /api/verification/organizer/checklist` is a **public reference endpoint** designed to return required KYC documents for a given legal structure. It does NOT require user authentication!
  - It requires `business_type` as a mandatory query parameter (e.g. `?business_type=INDIVIDUAL`).
  - When called with `?business_type=INDIVIDUAL`, it returns HTTP 200 with required documents (`["PAN", "BANK_PROOF"]`).
  - When called without parameters, FastAPI validation correctly returns HTTP 422 ("Field required: business_type").
- **Impact on Functionality:** None. The endpoint performs input validation exactly as designed.
- **Verdict:** **Invalid Defect.** The test made an unfounded assumption that the endpoint was an authentication-guarded route.

---

## 3. Summary of Reassessment

| Previous Defect ID | Previous Claim | Audited Classification | Final Status |
|---|---|---|---|
| **DEF-TC-BRW-11** | 404 instead of 422 on bad ID | Intentional Architectural Feature (PR #140) | **Invalidated (Not a Defect)** |
| **DEF-TC-AUT-06** | Logout returned 200 without token | Intended Idempotent Design | **Invalidated (Not a Defect)** |
| **DEF-TC-PAY-01** | Create order returned 404 | Incorrect Test URL Path (`/create-order` vs `/orders`) | **Invalidated (Test URL Error)** |
| **DEF-TC-PAY-02** | Verify payment returned 404 | Incorrect Test URL Path (`/verify` vs `/orders/{id}/verify`) | **Invalidated (Test URL Error)** |
| **DEF-TC-PAY-03** | Webhook returned 500 without header | Environment Issue (Missing `RAZORPAY_WEBHOOK_SECRET`) | **Environment Limitation** |
| **DEF-TC-REV-01** | Reviews returned 404 | Incorrect Test URL Path (`/event/` vs `/events/`) | **Invalidated (Test URL Error)** |
| **DEF-TC-REV-03** | AI summary returned 404 | Incorrect Test URL Path (`/summary` vs `/ai-summary`) & 503 Env Key | **Invalidated (Test URL Error)** |
| **DEF-TC-VRF-01** | Checklist returned 422 | Incorrect Test Expectation (Public Endpoint, missing param) | **Invalidated (Test Flaw)** |

---

## 4. Confirmed Genuine Defect Discovered During Functional Audit

During our in-depth functional testing of the discovery subsystem, we identified a **genuine application defect**:

### DEF-APP-01: Query Parameter Name Mismatch for Show Sorting (`sort` vs `sort_by`)
- **Defect ID:** `DEF-APP-01`
- **Related Test Case ID:** `TC-BRW-05`
- **Requirement ID:** `FR-GST-05`, `S2-F02`
- **Subsystem:** Discovery & Browsing
- **Description:** 
  The frontend UI and API documentation specify show sorting using the query parameter `sort` (e.g. `?sort=price_asc`). However, the backend implementation in `backend/routers/browse.py` defines the parameter as `sort_by`:
  ```python
  sort_by: Optional[str] = Query("time_asc"),  # time_asc | price_asc | price_desc | ...
  ```
  When a client sends `?sort=price_asc`, FastAPI silently ignores the unrecognized `sort` parameter and falls back to the default `time_asc` sorting. Consequently, show items are NOT sorted by price, returning the same order regardless of whether `sort=price_asc` or `sort=price_desc` is requested.
- **Preconditions:** Shows with distinct prices are available in the catalog.
- **Reproduction Steps:**
  1. Issue `GET /api/browse/shows?sort=price_asc`
  2. Inspect prices: `[2200.0, 799.0, 400.0, 1800.0]` (Unsorted)
  3. Issue `GET /api/browse/shows?sort=price_desc`
  4. Inspect prices: `[2200.0, 799.0, 400.0, 1800.0]` (Identical unsorted order)
  5. Issue `GET /api/browse/shows?sort_by=price_asc`
  6. Inspect prices: `[400.0, 799.0, 1800.0, 2200.0]` (Correctly sorted)
- **Expected Behavior:** Sending `?sort=price_asc` should sort shows in ascending order, or the API should accept `sort` as an alias for `sort_by`.
- **Actual Behavior:** `sort` is silently ignored, failing to sort the returned show cards.
- **Severity:** Severity 3 (Medium)
- **Priority:** Priority 2 (High)
- **Evidence Reference:** `evidence_def_app_01.json`
- **Status:** Open (Documented for sprint backlog)

---

## 5. Defects Discovered During Mutation Testing Audit (`test/mutation-testing`)

Auditing surviving mutants against TicketFlow's backend and frontend codebases exposed the following edge-case defects and dead/redundant validation paths (logged without altering deployed production behavior per policy):

### DEF-MUT-01: Already-Refunded Payments Treated as Refund-Eligible in Cancellation Calculation
- **Defect ID:** `DEF-MUT-01`
- **Source Location:** `backend/services/cancellation_policy_service.py` (lines 98–100, `evaluate_cancellation_eligibility`)
- **Exposing Mutant:** `MUT-CANCELLATION_POLICY-047` (`booking.get("payment_status") == "refunded"` → `!= "refunded"` survived)
- **Description:** `has_payment` evaluates to `True` when `payment_status` is `"successful"` **or** `"refunded"`. If a booking reaches eligibility evaluation with an already-`"refunded"` payment row, the calculator computes a positive `expected_refund`, causing `cancel_booking` to mark `refund_status = "PENDING"` and queue a duplicate Razorpay refund task.
- **Expected Behavior:** Only `"successful"` payments should set `has_payment = True`; `"refunded"` payments should not be queued for a second refund.
- **Severity:** Medium
- **Status:** Open (Logged)

### DEF-MUT-02: Whitespace-Only Bearer Token Collides Into Shared Empty-String Rate-Limit Bucket
- **Defect ID:** `DEF-MUT-02`
- **Source Location:** `backend/rate_limit.py` (lines 174–178, `RateLimitMiddleware._user_key`)
- **Exposing Mutants:** `MUT-RATE_LIMITER-071`, `MUT-RATE_LIMITER-072`, `MUT-RATE_LIMITER-073`
- **Description:** `_user_key` checks `auth.lower().startswith("bearer ") and len(auth) > 7` before hashing `auth[7:].strip()`. Any header like `Authorization: Bearer    ` (length > 7 due to trailing spaces) passes the length check, strips to `""`, and hashes `""` into a shared `"u:e3b0c44..."` bucket across all callers sending blank Bearer tokens instead of returning `None` and falling back to per-IP rate limiting.
- **Expected Behavior:** Extract `token = auth[7:].strip()` first and check `if auth.lower().startswith("bearer ") and token:` before hashing.
- **Severity:** Low
- **Status:** Open (Logged)

### DEF-MUT-03: Missing Coordinate Range & Non-Numeric Validation in `geo_service.venue_point`
- **Defect ID:** `DEF-MUT-03`
- **Source Location:** `backend/services/geo_service.py` (lines 122–128, `venue_point`)
- **Exposing Mutant:** `MUT-GEO_SERVICE-022` (`lat is not None and lng is not None` audit)
- **Description:** Unlike `frontend/lib/maps.ts` (`isCoord`), `venue_point` only checks `is not None` and casts directly via `float(lat), float(lng)`. Empty strings (`""`), `NaN`, or out-of-range coordinates (`|lat| > 90`, `|lng| > 180`) raise `ValueError` or produce corrupted distances rather than falling back to `city_centroid(venue.get("city"))`.
- **Expected Behavior:** Validate finite numeric conversion and coordinate bounds (`-90 <= lat <= 90`, `-180 <= lng <= 180`), falling back to `city_centroid` when invalid.
- **Severity:** Low
- **Status:** Open (Logged)

### DEF-MUT-04: Return Type Annotation Mismatch on `_get_full_booking`
- **Defect ID:** `DEF-MUT-04`
- **Source Location:** `backend/routers/tickets.py` (lines 146 & 162, `_get_full_booking`)
- **Exposing Mutant:** `MUT-TICKETS_ROUTER-038` (`return dict(row) if row else None` → `return None`)
- **Description:** `_get_full_booking` is annotated as returning `dict`, yet explicitly returns `None` when no matching booking row exists (`dict(row) if row else None`). Should be annotated `Optional[dict]`.
- **Severity:** Info / Low
- **Status:** Open (Logged)

### DEF-MUT-05: Unreachable Embedded-PAN Branch & Redundant Checks in Frontend Helpers
- **Defect ID:** `DEF-MUT-05`
- **Source Locations:** `frontend/lib/identity-validators.ts` (lines 156–166), `frontend/lib/layouts.ts` (lines 33–34)
- **Exposing Mutants:** StrykerJS `NoCoverage` (13 mutants on `identity-validators.ts:158-166`) and `Survived` (`layouts.ts:33` `if (event === "theatre")` → `if (true)`)
- **Description:**
  1. In `validateGstin`, `GSTIN_REGEX` (`^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]...`) already guarantees the embedded 10-character PAN matches `PAN_REGEX` before `validatePan(embeddedPan)` runs without `businessType`. Consequently, `if (!panCheck.isValid)` (lines 158–166) is unreachable dead code.
  2. In `layoutWarning`, after `layoutFits`, `"movie"`, `layout === "cinema"`, and `"concert"` are handled, the only possible remaining mismatch is `event === "theatre"`, making `if (event === "theatre")` on line 33 always true and `return null` on line 34 unreachable.
- **Severity:** Info / Code Quality
- **Status:** Open (Logged)

### DEF-MUT-06: `RefundProgressTracker` Step 2 ("Refund Initiated") Fails to Highlight `"INITIATED"` Status
- **Defect ID:** `DEF-MUT-06`
- **Source Location:** `frontend/components/RefundProgressTracker.tsx` (lines 57–69 & 94)
- **Exposing Mutants:** StrykerJS `Survived` mutants `#385` (`[]`), `#386–#388` (`""` string replacements on `["PROCESSING", "PROCESSED", "REFUNDED"].includes(normStatus)`)
- **Description:** Step 2 of the refund tracker (`key: "INITIATED", label: "Refund Initiated"`) sets `completed: ["PROCESSING", "PROCESSED", "REFUNDED"].includes(normStatus)`, omitting `"INITIATED"` and `"PENDING"`. Meanwhile line 94 explicitly styles `["INITIATED", "PENDING"]` as active amber states. When a booking's `refund_status` is `"INITIATED"`, the pill reads `INITIATED` while the `"Refund Initiated"` progress step remains gray/incomplete.
- **Expected Behavior:** Include `"INITIATED"` (and handle `"PENDING"` consistently) in Step 2's completed/active state check.
- **Severity:** Medium
- **Status:** Open (Logged)

### DEF-MUT-07: Legacy `verification_admin` Router References Non-Seeded Role Codes and Remains Unmounted
- **Defect ID:** `DEF-MUT-07`
- **Source Locations:** `backend/routers/verification_admin.py` (lines 17–18, 89, 107, 158) & `backend/main.py` (lines 144–167)
- **Exposing Mutants:** `verification_admin_router` survivor on line 107 (`'platform_admin' in roles` → `'platform_admin' not in roles`) and full codebase RBAC audit
- **Description:** `verification_admin.py` restricts endpoints via `require_role("verification_reviewer", "platform_admin")` and `require_role("platform_admin")`, and branches actor roles on `"platform_admin" in roles`. However, SQL migrations (`database/migrations/0003_tickets_receipts_and_birthdate.sql`, `database/schema.sql`) only seed `"customer"`, `"manager"`, and `"admin"` roles. Additionally, `verification_admin.router` is omitted from `app.include_router(...)` in `backend/main.py` (superseded by `organizer_admin_router` and `venue_verification_router`). Any TicketFlow `"admin"` user hitting those dependencies would receive HTTP `403 Forbidden`.
- **Expected Behavior:** Either remove the obsolete unmounted router or align its role guards with `"admin"` (as done in `organizer_admin.py` and `services/document_vault.py`).
- **Severity:** Low / Architecture Cleanup
- **Status:** Open (Logged)

### DEF-MUT-08: Registration Allows Today's Date (`birthdate == date.today()`) as Valid Birthdate
- **Defect ID:** `DEF-MUT-08`
- **Source Location:** `backend/routers/auth.py` (lines 43–44, `register`)
- **Exposing Mutant:** `MUT-AUTH_ROUTER-003` (`req.birthdate > date.today()` → `req.birthdate >= date.today()` survived)
- **Description:** The `/api/auth/register` endpoint only rejects strictly future dates (`req.birthdate > date.today()`), permitting a user to register with `birthdate == date.today()` (age 0 days).
- **Expected Behavior:** Reject `req.birthdate >= date.today()` (or enforce a minimum age policy matching platform Terms & Conditions).
- **Severity:** Info / Low
- **Status:** Open (Logged)

### DEF-MUT-09: `searchFaqs` Ignores `limit = 0` Due to Truthiness Check
- **Defect ID:** `DEF-MUT-09`
- **Source Location:** `frontend/lib/faqs.ts` (line 116, `searchFaqs`)
- **Exposing Mutant:** Survivor audit on `searchFaqs` (`return limit ? scored.slice(0, limit) : scored`)
- **Description:** Checking `limit ? ...` treats `limit = 0` as falsy and returns the full untruncated `scored` FAQ list instead of an empty array `[]`.
- **Expected Behavior:** Check `limit !== undefined ? scored.slice(0, limit) : scored` (when `limit >= 0`).
- **Severity:** Low
- **Status:** Open (Logged)

### DEF-MUT-10: `CancelConfirmationModal` Retains Previous Booking Input & Relies on Browser Timezone Instead of IST
- **Defect ID:** `DEF-MUT-10`
- **Source Location:** `frontend/components/CancelConfirmationModal.tsx` (lines 31–34 & 84–86)
- **Exposing Mutant:** StrykerJS survivors on `CancelConfirmationModal.tsx:83-85` (`toLocaleString("en-IN", ...)`) and `onConfirm(reason, comments)` state audit
- **Description:** `CancelConfirmationModal` initializes `reason` and `comments` once via `useState` without resetting when `bookingId` changes, and formats `eligibility.start_time` with `toLocaleString("en-IN", ...)` without pinning `timeZone: "Asia/Kolkata"` (falling back to the client browser's local timezone outside India).
- **Expected Behavior:** Reset modal form state when `isOpen`/`bookingId` changes and pass `timeZone: "Asia/Kolkata"` to match backend IST ticket/email formatting.
- **Severity:** Low
- **Status:** Open (Logged)
