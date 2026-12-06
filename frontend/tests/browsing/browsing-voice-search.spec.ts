import { test, expect, Page } from "@playwright/test";

const mockShows = [
  {
    show_id: "show-1",
    start_time: "2026-12-15T18:30:00",
    base_price: 250,
    show_status: "scheduled",
    event_id: "event-1",
    title: "Spider Verse",
    event_type: "movie",
    language: "English",
    genre: "Animation",
    duration_minutes: 120,
    poster_url: null,
    venue_id: "venue-1",
    venue_name: "PVR Ahmedabad",
    city: "Ahmedabad",
    address: "SG Highway",
    screen_name: "Audi 1",
    capacity: 100,
    available_seats: 50,
    total_seats: 100,
  },
];

/** A fake microphone: tapping the mic "hears" whatever the test says, or fails with the given error. */
async function fakeSpeech(page: Page, heard: string | null, error?: string) {
  await page.addInitScript(
    ({ heard, error }) => {
      class FakeRecognition {
        lang = "";
        interimResults = true;
        maxAlternatives = 5;
        onstart: any = null;
        onend: any = null;
        onerror: any = null;
        onresult: any = null;
        start() {
          (window as any).__voiceLang = this.lang;
          setTimeout(() => this.onstart?.(), 0);
          setTimeout(() => {
            if (error) this.onerror?.({ error });
            else this.onresult?.({ results: [[{ transcript: heard }]] });
            this.onend?.();
          }, 50);
        }
        stop() {
          this.onend?.();
        }
        abort() {}
      }
      Object.defineProperty(window, "webkitSpeechRecognition", { value: FakeRecognition, configurable: true, writable: true });
      Object.defineProperty(window, "SpeechRecognition", { value: undefined, configurable: true, writable: true });
    },
    { heard, error }
  );
}

async function mockBrowseApi(page: Page, searches: string[]) {
  await page.route("**/api/browse/india-cities", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: "[]" })
  );
  await page.route("**/api/browse/shows*", (route) => {
    const url = new URL(route.request().url());
    const search = url.searchParams.get("search");
    if (search) searches.push(search);
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(mockShows),
    });
  });
}

test.describe("Voice search on the browse page", () => {
  test("speaking a search fills the box and runs it", async ({ page }) => {
    const searches: string[] = [];
    await fakeSpeech(page, "Spider Verse.");
    await mockBrowseApi(page, searches);
    await page.goto("/browse");

    const mic = page.getByRole("button", { name: "Search by voice" });
    await expect(mic).toBeVisible();
    await mic.click();

    await expect(page.getByLabel(/search movies, venues, genres, or cities/i)).toHaveValue("Spider Verse");
    await expect.poll(() => searches.includes("Spider Verse")).toBe(true);
    await expect(page.getByRole("heading", { name: /results for "spider verse"/i })).toBeVisible();
    expect(await page.evaluate(() => (window as any).__voiceLang)).toBe("en-IN");
  });

  test("a denied microphone shows a helpful message and leaves the box alone", async ({ page }) => {
    await fakeSpeech(page, null, "not-allowed");
    await mockBrowseApi(page, []);
    await page.goto("/browse");

    await page.getByRole("button", { name: "Search by voice" }).click();

    await expect(page.getByText(/microphone permission was denied/i)).toBeVisible();
    await expect(page.getByLabel(/search movies, venues, genres, or cities/i)).toHaveValue("");
  });

  test("the mic button is hidden when the browser cannot do speech recognition", async ({ page }) => {
    await page.addInitScript(() => {
      Object.defineProperty(window, "webkitSpeechRecognition", { value: undefined, configurable: true, writable: true });
      Object.defineProperty(window, "SpeechRecognition", { value: undefined, configurable: true, writable: true });
    });
    await mockBrowseApi(page, []);
    await page.goto("/browse");

    await expect(page.getByLabel(/search movies, venues, genres, or cities/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /search by voice/i })).toHaveCount(0);
  });
});
