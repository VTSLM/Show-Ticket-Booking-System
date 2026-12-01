# Payment gateway: refunds, reporting and reliability (teammate B)

Status of the teammate B requirements from the payment gateway work split.
FR-13, NFR-05 and NFR-08 follow in a separate pull request.

| ID | Requirement | Status |
|----|-------------|--------|
| FR-09 | Fix refund tracking and display | Done |
| FR-11 | Match bookings to gateway records | Done (needs migration 0044) |
| FR-14 | Import settlement reports | Done (needs migration 0044) |
| NFR-01 | Append-only payment audit trail | Done (needs migration 0043) |
| NFR-07 | 99.9% payment availability | Monitoring built; unverified until 30 days of data |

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

## NFR-01 Audit trail

Migration `0043_payment_audit_log.sql` adds `payment_audit_log`. `backend/services/payment_audit.py` writes one row
per order creation, verification, refund request, refund webhook, settlement import and
reconciliation run, on its own connection so a rolled-back checkout is still recorded.

- **Sanitized**: card data, credentials, signatures, emails, phone numbers, names, addresses, UPI IDs and bank
  details are replaced with `[redacted]`; strings and lists are size-limited.
- **Append-only**: triggers reject `UPDATE`, `DELETE` and `TRUNCATE` for every role, including the table owner.
  Browser roles have no access. `backend/tests/test_payment_audit.py` checks this against a real Postgres
  (passed locally on PostgreSQL 16; runs in CI).
- **Retention (agreed 1 Dec 2026)**: 8 years, the books-of-account period in the Companies Act 2013,
  s.128. Only `SELECT purge_payment_audit_log();` can remove rows, and only rows older than that.
- Admins can read the trail at `GET /api/admin/payments/audit?booking_id=…`.

## NFR-07 Availability

`GET /api/admin/payments/availability?days=30` and the **Availability** tab. Every audited payment operation is
one attempt. `rejected` (bad signature, wrong booking, validation) is a client error and not counted.
Two figures are reported: end-to-end availability and TicketFlow-only availability (gateway failures excluded).
The verdict stays **unverified** until there are at least 30 days and 1000 attempts of data, because fewer
attempts cannot tell 99.9% from 100%.

## Migrations to apply

`0043_payment_audit_log.sql` and `0044_payment_settlements.sql` (rollbacks in `database/rollbacks/`).
Both apply cleanly after all earlier migrations on PostgreSQL 16 (checked locally). They have not been applied
to the shared database.
