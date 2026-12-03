# Payment gateway: refunds, reporting and reliability (teammate B)

Status of the eight teammate B requirements from the payment gateway work split.

| ID | Requirement | Status |
|----|-------------|--------|
| FR-09 | Fix refund tracking and display | Done |
| FR-11 | Match bookings to gateway records | Done (needs migration 0044) |
| FR-13 | Retry with another payment method | Done |
| FR-14 | Import settlement reports | Done (needs migration 0044) |
| NFR-01 | Append-only payment audit trail | Done (needs migration 0043) |
| NFR-05 | Checkout within two seconds | Measured, see below |
| NFR-07 | 99.9% payment availability | Monitoring built; unverified until 30 days of data |
| NFR-08 | Peak payment concurrency | Tested with 50 concurrent users: no duplicate bookings, orders or charges |

## FR-09 Refund tracking

- The refund webhook read `bookings.event_title`, which does not exist. It now joins `shows` and `events`.
- `backend/services/refund_status.py` and `frontend/lib/refundStatus.ts` map every stored spelling
  (`PROCESSED`, `REFUNDED`, `PROCESSING`, `REFUND_FAILED`, ...) to four states:
  `pending`, `refunded`, `failed`, `not_applicable`. Customer pages, the admin page and all API responses use them.
- The admin "Refunded (Completed)" filter matches both `REFUNDED` and `PROCESSED` rows.
- A refund started in the background stays `pending` until Razorpay's `refund.processed` webhook arrives
  (it used to show "processed" straight away). A failed background request marks the refund `failed`.
- Repeated or late webhooks do not undo a finished refund. `refund.processed` also marks the payment refunded.

## FR-11 Reconciliation

`GET /api/admin/payments/reconciliation?from=YYYY-MM-DD&to=YYYY-MM-DD` (admin only, up to 92 days, dates in India time)
and the **Admin → Payments → Reconciliation** tab.

Local payments are joined to Razorpay payments by payment ID, falling back to order ID, and compared on
amount, currency, order ID, refunded amount, booking status after a full refund, and settlement amount.
Each row is `matched`, `mismatched` (with the differing fields), `missing_at_gateway`, `missing_locally`
(captured at Razorpay without a booking payment), or `excluded` (ticket-transfer test payments).
Refunds made through ticket transfers on the original payment are counted on the local side.

## FR-14 Settlements

`POST /api/admin/payments/settlements/import` with `{"from_date", "to_date", "use_fixture"}` (up to 31 days) and
`GET /api/admin/payments/settlements`. Settlements are stored with gateway ID, date, gross, fees, tax, net and UTR;
the transactions inside them (from Razorpay's settlement recon report) go to `payment_settlement_items`.
Both tables upsert on the gateway IDs, so re-imports never duplicate (checked on a real PostgreSQL 16:
importing the sample twice leaves 2 settlements and 4 transactions).

Razorpay test accounts have no settlement feed, so imports and matching were verified with
`backend/fixtures/razorpay_settlements_sample.json` ("Import sample data" button). **Validation against a real
provider feed is pending** until a live or settlement-enabled account is available.

## FR-13 Retry with another payment method

`GET /api/payments/booking/{id}/attempts` checks every earlier attempt on the booking's open Razorpay order
(10 second limit) and returns one state:

| State | Meaning | Customer can |
|-------|---------|--------------|
| `none` | no attempt yet | pay |
| `failed` | every attempt failed | pay again with any method ("Try another payment method") |
| `pending` | an attempt is authorized or in progress | check again only |
| `captured` | money was taken | wait for confirmation, never pay again |
| `unknown` | Razorpay could not be reached | check again only |

`POST /api/payments/orders` runs the same check before reopening an order and returns 409 when a new charge
could double charge. The payment page shows the last failed method and reason, and keeps
"Retry payment verification" available while a payment is pending.

## NFR-01 Audit trail

Migration `0043_payment_audit_log.sql` adds `payment_audit_log`. `backend/services/payment_audit.py` writes one row
per order creation, verification, attempt check, refund request, refund webhook, settlement import and
reconciliation run, on its own connection so a rolled-back checkout is still recorded.

- **Sanitized**: card data, credentials, signatures, emails, phone numbers, names, addresses, UPI IDs and bank
  details are replaced with `[redacted]`; strings and lists are size-limited.
- **Append-only**: triggers reject `UPDATE`, `DELETE` and `TRUNCATE` for every role, including the table owner.
  Browser roles have no access. `backend/tests/test_payment_audit.py` checks this against a real Postgres
  (passed locally on PostgreSQL 16; runs in CI).
- **Retention (agreed 1 Dec 2026)**: 8 years, the books-of-account period in the Companies Act 2013,
  s.128. Only `SELECT purge_payment_audit_log();` can remove rows, and only rows older than that.
- Admins can read the trail at `GET /api/admin/payments/audit?booking_id=…`.

## NFR-05 Checkout timing

`node scripts/perf/checkout_timing.mjs --runs 30` times from the click on Pay until a payment method is visible
in the Razorpay widget. It uses the installed Google Chrome, Razorpay test keys from `backend/.env` (it refuses
live keys) and creates ₹1 test orders. Each run uses a fresh browser context, so the widget loads with an empty
cache, which is slower than a returning visitor.

Result on 1 Dec 2026 (`results/nfr05_checkout_harness_2026-12-01.json`):

| Environment | Samples | p50 | p90 | p95 | Max | Within 2 s |
|-------------|---------|-----|-----|-----|-----|------------|
| MacBook (arm64, 8 CPU), Chrome 158 headless, home broadband, Razorpay test mode | 30 | 1.37 s | 1.45 s | 2.39 s | 2.40 s | 93.3% |

Typical checkout meets the target. The slowest 1 in 15 runs did not, so judged at p95 the target is **not met**.
This harness creates the order straight at Razorpay; the real `/api/payments/orders` also runs a few database
queries. To time the real page, sign in once and save the session, then run with
`--url "http://localhost:3000/payment?booking_id=<pending booking>" --storage auth.json`.

## NFR-07 Availability

`GET /api/admin/payments/availability?days=30` and the **Availability** tab. Every audited payment operation is
one attempt. `rejected` (bad signature, wrong booking, validation) is a client error and not counted.
Two figures are reported: end-to-end availability and TicketFlow-only availability (gateway failures excluded).
The verdict stays **unverified** until there are at least 30 days and 1000 attempts of data, because fewer
attempts cannot tell 99.9% from 100%.

## NFR-08 Concurrency

Workload (agreed 1 Dec 2026): **50 customers paying at the same moment**. Each one double-clicks Pay
(2 concurrent order requests), checks earlier attempts, and has the Razorpay success callback arrive twice
(2 concurrent verify requests): 250 requests in one burst.

`scripts/perf/payment_concurrency.py` seeds 50 users with pending bookings in a **local** database, starts the
real API (`scripts/perf/payment_load_app.py`, a load-test login instead of Firebase), runs the burst and then
checks the database. Both scripts refuse to run against a non-local database or live Razorpay keys.

Result on 1 Dec 2026 (`results/nfr08_concurrency_50users_2026-12-01.json`), MacBook arm64, uvicorn with 1 worker,
asyncpg pool of 10, local PostgreSQL 16 with every migration, Razorpay test mode (orders created for real):

| Measure | Result |
|---------|--------|
| Requests / time | 250 in 7.3 s (34 requests/s) |
| Errors | 0 (0 server errors, 0 timeouts) |
| Razorpay rate limits hit | 0 |
| Create order p50 / p95 | 2.2 s / 4.2 s |
| Attempt check p50 / p95 | 3.3 s / 4.0 s |
| Verify p50 / p95 | 0.9 s / 2.2 s |
| Bookings confirmed | 50 of 50 |
| Razorpay orders | 50 (exactly 1 per booking; both clicks got the same order) |
| Payments (charges) / receipts | 50 / 50 (exactly 1 per booking; the second verify returned the same receipt) |
| Seats | 50 booked, 0 in two bookings |
| Audit rows | 300 written, none lost |

The first run found a real problem: every audit row took a second database connection while the request held
one, so 50 users starved the pool of 10 (106 s, a timeout, most audit rows lost). Audit rows are now queued and
written by one background task on its own connection; the run above is after that fix.

Latency under the burst comes from 50 requests sharing 10 database connections while each order request waits
on Razorpay. If this matters at the real peak, the next steps are a larger pool and not holding a connection
during the Razorpay call.

A Razorpay rate limit ("Too many requests") on order creation returns `503` with `Retry-After: 5` and creates
nothing (unit test).

### Combined recovery benchmark

The combined stack sends a signed capture fixture to the real webhook endpoint before sending both browser
callbacks. The fixture-only mode also simulates order creation. The provider mode creates unpaid Razorpay
Test Mode orders and simulates capture locally. The previous 250-request result above is the pre-recovery baseline.

| Mode | Result | Booking and ticket checks |
|------|--------|---------------------------|
| [Local fixtures](results/nfr08_concurrency_combined_fixture_50users_2026-12-01_172013.json) | 300 of 300 requests succeeded in 1.74 s | 50 bookings confirmed, one order, payment record, ticket and receipt each, no duplicate seats |
| [Razorpay Test Mode repeat](results/nfr08_concurrency_combined_provider_50users_2026-12-01_171918.json) | 30 of 297 attempted requests failed or timed out in 85.98 s | 49 bookings confirmed and no duplicates, so the provider-backed peak run remains unverified |

The provider run recorded four order requests with HTTP 503. That run did not capture `Retry-After`
headers, so its rate-limit count is unknown. The current harness counts only 503 responses with that header
as rate limits. Neither benchmark charges a payment method.

### Run it yourself

```bash
brew install postgresql@16
PG=/opt/homebrew/opt/postgresql@16/bin
$PG/initdb -D /tmp/tf-pg -U postgres --auth=trust && $PG/pg_ctl -D /tmp/tf-pg -o "-p 5433" -l /tmp/tf-pg.log start
$PG/createdb -h localhost -p 5433 -U postgres ticketflow_test
$PG/psql -h localhost -p 5433 -U postgres -d ticketflow_test -c "CREATE SCHEMA auth; CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS 'SELECT NULL::uuid';"
for f in database/migrations/*.sql; do $PG/psql -h localhost -p 5433 -U postgres -d ticketflow_test -q -v ON_ERROR_STOP=1 -f "$f"; done
cd backend
export DATABASE_URL=postgresql://postgres@localhost:5433/ticketflow_test DATABASE_SSL=disable
.venv/bin/pytest -q tests/test_payment_audit.py          # includes the append-only check
PYTHONPATH=. .venv/bin/python ../scripts/perf/payment_concurrency.py --users 50
```

Add `--fixture-orders` to run the same workflow without calling Razorpay. Fixture mode accepts
`RAZORPAY_KEY_ID=rzp_test_fixture` and `RAZORPAY_KEY_SECRET=fixture-only` as disposable test settings.

## Migrations to apply

`0043_payment_audit_log.sql` and `0044_payment_settlements.sql` (rollbacks in `database/rollbacks/`).
Both apply cleanly after all earlier migrations on PostgreSQL 16 (checked locally). They have not been applied
to the shared database.
