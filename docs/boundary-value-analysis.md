# TicketFlow — Boundary Value Analysis (BVA)
**Course:** IT314 Software Engineering — DA-IICT  
**Academic Reference:** Lecture 31: *Black Box Testing (Boundary Value Analysis)*  
**System:** TicketFlow (Show Ticket Booking System)  
**Deliverable:** Specification-Based Boundary Value Analysis  
**Branch:** `docs/black-box-testing`

---

## 1. Academic Principles of Boundary Value Analysis (Lecture 31)

Boundary Value Analysis (BVA) is a test selection technique that targets faults occurring at the **boundaries of input and output equivalence classes**. As demonstrated in IT314 Lecture 31:
- Faults cluster at the edges of partitions rather than in the center.
- For a valid input condition bounded by $[Min, Max]$, test cases exercise:
  - **Just below minimum:** $Min - 1$ (Invalid boundary)
  - **At minimum:** $Min$ (Valid lower boundary)
  - **Just above minimum:** $Min + 1$ (Valid lower interior)
  - **Nominal value:** Typical interior point
  - **Just below maximum:** $Max - 1$ (Valid upper interior)
  - **At maximum:** $Max$ (Valid upper boundary)
  - **Just above maximum:** $Max + 1$ (Invalid boundary)

---

## 2. Concrete Boundary Value Specifications for TicketFlow

### 2.1 Customer Age Verification ($Min = 13$ years)
- **Specification:** Customers must be at least 13 years old to register.

| Test ID | Boundary Tested | Input Age | Input DOB (Relative to 2026-11-29) | Expected Behavior | Category |
|---|---|---|---|---|---|
| **BVA-AGE-01** | $Min - 1$ | 12 years | `2014-11-30` | Registration rejected: Age below 13 limit. | Invalid Boundary |
| **BVA-AGE-02** | $Min$ | 13 years | `2013-11-29` | Registration accepted: Exact lower age boundary. | Valid Boundary |
| **BVA-AGE-03** | $Min + 1$ | 14 years | `2012-11-29` | Registration accepted: Valid lower interior point. | Valid Interior |
| **BVA-AGE-04** | Nominal | 25 years | `2001-05-15` | Registration accepted: Standard adult user. | Nominal |
| **BVA-AGE-05** | Future Date | -1 day | `2026-11-30` | Rejected: "Birthdate cannot be in the future". | Invalid Boundary |

---

### 2.2 Password Length Requirement ($Min = 8$ characters)
- **Specification:** User account password must have at least 8 characters.

| Test ID | Boundary Tested | Input Length | Test Password Data | Expected Behavior | Category |
|---|---|---|---|---|---|
| **BVA-PWD-01** | $Min - 1$ | 7 characters | `Pass@12` | Validation error: "needs at least 8 characters". | Invalid Boundary |
| **BVA-PWD-02** | $Min$ | 8 characters | `Pass@123` | Password accepted: Meets exact minimum length. | Valid Boundary |
| **BVA-PWD-03** | $Min + 1$ | 9 characters | `Pass@1234` | Password accepted: Valid interior length. | Valid Interior |
| **BVA-PWD-04** | Nominal | 14 characters | `TicketFlow@2026` | Password accepted: Standard secure passphrase. | Nominal |

---

### 2.3 Interactive Seat Selection Limit ($Min = 1, Max = 10$ seats)
- **Specification:** A customer can select between 1 and 10 seats per booking transaction.

| Test ID | Boundary Tested | Seat Count | Test Data Description | Expected Behavior | Category |
|---|---|---|---|---|---|
| **BVA-SET-01** | $Min - 1$ | 0 seats | Empty seat selection `[]` | Request rejected: "No seats provided". | Invalid Boundary |
| **BVA-SET-02** | $Min$ | 1 seat | Single seat selected `["A1"]` | Seat reserved; lock acquired for 10 minutes. | Valid Boundary |
| **BVA-SET-03** | $Min + 1$ | 2 seats | Two seats selected `["A1", "A2"]` | Both seats locked atomically. | Valid Interior |
| **BVA-SET-04** | $Max - 1$ | 9 seats | Nine seats selected | All 9 seats locked successfully. | Valid Interior |
| **BVA-SET-05** | $Max$ | 10 seats | Ten seats selected | Maximum allowed quota locked successfully. | Valid Boundary |
| **BVA-SET-06** | $Max + 1$ | 11 seats | Eleven seats selected | Request rejected: Limit of 10 seats exceeded. | Invalid Boundary |

---

### 2.4 Cancellation Cutoff Window ($Min = 120$ minutes pre-show)
- **Specification:** Cancellations are permitted up to 2 hours (120 minutes) prior to scheduled show start time.

| Test ID | Boundary Tested | Time to Showtime | Test Data Scenario | Expected Behavior | Category |
|---|---|---|---|---|---|
| **BVA-CAN-01** | Cutoff $- 1$ min | 119 minutes | Cancellation attempt at $T - 1\text{h } 59\text{m}$ | Cancellation rejected: "Deadline has passed". | Invalid Boundary |
| **BVA-CAN-02** | Cutoff Boundary | 120 minutes | Cancellation attempt at $T - 2\text{h } 00\text{m}$ | System evaluates cutoff boundary condition. | Exact Boundary |
| **BVA-CAN-03** | Cutoff $+ 1$ min | 121 minutes | Cancellation attempt at $T - 2\text{h } 01\text{m}$ | Cancellation accepted: Eligible for refund. | Valid Boundary |
| **BVA-CAN-04** | Nominal | 24 hours | Cancellation attempt at $T - 24\text{h } 00\text{m}$ | Full refund processed; seats released. | Nominal |

---

### 2.5 Review Star Rating ($Min = 1, Max = 5$)
- **Specification:** Rating submitted by verified attendee must be an integer between 1 and 5.

| Test ID | Boundary Tested | Rating Value | Test Input | Expected Behavior | Category |
|---|---|---|---|---|---|
| **BVA-RAT-01** | $Min - 1$ | 0 stars | `rating = 0` | Validation error: Rating must be at least 1. | Invalid Boundary |
| **BVA-RAT-02** | $Min$ | 1 star | `rating = 1` | Rating accepted: Lowest valid rating recorded. | Valid Boundary |
| **BVA-RAT-03** | $Min + 1$ | 2 stars | `rating = 2` | Rating accepted: Low-rating review stored. | Valid Interior |
| **BVA-RAT-04** | $Max - 1$ | 4 stars | `rating = 4` | Rating accepted: Positive review stored. | Valid Interior |
| **BVA-RAT-05** | $Max$ | 5 stars | `rating = 5` | Rating accepted: Perfect score recorded. | Valid Boundary |
| **BVA-RAT-06** | $Max + 1$ | 6 stars | `rating = 6` | Validation error: Rating cannot exceed 5. | Invalid Boundary |

---

### 2.6 Statutory Document Identifiers Length
- **Specification:** PAN must be exactly 10 characters; IFSC must be exactly 11 characters.

| Test ID | Identifier | Boundary Tested | Input Length | Sample Data | Expected Behavior |
|---|---|---|---|---|---|
| **BVA-PAN-01** | PAN | $Min - 1$ | 9 characters | `ABCPD1234` | Rejected: Must be exactly 10 characters. |
| **BVA-PAN-02** | PAN | Exact $10$ | 10 characters | `ABCPD1234F` | Accepted: Compliant 10-character PAN. |
| **BVA-PAN-03** | PAN | $Max + 1$ | 11 characters | `ABCPD1234F1` | Rejected: Exceeds 10-character length. |
| **BVA-IFS-01** | IFSC | $Min - 1$ | 10 characters | `HDFC000123` | Rejected: Must be exactly 11 characters. |
| **BVA-IFS-02** | IFSC | Exact $11$ | 11 characters | `HDFC0001234` | Accepted: Compliant 11-character IFSC. |
| **BVA-IFS-03** | IFSC | $Max + 1$ | 12 characters | `HDFC00012345` | Rejected: Exceeds 11-character length. |

---
