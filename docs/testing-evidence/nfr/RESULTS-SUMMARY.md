# TicketFlow NFR test results (status at 3 Dec 2026, 21:30 IST)

Tests were run on 3 Dec 2026 against the live system, from Hari Sharma's laptop (Chrome, Safari), his Android phone and the team's test accounts.
Every file named here is in this folder or in the submission package (screenshots, recordings, HTML reports).

| Test | What | Devices/accounts | Result | Evidence |
|---|---|---|---|---|
| T0 | Environment record | Hari | Recorded | 00-environment.txt, 00-fast-com.png |
| T1 | API timings | Hari | PASS | t1-api-timings.txt |
| T2 | Lighthouse, 5 pages x phone/desktop x 3 | Hari | Desktop PASS; phone FAIL for Home (5.5 s) and Reviews (3.3 s) | t2-lighthouse/, t2-lighthouse-summary.txt |
| T2b | Real-browser page timings | Hari | supporting data | t2b-*.txt/jpg |
| T3 | Logged-in recommendations | Hari | PASS (389-702 ms) | t3-*.png, t3-recommendations.txt |
| T4 | Seat hold and double booking | Hari | PASS for hold and live update; race and hold release: SHOWN LIVE in the demo | t4-double-booking.png, t4-seat-hold.txt |
| T5 | Session timeout 30 min | Hari | PASS (warning in design, all tabs signed out); defect: logout during Razorpay | t5-*.txt/png |
| T6 | Customer opens manager/admin pages | Hari | PASS | t6-customer-blocked.* |
| T7 | API without login | Hari | PASS | t7-no-login.txt |
| T8 | No passwords or card data stored | Hari (code review) | PASS | t8-no-passwords-or-cards.txt |
| T9 | HTTPS and security headers | Hari | PASS | t9-https-headers.txt |
| T10 | ZAP baseline scan | Hari | PASS, minor findings | t10-zap/ |
| T11 | Accessibility (axe) + keyboard | Hari | PARTIAL: only colour contrast fails (white on #287cff, 3.87:1) | t11-*.txt/jpg |
| T12 | Load test (Locust, 5 -> 10 -> 25 -> 50 -> 100 -> 200 users) | Hari | 0% errors up to 100 users; 66% timeouts at 200 users (breaking point, 550 not reached); saturates at about 8-9 req/s: p95 4.2 s at 25, 15 s at 50, 21 s at 100 users; FAIL G-2 and TH-7 beyond 25 users | t12-load-test.txt, t12-locust/ |
| T13 | Browsers and devices | Hari | PASS: Chrome macOS, Safari macOS (browse page), Chrome Android (full flow in T17); Firefox and iPhone not tested | t13-browsers.txt, t13-safari-mac-browse.png, t17-phone/ |
| T14 | Uptime monitor | Hari (UptimeRobot) | Website 100% over about 4 days (137 ms avg); backend 100% since 22:06 (313 ms); defect: /health refuses HEAD so the default monitor shows a false Down | t14-uptime.txt, t14-*.png |
| T15 | Supabase backups | Hari | FAIL: Free plan, no backups (schema rebuildable from migrations) | t15-backups.txt, t15-supabase-backups.jpg |
| T16 | Usability SUS with 3 users | - | FUTURE SCOPE (no time to recruit 3 users before submission) | - |
| T17 | Every page at phone size | Hari | PASS with UI defects; scroll bug #267 and seat map zoom #266 retested FIXED on live after PR #268 | t17-phone/, t17-phone-layout.txt, t17-retest-after-pr268.txt, t17-retest-*.jpg |
| T18 | Guest privacy | Hari | PASS | t18-guest-privacy.txt, t18-guest-home.jpg |
| T19 | Booking confirmation time | Hari | PASS (about 2 s to confirmation, email same minute) | t19-* |
| T20 | Payment: checkout time, cancel, audit log | Hari | PASS (1.37 s and 1.04 s; booking stays Pending; logged, no card data) | t20-* |
| T21 | Manager and admin | Hari | TH-1 PASS (1.8 s, 2.0 s); AD-01 PASS (1.3 s, 1.1 s); AD-02 PASS (0.28-0.81 s); AD-07 PASS; AD-09 PASS; AD-10 PASS; SM-2 draft save and SM-8 CSV NOT RUN | t21-manager-timings.txt, t21-admin.txt, t21-*.jpg |
| T22 | Manager A vs manager B's shows | Hari | PASS (18/18 refused); defect: any manager can switch off another's site-wide coupon | t22-manager-isolation.txt |
| T23 | Seats consistent everywhere; analytics after a booking | Hari | TH-3 seat counts PASS (3 events, 4 booked shows all match); analytics part (SM-1, TH-9) NOT RUN | t23-seat-consistency.txt |
| T24 | Critic module | Hari (guest + code) | PARTIAL: CR-01 slow on first load, CR-17 rounding differs (9.3 vs 9.2), CR-19 hidden text not read | t24-critic-module.txt |
| T25 | Support ticket | Hari | CC-3 PASS, CC-4 PASS (ticket in 0.61 s, history kept); CC-2 email time NOT VERIFIED (team inbox), escalation email NOT MET | t25-support.txt, t25-*.jpg |
| Design | NFRs shown by code/CI | Hari | see table | design-evidence.md, design-pytest-coverage.txt |

## Defects found during NFR testing
1. Home page on a phone loads in 5.5 s (Lighthouse), above the 3 s target.
2. Primary blue buttons fail WCAG contrast (3.87:1, needs 4.5:1).
3. Idle logout fires while the customer is inside the Razorpay window.
4. Any manager can switch site-wide coupons on or off, including another manager's (no created_by check).
5. Critic score rounding differs between the top-rated list (9.3) and the event page (9.2).
6. Reviews page sends one "view" request per review on every load, so view counts grow on refresh.
7. No database backups: Supabase Free plan has none (T15).
8. Backend /health answers 405 to HEAD requests, so standard uptime monitors report it as down (T14).
9. Browse and search slow under load (p95 3.0 s at 5 users, 6.7 s at 25); the backend saturates at about 8-9 req/s and reaches 15-22 s at 50-100 users, database-bound (T12).
10. UI defects from T17 (scroll position, seat map zoom, duplicate toast, booking number format, chat button): fixed in PR #268, more PRs pending.

## Shown live in the demo (not recorded in files)
- T4 race test: two accounts click Proceed on the same seat at the same moment; only one gets the hold (RU-1, RU-2, CO-7, CO-14, SM-4).
- T4 hold release: a held seat becomes available again after the 10-minute hold.
- Seat map pinch zoom on a phone after the #266 fix (T17, CO-11).

## Future scope (not tested in this release, with reason)
| Item | NFRs | Reason |
|---|---|---|
| Usability study (SUS) with real users | TH-5, CO-8, CC-3 | Needs at least 3 participants; not possible before the deadline |
| Analytics update within 5 s after a paid booking | SM-1, TH-9 | Needs a paid booking on a show owned by a manager account we control |
| Event draft save time | SM-2 | Needs a verified organiser account; approval step not built |
| Analytics CSV export | SM-8 | Export disabled for an account without data |
| Support alert email within 30 s; alert on escalation | CC-2 | Alert goes to the team's sending inbox; escalation sends no email (not built) |
| Critic publish time, editor, click count, edit rights live | CR-02, CR-04, CR-06, CR-11 | Needs critic logins (checked in code only) |
| Firefox and iPhone Safari | CO-11 | Devices not available tonight |
| Uptime over a full month | TH-6, CO-3, SM-3, AD-08, CC-5, PG-7, CR-08 | Monitoring started; needs 30 days of data |
| Load beyond 100 users, write-heavy load (bookings, payments) | PG-8, CR-03, RU-7 | Unsafe on the live system; needs a staging copy |
| Database backups | CO-12, TH-2 | Supabase Free plan has none; needs Pro plan or a nightly pg_dump |
| Not built (no test possible) | RU-9, TH-10, CO-13, SM-5, SM-7, SM-9, VM-1-3, AD-03, AD-13, CC-1, PG-6, CR-05, CR-09, CR-10, CR-15, CR-21 | Features not implemented in this release |
