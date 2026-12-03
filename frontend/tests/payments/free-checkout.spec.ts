import { expect, test } from "@playwright/test";
import { fakeLogin, FIREBASE_API_KEY } from "../helpers/fakeLogin";

const bookingId = "f8fca959-7eb1-4ad1-acc2-c954ad56bcdc";

test.skip(!FIREBASE_API_KEY, "Set NEXT_PUBLIC_FIREBASE_API_KEY to match the frontend");

test("a ₹0 booking confirms without loading Razorpay", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await fakeLogin(page);
  let confirmed = false;
  let razorpayRequests = 0;
  await page.route("https://checkout.razorpay.com/**", async (route) => {
    razorpayRequests += 1;
    await route.abort();
  });
  await page.route(`**/api/bookings/${bookingId}`, (route) => route.fulfill({
    json: {
      id: bookingId,
      booking_number: "TF-20261201-LONG-BOOKING-REFERENCE-001",
      event_title: "Evening screening",
      status: confirmed ? "confirmed" : "pending",
      subtotal_amount: 499.95,
      discount_amount: 499.95,
      total_amount: 0,
      coupon_code: "FREE100_LONG_PROMOTIONAL_CODE",
      seats_info: Array.from({ length: 20 }, (_, i) => ({ row_label: "H", seat_number: i + 1 })),
    },
  }));
  await page.route(`**/api/tickets/bookings/${bookingId}/confirm-free`, async (route) => {
    expect(route.request().method()).toBe("POST");
    confirmed = true;
    await route.fulfill({ json: { ticket_id: "free-ticket" } });
  });

  await page.goto(`/payment?booking_id=${bookingId}`);
  const card = page.getByRole("region", { name: "Free booking" });
  await expect(card).toContainText("₹0.00");
  const bounds = await card.boundingBox();
  const title = await card.getByRole("heading").boundingBox();
  expect(title!.x - bounds!.x).toBeGreaterThanOrEqual(16);
  expect(bounds!.x + bounds!.width).toBeLessThan(360);
  expect(await card.evaluate((element) => element.scrollWidth)).toBeLessThanOrEqual(
    await card.evaluate((element) => element.clientWidth),
  );
  await expect(page.getByLabel("Mobile number for Razorpay")).toHaveCount(0);
  await page.getByRole("button", { name: "Confirm free booking" }).click();
  await expect(page).toHaveURL(new RegExp(`/bookings/${bookingId}$`));
  expect(confirmed).toBe(true);
  expect(razorpayRequests).toBe(0);
});

test("a positive booking total keeps the regular Razorpay checkout", async ({ page }) => {
  await fakeLogin(page);
  await page.route("https://checkout.razorpay.com/**", (route) => route.fulfill({
    contentType: "application/javascript",
    body: "window.Razorpay = function () {};",
  }));
  await page.route(`**/api/bookings/${bookingId}`, (route) => route.fulfill({
    json: {
      id: bookingId,
      booking_number: "TF-PAID",
      status: "pending",
      subtotal_amount: 499.95,
      discount_amount: 0,
      total_amount: 499.95,
      seats_info: [],
    },
  }));

  await page.route(`**/api/payments/orders/${bookingId}/status`, (route) => route.fulfill({
    json: { booking_id: bookingId, status: "open" },
  }));
  await page.route(`**/api/payments/booking/${bookingId}/attempts`, (route) => route.fulfill({
    json: { booking_status: "pending", state: "none", retry_allowed: true },
  }));
  await page.goto(`/payment?booking_id=${bookingId}`);
  await expect(page.getByRole("button", { name: "Pay ₹499.95" })).toBeEnabled();
  await expect(page.getByRole("button", { name: "Confirm free booking" })).toHaveCount(0);
});
