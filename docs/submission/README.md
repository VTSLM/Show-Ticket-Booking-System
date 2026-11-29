# TicketFlow — Academic Submission Deliverables
**Course:** IT314 Software Engineering — DA-IICT  
**System:** TicketFlow (Show Ticket Booking System)  
**Branch:** `docs/black-box-testing`

This directory houses the formal, consolidated PDF deliverables for IT314 academic evaluations:

---

## 1. Submission Deliverables Summary

| Deliverable | File Path | Description |
|---|---|---|
| **Black-Box Testing Report** | [`TicketFlow_Black_Box_Testing_Report.pdf`](TicketFlow_Black_Box_Testing_Report.pdf) | Complete specification-based functional testing report covering 78 test cases, ECP/BVA techniques, execution result tables, 100% RTM traceability, and defect audit. |
| **Object Design Report** | [`TicketFlow_Object_Design.pdf`](TicketFlow_Object_Design.pdf) | Complete Object Design report with 31 UML diagrams embedded across portrait and landscape pages covering architecture, subsystems, classes, sequences, state machines, and activities. |
| **UML Diagram Exports** | [`diagrams/`](diagrams/) | Directory containing all 31 individual high-resolution PNG diagram exports. |

---

## 2. Black-Box System Testing Documentation Inventory

The complete documentation suite for black-box testing is organized across the `docs/` tree:

| Documentation File | Location | Primary Purpose |
|---|---|---|
| **System Testing Master** | [`docs/system-testing.md`](../system-testing.md) | Central synthesis document detailing scope, methodology, execution summaries, and release verdict. |
| **Use Case Specifications** | [`docs/use-cases.md`](../use-cases.md) | Formal use cases (UC-GST-*, UC-REG-*, UC-ORG-*, UC-ADM-*, UC-SUP-*) with basic/alternative/error flows and derived scenarios. |
| **Test Scenarios Matrix** | [`docs/test-scenarios.md`](../test-scenarios.md) | Master scenario derivation matrix linking use case flow traversals to test cases. |
| **Cause-Effect Analysis** | [`docs/cause-effect-analysis.md`](../cause-effect-analysis.md) | Combinatorial decision tables covering promotional coupon, cancellation rules, and gate check-in. |
| **Test Case Specifications** | [`docs/test-cases.csv`](../test-cases.csv) | Full catalog of 78 designed black-box test cases spanning all functional subsystems. |
| **Execution Results Table** | [`docs/test-execution-results.csv`](../test-execution-results.csv) | Standard reporting table: `TC ID \| Input Name \| Input Value \| Expected Result \| Actual Output \| Result` with actual live test outputs. |
| **Requirements Traceability** | [`docs/requirements-traceability-matrix.csv`](../requirements-traceability-matrix.csv) | Bidirectional traceability mapping from 34 functional requirements down to test verification. |
| **Defect Reports** | [`docs/defect-reports/defects.md`](../defect-reports/defects.md) | Technical investigation of defect audit and live implementation non-conformances. |
| **Test Execution Summary** | [`docs/test-execution-summary.md`](../test-execution-summary.md) | Quantitative summary metrics, pass rate analysis, and subsystem breakdown. |
| **Testing Evidence Archive** | [`docs/testing-evidence/`](../testing-evidence/) | 78 raw JSON HTTP request/response log files capturing latencies, headers, and payloads from live Azure/Vercel endpoints. |

---

## 3. Object Design Diagram Inventory (31 PNGs)

### Architecture, Subsystems, Packages & Components (6)
- `architecture.png` — Four-tier system architecture with external cloud services
- `subsystem-decomposition.png` — 14 functional subsystems with dependencies
- `backend-packages.png` — FastAPI backend package structure
- `frontend-packages.png` — Next.js 14 App Router package structure
- `component-diagram.png` — UML Component diagram with provided/required interfaces
- `component-booking-payment.png` — Booking & Payment subsystem detail view

### Class Diagrams (7)
- `class-users.png` — Users, Roles, Sessions, OrganizerProfile, BankAccount
- `class-events-venues.png` — Venues, Screens, Seats, Events, Shows, ShowSeats, ShowZones
- `class-booking-payment.png` — Bookings, Payments, Receipts, Coupons, CancellationPolicy
- `class-tickets-transfers.png` — Tickets, Transfers, TransferSeats, DemoPayments
- `class-reviews.png` — Reviews, Comments, Upvotes, Versions, Reports, AI Summaries
- `class-verification.png` — Organizer KYC and Venue Compliance verification models
- `class-support-admin.png` — Notifications, Support, Audit Logs, Terms

### Sequence Diagrams (8)
- `sequence-booking.png` — Customer seat selection through ticket issuance
- `sequence-seat-locking.png` — Two-user concurrency race condition resolution
- `sequence-cancellation-refund.png` — Cancellation eligibility, Razorpay refund, seat release
- `sequence-ticket-transfer.png` — P2P transfer initiation, email claim, QR reissuance
- `sequence-organizer-verification.png` — KYC case lifecycle with risk scoring
- `sequence-venue-verification.png` — Venue compliance submission and admin review
- `sequence-review.png` — Review submission with AI sentiment summarization
- `sequence-authentication.png` — Firebase token exchange, session validation, inactivity logout

### State Machine Diagrams (8)
- `state-booking.png` — Booking lifecycle (`pending` → `confirmed`/`cancelled`/`expired`)
- `state-seat.png` — ShowSeat lifecycle (`available` ↔ `locked` → `booked`/`reserved`)
- `state-payment.png` — Payment lifecycle (`created` → `successful`/`failed` → `refunded`)
- `state-ticket.png` — Ticket lifecycle (`valid` → `used`/`cancelled`)
- `state-ticket-transfer.png` — Transfer lifecycle (`pending` → `accepted`/`declined`/`cancelled`/`expired`)
- `state-organizer-verification.png` — KYC verification workflow states
- `state-venue-verification.png` — Venue compliance workflow states
- `state-refund.png` — Refund lifecycle (`PENDING` → `PROCESSED`/`FAILED`)

### Activity Diagrams (2)
- `activity-customer-booking.png` — End-to-end booking workflow with 6 swimlanes
- `activity-cancellation.png` — Cancellation and refund workflow with swimlanes
