# TicketFlow – GUI Testing Report

## 1. Overview

This document outlines the GUI (Graphical User Interface) testing performed on **TicketFlow – Show Ticket Booking System**. The testing focuses on validating the usability, functionality, responsiveness, and consistency of the application's interface across its different modules.

## 2. Testing Scope

- Authentication and User Management
- Show Discovery and Browsing
- Search and Filtering
- Show Details and Information
- Seat Matrix and Seat Selection
- Ticket Booking and Confirmation
- User Profile and Booking History
- Reviews and Ratings
- Manager Dashboard and Show Management
- AI Chatbot and Review Summarization
- Navigation and Responsive UI
- Error Handling and Regression Testing

## 3. GUI Test Cases

### 3.1 Authentication and User Management

| Test ID | Test Scenario | Expected Result | Status |
|---|---|---|---|
| TF-GUI-01 | Register using valid details | Account created successfully | Passed |
| TF-GUI-02 | Login using valid credentials | User successfully logged in | Passed |
| TF-GUI-03 | Login using incorrect credentials | Appropriate error displayed | Passed |
| TF-GUI-04 | Register using an existing email | Duplicate registration prevented | Passed |
| TF-GUI-05 | Submit login form with empty fields | Validation messages displayed | Passed |
| TF-GUI-06 | Toggle password visibility | Password visibility changes correctly | Passed |
| TF-GUI-07 | Navigate between Login and Register | Correct pages displayed | Passed |
| TF-GUI-08 | Logout from the application | User successfully logged out | Passed |

### 3.2 Show Discovery and Browsing

| Test ID | Test Scenario | Expected Result | Status |
|---|---|---|---|
| TF-GUI-09 | Open homepage | Homepage loads correctly | Passed |
| TF-GUI-10 | Browse available shows | Show listings displayed correctly | Passed |
| TF-GUI-11 | Open individual show details | Correct show information displayed | Passed |
| TF-GUI-12 | Search shows by title | Relevant results displayed | Passed |
| TF-GUI-13 | Search using unavailable keywords | Appropriate no-results message displayed | Passed |
| TF-GUI-14 | Apply show category filters | Shows filtered correctly | Passed |
| TF-GUI-15 | Apply multiple search filters | Combined filtering works correctly | Passed |
| TF-GUI-16 | Navigate between show listing pages | Correct content displayed | Passed |

### 3.3 Seat Matrix and Seat Selection

| Test ID | Test Scenario | Expected Result | Status |
|---|---|---|---|
| TF-GUI-17 | Open seat selection interface | Seat matrix displayed correctly | Passed |
| TF-GUI-18 | Select an available seat | Seat selection reflected visually | Passed |
| TF-GUI-19 | Select multiple seats | All selected seats highlighted | Passed |
| TF-GUI-20 | Deselect an already selected seat | Seat selection removed | Passed |
| TF-GUI-21 | Attempt to select an unavailable seat | Unavailable seat cannot be selected | Passed |
| TF-GUI-22 | Verify seat categories and pricing | Correct seat information displayed | Passed |
| TF-GUI-23 | Verify selected seat count | Selected seat count updated correctly | Passed |
| TF-GUI-24 | Navigate away from seat selection | Interface handles navigation correctly | Passed |

### 3.4 Booking and Confirmation

| Test ID | Test Scenario | Expected Result | Status |
|---|---|---|---|
| TF-GUI-25 | Proceed with selected seats | Booking flow initiated correctly | Passed |
| TF-GUI-26 | Verify booking summary | Selected seats and pricing displayed correctly | Passed |
| TF-GUI-27 | Complete booking process | Booking completed successfully | Passed |
| TF-GUI-28 | View booking confirmation | Confirmation details displayed correctly | Passed |
| TF-GUI-29 | View previous bookings | Booking history displayed correctly | Passed |
| TF-GUI-30 | Open individual booking details | Correct booking information displayed | Passed |

### 3.5 Reviews and Ratings

| Test ID | Test Scenario | Expected Result | Status |
|---|---|---|---|
| TF-GUI-31 | Submit a review for a show | Review submitted successfully | Passed |
| TF-GUI-32 | Submit a rating | Selected rating reflected correctly | Passed |
| TF-GUI-33 | View existing reviews | Reviews displayed correctly | Passed |
| TF-GUI-34 | Submit an empty review | Appropriate validation displayed | Passed |
| TF-GUI-35 | View AI-generated review summaries | Summary displayed correctly | Passed |

### 3.6 Manager Dashboard and Show Management

| Test ID | Test Scenario | Expected Result | Status |
|---|---|---|---|
| TF-GUI-36 | Access manager dashboard | Dashboard loads correctly | Passed |
| TF-GUI-37 | Create a new show | Show information submitted successfully | Passed |
| TF-GUI-38 | Edit existing show details | Updated information displayed correctly | Passed |
| TF-GUI-39 | Publish a show | Show becomes available for users | Passed |
| TF-GUI-40 | Configure seat matrix | Seat configuration displayed correctly | Passed |
| TF-GUI-41 | Update seat availability | Seat information updated correctly | Passed |
| TF-GUI-42 | Navigate through manager sections | Correct manager pages displayed | Passed |

### 3.7 AI Features and Application Assistance

| Test ID | Test Scenario | Expected Result | Status |
|---|---|---|---|
| TF-GUI-43 | Open AI chatbot interface | Chatbot interface loads correctly | Passed |
| TF-GUI-44 | Send a query to the AI chatbot | Appropriate response displayed | Passed |
| TF-GUI-45 | Request show recommendations | Relevant recommendations displayed | Passed |

### 3.8 General UI, Responsiveness and Regression

| Test ID | Test Scenario | Expected Result | Status |
|---|---|---|---|
| TF-GUI-46 | Verify navigation bar and links | Navigation works correctly | Passed |
| TF-GUI-47 | Verify buttons, forms and notifications | UI elements behave as expected | Passed |
| TF-GUI-48 | Resize application across screen sizes | Responsive layout maintained | Passed |
| TF-GUI-49 | Verify error handling and empty states | Appropriate feedback displayed | Passed |
| TF-GUI-50 | Retest previously resolved bugs | Fixed issues remain resolved | Passed |

## 4. Testing Methodology

The following approaches were considered during GUI testing:

1. **Manual GUI Testing:** Interacting with buttons, forms, navigation elements, and application modules.
2. **Functional Testing:** Verifying the expected behavior of different application features.
3. **Input Validation Testing:** Testing valid, invalid, empty, and boundary input conditions.
4. **Responsive Testing:** Checking the interface across different screen sizes.
5. **Regression Testing:** Rechecking previously resolved bugs and ensuring existing features remain functional.

## 5. Testing Conclusion

GUI testing covered 50 test scenarios across the major modules of TicketFlow. The testing checklist addresses authentication, show discovery, seat selection, booking workflows, reviews, manager operations, AI assistance, and general interface behavior.

These test cases provide a structured overview of the GUI testing performed to assess the application's usability, functionality, and consistency.

**Project:** TicketFlow – Show Ticket Booking System

**Testing Type:** Manual GUI and Functional Testing

**Total Test Cases:** 50

**Reported Status:** Passed
