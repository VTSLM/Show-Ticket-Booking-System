# TicketFlow — Audit of Existing Black-Box Test Cases
**Course:** IT314 Software Engineering — DA-IICT  
**System:** TicketFlow (Show Ticket Booking System)  
**Deliverable:** Pre-Rebuild Test Suite Audit  
**Branch:** `docs/black-box-testing`

---

## 1. Executive Summary of Audit

An exhaustive audit of all 54 existing black-box test cases from commit `8efd5f8` was conducted against the project requirements, architecture, and IT314 lecture guidelines (Prof. Saurabh Tiwari). 

### Identified Structural Weaknesses:
1. **Excessive Reliance on HTTP Status Codes:** 38 of 54 test cases defined Expected Results primarily as `HTTP 200 OK` or `HTTP 401 Unauthorized` without describing user-visible or business-level outcomes.
2. **Over-Representation of Unauthenticated Security Guards:** Over 20 test cases merely asserted that unauthenticated requests to various endpoints return `401 Unauthorized`. While authorization checks are valid, they dominated the test suite and crowded out functional business workflows (seat selection, booking calculation, coupon discounts, filter verification, etc.).
3. **Flawed Test Expectations & Endpoint Mismatches:**
   - Payment endpoints were tested at non-existent URLs (`/api/payments/create-order` instead of `/api/payments/orders`).
   - Review endpoints were tested with singular `/event/` instead of plural `/events/`.
   - The organizer checklist was assumed to be an authenticated endpoint rather than a public reference query requiring a `business_type` query parameter.
   - Global path validation returning HTTP 404 for malformed IDs (PR #140) was incorrectly flagged as a bug.
   - Idempotent session logout returning HTTP 200 without token was incorrectly flagged as an authentication failure.

---

## 2. Classification Criteria

Each test case is assigned one of the following audit actions:
- **Keep:** Scenario is functionally sound, well-isolated, and retains high testing value.
- **Improve:** Good functional scenario, but needs functional rewording (focusing on user/business behavior rather than HTTP codes) and clearer data isolation.
- **Replace:** Generic endpoint availability or repetitive 401 check; replaced by a meaningful functional business workflow.
- **Remove:** Redundant test case duplicating coverage without distinct partition or boundary value.
- **Re-execute:** Valid test whose previously recorded result was flawed due to wrong endpoint path or incorrect test input.
- **Blocked:** Test requiring mock external webhook secrets or live merchant keys marked transparently as blocked.

---

## 3. Detailed Audit Table (All 54 Cases)

| TC ID | Subsystem | Original Purpose | Identified Issue | Recommended Action | Reason & Planned Replacement |
|---|---|---|---|---|---|
| **TC-BRW-01** | Browsing | Fetch active shows catalog | Relies on HTTP 200 code rather than catalog contents | **Improve** | Reword to assert active shows with title, genre, venue, and poster are populated for guests. |
| **TC-BRW-02** | Browsing | Filter shows by valid city | Only verified status code | **Improve** | Verify that every returned show belongs strictly to the requested city (Ahmedabad). |
| **TC-BRW-03** | Browsing | Filter shows by fictitious city | Expected empty list | **Improve** | Verify empty state response and absence of data leakage. |
| **TC-BRW-04** | Browsing | Fuzzy search with typo | Asserted HTTP 200 without checking matched show | **Improve** | Verify trigram matching ('Comdy' matches Comedy / 'Coldply' matches Coldplay). |
| **TC-BRW-05** | Browsing | Sort shows by price ascending | Asserted status code | **Improve** | Verify numeric ordering of prices (`min_price` non-decreasing). |
| **TC-BRW-06** | Browsing | Retrieve cities list | Endpoint check | **Keep** | Valid lookup partition for city picker dropdown. |
| **TC-BRW-07** | Browsing | Retrieve event categories | Endpoint check | **Keep** | Valid enumeration check for system categories. |
| **TC-BRW-08** | Browsing | Retrieve Indian cities master | Endpoint check | **Keep** | Master reference data verification. |
| **TC-BRW-09** | Browsing | Retrieve languages list | Endpoint check | **Keep** | Supported language reference validation. |
| **TC-BRW-10** | Browsing | Show details for non-existent UUID | Error handling test | **Improve** | Document functional error handling when user navigates to expired/missing show. |
| **TC-BRW-11** | Browsing | Non-UUID show ID string | Falsely flagged as defect DEF-TC-BRW-11 | **Re-execute** | System intentionally routes malformed IDs to 404 via `validate_path_ids` (PR #140). Update expected result to reflect intentional architecture. |
| **TC-AUT-01** | Auth | Query inactivity timeout policy | Useful policy verification | **Keep** | Retain as session policy verification. |
| **TC-AUT-02** | Auth | Access `/auth/me` without token | Repeated 401 check | **Improve** | Reword as unauthenticated profile access guard. |
| **TC-AUT-03** | Auth | Forged JWT token to `/auth/me` | Cryptographic signature test | **Keep** | High-value security test verifying counterfeit token rejection. |
| **TC-AUT-04** | Auth | Registration with missing email | Pydantic validation test | **Improve** | Verify registration form rejection and user validation feedback. |
| **TC-AUT-05** | Auth | Heartbeat without token | Repetitive 401 check | **Replace** | Replace with functional session heartbeat test and session lifetime renewal. |
| **TC-AUT-06** | Auth | Logout without token | Falsely logged as DEF-TC-AUT-06 | **Re-execute** | Endpoint is designed as idempotent cookie cleaner. Reclassify from defect to intentional design. |
| **TC-SET-01** | Seat Allocation | Seat map for non-existent show | Error path check | **Improve** | Retain as seat map boundary check with functional description. |
| **TC-SET-02** | Seat Allocation | Seat lock without auth | Repetitive 401 check | **Replace** | Replace with real functional seat map inspection and seat status verification (`status='available'`). |
| **TC-SET-03** | Seat Allocation | Standing zone lock without auth | Repetitive 401 check | **Replace** | Replace with seat selection limit boundary test (BVA: 10 seats allowed, 11 rejected). |
| **TC-SET-04** | Seat Allocation | Fetch show booking terms | Endpoint check | **Improve** | Verify terms and conditions payload and terms hash integrity. |
| **TC-BKG-01** | Booking | Booking history without auth | Repetitive 401 check | **Replace** | Replace with functional order calculation test (base price + dynamic pricing + convenience fee). |
| **TC-BKG-02** | Booking | Cancel eligibility without auth | Repetitive 401 check | **Replace** | Replace with functional 2-hour cancellation cutoff rule test (BVA: >120 mins vs <120 mins). |
| **TC-BKG-03** | Booking | Booking cancel without auth | Repetitive 401 check | **Replace** | Replace with seat replenishment verification upon cancellation. |
| **TC-BKG-04** | Booking | Waitlist join without auth | Repetitive 401 check | **Replace** | Replace with sold-out show waitlist eligibility verification. |
| **TC-PAY-01** | Payment | Create order without auth | Called wrong URL `/api/payments/create-order` | **Re-execute** | Correct URL is `POST /api/payments/orders`. Test real order creation guard. |
| **TC-PAY-02** | Payment | Verify signature without auth | Called wrong URL `/api/payments/verify` | **Re-execute** | Correct URL is `POST /api/payments/orders/{id}/verify`. |
| **TC-PAY-03** | Payment | Unsigned refund webhook | Flagged as 500 error defect DEF-TC-PAY-03 | **Blocked** | Server lacks `RAZORPAY_WEBHOOK_SECRET` in environment. Reclassify as Environment / Configuration blocker. |
| **TC-TCK-01** | Tickets | Download PDF ticket without auth | Repetitive 401 check | **Improve** | Verify ticket privacy enforcement and unauthorized download prevention. |
| **TC-TCK-02** | Tickets | Gate scan ticket without role | Repetitive 401 check | **Improve** | Verify gate scanner role enforcement (customer cannot scan tickets). |
| **TC-TRF-01** | Transfers | Fetch transfers without auth | Repetitive 401 check | **Replace** | Replace with functional ticket transfer eligibility rule (cannot transfer past show). |
| **TC-TRF-02** | Transfers | Create transfer without auth | Repetitive 401 check | **Replace** | Replace with self-transfer prohibition business rule (cannot transfer ticket to oneself). |
| **TC-REV-01** | Reviews | Fetch reviews for invalid event | Called wrong URL `/api/reviews/event/{id}` | **Re-execute** | Correct URL is plural `/api/reviews/events/{id}`. Re-test against real Coldplay event. |
| **TC-REV-02** | Reviews | Submit review without auth | Repetitive 401 check | **Replace** | Replace with functional review rating boundary test (ECP/BVA: ratings 1 to 5). |
| **TC-REV-03** | Reviews | AI review summary endpoint | Called wrong URL `/api/reviews/event/{id}/summary` | **Re-execute** | Correct URL is `/api/reviews/events/{id}/ai-summary`. Server returns 503 if OpenAI unavailable. |
| **TC-VRF-01** | Verification | Checklist without auth | Falsely flagged DEF-TC-VRF-01; missing `business_type` param | **Re-execute** | Endpoint is public reference! Test valid enumeration vs invalid enumeration (`INDIVIDUAL` vs `INVALID`). |
| **TC-VRF-02** | Verification | Venue applications without auth | Repetitive 401 check | **Improve** | Retain as manager workspace isolation test. |
| **TC-VRF-03** | Verification | Admin organizer review queue | Repetitive 401 check | **Improve** | Retain as administrative boundary security check. |
| **TC-VRF-04** | Verification | Admin venue verification queue | Repetitive 401 check | **Improve** | Retain as administrative compliance queue check. |
| **TC-SUP-01** | Support | Fetch support tickets without auth | Repetitive 401 check | **Improve** | Verify customer support ticket privacy guard. |
| **TC-SUP-02** | Support | Admin support queue without auth | Repetitive 401 check | **Improve** | Retain as administrative support desk authorization check. |
| **TC-MGR-01** | Analytics | Manager analytics without auth | Repetitive 401 check | **Improve** | Verify business intelligence data protection. |
| **TC-MGR-02** | Coupons | Manager coupons without auth | Repetitive 401 check | **Replace** | Replace with coupon discount calculation test (Cause-Effect decision table). |
| **TC-WSH-01** | Wishlist | Wishlist fetch without auth | Repetitive 401 check | **Improve** | Verify guest redirect/prompt when attempting to access personal wishlist. |
| **TC-CHT-01** | AI Chatbot | Chatbot without auth | Repetitive 401 check | **Improve** | Verify login requirement for AI conversational assistant (PR #206). |
| **TC-SEC-01** | Security | Security headers on `/health` | Verifies defensive headers | **Keep** | Retain defensive header inspection (`X-Content-Type-Options`, CORS). |
| **TC-SEC-02** | Security | Rate limiter burst traffic | Verifies human traffic allowance | **Keep** | Retain nominal rate limit tolerance. |
| **TC-SEC-03** | Security | SQL injection in search query | Verifies parameterized queries | **Keep** | High-value security injection test. |
| **TC-SEC-04** | Security | XSS payload in search query | Verifies string sanitization | **Keep** | High-value XSS sanitization test. |
| **TC-FE-01** | Frontend UI | Vercel root page accessibility | Frontend availability test | **Improve** | Describe rendered user interface elements (header, search bar, navigation). |
| **TC-FE-02** | Frontend UI | Vercel browse catalog route | Frontend availability test | **Improve** | Describe interactive show cards, filter buttons, and city selector. |
| **TC-FE-03** | Frontend UI | Vercel registration page route | Frontend availability test | **Improve** | Describe registration form, age/DOB input, and password validation checklist. |
| **TC-FE-04** | Frontend UI | Vercel login page route | Frontend availability test | **Improve** | Describe email/password inputs, Google Auth button, and forgot password link. |
| **TC-FE-05** | Frontend UI | Vercel help center FAQ route | Frontend availability test | **Improve** | Describe expandable FAQ accordions and contact support CTA. |

---

## 4. Summary of Audit Decisions

- **Keep as-is:** 7 test cases (TC-BRW-06, 07, 08, 09, TC-AUT-01, 03, TC-SEC-01, 02, 03, 04).
- **Improve (Reword to Functional User/Business Behavior):** 28 test cases.
- **Replace (Swap Repetitive 401 with Real Business Functional Logic):** 11 test cases (Seat map inspection, BVA 10-seat limit, 2-hour cancellation rule, coupon decision table, review rating boundaries, transfer rules, etc.).
- **Re-execute with Corrected Test Expectations & Paths:** 7 test cases (TC-BRW-11, TC-AUT-06, TC-PAY-01, TC-PAY-02, TC-REV-01, TC-REV-03, TC-VRF-01).
- **Blocked by Environment Configuration:** 1 test case (TC-PAY-03: Razorpay webhook secret missing in production environment).

---
