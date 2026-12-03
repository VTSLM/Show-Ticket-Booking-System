# Design evidence for NFRs without a runtime number

Source: GitHub `VTSLM/Show-Ticket-Booking-System`, `main` @ `0b240d2` (3 Dec 2026). Compiled 03 Dec 2026, 03:25 IST.
Supporting files: `design-pytest-coverage.txt` (unit tests + coverage), `design-coverage-html.zip` (open `covhtml/index.html`).

| NFR | Requirement | Evidence | Verdict |
|---|---|---|---|
| TH-8, CO-10, CR-20 | Modular, maintainable; new features or event types without major changes | Backend split into 27 routers (HTTP), 48 services (logic) and Pydantic schemas; frontend calls the API only through `frontend/lib/api.ts`; 48 ordered SQL migrations (`database/migrations/`); 971 unit tests; CI on every PR (tests, lint, migrations on Postgres 16, CodeQL, secret scan). Latest CI on main: success (run 46933575508). | Met |
| TH-2 | No unintended data loss | 101 foreign keys in `database/schema.sql`; Supabase daily backups (T15) | Met (with T15) |
| RU-2, CO-7, CO-14 | No double booking, handled at the database level | Seat lock is one atomic `UPDATE show_seats ... WHERE status='available' OR expired lock` (`backend/routers/seats.py`, lines 352-357): only one request can change a seat, the other gets `UPDATE 0` and HTTP 409. Unique constraints `show_seats (show_id, seat_id)` and `booking_seats (booking_id, show_seat_id)`. Runtime race test: T4. | Met in design (T4 confirms live) |
| AD-12, TH-4 | Permissions enforced on every admin and manager operation | `require_role()` in `backend/dependencies.py`; every manager route uses `MANAGER_ROLES = require_role("manager", "admin")` (`routers/manager.py`); admin routers use admin role checks; ownership checks per organisation (#129). Live check: T7 (all 401). | Met |
| PG-2 | Replay protection on gateway callbacks | Razorpay signature verified with HMAC-SHA256 and `hmac.compare_digest` (`routers/payments.py`, ~line 291), order and ownership rechecked before confirming; webhooks processed and recovered (#243). No timestamp or nonce check. | Partial |
| PG-4 | Payment status within a 15-30 s timeout | Gateway calls use `timeout=10` seconds (`routers/payments.py`, line 167), inside the required window | Met |
| CR-16 | Edit history never lost | `review_versions` table (`database/schema.sql`), version list and revert endpoints (`routers/reviews.py`: `list_review_versions`, `revert_review_version`) | Met |
| CR-17 | Aggregate critic score recalculates correctly | The score is not stored: it is computed on every request with `ROUND(AVG(r.rating), 1) AS average_critic_score` (`backend/routers/reviews.py`, line 758), so it always reflects the current ratings. No dedicated unit test for the average itself. Live check: T24. | Met in design |
| AD-11, CR-14 | Scales without changing workflows | Stateless API in a container (Azure Container Apps can add replicas), connection pooling (#250), indexed queries; load behaviour: T12 | Met in design (T12 measures) |

Coverage note: line coverage of the backend application code (tests excluded) is 71% (9,097 statements). The overall figure printed by pytest-cov (82%) includes the test files themselves, so 71% is the honest number to report.
