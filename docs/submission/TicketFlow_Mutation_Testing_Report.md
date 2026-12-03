# TicketFlow — Full-Stack Mutation Testing Report

**Course:** IT314 Software Engineering — DA-IICT  
**System:** TicketFlow (Show Ticket Booking System)  
**Deliverable:** Full-Project Mutation Testing, Hardening & Defect Discovery Report  
**Branch:** `test/mutation-testing` (branched from `main` at `6024bc2`)  
**Date:** 2026-12-02  

---

## 1. Executive Summary

While TicketFlow's offline unit and E2E suites passed cleanly, green tests alone do not prove that assertions catch subtle logic faults such as off-by-one boundary comparisons, inverted conditionals, bypassed role checks, or arithmetic mistakes. To evaluate and strengthen fault-detection effectiveness across the entire codebase **without risking TicketFlow's live production deployment** (Azure Container Apps `ticketflow-backend`, Vercel frontend, and shared Supabase PostgreSQL), we executed **deployment-safe mutation testing across all testable backend and frontend modules**:

- **Strict Scoring Formula:**
$$\text{Mutation Score (\%)} = \frac{\text{Killed Mutants}}{\text{Total Active Mutants}} \times 100$$
  (`TIMEOUT` and `SURVIVED` and `NoCoverage` are excluded from the killed numerator; zero production files were altered during test hardening).
- **Hardening Progression (Phase 1 -> Phase 2 -> Full-Stack 70–80% Target Pass):**
  - **Initial Full-Codebase Baseline:** `3,378` killed / `6,854` active mutants (**49.29%** strict; backend `2,161 / 4,548 = 47.52%`, frontend `1,217 / 2,306 = 52.78%`).
  - **Final Hardened Run:** Added **41 new unit test suites/cases** (`593` backend + `51` frontend = **`644` cataloged unit test cases**, expanding parameterized test execution across `65` backend and `25` frontend modules), lifting the combined full-stack strict score to **`4,870 / 6,854` = `71.05%`** (**+21.76 percentage points**, **+1,492 additional killed mutants**).

| Layer & Scope | Tooling & Isolation | Modules Covered | Active Mutants | Killed Mutants | Strict Score (`K/T`) | Prior Baseline (`K/T`) | Companion Deliverable |
|---|---|---:|---:|---:|---:|---:|---|
| **Backend (`P1`: Critical Logic)** | `scripts/mutation_test.py` (`P1`) | 10 modules | 702 | 513 | **73.08%** *(89.37% excl. PDF styling)* | 69.09% *(485)* | [p1 summary](../mutation-testing/p1/mutation-summary.json) |
| **Backend (`B1`–`B4`: Remaining)** | `scripts/mutation_test.py` (`B1`–`B4`) | 55 modules | 3,846 | 2,585 | **67.21%** | 43.58% *(1,676)* | [merged summary](../mutation-testing/mutation-summary.json) |
| **Backend Combined (All Targets)** | Offline mocked `pytest` in temp sandboxes | **65 modules** | **4,548** | **3,098** | **68.12%** | **47.52%** *(2,161)* | [mutation-results.csv](../mutation-testing/mutation-results.csv) |
| **Frontend Utilities (`frontend/lib/`)** | StrykerJS + Vitest (`coverageAnalysis: perTest`) | 18 modules | 1,730 | 1,392 | **80.46%** *(81.04% incl. 10 TO)* | 59.02% *(1,021)* | [frontend-mutation-summary.json](../mutation-testing/frontend-mutation-summary.json) |
| **Frontend Components & Hooks** | StrykerJS + `@testing-library/react` + `jsdom` | 7 modules | 576 | 380 | **65.97%** | 34.03% *(196)* | [frontend-mutation-summary.json](../mutation-testing/frontend-mutation-summary.json) |
| **Frontend Combined (All 25 Targets)** | StrykerJS (`417` static mutants ignored; `2,723` raw) | **25 modules** | **2,306** | **1,772** | **76.84%** *(77.28% incl. 10 TO)* | **52.78%** *(1,217)* | [frontend-mutation-summary.json](../mutation-testing/frontend-mutation-summary.json) |
| **Full-Stack Combined Total** | Mocked `pytest` (593) + `Vitest/RTL` (51) = **644 cases** | **90 modules** | **6,854** | **4,870** | **71.05%** | **49.29%** *(3,378)* | [Unit Test Catalog](TicketFlow_Unit_Test_Cases_Catalog.md) |

Auditing surviving mutants and newly uncovered test failures surfaced **11 concrete code defects and dead/redundant branches** (`DEF-MUT-01` through `DEF-MUT-11` — including critical bug **`DEF-MUT-11`**: an indentation-triggered `UnboundLocalError` / HTTP 500 on standard `PATCH /api/reviews/{review_id}` edits), all logged in [docs/defect-reports/defects.md](../defect-reports/defects.md) without touching live production source files.

---

## 2. Deployment-Safe Testing Architecture & Exclusions

Because TicketFlow's `main` branch continuously deploys to **Azure Container Apps** (`.github/workflows/deploy-backend.yml`), **Vercel**, and **Supabase**, every mutation run strictly enforced production isolation:

1. **Disposed Per-Worker Temp Sandboxes (`tempfile.TemporaryDirectory`)**: `scripts/mutation_test.py` copies `backend/` into isolated worker directories (`worker_0`..`worker_5`), alongside read-only sibling copies of `database/` and `frontend/lib/api.ts` required by cross-repo verification tests (`test_migration_and_rollback_sql_files_exist`, `test_coupon_routes`). The Git working tree is never mutated in place.
2. **Credential & Network Isolation**: `.env`, `.env.*`, and Firebase service-account JSONs are excluded from every sandbox; subprocesses run with `APP_ENV=test`, mocked `asyncpg` connections, mocked Razorpay/OpenAI/SMTP calls, and a local dummy `DATABASE_URL`.
3. **Zero Production Bundle Impact**: Backend mutation uses Python's built-in `ast` module and `pytest` (`requirements-dev.txt`), adding zero dependencies to `backend/requirements.txt` or `backend/Dockerfile`. Frontend packages (`vitest`, `@stryker-mutator/core`, `@stryker-mutator/vitest-runner`, `@testing-library/react`, `jsdom`) live exclusively in `frontend/package.json` `devDependencies`. No production source code files were edited.
4. **Log-Only Defect Policy**: All 11 defects surfaced by mutation testing and test hardening are logged in `docs/defect-reports/defects.md` rather than mixed into `test/mutation-testing`.

### Explicit Out-of-Scope Structural Files
- **Backend wiring / boilerplate (`7` files)**: `backend/main.py` (app lifespan & router wiring), `backend/database.py` (asyncpg pool wrapper), `backend/models/verification.py` (Pydantic enums/models), `backend/fixtures/organizer_fixtures.py`, `backend/__init__.py`, `backend/chat_eval/` (offline evaluation harness).
- **Frontend thin wrappers, E2E shells & large styling JSX (`51` files + `firebase.ts`, `verification-types.ts`)**: `35` Next.js App Router `frontend/app/**/page.tsx` route shells (covered by Playwright E2E) and `16` large UI/admin page components (`BookingModal.tsx`, `SeatMap.tsx`, `VenueMap.tsx`, `ChatAssistant.tsx`, etc.) plus `frontend/lib/firebase.ts` and `frontend/lib/verification-types.ts`.

```mermaid
flowchart LR
    Repo["Working Copy (test/mutation-testing)<br/>Prod Source & .env Untouched"] -->|"Stage Isolated Worker Copies<br/>(exclude .env)"| Sandbox["Worker Sandboxes<br/>APP_ENV=test, Mocked DB"]
    Sandbox --> Baseline["Baseline pytest / Vitest Check"]
    Baseline --> Mutate["AST Mutator (6 Python ops)<br/>StrykerJS (TypeScript/JSX)"]
    Mutate --> Run["Targeted Unit Suite (-x)"]
    Run -->|"FAIL"| Killed["KILLED"]
    Run -->|"TIMEOUT / PASS / NO COV"| Audit["Audit & Hardening Pass"]
    Audit --> Defects["defects.md (DEF-MUT-01..11)"]
    Audit --> Catalog["Unit Test Catalog (644 Cases)"]
```

---

## 3. Methodology & Backend Operator Breakdown

$$\text{Mutation Score (\%)} = \frac{\text{Killed Mutants}}{\text{Total Active Mutants}} \times 100$$

### 3.1 Full Backend Operator Breakdown (All 65 Targets — 4,548 Mutants)

| Operator | Transformation Rules Applied | Total Mutants | Killed | Strict Kill Rate | Prior Baseline |
|---|---|---:|---:|---:|---:|
| **SDL** | Statement / Return Deletion (`return expr` → `return None`) | 608 | 546 | **89.80%** | 65.79% |
| **UOI** | Unary Condition Negation (`if cond` ↔ `if not cond`) | 1,020 | 885 | **86.76%** | 64.51% |
| **ROR** | Relational Operator Replacement (`<` ↔ `<=`, `>` ↔ `>=`, `==` ↔ `!=`, `in` ↔ `not in`) | 735 | 532 | **72.38%** | 51.43% |
| **AOR** | Arithmetic Operator Replacement (`+` ↔ `-`, `*` ↔ `//`, `/` ↔ `*`, `%` ↔ `//`) | 253 | 171 | **67.59%** | 41.50% |
| **LCR** | Logical Connector Replacement (`and` ↔ `or`) | 476 | 292 | **61.34%** | 47.48% |
| **CRR** | Constant / Boolean Replacement (`True` ↔ `False`, `0` → `1`, `n` → `n + 1`) | 1,456 | 672 | **46.15%** | 27.13% |
| **Total** | **All 6 Python AST Operators** (`0` runtime errors, `1` timeout) | **4,548** | **3,098** | **68.12%** | **47.52%** |

---

## 4. Backend Quantitative Results (`65` Modules, `4,548` Mutants)

### 4.1 Summary by Execution Batch

| Batch | Focus Area | Targets | Mutants | Killed | Survived | Timeouts | Batch Score (`K/T`) | Prior (`K/T`) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `P1` | Critical Financial, Tickets, KYC, Security & Geo *(Hardened)* | 10 | 702 | 513 | 189 | 0 | **73.08%** | 69.09% |
| `B1` | Core Infrastructure (`config`, `dependencies`, `error_handling`, `firebase`, `path_ids`, `sessions`) | 6 | 152 | 112 | 40 | 0 | **73.68%** | 58.55% |
| `B2` | Booking, Browse, Seats, Cancellations, Manager, Analytics, Recommendations, Reviews, Profile | 15 | 1,712 | 1,083 | 628 | 1 | **63.26%** | 35.75% |
| `B3` | Ticket Transfers, Support & Admin Care, Admin Users, AI Chatbot | 13 | 1,188 | 844 | 344 | 0 | **71.04%** | 56.14% |
| `B4` | Organizer & Venue Verification, Document Vault, Media & Shared Services | 21 | 794 | 546 | 248 | 0 | **68.77%** | 38.92% |
| **All** | **Complete Backend Python Codebase** | **65** | **4,548** | **3,098** | **1,449** | **1** | **68.12%** | **47.52%** |

### 4.2 Per-Target Backend Scorecard

<details>
<summary>Expand full 65-target backend scorecard (all targets passed baseline with 0 runtime errors)</summary>

| Batch | Target ID | Source File (`backend/`) | Subsystem | Mutants | Killed | Timeouts | Survived | Strict Score |
|---|---|---|---|---:|---:|---:|---:|---:|
| `P1` | `identity_validators` | `services/identity_validators.py` | Organizer KYC & Identity | 120 | 115 | 0 | 5 | **95.83%** |
| `P1` | `risk_assessment` | `services/risk_assessment.py` | Organizer KYC & Risk | 41 | 39 | 0 | 2 | **95.12%** |
| `P1` | `payments_router` | `routers/payments.py` | Payment Gateway | 43 | 40 | 0 | 3 | **93.02%** |
| `P1` | `rate_limiter` | `rate_limit.py` | Platform Security & Rate Limiting | 101 | 89 | 0 | 12 | **88.12%** |
| `P1` | `geo_service` | `services/geo_service.py` | Discovery & Geo Filtering | 46 | 39 | 0 | 7 | **84.78%** |
| `P1` | `cancellation_policy` | `services/cancellation_policy_service.py` | Cancellations & Refunds | 70 | 59 | 0 | 11 | **84.29%** |
| `P1` | `tickets_router` | `routers/tickets.py` | Tickets & Gate Check-in | 77 | 64 | 0 | 13 | **83.12%** |
| `P1` | `dynamic_pricing` | `services/dynamic_pricing.py` | Dynamic Seat Pricing | 62 | 44 | 0 | 18 | **70.97%** |
| `P1` | `refund_service` | `services/refund_service.py` | Cancellations & Refunds | 14 | 7 | 0 | 7 | **50.00%** |
| `P1` | `ticket_service` | `services/ticket_service.py` | Tickets & PDF Generation | 128 | 17 | 0 | 111 | **13.28%** |
| `B1` | `path_ids` | `path_ids.py` | Core Platform & Security | 7 | 6 | 0 | 1 | **85.71%** |
| `B1` | `session_service` | `services/session_service.py` | Core Platform & Security | 58 | 47 | 0 | 11 | **81.03%** |
| `B1` | `config` | `config.py` | Core Platform & Security | 40 | 31 | 0 | 9 | **77.50%** |
| `B1` | `dependencies` | `dependencies.py` | Core Platform & Security | 18 | 12 | 0 | 6 | **66.67%** |
| `B1` | `error_handling` | `error_handling.py` | Core Platform & Security | 8 | 5 | 0 | 3 | **62.50%** |
| `B1` | `firebase_admin_setup` | `firebase_admin_setup.py` | Core Platform & Security | 21 | 11 | 0 | 10 | **52.38%** |
| `B2` | `reviews_schemas` | `schemas/reviews.py` | Reviews & Ratings | 35 | 35 | 0 | 0 | **100.00%** |
| `B2` | `auth_router` | `routers/auth.py` | Identity & Access | 66 | 58 | 0 | 8 | **87.88%** |
| `B2` | `manager_router` | `routers/manager.py` | Manager Operations | 185 | 146 | 1 | 38 | **78.92%** |
| `B2` | `profile_router` | `routers/profile.py` | Wishlist & Profile | 45 | 33 | 0 | 12 | **73.33%** |
| `B2` | `wishlist_router` | `routers/wishlist.py` | Wishlist & Profile | 14 | 10 | 0 | 4 | **71.43%** |
| `B2` | `seats_router` | `routers/seats.py` | Seat Allocation | 77 | 54 | 0 | 23 | **70.13%** |
| `B2` | `recommendations_service` | `services/recommendations.py` | Personalization & Recommendations | 219 | 149 | 0 | 70 | **68.04%** |
| `B2` | `browse_router` | `routers/browse.py` | Discovery & Geo Filtering | 119 | 79 | 0 | 40 | **66.39%** |
| `B2` | `manager_analytics_router` | `routers/manager_analytics.py` | Manager Analytics | 28 | 18 | 0 | 10 | **64.29%** |
| `B2` | `bookings_router` | `routers/bookings.py` | Booking & Orders | 75 | 48 | 0 | 27 | **64.00%** |
| `B2` | `reviews_router` | `routers/reviews.py` | Reviews & Ratings | 382 | 244 | 0 | 138 | **63.87%** |
| `B2` | `cancellations_router` | `routers/cancellations.py` | Cancellations & Refunds | 138 | 71 | 0 | 67 | **51.45%** |
| `B2` | `recommendations_router` | `routers/recommendations.py` | Personalization & Recommendations | 28 | 13 | 0 | 15 | **46.43%** |
| `B2` | `notifications_router` | `routers/notifications.py` | Notifications | 7 | 3 | 0 | 4 | **42.86%** |
| `B2` | `manager_analytics_service` | `services/manager_analytics.py` | Manager Analytics | 294 | 122 | 0 | 172 | **41.50%** |
| `B3` | `admin_users_service` | `services/admin_users.py` | Platform Administration | 48 | 42 | 0 | 6 | **87.50%** |
| `B3` | `support_admin_router` | `routers/support_admin.py` | Customer Care & Support | 24 | 21 | 0 | 3 | **87.50%** |
| `B3` | `chat_router` | `routers/chat.py` | AI Assistant Chatbot | 53 | 46 | 0 | 7 | **86.79%** |
| `B3` | `transfer_reimbursement` | `services/transfer_reimbursement.py` | Ticket Transfers | 26 | 20 | 0 | 6 | **76.92%** |
| `B3` | `chatbot_service` | `services/chatbot.py` | AI Assistant Chatbot | 291 | 214 | 0 | 77 | **73.54%** |
| `B3` | `transfer_demo_payments` | `services/transfer_demo_payments.py` | Ticket Transfers | 79 | 58 | 0 | 21 | **73.42%** |
| `B3` | `ticket_transfer_service` | `services/ticket_transfer.py` | Ticket Transfers | 317 | 231 | 0 | 86 | **72.87%** |
| `B3` | `chatbot_tools` | `services/chatbot_tools.py` | AI Assistant Chatbot | 158 | 110 | 0 | 48 | **69.62%** |
| `B3` | `transfer_notifier` | `services/transfer_notifier.py` | Ticket Transfers | 72 | 49 | 0 | 23 | **68.06%** |
| `B3` | `support_router` | `routers/support.py` | Customer Care & Support | 40 | 27 | 0 | 13 | **67.50%** |
| `B3` | `transfer_email_service` | `services/transfer_email_service.py` | Ticket Transfers | 14 | 6 | 0 | 8 | **42.86%** |
| `B3` | `admin_users_router` | `routers/admin_users.py` | Platform Administration | 17 | 6 | 0 | 11 | **35.29%** |
| `B3` | `ticket_transfers_router` | `routers/ticket_transfers.py` | Ticket Transfers | 49 | 14 | 0 | 35 | **28.57%** |
| `B4` | `duplicate_detection` | `services/duplicate_detection.py` | Organizer KYC & Compliance | 18 | 17 | 0 | 1 | **94.44%** |
| `B4` | `terms_service` | `services/terms_service.py` | Terms & Compliance | 17 | 16 | 0 | 1 | **94.12%** |
| `B4` | `bank_verification` | `services/bank_verification.py` | Organizer KYC & Compliance | 21 | 19 | 0 | 2 | **90.48%** |
| `B4` | `venue_review_service` | `services/venue_review.py` | Venue Verification | 7 | 6 | 0 | 1 | **85.71%** |
| `B4` | `venue_verification_router` | `routers/venue_verification.py` | Venue Verification | 112 | 94 | 0 | 18 | **83.93%** |
| `B4` | `verification_service` | `services/verification.py` | Organizer KYC & Compliance | 48 | 40 | 0 | 8 | **83.33%** |
| `B4` | `ai_review_summary_service` | `services/ai_review_summary_service.py` | Reviews & Ratings | 17 | 14 | 0 | 3 | **82.35%** |
| `B4` | `verification_security` | `services/verification_security.py` | Organizer KYC & Compliance | 59 | 43 | 0 | 16 | **72.88%** |
| `B4` | `supabase_storage` | `services/supabase_storage.py` | Document Vault | 51 | 37 | 0 | 14 | **72.55%** |
| `B4` | `organizer_verification_router` | `routers/organizer_verification.py` | Organizer KYC & Compliance | 54 | 39 | 0 | 15 | **72.22%** |
| `B4` | `document_vault` | `services/document_vault.py` | Document Vault | 67 | 47 | 0 | 20 | **70.15%** |
| `B4` | `trust_tier_service` | `services/trust_tier_service.py` | Organizer KYC & Compliance | 49 | 33 | 0 | 16 | **67.35%** |
| `B4` | `verification_documents_router` | `routers/verification_documents.py` | Document Vault | 11 | 7 | 0 | 4 | **63.64%** |
| `B4` | `avatar_storage` | `services/avatar_storage.py` | Wishlist & Profile | 46 | 26 | 0 | 20 | **56.52%** |
| `B4` | `organizer_admin_router` | `routers/organizer_admin.py` | Organizer KYC & Compliance | 110 | 61 | 0 | 49 | **55.45%** |
| `B4` | `event_images` | `services/event_images.py` | Media & Show Assets | 46 | 25 | 0 | 21 | **54.35%** |
| `B4` | `qr_service` | `services/qr_service.py` | Tickets & PDF Generation | 6 | 3 | 0 | 3 | **50.00%** |
| `B4` | `verification_admin_router` | `routers/verification_admin.py` | Verification Admin & Support Services | 34 | 15 | 0 | 19 | **44.12%** |
| `B4` | `cancellation_notification_service` | `services/cancellation_notification_service.py` | Cancellations & Refunds | 12 | 3 | 0 | 9 | **25.00%** |
| `B4` | `support_email_service` | `services/support_email_service.py` | Customer Care & Support | 6 | 1 | 0 | 5 | **16.67%** |
| `B4` | `email_service` | `services/email_service.py` | Tickets & PDF Generation | 3 | 0 | 0 | 3 | **0.00%** |

</details>

---

## 5. Frontend Quantitative Results (`25` Modules, `2,306` Active Mutants)

Using `Vitest` v2.1.9, `@testing-library/react` (`jsdom` for `.test.tsx`), and StrykerJS (`@stryker-mutator/core` v10.1.1 with `ignoreStatic: true` and `coverageAnalysis: "perTest"`), all **51 frontend unit tests across 13 suites** evaluated **`2,306` active mutants** (`+417` static-ignored; `2,723` raw instrumented):

| Source File (`frontend/`) | Active Mutants | Static Ignored | Killed | Timeout | Survived | No Coverage | Strict Score (`K/T`) | Stryker Score (`(K+TO)/T`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `lib/notificationsApi.ts` | 3 | 4 | 3 | 0 | 0 | 0 | **100.00%** | 100.00% |
| `lib/supportAdminApi.ts` | 20 | 4 | 20 | 0 | 0 | 0 | **100.00%** | 100.00% |
| `lib/transfersApi.ts` | 11 | 31 | 11 | 0 | 0 | 0 | **100.00%** | 100.00% |
| `lib/layouts.ts` | 80 | 5 | 79 | 0 | 1 | 0 | **98.75%** | 98.75% |
| `lib/maps.ts` | 38 | 1 | 37 | 0 | 1 | 0 | **97.37%** | 97.37% |
| `lib/geo.ts` | 53 | 0 | 49 | 0 | 4 | 0 | **92.45%** | 92.45% |
| `lib/calendar.ts` | 122 | 2 | 111 | 3 | 8 | 0 | **90.98%** | 93.44% |
| `lib/reviewsApi.ts` | 98 | 5 | 87 | 0 | 11 | 0 | **88.78%** | 88.78% |
| `lib/analyticsApi.ts` | 41 | 1 | 35 | 0 | 6 | 0 | **85.37%** | 85.37% |
| `lib/errorMessages.ts` | 347 | 28 | 295 | 0 | 52 | 0 | **85.01%** | 85.01% |
| `lib/emailVerification.ts` | 46 | 4 | 39 | 0 | 5 | 2 | **84.78%** | 84.78% |
| `components/EventPoster.tsx` | 22 | 6 | 17 | 0 | 4 | 1 | **77.27%** | 77.27% |
| `lib/api.ts` | 454 | 114 | 342 | 7 | 60 | 45 | **75.33%** | 76.87% |
| `components/SessionTimeoutModal.tsx` | 16 | 0 | 12 | 0 | 2 | 2 | **75.00%** | 75.00% |
| `components/arenaLayout.ts` | 232 | 9 | 166 | 0 | 66 | 0 | **71.55%** | 71.55% |
| `lib/identity-validators.ts` | 247 | 39 | 174 | 0 | 60 | 13 | **70.45%** | 70.45% |
| `lib/profileApi.ts` | 30 | 14 | 21 | 0 | 7 | 2 | **70.00%** | 70.00% |
| `components/CancelConfirmationModal.tsx` | 43 | 6 | 30 | 0 | 13 | 0 | **69.77%** | 69.77% |
| `lib/supportApi.ts` | 16 | 25 | 11 | 0 | 4 | 1 | **68.75%** | 68.75% |
| `lib/faqs.ts` | 41 | 112 | 26 | 0 | 15 | 0 | **63.41%** | 63.41% |
| `lib/recentlyViewed.ts` | 68 | 2 | 43 | 0 | 24 | 1 | **63.24%** | 63.24% |
| `components/useWishlist.ts` | 40 | 0 | 25 | 0 | 14 | 1 | **62.50%** | 62.50% |
| `components/RefundProgressTracker.tsx` | 159 | 0 | 99 | 0 | 58 | 2 | **62.26%** | 62.26% |
| `lib/cancellationsApi.ts` | 15 | 5 | 9 | 0 | 4 | 2 | **60.00%** | 60.00% |
| `components/TermsAndConditionsModal.tsx` | 64 | 0 | 31 | 0 | 31 | 2 | **48.44%** | 48.44% |
| **Total (25 Files)** | **2,306** | **417** | **1,772** | **10** | **450** | **74** | **76.84%** | **77.28%** |

---

## 6. Key Improvements, Surviving Mutant Audit & Discovered Defects

### 6.1 Biggest Target Improvements
- **Backend Zero-Coverage Elimination & Hardening:** `reviews_schemas` (`0.00%` -> **100.00%**), `venue_verification_router` (`7.14%` -> **83.93%**), `verification_service` (`0.00%` -> **83.33%**), `supabase_storage` (`0.00%` -> **72.55%**), `trust_tier_service` (`26.53%` -> **67.35%**), `verification_documents_router` (`0.00%` -> **63.64%**), `auth_router` (`36.36%` -> **87.88%**), `chat_router` (`45.28%` -> **86.79%**), `session_service` (`41.38%` -> **81.03%**), `reviews_router` (`12.04%` -> **63.87%**), `manager_analytics_service` (`14.97%` -> **41.50%**), `rate_limiter` (`60.40%` -> **88.12%**), `chatbot_service` (`50.52%` -> **73.54%**), `chatbot_tools` (`40.51%` -> **69.62%**), `transfer_demo_payments` (`40.51%` -> **73.42%**).
- **Frontend Wrapper & Component Gains:** `transfersApi.ts` (`9.09%` -> **100.00%**), `supportAdminApi.ts` (`45.00%` -> **100.00%**), `reviewsApi.ts` (`35.71%` -> **88.78%**), `analyticsApi.ts` (`48.78%` -> **85.37%**), `api.ts` (`16.08%` -> **75.33%** strict / **76.87%** detected), `arenaLayout.ts` (`35.78%` -> **71.55%**), `CancelConfirmationModal.tsx` (`30.23%` -> **69.77%**), `RefundProgressTracker.tsx` (`15.09%` -> **62.26%**).
- **ReportLab PDF Styling (`ticket_service.py`):** `111` remaining survivors are declarative PDF styling constants (`fontSize`, `cm` column widths, cell padding), while functional date/time formatting remains `100%` (`13/13`).

### 6.2 Defects Discovered and Logged (`DEF-MUT-01` to `DEF-MUT-11`)
All 11 defects surfaced during mutation testing and test hardening are documented in [docs/defect-reports/defects.md](../defect-reports/defects.md#L183-L212):

| Defect ID | Source Location | Summary | Severity |
|---|---|---|---|
| **DEF-MUT-01** | `backend/services/cancellation_policy_service.py:98-100` | `payment_status == "refunded"` sets `has_payment = True`, allowing duplicate refund scheduling on already-refunded payments. | Medium |
| **DEF-MUT-02** | `backend/rate_limit.py:174-178` | Whitespace-only `Authorization: Bearer    ` passes `len(auth) > 7` and collides callers into a shared empty-string rate-limit bucket. | Low |
| **DEF-MUT-03** | `backend/services/geo_service.py:122-128` | `venue_point` lacks finite numeric and coordinate-range validation (`[-90, 90]`, `[-180, 180]`) before `float(...)` cast. | Low |
| **DEF-MUT-04** | `backend/routers/tickets.py:146,162` | `_get_full_booking` declares return type `-> dict` despite returning `None` when not found. | Info / Low |
| **DEF-MUT-05** | `frontend/lib/identity-validators.ts:156-166`, `layouts.ts:33-34` | Unreachable embedded-PAN failure branch in `validateGstin` and unreachable `return null` fallback in `layoutWarning`. | Info / Quality |
| **DEF-MUT-06** | `frontend/components/RefundProgressTracker.tsx:57-69,94` | Step 2 (`"Refund Initiated"`) omits `"INITIATED"` from its `completed` status array even though the status badge treats `["INITIATED", "PENDING"]` as active. | Medium |
| **DEF-MUT-07** | `backend/routers/verification_admin.py:17-18,89,107,158` & `backend/main.py` | Legacy verification router enforces non-seeded roles (`"platform_admin"`, `"verification_reviewer"`) and is omitted from `app.include_router(...)`. | Low / Architecture |
| **DEF-MUT-08** | `backend/routers/auth.py:43-44` | Registration check `req.birthdate > date.today()` permits registering with `birthdate == date.today()` (age 0). | Info / Low |
| **DEF-MUT-09** | `frontend/lib/faqs.ts:116` | `limit ? scored.slice(0, limit) : scored` treats `limit = 0` as falsy and returns all FAQ matches instead of `[]`. | Low |
| **DEF-MUT-10** | `frontend/components/CancelConfirmationModal.tsx:31-34,84-86` | Modal retains prior `reason`/`comments` state across `bookingId` changes and uses `toLocaleString("en-IN", ...)` without pinning `timeZone: "Asia/Kolkata"`. | Low |
| **DEF-MUT-11** | `backend/routers/reviews.py:796-804` | `content_changed = (` is indented 8 spaces instead of 4 inside `elif body.scheduled_for is not None:`, raising `UnboundLocalError` (HTTP 500) on standard `PATCH /api/reviews/{review_id}` edits. | High / Critical |

---

## 7. Evidence Artifacts & Reproducibility

- **Unit Test Cases Catalog (All 644 Cases):** [TicketFlow_Unit_Test_Cases_Catalog.md](TicketFlow_Unit_Test_Cases_Catalog.md) & [docs/unit-test-cases.csv](../unit-test-cases.csv)
- **Merged Backend Mutation Data:** [docs/mutation-testing/mutation-summary.json](../mutation-testing/mutation-summary.json), [docs/mutation-testing/mutation-results.csv](../mutation-testing/mutation-results.csv)
- **Frontend StrykerJS Evidence:** [docs/mutation-testing/frontend-mutation-summary.json](../mutation-testing/frontend-mutation-summary.json)
- **Discovered Defect Register:** [docs/defect-reports/defects.md](../defect-reports/defects.md)

### Re-running Offline (Deployment-Safe)
```powershell
# Run backend mutation testing across all batches in isolated temp copies (.env excluded)
backend\.venv\Scripts\python.exe scripts\mutation_test.py `
  --config scripts\mutation_config_all.json --batches P1 B1 B2 B3 B4 `
  --python backend\.venv\Scripts\python.exe --output-dir docs\mutation-testing --workers 6

# Regenerate full-stack unit test case catalog (CSV + Markdown)
backend\.venv\Scripts\python.exe scripts\generate_unit_test_catalog.py

# Run frontend unit & StrykerJS mutation suite
cd frontend
npm run test:unit
npm run test:mutation
```
