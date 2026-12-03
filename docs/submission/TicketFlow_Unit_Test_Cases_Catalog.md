# TicketFlow Full-Stack Unit Test Cases Catalog

Comprehensive catalog of every automated unit test case executed in the TicketFlow repository (`pytest` for FastAPI backend modules and `Vitest` + React Testing Library for Next.js/TypeScript frontend modules). Every listed suite mocks external database/network/Firebase/Razorpay/OpenAI boundaries so execution is deterministic and deployment-safe.

## 1. Summary Overview

| Metric | Count | Framework & Scope |
|---|---:|---|
| Backend unit test files (`backend/tests/test_*.py`) | 53 | Python 3.12+ / `pytest` + `pytest-asyncio` (mocked asyncpg & HTTP clients) |
| Backend unit test functions (`UT-BE-001`..`UT-BE-593`) | 593 | FastAPI routers, services, auth/RBAC dependencies, validators, schemas |
| Frontend unit test files (`frontend/__tests__/*.test.*`) | 13 | `Vitest` + `@testing-library/react` + `jsdom` (mocked `fetch` & Firebase) |
| Frontend unit test cases (`UT-FE-001`..`UT-FE-051`) | 51 | TypeScript domain utilities, typed API clients, React components & hooks |
| **Total Unit Test Cases Catalogued** | **644** | **Machine-readable companion:** [unit-test-cases.csv](../unit-test-cases.csv) |

### Coverage by Subsystem

| Layer | Subsystem / Domain | Test Case Count |
|---|---|---:|
| Backend | AI Assistant Chatbot | 60 |
| Backend | Auth & Users | 21 |
| Backend | Backend | 4 |
| Backend | Booking & Orders | 7 |
| Backend | Browse & Discovery | 13 |
| Backend | Cancellations & Refunds | 27 |
| Backend | Core Platform & Security | 45 |
| Backend | Coupons & Discounts | 2 |
| Backend | Customer Care & Support | 45 |
| Backend | Discovery & Geo Filtering | 25 |
| Backend | Document Vault | 9 |
| Backend | Dynamic Seat Pricing | 5 |
| Backend | Events & Venues | 10 |
| Backend | Manager Analytics | 17 |
| Backend | Manager Authorization | 9 |
| Backend | Manager Operations | 15 |
| Backend | Notifications | 2 |
| Backend | Organizer KYC & Compliance | 18 |
| Backend | Organizer KYC & Identity | 19 |
| Backend | Organizer Verification | 22 |
| Backend | Payment Gateway | 6 |
| Backend | Personalization & Recommendations | 23 |
| Backend | Platform Administration | 23 |
| Backend | Platform Security & Rate Limiting | 15 |
| Backend | Reviews & Ratings | 17 |
| Backend | Seat Allocation | 8 |
| Backend | Shared Services & Notifications | 8 |
| Backend | Ticket Transfers | 77 |
| Backend | Tickets, QR & PDF | 18 |
| Backend | Venue Verification | 8 |
| Backend | Venues & Layouts | 4 |
| Backend | Waitlist | 8 |
| Backend | Wishlist & Profile | 3 |
| Frontend | API Client & Session | 5 |
| Frontend | Calendar & Showtime Formatting | 5 |
| Frontend | Email Verification Guard | 3 |
| Frontend | Error Message Sanitization | 3 |
| Frontend | Geolocation & Distance | 4 |
| Frontend | Identity & Phone Validation | 4 |
| Frontend | Maps URL Construction | 2 |
| Frontend | Multi-Venue Arena Layout | 5 |
| Frontend | Recently Viewed Storage | 2 |
| Frontend | Seat Layout Utilities | 2 |
| Frontend | Support FAQs & Categories | 3 |
| Frontend | Typed API Clients | 4 |
| Frontend | UI Components & Hooks | 9 |

## 2. Backend Unit Test Cases (`pytest`)

### `backend/tests/test_account_status.py` (4 cases — Auth & Users)

**Target Module(s):** `backend/dependencies.py, backend/routers/auth.py, backend/routers/reviews.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-001` | `(module)` | `test_active_user_is_allowed` | 43 | 2 asserts | Active user is allowed | PASS |
| `UT-BE-002` | `(module)` | `test_non_active_user_is_refused` | 53 | 3 asserts [parametrized] | Non active user is refused | PASS |
| `UT-BE-003` | `(module)` | `test_unknown_user_still_404` | 60 | 2 asserts | Unknown user still 404 | PASS |
| `UT-BE-004` | `(module)` | `test_optional_login_on_reviews` | 67 | 1 asserts [parametrized] | Optional login on reviews | PASS |

### `backend/tests/test_admin_users.py` (23 cases — Platform Administration)

**Target Module(s):** `backend/routers/admin_users.py, backend/services/admin_users.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-005` | `(module)` | `test_non_admins_get_403_and_touch_nothing` | 80 | 1 asserts [parametrized, parametrized] | Non admins get 403 and touch nothing | PASS |
| `UT-BE-006` | `(module)` | `test_role_change_validates_the_body` | 96 | 1 asserts [parametrized] | Role change validates the body | PASS |
| `UT-BE-007` | `(module)` | `test_status_change_validates_the_body` | 108 | 1 asserts [parametrized] | Status change validates the body | PASS |
| `UT-BE-008` | `(module)` | `test_list_validates_the_query` | 116 | 1 asserts [parametrized] | List validates the query | PASS |
| `UT-BE-009` | `(module)` | `test_blocking_revokes_firebase_sessions_after_the_response` | 121 | 1 asserts | Blocking revokes firebase sessions after the response | PASS |
| `UT-BE-010` | `(module)` | `test_unblocking_does_not_revoke_sessions` | 132 | 1 asserts | Unblocking does not revoke sessions | PASS |
| `UT-BE-011` | `(module)` | `test_list_users_escapes_wildcards_and_pages` | 146 | 6 asserts [asyncio] | List users escapes wildcards and pages | PASS |
| `UT-BE-012` | `(module)` | `test_list_users_without_filters_passes_nulls` | 163 | 2 asserts [asyncio] | List users without filters passes nulls | PASS |
| `UT-BE-013` | `(module)` | `test_get_user_includes_history_and_hides_firebase_uid` | 173 | 2 asserts [asyncio] | Get user includes history and hides firebase uid | PASS |
| `UT-BE-014` | `(module)` | `test_get_unknown_user_returns_404` | 187 | 2 asserts [asyncio] | Get unknown user returns 404 | PASS |
| `UT-BE-015` | `(module)` | `test_admin_cannot_change_own_roles` | 198 | 2 asserts [asyncio] | Admin cannot change own roles | PASS |
| `UT-BE-016` | `(module)` | `test_adding_the_manager_role_is_audited` | 207 | 5 asserts [asyncio] | Adding the manager role is audited | PASS |
| `UT-BE-017` | `(module)` | `test_adding_a_role_the_user_has_is_a_conflict` | 222 | 2 asserts [asyncio] | Adding a role the user has is a conflict | PASS |
| `UT-BE-018` | `(module)` | `test_removing_a_role_the_user_lacks_is_a_conflict` | 233 | 2 asserts [asyncio] | Removing a role the user lacks is a conflict | PASS |
| `UT-BE-019` | `(module)` | `test_the_last_active_admin_keeps_the_admin_role` | 243 | 2 asserts [asyncio] | The last active admin keeps the admin role | PASS |
| `UT-BE-020` | `(module)` | `test_removing_the_only_role_falls_back_to_customer` | 255 | 4 asserts [asyncio] | Removing the only role falls back to customer | PASS |
| `UT-BE-021` | `(module)` | `test_admin_cannot_block_themselves` | 271 | 2 asserts [asyncio] | Admin cannot block themselves | PASS |
| `UT-BE-022` | `(module)` | `test_blocking_updates_status_audits_and_returns_firebase_uid` | 280 | 6 asserts [asyncio] | Blocking updates status audits and returns firebase uid | PASS |
| `UT-BE-023` | `(module)` | `test_unblocking_does_not_return_a_firebase_uid` | 297 | 1 asserts [asyncio] | Unblocking does not return a firebase uid | PASS |
| `UT-BE-024` | `(module)` | `test_setting_the_current_status_is_a_conflict` | 306 | 2 asserts [asyncio] | Setting the current status is a conflict | PASS |
| `UT-BE-025` | `(module)` | `test_revoke_sessions_never_raises` | 317 | 0 asserts [asyncio] | Revoke sessions never raises | PASS |
| `UT-BE-026` | `(module)` | `test_approving_a_pending_manager_is_audited` | 330 | 3 asserts [asyncio] | Approving a pending manager is audited | PASS |
| `UT-BE-027` | `(module)` | `test_approving_a_user_who_is_not_pending_is_404` | 341 | 2 asserts [asyncio] | Approving a user who is not pending is 404 | PASS |

### `backend/tests/test_auth.py` (9 cases — Auth & Users)

**Target Module(s):** `backend/dependencies.py, backend/routers/auth.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-028` | `(module)` | `test_verify_token_valid_active_customer` | 52 | 3 asserts | Verify token valid active customer | PASS |
| `UT-BE-029` | `(module)` | `test_verify_token_missing_id_token` | 73 | 3 asserts | Verify token missing id token | PASS |
| `UT-BE-030` | `(module)` | `test_verify_token_invalid_firebase_token` | 83 | 3 asserts | Verify token invalid firebase token | PASS |
| `UT-BE-031` | `(module)` | `test_verify_token_firebase_user_not_registered` | 97 | 3 asserts | Verify token firebase user not registered | PASS |
| `UT-BE-032` | `(module)` | `test_verify_token_inactive_manager_is_rejected` | 111 | 3 asserts | Verify token inactive manager is rejected | PASS |
| `UT-BE-033` | `(module)` | `test_verify_token_blocked_user_is_rejected` | 132 | 3 asserts | Verify token blocked user is rejected | PASS |
| `UT-BE-034` | `(module)` | `test_verify_token_active_manager_is_allowed` | 153 | 2 asserts | Verify token active manager is allowed | PASS |
| `UT-BE-035` | `(module)` | `test_verify_token_active_admin_is_allowed` | 173 | 2 asserts | Verify token active admin is allowed | PASS |
| `UT-BE-036` | `(module)` | `test_register_sessions_and_admin_approval_routes` | 194 | 29 asserts [asyncio] | Register sessions and admin approval routes | PASS |

### `backend/tests/test_booking_amounts.py` (4 cases — Booking & Orders)

**Target Module(s):** `backend/routers/bookings.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-037` | `(module)` | `test_seat_booking_stores_subtotal_discount_and_total` | 53 | 4 asserts [asyncio] | Seat booking stores subtotal discount and total | PASS |
| `UT-BE-038` | `(module)` | `test_free_seat_booking_stores_zero_amounts` | 71 | 2 asserts [asyncio] | Free seat booking stores zero amounts | PASS |
| `UT-BE-039` | `(module)` | `test_zone_booking_stores_amounts_and_checks_the_show` | 89 | 3 asserts [asyncio] | Zone booking stores amounts and checks the show | PASS |
| `UT-BE-040` | `(module)` | `test_zone_booking_refused_when_sold_out` | 109 | 3 asserts [asyncio] | Zone booking refused when sold out | PASS |

### `backend/tests/test_browse.py` (14 cases — Discovery & Geo Filtering)

**Target Module(s):** `backend/routers/browse.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-041` | `(module)` | `test_browse_shows_returns_scheduled_published_future_shows` | 23 | 6 asserts [asyncio] | Browse shows returns scheduled published future shows | PASS |
| `UT-BE-042` | `(module)` | `test_browse_shows_city_filter_is_case_insensitive` | 68 | 2 asserts [asyncio] | Browse shows city filter is case insensitive | PASS |
| `UT-BE-043` | `(module)` | `test_browse_shows_event_type_filter` | 87 | 2 asserts [asyncio] | Browse shows event type filter | PASS |
| `UT-BE-044` | `(module)` | `test_browse_shows_language_filter_is_case_insensitive` | 106 | 2 asserts [asyncio] | Browse shows language filter is case insensitive | PASS |
| `UT-BE-045` | `(module)` | `test_browse_shows_search_matches_title_typos_or_venue` | 125 | 3 asserts [asyncio] | Browse shows search matches title typos or venue | PASS |
| `UT-BE-046` | `(module)` | `test_browse_shows_date_filter` | 149 | 2 asserts [asyncio] | Browse shows date filter | PASS |
| `UT-BE-047` | `(module)` | `test_browse_shows_combines_multiple_filters_in_order` | 168 | 5 asserts [asyncio] | Browse shows combines multiple filters in order | PASS |
| `UT-BE-048` | `(module)` | `test_browse_shows_returns_empty_list_when_no_matches` | 196 | 1 asserts [asyncio] | Browse shows returns empty list when no matches | PASS |
| `UT-BE-049` | `(module)` | `test_get_show_details_returns_show` | 212 | 9 asserts [asyncio] | Get show details returns show | PASS |
| `UT-BE-050` | `(module)` | `test_get_show_details_returns_404_for_unknown_show` | 240 | 3 asserts [asyncio] | Get show details returns 404 for unknown show | PASS |
| `UT-BE-051` | `(module)` | `test_list_cities_returns_cities` | 251 | 1 asserts [asyncio] | List cities returns cities | PASS |
| `UT-BE-052` | `(module)` | `test_list_cities_only_counts_bookable_shows` | 265 | 4 asserts [asyncio] | Venues with no upcoming published shows (test or half-made venues) are not listed. | PASS |
| `UT-BE-053` | `(module)` | `test_list_event_types_returns_event_types` | 279 | 1 asserts [asyncio] | List event types returns event types | PASS |
| `UT-BE-054` | `(module)` | `test_browse_fuzzy_score_nearby_sorting_and_event_details` | 293 | 21 asserts [asyncio] | Browse fuzzy score nearby sorting and event details | PASS |

### `backend/tests/test_cancellations.py` (27 cases — Cancellations & Refunds)

**Target Module(s):** `backend/services/cancellation_policy_service.py, backend/services/refund_service.py, backend/routers/cancellations.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-055` | `(module)` | `test_cancel_returns_without_calling_razorpay` | 94 | 3 asserts | Cancel returns without calling razorpay | PASS |
| `UT-BE-056` | `(module)` | `test_cancel_without_payment_schedules_no_refund` | 109 | 3 asserts | Cancel without payment schedules no refund | PASS |
| `UT-BE-057` | `(module)` | `test_cancel_too_close_to_show_is_refused` | 122 | 2 asserts | Cancel too close to show is refused | PASS |
| `UT-BE-058` | `(module)` | `test_refund_call_uses_a_timeout` | 129 | 3 asserts | Refund call uses a timeout | PASS |
| `UT-BE-059` | `(module)` | `test_refund_id_is_stored_after_success` | 141 | 1 asserts | Refund id is stored after success | PASS |
| `UT-BE-060` | `(module)` | `test_refund_failure_is_logged_not_raised` | 153 | 1 asserts | Refund failure is logged not raised | PASS |
| `UT-BE-061` | `(module)` | `test_policy_service_default_values` | 168 | 3 asserts | Policy service default values | PASS |
| `UT-BE-062` | `(module)` | `test_evaluate_eligibility_standard_full_refund` | 174 | 4 asserts | Evaluate eligibility standard full refund | PASS |
| `UT-BE-063` | `(module)` | `test_evaluate_eligibility_with_percentage_and_flat_fee` | 199 | 3 asserts | Evaluate eligibility with percentage and flat fee | PASS |
| `UT-BE-064` | `(module)` | `test_evaluate_eligibility_cutoff_passed` | 223 | 3 asserts | Evaluate eligibility cutoff passed | PASS |
| `UT-BE-065` | `(module)` | `test_evaluate_eligibility_non_refundable` | 239 | 2 asserts | Evaluate eligibility non refundable | PASS |
| `UT-BE-066` | `(module)` | `test_evaluate_eligibility_already_cancelled` | 261 | 2 asserts | Evaluate eligibility already cancelled | PASS |
| `UT-BE-067` | `(module)` | `test_evaluate_eligibility_pending_unpaid` | 271 | 2 asserts | Evaluate eligibility pending unpaid | PASS |
| `UT-BE-068` | `(module)` | `test_get_cancel_eligibility_success` | 286 | 5 asserts [asyncio] | Get cancel eligibility success | PASS |
| `UT-BE-069` | `(module)` | `test_get_cancel_eligibility_other_user_403` | 342 | 2 asserts [asyncio] | Get cancel eligibility other user 403 | PASS |
| `UT-BE-070` | `(module)` | `test_cancel_booking_success` | 364 | 6 asserts [asyncio] | Cancel booking success | PASS |
| `UT-BE-071` | `(module)` | `test_cancel_booking_duplicate_request_raises_conflict` | 448 | 3 asserts [asyncio] | Cancel booking duplicate request raises conflict | PASS |
| `UT-BE-072` | `(module)` | `test_webhook_signature_verification` | 487 | 2 asserts | Webhook signature verification | PASS |
| `UT-BE-073` | `(module)` | `test_webhook_refund_processed_event` | 497 | 2 asserts [asyncio] | Webhook refund processed event | PASS |
| `UT-BE-074` | `(module)` | `test_admin_list_cancellations` | 547 | 3 asserts [asyncio] | Admin list cancellations | PASS |
| `UT-BE-075` | `(module)` | `test_admin_retry_refund_success` | 586 | 3 asserts [asyncio] | Admin retry refund success | PASS |
| `UT-BE-076` | `(module)` | `test_eligibility_seat_query_uses_real_columns` | 664 | 5 asserts [asyncio] | Row and seat number live on `seats`, and the price column is `unit_price`. | PASS |
| `UT-BE-077` | `(module)` | `test_eligibility_counts_standing_passes` | 686 | 2 asserts [asyncio] | A zone (standing) booking has no seats but still has tickets. | PASS |
| `UT-BE-078` | `(module)` | `test_cancel_blocked_when_seats_were_transferred` | 702 | 4 asserts [asyncio] | A booker can't get a refund for seats a friend has accepted. | PASS |
| `UT-BE-079` | `(module)` | `test_webhook_keeps_demo_transfer_refunds_separate` | 725 | 1 asserts [asyncio] | Webhook keeps demo transfer refunds separate | PASS |
| `UT-BE-080` | `(module)` | `test_policy_lookup_fallbacks_and_edge_boundaries` | 743 | 10 asserts [asyncio] | Policy lookup fallbacks and edge boundaries | PASS |
| `UT-BE-081` | `(module)` | `test_refund_status_webhook_admin_list_and_retry_endpoints` | 821 | 23 asserts [asyncio] | Refund status webhook admin list and retry endpoints | PASS |

### `backend/tests/test_chat_eval.py` (7 cases — AI Assistant Chatbot)

**Target Module(s):** `backend/services/chatbot.py, backend/services/chatbot_tools.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-082` | `(module)` | `test_cases_are_valid` | 14 | 8 asserts | Cases are valid | PASS |
| `UT-BE-083` | `(module)` | `test_every_tool_and_category_is_covered` | 26 | 2 asserts | Every tool and category is covered | PASS |
| `UT-BE-084` | `(module)` | `test_score_passes_a_good_answer` | 38 | 1 asserts | Score passes a good answer | PASS |
| `UT-BE-085` | `(module)` | `test_score_catches_each_kind_of_failure` | 44 | 7 asserts | Score catches each kind of failure | PASS |
| `UT-BE-086` | `(module)` | `test_parse_sse` | 54 | 1 asserts | Parse sse | PASS |
| `UT-BE-087` | `(module)` | `test_score_fails_a_cut_off_reply` | 59 | 1 asserts | Score fails a cut off reply | PASS |
| `UT-BE-088` | `(module)` | `test_score_keeps_first_text_time` | 65 | 1 asserts | Score keeps first text time | PASS |

### `backend/tests/test_chat_feedback.py` (6 cases — AI Assistant Chatbot)

**Target Module(s):** `backend/routers/chat.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-089` | `(module)` | `test_feedback_accepts_positive_rating` | 56 | 6 asserts [asyncio] | Feedback accepts positive rating | PASS |
| `UT-BE-090` | `(module)` | `test_feedback_from_a_guest_is_refused` | 92 | 3 asserts [asyncio] | Feedback from a guest is refused | PASS |
| `UT-BE-091` | `(module)` | `test_feedback_rejects_duplicate_reply` | 120 | 2 asserts [asyncio] | Feedback rejects duplicate reply | PASS |
| `UT-BE-092` | `(module)` | `test_feedback_rejects_invalid_rating` | 148 | 1 asserts | Feedback rejects invalid rating | PASS |
| `UT-BE-093` | `(module)` | `test_feedback_rejects_invalid_reply_id` | 156 | 1 asserts | Feedback rejects invalid reply id | PASS |
| `UT-BE-094` | `(module)` | `test_chat_endpoints_admin_logs_and_stream` | 165 | 18 asserts [asyncio] | Chat endpoints admin logs and stream | PASS |

### `backend/tests/test_chatbot.py` (47 cases — AI Assistant Chatbot)

**Target Module(s):** `backend/routers/chat.py, backend/services/chatbot.py, backend/services/chatbot_tools.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-095` | `(module)` | `test_search_groups_shows_by_event_and_links` | 117 | 6 asserts [asyncio] | Search groups shows by event and links | PASS |
| `UT-BE-096` | `(module)` | `test_search_max_price_and_cheapest_sort` | 148 | 1 asserts [asyncio] | Search max price and cheapest sort | PASS |
| `UT-BE-097` | `(module)` | `test_recommend_similar_excludes_the_liked_event` | 169 | 3 asserts [asyncio] | Recommend similar excludes the liked event | PASS |
| `UT-BE-098` | `(module)` | `test_personal_tools_need_login` | 221 | 2 asserts [asyncio, parametrized] | Personal tools need login | PASS |
| `UT-BE-099` | `(module)` | `test_my_bookings_only_queries_the_logged_in_user` | 238 | 2 asserts [asyncio] | My bookings only queries the logged in user | PASS |
| `UT-BE-100` | `(module)` | `test_booking_status_scopes_to_user_and_skips_bad_ids` | 255 | 3 asserts [asyncio] | Booking status scopes to user and skips bad ids | PASS |
| `UT-BE-101` | `(module)` | `test_cancel_info_follows_the_cutoff` | 283 | 3 asserts | Cancel info follows the cutoff | PASS |
| `UT-BE-102` | `(module)` | `test_run_tool_drops_arguments_the_schema_does_not_allow` | 310 | 1 asserts [asyncio] | Run tool drops arguments the schema does not allow | PASS |
| `UT-BE-103` | `(module)` | `test_run_tool_handles_unknown_tools_and_bad_json` | 343 | 2 asserts [asyncio] | Run tool handles unknown tools and bad json | PASS |
| `UT-BE-104` | `(module)` | `test_answer_simple_booking_lookup_uses_one_model_call` | 418 | 5 asserts [asyncio] | Answer simple booking lookup uses one model call | PASS |
| `UT-BE-105` | `(module)` | `test_simple_lookup_reply_handles_empty_bookings` | 489 | 1 asserts | Simple lookup reply handles empty bookings | PASS |
| `UT-BE-106` | `(module)` | `test_simple_lookup_reply_handles_login_required` | 504 | 1 asserts | Simple lookup reply handles login required | PASS |
| `UT-BE-107` | `(module)` | `test_answer_sends_history_and_context` | 518 | 4 asserts [asyncio] | Answer sends history and context | PASS |
| `UT-BE-108` | `(module)` | `test_answer_stops_after_max_tool_rounds` | 561 | 2 asserts [asyncio] | Answer stops after max tool rounds | PASS |
| `UT-BE-109` | `(module)` | `test_failing_tool_is_reported_to_the_model_not_the_user` | 597 | 2 asserts [asyncio] | Failing tool is reported to the model not the user | PASS |
| `UT-BE-110` | `(module)` | `test_openai_errors_become_assistant_unavailable` | 647 | 1 asserts [asyncio] | Openai errors become assistant unavailable | PASS |
| `UT-BE-111` | `(module)` | `test_missing_api_key_means_unavailable` | 664 | 1 asserts | Missing api key means unavailable | PASS |
| `UT-BE-112` | `(module)` | `test_empty_model_env_falls_back` | 680 | 1 asserts | Empty model env falls back | PASS |
| `UT-BE-113` | `(module)` | `test_chat_endpoint_returns_reply` | 745 | 4 asserts | Chat endpoint returns reply | PASS |
| `UT-BE-114` | `(module)` | `test_chat_endpoint_rejects_bad_input` | 797 | 1 asserts [parametrized] | Chat endpoint rejects bad input | PASS |
| `UT-BE-115` | `(module)` | `test_blocked_user_cannot_use_the_assistant` | 809 | 2 asserts | Blocked user cannot use the assistant | PASS |
| `UT-BE-116` | `(module)` | `test_guests_must_log_in_to_chat` | 827 | 3 asserts [parametrized] | Guests must log in to chat | PASS |
| `UT-BE-117` | `(module)` | `test_logged_in_user_is_passed_to_the_assistant` | 839 | 2 asserts | Logged in user is passed to the assistant | PASS |
| `UT-BE-118` | `(module)` | `test_unavailable_assistant_gives_503` | 848 | 2 asserts | Unavailable assistant gives 503 | PASS |
| `UT-BE-119` | `(module)` | `test_chat_is_rate_limited` | 872 | 2 asserts | Chat is rate limited | PASS |
| `UT-BE-120` | `(module)` | `test_stream_reports_tool_status_then_streams_text` | 928 | 3 asserts [asyncio] | Stream reports tool status then streams text | PASS |
| `UT-BE-121` | `(module)` | `test_stream_turns_openai_failure_into_error_event` | 1020 | 1 asserts [asyncio] | Stream turns openai failure into error event | PASS |
| `UT-BE-122` | `(module)` | `test_stream_gives_fallback_when_model_writes_nothing` | 1047 | 1 asserts [asyncio] | Stream gives fallback when model writes nothing | PASS |
| `UT-BE-123` | `(module)` | `test_stream_stops_after_max_tool_rounds` | 1081 | 2 asserts [asyncio] | Stream stops after max tool rounds | PASS |
| `UT-BE-124` | `(module)` | `test_stream_endpoint_sends_server_sent_events` | 1130 | 4 asserts | Stream endpoint sends server sent events | PASS |
| `UT-BE-125` | `(module)` | `test_stream_endpoint_503_without_api_key` | 1203 | 1 asserts | Stream endpoint 503 without api key | PASS |
| `UT-BE-126` | `(module)` | `test_stream_endpoint_validates_input` | 1226 | 1 asserts | Stream endpoint validates input | PASS |
| `UT-BE-127` | `(module)` | `test_stream_endpoint_is_rate_limited` | 1238 | 2 asserts | Stream endpoint is rate limited | PASS |
| `UT-BE-128` | `(module)` | `test_stream_says_busy_when_openai_is_rate_limited` | 1250 | 1 asserts [asyncio] | Stream says busy when openai is rate limited | PASS |
| `UT-BE-129` | `(module)` | `test_chat_endpoint_says_busy_when_rate_limited` | 1276 | 2 asserts | Chat endpoint says busy when rate limited | PASS |
| `UT-BE-130` | `(module)` | `test_gemini_assembles_streamed_tool_calls_and_sends_results_back` | 1371 | 8 asserts [asyncio] | Gemini assembles streamed tool calls and sends results back | PASS |
| `UT-BE-131` | `(module)` | `test_gemini_non_streaming_answer_and_busy_error` | 1504 | 3 asserts [asyncio] | Gemini non streaming answer and busy error | PASS |
| `UT-BE-132` | `(module)` | `test_chat_tools_are_gemini_safe` | 1556 | 3 asserts | Chat tools are gemini safe | PASS |
| `UT-BE-133` | `(module)` | `test_provider_settings` | 1580 | 4 asserts | Provider settings | PASS |
| `UT-BE-134` | `(module)` | `test_timeout_and_reasoning_settings` | 1635 | 6 asserts | Timeout and reasoning settings | PASS |
| `UT-BE-135` | `(module)` | `test_busy_errors_are_recognised` | 1696 | 1 asserts [parametrized] | Busy errors are recognised | PASS |
| `UT-BE-136` | `(module)` | `test_other_errors_are_not_busy` | 1702 | 1 asserts | Other errors are not busy | PASS |
| `UT-BE-137` | `(module)` | `test_gemini_thought_signature_is_sent_back_with_the_tool_call` | 1711 | 1 asserts [asyncio] | Gemini thought signature is sent back with the tool call | PASS |
| `UT-BE-138` | `(module)` | `test_cut_off_reply_is_flagged` | 1774 | 1 asserts [asyncio] | Cut off reply is flagged | PASS |
| `UT-BE-139` | `(module)` | `test_openai_incomplete_reply_is_flagged` | 1809 | 0 asserts [asyncio] | Openai incomplete reply is flagged | PASS |
| `UT-BE-140` | `(module)` | `test_chatbot_config_cost_metrics_show_replies_and_tools_helpers` | 1844 | 47 asserts | Chatbot config cost metrics show replies and tools helpers | PASS |
| `UT-BE-141` | `(module)` | `test_chatbot_tools_async_handlers_and_run_tool` | 1959 | 31 asserts [asyncio] | Chatbot tools async handlers and run tool | PASS |

### `backend/tests/test_coupon_routes.py` (2 cases — Coupons & Discounts)

**Target Module(s):** `Backend API / Schema Contract`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-142` | `(module)` | `test_coupon_routes_are_registered` | 26 | 1 asserts [parametrized] | Coupon routes are registered | PASS |
| `UT-BE-143` | `(module)` | `test_frontend_and_backend_agree_on_the_coupon_paths` | 30 | 2 asserts | Frontend and backend agree on the coupon paths | PASS |

### `backend/tests/test_coupons.py` (3 cases — Booking & Orders)

**Target Module(s):** `backend/routers/bookings.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-144` | `(module)` | `test_first20_applies_twenty_percent` | 11 | 1 asserts [asyncio] | First20 applies twenty percent | PASS |
| `UT-BE-145` | `(module)` | `test_invalid_or_inactive_coupon_is_rejected` | 31 | 2 asserts [asyncio] | Invalid or inactive coupon is rejected | PASS |
| `UT-BE-146` | `(module)` | `test_empty_coupon_keeps_full_price` | 42 | 1 asserts [asyncio] | Empty coupon keeps full price | PASS |

### `backend/tests/test_critic_reviews.py` (8 cases — Reviews & Ratings)

**Target Module(s):** `backend/routers/reviews.py, backend/schemas/reviews.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-147` | `(module)` | `test_regular_user_cannot_submit_review_sections` | 38 | 3 asserts [asyncio] | Regular user cannot submit review sections | PASS |
| `UT-BE-148` | `(module)` | `test_regular_user_cannot_attach_media` | 56 | 3 asserts [asyncio] | Regular user cannot attach media | PASS |
| `UT-BE-149` | `(module)` | `test_verified_customer_is_not_classified_as_critic` | 74 | 2 asserts [asyncio] | Verified customer is not classified as critic | PASS |
| `UT-BE-150` | `(module)` | `test_critic_word_count_minimum_enforced` | 92 | 3 asserts [asyncio] | Critic word count minimum enforced | PASS |
| `UT-BE-151` | `(module)` | `test_critic_word_count_maximum_enforced` | 110 | 3 asserts [asyncio] | Critic word count maximum enforced | PASS |
| `UT-BE-152` | `(module)` | `test_critic_review_creation_succeeds_with_sections_and_media` | 128 | 3 asserts [asyncio] | Critic review creation succeeds with sections and media | PASS |
| `UT-BE-153` | `(module)` | `test_public_critic_profile_success` | 172 | 7 asserts [asyncio] | Public critic profile success | PASS |
| `UT-BE-154` | `(module)` | `test_public_critic_profile_404_for_non_critic` | 218 | 3 asserts [asyncio] | Public critic profile 404 for non critic | PASS |

### `backend/tests/test_document_vault.py` (9 cases — Document Vault)

**Target Module(s):** `backend/routers/verification_documents.py, backend/services/document_vault.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-155` | `(module)` | `test_successful_private_document_upload` | 134 | 8 asserts [asyncio] | 1. Verify successful upload of private document to Supabase and DB recording. | PASS |
| `UT-BE-156` | `(module)` | `test_unsupported_file_types_rejected` | 174 | 3 asserts [parametrized] | 2. Verify rejection of unsupported file extensions and MIME types. | PASS |
| `UT-BE-157` | `(module)` | `test_file_exceeding_10mb_limit_rejected` | 182 | 3 asserts | 3. Verify strict rejection when file exceeds 10 MB limit. | PASS |
| `UT-BE-158` | `(module)` | `test_new_version_creation_and_retention` | 192 | 6 asserts [asyncio] | 4 & 5. Verify consecutive version creation and retention of previous versions. | PASS |
| `UT-BE-159` | `(module)` | `test_signed_url_generation_and_expiry` | 238 | 4 asserts [asyncio] | 6. Verify signed view URL generation with 5-minute expiry (300 seconds). | PASS |
| `UT-BE-160` | `(module)` | `test_unauthorized_view_rejected` | 277 | 2 asserts [asyncio] | 7. Verify rejection of unauthorized users attempting to view documents. | PASS |
| `UT-BE-161` | `(module)` | `test_authorized_reviewer_can_view_any_document` | 304 | 1 asserts [asyncio] | 8. Verify authorized reviewers/admins can access any verification document. | PASS |
| `UT-BE-162` | `(module)` | `test_sensitive_number_masking` | 335 | 4 asserts | 9. Verify sensitive document numbers are properly masked. | PASS |
| `UT-BE-163` | `(module)` | `test_supabase_storage_upload_failure_handling` | 348 | 2 asserts [asyncio] | 10. Verify that storage upload failures raise errors and do not persist DB records. | PASS |

### `backend/tests/test_dynamic_pricing.py` (5 cases — Dynamic Seat Pricing)

**Target Module(s):** `backend/services/dynamic_pricing.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-164` | `(module)` | `test_compute_multiplier_demand_thresholds` | 25 | 10 asserts | Compute multiplier demand thresholds | PASS |
| `UT-BE-165` | `(module)` | `test_compute_multiplier_time_to_show_and_event_types` | 56 | 12 asserts | Compute multiplier time to show and event types | PASS |
| `UT-BE-166` | `(module)` | `test_compute_multiplier_peak_offpeak_and_clamping` | 94 | 7 asserts | Compute multiplier peak offpeak and clamping | PASS |
| `UT-BE-167` | `(module)` | `test_apply_multiplier_and_pricing_summary` | 125 | 7 asserts | Apply multiplier and pricing summary | PASS |
| `UT-BE-168` | `(module)` | `test_get_show_pricing_db_paths` | 149 | 3 asserts [asyncio] | Get show pricing db paths | PASS |

### `backend/tests/test_email_verification.py` (8 cases — Auth & Users)

**Target Module(s):** `backend/firebase_admin_setup.py, backend/routers/auth.py, backend/routers/reviews.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-169` | `(module)` | `test_is_email_verified` | 58 | 1 asserts [parametrized] | Is email verified | PASS |
| `UT-BE-170` | `(module)` | `test_switching_the_check_off_lets_everyone_in` | 62 | 1 asserts | Switching the check off lets everyone in | PASS |
| `UT-BE-171` | `(module)` | `test_protected_endpoints_refuse_unverified_accounts` | 69 | 3 asserts | Protected endpoints refuse unverified accounts | PASS |
| `UT-BE-172` | `(module)` | `test_protected_endpoints_accept_verified_accounts` | 78 | 1 asserts [parametrized] | Protected endpoints accept verified accounts | PASS |
| `UT-BE-173` | `(module)` | `test_optional_login_treats_unverified_accounts_as_guests` | 83 | 2 asserts | Optional login treats unverified accounts as guests | PASS |
| `UT-BE-174` | `(module)` | `test_login_refuses_unverified_accounts_before_creating_a_session` | 92 | 4 asserts | Login refuses unverified accounts before creating a session | PASS |
| `UT-BE-175` | `(module)` | `test_login_works_once_verified` | 102 | 2 asserts | Login works once verified | PASS |
| `UT-BE-176` | `(module)` | `test_registration_is_saved_before_the_email_is_verified` | 113 | 2 asserts | The profile is stored right after sign-up, before the user clicks the link. | PASS |

### `backend/tests/test_error_handling.py` (4 cases — Core Platform & Security)

**Target Module(s):** `backend/error_handling.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-177` | `(module)` | `test_unhandled_error_returns_json_500_with_cors_headers` | 32 | 3 asserts | Unhandled error returns json 500 with cors headers | PASS |
| `UT-BE-178` | `(module)` | `test_error_details_are_not_sent_to_the_client` | 40 | 1 asserts | Error details are not sent to the client | PASS |
| `UT-BE-179` | `(module)` | `test_normal_requests_are_untouched` | 46 | 3 asserts | Normal requests are untouched | PASS |
| `UT-BE-180` | `(module)` | `test_main_app_puts_the_error_middleware_inside_cors` | 54 | 1 asserts | Main app puts the error middleware inside cors | PASS |

### `backend/tests/test_event_details.py` (13 cases — Browse & Discovery)

**Target Module(s):** `backend/routers/browse.py, backend/routers/manager.py, backend/services/event_images.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-181` | `(module)` | `test_poster_is_resized_and_saved_as_jpeg` | 28 | 2 asserts | Poster is resized and saved as jpeg | PASS |
| `UT-BE-182` | `(module)` | `test_backdrop_keeps_its_shape_within_1920x1080` | 35 | 1 asserts | Backdrop keeps its shape within 1920x1080 | PASS |
| `UT-BE-183` | `(module)` | `test_transparent_png_is_flattened` | 40 | 1 asserts | Transparent png is flattened | PASS |
| `UT-BE-184` | `(module)` | `test_bad_uploads_are_rejected` | 54 | 1 asserts [parametrized] | Bad uploads are rejected | PASS |
| `UT-BE-185` | `(module)` | `test_upload_route_returns_the_public_url` | 68 | 3 asserts [asyncio] | Upload route returns the public url | PASS |
| `UT-BE-186` | `(module)` | `test_upload_route_turns_bad_images_into_400` | 79 | 3 asserts [asyncio] | Upload route turns bad images into 400 | PASS |
| `UT-BE-187` | `(module)` | `test_create_saves_every_detail_from_the_form` | 107 | 5 asserts [asyncio] | Create saves every detail from the form | PASS |
| `UT-BE-188` | `(module)` | `test_editing_saves_cast_artists_and_images` | 128 | 4 asserts [asyncio] | Editing saves cast artists and images | PASS |
| `UT-BE-189` | `(module)` | `test_clearing_the_release_date_stores_null` | 145 | 1 asserts [asyncio] | Clearing the release date stores null | PASS |
| `UT-BE-190` | `(module)` | `test_editing_still_checks_ownership` | 153 | 2 asserts [asyncio] | Editing still checks ownership | PASS |
| `UT-BE-191` | `(module)` | `test_a_concert_gets_no_film_certificate` | 161 | 1 asserts [asyncio] | A concert gets no film certificate | PASS |
| `UT-BE-192` | `(module)` | `test_a_movie_without_certificate_defaults_to_ua` | 169 | 1 asserts [asyncio] | A movie without certificate defaults to ua | PASS |
| `UT-BE-193` | `(module)` | `test_event_images_processing_and_upload` | 177 | 11 asserts [asyncio] | Event images processing and upload | PASS |

### `backend/tests/test_event_types.py` (10 cases — Events & Venues)

**Target Module(s):** `backend/routers/seats.py, backend/routers/manager.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-194` | `(module)` | `test_non_movie_events_have_no_formats` | 18 | 2 asserts [parametrized] | Non movie events have no formats | PASS |
| `UT-BE-195` | `(module)` | `test_movies_keep_their_formats_without_duplicates` | 23 | 1 asserts | Movies keep their formats without duplicates | PASS |
| `UT-BE-196` | `(module)` | `test_movies_default_to_2d` | 27 | 3 asserts | Movies default to 2d | PASS |
| `UT-BE-197` | `(module)` | `test_creating_a_concert_stores_no_formats` | 46 | 1 asserts [asyncio] | Creating a concert stores no formats | PASS |
| `UT-BE-198` | `(module)` | `test_creating_a_movie_stores_2d_by_default` | 53 | 1 asserts [asyncio] | Creating a movie stores 2d by default | PASS |
| `UT-BE-199` | `(module)` | `test_changing_a_movie_to_a_concert_clears_its_formats` | 67 | 1 asserts [asyncio] | Changing a movie to a concert clears its formats | PASS |
| `UT-BE-200` | `(module)` | `test_formats_sent_for_a_theatre_event_are_ignored` | 75 | 1 asserts [asyncio] | Formats sent for a theatre event are ignored | PASS |
| `UT-BE-201` | `(module)` | `test_updating_other_fields_leaves_formats_alone` | 83 | 1 asserts [asyncio] | Updating other fields leaves formats alone | PASS |
| `UT-BE-202` | `(module)` | `test_display_layout` | 106 | 1 asserts [parametrized] | Display layout | PASS |
| `UT-BE-203` | `(module)` | `test_live_events_never_get_a_screen` | 112 | 1 asserts [parametrized, parametrized] | Live events never get a screen | PASS |

### `backend/tests/test_firebase_token_verification.py` (7 cases — Core Platform & Security)

**Target Module(s):** `backend/firebase_admin_setup.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-204` | `(module)` | `test_accepts_token_verified_by_firebase` | 45 | 1 asserts | Accepts token verified by firebase | PASS |
| `UT-BE-205` | `(module)` | `test_rejects_former_development_tokens` | 55 | 2 asserts [parametrized] | Rejects former development tokens | PASS |
| `UT-BE-206` | `(module)` | `test_rejects_jwt_with_forged_signature` | 61 | 1 asserts | Rejects jwt with forged signature | PASS |
| `UT-BE-207` | `(module)` | `test_rejects_when_firebase_admin_is_not_initialised` | 68 | 1 asserts | Rejects when firebase admin is not initialised | PASS |
| `UT-BE-208` | `(module)` | `test_rejects_verified_claims_without_uid` | 76 | 1 asserts | Rejects verified claims without uid | PASS |
| `UT-BE-209` | `(module)` | `test_rejects_empty_token` | 86 | 1 asserts [parametrized] | Rejects empty token | PASS |
| `UT-BE-210` | `(module)` | `test_auth_dependency_returns_401_for_unverified_tokens` | 95 | 2 asserts [parametrized] | Auth dependency returns 401 for unverified tokens | PASS |

### `backend/tests/test_geo_nearby.py` (11 cases — Discovery & Geo Filtering)

**Target Module(s):** `backend/services/geo_service.py, backend/routers/browse.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-211` | `(module)` | `test_haversine_known_distances` | 16 | 3 asserts | Haversine known distances | PASS |
| `UT-BE-212` | `(module)` | `test_city_names_and_aliases_resolve` | 24 | 4 asserts | City names and aliases resolve | PASS |
| `UT-BE-213` | `(module)` | `test_city_list_has_valid_unique_points` | 31 | 2 asserts | City list has valid unique points | PASS |
| `UT-BE-214` | `(module)` | `test_venue_uses_own_coordinates_before_city_centre` | 38 | 3 asserts | Venue uses own coordinates before city centre | PASS |
| `UT-BE-215` | `(module)` | `test_only_venues_inside_the_radius_are_returned_nearest_first` | 46 | 3 asserts | Only venues inside the radius are returned nearest first | PASS |
| `UT-BE-216` | `(module)` | `test_browse_needs_both_lat_and_lng` | 67 | 2 asserts [asyncio] | Browse needs both lat and lng | PASS |
| `UT-BE-217` | `(module)` | `test_radius_applies_to_everything_except_concerts` | 74 | 4 asserts [asyncio] | Radius applies to everything except concerts | PASS |
| `UT-BE-218` | `(module)` | `test_venues_with_distance_keeps_far_venues_and_skips_unknown_places` | 88 | 2 asserts | Venues with distance keeps far venues and skips unknown places | PASS |
| `UT-BE-219` | `(module)` | `test_browse_nearby_joins_distances_into_the_query` | 97 | 3 asserts [asyncio] | Browse nearby joins distances into the query | PASS |
| `UT-BE-220` | `(module)` | `test_india_cities_endpoint_lists_cities` | 116 | 1 asserts [asyncio] | India cities endpoint lists cities | PASS |
| `UT-BE-221` | `(module)` | `test_geo_precision_partial_coords_and_radius_boundary` | 121 | 4 asserts | Geo precision partial coords and radius boundary | PASS |

### `backend/tests/test_identity_validators.py` (19 cases — Organizer KYC & Identity)

**Target Module(s):** `backend/services/identity_validators.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-222` | `(module)` | `test_valid_pan_for_each_business_type` | 43 | 3 asserts [parametrized] | Verify that structurally valid PANs with matching holder categories pass. | PASS |
| `UT-BE-223` | `(module)` | `test_pan_case_insensitivity_and_whitespace` | 51 | 1 asserts | Verify that lowercase PANs and surrounding whitespace are safely cleaned. | PASS |
| `UT-BE-224` | `(module)` | `test_pan_without_business_type` | 57 | 2 asserts | Verify that PAN structure alone is validated when business_type is omitted. | PASS |
| `UT-BE-225` | `(module)` | `test_invalid_pan_structures` | 78 | 4 asserts [parametrized] | Verify rejection of malformed or invalid PAN structures. | PASS |
| `UT-BE-226` | `(module)` | `test_pan_business_type_mismatch` | 99 | 4 asserts [parametrized] | Verify that mismatch between 4th character and declared business type is rejected. | PASS |
| `UT-BE-227` | `(module)` | `test_pan_invalid_business_type_string` | 108 | 2 asserts | Verify handling when an unsupported business type is passed as string. | PASS |
| `UT-BE-228` | `(module)` | `test_calculate_gstin_checksum_known_values` | 119 | 2 asserts | Verify official GSTN Luhn Mod-36 checksum calculation against verified examples. | PASS |
| `UT-BE-229` | `(module)` | `test_valid_gstin` | 128 | 2 asserts | Verify that structurally valid GSTINs with correct checksums pass. | PASS |
| `UT-BE-230` | `(module)` | `test_valid_gstin_with_matching_pan` | 136 | 1 asserts | Verify that a valid GSTIN matches its embedded PAN. | PASS |
| `UT-BE-231` | `(module)` | `test_gstin_pan_mismatch` | 144 | 3 asserts | Verify rejection when GSTIN's embedded PAN differs from supplied PAN. | PASS |
| `UT-BE-232` | `(module)` | `test_invalid_gstin_checksum` | 154 | 3 asserts | Verify detection of altered or tampered 15th checksum character. | PASS |
| `UT-BE-233` | `(module)` | `test_invalid_gstin_structures` | 179 | 2 asserts [parametrized] | Verify rejection of malformed GSTINs (bad length, bad state code, bad format, bad checksum). | PASS |
| `UT-BE-234` | `(module)` | `test_valid_ifsc_codes` | 201 | 2 asserts [parametrized] | Verify valid 11-character Indian Financial System Codes. | PASS |
| `UT-BE-235` | `(module)` | `test_ifsc_case_and_whitespace` | 208 | 1 asserts | Verify case normalization and trimming on IFSC codes. | PASS |
| `UT-BE-236` | `(module)` | `test_invalid_ifsc_codes` | 228 | 2 asserts [parametrized] | Verify rejection of invalid IFSC codes. | PASS |
| `UT-BE-237` | `(module)` | `test_validate_organizer_identity_all_valid` | 239 | 3 asserts | Verify coordinated multi-field validation when all fields match. | PASS |
| `UT-BE-238` | `(module)` | `test_validate_organizer_identity_with_mismatch` | 252 | 5 asserts | Verify coordinated validation detects mixed errors accurately. | PASS |
| `UT-BE-239` | `(module)` | `test_disclaimer_included_on_all_results` | 270 | 1 asserts | Verify compliance disclaimer is attached to validation result metadata. | PASS |
| `UT-BE-240` | `(module)` | `test_identity_validators_additional_edge_cases` | 276 | 8 asserts | Identity validators additional edge cases | PASS |

### `backend/tests/test_manager_analytics.py` (17 cases — Manager Analytics)

**Target Module(s):** `backend/routers/manager_analytics.py, backend/services/manager_analytics.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-241` | `(module)` | `test_resolve_range_last_n_days_includes_today` | 38 | 2 asserts | Resolve range last n days includes today | PASS |
| `UT-BE-242` | `(module)` | `test_resolve_range_custom_dates` | 43 | 1 asserts | Resolve range custom dates | PASS |
| `UT-BE-243` | `(module)` | `test_resolve_range_rejects_bad_custom_ranges` | 53 | 1 asserts [parametrized] | Resolve range rejects bad custom ranges | PASS |
| `UT-BE-244` | `(module)` | `test_pct_change` | 58 | 3 asserts | Pct change | PASS |
| `UT-BE-245` | `(module)` | `test_manager_sees_only_own_organization` | 69 | 2 asserts [asyncio] | Manager sees only own organization | PASS |
| `UT-BE-246` | `(module)` | `test_admin_sees_all_organizations` | 80 | 1 asserts [asyncio] | Admin sees all organizations | PASS |
| `UT-BE-247` | `(module)` | `test_manager_without_organization_is_flagged` | 90 | 1 asserts [asyncio] | Manager without organization is flagged | PASS |
| `UT-BE-248` | `(module)` | `test_invalid_event_id_is_rejected` | 99 | 2 asserts [asyncio] | Invalid event id is rejected | PASS |
| `UT-BE-249` | `(module)` | `test_bad_custom_range_returns_400` | 107 | 3 asserts [asyncio] | Bad custom range returns 400 | PASS |
| `UT-BE-250` | `(module)` | `test_overview_with_no_sales_returns_zeroes` | 120 | 11 asserts [asyncio] | Overview with no sales returns zeroes | PASS |
| `UT-BE-251` | `(module)` | `test_overview_scope_for_admin` | 144 | 1 asserts [asyncio] | Overview scope for admin | PASS |
| `UT-BE-252` | `(module)` | `test_event_detail_invalid_id_is_404` | 154 | 2 asserts [asyncio] | Event detail invalid id is 404 | PASS |
| `UT-BE-253` | `(module)` | `test_event_of_another_organization_is_404` | 162 | 3 asserts [asyncio] | Event of another organization is 404 | PASS |
| `UT-BE-254` | `(module)` | `test_event_detail_returned_for_own_event` | 173 | 2 asserts [asyncio] | Event detail returned for own event | PASS |
| `UT-BE-255` | `(module)` | `test_overview_rich_calculations_slots_leads_and_alerts` | 183 | 39 asserts [asyncio] | Overview rich calculations slots leads and alerts | PASS |
| `UT-BE-256` | `(module)` | `test_build_event_detail_metrics_and_distribution` | 330 | 9 asserts [asyncio] | Build event detail metrics and distribution | PASS |
| `UT-BE-257` | `(module)` | `test_analytics_boundaries_event_filter_and_transfer_counts` | 371 | 23 asserts [asyncio] | Analytics boundaries event filter and transfer counts | PASS |

### `backend/tests/test_manager_ownership.py` (9 cases — Manager Authorization)

**Target Module(s):** `backend/routers/manager.py, backend/routers/venue_verification.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-258` | `(module)` | `test_every_manager_endpoint_requires_a_manager_or_admin_login` | 40 | 1 asserts | Every manager endpoint requires a manager or admin login | PASS |
| `UT-BE-259` | `(module)` | `test_manager_gets_404_for_another_organizations_row` | 69 | 2 asserts [asyncio, parametrized] | Manager gets 404 for another organizations row | PASS |
| `UT-BE-260` | `(module)` | `test_invalid_ids_answer_404_without_querying` | 82 | 2 asserts [asyncio] | Invalid ids answer 404 without querying | PASS |
| `UT-BE-261` | `(module)` | `test_owner_can_delete_own_show` | 91 | 1 asserts [asyncio] | Owner can delete own show | PASS |
| `UT-BE-262` | `(module)` | `test_admin_skips_ownership_checks` | 100 | 0 asserts [asyncio] | Admin skips ownership checks | PASS |
| `UT-BE-263` | `(module)` | `test_event_and_show_lists_are_filtered_for_managers` | 108 | 2 asserts [asyncio] | Event and show lists are filtered for managers | PASS |
| `UT-BE-264` | `(module)` | `test_admin_lists_are_unfiltered` | 120 | 1 asserts [asyncio] | Admin lists are unfiltered | PASS |
| `UT-BE-265` | `(module)` | `test_manager_venue_list_is_own_plus_approved` | 128 | 2 asserts [asyncio] | Manager venue list is own plus approved | PASS |
| `UT-BE-266` | `(module)` | `test_manager_cannot_schedule_show_for_another_organizations_event` | 139 | 3 asserts [asyncio] | Manager cannot schedule show for another organizations event | PASS |

### `backend/tests/test_manager_roles.py` (8 cases — Manager Operations)

**Target Module(s):** `backend/routers/manager.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-267` | `(module)` | `test_is_admin_reads_roles_list` | 42 | 5 asserts | Is admin reads roles list | PASS |
| `UT-BE-268` | `(module)` | `test_manager_creates_unverified_venue_with_draft_case` | 51 | 5 asserts [asyncio] | Manager creates unverified venue with draft case | PASS |
| `UT-BE-269` | `(module)` | `test_admin_creates_approved_venue_without_case` | 72 | 1 asserts [asyncio] | Admin creates approved venue without case | PASS |
| `UT-BE-270` | `(module)` | `test_admin_creates_event_without_organizer_profile` | 83 | 1 asserts [asyncio] | Admin creates event without organizer profile | PASS |
| `UT-BE-271` | `(module)` | `test_admin_creates_show_without_verification_guards` | 95 | 3 asserts [asyncio] | Admin creates show without verification guards | PASS |
| `UT-BE-272` | `(module)` | `test_create_show_rejected_when_screen_has_no_seats_and_no_zones` | 116 | 3 asserts [asyncio] | Create show rejected when screen has no seats and no zones | PASS |
| `UT-BE-273` | `(module)` | `test_create_show_allowed_when_screen_has_no_seats_but_has_zones` | 133 | 1 asserts [asyncio] | Create show allowed when screen has no seats but has zones | PASS |
| `UT-BE-274` | `(module)` | `test_manager_venues_coupons_screens_events_and_shows_full_paths` | 152 | 48 asserts [asyncio] | Manager venues coupons screens events and shows full paths | PASS |

### `backend/tests/test_multi_venue_layouts.py` (4 cases — Venues & Layouts)

**Target Module(s):** `backend/routers/bookings.py, backend/routers/seats.py, backend/routers/manager.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-275` | `(module)` | `test_get_seat_map_with_zones_and_layout` | 21 | 6 asserts [asyncio] | Get seat map with zones and layout | PASS |
| `UT-BE-276` | `(module)` | `test_lock_and_release_zone` | 74 | 5 asserts [asyncio] | Lock and release zone | PASS |
| `UT-BE-277` | `(module)` | `test_zone_booking_flow` | 103 | 4 asserts [asyncio] | Zone booking flow | PASS |
| `UT-BE-278` | `(module)` | `test_manager_create_screen_with_custom_tiers` | 133 | 7 asserts [asyncio] | Manager create screen with custom tiers | PASS |

### `backend/tests/test_organizer_application.py` (7 cases — Organizer Verification)

**Target Module(s):** `backend/routers/notifications.py, backend/routers/organizer_verification.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-279` | `(module)` | `test_get_document_checklist` | 183 | 6 asserts [asyncio] | 1. Verify checklist returns required and optional documents per business type. | PASS |
| `UT-BE-280` | `(module)` | `test_save_draft_with_pan_and_bank` | 197 | 7 asserts [asyncio] | 2. Verify saving an application draft masks identifiers and stores bank account. | PASS |
| `UT-BE-281` | `(module)` | `test_save_draft_pan_validation_failure` | 224 | 3 asserts [asyncio] | 3. Verify draft save rejects PAN when category does not match business type. | PASS |
| `UT-BE-282` | `(module)` | `test_resume_saved_draft` | 243 | 4 asserts [asyncio] | 4. Verify organizer can retrieve previously saved drafts. | PASS |
| `UT-BE-283` | `(module)` | `test_pre_submission_validation_missing_documents` | 267 | 3 asserts [asyncio] | 5. Verify submit fails if required documents have not been uploaded. | PASS |
| `UT-BE-284` | `(module)` | `test_successful_application_submission` | 293 | 4 asserts [asyncio] | 6. Verify successful submission transitions status to SUBMITTED and logs notification. | PASS |
| `UT-BE-285` | `(module)` | `test_re_edit_on_submitted_application_rejected` | 335 | 3 asserts [asyncio] | 7. Verify editing an application in SUBMITTED state is rejected. | PASS |

### `backend/tests/test_organizer_review_and_management.py` (15 cases — Organizer Verification)

**Target Module(s):** `backend/services/risk_assessment.py, backend/routers/organizer_admin.py, backend/services/bank_verification.py, backend/services/duplicate_detection.py, backend/services/trust_tier_service.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-286` | `(module)` | `test_mock_bank_verification_success` | 207 | 5 asserts | Verify standard bank account returns VERIFIED with derived bank name. | PASS |
| `UT-BE-287` | `(module)` | `test_mock_bank_verification_invalid_ifsc` | 221 | 2 asserts | Invalid IFSC format returns INVALID_IFSC and verified=False. | PASS |
| `UT-BE-288` | `(module)` | `test_mock_bank_verification_name_mismatch` | 232 | 3 asserts | Name containing 'mismatch' triggers simulated NAME_MISMATCH. | PASS |
| `UT-BE-289` | `(module)` | `test_mock_bank_verification_failure_trigger` | 244 | 2 asserts | Account ending in 0000 triggers destination bank failure. | PASS |
| `UT-BE-290` | `(module)` | `test_duplicate_collision_detection` | 260 | 5 asserts [asyncio] | Verify collisions detected without exposing plaintext values. | PASS |
| `UT-BE-291` | `(module)` | `test_risk_assessment_calculation` | 289 | 6 asserts | Risk engine calculates flags and levels correctly. | PASS |
| `UT-BE-292` | `(module)` | `test_risk_assessment_all_flags_boundaries_and_clamp` | 316 | 18 asserts | Verify exact weights, boundary thresholds (30 MEDIUM, 60 HIGH, 100 clamp), and recommendations. | PASS |
| `UT-BE-293` | `(module)` | `test_atomic_claim_and_release` | 389 | 3 asserts [asyncio] | Reviewer can claim and release an application. | PASS |
| `UT-BE-294` | `(module)` | `test_document_review_requires_comment_on_rejection` | 418 | 3 asserts [asyncio] | Rejecting a document requires a reviewer comment. | PASS |
| `UT-BE-295` | `(module)` | `test_overall_approval_decision` | 449 | 3 asserts [asyncio] | Approving an organizer updates trust tier and emits notification. | PASS |
| `UT-BE-296` | `(module)` | `test_overall_rejection_requires_reason` | 487 | 3 asserts [asyncio] | Rejecting an application without a reason fails validation. | PASS |
| `UT-BE-297` | `(module)` | `test_suspend_and_reactivate_organizer` | 519 | 4 asserts [asyncio] | Admin can suspend an approved organizer and reactivate them with reason. | PASS |
| `UT-BE-298` | `(module)` | `test_payout_eligibility_approved_vs_unverified` | 561 | 5 asserts [asyncio] | Payout eligibility enforces approved status and verified bank. | PASS |
| `UT-BE-299` | `(module)` | `test_suspended_organizer_payout_rejected` | 598 | 2 asserts [asyncio] | Suspended organizer is immediately denied payout eligibility. | PASS |
| `UT-BE-300` | `(module)` | `test_organizer_admin_queue_directory_claim_doc_and_lifecycle_errors` | 618 | 30 asserts [asyncio] | Organizer admin queue directory claim doc and lifecycle errors | PASS |

### `backend/tests/test_organizer_verification.py` (18 cases — Organizer KYC & Compliance)

**Target Module(s):** `backend/routers/organizer_verification.py, backend/services/verification_security.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-301` | `(module)` | `test_business_types_specification` | 50 | 1 asserts | Verify all 5 required business entity types are defined. | PASS |
| `UT-BE-302` | `(module)` | `test_case_types_specification` | 57 | 1 asserts | Verify case types for shared polymorphic foundations with Person B. | PASS |
| `UT-BE-303` | `(module)` | `test_document_types_specification` | 64 | 1 asserts | Verify all 12 required document types (Person A + Person B + Shared). | PASS |
| `UT-BE-304` | `(module)` | `test_verification_and_review_statuses` | 84 | 9 asserts | Verify verification status and review status lifecycles. | PASS |
| `UT-BE-305` | `(module)` | `test_mask_pan` | 102 | 5 asserts | Verify PAN masking keeps prefix and suffix while obscuring digits. | PASS |
| `UT-BE-306` | `(module)` | `test_mask_gstin` | 112 | 3 asserts | Verify GSTIN masking obscures middle identification numbers. | PASS |
| `UT-BE-307` | `(module)` | `test_mask_bank_account` | 119 | 4 asserts | Verify bank account masking preserves only the final 4 digits. | PASS |
| `UT-BE-308` | `(module)` | `test_hash_salted_value_deterministic` | 127 | 6 asserts | Verify that salted hashes are deterministic and one-way. | PASS |
| `UT-BE-309` | `(module)` | `test_sanitize_sensitive_dict` | 149 | 6 asserts | Verify sensitive dictionary scrubber masks raw PAN, GSTIN, and Bank Account values. | PASS |
| `UT-BE-310` | `(module)` | `test_dynamic_salt_pepper_resolution` | 168 | 1 asserts | Verify that environment salt changes dynamically alter the pepper without restart. | PASS |
| `UT-BE-311` | `(module)` | `test_organizer_profile_create_validation` | 180 | 4 asserts | Verify validation on organizer profile creation. | PASS |
| `UT-BE-312` | `(module)` | `test_bank_account_model_validation` | 202 | 2 asserts | Verify bank account model validations. | PASS |
| `UT-BE-313` | `(module)` | `test_trust_tier_rule_model` | 219 | 3 asserts | Verify trust tier rules schema. | PASS |
| `UT-BE-314` | `(module)` | `test_person_b_venue_document_support` | 237 | 3 asserts | Ensure Person B can create verification documents for VENUE cases using venue-specific document types without model modification. | PASS |
| `UT-BE-315` | `(module)` | `test_person_b_fingerprint_support` | 259 | 3 asserts | Ensure Person B can register duplicate fingerprints for venues (e.g. cinema licence collision detection). | PASS |
| `UT-BE-316` | `(module)` | `test_shared_notification_foundation` | 276 | 2 asserts | Verify shared notification model supports both Person A and Person B events. | PASS |
| `UT-BE-317` | `(module)` | `test_all_six_required_personas_present` | 292 | 12 asserts | Verify all 6 required personas exist in the fixture catalog: 1. Individual organizer 2. Sole proprietor 3. Company 4. Organizer awaiting verification (PENDING) 5. Approved organizer (APPROVED) 6. Organizer whose application needs changes (CHANGES_REQUESTED) | PASS |
| `UT-BE-318` | `(module)` | `test_migration_and_rollback_sql_files_exist` | 349 | 13 asserts | Verify migration and rollback files exist and contain required tables. | PASS |

### `backend/tests/test_path_ids.py` (9 cases — Core Platform & Security)

**Target Module(s):** `backend/path_ids.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-319` | `(module)` | `test_routes_with_ids_were_found` | 53 | 2 asserts | Routes with ids were found | PASS |
| `UT-BE-320` | `(module)` | `test_malformed_id_returns_404_without_database` | 60 | 2 asserts [parametrized] | Malformed id returns 404 without database | PASS |
| `UT-BE-321` | `(module)` | `test_issue_example_without_login` | 69 | 1 asserts | Issue example without login | PASS |
| `UT-BE-322` | `(module)` | `test_is_uuid_rejects_bad_values` | 75 | 1 asserts [parametrized] | Is uuid rejects bad values | PASS |
| `UT-BE-323` | `(module)` | `test_is_uuid_accepts_uuid` | 79 | 1 asserts | Is uuid accepts uuid | PASS |
| `UT-BE-324` | `(module)` | `test_valid_ids_pass` | 90 | 0 asserts [asyncio] | Valid ids pass | PASS |
| `UT-BE-325` | `(module)` | `test_non_id_params_are_not_checked` | 95 | 0 asserts [asyncio] | Non id params are not checked | PASS |
| `UT-BE-326` | `(module)` | `test_one_bad_id_among_good_ones_is_rejected` | 101 | 2 asserts [asyncio] | One bad id among good ones is rejected | PASS |
| `UT-BE-327` | `(module)` | `test_seat_map_of_unknown_show_returns_404` | 108 | 2 asserts [asyncio] | Seat map of unknown show returns 404 | PASS |

### `backend/tests/test_payments.py` (6 cases — Payment Gateway)

**Target Module(s):** `backend/routers/payments.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-328` | `(module)` | `test_checkout_uses_paise_and_persists_order` | 35 | 3 asserts [asyncio] | Checkout uses paise and persists order | PASS |
| `UT-BE-329` | `(module)` | `test_checkout_reuses_the_pending_order` | 47 | 1 asserts [asyncio] | Checkout reuses the pending order | PASS |
| `UT-BE-330` | `(module)` | `test_zero_price_is_rejected_before_calling_razorpay` | 59 | 2 asserts [asyncio] | Zero price is rejected before calling razorpay | PASS |
| `UT-BE-331` | `(module)` | `test_provider_errors_return_recoverable_responses` | 76 | 3 asserts [asyncio, parametrized] | Provider errors return recoverable responses | PASS |
| `UT-BE-332` | `(module)` | `test_verification_retry_returns_existing_receipt_without_writes` | 89 | 1 asserts [asyncio] | Verification retry returns existing receipt without writes | PASS |
| `UT-BE-333` | `(module)` | `test_payments_routes_auth_validation_and_success_paths` | 109 | 23 asserts [asyncio] | Payments routes auth validation and success paths | PASS |

### `backend/tests/test_production_settings.py` (10 cases — Core Platform & Security)

**Target Module(s):** `backend/config.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-334` | `(module)` | `test_development_skips_the_checks` | 28 | 0 asserts | Development skips the checks | PASS |
| `UT-BE-335` | `(module)` | `test_production_with_all_settings_starts` | 34 | 0 asserts | Production with all settings starts | PASS |
| `UT-BE-336` | `(module)` | `test_production_refuses_a_missing_pepper` | 38 | 1 asserts | Production refuses a missing pepper | PASS |
| `UT-BE-337` | `(module)` | `test_production_refuses_open_or_plain_http_origins` | 45 | 1 asserts [parametrized] | Production refuses open or plain http origins | PASS |
| `UT-BE-338` | `(module)` | `test_production_refuses_unverified_database_tls` | 51 | 1 asserts | Production refuses unverified database tls | PASS |
| `UT-BE-339` | `(module)` | `test_database_tls_verifies_by_default_in_production` | 57 | 1 asserts | Database tls verifies by default in production | PASS |
| `UT-BE-340` | `(module)` | `test_database_tls_keeps_the_old_behaviour_in_development` | 65 | 1 asserts | Database tls keeps the old behaviour in development | PASS |
| `UT-BE-341` | `(module)` | `test_database_tls_can_be_disabled_for_local_docker` | 72 | 1 asserts | Database tls can be disabled for local docker | PASS |
| `UT-BE-342` | `(module)` | `test_database_tls_rejects_unknown_modes` | 77 | 1 asserts | Database tls rejects unknown modes | PASS |
| `UT-BE-343` | `(module)` | `test_cors_origins_are_parsed_from_the_env` | 83 | 1 asserts | Cors origins are parsed from the env | PASS |

### `backend/tests/test_rate_limit.py` (15 cases — Platform Security & Rate Limiting)

**Target Module(s):** `backend/rate_limit.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-344` | `(module)` | `test_limiter_blocks_after_limit_and_recovers` | 43 | 3 asserts | Limiter blocks after limit and recovers | PASS |
| `UT-BE-345` | `(module)` | `test_limiter_keys_are_independent` | 53 | 3 asserts | Limiter keys are independent | PASS |
| `UT-BE-346` | `(module)` | `test_endpoint_returns_429_with_message_and_retry_after` | 60 | 4 asserts | Endpoint returns 429 with message and retry after | PASS |
| `UT-BE-347` | `(module)` | `test_429_still_carries_cors_headers` | 70 | 2 asserts | 429 still carries cors headers | PASS |
| `UT-BE-348` | `(module)` | `test_window_reopens_after_time_passes` | 79 | 2 asserts | Window reopens after time passes | PASS |
| `UT-BE-349` | `(module)` | `test_logged_in_users_are_counted_separately` | 89 | 3 asserts | Logged in users are counted separately | PASS |
| `UT-BE-350` | `(module)` | `test_ip_rule_is_shared_by_everyone_on_that_ip` | 98 | 3 asserts | Ip rule is shared by everyone on that ip | PASS |
| `UT-BE-351` | `(module)` | `test_global_limit_applies_to_unmatched_routes` | 106 | 3 asserts | Global limit applies to unmatched routes | PASS |
| `UT-BE-352` | `(module)` | `test_global_limit_is_per_user_when_logged_in` | 113 | 3 asserts | Global limit is per user when logged in | PASS |
| `UT-BE-353` | `(module)` | `test_ip_backstop_stops_floods_of_fake_tokens` | 122 | 2 asserts | Ip backstop stops floods of fake tokens | PASS |
| `UT-BE-354` | `(module)` | `test_health_and_preflight_are_never_limited` | 130 | 2 asserts | Health and preflight are never limited | PASS |
| `UT-BE-355` | `(module)` | `test_x_forwarded_for_only_trusted_when_enabled` | 142 | 6 asserts | X forwarded for only trusted when enabled | PASS |
| `UT-BE-356` | `(module)` | `test_disabled_switch_lets_everything_through` | 157 | 1 asserts | Disabled switch lets everything through | PASS |
| `UT-BE-357` | `(module)` | `test_limiter_exact_retry_after_sweep_and_header_guards` | 170 | 16 asserts | Limiter exact retry after sweep and header guards | PASS |
| `UT-BE-358` | `(module)` | `test_default_rules_env_bool_sweep_and_rate_limit_headers` | 218 | 15 asserts | Default rules env bool sweep and rate limit headers | PASS |

### `backend/tests/test_recommendations.py` (23 cases — Personalization & Recommendations)

**Target Module(s):** `backend/routers/recommendations.py, backend/services/recommendations.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-359` | `(module)` | `test_words_and_artist_names` | 97 | 3 asserts | Words and artist names | PASS |
| `UT-BE-360` | `(module)` | `test_clean_list_trims_dedupes_and_caps` | 103 | 3 asserts | Clean list trims dedupes and caps | PASS |
| `UT-BE-361` | `(module)` | `test_parse_reasons_keeps_known_ids_only` | 111 | 2 asserts | Parse reasons keeps known ids only | PASS |
| `UT-BE-362` | `(module)` | `test_location_keeps_nearby_shows_and_all_concerts` | 120 | 3 asserts [asyncio] | Location keeps nearby shows and all concerts | PASS |
| `UT-BE-363` | `(module)` | `test_trending_orders_by_recent_bookings` | 131 | 2 asserts [asyncio] | Trending orders by recent bookings | PASS |
| `UT-BE-364` | `(module)` | `test_picks_follow_bookings_and_skip_booked_events` | 142 | 2 asserts [asyncio] | Picks follow bookings and skip booked events | PASS |
| `UT-BE-365` | `(module)` | `test_preferences_alone_give_picks_with_labels` | 152 | 4 asserts [asyncio] | Preferences alone give picks with labels | PASS |
| `UT-BE-366` | `(module)` | `test_rating_alone_is_not_a_match` | 165 | 2 asserts [asyncio] | Rating alone is not a match | PASS |
| `UT-BE-367` | `(module)` | `test_guest_gets_trending_only` | 176 | 4 asserts [asyncio] | Guest gets trending only | PASS |
| `UT-BE-368` | `(module)` | `test_new_user_without_history_falls_back_to_trending` | 185 | 2 asserts [asyncio] | New user without history falls back to trending | PASS |
| `UT-BE-369` | `(module)` | `test_model_reasons_are_added_and_cached` | 192 | 5 asserts [asyncio] | Model reasons are added and cached | PASS |
| `UT-BE-370` | `(module)` | `test_slow_model_returns_picks_without_reasons` | 213 | 6 asserts [asyncio] | Slow model returns picks without reasons | PASS |
| `UT-BE-371` | `(module)` | `test_model_errors_do_not_break_recommendations` | 233 | 2 asserts [asyncio] | Model errors do not break recommendations | PASS |
| `UT-BE-372` | `(module)` | `test_ai_can_be_switched_off` | 245 | 1 asserts [asyncio] | Ai can be switched off | PASS |
| `UT-BE-373` | `(module)` | `test_view_of_bad_or_unpublished_event_is_404` | 259 | 4 asserts [asyncio] | View of bad or unpublished event is 404 | PASS |
| `UT-BE-374` | `(module)` | `test_view_is_recorded_for_the_logged_in_user` | 271 | 3 asserts [asyncio] | View is recorded for the logged in user | PASS |
| `UT-BE-375` | `(module)` | `test_saving_preferences_cleans_the_lists` | 280 | 1 asserts [asyncio] | Saving preferences cleans the lists | PASS |
| `UT-BE-376` | `(module)` | `test_preferences_body_limits_the_list_size` | 288 | 1 asserts | Preferences body limits the list size | PASS |
| `UT-BE-377` | `(module)` | `test_half_a_location_is_rejected` | 294 | 2 asserts [asyncio] | Half a location is rejected | PASS |
| `UT-BE-378` | `(module)` | `test_saved_or_viewed_events_are_not_picked_again` | 301 | 1 asserts [asyncio] | Saved or viewed events are not picked again | PASS |
| `UT-BE-379` | `(module)` | `test_card_shows_the_preferred_city` | 309 | 2 asserts [asyncio] | Card shows the preferred city | PASS |
| `UT-BE-380` | `(module)` | `test_model_gets_only_the_listed_facts` | 321 | 5 asserts [asyncio] | Model gets only the listed facts | PASS |
| `UT-BE-381` | `(module)` | `test_recommendations_scoring_cache_ai_reasons_and_router_endpoints` | 349 | 20 asserts [asyncio] | Recommendations scoring cache ai reasons and router endpoints | PASS |

### `backend/tests/test_remaining_services.py` (8 cases — Shared Services & Notifications)

**Target Module(s):** `backend/routers/verification_admin.py, backend/services/ai_review_summary_service.py, backend/services/avatar_storage.py, backend/services/cancellation_notification_service.py, backend/services/email_service.py, backend/services/qr_service.py, backend/services/support_email_service.py, backend/services/terms_service.py, backend/services/venue_review.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-382` | `(module)` | `test_qr_service_generates_decodable_png_base64` | 36 | 2 asserts | Qr service generates decodable png base64 | PASS |
| `UT-BE-383` | `(module)` | `test_terms_service_resolution_hashing_and_acceptance` | 44 | 8 asserts [asyncio] | Terms service resolution hashing and acceptance | PASS |
| `UT-BE-384` | `(module)` | `test_venue_review_claim_case` | 70 | 5 asserts [asyncio] | Venue review claim case | PASS |
| `UT-BE-385` | `(module)` | `test_verification_admin_routes` | 88 | 11 asserts [asyncio] | Verification admin routes | PASS |
| `UT-BE-386` | `(module)` | `test_ai_review_summary_service` | 143 | 7 asserts [asyncio] | Ai review summary service | PASS |
| `UT-BE-387` | `(module)` | `test_avatar_storage_processing_and_http` | 190 | 12 asserts [asyncio] | Avatar storage processing and http | PASS |
| `UT-BE-388` | `(module)` | `test_email_and_notification_services` | 237 | 5 asserts [asyncio] | Email and notification services | PASS |
| `UT-BE-389` | `(module)` | `test_avatar_storage_validation_upload_and_delete` | 325 | 12 asserts [asyncio] | Avatar storage validation upload and delete | PASS |

### `backend/tests/test_reviews_endpoints.py` (9 cases — Reviews & Ratings)

**Target Module(s):** `backend/routers/reviews.py, backend/schemas/reviews.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-390` | `(module)` | `test_review_schema_validators_and_constraints` | 70 | 24 asserts | Review schema validators and constraints | PASS |
| `UT-BE-391` | `(module)` | `test_review_helper_functions_and_schedule_validation` | 130 | 12 asserts | Review helper functions and schedule validation | PASS |
| `UT-BE-392` | `(module)` | `test_get_optional_user_branches` | 156 | 5 asserts [asyncio] | Get optional user branches | PASS |
| `UT-BE-393` | `(module)` | `test_get_event_reviews_aggregations_filters_and_comments` | 185 | 17 asserts [asyncio] | Get event reviews aggregations filters and comments | PASS |
| `UT-BE-394` | `(module)` | `test_get_my_review_and_ai_summary_branches` | 307 | 17 asserts [asyncio] | Get my review and ai summary branches | PASS |
| `UT-BE-395` | `(module)` | `test_submit_update_delete_and_versioning_endpoints` | 401 | 22 asserts [asyncio] | Submit update delete and versioning endpoints | PASS |
| `UT-BE-396` | `(module)` | `test_upvote_comments_pin_export_and_moderation` | 579 | 22 asserts [asyncio] | Upvote comments pin export and moderation | PASS |
| `UT-BE-397` | `(module)` | `test_reviews_http_routing_wiring` | 688 | 1 asserts | Reviews http routing wiring | PASS |
| `UT-BE-398` | `(module)` | `test_reviews_router_sort_filters_fresh_boundary_and_report_grouping` | 703 | 24 asserts [asyncio] | Reviews router sort filters fresh boundary and report grouping | PASS |

### `backend/tests/test_seats.py` (8 cases — Seat Allocation)

**Target Module(s):** `backend/routers/seats.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-399` | `(module)` | `test_a_two_user_seat_locking` | 36 | 4 asserts [asyncio] | Account A locks a seat; Account B is rejected with 409 and seat is unavailable. | PASS |
| `UT-BE-400` | `(module)` | `test_b_simultaneous_lock_requests` | 60 | 3 asserts [asyncio] | Simultaneous lock requests on the same seat: exactly one succeeds, the other gets 409. | PASS |
| `UT-BE-401` | `(module)` | `test_c_seat_release` | 84 | 3 asserts [asyncio] | Account A locks a seat and then releases it; broadcast event is emitted. | PASS |
| `UT-BE-402` | `(module)` | `test_d_lock_expiration` | 104 | 4 asserts [asyncio] | Expired locks are cleaned up and broadcast as released; new user can claim expired seat. | PASS |
| `UT-BE-403` | `(module)` | `test_e_failed_lock_rollback` | 155 | 5 asserts [asyncio] | If one seat in a multi-seat lock request fails, previously locked seats in the batch are rolled back. | PASS |
| `UT-BE-404` | `(module)` | `test_f_websocket_endpoint_with_validate_path_ids` | 181 | 1 asserts | WebSocket connection works without TypeError from validate_path_ids and receives broadcasts. | PASS |
| `UT-BE-405` | `(module)` | `test_g_multi_instance_notification` | 198 | 4 asserts [asyncio] | PostgreSQL NOTIFY payload is published on broadcast and remote events are relayed to local WebSockets. | PASS |
| `UT-BE-406` | `(module)` | `test_h_display_layout_zones_terms_and_dynamic_seat_map` | 216 | 27 asserts [asyncio] | H display layout zones terms and dynamic seat map | PASS |

### `backend/tests/test_sessions.py` (15 cases — Core Platform & Security)

**Target Module(s):** `backend/config.py, backend/dependencies.py, backend/services/session_service.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-407` | `(module)` | `test_role_timeout_values` | 32 | 4 asserts | Role timeout values | PASS |
| `UT-BE-408` | `(module)` | `test_role_timeout_mapping` | 39 | 7 asserts | Role timeout mapping | PASS |
| `UT-BE-409` | `(module)` | `test_create_session_customer` | 53 | 3 asserts [asyncio] | Create session customer | PASS |
| `UT-BE-410` | `(module)` | `test_create_session_manager` | 73 | 2 asserts [asyncio] | Create session manager | PASS |
| `UT-BE-411` | `(module)` | `test_create_session_admin` | 91 | 2 asserts [asyncio] | Create session admin | PASS |
| `UT-BE-412` | `(module)` | `test_validate_session_active` | 109 | 3 asserts [asyncio] | Validate session active | PASS |
| `UT-BE-413` | `(module)` | `test_validate_session_expired_by_inactivity` | 132 | 2 asserts [asyncio] | Validate session expired by inactivity | PASS |
| `UT-BE-414` | `(module)` | `test_validate_session_revoked` | 157 | 2 asserts [asyncio] | Validate session revoked | PASS |
| `UT-BE-415` | `(module)` | `test_validate_session_user_mismatch` | 178 | 2 asserts [asyncio] | Validate session user mismatch | PASS |
| `UT-BE-416` | `(module)` | `test_heartbeat_active_session` | 202 | 2 asserts [asyncio] | Heartbeat active session | PASS |
| `UT-BE-417` | `(module)` | `test_heartbeat_expired_session_fails` | 226 | 2 asserts [asyncio] | Heartbeat expired session fails | PASS |
| `UT-BE-418` | `(module)` | `test_get_current_user_with_valid_session` | 251 | 3 asserts [asyncio] | Get current user with valid session | PASS |
| `UT-BE-419` | `(module)` | `test_get_current_user_rejects_expired_session_even_with_valid_token` | 299 | 3 asserts [asyncio] | Get current user rejects expired session even with valid token | PASS |
| `UT-BE-420` | `(module)` | `test_get_current_user_rejects_revoked_session` | 347 | 3 asserts [asyncio] | Get current user rejects revoked session | PASS |
| `UT-BE-421` | `(module)` | `test_session_service_edge_cases_touch_revoke_and_cleanup` | 394 | 17 asserts [asyncio] | Session service edge cases touch revoke and cleanup | PASS |

### `backend/tests/test_support.py` (25 cases — Customer Care & Support)

**Target Module(s):** `backend/routers/support.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-422` | `(module)` | `test_create_support_request_accepts_valid_data` | 88 | 4 asserts | Create support request accepts valid data | PASS |
| `UT-BE-423` | `(module)` | `test_create_support_request_rejects_short_subject` | 102 | 1 asserts | Create support request rejects short subject | PASS |
| `UT-BE-424` | `(module)` | `test_create_support_request_rejects_short_message` | 111 | 1 asserts | Create support request rejects short message | PASS |
| `UT-BE-425` | `(module)` | `test_create_support_request_rejects_invalid_booking_uuid` | 120 | 1 asserts | Create support request rejects invalid booking uuid | PASS |
| `UT-BE-426` | `(module)` | `test_create_support_request_strips_subject_and_message` | 130 | 2 asserts | Create support request strips subject and message | PASS |
| `UT-BE-427` | `(module)` | `test_add_message_rejects_empty_message` | 141 | 1 asserts | Add message rejects empty message | PASS |
| `UT-BE-428` | `(module)` | `test_create_payment_request_gets_high_priority` | 151 | 2 asserts [asyncio] | Create payment request gets high priority | PASS |
| `UT-BE-429` | `(module)` | `test_create_refund_request_gets_high_priority` | 183 | 1 asserts [asyncio] | Create refund request gets high priority | PASS |
| `UT-BE-430` | `(module)` | `test_create_booking_request_requires_booking` | 214 | 3 asserts [asyncio] | Create booking request requires booking | PASS |
| `UT-BE-431` | `(module)` | `test_create_refund_request_requires_booking` | 238 | 3 asserts [asyncio] | Create refund request requires booking | PASS |
| `UT-BE-432` | `(module)` | `test_create_request_rejects_booking_owned_by_another_user` | 260 | 3 asserts [asyncio] | Create request rejects booking owned by another user | PASS |
| `UT-BE-433` | `(module)` | `test_create_request_with_owned_booking_succeeds` | 286 | 2 asserts [asyncio] | Create request with owned booking succeeds | PASS |
| `UT-BE-434` | `(module)` | `test_create_account_request_does_not_require_booking` | 322 | 1 asserts [asyncio] | Create account request does not require booking | PASS |
| `UT-BE-435` | `(module)` | `test_list_my_requests_returns_only_user_requests` | 357 | 2 asserts [asyncio] | List my requests returns only user requests | PASS |
| `UT-BE-436` | `(module)` | `test_list_my_requests_passes_status_filter` | 389 | 3 asserts [asyncio] | List my requests passes status filter | PASS |
| `UT-BE-437` | `(module)` | `test_get_my_request_returns_request_and_messages` | 414 | 4 asserts [asyncio] | Get my request returns request and messages | PASS |
| `UT-BE-438` | `(module)` | `test_get_my_request_rejects_request_belonging_to_another_user` | 449 | 3 asserts [asyncio] | Get my request rejects request belonging to another user | PASS |
| `UT-BE-439` | `(module)` | `test_customer_can_reply_to_open_request` | 470 | 3 asserts [asyncio] | Customer can reply to open request | PASS |
| `UT-BE-440` | `(module)` | `test_customer_cannot_reply_to_resolved_request` | 504 | 3 asserts [asyncio] | Customer cannot reply to resolved request | PASS |
| `UT-BE-441` | `(module)` | `test_customer_cannot_reply_to_closed_request` | 533 | 2 asserts [asyncio] | Customer cannot reply to closed request | PASS |
| `UT-BE-442` | `(module)` | `test_customer_can_reopen_resolved_request` | 562 | 3 asserts [asyncio] | Customer can reopen resolved request | PASS |
| `UT-BE-443` | `(module)` | `test_customer_cannot_reopen_open_request` | 590 | 3 asserts [asyncio] | Customer cannot reopen open request | PASS |
| `UT-BE-444` | `(module)` | `test_customer_cannot_reopen_closed_request` | 616 | 3 asserts [asyncio] | Customer cannot reopen closed request | PASS |
| `UT-BE-445` | `(module)` | `test_new_request_emails_admin_after_the_response` | 641 | 0 asserts [asyncio] | New request emails admin after the response | PASS |
| `UT-BE-446` | `(module)` | `test_failed_admin_email_does_not_raise` | 664 | 1 asserts [asyncio] | Failed admin email does not raise | PASS |

### `backend/tests/test_support_admin.py` (18 cases — Customer Care & Support)

**Target Module(s):** `backend/routers/support_admin.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-447` | `(module)` | `test_admin_reply_body_accepts_valid_message` | 78 | 2 asserts | Admin reply body accepts valid message | PASS |
| `UT-BE-448` | `(module)` | `test_admin_reply_body_rejects_empty_message` | 88 | 1 asserts | Admin reply body rejects empty message | PASS |
| `UT-BE-449` | `(module)` | `test_status_change_body_accepts_valid_status` | 93 | 1 asserts | Status change body accepts valid status | PASS |
| `UT-BE-450` | `(module)` | `test_status_change_body_rejects_invalid_status` | 99 | 1 asserts | Status change body rejects invalid status | PASS |
| `UT-BE-451` | `(module)` | `test_admin_can_list_all_support_requests` | 109 | 3 asserts [asyncio] | Admin can list all support requests | PASS |
| `UT-BE-452` | `(module)` | `test_admin_list_can_filter_by_status` | 143 | 2 asserts [asyncio] | Admin list can filter by status | PASS |
| `UT-BE-453` | `(module)` | `test_admin_list_can_filter_by_category` | 164 | 2 asserts [asyncio] | Admin list can filter by category | PASS |
| `UT-BE-454` | `(module)` | `test_admin_list_can_search_subject_or_request_number` | 185 | 2 asserts [asyncio] | Admin list can search subject or request number | PASS |
| `UT-BE-455` | `(module)` | `test_admin_can_get_request_detail_with_messages` | 210 | 4 asserts [asyncio] | Admin can get request detail with messages | PASS |
| `UT-BE-456` | `(module)` | `test_admin_get_request_returns_404_for_unknown_request` | 245 | 3 asserts [asyncio] | Admin get request returns 404 for unknown request | PASS |
| `UT-BE-457` | `(module)` | `test_admin_can_reply_to_open_request` | 266 | 4 asserts [asyncio] | Admin can reply to open request | PASS |
| `UT-BE-458` | `(module)` | `test_admin_reply_can_change_status_to_in_progress` | 309 | 1 asserts [asyncio] | Admin reply can change status to in progress | PASS |
| `UT-BE-459` | `(module)` | `test_admin_reply_can_resolve_request` | 343 | 2 asserts [asyncio] | Admin reply can resolve request | PASS |
| `UT-BE-460` | `(module)` | `test_admin_cannot_reply_to_closed_request` | 382 | 3 asserts [asyncio] | Admin cannot reply to closed request | PASS |
| `UT-BE-461` | `(module)` | `test_admin_reply_email_failure_does_not_fail_request` | 409 | 2 asserts [asyncio] | Admin reply email failure does not fail request | PASS |
| `UT-BE-462` | `(module)` | `test_admin_can_change_status_to_in_progress` | 452 | 1 asserts [asyncio] | Admin can change status to in progress | PASS |
| `UT-BE-463` | `(module)` | `test_admin_can_change_status_to_resolved` | 476 | 2 asserts [asyncio] | Admin can change status to resolved | PASS |
| `UT-BE-464` | `(module)` | `test_admin_change_status_returns_404_for_unknown_request` | 502 | 3 asserts [asyncio] | Admin change status returns 404 for unknown request | PASS |

### `backend/tests/test_support_admin_access.py` (2 cases — Customer Care & Support)

**Target Module(s):** `backend/routers/support_admin.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-465` | `(module)` | `test_non_admins_are_refused` | 44 | 1 asserts [parametrized, parametrized] | Non admins are refused | PASS |
| `UT-BE-466` | `(module)` | `test_admin_can_list_requests` | 52 | 1 asserts | Admin can list requests | PASS |

### `backend/tests/test_ticket_transfers.py` (44 cases — Ticket Transfers)

**Target Module(s):** `backend/routers/ticket_transfers.py, backend/services/ticket_transfer.py, backend/services/transfer_email_service.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-467` | `(module)` | `test_parse_recipient` | 80 | 1 asserts [parametrized] | Parse recipient | PASS |
| `UT-BE-468` | `(module)` | `test_parse_recipient_rejects_bad_input` | 89 | 2 asserts [parametrized] | Parse recipient rejects bad input | PASS |
| `UT-BE-469` | `(module)` | `test_unknown_recipient_is_404` | 96 | 3 asserts [asyncio] | Unknown recipient is 404 | PASS |
| `UT-BE-470` | `(module)` | `test_shared_phone_number_asks_for_email` | 104 | 2 asserts [asyncio] | Shared phone number asks for email | PASS |
| `UT-BE-471` | `(module)` | `test_blocked_recipient_cannot_receive` | 111 | 1 asserts [asyncio] | Blocked recipient cannot receive | PASS |
| `UT-BE-472` | `(module)` | `test_create_transfer_success` | 121 | 9 asserts [asyncio] | Create transfer success | PASS |
| `UT-BE-473` | `(module)` | `test_cannot_transfer_someone_elses_booking` | 146 | 2 asserts [asyncio] | Cannot transfer someone elses booking | PASS |
| `UT-BE-474` | `(module)` | `test_recipient_cannot_retransfer_a_received_ticket` | 154 | 3 asserts [asyncio] | Recipient cannot retransfer a received ticket | PASS |
| `UT-BE-475` | `(module)` | `test_transfer_blocked_by_booking_state` | 170 | 3 asserts [asyncio, parametrized] | Transfer blocked by booking state | PASS |
| `UT-BE-476` | `(module)` | `test_cannot_send_to_yourself` | 180 | 2 asserts [asyncio] | Cannot send to yourself | PASS |
| `UT-BE-477` | `(module)` | `test_seat_already_sent_is_rejected` | 189 | 2 asserts [asyncio] | Seat already sent is rejected | PASS |
| `UT-BE-478` | `(module)` | `test_create_transfer_validates_ids` | 203 | 2 asserts [asyncio, parametrized] | Create transfer validates ids | PASS |
| `UT-BE-479` | `(module)` | `test_accept_gives_the_seats_a_new_qr_token` | 214 | 5 asserts [asyncio] | Accept gives the seats a new qr token | PASS |
| `UT-BE-480` | `(module)` | `test_decline` | 228 | 3 asserts [asyncio] | Decline | PASS |
| `UT-BE-481` | `(module)` | `test_only_the_recipient_can_answer` | 238 | 2 asserts [asyncio] | Only the recipient can answer | PASS |
| `UT-BE-482` | `(module)` | `test_accept_refused_when_no_longer_valid` | 252 | 3 asserts [asyncio, parametrized] | Accept refused when no longer valid | PASS |
| `UT-BE-483` | `(module)` | `test_accept_rejects_transfer_expiring_during_request` | 261 | 2 asserts [asyncio] | Accept rejects transfer expiring during request | PASS |
| `UT-BE-484` | `(module)` | `test_response_rejects_transfer_expiring_during_request` | 271 | 2 asserts [asyncio, parametrized] | Response rejects transfer expiring during request | PASS |
| `UT-BE-485` | `(module)` | `test_sender_cancels_pending_transfer` | 283 | 2 asserts [asyncio] | Sender cancels pending transfer | PASS |
| `UT-BE-486` | `(module)` | `test_accepted_transfer_cannot_be_cancelled` | 291 | 2 asserts [asyncio] | Accepted transfer cannot be cancelled | PASS |
| `UT-BE-487` | `(module)` | `test_recipient_cannot_cancel_and_bad_id_is_404` | 299 | 3 asserts [asyncio] | Recipient cannot cancel and bad id is 404 | PASS |
| `UT-BE-488` | `(module)` | `test_received_shows_qr_only_for_valid_accepted_transfers` | 324 | 4 asserts [asyncio] | Received shows qr only for valid accepted transfers | PASS |
| `UT-BE-489` | `(module)` | `test_scan_transfer_qr_admits_once` | 354 | 2 asserts [asyncio] | Scan transfer qr admits once | PASS |
| `UT-BE-490` | `(module)` | `test_scan_transfer_qr_rejections` | 368 | 2 asserts [asyncio, parametrized] | Scan transfer qr rejections | PASS |
| `UT-BE-491` | `(module)` | `test_scan_endpoint_routes_transfer_qr_codes` | 375 | 2 asserts [asyncio] | Scan endpoint routes transfer qr codes | PASS |
| `UT-BE-492` | `(module)` | `test_booking_qr_refused_when_every_seat_was_transferred` | 383 | 3 asserts [asyncio] | Booking qr refused when every seat was transferred | PASS |
| `UT-BE-493` | `(module)` | `test_router_turns_rule_errors_into_http_errors` | 398 | 2 asserts [asyncio] | Router turns rule errors into http errors | PASS |
| `UT-BE-494` | `(module)` | `test_router_emails_the_recipient` | 408 | 2 asserts [asyncio] | Router emails the recipient | PASS |
| `UT-BE-495` | `(module)` | `test_emails_escape_user_text` | 418 | 3 asserts | Emails escape user text | PASS |
| `UT-BE-496` | `(module)` | `test_received_ticket_data_for_accepted_transfer` | 453 | 4 asserts [asyncio] | Received ticket data for accepted transfer | PASS |
| `UT-BE-497` | `(module)` | `test_received_ticket_data_rules` | 467 | 2 asserts [asyncio, parametrized] | Received ticket data rules | PASS |
| `UT-BE-498` | `(module)` | `test_ticket_pdf_and_ready_email` | 473 | 3 asserts | Ticket pdf and ready email | PASS |
| `UT-BE-499` | `(module)` | `test_pdf_route_returns_a_pdf` | 487 | 1 asserts [asyncio] | Pdf route returns a pdf | PASS |
| `UT-BE-500` | `(module)` | `test_accept_emails_the_recipient_their_ticket` | 495 | 2 asserts [asyncio] | Accept emails the recipient their ticket | PASS |
| `UT-BE-501` | `(module)` | `test_decline_does_not_send_a_ticket` | 506 | 1 asserts [asyncio] | Decline does not send a ticket | PASS |
| `UT-BE-502` | `(module)` | `test_unknown_email_creates_unclaimed_invitation` | 514 | 4 asserts [asyncio] | Unknown email creates unclaimed invitation | PASS |
| `UT-BE-503` | `(module)` | `test_only_verified_firebase_email_claims_invites` | 524 | 4 asserts [asyncio] | Only verified firebase email claims invites | PASS |
| `UT-BE-504` | `(module)` | `test_invitation_not_claimed_when_profile_email_differs_from_firebase` | 541 | 1 asserts [asyncio] | Invitation not claimed when profile email differs from firebase | PASS |
| `UT-BE-505` | `(module)` | `test_zone_availability_subtracts_active_allocations` | 551 | 2 asserts [asyncio] | Zone availability subtracts active allocations | PASS |
| `UT-BE-506` | `(module)` | `test_original_qr_zone_count_excludes_only_accepted_transfers` | 560 | 2 asserts [asyncio] | Original qr zone count excludes only accepted transfers | PASS |
| `UT-BE-507` | `(module)` | `test_zone_transfer_reserves_requested_quantity` | 567 | 2 asserts [asyncio] | Zone transfer reserves requested quantity | PASS |
| `UT-BE-508` | `(module)` | `test_zone_transfer_rejects_overallocation` | 580 | 2 asserts [asyncio] | Zone transfer rejects overallocation | PASS |
| `UT-BE-509` | `(module)` | `test_cancelled_transfer_stays_visible_without_qr` | 591 | 3 asserts [asyncio] | Cancelled transfer stays visible without qr | PASS |
| `UT-BE-510` | `(module)` | `test_transfer_helpers_boundaries_phone_normalization_and_errors` | 600 | 25 asserts [asyncio] | Transfer helpers boundaries phone normalization and errors | PASS |

### `backend/tests/test_tickets.py` (18 cases — Tickets, QR & PDF)

**Target Module(s):** `backend/services/ticket_service.py, backend/routers/tickets.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-511` | `(module)` | `test_scan_endpoints_require_scanner_roles_dependency` | 80 | 2 asserts | Both scan endpoints must be protected with SCANNER_ROLES (manager, admin). | PASS |
| `UT-BE-512` | `(module)` | `test_scan_without_token_returns_401` | 92 | 2 asserts | Requests without an Authorization header are rejected with 401. | PASS |
| `UT-BE-513` | `(module)` | `test_scan_with_customer_role_returns_403` | 104 | 2 asserts | Customers attempting to access scan endpoints must receive 403 Forbidden. | PASS |
| `UT-BE-514` | `(module)` | `test_manager_of_another_venue_or_organization_gets_404` | 122 | 3 asserts [asyncio] | A manager from another venue or organization must receive 404 (does not confirm ticket existence). | PASS |
| `UT-BE-515` | `(module)` | `test_venue_manager_can_scan_and_admit_200` | 136 | 8 asserts [asyncio] | The manager who owns the venue can scan and admit the ticket. | PASS |
| `UT-BE-516` | `(module)` | `test_shows_own_manager_can_scan_and_admit_200` | 163 | 8 asserts [asyncio] | The manager who owns the show's organization can scan and admit the ticket. | PASS |
| `UT-BE-517` | `(module)` | `test_admin_can_scan_any_organizations_ticket_200` | 190 | 2 asserts [asyncio] | Admins bypass organization ownership checks and can scan any show's ticket. | PASS |
| `UT-BE-518` | `(module)` | `test_second_scan_rejects_already_used_ticket_409` | 211 | 4 asserts [asyncio] | Subsequent scan attempts on an already-used ticket must be rejected with 409 Conflict. | PASS |
| `UT-BE-519` | `(module)` | `test_scan_ticket_rejects_cancelled_ticket_400` | 226 | 3 asserts [asyncio] | Cancelled tickets must be rejected with 400 Bad Request. | PASS |
| `UT-BE-520` | `(module)` | `test_scan_ticket_by_booking_id_endpoint` | 240 | 3 asserts [asyncio] | Path parameter endpoint /bookings/{booking_id}/scan works with authorization. | PASS |
| `UT-BE-521` | `(module)` | `test_public_verify_returns_minimal_info_without_name_or_email` | 268 | 10 asserts [asyncio] | Public GET verify must be minimal and never return attendee name or email. | PASS |
| `UT-BE-522` | `(module)` | `test_verify_ticket_invalid_id_format` | 294 | 2 asserts [asyncio] | Verify ticket invalid id format | PASS |
| `UT-BE-523` | `(module)` | `test_verify_ticket_not_found` | 303 | 2 asserts [asyncio] | Verify ticket not found | PASS |
| `UT-BE-524` | `(module)` | `test_verify_ticket_already_used` | 312 | 4 asserts [asyncio] | Verify ticket already used | PASS |
| `UT-BE-525` | `(module)` | `test_verify_ticket_cancelled` | 328 | 3 asserts [asyncio] | Verify ticket cancelled | PASS |
| `UT-BE-526` | `(module)` | `test_format_show_datetime_ist_and_edge_cases` | 346 | 8 asserts | Format show datetime ist and edge cases | PASS |
| `UT-BE-527` | `(module)` | `test_build_ticket_pdf_with_and_without_qr` | 358 | 3 asserts | Build ticket pdf with and without qr | PASS |
| `UT-BE-528` | `(module)` | `test_ticket_parse_scan_transfers_confirm_and_download` | 397 | 24 asserts [asyncio] | Ticket parse scan transfers confirm and download | PASS |

### `backend/tests/test_transfer_analytics.py` (4 cases — Ticket Transfers)

**Target Module(s):** `backend/routers/manager_analytics.py, backend/services/manager_analytics.py, backend/services/ticket_transfer.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-529` | `(module)` | `test_transfer_statistics_are_scoped_to_manager` | 11 | 3 asserts [asyncio] | Transfer statistics are scoped to manager | PASS |
| `UT-BE-530` | `(module)` | `test_transfer_statistics_admin_can_see_all_and_rejects_invalid_event` | 22 | 3 asserts [asyncio] | Transfer statistics admin can see all and rejects invalid event | PASS |
| `UT-BE-531` | `(module)` | `test_admin_transfer_list_requires_admin_role` | 36 | 3 asserts [asyncio] | Admin transfer list requires admin role | PASS |
| `UT-BE-532` | `(module)` | `test_admin_transfer_list_paginates` | 50 | 3 asserts [asyncio] | Admin transfer list paginates | PASS |

### `backend/tests/test_transfer_demo_payments.py` (6 cases — Ticket Transfers)

**Target Module(s):** `backend/services/ticket_transfer.py, backend/services/transfer_demo_payments.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-533` | `(module)` | `test_demo_gateway_refuses_live_keys` | 22 | 1 asserts | Demo gateway refuses live keys | PASS |
| `UT-BE-534` | `(module)` | `test_only_matching_captured_payment_can_accept_transfer` | 31 | 1 asserts [asyncio, parametrized] | Only matching captured payment can accept transfer | PASS |
| `UT-BE-535` | `(module)` | `test_refund_target_and_idempotency_follow_transfer_result` | 41 | 5 asserts [asyncio, parametrized] | Refund target and idempotency follow transfer result | PASS |
| `UT-BE-536` | `(module)` | `test_requested_share_cannot_be_accepted_for_free` | 69 | 1 asserts [asyncio] | Requested share cannot be accepted for free | PASS |
| `UT-BE-537` | `(module)` | `test_free_transfer_cannot_open_paid_checkout` | 81 | 1 asserts [asyncio] | Free transfer cannot open paid checkout | PASS |
| `UT-BE-538` | `(module)` | `test_demo_payment_enabled_gateway_checkout_and_reconcile_pending` | 96 | 12 asserts [asyncio] | Demo payment enabled gateway checkout and reconcile pending | PASS |

### `backend/tests/test_transfer_forwarding.py` (18 cases — Ticket Transfers)

**Target Module(s):** `backend/routers/ticket_transfers.py, backend/services/ticket_transfer.py, backend/services/transfer_notifier.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-539` | `(module)` | `test_receiver_forwards_accepted_seat` | 24 | 3 asserts [asyncio] | Receiver forwards accepted seat | PASS |
| `UT-BE-540` | `(module)` | `test_forward_refused_unless_receiver_holds_accepted_unused_tickets` | 42 | 1 asserts [asyncio, parametrized] | Forward refused unless receiver holds accepted unused tickets | PASS |
| `UT-BE-541` | `(module)` | `test_forward_refuses_seats_not_held_or_already_being_forwarded` | 49 | 1 asserts [asyncio] | Forward refuses seats not held or already being forwarded | PASS |
| `UT-BE-542` | `(module)` | `test_cannot_forward_to_yourself` | 57 | 1 asserts [asyncio] | Cannot forward to yourself | PASS |
| `UT-BE-543` | `(module)` | `test_accepting_a_forward_releases_the_forwarders_seats` | 67 | 3 asserts [asyncio] | Accepting a forward releases the forwarders seats | PASS |
| `UT-BE-544` | `(module)` | `test_forward_cannot_be_accepted_once_the_forwarder_lost_the_tickets` | 82 | 1 asserts [asyncio, parametrized] | Forward cannot be accepted once the forwarder lost the tickets | PASS |
| `UT-BE-545` | `(module)` | `test_seat_moved_by_someone_else_blocks_accept` | 89 | 1 asserts [asyncio] | Seat moved by someone else blocks accept | PASS |
| `UT-BE-546` | `(module)` | `test_qr_of_fully_forwarded_tickets_is_rejected` | 100 | 1 asserts [asyncio] | Qr of fully forwarded tickets is rejected | PASS |
| `UT-BE-547` | `(module)` | `test_received_list_flags_forwardable_and_forwarded_seats` | 108 | 3 asserts [asyncio] | Received list flags forwardable and forwarded seats | PASS |
| `UT-BE-548` | `(module)` | `test_overview_has_available_split_and_received` | 128 | 1 asserts [asyncio] | Overview has available split and received | PASS |
| `UT-BE-549` | `(module)` | `test_every_event_has_a_message` | 144 | 1 asserts [parametrized] | Every event has a message | PASS |
| `UT-BE-550` | `(module)` | `test_payment_message_shows_rupees` | 150 | 1 asserts | Payment message shows rupees | PASS |
| `UT-BE-551` | `(module)` | `test_whatsapp_number` | 158 | 1 asserts [parametrized] | Whatsapp number | PASS |
| `UT-BE-552` | `(module)` | `test_sends_email_and_whatsapp_and_records_both` | 181 | 3 asserts [asyncio] | Sends email and whatsapp and records both | PASS |
| `UT-BE-553` | `(module)` | `test_skips_when_not_configured_or_no_phone_and_rich_emails` | 193 | 2 asserts [asyncio] | Skips when not configured or no phone and rich emails | PASS |
| `UT-BE-554` | `(module)` | `test_failed_message_is_retried_until_the_limit` | 206 | 2 asserts [asyncio] | Failed message is retried until the limit | PASS |
| `UT-BE-555` | `(module)` | `test_delivery_never_raises` | 216 | 1 asserts [asyncio] | Delivery never raises | PASS |
| `UT-BE-556` | `(module)` | `test_notifier_whatsapp_email_and_missing_records` | 223 | 12 asserts [asyncio] | Notifier whatsapp email and missing records | PASS |

### `backend/tests/test_transfer_notifications.py` (2 cases — Notifications)

**Target Module(s):** `backend/routers/notifications.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-557` | `(module)` | `test_notification_json_payload_is_returned_as_an_object` | 9 | 3 asserts [asyncio] | Notification json payload is returned as an object | PASS |
| `UT-BE-558` | `(module)` | `test_notification_existing_object_payload_is_preserved` | 28 | 1 asserts [asyncio] | Notification existing object payload is preserved | PASS |

### `backend/tests/test_transfer_reimbursement.py` (5 cases — Ticket Transfers)

**Target Module(s):** `backend/services/transfer_reimbursement.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-559` | `(module)` | `test_account` | 20 | 0 asserts | Account | PASS |
| `UT-BE-560` | `(module)` | `test_create_and_fetch_check_the_same_test_payout` | 33 | 5 asserts | Create and fetch check the same test payout | PASS |
| `UT-BE-561` | `(module)` | `test_live_keys_are_refused_before_connection` | 54 | 1 asserts | Live keys are refused before connection | PASS |
| `UT-BE-562` | `(module)` | `test_mismatched_processed_payout_is_rejected` | 63 | 1 asserts [parametrized] | Mismatched processed payout is rejected | PASS |
| `UT-BE-563` | `(module)` | `test_timeout_preserves_retry_reference` | 69 | 2 asserts | Timeout preserves retry reference | PASS |

### `backend/tests/test_venue_review_rules.py` (4 cases — Venue Verification)

**Target Module(s):** `backend/routers/venue_verification.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-564` | `(module)` | `test_approved_case_cannot_be_rejected_directly` | 7 | 2 asserts | Approved case cannot be rejected directly | PASS |
| `UT-BE-565` | `(module)` | `test_negative_decisions_require_a_reason` | 17 | 2 asserts [parametrized] | Negative decisions require a reason | PASS |
| `UT-BE-566` | `(module)` | `test_rejection_with_reason_is_valid` | 23 | 0 asserts | Rejection with reason is valid | PASS |
| `UT-BE-567` | `(module)` | `test_request_changes_with_reason_is_valid` | 27 | 0 asserts | Request changes with reason is valid | PASS |

### `backend/tests/test_venue_verification.py` (4 cases — Venue Verification)

**Target Module(s):** `backend/routers/venue_verification.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-568` | `(module)` | `test_validate_decision_and_draft_constraints` | 49 | 4 asserts | Validate decision and draft constraints | PASS |
| `UT-BE-569` | `(module)` | `test_venue_application_crud_submit_and_access` | 65 | 17 asserts [asyncio] | Venue application crud submit and access | PASS |
| `UT-BE-570` | `(module)` | `test_venue_document_upload_list_and_download` | 147 | 22 asserts [asyncio] | Venue document upload list and download | PASS |
| `UT-BE-571` | `(module)` | `test_venue_admin_queue_claim_details_decide_and_audit` | 252 | 18 asserts [asyncio] | Venue admin queue claim details decide and audit | PASS |

### `backend/tests/test_verification_services.py` (4 cases — Backend)

**Target Module(s):** `backend/routers/verification_documents.py, backend/services/supabase_storage.py, backend/services/trust_tier_service.py, backend/services/verification.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-572` | `(module)` | `test_supabase_storage_bucket_upload_and_signed_url` | 61 | 17 asserts [asyncio] | Supabase storage bucket upload and signed url | PASS |
| `UT-BE-573` | `(module)` | `test_verification_state_machine_and_claim` | 152 | 29 asserts [asyncio] | Verification state machine and claim | PASS |
| `UT-BE-574` | `(module)` | `test_trust_tier_rules_payout_and_live_show_limits` | 257 | 9 asserts [asyncio] | Trust tier rules payout and live show limits | PASS |
| `UT-BE-575` | `(module)` | `test_verification_documents_router_endpoints` | 322 | 8 asserts [asyncio] | Verification documents router endpoints | PASS |

### `backend/tests/test_verified_events_venues_guard.py` (7 cases — Manager Operations)

**Target Module(s):** `backend/routers/manager.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-576` | `(module)` | `test_manager_cannot_create_event_without_approved_org` | 18 | 3 asserts [asyncio] | Manager cannot create event without approved org | PASS |
| `UT-BE-577` | `(module)` | `test_manager_cannot_create_event_with_unapproved_org` | 36 | 3 asserts [asyncio] | Manager cannot create event with unapproved org | PASS |
| `UT-BE-578` | `(module)` | `test_manager_create_event_with_approved_org` | 59 | 2 asserts [asyncio] | Manager create event with approved org | PASS |
| `UT-BE-579` | `(module)` | `test_create_show_blocked_when_organizer_unapproved` | 81 | 3 asserts [asyncio] | Create show blocked when organizer unapproved | PASS |
| `UT-BE-580` | `(module)` | `test_create_show_blocked_when_venue_unverified` | 114 | 3 asserts [asyncio] | Create show blocked when venue unverified | PASS |
| `UT-BE-581` | `(module)` | `test_create_show_succeeds_when_both_verified` | 147 | 2 asserts [asyncio] | Create show succeeds when both verified | PASS |
| `UT-BE-582` | `(module)` | `test_admin_bypasses_verification_guards` | 189 | 1 asserts [asyncio] | Admin bypasses verification guards | PASS |

### `backend/tests/test_waitlist.py` (8 cases — Waitlist)

**Target Module(s):** `backend/routers/bookings.py, backend/routers/seats.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-583` | `(module)` | `test_join_waitlist_on_sold_out_show_returns_position` | 34 | 2 asserts [asyncio] | Join waitlist on sold out show returns position | PASS |
| `UT-BE-584` | `(module)` | `test_join_waitlist_when_already_joined_returns_existing_position` | 44 | 2 asserts [asyncio] | Join waitlist when already joined returns existing position | PASS |
| `UT-BE-585` | `(module)` | `test_join_waitlist_rejects_show_that_is_not_sold_out` | 53 | 2 asserts [asyncio, parametrized] | Join waitlist rejects show that is not sold out | PASS |
| `UT-BE-586` | `(module)` | `test_join_waitlist_rejects_missing_or_unpublished_show` | 69 | 2 asserts [asyncio, parametrized] | Join waitlist rejects missing or unpublished show | PASS |
| `UT-BE-587` | `(module)` | `test_leave_waitlist_cancels_active_entry` | 77 | 2 asserts [asyncio] | Leave waitlist cancels active entry | PASS |
| `UT-BE-588` | `(module)` | `test_leave_waitlist_without_active_entry_returns_404` | 85 | 2 asserts [asyncio] | Leave waitlist without active entry returns 404 | PASS |
| `UT-BE-589` | `(module)` | `test_list_my_waitlist_returns_entries_with_position` | 93 | 2 asserts [asyncio] | List my waitlist returns entries with position | PASS |
| `UT-BE-590` | `(module)` | `test_list_my_waitlist_empty` | 103 | 1 asserts [asyncio] | List my waitlist empty | PASS |

### `backend/tests/test_wishlist_profile.py` (3 cases — Wishlist & Profile)

**Target Module(s):** `backend/routers/wishlist.py, backend/routers/profile.py`

| ID | Suite | Test Case | Line | Assertions | Description | Status |
|---|---|---|---:|---|---|---|
| `UT-BE-591` | `(module)` | `test_wishlist_crud_routes` | 26 | 9 asserts [asyncio] | Wishlist crud routes | PASS |
| `UT-BE-592` | `(module)` | `test_profile_update_validation_rules` | 85 | 13 asserts | Profile update validation rules | PASS |
| `UT-BE-593` | `(module)` | `test_profile_routes_load_patch_photo` | 119 | 10 asserts [asyncio] | Profile routes load patch photo | PASS |

## 3. Frontend Unit Test Cases (`Vitest` + React Testing Library)

### `frontend/__tests__/api.test.ts` (5 cases — API Client & Session)

**Target Module(s):** `frontend/lib/api.ts`

| ID | Suite (`describe`) | Test Case (`it`) | Line | Assertions | Status |
|---|---|---|---:|---|---|
| `UT-FE-001` | core API client and wrappers | manages active session id in localStorage | 70 | 3 expects | PASS |
| `UT-FE-002` | core API client and wrappers | injects Authorization + X-Session-ID headers and parses JSON/204 responses | 78 | 5 expects | PASS |
| `UT-FE-003` | core API client and wrappers | handles unauthenticated calls, 401 session expiry callback, and network/JSON errors | 98 | 7 expects | PASS |
| `UT-FE-004` | core API client and wrappers | downloads file blobs with auth header and rejects failed responses | 139 | 2 expects | PASS |
| `UT-FE-005` | core API client and wrappers | covers all exported API namespaces, uploads, downloads, and SSE chat streaming | 153 | 23 expects | PASS |

### `frontend/__tests__/apiClients.test.ts` (4 cases — Typed API Clients)

**Target Module(s):** `frontend/lib/analyticsApi.ts, cancellationsApi.ts, notificationsApi.ts, profileApi.ts, reviewsApi.ts, supportApi.ts, supportAdminApi.ts, transfersApi.ts`

| ID | Suite (`describe`) | Test Case (`it`) | Line | Assertions | Status |
|---|---|---|---:|---|---|
| `UT-FE-006` | typed frontend API client modules | covers analyticsApi query building | 63 | 6 expects | PASS |
| `UT-FE-007` | typed frontend API client modules | covers cancellationsApi and notificationsApi endpoints | 86 | 7 expects | PASS |
| `UT-FE-008` | typed frontend API client modules | covers profileApi JSON routes and multipart upload | 109 | 8 expects | PASS |
| `UT-FE-009` | typed frontend API client modules | covers supportApi, supportAdminApi, and transfersApi | 130 | 59 expects | PASS |

### `frontend/__tests__/arenaLayout.test.ts` (5 cases — Multi-Venue Arena Layout)

**Target Module(s):** `frontend/components/arenaLayout.ts`

| ID | Suite (`describe`) | Test Case (`it`) | Line | Assertions | Status |
|---|---|---|---:|---|---|
| `UT-FE-010` | arenaLayout geometry helpers | exports seat size constant and detects fan pit zones | 19 | 4 expects | PASS |
| `UT-FE-011` | arenaLayout geometry helpers | computes horseshoe front-stage layout with sorted rings and premium bands | 26 | 12 expects | PASS |
| `UT-FE-012` | arenaLayout geometry helpers | computes full 360-degree bowl layout for center stage | 42 | 5 expects | PASS |
| `UT-FE-013` | arenaLayout geometry helpers | generates SVG ring sector and full-circle even-odd paths | 51 | 7 expects | PASS |
| `UT-FE-014` | arenaLayout geometry helpers | verifies exact geometry, coordinates, rotations, blocks, and natural row sorting | 68 | 38 expects | PASS |

### `frontend/__tests__/calendar.test.ts` (5 cases — Calendar & Showtime Formatting)

**Target Module(s):** `frontend/lib/calendar.ts`

| ID | Suite (`describe`) | Test Case (`it`) | Line | Assertions | Status |
|---|---|---|---:|---|---|
| `UT-FE-015` | calendar helpers | returns null when start_time is missing or invalid | 10 | 4 expects | PASS |
| `UT-FE-016` | calendar helpers | uses explicit end_time when valid and after start_time | 17 | 7 expects | PASS |
| `UT-FE-017` | calendar helpers | falls back to duration_minutes or default 180 minutes when end_time is invalid, equal, or <= start | 48 | 6 expects | PASS |
| `UT-FE-018` | calendar helpers | builds Google Calendar template URL and valid folded ICS output with 2-hour alarm | 85 | 23 expects | PASS |
| `UT-FE-019` | calendar helpers | downloads an ICS blob using DOM anchor element and revokes object URL | 137 | 9 expects | PASS |

### `frontend/__tests__/components.test.tsx` (9 cases — UI Components & Hooks)

**Target Module(s):** `frontend/components/EventPoster.tsx, SessionTimeoutModal.tsx, TermsAndConditionsModal.tsx, CancelConfirmationModal.tsx, RefundProgressTracker.tsx, useWishlist.ts`

| ID | Suite (`describe`) | Test Case (`it`) | Line | Assertions | Status |
|---|---|---|---:|---|---|
| `UT-FE-020` | Frontend React hooks and UI components | renders EventPoster image and falls back on error or missing src | 72 | 4 expects | PASS |
| `UT-FE-021` | Frontend React hooks and UI components | renders SessionTimeoutModal countdown and triggers stay/logout callbacks | 101 | 4 expects | PASS |
| `UT-FE-022` | Frontend React hooks and UI components | requires agreement checkbox before accepting TermsAndConditionsModal | 130 | 3 expects | PASS |
| `UT-FE-023` | Frontend React hooks and UI components | submits CancelConfirmationModal with selected reason and comments | 160 | 2 expects | PASS |
| `UT-FE-024` | Frontend React hooks and UI components | renders RefundProgressTracker states from props | 197 | 2 expects | PASS |
| `UT-FE-025` | Frontend React hooks and UI components | renders RefundProgressTracker async loading, INITIATED, PROCESSING, and FAILED states | 210 | 19 expects | PASS |
| `UT-FE-026` | Frontend React hooks and UI components | renders CancelConfirmationModal with start_time, policy_description, Go Back, and loading state | 277 | 8 expects | PASS |
| `UT-FE-027` | Frontend React hooks and UI components | covers TermsAndConditionsModal closed/warning timer/submitting and CancelConfirmationModal ineligible branches | 344 | 11 expects | PASS |
| `UT-FE-028` | Frontend React hooks and UI components | manages useWishlist save, remove, rollback, and logged-out redirect | 440 | 9 expects | PASS |

### `frontend/__tests__/emailVerification.test.ts` (3 cases — Email Verification Guard)

**Target Module(s):** `frontend/lib/emailVerification.ts`

| ID | Suite (`describe`) | Test Case (`it`) | Line | Assertions | Status |
|---|---|---|---:|---|---|
| `UT-FE-029` | emailVerification helpers | detects when an email/password user still needs verification | 21 | 5 expects | PASS |
| `UT-FE-030` | emailVerification helpers | builds verify-email redirect paths | 29 | 4 expects | PASS |
| `UT-FE-031` | emailVerification helpers | sends verification email and retries without continue URL on unauthorized-continue-uri | 38 | 4 expects | PASS |

### `frontend/__tests__/errorMessages.test.ts` (3 cases — Error Message Sanitization)

**Target Module(s):** `frontend/lib/errorMessages.ts`

| ID | Suite (`describe`) | Test Case (`it`) | Line | Assertions | Status |
|---|---|---|---:|---|---|
| `UT-FE-032` | error message sanitizers | maps known Firebase codes and strips raw Firebase internals | 10 | 20 expects | PASS |
| `UT-FE-033` | error message sanitizers | maps HTTP status codes, 422 payloads, and hides internal details | 40 | 27 expects | PASS |
| `UT-FE-034` | error message sanitizers | maps network and generic errors safely | 131 | 13 expects | PASS |

### `frontend/__tests__/faqs.test.ts` (3 cases — Support FAQs & Categories)

**Target Module(s):** `frontend/lib/faqs.ts`

| ID | Suite (`describe`) | Test Case (`it`) | Line | Assertions | Status |
|---|---|---|---:|---|---|
| `UT-FE-035` | FAQ catalog and search helpers | exports structured FAQs across categories | 5 | 2 expects | PASS |
| `UT-FE-036` | FAQ catalog and search helpers | returns empty array when no 3+ char words exist or nothing matches | 12 | 3 expects | PASS |
| `UT-FE-037` | FAQ catalog and search helpers | ranks keyword matches higher than body-text matches and respects limit | 18 | 3 expects | PASS |

### `frontend/__tests__/geo.test.ts` (4 cases — Geolocation & Distance)

**Target Module(s):** `frontend/lib/geo.ts`

| ID | Suite (`describe`) | Test Case (`it`) | Line | Assertions | Status |
|---|---|---|---:|---|---|
| `UT-FE-038` | geo helpers | exports standard nearby radius | 16 | 1 expects | PASS |
| `UT-FE-039` | geo helpers | computes haversine distance accurately | 20 | 3 expects | PASS |
| `UT-FE-040` | geo helpers | labels nearby points as city name within 15km and Near city otherwise | 29 | 4 expects | PASS |
| `UT-FE-041` | geo helpers | formats exact and approximate distances properly including default argument | 36 | 9 expects | PASS |

### `frontend/__tests__/identity-validators.test.ts` (4 cases — Identity & Phone Validation)

**Target Module(s):** `frontend/lib/identity-validators.ts`

| ID | Suite (`describe`) | Test Case (`it`) | Line | Assertions | Status |
|---|---|---|---:|---|---|
| `UT-FE-042` | frontend identity validators | validates PAN format, length, whitespace, and every business type holder character | 12 | 15 expects | PASS |
| `UT-FE-043` | frontend identity validators | computes GSTIN Mod-36 checksum and validates structure, embedded PAN, and checksum | 33 | 12 expects | PASS |
| `UT-FE-044` | frontend identity validators | validates IFSC format, length, whitespace, and 5th character zero rule | 57 | 6 expects | PASS |
| `UT-FE-045` | frontend identity validators | coordinates multi-field organizer validation across optional/partial fields | 66 | 8 expects | PASS |

### `frontend/__tests__/layouts.test.ts` (2 cases — Seat Layout Utilities)

**Target Module(s):** `frontend/lib/layouts.ts`

| ID | Suite (`describe`) | Test Case (`it`) | Line | Assertions | Status |
|---|---|---|---:|---|---|
| `UT-FE-046` | venue layout helpers | checks natural layout fit per event type | 5 | 16 expects | PASS |
| `UT-FE-047` | venue layout helpers | returns contextual warnings for mismatched combinations | 24 | 13 expects | PASS |

### `frontend/__tests__/maps.test.ts` (2 cases — Maps URL Construction)

**Target Module(s):** `frontend/lib/maps.ts`

| ID | Suite (`describe`) | Test Case (`it`) | Line | Assertions | Status |
|---|---|---|---:|---|---|
| `UT-FE-048` | maps helpers | prefers pinned coordinates over text address | 5 | 1 expects | PASS |
| `UT-FE-049` | maps helpers | falls back to venue address and handles missing/invalid coordinates | 15 | 5 expects | PASS |

### `frontend/__tests__/recentlyViewed.test.ts` (2 cases — Recently Viewed Storage)

**Target Module(s):** `frontend/lib/recentlyViewed.ts`

| ID | Suite (`describe`) | Test Case (`it`) | Line | Assertions | Status |
|---|---|---|---:|---|---|
| `UT-FE-050` | recentlyViewed localStorage helpers | adds items newest-first, deduplicates, and caps at RECENTLY_VIEWED_MAX | 32 | 8 expects | PASS |
| `UT-FE-051` | recentlyViewed localStorage helpers | handles corrupted storage safely and clears stored history | 56 | 4 expects | PASS |

