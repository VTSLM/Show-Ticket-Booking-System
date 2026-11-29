# TicketFlow — Equivalence Class Partitioning (ECP) Analysis
**Course:** IT314 Software Engineering — DA-IICT  
**Academic Reference:** Lecture 31: *Black Box Testing (Dynamic Testing & Requirements-based Test Generation)*  
**System:** TicketFlow (Show Ticket Booking System)  
**Deliverable:** Specification-Based Equivalence Partitioning Analysis  
**Branch:** `docs/black-box-testing`

---

## 1. Academic Principles of Equivalence Class Partitioning (Lecture 31)

According to Lecture 31, Equivalence Class Partitioning is a specification-based test selection technique based on the premise that **a test of a representative value of each equivalence class is equivalent to a test of any other value of the same class**.

### Core Academic Guidelines Applied:
1. **Range of Values:** If an input condition specifies a numeric range (e.g. review rating 1–5), identify **one valid equivalence class** (within range) and **two invalid equivalence classes** (below minimum, above maximum).
2. **Set of Input Values Handled Differently:** If an input specifies an enumerated set where each value triggers distinct logic (e.g. legal `business_type`), identify **one valid class for each distinct value** and **one invalid class** for values outside the set.
3. **"Must Be" Conditions:** If an input specifies a mandatory structural pattern (e.g. PAN must begin with 5 uppercase letters, IFSC 5th character must be '0'), identify **one valid class** (satisfies rule) and **one invalid class** (violates rule).
4. **Avoiding Fault Masking:** In strict compliance with Lecture 31, **each invalid equivalence class is tested by a separate test case**. Combining multiple invalid inputs in one test case is prohibited because the initial error check may terminate execution early, masking subsequent validation errors.

---

## 2. Subsystem Equivalence Class Partitions

### 2.1 Customer Registration: User Age / Date of Birth
- **Constraint:** Customer must be at least 13 years old; birthdate cannot be in the future.

| Partition ID | Category | Input Condition / Domain | Representative Test Data | Expected System Behavior | Derived Test Case |
|---|---|---|---|---|---|
| **EC-AGE-VAL-01** | Valid | $13 \le \text{Age} \le 120$ years | Age = 21 (DOB: 2005-01-15) | Valid age accepted; registration proceeds. | `TC-REG-01` |
| **EC-AGE-INV-01** | Invalid | $\text{Age} < 13$ years (Underage) | Age = 11 (DOB: 2015-05-10) | Registration rejected: "Must be at least 13 years old". | `TC-REG-02` |
| **EC-AGE-INV-02** | Invalid | $\text{Birthdate} > \text{Current Date}$ | DOB: Tomorrow (Future date) | Registration rejected: "Birthdate cannot be in the future". | `TC-REG-03` |

---

### 2.2 Customer Registration: Password Complexity
- **Constraint:** Minimum 8 characters, at least 1 uppercase letter, 1 lowercase letter, 1 digit, 1 symbol, and no whitespace characters (`frontend/app/auth/register/page.tsx`).

| Partition ID | Category | Input Condition / Complexity | Representative Test Data | Expected System Behavior | Derived Test Case |
|---|---|---|---|---|---|
| **EC-PWD-VAL-01** | Valid | Length $\ge 8$, mixed case, digit, symbol, no spaces | `TicketFlow@2026` | Password accepted; complex security rule met. | `TC-REG-01` |
| **EC-PWD-INV-01** | Invalid | Length $< 8$ characters | `Pass#1` (6 chars) | Rejected: "Needs at least 8 characters". | `TC-REG-04` |
| **EC-PWD-INV-02** | Invalid | Missing uppercase letter | `ticketflow@2026` | Rejected: "Needs an uppercase letter". | `TC-REG-05` |
| **EC-PWD-INV-03** | Invalid | Missing lowercase letter | `TICKETFLOW@2026` | Rejected: "Needs a lowercase letter". | `TC-REG-06` |
| **EC-PWD-INV-04** | Invalid | Missing numeric digit | `TicketFlow@Pass` | Rejected: "Needs a digit (0–9)". | `TC-REG-07` |
| **EC-PWD-INV-05** | Invalid | Missing special symbol | `TicketFlow2026` | Rejected: "Needs a symbol". | `TC-REG-08` |
| **EC-PWD-INV-06** | Invalid | Contains whitespace characters | `Ticket Flow@2026` | Rejected: "Needs no spaces". | `TC-REG-09` |

---

### 2.3 Show Discovery: Catalog Trigram Fuzzy Search
- **Constraint:** Search query matched against show title, description, and cast using PostgreSQL `pg_trgm` similarity.

| Partition ID | Category | Input Condition | Representative Test Data | Expected System Behavior | Derived Test Case |
|---|---|---|---|---|---|
| **EC-SRH-VAL-01** | Valid | Exact match query | `Coldplay` | Returns matching show cards (Coldplay). | `TC-BRW-01` |
| **EC-SRH-VAL-02** | Valid | Typographic error within trigram threshold | `Coldply` (1 deletion) | Trigram similarity matches "Coldplay". | `TC-BRW-04` |
| **EC-SRH-VAL-03** | Valid | Out-of-catalog search query | `NonExistentZXYZXY` | Returns empty list `[]` without error. | `TC-BRW-03` |
| **EC-SRH-INV-01** | Invalid | SQL injection payload | `' OR '1'='1' --` | Sanitized by parameterized query; treated as literal text. | `TC-SEC-03` |
| **EC-SRH-INV-02** | Invalid | Cross-Site Scripting (XSS) payload | `<script>alert('xss')</script>` | Sanitized by React DOM escaping; no execution. | `TC-SEC-04` |

---

### 2.4 Event Reviews: Star Rating
- **Constraint:** Discrete integer rating between 1 and 5 inclusive (`backend/routers/reviews.py`).

| Partition ID | Category | Input Condition | Representative Test Data | Expected System Behavior | Derived Test Case |
|---|---|---|---|---|---|
| **EC-RAT-VAL-01** | Valid | $1 \le \text{Rating} \le 5$ | Rating = 4 | Rating accepted and review recorded. | `TC-REV-01` |
| **EC-RAT-INV-01** | Invalid | $\text{Rating} < 1$ (Below minimum) | Rating = 0 | Validation error: Rating must be at least 1. | `TC-REV-02` |
| **EC-RAT-INV-02** | Invalid | $\text{Rating} > 5$ (Above maximum) | Rating = 6 | Validation error: Rating cannot exceed 5. | `TC-REV-03` |

---

### 2.5 Organizer KYC: Business Type Reference Checklist
- **Constraint:** `business_type` must be one of `INDIVIDUAL`, `SOLE_PROPRIETOR`, `COMPANY`, `LLP`, `TRUST`.

| Partition ID | Category | Input Condition | Representative Test Data | Expected System Behavior | Derived Test Case |
|---|---|---|---|---|---|
| **EC-TYP-VAL-01** | Valid | Supported enumeration value | `INDIVIDUAL` | HTTP 200: Returns `["PAN", "BANK_PROOF"]`. | `TC-VRF-01` |
| **EC-TYP-VAL-02** | Valid | Company enumeration value | `COMPANY` | HTTP 200: Returns mandatory CIN & PAN. | `TC-VRF-02` |
| **EC-TYP-INV-01** | Invalid | Unsupported string | `INVALID_STRUCTURE` | HTTP 422: Input should be valid enum. | `TC-VRF-03` |
| **EC-TYP-INV-02** | Invalid | Omitted parameter | Parameter omitted | HTTP 422: Field required: `business_type`. | `TC-VRF-04` |

---

### 2.6 Statutory Identity: Permanent Account Number (PAN)
- **Constraint:** Exactly 10 characters `^[A-Z]{5}[0-9]{4}[A-Z]$`. 4th character must match business type (`P` for Individual).

| Partition ID | Category | Input Condition | Representative Test Data | Expected System Behavior | Derived Test Case |
|---|---|---|---|---|---|
| **EC-PAN-VAL-01** | Valid | Compliant 10-char PAN matching Individual | `ABCDE1234F` (4th char = 'D'? Wait: Individual requires 'P' -> `ABCPD1234F`) | PAN accepted; mathematical format valid. | `TC-ORG-01` |
| **EC-PAN-INV-01** | Invalid | Invalid length (< 10 chars) | `ABCDE123` (8 chars) | Rejected: Must be exactly 10 characters. | `TC-ORG-02` |
| **EC-PAN-INV-02** | Invalid | Inverted character sequence (digits first) | `12345ABCDE` | Rejected: Invalid PAN regex format. | `TC-ORG-03` |
| **EC-PAN-INV-03** | Invalid | Entity category mismatch (Company PAN for Individual) | `ABCCD1234F` ('C' used for Individual) | Rejected: PAN 4th character must be 'P' for Individual. | `TC-ORG-04` |

---

### 2.7 Statutory Identity: Bank IFSC Code
- **Constraint:** Exactly 11 characters `^[A-Z]{4}0[A-Z0-9]{6}$`. 5th character must strictly be `'0'`.

| Partition ID | Category | Input Condition | Representative Test Data | Expected System Behavior | Derived Test Case |
|---|---|---|---|---|---|
| **EC-IFS-VAL-01** | Valid | Compliant 11-char IFSC code with '0' at index 4 | `HDFC0001234` | IFSC accepted; bank branch format verified. | `TC-ORG-05` |
| **EC-IFS-INV-01** | Invalid | 5th character is non-zero digit or letter | `HDFC1001234` (5th char = '1') | Rejected: 5th character must strictly be '0'. | `TC-ORG-06` |
| **EC-IFS-INV-02** | Invalid | Length not equal to 11 characters | `HDFC0001` (8 chars) | Rejected: Must be exactly 11 characters long. | `TC-ORG-07` |

---
