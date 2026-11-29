# TicketFlow — Master Black-Box System Test Plan
**Course:** IT314 Software Engineering — DA-IICT  
**Academic Reference:** Lecture: *Black Box Testing (Dynamic Testing & Requirements-based Test Generation)* & Lecture 11: *System Level Test Cases from Use Cases*  
**System:** TicketFlow (Show Ticket Booking System)  
**Document Version:** 1.0.0  
**Status:** Approved  
**Branch:** `docs/black-box-testing`

---

## 1. Introduction and Objectives

This document establishes the formal Master System Test Plan for the **TicketFlow** Show Ticket Booking Platform. Built for the IT314 Software Engineering curriculum at DA-IICT, TicketFlow enables customers to discover live entertainment shows, select and lock seats on interactive venue maps, complete digital transactions via Razorpay, receive cryptographically verifiable PDF e-tickets with QR codes, cancel or transfer tickets, and interact with support and AI services.

The primary objective of this black-box system testing campaign is to **validate the system against its functional specifications and use cases without reference to internal source code implementation**. This ensures that the externally observable behavior of the deployed multi-tier application strictly adheres to stakeholder requirements, statutory rules, security boundaries, and domain constraints.

---

## 2. Scope of Testing

### 2.1 In-Scope Subsystems (Functional Verification)
The black-box test suite evaluates 14 core functional subsystems:
1. **Identity & Access Management:** Registration, age verification (>=13 years), password strength, Firebase ID token exchange, email verification enforcement, and role-based access control (Customer, Manager, Admin).
2. **Session Hardening & Inactivity:** Inactivity detection, heartbeat refresh, warning lead times, and automatic session logout (Customer: 1800s, Manager: 1200s, Admin: 900s).
3. **Event Discovery, Search & Browsing:** Fuzzy catalog search (`pg_trgm`), city/date/genre/venue filtering, sorting (price, rating, release), and location-based nearby filtering (100 km radius).
4. **Show & Venue Details:** Multi-theatre listings, stage formats (Cinema, Concert Hall, Stadium, Curved Tier, Standing Pit), cast details, and age restrictions.
5. **Seat Selection & Real-Time Locking:** Interactive SVG seat maps, atomic lock acquisition, 10-minute countdown timers, standing zone capacity locks, and race-condition prevention (HTTP 409).
6. **Booking Management & Order Calculation:** Order summary generation, dynamic pricing, GST calculation, convenience fee, and waitlist subscriptions for sold-out events.
7. **Coupons & Promotions:** Coupon code validation, percentage/flat discounts, minimum order thresholds, date validity, and user redemption limits.
8. **Payment Processing:** Razorpay test order creation, client checkout modal, test payment instrument simulation, HMAC-SHA256 signature verification, and webhook handling.
9. **Ticket Generation & Security:** Tamper-evident PDF e-ticket generation with ReportLab, unique QR encoding, gate scanner validation, and duplicate scan rejection (HTTP 409).
10. **Cancellation & Automated Refunds:** 2-hour pre-show cutoff enforcement, refund policy calculation (100% vs 50%), seat release to general inventory, and Razorpay refund dispatch.
11. **Peer-to-Peer Ticket Transfers:** Single and multi-ticket transfer invites via email/phone, standing zone splits, recipient claim/decline flows, and sender cancellation.
12. **Reviews, Ratings & AI Summaries:** Verified attendee review submission, 1-5 star ratings, spoiler protection flags, helpfulness upvotes, threaded comments, and AI-generated review synthesis.
13. **Organizer & Venue Verification:** Statutory KYC validation (10-char PAN regex, 11-char IFSC regex, 15-char GSTIN), secure document vault uploads, licensing cases, admin review queues, and mandatory rejection rationale.
14. **Customer Care & Administration:** Support ticket lifecycle (Open -> In Progress -> Resolved), threaded agent replies, admin user management, role modification, and audit log inspection.

### 2.2 Out-of-Scope Items
- **Non-Functional Performance & Load Testing:** Apache JMeter stress, endurance, spike, and load testing belong strictly to the separate Non-Functional Testing deliverable.
- **White-Box Code Coverage:** Unit test statement, branch, or condition coverage (handled internally by existing pytest / asyncpg suites).
- **Physical Hardware Testing:** POS hardware, physical thermal ticket printers, or turnstile barrier mechanics.

---

## 3. Test Design Methodologies and Academic Principles

Following the DA-IICT IT314 testing curriculum (Prof. Saurabh Tiwari), all test cases are derived strictly from specifications and use-case scenarios using formal black-box techniques:

### 3.1 Equivalence Class Partitioning (ECP)
- Program input and output domains are partitioned into disjoint equivalence classes.
- A test of a representative value from a class is theoretically equivalent to testing any other value in that class.
- **Valid Equivalence Classes:** Represent valid inputs that the system must process successfully.
- **Invalid Equivalence Classes:** Represent erroneous, out-of-range, or malformed inputs that must be rejected gracefully with appropriate error handling.
- **Academic Rule:** To avoid defect masking, **each invalid equivalence class is tested by a separate, dedicated test case**. Combining multiple invalid inputs in a single test case is prohibited because the first validation failure could prevent subsequent error checks from being exercised.

### 3.2 Boundary Value Analysis (BVA)
- Experience demonstrates that defects cluster at the boundaries of equivalence partitions rather than in the center.
- Boundary values are tested for both input conditions and output ranges.
- For an input condition `min <= x <= max`:
  - Valid Boundary Values: `min`, `min + 1`, `nominal`, `max - 1`, `max`
  - Invalid Boundary Values: `min - 1`, `max + 1`
- Key boundaries tested in TicketFlow:
  - Age validation: 12 (Invalid), 13 (Valid minimum), 14 (Valid)
  - Password length: 7 (Invalid), 8 (Valid minimum), 128 (Valid maximum), 129 (Invalid)
  - Seat selection quantity: 0 (Invalid), 1 (Valid min), 10 (Valid max), 11 (Invalid max)
  - Cancellation cutoff: 119 minutes before show (Invalid - past cutoff), 120 minutes (Cutoff boundary), 121 minutes (Valid - eligible)
  - Document upload size: 9.9 MB (Valid), 10.0 MB (Valid boundary), 10.1 MB (Invalid - exceeds limit)
  - Rating scale: 0 (Invalid), 1 (Valid min), 5 (Valid max), 6 (Invalid)

### 3.3 Cause-Effect Graphing and Decision Tables
Used where complex combinations of input conditions (causes) dictate distinct system behaviors (effects). For example, coupon eligibility depends on:
- Cause 1: Coupon code valid and active
- Cause 2: Order total >= Minimum spend
- Cause 3: User redemption count < Max allowed limit
- Effect: Discount applied vs Error message returned.

### 3.4 Use-Case Scenario-Based Testing (Lecture 11)
- In accordance with Lecture 11, each path through a use case is mapped to a distinct Use Case Scenario:
  - Scenario 1: Basic Flow (Happy path)
  - Scenario 2: Basic Flow + Alternative Flow 1
  - Scenario 3: Basic Flow + Alternative Flow 2
  - Scenario 4: Error Flow 1
  - Scenario 5: Error Flow 2
- Each scenario produces one or more executable test cases covering operational data inputs.

---

## 4. Test Environment and Execution Architecture

Testing is conducted against the deployed production-grade environment:

| Tier | Host / URL | Configuration | Role in Black-Box Testing |
|---|---|---|---|
| **Frontend UI** | `https://show-ticket-booking-system.vercel.app/` | Next.js 14 App Router, Vercel Edge Network | System UI verification, form validation, user workflows |
| **Backend API** | `https://ticketflow-backend.wittycliff-c9bcd275.uaenorth.azurecontainerapps.io` | FastAPI on Azure Container Apps, Python 3.12 | REST API testing, HTTP status codes, security headers |
| **Database** | Supabase Managed PostgreSQL 16 | Session Pooler, TLS verify, 37 migrations | Persistent data integrity, transaction isolation |
| **Authentication** | Firebase Authentication | Production / Test project | ID token generation, email verification status |
| **Payment Gateway** | Razorpay Payment Gateway | Test Mode (`rzp_test_...`) | Order creation, test card simulation, HMAC signature |
| **Document Storage** | Supabase Private Storage Vault | Bucket: `verification-documents` (10MB limit) | Encrypted statutory document upload & retrieval |
| **Email Gateway** | Google Workspace SMTP | Gmail App Password | Dispatch of e-ticket attachments and notifications |

---

## 5. Test Entry, Exit, Suspension, and Resumption Criteria

### 5.1 Entry Criteria
1. The test target environment (Vercel Frontend & Azure Backend) is deployed and reports healthy status (`/health` returns HTTP 200).
2. Database schema migrations up to `0037` are successfully applied.
3. Test credentials for all four system roles (Guest, Customer, Manager, Admin) are available.
4. Test payment instruments (Razorpay test cards/UPI) are operational.

### 5.2 Exit Criteria
1. 100% of defined high-priority (P1) and medium-priority (P2) functional test cases have been executed.
2. Zero unresolved Critical (Severity 1) or High (Severity 2) defects remain open without documented workarounds.
3. Test execution results are completely recorded in the mandatory professor format (`TC ID | Input Name | Input Value | Expected Result | Actual Output | Result`).
4. Requirements Traceability Matrix demonstrates 100% functional requirement coverage.
5. Consolidated System Testing Report is generated and signed off.

### 5.3 Suspension and Resumption Criteria
- **Suspension:** Testing shall be suspended if the primary Azure backend or Supabase database becomes completely unreachable, preventing API request resolution.
- **Resumption:** Testing resumes once backend connectivity is restored and verified via health probe.

---

## 6. Defect Management and Classification Standard

When an observed output diverges from the specified expected result, a formal Defect Report is logged:

### 6.1 Defect Severity
- **Severity 1 (Critical):** System crash, data loss, security bypass, or total breakdown of a core transaction (e.g. payment completes but booking fails without seat allocation).
- **Severity 2 (High):** Major functional failure with no available workaround (e.g. 2-hour cancellation rule fails to execute).
- **Severity 3 (Medium):** Moderate functional error or validation discrepancy where an alternate operational path exists (e.g. incorrect error message wording).
- **Severity 4 (Low):** Minor cosmetic, typographic, or minor formatting imperfection.

### 6.2 Defect Priority
- **Priority 1 (Urgent):** Must be addressed immediately before release.
- **Priority 2 (High):** Must be resolved in the current testing cycle.
- **Priority 3 (Medium):** Normal scheduling queue.
- **Priority 4 (Low):** Deferrable enhancement.

---

## 7. Deliverables and Artifacts

| Deliverable Name | File Location | Purpose |
|---|---|---|
| Master System Test Plan | `docs/test-plan.md` | Strategic framework, scope, environment, and methodologies |
| Use Case Specifications | `docs/use-cases.md` | Detailed use cases, flows, and derived scenarios |
| Test Case Specifications | `docs/test-cases.csv` | Full inventory of designed black-box test cases |
| Test Execution Results Table | `docs/test-execution-results.csv` | Mandatory professor-format execution records |
| Traceability Matrix | `docs/requirements-traceability-matrix.csv` | Bidirectional mapping from requirements to execution |
| Defect Reports | `docs/defect-reports/defects.md` | Formal bug reports for observed non-conformances |
| Test Execution Summary | `docs/test-execution-summary.md` | Statistical metrics, coverage breakdown, and conclusion |
| Consolidated Academic PDF Report | `docs/submission/TicketFlow_Black_Box_Testing_Report.pdf` | Final publication-quality report for IT314 submission |

---
