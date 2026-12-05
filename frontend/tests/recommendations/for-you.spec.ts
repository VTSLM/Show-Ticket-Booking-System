import { test, expect, Page } from "@playwright/test";

// /for-you: recommendations as a 3D "Taste Galaxy" with a list fallback.
// The API is mocked; WebGL runs in the browser's software renderer.

const card = (id: string, title: string, extra: Record<string, unknown> = {}) => ({
  event_id: id,
  title,
  event_type: "concert",
  genre: "Rock",
  language: "Hindi",
  poster_url: null,
  next_show_time: "2030-01-05T13:30:00+00:00",
  city: "Ahmedabad",
  price_from: 999,
  avg_rating: 8.1,
  review_count: 4,
  link: `/events/${id}`,
  ...extra,
});

const BODY = {
  personalized: true,
  recommended: [
    card("r1", "Neon Skyline Tour", { score: 9.5, match: ["Because you booked Arijit Live"] }),
    card("r2", "Laugh Riot", { score: 6, genre: "Comedy", event_type: "comedy", match: ["You like Comedy"] }),
  ],
  trending: [card("t1", "Bollywood Symphony", { recent_bookings: 12 })],
  ai_reasons: false,
  fallback: null,
  based_on: ["your bookings"],
};

async function mock(page: Page, body: object) {
  for (const url of ["**/api/recommendations?**", "**/api/recommendations"]) {
    await page.route(url, (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) })
    );
  }
}

test("shows the 3D galaxy with every pick and trending event", async ({ page }) => {
  await mock(page, BODY);
  await page.goto("/for-you");

  const galaxy = page.getByTestId("taste-galaxy");
  await expect(galaxy).toBeVisible({ timeout: 20_000 });
  await expect(galaxy).toHaveAttribute("data-mode", "galaxy");
  await expect(galaxy).toHaveAttribute("data-nodes", "3");
  await expect(galaxy.locator("canvas")).toBeVisible();
  await expect(page.getByTestId("for-you-headline")).toContainText("2 picks for you");

  const list = page.getByTestId("galaxy-list");
  await expect(list).toContainText("#1Neon Skyline Tour");
  await expect(list).toContainText("TrendBollywood Symphony");
});

test("choosing an event shows why it was picked and links to booking", async ({ page }) => {
  await mock(page, BODY);
  await page.goto("/for-you");
  await page.getByTestId("galaxy-list").getByRole("button", { name: /Neon Skyline Tour/ }).click();

  const detail = page.getByTestId("galaxy-detail");
  await expect(detail).toContainText("Pick #1");
  await expect(detail).toContainText("Because you booked Arijit Live");
  await expect(detail).toContainText("From ₹999");
  await expect(page.getByTestId("galaxy-book")).toHaveAttribute("href", "/events/r1");
});

test("list view shows the normal recommendation rows", async ({ page }) => {
  await mock(page, BODY);
  await page.goto("/for-you");
  await page.getByTestId("view-list").click();
  await expect(page.getByTestId("trending-row")).toContainText("Bollywood Symphony");
  await expect(page.getByTestId("taste-galaxy")).toHaveCount(0);
});

test("reduced motion opens the list view first", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await mock(page, BODY);
  await page.goto("/for-you");
  await expect(page.getByTestId("view-list")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("taste-galaxy")).toHaveCount(0);
});

test("phones get the swipeable ring", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mock(page, BODY);
  await page.goto("/for-you");
  await expect(page.getByTestId("taste-galaxy")).toHaveAttribute("data-mode", "ring", { timeout: 20_000 });
});

test("an empty galaxy points to Browse", async ({ page }) => {
  await mock(page, { ...BODY, personalized: false, recommended: [], trending: [], fallback: "guest" });
  await page.goto("/for-you");
  await expect(page.getByTestId("galaxy-empty")).toContainText("Your galaxy is still empty");
});
