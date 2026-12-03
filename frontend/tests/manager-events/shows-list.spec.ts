import { test, expect } from "@playwright/test";
import { fakeLogin, FIREBASE_API_KEY } from "../helpers/fakeLogin";

// B1: a manager with thousands of shows got every one rendered at once.
test.skip(!FIREBASE_API_KEY, "Set NEXT_PUBLIC_FIREBASE_API_KEY to the value the frontend was built with");

const future = Date.now() + 7 * 86_400_000;
const shows = Array.from({ length: 60 }, (_, i) => ({
  id: `show-${i}`,
  event_id: "event-1",
  event_title: i % 2 ? "Dune: Part Two" : "Coldplay Live",
  venue_name: "PVR Ahmedabad",
  screen_name: `Audi ${i % 3}`,
  start_time: new Date(future + i * 3_600_000).toISOString(),
  base_price: 250,
  dynamic_pricing: false,
}));

test("manager shows list is searchable and loads 20 at a time", async ({ page }) => {
  await fakeLogin(page, ["manager"], "Manager");
  await page.route("**/api/**", (route) => {
    const url = route.request().url();
    const json = (b: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(b) });
    if (url.endsWith("/api/manager/shows")) return json(shows);
    if (url.includes("/api/verification/organizer/applications/me")) return json([{ id: "o", verification_status: "APPROVED" }]);
    return json([]);
  });

  await page.goto("/manager");
  await expect(page.getByText("All Shows (60)")).toBeVisible();
  const rows = page.getByRole("button", { name: "Delete" });
  await expect(rows).toHaveCount(20);

  await page.getByRole("button", { name: /Show 20 more \(40 left\)/ }).click();
  await expect(rows).toHaveCount(40);

  await page.getByLabel("Search shows").fill("dune");
  await expect(rows).toHaveCount(20);
  await expect(page.getByText(/Show 10 more \(10 left\)/)).toBeVisible();

  await page.getByRole("button", { name: "past", exact: true }).click();
  await expect(page.getByText("No shows match.")).toBeVisible();
});
