import { test, expect } from "@playwright/test";

// #267: opening an event from far down /browse must start the event page at the top.
const shows = Array.from({ length: 36 }, (_, i) => ({
  show_id: `show-${i}`,
  start_time: "2030-12-15T18:30:00",
  base_price: 250,
  show_status: "scheduled",
  event_id: `event-${i}`,
  title: `Event ${i}`,
  event_type: "movie",
  language: "English",
  genre: "Drama",
  duration_minutes: 120,
  poster_url: null,
  description: "Test event.",
  venue_id: "venue-1",
  venue_name: "PVR Ahmedabad",
  city: "Ahmedabad",
  screen_name: "Audi 1",
  capacity: 100,
  available_seats: 50,
  total_seats: 100,
}));

const event = {
  id: "event-35",
  title: "Event 35",
  description: "A stand-up hour.",
  event_type: "other",
  duration_minutes: 75,
  language: "Hinglish",
  genre: "Stand-up Comedy",
  poster_url: null,
  status: "published",
  age_rating: "16+",
  cast_crew: [],
  artists: [{ name: "Test Comedian", role: "Comedian" }],
  formats: [],
  terms_and_conditions: "Test listing.",
  organizer_name: "TicketFlow Demo",
  shows: [],
};

test("opening an event from the bottom of Browse starts at the top", async ({ page }) => {
  await page.route("**/api/**", (route) => {
    const url = route.request().url();
    const json = (body: unknown) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (url.includes("/api/browse/shows")) return json(shows);
    if (url.includes("/api/browse/cities")) return json(["Ahmedabad"]);
    if (/\/api\/browse\/events\//.test(url)) {
      // The live event page shows a short loading state while this loads.
      return new Promise<void>((resolve) =>
        setTimeout(() => resolve(json(event)), 600)
      ).then(() => undefined);
    }
    return json([]);
  });

  await page.setViewportSize({ width: 1280, height: 450 });
  await page.goto("/browse");
  await expect(page.getByRole("heading", { name: "Event 0" }).first()).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  await page.waitForTimeout(500);
  expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(300);

  await page.locator('a[href^="/events/"]:not([href$="/reviews"])').last().click();
  await expect(page.getByRole("heading", { name: "Event 35" }).first()).toBeVisible();
  await page.waitForTimeout(300);
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
});
