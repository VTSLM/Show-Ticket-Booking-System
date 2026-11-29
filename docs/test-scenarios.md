# TicketFlow — Use Case Scenarios Derivation
**Course:** IT314 Software Engineering — DA-IICT  
**Academic Reference:** Lecture 11: *System Level Test Cases from Use Cases*  
**System:** TicketFlow (Show Ticket Booking System)  
**Deliverable:** Specification-Based Scenario Generation Matrix  
**Branch:** `docs/black-box-testing`

---

## 1. Academic Derivation Methodology (Lecture 11)

In Lecture 11 (*System Level Test Cases from Use Cases*), test scenarios are generated from fully detailed use cases via a formal three-step process:
1. **Scenario Generation:** For each use case, enumerate all paths through the flow of events (Basic Flow, Alternative Flows, Exception/Error Flows).
2. **Test Case Identification:** For each scenario, identify the specific conditions and data inputs required to execute that execution path.
3. **Data Value Assignment:** Assign concrete operational data values (valid and boundary inputs) to implement executable test cases.

---

## 2. Master Use-Case Scenario Matrix

| Use Case ID | Scenario ID | Scenario Name | Path Traversals | Derived Test Case ID |
|---|---|---|---|---|
| **UC-GST-01** | `SC-GST-01-1` | Successful Catalog Discovery | Basic Flow (Steps 3.1.1 – 3.1.5) | `TC-BRW-01` |
| **UC-GST-01** | `SC-GST-01-2` | Typo-Tolerant Trigram Search | Basic Flow + Alt 3.2.1 (Fuzzy similarity) | `TC-BRW-04` |
| **UC-GST-01** | `SC-GST-01-3` | Out-of-Catalog Search Query | Basic Flow + Error 3.3.1 (Empty state) | `TC-BRW-03` |
| **UC-GST-01** | `SC-GST-01-4` | Malformed Search Payload (SQLi) | Basic Flow + Error 3.3.2 (Sanitization) | `TC-SEC-03` |
| **UC-GST-02** | `SC-GST-02-1` | Filter Catalog by Valid City | Basic Flow (City selector filter) | `TC-BRW-02` |
| **UC-GST-02** | `SC-GST-02-2` | Sort Shows by Price Ascending | Basic Flow + Alt 3.2.2 (Sort by price) | `TC-BRW-05` |
| **UC-GST-02** | `SC-GST-02-3` | City Picker Master Directory | Basic Flow (System reference query) | `TC-BRW-06` |
| **UC-GST-03** | `SC-GST-03-1` | View Show Details & Layout | Basic Flow (Event & venue info view) | `TC-BRW-10` |
| **UC-GST-03** | `SC-GST-03-2` | Non-Existent Show ID Navigation | Basic Flow + Error 3.3.1 (404 intercept) | `TC-BRW-11` |
| **UC-REG-01** | `SC-REG-01-1` | Valid Customer Registration | Basic Flow (Age >= 13, strong password) | `TC-REG-01` |
| **UC-REG-01** | `SC-REG-01-2` | Underage Registration Attempt | Basic Flow + Error 3.3.1 (Age < 13 reject) | `TC-REG-02` |
| **UC-REG-01** | `SC-REG-01-3` | Weak Password Registration | Basic Flow + Error 3.3.3 (Complexity fail) | `TC-REG-04` |
| **UC-REG-01** | `SC-REG-01-4` | Password Mismatch | Basic Flow + Error 3.3.2 (Mismatch reject) | `TC-REG-10` |
| **UC-REG-02** | `SC-REG-02-1` | Successful Login & Session Setup | Basic Flow (Email verified, session created) | `TC-FE-04` |
| **UC-REG-02** | `SC-REG-02-2` | Inactivity Timeout Policy Query | Basic Flow (Role-based policy thresholds) | `TC-AUT-01` |
| **UC-REG-02** | `SC-REG-02-3` | Idempotent Session Logout | Basic Flow + Alt 3.2.1 (Cookie cleanup) | `TC-AUT-06` |
| **UC-REG-02** | `SC-REG-02-4` | Forged Cryptographic JWT Rejection | Basic Flow + Error 3.3.2 (Signature reject) | `TC-AUT-03` |
| **UC-REG-03** | `SC-REG-03-1` | Seat Map Inspection & Availability | Basic Flow (Display available/locked seats) | `TC-SET-01` |
| **UC-REG-03** | `SC-REG-03-2` | Valid Seat Reservation (1-10 seats)| Basic Flow (Atomic 10-minute lock) | `TC-SET-02` |
| **UC-REG-03** | `SC-REG-03-3` | Exceed Maximum Seat Limit (11 seats)| Basic Flow + Error 3.3.2 (BVA boundary) | `TC-SET-03` |
| **UC-REG-03** | `SC-REG-03-4` | Standing Zone Capacity Reservation | Basic Flow + Alt 3.2.1 (Quota lock) | `TC-SET-05` |
| **UC-REG-04** | `SC-REG-04-1` | Standard Order Summary Calculation | Basic Flow (Subtotal + fees + GST) | `TC-BKG-01` |
| **UC-REG-04** | `SC-REG-04-2` | Valid Promotional Coupon Applied | Basic Flow + Alt 3.2.2 (Discount deduct) | `TC-CPN-01` |
| **UC-REG-04** | `SC-REG-04-3` | Invalid / Inactive Coupon Rejected | Basic Flow + Error 3.3.1 (HTTP 400 reject) | `TC-CPN-02` |
| **UC-REG-05** | `SC-REG-05-1` | Order Creation & Checkout Setup | Basic Flow (Razorpay order generated) | `TC-PAY-01` |
| **UC-REG-05** | `SC-REG-05-2` | Cryptographic Signature Verification | Basic Flow (HMAC-SHA256 signature match) | `TC-PAY-02` |
| **UC-REG-05** | `SC-REG-05-3` | Ticket PDF Download & QR Validation | Basic Flow (Tamper-proof ticket delivery) | `TC-TCK-01` |
| **UC-REG-06** | `SC-REG-06-1` | Eligible Cancellation (>2 hrs before) | Basic Flow (Cutoff met, seats released) | `TC-CAN-01` |
| **UC-REG-06** | `SC-REG-06-2` | Ineligible Cancellation (<2 hrs before)| Basic Flow + Error 3.3.1 (Cutoff passed) | `TC-CAN-02` |
| **UC-REG-06** | `SC-REG-06-3` | Cancellation of Cancelled Booking | Basic Flow + Error 3.3.3 (Double cancel) | `TC-CAN-03` |
| **UC-REG-07** | `SC-REG-07-1` | Peer-to-Peer Ticket Split & Transfer | Basic Flow (Invite recipient, re-issue QR) | `TC-TRF-01` |
| **UC-REG-07** | `SC-REG-07-2` | Prohibited Self-Transfer | Basic Flow + Error 3.3.1 (Self-transfer blocked) | `TC-TRF-02` |
| **UC-REG-08** | `SC-REG-08-1` | View Show Reviews & Aggregates | Basic Flow (Display ratings and comments) | `TC-REV-01` |
| **UC-REG-08** | `SC-REG-08-2` | Submit Valid Review with Rating (1-5)| Basic Flow (Verified booking attendee) | `TC-REV-02` |
| **UC-REG-08** | `SC-REG-08-3` | Invalid Rating Submission (Out of 1-5)| Basic Flow + Error 3.3.1 (BVA reject) | `TC-REV-03` |
| **UC-REG-09** | `SC-REG-09-1` | Subscribe to Sold-Out Show Waitlist | Basic Flow (Customer waitlist notify) | `TC-WTL-01` |
| **UC-REG-11** | `SC-REG-11-1` | AI Chatbot Assistance with Auth | Basic Flow (Customer conversational assist) | `TC-CHT-01` |
| **UC-ORG-01** | `SC-ORG-01-1` | Query KYC Document Checklist | Basic Flow (Enum query for legal type) | `TC-VRF-01` |
| **UC-ORG-01** | `SC-ORG-01-2` | Statutory PAN Format Validation | Basic Flow (Regex & holder code match) | `TC-ORG-01` |
| **UC-ORG-01** | `SC-ORG-01-3` | Statutory IFSC Bank Verification | Basic Flow (11-char IFSC with '0' index 4) | `TC-ORG-05` |
| **UC-ORG-02** | `SC-ORG-02-1` | Venue Verification Compliance File | Basic Flow (Fire NOC, layout blueprint) | `TC-VRF-02` |
| **UC-ORG-05** | `SC-ORG-05-1` | Authorized Gate QR Ticket Scan | Basic Flow (Check-in, ticket marked used) | `TC-SCN-01` |
| **UC-ORG-05** | `SC-ORG-05-2` | Duplicate Entry Gate Rejection | Basic Flow + Error 3.3.1 (HTTP 409 alarm) | `TC-SCN-02` |
| **UC-ORG-06** | `SC-ORG-06-1` | Manager Analytics Dashboard View | Basic Flow (Sales, occupancy, CSV export) | `TC-MGR-01` |
| **UC-ADM-01** | `SC-ADM-01-1` | Admin Queue Isolation & Access Control| Basic Flow (Role restriction enforcement) | `TC-ADM-01` |
| **UC-SUP-01** | `SC-SUP-01-1` | Support Request Submission & Privacy | Basic Flow (Threaded ticket lifecycle) | `TC-SUP-01` |

---
