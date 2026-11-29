# TicketFlow — Cause-Effect Graphing & Decision Table Analysis
**Course:** IT314 Software Engineering — DA-IICT  
**Academic Reference:** Lecture 31: *Black Box Testing (Cause-Effect Graphing & Decision Tables)*  
**System:** TicketFlow (Show Ticket Booking System)  
**Deliverable:** Specification-Based Cause-Effect and Decision Table Models  
**Branch:** `docs/black-box-testing`

---

## 1. Academic Principles of Cause-Effect Graphing (Lecture 31)

Cause-Effect Graphing and Decision Tables provide a systematic formal method for designing test cases when **complex combinations of logical input conditions (Causes) govern multiple possible outcomes (Effects)**.

As covered in IT314 Lecture 31:
- A **Cause** represents a distinct input condition or state invariant.
- An **Effect** represents an externally observable output action or state transition.
- A **Decision Table** enumerates the combinations of conditions (True/False or Enum) and maps each rule directly to expected outcomes, guaranteeing complete combinatorial coverage without redundant tests.

---

## 2. Decision Table 1: Promotional Coupon Validation & Order Calculation

Derived directly from `backend/routers/bookings.py` (`_price_with_coupon` implementation):

### Causes (Input Conditions):
- **$C_1$:** Coupon code provided in booking request
- **$C_2$:** Coupon exists in database with matching code (`lower(code) = lower($1)`)
- **$C_3$:** Coupon is marked active (`is_active = true`)
- **$C_4$:** Coupon is applicable to the event (`event_id IS NULL` or matches show event)

### Effects (System Actions):
- **$E_1$:** Discount calculated ($Subtotal \times DiscountPct / 100$) and deducted from total
- **$E_2$:** HTTP 400 Bad Request returned with error: `"Invalid or inactive coupon code"`
- **$E_3$:** Standard checkout proceeds with zero discount ($Discount = 0.00, Total = Subtotal$)

### Decision Table:

| Condition / Action | Rule 1 (No Code) | Rule 2 (Valid Code) | Rule 3 (Unknown Code) | Rule 4 (Inactive Code) | Rule 5 (Event Mismatch) |
|---|---|---|---|---|---|
| **$C_1$: Code Provided?** | False | True | True | True | True |
| **$C_2$: Code Exists in DB?** | N/A | True | False | True | True |
| **$C_3$: Coupon is Active?** | N/A | True | N/A | False | True |
| **$C_4$: Event Applicable?** | N/A | True | N/A | N/A | False |
| **Action / Effect** | | | | | |
| **$E_1$: Apply Discount** | ✗ | **✓** | ✗ | ✗ | ✗ |
| **$E_2$: Reject (HTTP 400)** | ✗ | ✗ | **✓** | **✓** | **✓** |
| **$E_3$: Normal Checkout** | **✓** | ✗ | ✗ | ✗ | ✗ |
| **Derived Test Case** | `TC-BKG-01` | `TC-CPN-01` | `TC-CPN-02` | `TC-CPN-03` | `TC-CPN-04` |

---

## 3. Decision Table 2: Booking Cancellation & Refund Eligibility

Derived directly from `backend/services/cancellation_policy_service.py` (`evaluate_cancellation_eligibility`):

### Causes (Input Conditions):
- **$C_1$:** Booking status is currently `confirmed`
- **$C_2$:** Cancellation policy `is_refundable` flag is True
- **$C_3$:** Show has not already started or concluded ($Now < ShowStartTime$)
- **$C_4$:** Time remaining to showtime is greater than cutoff ($Now < ShowStartTime - 2\text{ hours}$)

### Effects (System Actions):
- **$E_1$:** Eligible: `is_eligible = True`, refund calculated, seats released to inventory
- **$E_2$:** Rejection: `"Booking is already cancelled"` or not confirmed
- **$E_3$:** Rejection: `"This event or show is marked as non-refundable"`
- **$E_4$:** Rejection: `"Show has already started or passed"`
- **$E_5$:** Rejection: `"Cancellation deadline has passed... at least 2 hours prior to showtime"`

### Decision Table:

| Condition / Action | Rule 1 (Eligible) | Rule 2 (Already Cancelled) | Rule 3 (Non-Refundable) | Rule 4 (Past Show) | Rule 5 (Past 2-Hr Cutoff) |
|---|---|---|---|---|---|
| **$C_1$: Status == 'confirmed'?** | True | False (Cancelled) | True | True | True |
| **$C_2$: is_refundable == True?** | True | N/A | False | True | True |
| **$C_3$: Show in Future ($Now < Start$)?** | True | N/A | N/A | False | True |
| **$C_4$: Time Remaining $> 2$ Hours?** | True | N/A | N/A | N/A | False ($T-1\text{h }59\text{m}$) |
| **Action / Effect** | | | | | |
| **$E_1$: Cancellation Eligible** | **✓** | ✗ | ✗ | ✗ | ✗ |
| **$E_2$: Reject (Already Cancelled)**| ✗ | **✓** | ✗ | ✗ | ✗ |
| **$E_3$: Reject (Non-Refundable)** | ✗ | ✗ | **✓** | ✗ | ✗ |
| **$E_4$: Reject (Show in Past)** | ✗ | ✗ | ✗ | **✓** | ✗ |
| **$E_5$: Reject (Cutoff Passed)** | ✗ | ✗ | ✗ | ✗ | **✓** |
| **Derived Test Case** | `TC-CAN-01` | `TC-CAN-02` | `TC-CAN-03` | `TC-CAN-04` | `TC-CAN-05` |

---

## 4. Decision Table 3: Venue Gate Check-in QR Verification

Derived directly from `backend/routers/tickets.py` (`scan_ticket`):

### Causes (Input Conditions):
- **$C_1$:** Ticket exists and belongs to today's scheduled show
- **$C_2$:** Ticket status is currently `valid`
- **$C_3$:** Ticket has not been scanned previously (`scanned_at IS NULL`)
- **$C_4$:** Caller holds Manager or Admin gatekeeper role

### Effects (System Actions):
- **$E_1$:** Access Granted (Green UI): Status updated to `used`, `scanned_at` timestamp recorded
- **$E_2$:** Duplicate Entry Rejection: HTTP 409 Conflict (`"ALREADY SCANNED at [time]"`)
- **$E_3$:** Invalid Ticket / Date Rejection: HTTP 400 Bad Request
- **$E_4$:** Unauthorized Scanner Rejection: HTTP 401 Unauthorized / HTTP 403 Forbidden

### Decision Table:

| Condition / Action | Rule 1 (Valid Entry) | Rule 2 (Duplicate Scan) | Rule 3 (Cancelled Ticket) | Rule 4 (Wrong Date/Show) | Rule 5 (Unauth Scanner) |
|---|---|---|---|---|---|
| **$C_1$: Valid Ticket for Show?** | True | True | True | False | True |
| **$C_2$: Ticket Status == 'valid'?** | True | False ('used') | False ('cancelled') | N/A | True |
| **$C_3$: scanned_at IS NULL?** | True | False | N/A | N/A | True |
| **$C_4$: Caller has Manager Role?** | True | True | True | True | False (Customer) |
| **Action / Effect** | | | | | |
| **$E_1$: Access Granted** | **✓** | ✗ | ✗ | ✗ | ✗ |
| **$E_2$: HTTP 409 Duplicate** | ✗ | **✓** | ✗ | ✗ | ✗ |
| **$E_3$: HTTP 400 Invalid** | ✗ | ✗ | **✓** | **✓** | ✗ |
| **$E_4$: HTTP 401 / 403 Block** | ✗ | ✗ | ✗ | ✗ | **✓** |
| **Derived Test Case** | `TC-SCN-01` | `TC-SCN-02` | `TC-SCN-03` | `TC-SCN-04` | `TC-SCN-05` |

---
