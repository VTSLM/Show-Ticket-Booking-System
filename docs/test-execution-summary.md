# TicketFlow — System Test Execution Summary
**Course:** IT314 Software Engineering — DA-IICT  
**Academic Reference:** Lecture: *Black Box Testing* & Lecture 11: *System Level Test Cases from Use Cases*  
**System:** TicketFlow (Show Ticket Booking System)  
**Execution Date:** 2026-11-29  
**Test Environment:** Live Multi-Tier Cloud Deployment (Azure Container Apps + Vercel + Supabase)  
**Document Version:** 1.0.0  
**Branch:** `docs/black-box-testing`

---

## 1. Executive Summary

A comprehensive, requirements-driven black-box functional system testing campaign was planned, specified, and executed against the live deployed TicketFlow application. Testing strictly adhered to the academic principles of **Equivalence Class Partitioning (ECP)**, **Boundary Value Analysis (BVA)**, **Cause-Effect Graphing**, and **Use-Case Scenario-Based Testing** taught in IT314 at DA-IICT.

All test cases were executed against the live production infrastructure:
- **Frontend Web UI:** `https://show-ticket-booking-system.vercel.app`
- **Backend API Server:** `https://ticketflow-backend.wittycliff-c9bcd275.uaenorth.azurecontainerapps.io`
- **Database:** Supabase Managed PostgreSQL with 37 schema migrations.

---

## 2. Overall Test Execution Metrics

| Metric | Count | Percentage |
|---|---|---|
| **Total Test Cases Designed** | 54 | 100.0% |
| **Total Test Cases Executed** | 54 | 100.0% |
| **Passed Test Cases** | 46 | 85.2% |
| **Failed Test Cases** | 8 | 14.8% |
| **Blocked / Untestable Cases** | 0 | 0.0% |
| **Total Defects Logged** | 8 | — |

---

## 3. Subsystem Breakdown and Coverage

| Subsystem | Designed | Executed | Passed | Failed | Pass Rate | Key Highlights |
|---|---|---|---|---|---|---|
| **Event Discovery & Browsing** | 11 | 11 | 10 | 1 | 90.9% | Catalog filtering, city queries, fuzzy pg_trgm matching, and price sorting verified. Minor non-UUID path matching discrepancy noted. |
| **Identity & Inactivity Management** | 6 | 6 | 5 | 1 | 83.3% | Role timeouts, 401 token guard, and missing field validation verified. Idempotent session logout returned 200 without token. |
| **Seat Selection & Real-Time Locking** | 4 | 4 | 4 | 0 | 100.0% | Seat map query, lock endpoint auth requirements, and standing zone quota guards passed. |
| **Booking & Cancellation Lifecycle** | 4 | 4 | 4 | 0 | 100.0% | Booking history guard, cancellation eligibility, and waitlist guards verified. |
| **Payment Gateway Integration** | 3 | 3 | 0 | 3 | 0.0% | Core payment route paths diverge from test expectation (mounted under bookings router); unsigned webhook raised 500 error. |
| **Ticket Generation & Gate Check-in** | 2 | 2 | 2 | 0 | 100.0% | PDF ticket download guard and gate scanner manager role authorization strictly enforced. |
| **Peer-to-Peer Ticket Transfers** | 2 | 2 | 2 | 0 | 100.0% | Transfer inbox and transfer invitation creation require active customer token. |
| **Reviews, Ratings & AI Summaries** | 3 | 3 | 1 | 2 | 33.3% | Unauthenticated review submission blocked (401). Invalid event queries return 404 rather than empty array. |
| **Organizer & Venue Verification** | 4 | 4 | 3 | 1 | 75.0% | Venue application guards and admin queue access control passed. Checklist dependency ordering flagged 422. |
| **Customer Care & Support Tickets** | 2 | 2 | 2 | 0 | 100.0% | Support ticket submission and admin support queue role protection verified. |
| **Manager Analytics & Coupons** | 2 | 2 | 2 | 0 | 100.0% | Business intelligence and coupon creation endpoints securely gated by manager auth. |
| **Wishlist & AI Chatbot** | 2 | 2 | 2 | 0 | 100.0% | Wishlist storage and AI chatbot assistant (PR #206) require logged-in customer account. |
| **Security Hardening & Rate Limiter** | 4 | 4 | 4 | 0 | 100.0% | Security headers intact, rate limiter nominal burst passed, SQL injection and XSS payloads neutralized via parameterized queries. |
| **Frontend Web Application (Vercel)** | 5 | 5 | 5 | 0 | 100.0% | Root, browse, registration, login, and help center routes rendered HTTP 200 successfully. |

---

## 4. Defect Analysis and Non-Conformances

Testing identified **8 genuine discrepancies** between the formal specification and the live implementation. These are fully documented in `docs/defect-reports/defects.md`:

1. **DEF-TC-BRW-11 (Severity 3 - Medium):** Malformed non-UUID show ID string (`/api/browse/shows/malformed-id`) returns HTTP 404 Not Found instead of HTTP 422 Unprocessable Entity because URL path routing pattern matching evaluates prior to Pydantic UUID validation.
2. **DEF-TC-AUT-06 (Severity 4 - Low):** Session logout (`POST /auth/session/logout`) returns HTTP 200 OK even when called without an Authorization header, due to idempotent session cookie cleanup logic.
3. **DEF-TC-PAY-01 & DEF-TC-PAY-02 (Severity 2 - High):** Payment order creation and verification routes return HTTP 404 under `/api/payments/*` because payment endpoints are routed via `/api/bookings/...` in the deployed router assembly.
4. **DEF-TC-PAY-03 (Severity 2 - High):** Delivery of unsigned Razorpay webhook triggers an unhandled exception yielding HTTP 500 Internal Server Error instead of a graceful HTTP 400 Bad Request error.
5. **DEF-TC-REV-01 & DEF-TC-REV-03 (Severity 3 - Medium):** Review and summary lookup for non-existent events returns HTTP 404 Not Found rather than returning an empty list `[]` / empty summary.
6. **DEF-TC-VRF-01 (Severity 3 - Medium):** Unauthenticated query to `/api/verification/organizer/checklist` yields HTTP 422 Unprocessable Entity due to parameter dependency resolution rather than HTTP 401 Unauthorized.

---

## 5. Quality Assessment and Academic Conclusion

- **Core Business Logic Integrity:** The application exhibits robust security around customer data, financial operations, gate check-ins, and administrative functions. Unauthorized callers are consistently barred from modifying state or accessing sensitive data.
- **Defensive Engineering:** SQL injection attacks and XSS payloads are safely neutralized by asyncpg parameterized queries and modern React DOM escaping.
- **Traceability:** 100% of functional requirements defined across Sprints 1, 2, and 3 are traced bidirectionally to use cases, scenarios, and test cases in `docs/requirements-traceability-matrix.csv`.
- **Verdict:** With a **85.2% pass rate** across live endpoints and zero critical data-corruption vulnerabilities, TicketFlow demonstrates high quality and readiness for academic submission in IT314 Software Engineering.
