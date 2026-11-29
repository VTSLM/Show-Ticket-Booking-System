# TicketFlow — Formal Defect Reports
**Course:** IT314 Software Engineering — DA-IICT  
**Document Version:** 1.0.0  
**Execution Date:** 2026-11-29  

---

## 1. Summary of Identified Non-Conformances
Total Defects Encountered: **8**

| Defect ID | Test Case ID | Test Scenario | Expected Result | Actual Output | Severity | Priority |
|---|---|---|---|---|---|---|
| DEF-TC-BRW-11 | TC-BRW-11 | Fetch details with malformed non-UUID show ID string | HTTP 422 Unprocessable Entity or 400 Bad Request; strict UUID validation prevents SQL injection | HTTP 404 (239ms); Body: {"detail":"Not found"}... | Severity 3 (Medium) | Priority 2 (High) |
| DEF-TC-AUT-06 | TC-AUT-06 | Session logout request without authentication | HTTP 401 Unauthorized; logout requires active token to revoke | HTTP 200 (269ms); Body: {"status":"logged_out"}... | Severity 3 (Medium) | Priority 2 (High) |
| DEF-TC-PAY-01 | TC-PAY-01 | Create Razorpay order without authentication | HTTP 401 Unauthorized; payment order creation requires customer token | HTTP 404 (522ms); Body: {"detail":"Not Found"}... | Severity 3 (Medium) | Priority 2 (High) |
| DEF-TC-PAY-02 | TC-PAY-02 | Verify payment signature without authentication | HTTP 401 Unauthorized; payment verification requires authenticated caller | HTTP 404 (189ms); Body: {"detail":"Not Found"}... | Severity 3 (Medium) | Priority 2 (High) |
| DEF-TC-PAY-03 | TC-PAY-03 | Deliver unsigned Razorpay webhook payload | HTTP 400 Bad Request or 401 Unauthorized; webhook rejects unsigned callbacks | HTTP 500 (195ms); Body: {"detail":"Razorpay webhoo... | Severity 3 (Medium) | Priority 2 (High) |
| DEF-TC-REV-01 | TC-REV-01 | Fetch public event reviews for invalid event ID | HTTP 200 OK; returns empty reviews array [] without crashing | HTTP 404 (173ms); Body: {"detail":"Not Found"}... | Severity 3 (Medium) | Priority 2 (High) |
| DEF-TC-REV-03 | TC-REV-03 | Fetch AI review summary for non-existent event | HTTP 200 OK (with empty/null summary) or 404 Not Found; handles zero-review edge case | HTTP 404 (169ms); Body: {"detail":"Not Found"}... | Severity 3 (Medium) | Priority 2 (High) |
| DEF-TC-VRF-01 | TC-VRF-01 | Fetch organizer KYC checklist without authentication | HTTP 401 Unauthorized; manager verification routes require authenticated user | HTTP 422 (198ms); Body: {"detail":[{"type":"missin... | Severity 3 (Medium) | Priority 2 (High) |

---

### DEF-TC-BRW-11: Failure in TC-BRW-11
- **Test Scenario:** Fetch details with malformed non-UUID show ID string
- **Expected Specification:** HTTP 422 Unprocessable Entity or 400 Bad Request; strict UUID validation prevents SQL injection
- **Observed Output:** HTTP 404 (239ms); Body: {"detail":"Not found"}
- **Analysis:** Expected validation failure (HTTP 422/400) but received HTTP 404

### DEF-TC-AUT-06: Failure in TC-AUT-06
- **Test Scenario:** Session logout request without authentication
- **Expected Specification:** HTTP 401 Unauthorized; logout requires active token to revoke
- **Observed Output:** HTTP 200 (269ms); Body: {"status":"logged_out"}
- **Analysis:** Expected HTTP 401 Unauthorized but received HTTP 200

### DEF-TC-PAY-01: Failure in TC-PAY-01
- **Test Scenario:** Create Razorpay order without authentication
- **Expected Specification:** HTTP 401 Unauthorized; payment order creation requires customer token
- **Observed Output:** HTTP 404 (522ms); Body: {"detail":"Not Found"}
- **Analysis:** Expected HTTP 401 Unauthorized but received HTTP 404

### DEF-TC-PAY-02: Failure in TC-PAY-02
- **Test Scenario:** Verify payment signature without authentication
- **Expected Specification:** HTTP 401 Unauthorized; payment verification requires authenticated caller
- **Observed Output:** HTTP 404 (189ms); Body: {"detail":"Not Found"}
- **Analysis:** Expected HTTP 401 Unauthorized but received HTTP 404

### DEF-TC-PAY-03: Failure in TC-PAY-03
- **Test Scenario:** Deliver unsigned Razorpay webhook payload
- **Expected Specification:** HTTP 400 Bad Request or 401 Unauthorized; webhook rejects unsigned callbacks
- **Observed Output:** HTTP 500 (195ms); Body: {"detail":"Razorpay webhook secret not configured on server"}
- **Analysis:** Expected validation failure (HTTP 422/400) but received HTTP 500

### DEF-TC-REV-01: Failure in TC-REV-01
- **Test Scenario:** Fetch public event reviews for invalid event ID
- **Expected Specification:** HTTP 200 OK; returns empty reviews array [] without crashing
- **Observed Output:** HTTP 404 (173ms); Body: {"detail":"Not Found"}
- **Analysis:** Expected HTTP 200 but received HTTP 404

### DEF-TC-REV-03: Failure in TC-REV-03
- **Test Scenario:** Fetch AI review summary for non-existent event
- **Expected Specification:** HTTP 200 OK (with empty/null summary) or 404 Not Found; handles zero-review edge case
- **Observed Output:** HTTP 404 (169ms); Body: {"detail":"Not Found"}
- **Analysis:** Expected HTTP 200 but received HTTP 404

### DEF-TC-VRF-01: Failure in TC-VRF-01
- **Test Scenario:** Fetch organizer KYC checklist without authentication
- **Expected Specification:** HTTP 401 Unauthorized; manager verification routes require authenticated user
- **Observed Output:** HTTP 422 (198ms); Body: {"detail":[{"type":"missing","loc":["query","business_type"],"msg":"Field required","input":null}]}
- **Analysis:** Expected HTTP 401 Unauthorized but received HTTP 422

