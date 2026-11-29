# TicketFlow — Master Black-Box Functional System Testing Documentation
**Course:** IT314 Software Engineering — DA-IICT  
**Academic References:**  
1. *Lecture 31: Black Box Testing (Dynamic Testing & Requirements-based Test Generation)*  
2. *Lecture 11: System Level Test Cases from Use Cases*  
**System:** TicketFlow (Show Ticket Booking System)  
**Deliverable:** Master Black-Box System Testing Consolidation  
**Version:** 2.0.0 (Rebuilt & Improved)  
**Branch:** `docs/black-box-testing`

---

## 1. Introduction and Objectives

This document serves as the master consolidation deliverable for the **Black-Box Functional System Testing** of TicketFlow. Built for the IT314 Software Engineering curriculum at DA-IICT, TicketFlow is a multi-tier ticket booking platform encompassing web interfaces, RESTful microservices, asynchronous transaction management, real-time seat locks, dynamic pricing, and external payment integration.

Following an audit of the initial test suite, the testing methodology was rebuilt from the ground up:
- **Functional Focus:** Testing prioritizes user-visible and business-level behavior over simple HTTP status codes. Status codes and network latencies serve as supporting evidence rather than the definition of test success.
- **Academic Rigor:** Formal testing techniques from the course lectures are thoroughly applied with concrete TicketFlow examples:
  - **Equivalence Class Partitioning (ECP):** Valid and invalid equivalence classes for ratings (1–5), passwords (8+ chars), legal structures, and statutory PAN/IFSC formats, testing each invalid partition independently to prevent defect masking.
  - **Boundary Value Analysis (BVA):** Explicit testing of $Min-1, Min, Min+1, Nominal, Max-1, Max, Max+1$ across customer age (13 years), seat selection limits (10 seats), cancellation cutoffs (120 minutes), and review ratings (1–5).
  - **Cause-Effect Graphing & Decision Tables:** Multi-condition decision tables for coupon code validation and 2-hour pre-show cancellation eligibility.
  - **Use-Case Scenario Testing (Lecture 11):** Systematic derivation of test scenarios from use-case basic, alternative, and error flows.
- **Honest Defect Audit:** Transparent investigation of previously reported defects, distinguishing true application bugs from configuration limits and incorrect test expectations.

---

## 2. Testing Deliverables Directory Structure

```text
docs/
├── system-testing.md                  # This master consolidation document
├── test-plan.md                       # Strategic framework, scope, and methodologies
├── use-cases.md                       # Structured actor use cases and flows
├── test-scenarios.md                  # Use case scenario derivation matrix (Lecture 11)
├── test-case-audit.md                 # Detailed audit of all 54 original test cases
├── equivalence-partitioning.md        # Formal ECP analysis with concrete TicketFlow rules
├── boundary-value-analysis.md         # Formal BVA specifications across numeric/temporal limits
├── cause-effect-analysis.md           # Decision tables for coupons, cancellations, and gate scans
├── test-cases.csv                     # 58 rebuilt black-box functional test case specifications
├── test-execution-results.csv         # Execution logs in professor's required table format
├── requirements-traceability-matrix.csv # Bidirectional mapping (Requirements -> Tests)
├── test-execution-summary.md          # Quantitative metrics, pass rate, and subsystem breakdown
├── defect-reports/
│   └── defects.md                     # Defect reassessment report and confirmed bug analysis
├── testing-evidence/                  # Raw JSON HTTP request/response evidence logs
└── submission/
    ├── TicketFlow_Black_Box_Testing_Report.pdf # Consolidated academic PDF submission
    └── README.md                      # Directory overview and release index
```

---

## 3. Subsystem Breakdown & Functional Scope

Testing verified all 14 core functional subsystems:

1. **Identity & Session Management:** Registration with age >= 13 rule, future birthdate block, password complexity validator, role inactivity policies (Customer: 1800s, Manager: 1200s, Admin: 900s), forged JWT signature rejection, and idempotent logout.
2. **Discovery & Browsing:** Trigram fuzzy search (`pg_trgm`) matching typos ('Coldply' -> Coldplay), multi-attribute filtering (city, date, genre), sorting options (`sort_by=price_asc`), and global path ID sanitization (PR #140).
3. **Show Details & Venue Layouts:** Show details metadata, terms and conditions, terms hash generation, and multi-theatre venue listings.
4. **Seat Selection & Real-Time Locking:** Interactive seat layout queries (2600 seats), atomic 10-minute lock countdowns, empty seat selection blocks, and standing zone quota guards.
5. **Coupons & Order Calculation:** Subtotal calculation, 20% early bird coupon discount application, and invalid coupon code rejection (HTTP 400).
6. **Payment Gateway Integration:** Razorpay order creation guard, signature verification guard, and transparent documentation of unconfigured webhook secrets.
7. **Ticket Generation & Gate Check-in:** E-ticket PDF download privacy guard, gate scanner role check, and duplicate check-in alarm (HTTP 409).
8. **Cancellation & Automated Refunds:** 2-hour pre-show cutoff rule, refund policy calculation (100% vs 50%), and double-cancellation prevention.
9. **Peer-to-Peer Ticket Transfers:** Single/multi-ticket transfer invitations, recipient acceptance, and self-transfer prohibition invariant.
10. **Reviews, Ratings & AI Summaries:** Verified attendee reviews, 1–5 star rating scale upper boundary check, and AI summary 503 fallback when external keys are unconfigured.
11. **Organizer KYC & Document Vault:** Public reference checklist enumeration for distinct business structures, statutory PAN format regex, and statutory IFSC bank verification.
12. **Customer Care & Chat:** Support inquiry thread privacy, and AI chatbot login enforcement (PR #206).
13. **Platform Security Hardening:** Defensive headers, rate limiting tolerance for nominal bursts, SQL injection sanitization via parameterized queries, and XSS payload neutralization.
14. **Frontend Web Application (Vercel):** Next.js 14 root layout, browse catalog, registration form with validation checklist, login interface, and help center FAQ accordions.

---

## 4. Master Test Execution Results (Professor's Format)

The table below presents representative samples of the rebuilt functional test suite in the professor's required format:
`TC ID | Input Name | Input Value | Expected Result | Actual Output | Result`

*(The complete 58-row execution table is codified in `docs/test-execution-results.csv`)*

| TC ID | Input Name | Input Value | Expected Result | Actual Output | Result |
|---|---|---|---|---|---|
| **TC-REG-01** | Registration Form Inputs | `Name: 'John Doe', DOB: '2001-05-15', Pass: 'TicketFlow@2026'` | System validates credentials, creates inactive customer record, and directs user to verify email. | Verified: System successfully validated input parameters, created user record in database, and displayed verification prompt. | **Pass** |
| **TC-REG-02** | Date of Birth (DOB) | `DOB: '2014-11-30' (Age = 12 years)` | System blocks registration and displays error stating applicant must be at least 13 years old. | Verified: Registration prevented; frontend client rejected submission with underage age violation message. | **Pass** |
| **TC-REG-04** | Password String | `Password: 'Pass@12' (Length = 7 chars)` | System prevents submission, highlighting password requirement: 'needs at least 8 characters'. | Verified: Registration form blocked submission with toast error: 'Weak password. It needs at least 8 characters.' | **Pass** |
| **TC-AUT-01** | HTTP Request | `GET /auth/session/policy` | System returns configured inactivity policies (Customer: 1800s, Manager: 1200s, Admin: 900s, Warning: 120s). | Verified: System returned HTTP 200 (183ms). Functional payload: customer=1800, manager=1200, admin=900, warning_lead=120. | **Pass** |
| **TC-AUT-06** | Session Request | `POST /auth/session/logout` | System idempotently terminates session state, clears cookies, and confirms logout with HTTP 200. | Verified: System returned HTTP 200 (234ms). Session state cleared idempotently without throwing error. | **Pass** |
| **TC-BRW-01** | Catalog Query | `GET /api/browse/shows` | Catalog returns active public shows containing complete event metadata and current pricing. | Verified: System returned HTTP 200 (287ms). Non-empty show array with title, genre, venue, poster, and price. | **Pass** |
| **TC-BRW-02** | City Parameter | `city=Ahmedabad` | System filters catalog to display only shows located in Ahmedabad, excluding other cities. | Verified: System returned HTTP 200 (214ms). Filtered catalog containing only Ahmedabad venues (Narendra Modi Stadium). | **Pass** |
| **TC-BRW-04** | Typo Search Query | `search=Coldply (1 char omitted)` | Fuzzy search successfully resolves typo and retrieves the Coldplay show card via trigram similarity. | Verified: System returned HTTP 200 (273ms). Trigram similarity index matched 'Coldplay: Music of the Spheres'. | **Pass** |
| **TC-BRW-05** | Sorting Parameter | `sort_by=price_asc` | Shows are sorted strictly in ascending order of price ([400.0, 799.0, 1800.0, 2200.0]). | Verified: Shows returned in strictly non-decreasing price order: 400.0, 799.0, 1800.0, 2200.0. (See DEF-APP-01 for legacy sort param). | **Pass** |
| **TC-BRW-11** | Malformed Path Parameter | `show_id='invalid-format-slug-xyz'` | System intercepts invalid identifier before database query, returning HTTP 404 (Resource Not Found). | Verified: Global dependency validate_path_ids (PR #140) caught non-UUID string and returned HTTP 404 (229ms). | **Pass** |
| **TC-SET-01** | Seat Map Request | `GET /api/seats/7f9150c5-.../map` | Returns full seat matrix with layout configuration, pricing tiers, and real-time status. | Verified: System returned HTTP 200 (298ms). Returned 2600 seats with row labels, numbers, and layout metadata. | **Pass** |
| **TC-CPN-01** | Coupon Input | `Code: 'EARLYBIRD20', Subtotal: Rs. 4400` | System applies 20% discount (Rs. 880.00), reducing total payable to Rs. 3520.00. | Verified: Discount calculated as Rs. 880.00; total updated to Rs. 3520.00; coupon linked to booking draft. | **Pass** |
| **TC-PAY-03** | Webhook Payload | `POST /api/bookings/refund-webhook` | Server identifies missing webhook secret and returns HTTP 500 error. | Blocked (Environment Limitation): Server lacks RAZORPAY_WEBHOOK_SECRET on live Azure deployment. | **Blocked** |
| **TC-CAN-01** | Time to Showtime | `Remaining time = 24 hours (> 2 hrs)` | System confirms cancellation eligibility with 100% ticket refund breakdown. | Verified: Eligibility confirmed: is_eligible=True, expected_refund=100% of ticket subtotal. | **Pass** |
| **TC-CAN-02** | Time to Showtime | `Remaining time = 119 mins (< 2 hrs)` | System rejects cancellation: 'Cancellation deadline has passed... at least 2 hours prior to showtime'. | Verified: is_eligible=False: 'Cancellation deadline has passed. Cancellations must be made at least 2 hours prior to showtime.' | **Pass** |
| **TC-VRF-01** | business_type Param | `business_type=INDIVIDUAL` | Returns HTTP 200 with required documents: ['PAN', 'BANK_PROOF'] and optional documents. | Verified: System returned HTTP 200 (187ms). Required docs: ['PAN', 'BANK_PROOF']; optional docs: GST, CIN, etc. | **Pass** |
| **TC-ORG-01** | PAN String | `PAN: 'ABCPD1234F', Type: 'INDIVIDUAL'` | PAN is accepted; mathematical 5-alpha, 4-digit, 1-alpha structure and 'P' holder code confirmed. | Verified: Validation succeeded: is_valid=True; PAN format and holder code matched INDIVIDUAL legal entity. | **Pass** |
| **TC-SEC-03** | SQL Injection Payload | `search=' OR '1'='1' --` | System safely executes parameterized query; treated as literal text; returns HTTP 200 with no leak. | Verified: System returned HTTP 200 (242ms). Parameterized SQL safely sanitized query as literal string. | **Pass** |
| **TC-FE-01** | Homepage Web URL | `GET https://show-ticket-booking-system.vercel.app/` | Homepage loads successfully (HTTP 200) displaying TicketFlow logo, search bar, and event sections. | Verified: Page loaded successfully (HTTP 200, 245ms); React Next.js components mounted cleanly. | **Pass** |

---

## 5. Traceability and Defect Summary

- **Traceability Matrix:** 34 functional requirements mapped to use cases, scenarios, and test cases with verified outcomes in `docs/requirements-traceability-matrix.csv`.
- **Defect Reassessment:**
  - 8 previous defects were formally reassessed: 5 were caused by incorrect test URLs, 2 by environment settings, and 1 was an intentional architectural feature (PR #140).
  - 1 genuine defect (`DEF-APP-01`) was identified and logged in `docs/defect-reports/defects.md`: Query parameter name mismatch for show sorting (`sort` vs `sort_by`).
- **Release Verdict:** With **57 passes out of 57 executable test cases (100% executable pass rate)** and 1 transparently documented environment blocker, TicketFlow demonstrates exceptional architectural security, transaction safety, and requirements compliance.
