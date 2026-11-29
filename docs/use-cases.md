# TicketFlow — Use Case Specifications and Scenarios
**Course:** IT314 Software Engineering — DA-IICT  
**Academic Reference:** Lecture 11: *Requirement Validation & System Level Test Cases from Use Cases*  
**System:** TicketFlow (Show Ticket Booking System)  
**Document Version:** 1.0.0  
**Branch:** `docs/black-box-testing`

---

## 1. Actors and System Boundary

| Actor | Type | Description | Primary Subsystems Accessed |
|---|---|---|---|
| **Guest User** | Human (External) | Unauthenticated visitor browsing events, venues, schedules, and reviews without logging in. | Discovery & Browsing, Event Details, Seat Map View, Help Center |
| **Registered User (Customer)** | Human (External) | Authenticated end-user who reserves seats, books tickets, processes payments, manages cancellations, transfers tickets, submits reviews, and accesses customer support. | Authentication, Profile, Booking, Payment, Tickets, Cancellations, Reviews, Transfers, Wishlist, Notifications, AI Chatbot |
| **Event Organizer / Venue Manager** | Human (External) | Business user who undergoes organizer and venue verification, lists venues and shows, configures seat maps and dynamic pricing, manages coupons, scans gate QR codes, and reviews sales analytics. | Organizer Verification, Venue Verification, Show Management, Coupons, Ticket Scanning, Manager Analytics |
| **Platform Administrator** | Human (Internal) | Privileged system operator who audits user roles, approves/rejects organizer and venue verification cases with mandatory rationale, moderates support requests, reviews refunds, and monitors audit logs. | Admin User Management, Verification Admin, Support Admin, Cancellation Admin, Admin Audit Logs |
| **Customer Care Agent** | Human (Internal) | Support specialist handling customer inquiries, resolving booking discrepancies, tracking escalations, and replying to support conversation threads. | Support Operations, Ticket Verification, Cancellation Eligibility Review |
| **Payment Gateway (Razorpay)** | Automated (External System) | Third-party payment gateway processing test credit cards, net banking, UPI, and webhook notifications for capture and refund. | Payment Subsystem, Cancellation Subsystem |
| **Notification Services (SMTP / Twilio)** | Automated (External System) | External messaging gateways delivering confirmation PDF tickets, transfer notifications, and support ticket updates. | Notification Subsystem, Ticket Generation |

---

## 2. Use Case Index and Traceability

| UC ID | Use Case Name | Primary Actor | Associated Requirement IDs |
|---|---|---|---|
| **UC-GST-01** | Browse and Fuzzy-Search Shows | Guest User | FR-GST-01, FR-GST-04, FR-BRW-01, S2-F02 |
| **UC-GST-02** | Filter Shows by City, Date, Genre and Venue | Guest User | FR-GST-02, FR-GST-05, S3-F01 |
| **UC-GST-03** | View Event Details, Cast, and Seating Layout | Guest User | FR-GST-06, S2-F06, S3-F09 |
| **UC-REG-01** | User Registration with Password & Age Validation | Registered User | FR-GST-08, FR-REG-01, S2-F04, S3-F12 |
| **UC-REG-02** | User Authentication and Inactivity Session Management | Registered User | FR-REG-01, S3-F10, S3-F12 |
| **UC-REG-03** | Interactive Seat Selection and Real-Time Locking | Registered User | FR-REG-04, F04, S3-F09 |
| **UC-REG-04** | Booking Checkout with Coupon Code Application | Registered User | FR-REG-05, F05, S3-F11 |
| **UC-REG-05** | Payment Processing and E-Ticket QR Generation | Registered User | FR-REG-06, F05, F06, S3-F06 |
| **UC-REG-06** | Ticket Cancellation and 2-Hour Cutoff Refund | Registered User | S2-F08, FR-REG-08 |
| **UC-REG-07** | Peer-to-Peer Ticket Split and Transfer | Registered User | S3-F13, FR-TRF-01, FR-TRF-02 |
| **UC-REG-08** | Submit Show Review and Vote on Comments | Registered User | S2-F01, FR-REV-01, FR-REV-02 |
| **UC-REG-09** | Join Waitlist for Sold-Out Shows | Registered User | S3-F05, FR-WTL-01 |
| **UC-REG-10** | Add Booking to Calendar (.ics / Google) | Registered User | S3-F03, FR-CAL-01 |
| **UC-REG-11** | Interact with AI Chatbot Assistant | Registered User | S3-F08, FR-CHT-01 |
| **UC-ORG-01** | Submit Organizer KYC Verification Application | Event Organizer | S2-F05, FR-ORG-01 |
| **UC-ORG-02** | Submit Venue Verification and Licensing Case | Event Organizer | S2-F03, FR-VNU-01 |
| **UC-ORG-03** | Create and Schedule Show with Seating Tiers | Event Organizer | F02, S2-F06, S2-F09 |
| **UC-ORG-04** | Create and Manage Discount Coupons | Event Organizer | S3-F11, FR-CPN-01 |
| **UC-ORG-05** | Gate Check-in via One-Time QR Code Scanner | Event Organizer | S3-F06, FR-SCN-01 |
| **UC-ORG-06** | Review Manager Analytics Dashboard and Export CSV | Event Organizer | S3-F07, FR-ANL-01 |
| **UC-ADM-01** | Review Organizer KYC Applications with Mandatory Reason | Platform Admin | S2-F05, FR-ADM-01 |
| **UC-ADM-02** | Review Venue Verification Cases and Seating Plans | Platform Admin | S2-F03, FR-ADM-02 |
| **UC-ADM-03** | User Role Assignment and Account Status Management | Platform Admin | FR-ADM-03, S3-F12 |
| **UC-ADM-04** | Audit Log Inspection and Review Moderation | Platform Admin | S2-F01, FR-ADM-04 |
| **UC-SUP-01** | Customer Support Ticket Lifecycle and Threaded Replies | Customer Care / Customer | S2-F07, FR-SUP-01 |

---

## 3. Detailed Use Case Specifications (IT314 Lecture 11 Format)

### UC-GST-01: Browse and Fuzzy-Search Shows
- **Brief Description:** A guest user searches and browses shows across movies, concerts, and plays without requiring login or account registration.
- **Actors:** Guest User (Primary)
- **Pre-Conditions:** System is reachable; database has active shows published.
- **Post-Conditions:** Search results matching query string or category filters are presented to the guest user.
- **Flow of Events:**
  - **3.1 Basic Flow:**
    - 3.1.1 Guest lands on TicketFlow home page (`/browse`).
    - 3.1.2 System fetches list of featured and upcoming shows (`GET /api/browse/shows`).
    - 3.1.3 Guest enters a search query in the search bar (e.g., "Interstellar" or fuzzy "Intrstlar").
    - 3.1.4 System queries shows using trigram similarity index (`pg_trgm`).
    - 3.1.5 System displays matching event cards including poster, title, genre, venue, rating, and minimum price.
  - **3.2 Alternative Flows:**
    - *3.2.1 Empty Query / Clear Filter:* Guest clears the query; system resets display to all active shows sorted by release date.
    - *3.2.2 Sort Order Change:* Guest selects "Price: Low to High" or "Rating: High to Low"; system sorts visible results immediately.
  - **3.3 Error Flows:**
    - *3.3.1 No Matching Events Found:* System displays an informative empty-state message: "No shows found matching your criteria" and suggests expanding filters.
    - *3.3.2 Backend Service Unavailable:* System renders client-side cached fallback or friendly error notification.
- **Special Requirements:** Fuzzy search must match spelling errors within trigram threshold (0.3).
- **Extension Points:** Quick-view event modal; Add to Wishlist (triggers login redirect).
- **Derived Use Case Scenarios:**
  - *Scenario 1 (Basic Flow):* Successful exact-match search returns matching show cards.
  - *Scenario 2 (Basic + Alt 3.2.1):* Fuzzy-match search successfully retrieves show despite 2-character typographic error.
  - *Scenario 3 (Basic + Alt 3.2.2):* Sorting by price correctly orders retrieved show cards.
  - *Scenario 4 (Error Flow 3.3.1):* Out-of-catalog search string returns empty result state without crashing.

---

### UC-REG-01: User Registration with Password & Age Validation
- **Brief Description:** A new customer creates a TicketFlow account with email, password, and date of birth, validating security constraints and age eligibility.
- **Actors:** Guest User -> Registered User
- **Pre-Conditions:** Guest is on the Registration page (`/auth/register`); user is not authenticated.
- **Post-Conditions:** Account is created in Firebase Auth and synchronized into TicketFlow `users` PostgreSQL table; verification email dispatched.
- **Flow of Events:**
  - **3.1 Basic Flow:**
    - 3.1.1 User enters Full Name, Email, Password, Confirm Password, and Date of Birth.
    - 3.1.2 System verifies passwords match.
    - 3.1.3 System validates password strength: minimum 8 characters, at least 1 uppercase letter, 1 lowercase letter, 1 numeric digit, and 1 special symbol.
    - 3.1.4 System calculates age from Date of Birth and validates user is at least 13 years old.
    - 3.1.5 System submits credentials to Firebase Authentication (`createUserWithEmailAndPassword`).
    - 3.1.6 Backend receives user registration hook (`POST /auth/register`), records user role as `customer`, and initiates verification email dispatch.
    - 3.1.7 System redirects user to `/auth/verify-email` with instructions to confirm their email before logging in.
  - **3.2 Alternative Flows:**
    - *3.2.1 Google OAuth Signup:* User clicks "Sign in with Google"; Firebase popup authenticates user; backend automatically sets email verified and creates customer profile.
  - **3.3 Error Flows:**
    - *3.3.1 Underage User (< 13 Years):* System halts registration and displays: "You must be at least 13 years old to register."
    - *3.3.2 Password Mismatch:* System displays: "Passwords do not match."
    - *3.3.3 Weak Password:* System displays validation checklist showing unmet complexity rules.
    - *3.3.4 Email Already Registered:* System displays: "An account with this email already exists" and offers login link.
- **Special Requirements:** User passwords must never be stored in plain text; Date of Birth must be validated against server time.
- **Derived Use Case Scenarios:**
  - *Scenario 1 (Basic Flow):* Valid registration with compliant 10-char complex password and age >= 13 years.
  - *Scenario 2 (Error Flow 3.3.1):* Underage registration attempt (age = 12 years) rejected at boundary.
  - *Scenario 3 (Error Flow 3.3.2):* Registration with mismatched confirm password blocked.
  - *Scenario 4 (Error Flow 3.3.3):* Registration with 7-character password rejected by BVA rule (< 8 chars).
  - *Scenario 5 (Error Flow 3.3.4):* Duplicate email registration rejected with HTTP 409 / user friendly message.

---

### UC-REG-02: User Authentication and Inactivity Session Management
- **Brief Description:** A registered user signs in with email/password, receives a session token, and experiences automatic session timeouts upon inactivity based on their assigned role.
- **Actors:** Registered User (Customer), Manager, or Admin
- **Pre-Conditions:** User account exists; user has verified their email address.
- **Post-Conditions:** User session is established; inactivity monitoring starts; role-based dashboard is displayed.
- **Flow of Events:**
  - **3.1 Basic Flow:**
    - 3.1.1 User enters email and password at `/auth/login`.
    - 3.1.2 Firebase authenticates user credentials; system inspects `email_verified` flag.
    - 3.1.3 System exchanges Firebase ID token with backend (`POST /auth/verify-token`).
    - 3.1.4 Backend retrieves user record from PostgreSQL, validates account status is `active`, and returns user role and inactivity policy.
    - 3.1.5 Frontend starts client-side inactivity timer (Customer: 1800s, Manager: 1200s, Admin: 900s).
    - 3.1.6 User receives warning dialog 120 seconds before session expiration (`INACTIVITY_WARNING_LEAD_SECONDS`).
    - 3.1.7 If user moves mouse or presses a key, frontend issues `POST /auth/session/heartbeat` to reset backend timestamp.
  - **3.2 Alternative Flows:**
    - *3.2.1 Warning Acknowledgment:* User clicks "Stay Logged In" on inactivity modal; session is refreshed for a full period.
  - **3.3 Error Flows:**
    - *3.3.1 Unverified Email:* User with `email_verified=false` attempts login; system blocks access and redirects to `/auth/verify-email`.
    - *3.3.2 Invalid Credentials:* Firebase returns `auth/invalid-credential`; system displays error message.
    - *3.3.3 Account Suspended:* Backend discovers `status='suspended'`; returns HTTP 403 Forbidden with support contact link.
    - *3.3.4 Inactivity Expiry:* User remains idle past timeout limit; system terminates session, calls `POST /auth/session/logout`, and redirects to login with "Session expired due to inactivity".
- **Derived Use Case Scenarios:**
  - *Scenario 1 (Basic Flow):* Successful login with verified customer account.
  - *Scenario 2 (Alt Flow 3.2.1):* Inactivity warning modal displayed at T-120s and heartbeat resets timer upon user action.
  - *Scenario 3 (Error Flow 3.3.1):* Unverified email account blocked from accessing protected routes.
  - *Scenario 4 (Error Flow 3.3.2):* Incorrect password fails authentication without revealing user existence.
  - *Scenario 5 (Error Flow 3.3.4):* Total inactivity exceeds role threshold, causing automatic clean logout.

---

### UC-REG-03: Interactive Seat Selection and Real-Time Locking
- **Brief Description:** A customer selects specific seats on an interactive cinema, theatre, or stadium layout; the system temporarily locks them for 10 minutes to prevent double booking.
- **Actors:** Registered User (Customer)
- **Pre-Conditions:** Customer is authenticated; show has available seats; show status is active.
- **Post-Conditions:** Selected seats are locked with a 10-minute expiry; seats become unavailable to other concurrent users.
- **Flow of Events:**
  - **3.1 Basic Flow:**
    - 3.1.1 Customer navigates to `/shows/[showId]/seats`.
    - 3.1.2 Frontend fetches seat map layout and current availability (`GET /api/seats/{show_id}/map`).
    - 3.1.3 Customer selects up to 10 seats (e.g., A1, A2) in a specific tier (VIP, Premium, Economy).
    - 3.1.4 Customer clicks "Proceed to Pay"; frontend sends lock request (`POST /api/seats/{show_id}/lock`) with seat IDs.
    - 3.1.5 Backend starts an atomic SQL transaction: checks if seats are currently 'available' and not locked.
    - 3.1.6 Backend updates seat state to 'locked', records customer user ID, sets lock expiration timestamp (`NOW() + INTERVAL '10 minutes'`), and commits.
    - 3.1.7 Backend returns `lock_id` and countdown timer; customer proceeds to payment page (`/payment`).
  - **3.2 Alternative Flows:**
    - *3.2.1 Standing Zone Allocation:* For general admission / concert standing zones, customer specifies quantity; backend locks quota atomically (`POST /api/seats/{show_id}/lock-zone`).
    - *3.2.2 Manual Seat Release:* Customer deselects a seat or clicks "Back"; frontend calls `POST /api/seats/{show_id}/release` to release the lock immediately.
  - **3.3 Error Flows:**
    - *3.3.1 Seat Already Locked / Booked:* Another concurrent user locks the seat a fraction of a second earlier; backend detects conflict and returns HTTP 409 Conflict with message "One or more selected seats are no longer available".
    - *3.3.2 Max Seat Limit Exceeded:* Customer attempts to select more than 10 seats; frontend and backend reject request with HTTP 422: "Maximum 10 seats allowed per booking".
    - *3.3.3 Lock Expiration:* Customer stays on payment page without completing transaction for > 10 minutes; background worker or query releases lock; subsequent payment attempt fails with "Seat lock expired".
- **Derived Use Case Scenarios:**
  - *Scenario 1 (Basic Flow):* Select 2 available seats; lock successfully acquired for 10 minutes.
  - *Scenario 2 (Alt Flow 3.2.1):* Select 3 standing zone tickets; quota locked atomically.
  - *Scenario 3 (Error Flow 3.3.1):* Race condition: concurrent lock on seat A1 returns HTTP 409 to second user.
  - *Scenario 4 (Error Flow 3.3.2):* BVA test: Attempting to lock 11 seats returns HTTP 422.
  - *Scenario 5 (Error Flow 3.3.3):* Expiry timeout: Payment attempt after 10m01s fails gracefully.

---

### UC-REG-04: Booking Checkout with Coupon Code Application
- **Brief Description:** A customer reviews the booking order summary, optionally applies a discount coupon code, validates discounts, and calculates final payable amount.
- **Actors:** Registered User (Customer)
- **Pre-Conditions:** Customer holds valid active seat locks; navigated to checkout.
- **Post-Conditions:** Booking draft created; total amount updated with applied discount; coupon usage tracked.
- **Flow of Events:**
  - **3.1 Basic Flow:**
    - 3.1.1 Customer views order summary showing seat numbers, tier base prices, convenience fee, and GST.
    - 3.1.2 Customer enters coupon code (e.g. `EARLYBIRD20`) and clicks "Apply".
    - 3.1.3 Backend verifies coupon: exists, is active, start date <= now <= end date, minimum order amount satisfied, and user usage limit not exceeded.
    - 3.1.4 Backend calculates percentage or flat discount (capped by maximum discount rule).
    - 3.1.5 System recalculates payable total and updates display.
    - 3.1.6 Customer clicks "Pay with Razorpay".
  - **3.2 Alternative Flows:**
    - *3.2.1 No Coupon:* Customer proceeds directly without entering coupon code.
    - *3.2.2 Remove Coupon:* Customer removes applied coupon; summary restores original total.
  - **3.3 Error Flows:**
    - *3.3.1 Invalid / Expired Coupon:* Code does not exist or expired; returns HTTP 400: "Invalid or expired coupon code".
    - *3.3.2 Minimum Spend Unmet:* Order total is below coupon threshold; returns HTTP 400: "Minimum order of Rs. 500 required for this coupon".
    - *3.3.3 Usage Limit Exhausted:* Coupon has already been redeemed maximum allowed times by user; returns HTTP 400: "Coupon usage limit reached".
- **Derived Use Case Scenarios:**
  - *Scenario 1 (Basic Flow):* Apply valid percentage coupon code meeting min spend; discount properly deducted.
  - *Scenario 2 (Alt Flow 3.2.1):* Checkout without coupon generates standard total.
  - *Scenario 3 (Error Flow 3.3.1):* Expired coupon code rejected.
  - *Scenario 4 (Error Flow 3.3.2):* Order amount Rs. 450 with Rs. 500 threshold rejected by BVA.

---

### UC-REG-05: Payment Processing and E-Ticket QR Generation
- **Brief Description:** Customer completes payment via Razorpay test gateway; upon cryptographic signature verification, backend transitions booking to 'confirmed', generates tamper-proof PDF ticket with unique QR, and sends email.
- **Actors:** Registered User (Customer), Razorpay Gateway, SMTP Service
- **Pre-Conditions:** Seats locked; booking draft created; payable amount calculated.
- **Post-Conditions:** Payment captured; booking status 'confirmed'; seat status 'booked'; PDF e-ticket with QR generated and emailed.
- **Flow of Events:**
  - **3.1 Basic Flow:**
    - 3.1.1 Backend creates Razorpay order (`POST /api/payments/create-order`) and returns `order_id`.
    - 3.1.2 Frontend opens Razorpay Checkout modal.
    - 3.1.3 Customer enters test card credentials and completes OTP simulation.
    - 3.1.4 Razorpay returns `razorpay_payment_id`, `razorpay_order_id`, and `razorpay_signature`.
    - 3.1.5 Frontend submits verification payload (`POST /api/payments/verify`).
    - 3.1.6 Backend computes HMAC-SHA256 signature using `RAZORPAY_KEY_SECRET` and verifies it matches Razorpay's signature.
    - 3.1.7 In a database transaction, backend sets booking `status='confirmed'`, seats `status='booked'`, generates unique ticket codes.
    - 3.1.8 Ticket generation service compiles PDF with show metadata, seat numbers, price breakdown, and secure signed QR code (`GET /api/tickets/bookings/{booking_id}/pdf`).
    - 3.1.9 SMTP email worker dispatches confirmation email with PDF attached.
    - 3.1.10 Customer is redirected to `/tickets` confirmation page with download button.
  - **3.2 Alternative Flows:**
    - *3.2.1 Webhook Confirmation:* If client browser crashes after payment, Razorpay `payment.captured` webhook calls `/api/payments/webhook`, fulfilling booking asynchronously.
  - **3.3 Error Flows:**
    - *3.3.1 Payment Cancelled / Failed:* Customer cancels checkout or card is declined; Razorpay returns failure; backend marks payment 'failed'; seat locks remain active until 10-minute expiry or user retries.
    - *3.3.2 Cryptographic Signature Mismatch:* Tampered signature submitted; backend flags potential fraud, returns HTTP 400 "Invalid payment signature", and aborts booking.
- **Derived Use Case Scenarios:**
  - *Scenario 1 (Basic Flow):* Valid test payment and matching signature leads to confirmed booking and PDF generation.
  - *Scenario 2 (Alt Flow 3.2.1):* Asynchronous webhook capture confirms booking despite browser disconnect.
  - *Scenario 3 (Error Flow 3.3.1):* Failed payment logs failure and permits retry before lock expiration.
  - *Scenario 4 (Error Flow 3.3.2):* Forged signature rejected with HTTP 400.

---

### UC-REG-06: Ticket Cancellation and 2-Hour Cutoff Refund
- **Brief Description:** A customer requests cancellation of a confirmed booking; system enforces strict 2-hour pre-show cutoff, calculates refund policy, releases seats, and initiates Razorpay refund.
- **Actors:** Registered User (Customer), Razorpay Refund API
- **Pre-Conditions:** Customer holds a booking in 'confirmed' status; showtime is in the future.
- **Post-Conditions:** If eligible, booking marked 'cancelled', seats marked 'available', refund record created, and refund initiated.
- **Flow of Events:**
  - **3.1 Basic Flow:**
    - 3.1.1 Customer views booking history (`/bookings`) and clicks "Cancel Booking" on a confirmed ticket.
    - 3.1.2 Frontend checks eligibility (`GET /api/bookings/{booking_id}/cancel-eligibility`).
    - 3.1.3 Backend computes difference between current UTC timestamp and show start time.
    - 3.1.4 Because time remaining > 2 hours (120 minutes), backend returns `eligible=true`, along with refund policy (100% ticket base refund, convenience fees non-refundable).
    - 3.1.5 Customer confirms cancellation modal (`POST /api/bookings/{booking_id}/cancel`).
    - 3.1.6 Backend updates booking status to 'cancelled', updates seats back to 'available' (re-listing them for other users).
    - 3.1.7 Backend initiates Razorpay refund API call for eligible amount and records `refund_id`.
    - 3.1.8 System triggers cancellation notification email to customer.
  - **3.2 Alternative Flows:**
    - *3.2.1 Partial Refund Policy:* Show terms specify 50% refund between 2 and 24 hours; system accurately calculates 50% refund deduction.
  - **3.3 Error Flows:**
    - *3.3.1 Within 2-Hour Cutoff Boundary:* Cancellation requested at 1 hour 59 minutes before showtime; backend rejects with HTTP 400 "Cancellations not permitted within 2 hours of show start time".
    - *3.3.2 Past Event:* Attempting to cancel an event that has already commenced or concluded; returns HTTP 400 "Cannot cancel past bookings".
    - *3.3.3 Already Cancelled:* Attempting to cancel a previously cancelled or refunded ticket; returns HTTP 400 "Booking already cancelled".
- **Derived Use Case Scenarios:**
  - *Scenario 1 (Basic Flow):* Cancellation requested 5 hours before showtime; full refund processed and seats released.
  - *Scenario 2 (Error Flow 3.3.1 - BVA Boundary):* Cancellation requested at T - 1h59m rejected with HTTP 400.
  - *Scenario 3 (Basic Flow - BVA Boundary):* Cancellation requested at T - 2h01m accepted successfully.
  - *Scenario 4 (Error Flow 3.3.2):* Cancellation of past show rejected.

---

### UC-REG-07: Peer-to-Peer Ticket Split and Transfer
- **Brief Description:** A customer transfers one or more individual tickets from a multi-ticket booking to another user via email/phone, generating a new ticket code for the recipient and invalidating the original ticket.
- **Actors:** Registered User (Sender), Registered User (Recipient)
- **Pre-Conditions:** Sender owns a confirmed multi-ticket booking; transfer cutoff (> 2 hours before show) is satisfied.
- **Post-Conditions:** New ticket issued to recipient; sender's ticket invalidated; audit log created.
- **Flow of Events:**
  - **3.1 Basic Flow:**
    - 3.1.1 Sender selects a specific ticket in `/tickets` and clicks "Transfer Ticket".
    - 3.1.2 Sender enters recipient's email address and optional message.
    - 3.1.3 System validates recipient email and verifies ticket is not already used, scanned, or transferred (`POST /api/transfers`).
    - 3.1.4 System creates pending transfer invitation and sends email/notification with accept link to recipient.
    - 3.1.5 Recipient logs into TicketFlow, navigates to `/tickets/received`, and clicks "Accept Transfer" (`POST /api/transfers/{transfer_id}/accept`).
    - 3.1.6 Backend executes atomic transaction: revokes sender's ticket QR code, generates fresh ticket record and QR for recipient, and updates transfer status to 'completed'.
  - **3.2 Alternative Flows:**
    - *3.2.1 Standing Zone Ticket Split:* Sender splits 2 standing zone tickets out of 4 to a friend.
    - *3.2.2 Sender Cancels Transfer:* Before recipient accepts, sender cancels invitation (`POST /api/transfers/{transfer_id}/cancel`); ticket returns to sender.
    - *3.2.3 Recipient Declines:* Recipient declines transfer; ticket reverts to sender.
  - **3.3 Error Flows:**
    - *3.3.1 Self Transfer:* Sender enters their own email; system blocks with HTTP 400 "Cannot transfer ticket to yourself".
    - *3.3.2 Transfer of Used/Scanned Ticket:* Attempting to transfer a ticket that was already checked in at gate; returns HTTP 400 "Scanned tickets cannot be transferred".
    - *3.3.3 Transfer Past Cutoff:* Transfer attempted within 2 hours of showtime; returns HTTP 400 "Ticket transfers close 2 hours before show".
- **Derived Use Case Scenarios:**
  - *Scenario 1 (Basic Flow):* Successful ticket transfer from User A to User B; User A loses ticket access, User B gains valid QR.
  - *Scenario 2 (Alt Flow 3.2.2):* Sender cancels pending transfer before acceptance; sender retains ownership.
  - *Scenario 3 (Error Flow 3.3.1):* Self-transfer attempt rejected.
  - *Scenario 4 (Error Flow 3.3.2):* Scanned ticket transfer rejected.

---

### UC-ORG-01: Submit Organizer KYC Verification Application
- **Brief Description:** A prospective event organizer applies for verification by providing organization legal name, PAN, GSTIN, bank account with IFSC, and uploading identity documents to the secure vault.
- **Actors:** Event Organizer (Manager)
- **Pre-Conditions:** User is logged in with manager role; no previously approved application exists.
- **Post-Conditions:** Application stored with status 'submitted'; documents uploaded to Supabase private storage vault; application placed in admin review queue.
- **Flow of Events:**
  - **3.1 Basic Flow:**
    - 3.1.1 Organizer navigates to `/verification/organizer`.
    - 3.1.2 Organizer fills in Organization Name, Business Type, 10-character PAN (`AAAAA9999A`), 15-character GSTIN, Bank Account Number, and 11-character IFSC code (`AAAA0123456`).
    - 3.1.3 Organizer uploads PAN document and Certificate of Incorporation (PDF/JPEG/PNG <= 10MB) (`POST /api/verification/cases/{case_id}/documents`).
    - 3.1.4 Backend validates statutory formats via regex (`identity_validators.py`): PAN regex `^[A-Z]{5}[0-9]{4}[A-Z]{1}$`, IFSC regex `^[A-Z]{4}0[A-Z0-9]{6}$`.
    - 3.1.5 Organizer reviews summary and clicks "Submit Application" (`POST /api/verification/organizer/applications/{application_id}/submit`).
    - 3.1.6 Application status transitions to 'submitted' / 'in_review'.
  - **3.2 Alternative Flows:**
    - *3.2.1 Draft Save:* Organizer saves partial progress without submitting; status remains 'draft'.
  - **3.3 Error Flows:**
    - *3.3.1 Invalid PAN Format:* User enters "12345ABCDE"; regex validation fails; returns HTTP 422 "Invalid PAN format. Must be 5 letters, 4 digits, 1 letter".
    - *3.3.2 Invalid IFSC Code:* User enters 10 characters or 5th character not '0'; returns HTTP 422 "Invalid IFSC format".
    - *3.3.3 File Too Large (> 10MB):* Uploading 12MB file rejected with HTTP 413 "File size exceeds 10MB limit".
- **Derived Use Case Scenarios:**
  - *Scenario 1 (Basic Flow):* Valid statutory KYC inputs and file upload successfully submitted.
  - *Scenario 2 (Error Flow 3.3.1):* Malformed PAN rejected by format validator.
  - *Scenario 3 (Error Flow 3.3.2):* Invalid IFSC code rejected.
  - *Scenario 4 (Error Flow 3.3.3):* Boundary test: 10.1MB file upload rejected by vault guard.

---

### UC-ORG-02: Submit Venue Verification and Licensing Case
- **Brief Description:** An organizer submits physical venue verification details including Municipal Licence Number, Fire Safety NOC, layout blueprints, and maximum seating capacity.
- **Actors:** Event Organizer (Manager)
- **Pre-Conditions:** Organizer's KYC is approved (`payout_eligible=true`); manager role active.
- **Post-Conditions:** Venue verification case created in 'submitted' state for admin inspection.
- **Flow of Events:**
  - **3.1 Basic Flow:**
    - 3.1.1 Manager navigates to `/venue-verification`.
    - 3.1.2 Manager inputs Venue Name, Full Address, City, Postal Code, Latitude/Longitude coordinates (or selects on interactive map), Capacity, and License Numbers.
    - 3.1.3 Manager uploads Fire NOC and Municipal Licence documents (`POST /api/venue-verification/{case_id}/documents`).
    - 3.1.4 Manager defines seating layout template (cinema screen, concert hall, or stadium curved tiers).
    - 3.1.5 Manager clicks "Submit for Verification" (`POST /api/venue-verification/{case_id}/submit`).
    - 3.1.6 System verifies required documents are attached and marks case 'submitted'.
  - **3.2 Alternative Flows:**
    - *3.2.1 Coordinate Auto-Detection:* Manager clicks "Use Current Location"; browser geolocation populates lat/lng.
  - **3.3 Error Flows:**
    - *3.3.1 Missing Mandatory Document:* Manager attempts to submit without uploading Fire NOC; returns HTTP 400 "Fire Safety NOC document is mandatory".
    - *3.3.2 Zero or Negative Capacity:* Manager enters capacity = 0 or -50; returns HTTP 422 "Capacity must be a positive integer greater than zero".
- **Derived Use Case Scenarios:**
  - *Scenario 1 (Basic Flow):* Complete venue data with NOC attached submitted successfully.
  - *Scenario 2 (Error Flow 3.3.1):* Missing NOC triggers validation error blocking submission.
  - *Scenario 3 (Error Flow 3.3.2):* BVA test: Capacity = 0 rejected with HTTP 422.

---

### UC-ORG-05: Gate Check-in via One-Time QR Code Scanner
- **Brief Description:** Venue gate manager scans customer's ticket QR code using venue scanner app; system verifies cryptographic signature, checks ticket validity, and marks ticket 'used', rejecting duplicate scans.
- **Actors:** Event Organizer / Gate Staff
- **Pre-Conditions:** Show is currently scheduled today; gate staff is logged in with manager/admin privileges.
- **Post-Conditions:** Ticket marked 'used' with scan timestamp; gate opens for customer; re-scan returns HTTP 409 conflict.
- **Flow of Events:**
  - **3.1 Basic Flow:**
    - 3.1.1 Gate staff opens scanner camera on `/tickets/scan` or sends scanned payload (`POST /api/tickets/scan`).
    - 3.1.2 Backend decrypts QR payload, extracts `booking_id` and `ticket_code`.
    - 3.1.3 Backend verifies ticket belongs to a show at the manager's authorized venue.
    - 3.1.4 Backend checks current ticket status: status is 'valid' and `scanned_at` is NULL.
    - 3.1.5 Backend atomically updates ticket status to 'used' and sets `scanned_at = NOW()`.
    - 3.1.6 Scanner interface displays green confirmation banner: "ACCESS GRANTED — Seat A12 — John Doe".
  - **3.2 Alternative Flows:**
    - *3.2.1 Manual Ticket Code Entry:* If camera is unable to focus on phone screen, staff manually types 8-character ticket code.
  - **3.3 Error Flows:**
    - *3.3.1 Duplicate Scan (Already Checked In):* Customer or scammer attempts to enter twice with duplicate screenshot; backend detects `scanned_at IS NOT NULL`; returns HTTP 409 Conflict: "ALREADY SCANNED at 18:32:10 — DUPLICATE ENTRY DETECTED".
    - *3.3.2 Invalid Show / Wrong Venue:* QR code belongs to a different show or different date; returns HTTP 400 "Ticket not valid for this show/date".
    - *3.3.3 Cancelled Ticket:* Customer presents ticket for a cancelled/refunded booking; returns HTTP 400 "Ticket is cancelled".
- **Derived Use Case Scenarios:**
  - *Scenario 1 (Basic Flow):* Valid unused ticket scanned; green access granted and status updated to 'used'.
  - *Scenario 2 (Error Flow 3.3.1):* Immediate second scan of same ticket returns HTTP 409 duplicate entry alarm.
  - *Scenario 3 (Error Flow 3.3.2):* QR code for tomorrow's show rejected at gate today.
  - *Scenario 4 (Error Flow 3.3.3):* Cancelled ticket QR rejected with invalid status alert.

---

### UC-ADM-01: Review Organizer KYC Applications with Mandatory Reason
- **Brief Description:** Platform administrator reviews pending organizer KYC submissions, inspects legal documents, and issues an approval or a rejection with a mandatory justification.
- **Actors:** Platform Administrator
- **Pre-Conditions:** Admin is logged in (`role='admin'`); pending organizer applications exist in `/admin/organizers`.
- **Post-Conditions:** Application status updated to 'approved' (granting show listing and payout rights) or 'rejected'; organizer notified by email.
- **Flow of Events:**
  - **3.1 Basic Flow:**
    - 3.1.1 Admin views organizer review queue (`GET /api/admin/organizers/reviews`).
    - 3.1.2 Admin claims an application (`POST /api/admin/organizers/{id}/claim`) to prevent concurrent admin conflict.
    - 3.1.3 Admin inspects PAN, GSTIN, bank details, and downloads verified documents (`GET /api/verification/documents/{id}/view`).
    - 3.1.4 Admin clicks "Approve Application" (`POST /api/admin/organizers/{id}/decision` with `action='approve'`).
    - 3.1.5 Backend updates application status to 'approved', sets `payout_eligible=true`, releases claim lock, and logs event in `admin_audit_logs`.
    - 3.1.6 Notification email dispatched to organizer.
  - **3.2 Alternative Flows:**
    - *3.2.1 Rejection with Justification:* Admin finds blurry document; selects `action='reject'`, inputs mandatory reason: "PAN document illegible; please re-upload clear color scan". Backend records rejection reason and updates status to 'rejected'.
    - *3.2.2 Release Claim:* Admin unclaims application without decision (`POST /api/admin/organizers/{id}/release`); returns case to shared pool.
  - **3.3 Error Flows:**
    - *3.3.1 Rejection Without Reason:* Admin attempts to reject without providing a explanation string; backend validation rejects request with HTTP 422: "Rejection reason is mandatory when declining an application".
    - *3.3.2 Non-Admin Access:* User with customer or manager role attempts to call admin decision endpoint; backend rejects with HTTP 403 Forbidden.
- **Derived Use Case Scenarios:**
  - *Scenario 1 (Basic Flow):* Admin claims, reviews, and approves organizer application.
  - *Scenario 2 (Alt Flow 3.2.1):* Admin rejects application with detailed reason string.
  - *Scenario 3 (Error Flow 3.3.1):* Rejection with empty reason string fails with HTTP 422.
  - *Scenario 4 (Error Flow 3.3.2):* Unauthorized role access to admin queue returns HTTP 403.

---

### UC-SUP-01: Customer Support Ticket Lifecycle and Threaded Replies
- **Brief Description:** A customer submits a help request regarding a booking; customer care agents and admins participate in a threaded conversation to resolve the issue.
- **Actors:** Registered User (Customer), Customer Care Agent / Platform Admin
- **Pre-Conditions:** Customer is authenticated; has a question or issue.
- **Post-Conditions:** Support ticket created with unique reference ID; threaded replies stored; status tracked to 'resolved'.
- **Flow of Events:**
  - **3.1 Basic Flow:**
    - 3.1.1 Customer navigates to `/support/new`.
    - 3.1.2 Customer selects Category (Booking, Payment, Cancellation, General), enters Subject, optional `booking_id`, and Message body.
    - 3.1.3 Customer clicks "Submit Request" (`POST /api/support/requests`).
    - 3.1.4 Backend creates ticket with status 'open', generates tracking ID (e.g., `REQ-2026-0042`), and notifies support staff.
    - 3.1.5 Support agent opens ticket at `/admin/support/requests/{request_id}` and posts reply (`POST /api/admin/support/requests/{id}/reply`).
    - 3.1.6 System updates ticket status to 'in_progress' and sends email notification to customer.
    - 3.1.7 When customer confirms issue is solved, agent sets status to 'resolved' (`PATCH /api/admin/support/requests/{id}/status`).
  - **3.2 Alternative Flows:**
    - *3.2.1 Customer Reopens Ticket:* Within 7 days of resolution, customer replies with a follow-up; status automatically reopens to 'open'.
  - **3.3 Error Flows:**
    - *3.3.1 Empty Message Body:* Customer attempts to submit blank support ticket; returns HTTP 422 "Message body cannot be empty".
    - *3.3.2 Unauthorized Inspection:* User attempts to view support ticket belonging to another customer; returns HTTP 403/404.
- **Derived Use Case Scenarios:**
  - *Scenario 1 (Basic Flow):* Creation, agent reply, and resolution of support ticket.
  - *Scenario 2 (Alt Flow 3.2.1):* Follow-up reply automatically transitions status from 'resolved' to 'open'.
  - *Scenario 3 (Error Flow 3.3.1):* Blank subject or body rejected with HTTP 422.
  - *Scenario 4 (Error Flow 3.3.2):* Cross-customer ticket access blocked.

---
