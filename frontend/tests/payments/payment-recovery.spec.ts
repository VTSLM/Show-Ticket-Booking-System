import { expect, test } from "@playwright/test";
import { fakeLogin, FIREBASE_API_KEY } from "../helpers/fakeLogin";

const booking = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc";

test.skip(!FIREBASE_API_KEY, "Set NEXT_PUBLIC_FIREBASE_API_KEY to match the frontend");

test("pending checkout waits for server confirmation without offering another payment", async ({ page }) => {
  await fakeLogin(page);
  let status = "pending";
  let checkoutRequests = 0;
  await page.route("**/checkout.razorpay.com/**", async (route) => {
    checkoutRequests += 1;
    await route.abort();
  });
  await page.route(`**/api/bookings/${booking}`, (route) => route.fulfill({
    json: { id: booking, status: "pending", total_amount: 490, seats_info: [] },
  }));
  await page.route(`**/api/payments/orders/${booking}/status`, (route) => route.fulfill({
    json: { booking_id: booking, status },
  }));
  await page.route(`**/api/tickets/bookings/${booking}/confirm`, (route) => route.fulfill({
    json: { ticket_id: "already-generated" },
  }));

  await page.goto(`/payment?booking_id=${booking}`);
  await expect(page.getByRole("status")).toContainText("checking your payment");
  await expect(page.getByRole("button", { name: /^Pay/ })).toHaveCount(0);
  status = "success";
  await expect(page).toHaveURL(new RegExp(`/bookings/${booking}$`), { timeout: 15_000 });
  expect(checkoutRequests).toBe(0);
});

test("a late capture pending review remains visible after reloading an expired booking", async ({ page }) => {
  await fakeLogin(page);
  await page.route(`**/api/bookings/${booking}`, (route) => route.fulfill({
    json: { id: booking, status: "expired", total_amount: 490, seats_info: [] },
  }));
  await page.route(`**/api/payments/orders/${booking}/status`, (route) => route.fulfill({
    json: { booking_id: booking, status: "needs_review" },
  }));

  await page.goto(`/payment?booking_id=${booking}`);
  await expect(page.getByRole("status")).toContainText("booking needs review");
  await expect(page.getByRole("button", { name: /^Pay/ })).toHaveCount(0);
});

test("an open booking still launches regular Razorpay checkout", async ({ page }) => {
  await fakeLogin(page);
  await page.route(`**/api/bookings/${booking}`, (route) => route.fulfill({
    json: { id: booking, status: "pending", total_amount: 490, seats_info: [] },
  }));
  await page.route(`**/api/payments/orders/${booking}/status`, (route) => route.fulfill({
    json: { booking_id: booking, status: "open" },
  }));
  await page.route(`**/api/payments/booking/${booking}/attempts`, (route) => route.fulfill({
    json: { booking_status: "pending", state: "none", retry_allowed: true },
  }));
  await page.route("**/api/payments/orders", (route) => route.fulfill({
    json: { booking_id: booking, razorpay_order_id: "order_fixture", amount: 49000, currency: "INR", key_id: "fixture" },
  }));
  await page.route("**/checkout.razorpay.com/**", (route) => route.fulfill({
    contentType: "application/javascript",
    body: "window.Razorpay = class { on() {} open() { document.body.dataset.checkoutOpened = 'yes'; } };",
  }));

  await page.goto(`/payment?booking_id=${booking}`);
  await page.getByLabel("Mobile number for Razorpay").fill("9876543210");
  await page.getByRole("button", { name: "Pay ₹490.00" }).click();
  await expect(page.locator("body")).toHaveAttribute("data-checkout-opened", "yes");
});

test("a failed attempt keeps the alternate method action available", async ({ page }) => {
  await fakeLogin(page);
  await page.route(`**/api/bookings/${booking}`, (route) => route.fulfill({
    json: { id: booking, status: "pending", total_amount: 490, seats_info: [] },
  }));
  await page.route(`**/api/payments/orders/${booking}/status`, (route) => route.fulfill({
    json: { booking_id: booking, status: "open" },
  }));
  await page.route(`**/api/payments/booking/${booking}/attempts`, (route) => route.fulfill({
    json: { booking_status: "pending", state: "failed", retry_allowed: true, last_method: "card" },
  }));
  await page.route("**/checkout.razorpay.com/**", (route) => route.fulfill({
    contentType: "application/javascript",
    body: "window.Razorpay = class {};",
  }));

  await page.goto(`/payment?booking_id=${booking}`);
  await expect(page.getByText("Your last payment by card did not go through", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: /Try another payment method/ })).toBeEnabled();
});

// D18: the Razorpay handler and the status poll both see the success, and the
// user used to get two "Payment confirmed" messages.
test("a successful payment shows one confirmation message", async ({ page }) => {
  await fakeLogin(page);
  let status = "open";
  await page.route(`**/api/bookings/${booking}`, (route) => route.fulfill({
    json: { id: booking, status: "pending", total_amount: 490, seats_info: [] },
  }));
  await page.route(`**/api/payments/orders/${booking}/status`, (route) => route.fulfill({
    json: { booking_id: booking, status },
  }));
  await page.route(`**/api/payments/booking/${booking}/attempts`, (route) => route.fulfill({
    json: { booking_status: "pending", state: "none", retry_allowed: true },
  }));
  await page.route("**/api/payments/orders", (route) => route.fulfill({
    json: { booking_id: booking, razorpay_order_id: "order_fixture", amount: 49000, currency: "INR", key_id: "fixture" },
  }));
  await page.route(`**/api/payments/orders/${booking}/verify`, (route) => {
    status = "success";
    return route.fulfill({ json: { booking_id: booking, status: "success" } });
  });
  await page.route(`**/api/tickets/bookings/${booking}/confirm`, (route) => route.fulfill({
    json: { ticket_id: "t1" },
  }));
  await page.route("**/checkout.razorpay.com/**", (route) => route.fulfill({
    contentType: "application/javascript",
    body: "window.Razorpay = class { constructor(o) { this.o = o; } on() {} open() { this.o.handler({ razorpay_payment_id: 'pay_1', razorpay_order_id: 'order_fixture', razorpay_signature: 'sig' }); } };",
  }));

  await page.goto(`/payment?booking_id=${booking}`);
  await page.getByLabel("Mobile number for Razorpay").fill("9876543210");
  await page.getByRole("button", { name: "Pay ₹490.00" }).click();
  await expect(page).toHaveURL(new RegExp(`/bookings/${booking}$`), { timeout: 15_000 });
  const message = page.getByText("Payment confirmed. Your ticket is available in My Bookings.");
  await expect(message.first()).toBeVisible();
  await page.waitForTimeout(1500);
  await expect(message).toHaveCount(1);
});
