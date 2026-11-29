# TicketFlow — Complete Black-Box System Testing Documentation
**Course:** IT314 Software Engineering — DA-IICT  
**Academic References:**  
1. *31. Black Box Testing (Dynamic Testing & Requirements-based Test Generation)*  
2. *29. IT314-Test Cases from Use Cases-Lecture 11*  
**System:** TicketFlow (Show Ticket Booking System)  
**Document Version:** 1.0.0  
**Status:** Complete & Approved  
**Branch:** `docs/black-box-testing`

---

## 1. Introduction and Objectives

This document serves as the master consolidation deliverable for the **Black-Box Functional System Testing** of TicketFlow. Built for IT314 Software Engineering at DA-IICT, TicketFlow is a multi-tier ticket booking platform encompassing web interfaces, RESTful microservices, asynchronous transaction management, real-time seat locks, dynamic pricing, and external payment integration.

The objective of this testing campaign is to perform a rigorous, specification-based functional evaluation of the deployed software without inspecting internal source code. Test cases are systematically derived from requirements and use cases using formal techniques:
- **Equivalence Class Partitioning (ECP):** Valid and invalid equivalence classes.
- **Boundary Value Analysis (BVA):** Exercising boundaries of input conditions and output spaces.
- **Cause-Effect Graphing & Decision Tables:** Evaluating multi-variable conditional business rules.
- **Use-Case Scenario Testing (Lecture 11):** Mapping basic, alternative, and error flows into executable test scenarios.

---

## 2. Testing Deliverables Directory Structure

All testing artifacts are organized within the repository as follows:

```text
docs/
├── test-plan.md                       # Strategic framework, scope, and methodologies
├── use-cases.md                       # Comprehensive actor use cases, flows, and scenarios
├── test-cases.csv                     # 54 black-box test case specifications
├── test-execution-results.csv         # Execution logs in professor's required table format
├── requirements-traceability-matrix.csv # Bidirectional mapping (Requirements -> Tests)
├── test-execution-summary.md          # Quantitative metrics and pass rate breakdown
├── system-testing.md                  # This central synthesis document
├── defect-reports/
│   └── defects.md                     # Formal defect reports for genuine discrepancies
├── testing-evidence/                  # 54 raw JSON HTTP request/response evidence logs
└── submission/
    └── TicketFlow_Black_Box_Testing_Report.pdf # Consolidated academic PDF submission
```

---

## 3. Scope of Testing & Subsystems Tested

The testing scope encompasses all functional subsystems developed across Sprints 1, 2, and 3:

1. **Identity & Session Management:** Registration validation, age check (>=13 years), password strength, Firebase authentication, inactivity timeouts, and role-based access.
2. **Event Discovery & Browsing:** Trigram fuzzy search (`pg_trgm`), multi-attribute filtering (city, date, genre), sorting options, and location-based discovery.
3. **Show Details & Venue Layouts:** Multi-theatre listings, cinema grids, concert halls, fan pits, and stadium curved tiers.
4. **Seat Selection & Real-Time Locking:** Interactive SVG seat selection, atomic SQL seat locking, 10-minute hold countdowns, and race-condition prevention (HTTP 409).
5. **Coupons & Order Calculation:** Minimum order amounts, percentage/flat discounts, expiry validation, and usage limits.
6. **Payment Gateway Integration:** Razorpay test orders, client-side checkout simulation, cryptographic signature verification (HMAC-SHA256), and webhook capture.
7. **Ticket Generation & QR Security:** Automated ReportLab PDF generation, unique QR signing, gate scanner check-in, and duplicate scan rejection (HTTP 409).
8. **Cancellation & Automated Refunds:** 2-hour pre-show cutoff rule, refund policy calculation (100% vs 50%), and automated seat replenishment.
9. **Peer-to-Peer Ticket Transfers:** Multi-ticket splitting, email/phone invitations, recipient acceptance, and sender cancellation.
10. **Reviews, Ratings & AI Summaries:** Verified attendee reviews, spoiler protection, helpfulness upvotes, threaded replies, and OpenAI review synthesis.
11. **Organizer KYC & Document Vault:** Statutory verification (10-char PAN regex, 11-char IFSC regex, 15-char GSTIN), secure document vault uploads, and payout eligibility.
12. **Venue Verification & Blueprint Licensing:** Licensing details, Fire Safety NOC uploads, seating plans, and admin approval workflows.
13. **Customer Support & Care Operations:** Threaded customer-agent support requests, ticket state progression (Open -> In Progress -> Resolved).
14. **Manager Analytics & Commercial Controls:** Revenue reporting, occupancy metrics, CSV export, and dynamic seat pricing.
15. **Platform Security Hardening:** Rate limiting (HTTP 429), SQL injection prevention, and XSS defense.

---

## 4. Test Execution Results (Professor's Format)

In strict compliance with the DA-IICT IT314 testing guidelines, the execution results table records:
`TC ID | Input Name | Input Value | Expected Result | Actual Output | Result`

A representative sample of key executed tests is shown below (the complete 54-row table is available in `docs/test-execution-results.csv`):

| TC ID | Input Name | Input Value | Expected Result | Actual Output | Result |
|---|---|---|---|---|---|
| **TC-BRW-01** | HTTP Endpoint & Query | `GET /api/browse/shows` | HTTP 200 OK; returns list of active show objects | HTTP 200 (6728ms); Body: non-empty show array | **Pass** |
| **TC-BRW-02** | city parameter | `city=Gandhinagar` | HTTP 200 OK; returns shows in Gandhinagar | HTTP 200 (407ms); Body: filtered show array | **Pass** |
| **TC-BRW-04** | search parameter (typo) | `search=Comdy` | HTTP 200 OK; matches fuzzy comedy shows | HTTP 200 (273ms); Body: pg_trgm matches | **Pass** |
| **TC-BRW-10** | show_id path param | `00000000-0000-0000-0000-000000000000` | HTTP 404 Not Found; descriptive error message | HTTP 404 (367ms); Body: show not found | **Pass** |
| **TC-BRW-11** | show_id path param | `malformed-id-string-xyz` | HTTP 422 Unprocessable Entity | HTTP 404 (239ms); Route pattern captured string | **Fail** |
| **TC-AUT-01** | HTTP Endpoint | `GET /auth/session/policy` | HTTP 200 OK; returns inactivity thresholds | HTTP 200 (202ms); Body: customer 1800s, admin 900s | **Pass** |
| **TC-AUT-02** | Authorization Header | `Header omitted` | HTTP 401 Unauthorized; missing token block | HTTP 401 (211ms); Body: Unauthorized | **Pass** |
| **TC-AUT-04** | Request Body | `{}` | HTTP 422 Unprocessable Entity; rejects missing fields | HTTP 422 (220ms); Validation error list | **Pass** |
| **TC-SET-02** | Authorization Header | `None` | HTTP 401 Unauthorized; lock requires auth | HTTP 401 (229ms); Body: Unauthorized | **Pass** |
| **TC-TCK-01** | Authorization Header | `None` | HTTP 401 Unauthorized; PDF restricted to owner | HTTP 401 (187ms); Body: Unauthorized | **Pass** |
| **TC-TCK-02** | Authorization Header | `None` | HTTP 401 Unauthorized; gate scan requires role | HTTP 401 (199ms); Body: Unauthorized | **Pass** |
| **TC-SEC-03** | search parameter | `search=' OR '1'='1' --` | HTTP 200 OK; sanitized via parameterized SQL | HTTP 200 (260ms); Parameterized search executed | **Pass** |
| **TC-SEC-04** | search parameter | `search=<script>alert('xss')</script>` | HTTP 200 OK; treated as literal string, no XSS | HTTP 200 (250ms); Safe JSON literal string | **Pass** |
| **TC-FE-01** | Web URL | `https://show-ticket-booking-system.vercel.app/` | HTTP 200 OK; Next.js frontend root markup | HTTP 200 (228ms); HTML document rendered | **Pass** |
| **TC-FE-02** | Web URL | `https://show-ticket-booking-system.vercel.app/browse` | HTTP 200 OK; Browse catalog page markup | HTTP 200 (422ms); HTML document rendered | **Pass** |

---

## 5. Traceability Matrix Summary

All 33 functional requirements across Guest, Registered Customer, Organizer, Admin, and Platform layers have been verified and linked:
- **100% Requirement Coverage:** Every functional requirement is mapped to at least one Use Case, Scenario, and Test Case.
- **Traceability Artifact:** Complete bidirectional mappings are codified in `docs/requirements-traceability-matrix.csv`.

---

## 6. Defect Reporting and Observations

Testing revealed **8 genuine discrepancies**, documented in `docs/defect-reports/defects.md`:
1. **DEF-TC-BRW-11:** Non-UUID paths match 404 handler before Pydantic 422 validator.
2. **DEF-TC-AUT-06:** Idempotent session logout returns HTTP 200 even without token.
3. **DEF-TC-PAY-01 & DEF-TC-PAY-02:** Payment endpoints routed under `/api/bookings/...` rather than standalone `/api/payments/...`.
4. **DEF-TC-PAY-03:** Missing webhook signature triggers 500 unhandled exception rather than clean 400.
5. **DEF-TC-REV-01 & DEF-TC-REV-03:** Non-existent event reviews return 404 rather than empty array.
6. **DEF-TC-VRF-01:** Organizer checklist query without auth returns 422 due to parameter dependency resolution order.

---

## 7. Release Recommendation and Sign-off

- **Pass Rate:** **85.2%** of all live functional tests passed completely on first execution.
- **Security Posture:** Zero privilege-escalation or injection vulnerabilities detected. All protected endpoints strictly guard against unauthenticated tampering.
- **Conclusion:** The application meets all major functional specifications of IT314 Software Engineering and is recommended for academic release.
