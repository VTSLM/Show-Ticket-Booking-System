import { test, expect } from "@playwright/test";

// #222: a carousel shows at most 12 cards, then a card to see the rest.
const movies = Array.from({ length: 30 }, (_, i) => ({
  show_id: `s${i}`, start_time: "2030-12-15T18:30:00", base_price: 250, show_status: "scheduled",
  event_id: `event-${i}`, title: `Movie ${i}`, event_type: "movie", language: "English", genre: "Drama",
  duration_minutes: 120, poster_url: null, venue_id: "v", venue_name: "PVR", city: "Ahmedabad",
  screen_name: "A", capacity: 100, available_seats: 50, total_seats: 100,
}));
const recommended = Array.from({ length: 20 }, (_, i) => ({
  event_id: `event-${i}`, title: `Pick ${i}`, event_type: "movie", poster_url: null,
  next_show_time: "2030-12-15T18:30:00Z", city: "Ahmedabad", price_from: 250, reason: null,
  genre: "Drama", language: "English", avg_rating: null, review_count: 0, link: `/events/event-${i}`,
}));

test.beforeEach(async ({ page }) => {
  await page.route("**/api/**", (route) => {
    const url = route.request().url();
    const json = (b: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(b) });
    if (url.includes("/api/browse/shows")) return json(movies);
    if (url.includes("/api/browse/cities")) return json(["Ahmedabad"]);
    if (url.includes("/api/recommendations")) {
      return json({ personalized: false, recommended: [], trending: recommended, based_on: [], ai_reasons: false, fallback: null });
    }
    return json([]);
  });
});

test("Browse rows show 12 movies, then Show all loads the rest", async ({ page }) => {
  await page.goto("/browse");
  const titles = page.getByRole("heading", { name: /^Movie \d+$/ });
  await expect(titles).toHaveCount(12);
  await page.getByTestId("carousel-show-all").click();
  await expect(titles).toHaveCount(30);
  await expect(page.getByTestId("carousel-show-all")).toHaveCount(0);
});

test("home page rows show 12 events and a View more link to Browse", async ({ page }) => {
  await page.goto("/");
  const row = page.getByTestId("row-view-more");
  await expect(row).toBeVisible();
  await expect(row).toHaveAttribute("href", "/browse");
  await expect(row).toContainText("8 more on Browse");
});
