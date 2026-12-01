# TicketFlow — Full-Stack Mutation Testing Report

**Course:** IT314 Software Engineering — DA-IICT  
**System:** TicketFlow (Show Ticket Booking System)  
**Deliverable:** Full-Project Mutation Testing, Survivor Audit & Defect Discovery Report  
**Branch:** `test/mutation-testing` (branched from `main` at `6024bc2`)  
**Date:** 2026-12-01  

---

## 1. Executive Summary

While TicketFlow's offline unit and E2E suites passed cleanly, green tests alone do not prove that assertions catch subtle logic faults such as off-by-one boundary comparisons, inverted conditionals, bypassed role checks, or arithmetic mistakes. To evaluate fault-detection effectiveness across the entire codebase **without risking TicketFlow's live production deployment** (Azure Container Apps `ticketflow-backend`, Vercel frontend, and shared Supabase PostgreSQL), we executed **deployment-safe mutation testing across all testable backend and frontend modules**:

- **Phase 1 (Deep Hardening — Critical Business Logic):** Targeted `10` core backend modules (`702` mutants) and `6` core frontend utility libraries (`962` mutants), strengthening assertions to raise kill rates from **50.00% → 69.09%** (**81.94%** excluding ReportLab PDF styling) on the backend and **59.67% → 83.99%** on the frontend.
- **Phase 2 (Full-Codebase Expansion + React Components & Untested Modules):** Added `10` new mocked tests covering `11` previously untested backend modules, added `7` new Vitest + React Testing Library (`jsdom`) suites covering `12` additional `frontend/lib/*` modules plus `7` `frontend/components/*` files, and scaled execution across **all `65` backend Python modules (`4,548` AST mutants)** and **`25` frontend TS/TSX modules (`2,306` active StrykerJS mutants; `2,723` total including `417` static literals)**.

| Layer & Scope | Tooling & Isolation | Modules Covered | Active Mutants | Killed + Timeout | Mutation Score | Companion Deliverable |
|---|---|---:|---:|---:|---:|---|
| **Backend Phase 1 (Hardened)** | `scripts/mutation_test.py` (`P1`) | 10 critical modules | 702 | 485 | **69.09%** *(81.94% excl. PDF styling)* | [baseline vs hardened JSON](../mutation-testing/mutation-summary.json) |
| **Backend Phase 2 (Remaining `B1`–`B4`)** | `scripts/mutation_test.py` (`B1`–`B4`) | 55 routers, services, schemas | 3,846 | 1,677 | **43.60%** | [batch outputs](../mutation-testing/batches/) |
| **Backend Combined (All Targets)** | Offline mocked `pytest` in temp sandboxes | **65 modules** | **4,548** | **2,162** | **47.54%** | [mutation-results.csv](../mutation-testing/mutation-results.csv) |
| **Frontend Utilities (`frontend/lib/`)** | StrykerJS + Vitest (`coverageAnalysis: perTest`) | 18 library modules | 1,730 | 1,024 | **59.19%** *(77.17% covered)* | [frontend-mutation-summary.json](../mutation-testing/frontend-mutation-summary.json) |
| **Frontend Components & Hooks** | StrykerJS + `@testing-library/react` + `jsdom` | 7 React components & hooks | 576 | 196 | **34.03%** *(39.20% covered)* | [frontend-mutation-summary.json](../mutation-testing/frontend-mutation-summary.json) |
| **Frontend Combined (All 25 Targets)** | StrykerJS (417 static mutants ignored) | **25 modules** | **2,306** | **1,220** | **52.91%** *(66.78% covered)* | [frontend-mutation-summary.json](../mutation-testing/frontend-mutation-summary.json) |
| **Full-Stack Total** | Mocked `pytest` (556) + `Vitest/RTL` (47) = **603 unit tests** | **90 modules** | **6,854** | **3,382** | **49.34%** | [Unit Test Catalog](TicketFlow_Unit_Test_Cases_Catalog.md) |

Auditing surviving mutants across both phases exposed **10 concrete code defects and dead/redundant branches** (`DEF-MUT-01` through `DEF-MUT-10`), all logged in [docs/defect-reports/defects.md](../defect-reports/defects.md) without touching live production source files.

---

## 2. Deployment-Safe Testing Architecture & Exclusions

Because TicketFlow's `main` branch continuously deploys to **Azure Container Apps** (`.github/workflows/deploy-backend.yml`), **Vercel**, and **Supabase**, every mutation run strictly enforced production isolation:

1. **Disposed Per-Worker Temp Sandboxes (`tempfile.TemporaryDirectory`)**: `scripts/mutation_test.py` copies `backend/` into isolated worker directories (`worker_0`..`worker_5`), alongside read-only sibling copies of `database/` and `frontend/lib/api.ts` required by cross-repo verification tests (`test_migration_and_rollback_sql_files_exist`, `test_coupon_routes`). The Git working tree is never mutated in place.
2. **Credential & Network Isolation**: `.env`, `.env.*`, and Firebase service-account JSONs are excluded from every sandbox; subprocesses run with `APP_ENV=test`, mocked `asyncpg` connections, mocked Razorpay/OpenAI/SMTP calls, and a local dummy `DATABASE_URL`.
3. **Zero Production Bundle Impact**: Backend mutation uses Python's built-in `ast` module and `pytest` (`requirements-dev.txt`), adding zero dependencies to `backend/requirements.txt` or `backend/Dockerfile`. Frontend packages (`vitest`, `@stryker-mutator/core`, `@stryker-mutator/vitest-runner`, `@testing-library/react`, `jsdom`) live exclusively in `frontend/package.json` `devDependencies`.
4. **Log-Only Defect Policy**: All 10 defects surfaced by surviving mutants are logged in `docs/defect-reports/defects.md` rather than mixed into `test/mutation-testing`.

### Explicit Out-of-Scope Structural Files
- **Backend wiring / boilerplate (`7` files)**: `backend/main.py` (app lifespan & router wiring), `backend/database.py` (asyncpg pool wrapper), `backend/models/verification.py` (Pydantic enums/models), `backend/fixtures/organizer_fixtures.py`, `backend/__init__.py`, `backend/chat_eval/` (offline evaluation harness).
- **Frontend thin wrappers & E2E shells**: `frontend/lib/firebase.ts` (SDK initialization), `frontend/lib/verification-types.ts` (TypeScript interfaces), and `35` Next.js App Router `frontend/app/**/page.tsx` route shells (verified by Playwright E2E tests).

```mermaid
flowchart LR
    Repo["Working Copy (test/mutation-testing)<br/>Prod Source & .env Untouched"] -->|"Stage Isolated Worker Copies<br/>(exclude .env)"| Sandbox["Worker Sandboxes<br/>APP_ENV=test, Mocked DB"]
    Sandbox --> Baseline["Baseline pytest / Vitest Check"]
    Baseline --> Mutate["AST Mutator (6 Python ops)<br/>StrykerJS (TypeScript/JSX)"]
    Mutate --> Run["Targeted Unit Suite (-x)"]
    Run -->|"FAIL / TIMEOUT"| Killed["KILLED / TIMEOUT"]
    Run -->|"PASS / NO COV"| Audit["SURVIVED -> Defect & Coverage Audit"]
    Audit --> Defects["defects.md (DEF-MUT-01..10)"]
    Audit --> Catalog["Unit Test Catalog (603 Cases)"]
```

---

## 3. Methodology & Mutation Operators

$$\text{Mutation Score (\%)} = \frac{\text{Killed Mutants} + \text{Timeout Mutants}}{\text{Active / Effective Mutants}} \times 100$$

### 3.1 Full Backend Operator Breakdown (All 65 Targets — 4,548 Mutants)

| Operator | Transformation Rules Applied | Total Mutants | Killed + Timeout | Kill Rate |
|---|---|---:|---:|---:|
| **SDL** | Statement / Return Deletion (`return expr` → `return None`) | 608 | 400 | **65.79%** |
| **UOI** | Unary Condition Negation (`if cond` ↔ `if not cond`) | 1,020 | 658 | **64.51%** |
| **ROR** | Relational Operator Replacement (`<` ↔ `<=`, `>` ↔ `>=`, `==` ↔ `!=`, `in` ↔ `not in`) | 735 | 378 | **51.43%** |
| **LCR** | Logical Connector Replacement (`and` ↔ `or`) | 476 | 226 | **47.48%** |
| **AOR** | Arithmetic Operator Replacement (`+` ↔ `-`, `*` ↔ `//`, `/` ↔ `*`, `%` ↔ `//`) | 253 | 105 | **41.50%** |
| **CRR** | Constant / Boolean Replacement (`True` ↔ `False`, `0` → `1`, `n` → `n + 1`) | 1,456 | 395 | **27.13%** |
| **Total** | **All 6 Python AST Operators** (`0` compile/runtime errors) | **4,548** | **2,162** | **47.54%** |

---

## 4. Backend Quantitative Results (`65` Modules, `4,548` Mutants)

### 4.1 Summary by Execution Batch

| Batch | Focus Area | Targets | Mutants | Killed + Timeout | Survived | Batch Score |
|---|---|---:|---:|---:|---:|---:|
| `P1` | Critical Financial, Tickets, KYC, Security & Geo *(Hardened)* | 10 | 702 | 485 | 217 | **69.09%** |
| `B1` | Core Infrastructure (`config`, `dependencies`, `error_handling`, `firebase`, `path_ids`, `sessions`) | 6 | 152 | 89 | 63 | **58.55%** |
| `B2` | Customer Booking, Browse, Seats, Cancellations, Manager, Analytics, Recommendations, Reviews, Profile | 15 | 1,712 | 612 | 1,100 | **35.75%** |
| `B3` | Ticket Transfers, Support & Admin Care, Admin Users, AI Chatbot | 13 | 1,188 | 667 | 521 | **56.14%** |
| `B4` | Organizer & Venue Verification, Document Vault, Media & Shared Notification/Email Services | 21 | 794 | 309 | 485 | **38.92%** |
| **All** | **Complete Backend Python Codebase** | **65** | **4,548** | **2,162** | **2,386** | **47.54%** |

### 4.2 Per-Target Backend Scorecard

<details>
<summary>Expand full 65-target backend scorecard (all targets passed baseline with 0 runtime errors)</summary>

| Batch | Target ID | Source File (`backend/`) | Subsystem | Mutants | Killed + Timeout | Timeouts | Survived | Score |
|---|---|---|---|---:|---:|---:|---:|---:|
| `P1` | `identity_validators` | `services/identity_validators.py` | Organizer KYC & Identity | 120 | 115 | 0 | 5 | **95.83%** |
| `P1` | `risk_assessment` | `services/risk_assessment.py` | Organizer KYC & Risk | 41 | 39 | 0 | 2 | **95.12%** |
| `P1` | `payments_router` | `routers/payments.py` | Payment Gateway | 43 | 40 | 0 | 3 | **93.02%** |
| `P1` | `geo_service` | `services/geo_service.py` | Discovery & Geo Filtering | 46 | 39 | 0 | 7 | **84.78%** |
| `P1` | `cancellation_policy` | `services/cancellation_policy_service.py` | Cancellations & Refunds | 70 | 59 | 0 | 11 | **84.29%** |
| `P1` | `tickets_router` | `routers/tickets.py` | Tickets & Gate Check-in | 77 | 64 | 0 | 13 | **83.12%** |
| `P1` | `dynamic_pricing` | `services/dynamic_pricing.py` | Dynamic Seat Pricing | 62 | 44 | 0 | 18 | **70.97%** |
| `P1` | `rate_limiter` | `rate_limit.py` | Platform Security & Rate Limiting | 101 | 61 | 0 | 40 | **60.40%** |
| `P1` | `refund_service` | `services/refund_service.py` | Cancellations & Refunds | 14 | 7 | 0 | 7 | **50.00%** |
| `P1` | `ticket_service` | `services/ticket_service.py` | Tickets & PDF Generation | 128 | 17 | 0 | 111 | **13.28%** |
| `B1` | `path_ids` | `path_ids.py` | Core Platform & Security | 7 | 6 | 0 | 1 | **85.71%** |
| `B1` | `config` | `config.py` | Core Platform & Security | 40 | 31 | 0 | 9 | **77.50%** |
| `B1` | `dependencies` | `dependencies.py` | Core Platform & Security | 18 | 12 | 0 | 6 | **66.67%** |
| `B1` | `error_handling` | `error_handling.py` | Core Platform & Security | 8 | 5 | 0 | 3 | **62.50%** |
| `B1` | `firebase_admin_setup` | `firebase_admin_setup.py` | Core Platform & Security | 21 | 11 | 0 | 10 | **52.38%** |
| `B1` | `session_service` | `services/session_service.py` | Core Platform & Security | 58 | 24 | 0 | 34 | **41.38%** |
| `B2` | `profile_router` | `routers/profile.py` | Wishlist & Profile | 45 | 33 | 0 | 12 | **73.33%** |
| `B2` | `wishlist_router` | `routers/wishlist.py` | Wishlist & Profile | 14 | 10 | 0 | 4 | **71.43%** |
| `B2` | `manager_analytics_router` | `routers/manager_analytics.py` | Manager Analytics | 28 | 18 | 0 | 10 | **64.29%** |
| `B2` | `bookings_router` | `routers/bookings.py` | Booking & Orders | 75 | 48 | 0 | 27 | **64.00%** |
| `B2` | `recommendations_service` | `services/recommendations.py` | Personalization & Recommendations | 219 | 131 | 0 | 88 | **59.82%** |
| `B2` | `browse_router` | `routers/browse.py` | Discovery & Geo Filtering | 119 | 63 | 0 | 56 | **52.94%** |
| `B2` | `manager_router` | `routers/manager.py` | Manager Operations | 185 | 97 | 1 | 88 | **52.43%** |
| `B2` | `seats_router` | `routers/seats.py` | Seat Allocation | 77 | 35 | 0 | 42 | **45.45%** |
| `B2` | `notifications_router` | `routers/notifications.py` | Notifications | 7 | 3 | 0 | 4 | **42.86%** |
| `B2` | `recommendations_router` | `routers/recommendations.py` | Personalization & Recommendations | 28 | 11 | 0 | 17 | **39.29%** |
| `B2` | `auth_router` | `routers/auth.py` | Identity & Access | 66 | 24 | 0 | 42 | **36.36%** |
| `B2` | `cancellations_router` | `routers/cancellations.py` | Cancellations & Refunds | 138 | 49 | 0 | 89 | **35.51%** |
| `B2` | `manager_analytics_service` | `services/manager_analytics.py` | Manager Analytics | 294 | 44 | 0 | 250 | **14.97%** |
| `B2` | `reviews_router` | `routers/reviews.py` | Reviews & Ratings | 382 | 46 | 0 | 336 | **12.04%** |
| `B2` | `reviews_schemas` | `schemas/reviews.py` | Reviews & Ratings | 35 | 0 | 0 | 35 | **0.00%** |
| `B3` | `support_admin_router` | `routers/support_admin.py` | Customer Care & Support | 24 | 21 | 0 | 3 | **87.50%** |
| `B3` | `admin_users_service` | `services/admin_users.py` | Platform Administration | 48 | 42 | 0 | 6 | **87.50%** |
| `B3` | `transfer_reimbursement` | `services/transfer_reimbursement.py` | Ticket Transfers | 26 | 20 | 0 | 6 | **76.92%** |
| `B3` | `ticket_transfer_service` | `services/ticket_transfer.py` | Ticket Transfers | 317 | 220 | 0 | 97 | **69.40%** |
| `B3` | `support_router` | `routers/support.py` | Customer Care & Support | 40 | 27 | 0 | 13 | **67.50%** |
| `B3` | `transfer_notifier` | `services/transfer_notifier.py` | Ticket Transfers | 72 | 44 | 0 | 28 | **61.11%** |
| `B3` | `chatbot_service` | `services/chatbot.py` | AI Assistant Chatbot | 291 | 147 | 0 | 144 | **50.52%** |
| `B3` | `chat_router` | `routers/chat.py` | AI Assistant Chatbot | 53 | 24 | 0 | 29 | **45.28%** |
| `B3` | `transfer_email_service` | `services/transfer_email_service.py` | Ticket Transfers | 14 | 6 | 0 | 8 | **42.86%** |
| `B3` | `transfer_demo_payments` | `services/transfer_demo_payments.py` | Ticket Transfers | 79 | 32 | 0 | 47 | **40.51%** |
| `B3` | `chatbot_tools` | `services/chatbot_tools.py` | AI Assistant Chatbot | 158 | 64 | 0 | 94 | **40.51%** |
| `B3` | `admin_users_router` | `routers/admin_users.py` | Platform Administration | 17 | 6 | 0 | 11 | **35.29%** |
| `B3` | `ticket_transfers_router` | `routers/ticket_transfers.py` | Ticket Transfers | 49 | 14 | 0 | 35 | **28.57%** |
| `B4` | `duplicate_detection` | `services/duplicate_detection.py` | Organizer KYC & Compliance | 18 | 17 | 0 | 1 | **94.44%** |
| `B4` | `terms_service` | `services/terms_service.py` | Terms & Compliance | 17 | 16 | 0 | 1 | **94.12%** |
| `B4` | `bank_verification` | `services/bank_verification.py` | Organizer KYC & Compliance | 21 | 19 | 0 | 2 | **90.48%** |
| `B4` | `venue_review_service` | `services/venue_review.py` | Venue Verification | 7 | 6 | 0 | 1 | **85.71%** |
| `B4` | `ai_review_summary_service` | `services/ai_review_summary_service.py` | Reviews & Ratings | 17 | 14 | 0 | 3 | **82.35%** |
| `B4` | `verification_security` | `services/verification_security.py` | Organizer KYC & Compliance | 59 | 43 | 0 | 16 | **72.88%** |
| `B4` | `organizer_verification_router` | `routers/organizer_verification.py` | Organizer KYC & Compliance | 54 | 39 | 0 | 15 | **72.22%** |
| `B4` | `document_vault` | `services/document_vault.py` | Document Vault | 67 | 47 | 0 | 20 | **70.15%** |
| `B4` | `qr_service` | `services/qr_service.py` | Tickets & PDF Generation | 6 | 3 | 0 | 3 | **50.00%** |
| `B4` | `avatar_storage` | `services/avatar_storage.py` | Wishlist & Profile | 46 | 22 | 0 | 24 | **47.83%** |
| `B4` | `verification_admin_router` | `routers/verification_admin.py` | Verification Admin & Support | 34 | 15 | 0 | 19 | **44.12%** |
| `B4` | `organizer_admin_router` | `routers/organizer_admin.py` | Organizer KYC & Compliance | 110 | 35 | 0 | 75 | **31.82%** |
| `B4` | `trust_tier_service` | `services/trust_tier_service.py` | Organizer KYC & Compliance | 49 | 13 | 0 | 36 | **26.53%** |
| `B4` | `cancellation_notification_service` | `services/cancellation_notification_service.py` | Cancellations & Refunds | 12 | 3 | 0 | 9 | **25.00%** |
| `B4` | `event_images` | `services/event_images.py` | Media & Show Assets | 46 | 8 | 0 | 38 | **17.39%** |
| `B4` | `support_email_service` | `services/support_email_service.py` | Customer Care & Support | 6 | 1 | 0 | 5 | **16.67%** |
| `B4` | `venue_verification_router` | `routers/venue_verification.py` | Venue Verification | 112 | 8 | 0 | 104 | **7.14%** |
| `B4` | `email_service` | `services/email_service.py` | Tickets & PDF Generation | 3 | 0 | 0 | 3 | **0.00%** |
| `B4` | `supabase_storage` | `services/supabase_storage.py` | Document Vault | 51 | 0 | 0 | 51 | **0.00%** |
| `B4` | `verification_documents_router` | `routers/verification_documents.py` | Document Vault | 11 | 0 | 0 | 11 | **0.00%** |
| `B4` | `verification_service` | `services/verification.py` | Organizer KYC & Compliance | 48 | 0 | 0 | 48 | **0.00%** |

</details>

---

## 5. Frontend Quantitative Results (`25` Modules, `2,306` Active Mutants)

Using `Vitest` v2.1.9, `@testing-library/react` (`jsdom` for `.test.tsx`), and StrykerJS (`@stryker-mutator/core` v10.1.1 with `ignoreStatic: true` and `coverageAnalysis: "perTest"`), all **47 frontend unit tests across 13 suites** evaluated **`2,306` active mutants** (`+417` static-ignored):

| Source File (`frontend/`) | Mutants (Active) | Static Ignored | Killed | Timeout | Survived | No Coverage | Total Score | Covered Score |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `lib/notificationsApi.ts` | 3 | 4 | 3 | 0 | 0 | 0 | **100.00%** | **100.00%** |
| `lib/layouts.ts` | 80 | 5 | 79 | 0 | 1 | 0 | **98.75%** | **98.75%** |
| `lib/maps.ts` | 38 | 1 | 37 | 0 | 1 | 0 | **97.37%** | **97.37%** |
| `lib/calendar.ts` | 122 | 2 | 111 | 3 | 8 | 0 | **93.44%** | **93.44%** |
| `lib/geo.ts` | 53 | 0 | 49 | 0 | 4 | 0 | **92.45%** | **92.45%** |
| `lib/errorMessages.ts` | 347 | 28 | 295 | 0 | 52 | 0 | **85.01%** | **85.01%** |
| `lib/emailVerification.ts` | 46 | 4 | 39 | 0 | 5 | 2 | **84.78%** | **88.64%** |
| `components/EventPoster.tsx` | 22 | 6 | 17 | 0 | 4 | 1 | **77.27%** | **80.95%** |
| `components/SessionTimeoutModal.tsx` | 16 | 0 | 12 | 0 | 2 | 2 | **75.00%** | **85.71%** |
| `lib/identity-validators.ts` | 247 | 39 | 174 | 0 | 60 | 13 | **70.45%** | **74.36%** |
| `lib/faqs.ts` | 41 | 112 | 26 | 0 | 15 | 0 | **63.41%** | **63.41%** |
| `lib/recentlyViewed.ts` | 68 | 2 | 43 | 0 | 24 | 1 | **63.24%** | **64.18%** |
| `lib/cancellationsApi.ts` | 15 | 5 | 9 | 0 | 4 | 2 | **60.00%** | **69.23%** |
| `components/useWishlist.ts` | 40 | 0 | 21 | 0 | 8 | 11 | **52.50%** | **72.41%** |
| `lib/analyticsApi.ts` | 41 | 1 | 20 | 0 | 10 | 11 | **48.78%** | **66.67%** |
| `lib/profileApi.ts` | 30 | 14 | 14 | 0 | 7 | 9 | **46.67%** | **66.67%** |
| `lib/supportAdminApi.ts` | 20 | 4 | 9 | 0 | 9 | 2 | **45.00%** | **50.00%** |
| `components/TermsAndConditionsModal.tsx` | 64 | 0 | 26 | 0 | 33 | 5 | **40.62%** | **44.07%** |
| `components/arenaLayout.ts` | 232 | 9 | 83 | 0 | 148 | 1 | **35.78%** | **35.93%** |
| `lib/reviewsApi.ts` | 98 | 5 | 35 | 0 | 47 | 16 | **35.71%** | **42.68%** |
| `components/CancelConfirmationModal.tsx` | 43 | 6 | 13 | 0 | 22 | 8 | **30.23%** | **37.14%** |
| `lib/supportApi.ts` | 16 | 25 | 4 | 0 | 10 | 2 | **25.00%** | **28.57%** |
| `lib/api.ts` | 454 | 114 | 73 | 0 | 36 | 345 | **16.08%** | **66.97%** |
| `components/RefundProgressTracker.tsx` | 159 | 0 | 24 | 0 | 87 | 48 | **15.09%** | **21.62%** |
| `lib/transfersApi.ts` | 11 | 31 | 1 | 0 | 10 | 0 | **9.09%** | **9.09%** |
| **Total (25 Files)** | **2,306** | **417** | **1,217** | **3** | **607** | **479** | **52.91%** | **66.78%** |

---

## 6. Surviving Mutant Audit, Key Insights & Discovered Defects

### 6.1 Architectural & Coverage Insights from Batches `B1`–`B4` + Frontend
1. **High Fault-Sensitivity Domains**: Pure business-logic validators and domain calculators achieve **83%–98%** mutation scores across both stacks (`identity_validators` 95.83%, `risk_assessment` 95.12%, `duplicate_detection` 94.44%, `terms_service` 94.12%, `payments_router` 93.02%, `bank_verification` 90.48%, `support_admin_router` & `admin_users_service` 87.50%, `layouts.ts` 98.75%, `maps.ts` 97.37%, `calendar.ts` 93.44%, `geo.ts` 92.45%).
2. **Router/Query Thinness vs. Deep Assertion Suites**: Several database-heavy routers and aggregation modules (`reviews_router` 12.04%, `manager_analytics_service` 14.97%, `venue_verification_router` 7.14%, `supabase_storage` 0.00%, `verification_service` 0.00%, `api.ts` 16.08%) register lower scores because existing suites either mock the collaborator at the boundary (`supabase_storage` / `verification_service`), focus on a narrow endpoint slice (`reviews_router` tests critic endpoints primarily, leaving audience review CRUD/upvotes/reports untested), or do not assert every Tailwind CSS class / SQL string literal in UI/API wrappers.
3. **ReportLab PDF Styling (`ticket_service.py`)**: `111` surviving mutants reside on visual styling literals (`fontSize`, `cm` column widths, cell padding) rather than functional IST formatting (`format_show_datetime` remains **100%**, `13/13`).

### 6.2 Defects Discovered and Logged (`DEF-MUT-01` to `DEF-MUT-10`)
All 10 defects surfaced across Phase 1 and Phase 2 survivor audits are documented in [docs/defect-reports/defects.md](../defect-reports/defects.md#L183-L275):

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

---

## 7. Evidence Artifacts & Reproducibility

- **Unit Test Cases Catalog (All 603 Cases):** [TicketFlow_Unit_Test_Cases_Catalog.md](TicketFlow_Unit_Test_Cases_Catalog.md) & [docs/unit-test-cases.csv](../unit-test-cases.csv)
- **Merged Backend Mutation Data:** [docs/mutation-testing/mutation-summary.json](../mutation-testing/mutation-summary.json), [docs/mutation-testing/mutation-results.csv](../mutation-testing/mutation-results.csv), and batch archives under [docs/mutation-testing/batches/](../mutation-testing/batches/)
- **Backend Phase 1 Baseline Archive:** [docs/mutation-testing/baseline/mutation-summary.json](../mutation-testing/baseline/mutation-summary.json)
- **Frontend StrykerJS Evidence:** [docs/mutation-testing/frontend-mutation-summary.json](../mutation-testing/frontend-mutation-summary.json) & [docs/mutation-testing/baseline/frontend-mutation-summary.json](../mutation-testing/baseline/frontend-mutation-summary.json)
- **Discovered Defect Register:** [docs/defect-reports/defects.md](../defect-reports/defects.md)

### Re-running Offline (Deployment-Safe)
```powershell
# Run any backend mutation batch in isolated temp copies (.env excluded)
backend\.venv\Scripts\python.exe scripts\mutation_test.py `
  --config scripts\mutation_config_all.json --batches B1 B2 B3 B4 `
  --python backend\.venv\Scripts\python.exe --output-dir docs\mutation-testing\batches\all --workers 6

# Regenerate full-stack unit test case catalog (CSV + Markdown)
backend\.venv\Scripts\python.exe scripts\generate_unit_test_catalog.py

# Run frontend unit & StrykerJS mutation suite
cd frontend
npm run test:unit
npm run test:mutation
```
