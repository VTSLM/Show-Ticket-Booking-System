---
title: "TicketFlow: Non-Functional Requirements Test Report"
subtitle: "IT314 Software Engineering, DA-IICT. Release v1.0 (live system)"
date: "3 December 2026"
---

# 1. Summary

We tested TicketFlow's non-functional requirements (NFRs) on the **live system**: frontend `https://show-ticket-booking-system.vercel.app` (Vercel) and API `https://ticketflow-backend.wittycliff-c9bcd275.uaenorth.azurecontainerapps.io` (Azure Container Apps, Supabase Postgres). The NFRs come from `docs/requirements/requirements-v1.pdf` (about 100 NFRs in 10 stakeholder sections). Each NFR was mapped to a test (T0 to T25) or to design evidence in the NFR traceability matrix.

**Overall:** security, access control, payments and data handling hold up well. Single-user performance is good except the browse and search pages. Under load the system never returned an error up to 100 concurrent users, but it slows down past 25 users and breaks between 100 and 200 users. The main gaps are performance under load, database backups, and a few features that were never built.

| Outcome | Tests |
|---|---|
| Pass | T1, T3, T5, T6, T7, T8, T9, T10, T13, T14, T17, T18, T19, T20, T22, T25 (CC-3, CC-4) |
| Partial | T2 (phone pages), T11 (colour contrast), T12 (load), T21 (manager parts not runnable), T23 (seats only), T24 (critics) |
| Fail | T15 (no database backups); G-2 and TH-7 inside T12 |
| Shown live in the demo | T4 race and hold release; phone pinch zoom |
| Future scope | T16 usability study, analytics after a paid booking, and others (section 6) |

Ten defects were found (section 5). Five UI defects found during testing were fixed and verified on the live site the same evening (PR #268).

# 2. How we tested

**System under test:** `main` deployed on 3 Dec 2026. Tests ran between 03:30 and 22:50 IST on 3 Dec 2026.

**Test machine:** Hari's MacBook Air (macOS 26.5.2, Chrome 158, home Wi-Fi), plus an Android phone (Chrome) for mobile tests, and Safari for browser checks.

**Tools**

| Tool | Used for |
|---|---|
| `curl` | API response times, HTTPS redirects, headers, unauthenticated access (T1, T7, T9) |
| Google Lighthouse (CLI) | Page load on phone and desktop, 3 runs per page (T2) |
| Chrome DevTools and the browser Performance API | Real page timings (LCP), request timings, checkout time (T2b, T3, T19, T20, T21, T24) |
| axe-core | Automated WCAG 2.1 A/AA accessibility scan (T11) |
| OWASP ZAP (baseline, passive) | Security scan of the frontend and the API (T10) |
| Locust | Load and stress test, 5 to 200 concurrent users (T12) |
| UptimeRobot | Uptime monitoring of the website and the API (T14) |
| Code and schema review | Design evidence where no runtime number exists |

**Devices and accounts:** Hari Sharma's laptop and Android phone; customer, manager and admin test accounts. Every test writes a text record and screenshots to the evidence folder (section 8).

**Rules followed:** only read-only load on the live site, with the team's agreement before the load tests. No active (attacking) security scan. No real card data: payments used Razorpay test mode. Failures are reported as failures.

# 3. Results by test

## T1 API response times (G-2, RU-5, CO-1): Pass
5 runs per endpoint with `curl` (single user). Health 0.16-0.27 s, city list 0.19-0.38 s, browse near a location 0.46-1.48 s, browse all 0.97-1.02 s (first call 4.1 s), search 0.88-1.20 s, event page 0.37-0.70 s, seat map 0.35-0.75 s, recommendations 0.28-0.46 s. All under 2 s after the first (cold) call.

## T2 Page load with Lighthouse (G-1, CO-1, CO-9): Partial
Median of 3 runs. Desktop: all 5 pages score 97-100, LCP 0.28-1.30 s. Phone (simulated mid-range phone on slow 4G): browse 0.97 s, but home 5.50 s, event 5.73 s, seat map 5.28 s and reviews 3.28 s LCP, above the 3 s target. Accessibility score 96 and best practices 100 on every page.

## T3 Logged-in recommendations (RU-5): Pass
389, 425 and 702 ms including AI reasons (target 3 s).

## T4 Seat hold and double booking (RU-1, RU-2, CO-7, CO-14, SM-4): Pass, rest shown live
Customer A held 4 seats (10-minute timer); customer B in another browser saw them as held immediately and could not select them. The seat lock is one atomic database update, so only one request can take a seat (design evidence). The race test and the hold release will be shown live in the demo.

## T5 Session timeout (RU-8): Pass
Policy: customer 30 min, manager 20 min, admin 15 min idle; a warning dialog 2 min before expiry. Idle sessions were sent to the login page with "Your session expired due to inactivity". A logout in one tab signs out every tab. Defect: activity inside the Razorpay window does not count, so a slow payment can be logged out behind the payment window.

## T6 Customers blocked from staff pages (TH-4, CO-6, AD-05): Pass
A customer typing `/manager`, `/manager/analytics`, `/admin` or `/admin/users` was sent back to the home page with no staff data shown.

## T7 API without login (TH-4, CO-5, CO-6, CO-15, AD-04, AD-06, AD-12): Pass
All 19 protected endpoints (customer, manager and admin, including POST and DELETE) returned 401; a forged token returned 401 "Invalid or expired token".

## T8 No passwords or card data stored (RU-3, RU-4): Pass
Sign-in is handled by Firebase Authentication (salted scrypt hashes); the `users` table has no password column. Card details are entered only in Razorpay's window; no table has card number, expiry or CVV columns. The payment audit log strips card, contact and personal fields (live check in T20: 0 card-like numbers).

## T9 HTTPS and security headers (CO-5, AD-06): Pass
HTTP redirects to HTTPS on both hosts (308 and 301). The frontend sends HSTS (2 years, preload), X-Frame-Options DENY, nosniff, a referrer policy and a permissions policy. API TLS certificate valid until Feb 2027.

## T10 OWASP ZAP baseline scan (CO-5, AD-06): Pass with minor findings
0 high-risk alerts. Frontend: Medium findings on the Content Security Policy (no fallback directive, wildcard, `unsafe-inline` for scripts and styles) and a cross-domain setting; Low: missing Cross-Origin-Embedder/Opener-Policy headers. API: Low findings only (missing HSTS, X-Content-Type-Options and Cross-Origin-Resource-Policy headers on API responses).

## T11 Accessibility (CO-9, CR-18): Partial
axe-core (WCAG 2.0/2.1 A and AA) on 7 pages: 21-26 rules passed per page; the only failure is colour contrast: white text on the primary blue `#287cff` is 3.87:1 (needs 4.5:1). Keyboard focus is visible on the login form.

## T12 Load and stress test (G-2, RU-7, TH-7, CO-2, CO-14, AD-11): Partial
Locust, read-only browsing journey (10 requests, 1-3 s between pages), from one laptop.

| Users | Requests | Errors | Median | p95 (all) | Browse p95 | Throughput |
|---|---|---|---|---|---|---|
| 5 | 231 | 0% | 0.31 s | 1.96 s | 2.98 s | 2.0 req/s |
| 10 | 419 | 0% | 0.31 s | 2.27 s | 6.24 s | 3.5 req/s |
| 25 | 640 | 0% | 0.34 s | 4.18 s | 6.70 s | 5.3 req/s |
| 50 | 893 | 0% | 1.84 s | 15.2 s | 21.4 s | 7.5 req/s |
| 100 | 1,052 | 0% | 5.43 s | 21.2 s | 21.7 s | 8.8 req/s |
| 200 | 215 | 65.6% (30 s timeouts) | - | 34.1 s | - | stopped |

No request failed up to 100 users (RU-7, CO-2, CO-14: pass to 100 users). Throughput levels off at about 8-9 requests per second: from 50 to 100 users it rose only 17% while response times doubled. The `/health` endpoint, which does not use the database, stayed fast (p95 0.16-0.66 s), so the bottleneck is the database side (query cost, connection pool, Supabase Free plan). At 200 users most requests timed out and the safety stop ended the run; the 550-user stage was not reached. The site recovered by itself within a minute. Browse and search miss the 2 s target from 5 users (G-2: fail); scaling past 25 users fails (TH-7, AD-11).

## T13 Browsers and devices (CO-11): Pass
Chrome on macOS (all tests), Safari on macOS (browse page) and Chrome on Android (full booking flow, T17) work. Firefox and iPhone Safari were not tested.

## T14 Uptime (TH-6, CO-3, SM-3, AD-08, CC-5, PG-7, CR-08): Pass for the period measured
UptimeRobot, every 5 minutes. Website: up continuously for 4 days 5 h at the time of checking, 100%, 0 incidents, 137 ms average. API: 100% since monitoring started, 313 ms. A month of data is needed to confirm the 99.5-99.9% targets. Defect: `/health` answers HEAD requests with 405, so the default HTTP monitor showed the API as down; a keyword (GET) monitor was used instead.

## T15 Backups (TH-2, CO-12): Fail
The Supabase project is on the Free plan, which has no scheduled backups or point-in-time recovery. The schema can be rebuilt from `database/migrations/`, but live data (users, bookings, payments) would be lost if the database failed.

## T17 Phone layout (G-4, G-5): Pass with UI defects
Android phone, Chrome: home, browse, filters, seat map, checkout, booking confirmed, My Bookings and chat show no sideways scrolling. Defects (chat button overlap, seat map zoom, duplicate toast, two booking number formats) were fixed in PR #268. Retest on the live site after the merge: opening an event from the bottom of Browse now starts at the top (scrollY 0, was 438), and the arena seat map opens fitted (57%) with zoom from 10% to 300%.

## T18 Guest privacy (G-3): Pass
As a guest, the browser keeps only the chosen city, recent searches and recently viewed events, all in the guest's own browser. The backend sets no cookies and stores no personal data for guests.

## T19 Booking confirmation time (RU-6, CO-4): Pass
Payment verification took 1.79 s; "Payment confirmed" appeared about 2 s after paying; the ticket email with PDF arrived in the same minute.

## T20 Payment (PG-1, PG-5, PG-9, PG-10): Pass
Razorpay checkout opened 1.37 s and 1.04 s after clicking Pay (target 2 s). Closing Razorpay without paying left the booking Pending, and it later expired, never confirmed. The payment audit log recorded the order (`success`, 500 rupees, 724 ms) with 0 card-like numbers and no email or phone. The log cannot be changed: a database trigger blocks UPDATE, DELETE and TRUNCATE (`0043_payment_audit_log.sql`).

## T21 Manager and admin (TH-1, AD-01, AD-02, AD-07, AD-09, AD-10): Pass for what was run
Manager dashboard LCP 1.34-1.96 s and analytics 2.00-3.09 s (TH-1). Admin dashboard 1.10-1.87 s and users page (1,558 users) 1.06-1.54 s (AD-01). User search 0.28-0.81 s (AD-02). Giving a role the user already has, an invalid status, and unblocking an active user each returned a clear message and changed nothing (AD-09). Blocking and unblocking a test account were both logged with admin, before and after values, reason and time (AD-07). The admin replied to and resolved a support ticket with the full thread kept (AD-10). Draft save (SM-2) and CSV export (SM-8) could not be run with the available accounts.

## T22 Manager isolation (TH-4, SM-6, CO-15): Pass, with one defect
A manager with no shows tried to read and change three other managers' shows, events and sales figures: all 18 requests were refused with 404. Defect: site-wide coupons are shared, and any manager can switch off another manager's coupon (no owner check in `update_coupon_status`); found in the code, not tried on the live site.

## T23 Consistency (TH-3): Pass for seats
For the three events that have real bookings, the free-seat count matched on the Browse card, the event page and every booked show's seat map. The analytics part (SM-1, TH-9) needs a paid booking on a show we manage: future scope.

## T24 Critic module (CR-01, CR-07, CR-11, CR-12, CR-16, CR-17, CR-19): Partial
Reviews page 0.8-1.1 s on repeat visits but 3.7 s on the first load (AI summary generated). Critic score rounding differs: Interstellar's critics gave 9.5 and 9 (average 9.25), shown as 9.3 in the top-rated list and 9.2 on the event page. Edit rights, 2FA, word count and edit history are present in the code. Spoiler text cannot be read by screen readers until revealed.

## T25 Support tickets (CC-2, CC-3, CC-4): Partial
A ticket was created in 0.61 s with number, status, category and linked booking on one page (CC-3: pass). Messages are only ever added; the thread was intact after reload and after the admin reply (CC-4: pass). The new-ticket email goes to the team's sending inbox, so its 30 s timing could not be checked, and escalations send no email (CC-2: not verified / not met).

## Design evidence (no runtime number)
Maintainability (TH-8, CO-10, CR-20): routers, services and schemas are separate; 48 ordered migrations; 971 unit tests; CI on every PR. Replay protection (PG-2): HMAC signature check with constant-time compare and an ownership recheck, but no timestamp or nonce check (partial). Gateway timeout (PG-4): 10 s. Full details in `design-evidence.md`.

# 4. NFR status at a glance

| Section | Met | Partial | Not met / fail | Future scope or not built |
|---|---|---|---|---|
| Guest (G) | G-3, G-4, G-5 | G-1 (phone) | G-2 under load | |
| Registered user (RU) | RU-1 to RU-6, RU-8 | RU-7 (to 100 users) | | RU-9 |
| Theatre manager (TH) | TH-1, TH-3, TH-4, TH-6, TH-8 | TH-2 | TH-7 | TH-5, TH-9, TH-10 |
| Concert (CO) | CO-1, CO-3 to CO-7, CO-10, CO-11, CO-14, CO-15 | CO-2, CO-9 | CO-12 | CO-8, CO-13 |
| Show management (SM) | SM-3, SM-4 (seats), SM-6 | | | SM-1, SM-2, SM-5, SM-7, SM-8, SM-9 |
| Admin (AD) | AD-01, AD-02 (users), AD-04 to AD-10, AD-12 | AD-11 | | AD-03, AD-13 |
| Customer care (CC) | CC-3, CC-4, CC-5 | CC-2 | | CC-1 |
| Payment (PG) | PG-1, PG-3 (N/A), PG-4, PG-5, PG-7, PG-9, PG-10 | PG-2 | | PG-6, PG-8 |
| Critic (CR) | CR-07, CR-08, CR-11, CR-12, CR-14, CR-16, CR-20 | CR-01, CR-17, CR-18, CR-19 | | CR-02 to CR-06, CR-09, CR-10, CR-13, CR-15, CR-21 |

Venue manager NFRs VM-1 to VM-3 belong to features that were not built.

# 5. Defects found

| # | Defect | Found in | Suggested fix | Status |
|---|---|---|---|---|
| 1 | Browse and search slow: p95 3.0 s at 5 users, 6.7 s at 25; system saturates at 8-9 req/s and breaks between 100 and 200 users | T1, T12 | Cache `/api/browse/shows`, paginate and index the browse query, larger connection pool and database plan, auto-scale API replicas | Open |
| 2 | Phone pages slow (home, event, seat map 5.3-5.7 s; reviews 3.3 s) | T2 | Smaller first load, lazy-load images, server-render the first view | Open |
| 3 | No database backups (Supabase Free plan) | T15 | Pro plan, or a nightly `pg_dump` to private storage | Open |
| 4 | Primary blue buttons fail colour contrast (3.87:1) | T11 | Darker blue such as `#2463EB` (5.2:1) | Open |
| 5 | Idle logout can happen while the customer is in the Razorpay window | T5, T20 | Pause the idle timer while checkout is open | Open |
| 6 | Any manager can switch off another manager's site-wide coupon | T22 | Check `created_by` (or admin) in `update_coupon_status` | Open |
| 7 | Critic score shown as 9.3 in one place and 9.2 in another | T24 | Use one rounding method (Postgres and Python round halves differently) | Open |
| 8 | `/health` returns 405 to HEAD, so standard uptime monitors report the API as down | T14 | Accept HEAD on `/health` | Open |
| 9 | Reviews page sends one view request per review on every load | T24 | Count a view once per session | Open |
| 10 | UI: page opened at the bottom (#267), seat map zoom (#266), duplicate payment toast, two booking number formats, chat button overlap | T17 | Fixed in PR #268, verified live | Fixed |

ZAP findings (CSP `unsafe-inline`, missing COEP/COOP headers, API security headers) are listed in T10 as hardening work.

# 6. Shown live in the demo
- T4 race test: two accounts take the same seat at the same moment; only one gets the hold.
- T4 hold release: a held seat becomes free again after the 10-minute hold.
- Seat map pinch zoom on a phone after the #266 fix.

# 7. Future scope

| Item | NFRs | Reason |
|---|---|---|
| Usability study (SUS) with at least 3 users | TH-5, CO-8, CC-3 | Not possible to recruit participants before the deadline |
| Analytics update within 5 s after a paid booking | SM-1, TH-9 | Needs a paid booking on a show owned by a manager account we control |
| Event draft save time; analytics CSV export | SM-2, SM-8 | Needs a verified organiser account with data |
| Support alert email within 30 s; alert on escalation | CC-2 | Alert inbox not accessible; escalation email not built |
| Critic publish time, editor, click count, live edit-rights check | CR-02, CR-04, CR-06, CR-11 | Needs critic accounts (checked in code only) |
| Firefox and iPhone Safari | CO-11 | Devices not available |
| One month of uptime data | TH-6, CO-3, SM-3, AD-08, CC-5, PG-7, CR-08 | Monitoring started; needs 30 days |
| Load above 200 users and write-heavy load (bookings, payments) | PG-8, CR-03, RU-7 | Unsafe on the live system; needs a staging copy with a paid database |
| Features not built in this release | RU-9, TH-10, CO-13, SM-5, SM-7, SM-9, VM-1 to VM-3, AD-03, AD-13, CC-1, PG-6, CR-05, CR-09, CR-10, CR-15, CR-21 | Not implemented |

# 8. Evidence
All files are in `docs/testing-evidence/nfr/` in the repository (text records, load test scripts and results) and in the full evidence package submitted with this report (screenshots, recordings, Lighthouse and ZAP HTML reports). `RESULTS-SUMMARY.md` lists every test with its result and evidence files. Screenshots, recordings and the HTML reports are not in the repository, because of their size and because some show personal data (emails, phone numbers, other users' names); they are in the submission package.

| Test | Main evidence files |
|---|---|
| T0 | `00-environment.txt` |
| T1 | `t1-api-timings.txt` |
| T2 | `t2-lighthouse-summary.txt`, `t2-lighthouse/` |
| T3 | `t3-recommendations.txt` |
| T4 | `t4-seat-hold.txt` |
| T5 | `t5-session-timeout.txt`, `t5-session-policy.txt`, `t5-warning-and-tabs.txt` |
| T6, T7 | `t6-customer-blocked.txt`, `t7-no-login.txt` |
| T8 | `t8-no-passwords-or-cards.txt` |
| T9, T10 | `t9-https-headers.txt`, `t10-zap/` |
| T11 | `t11-accessibility-axe.txt` |
| T12 | `t12-load-test.txt`, `t12-locust/` (script, summaries, CSV results) |
| T13, T14, T15 | `t13-browsers.txt`, `t14-uptime.txt`, `t15-backups.txt` |
| T17 | `t17-phone-layout.txt`, `t17-retest-after-pr268.txt` |
| T18, T19, T20 | `t18-guest-privacy.txt`, `t19-payment-confirmation.txt`, `t20-*` |
| T21 to T25 | `t21-manager-timings.txt`, `t21-admin.txt`, `t22-manager-isolation.txt`, `t23-seat-consistency.txt`, `t24-critic-module.txt`, `t25-support.txt` |
| Design | `design-evidence.md`, `design-pytest-coverage.txt` |
