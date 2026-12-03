import { test, expect, Page } from "@playwright/test";

// Phone layout (P2, P6, D1): results on the first screen of Browse, Book Tickets
// in reach on the event page, and a footer on public pages.
const shows = Array.from({ length: 6 }, (_, i) => ({
  show_id: `s${i}`, start_time: "2030-12-15T18:30:00", base_price: 250 + i * 50, show_status: "scheduled",
  event_id: `event-${i}`, title: `Event ${i}`, event_type: "movie", language: "English", genre: "Drama",
  duration_minutes: 120, poster_url: null, venue_id: "v", venue_name: "PVR Ahmedabad", city: "Ahmedabad",
  screen_name: "Audi 1", capacity: 100, available_seats: 50, total_seats: 100,
}));
const event = {
  id: "event-1", title: "Dune: Part Two", description: "Paul joins the Fremen.", event_type: "movie",
  duration_minutes: 166, language: "English", genre: "Sci-Fi", status: "published", cast_crew: [], artists: [],
  formats: [], terms_and_conditions: "", organizer_name: "Demo",
  upcoming_shows: [
    { show_id: "show-1", start_time: "2030-12-15T12:00:00Z", base_price: 300, venue_name: "PVR Ahmedabad", screen_name: "Audi 1" },
    { show_id: "show-2", start_time: "2030-12-15T15:00:00Z", base_price: 180, venue_name: "INOX", screen_name: "Audi 2" },
  ],
};

async function phone(page: Page) {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/**", (route) => {
    const url = route.request().url();
    const json = (b: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(b) });
    if (url.includes("/api/browse/shows")) return json(shows);
    if (url.includes("/api/browse/cities")) return json(["Ahmedabad"]);
    if (/\/api\/browse\/events\//.test(url)) return json(event);
    return json([]);
  });
}

test("Browse keeps extra filters behind a Filters button on phones", async ({ page }) => {
  await phone(page);
  await page.goto("/browse");
  await expect(page.getByLabel("Filter by language")).toBeHidden();
  await expect(page.getByLabel("Pick a specific date")).toBeHidden();

  await page.getByRole("button", { name: /Filters/ }).click();
  await expect(page.getByLabel("Filter by language")).toBeVisible();
  await page.getByLabel("Filter by language").selectOption("English");
  await page.getByRole("button", { name: /Filters/ }).click();
  await expect(page.getByRole("button", { name: /Filters\s*1/ })).toBeVisible();
});

test("event page has a Book Tickets bar on phones", async ({ page }) => {
  await phone(page);
  await page.goto("/events/event-1");
  const bar = page.getByTestId("mobile-book-bar");
  await expect(bar).toBeVisible();
  await expect(bar).toContainText("From ₹180");
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight / 2));
  await expect(bar.getByRole("button", { name: "Book Tickets" })).toBeInViewport();
});

test("public pages have a footer with help links", async ({ page }) => {
  await phone(page);
  await page.goto("/browse");
  const footer = page.getByRole("contentinfo");
  await expect(footer.getByRole("link", { name: "Help and FAQs" })).toHaveAttribute("href", "/help");
  await expect(footer.getByRole("link", { name: "My bookings" })).toBeVisible();
});
