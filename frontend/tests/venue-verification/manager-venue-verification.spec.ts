import { expect, test } from "@playwright/test";
import { fakeLogin, FIREBASE_API_KEY } from "../helpers/fakeLogin";

test.skip(
  !FIREBASE_API_KEY,
  "Set NEXT_PUBLIC_FIREBASE_API_KEY to the value the frontend was built with"
);

const CASE_ID = "11111111-1111-1111-1111-111111111111";
const VENUE_ID = "22222222-2222-2222-2222-222222222222";

const application = {
  id: CASE_ID,
  venue_id: VENUE_ID,
  name: "Test Venue",
  address: "1 Test Street",
  city: "Ahmedabad",
  state: "Gujarat",
  pincode: "380001",
  licensed_capacity: 200,
  license_expiry: null,
  noc_expiry: null,
  latitude: null,
  longitude: null,
  status: "draft",
  version: 1,
};

async function mockVenueApi(page: Parameters<typeof fakeLogin>[0]) {
  const screens: { id: string; name: string; capacity: number }[] = [];
  const documents: {
    id: string;
    kind: "venue_photo" | "seating_plan";
    original_filename: string;
  }[] = [];

  await fakeLogin(page, ["manager"], "Manager");

  await page.route("**/api/venue-verification/mine", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([application]),
    })
  );

  await page.route(`**/api/manager/venues/${VENUE_ID}/screens`, async (route) => {
    if (route.request().method() === "POST") {
      const body = route.request().postDataJSON();
      const screen = {
        id: `screen-${screens.length + 1}`,
        name: body.name,
        capacity: body.capacity,
      };
      screens.push(screen);
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify(screen),
      });
    }

    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(screens),
    });
  });

  await page.route(
    `**/api/venue-verification/${CASE_ID}/documents**`,
    async (route) => {
      const request = route.request();
      const url = new URL(request.url());

      if (request.method() === "POST") {
        const kind = request.postData()?.includes("seating_plan")
          ? "seating_plan"
          : "venue_photo";
        const document = {
          id: `document-${documents.length + 1}`,
          kind,
          original_filename: `attachment-${documents.length + 1}.png`,
        };
        documents.push(document);
        return route.fulfill({
          status: 201,
          contentType: "application/json",
          body: JSON.stringify({ message: "File uploaded" }),
        });
      }

      if (request.method() === "DELETE") {
        const documentId = url.pathname.split("/").pop();
        const index = documents.findIndex((document) => document.id === documentId);
        if (index >= 0) documents.splice(index, 1);

        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ message: "Attachment removed" }),
        });
      }

      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(documents),
      });
    }
  );
}

async function openDraft(page: Parameters<typeof fakeLogin>[0]) {
  await page.goto("/venue-verification");
  await page.getByRole("button", { name: "Edit" }).click();
}

test("manager can add multiple screens with capacity and layout", async ({ page }) => {
  await mockVenueApi(page);
  await openDraft(page);

  await page.getByPlaceholder("Screen name").fill("Screen A");
  await page.getByPlaceholder("Licensed screen capacity").fill("10");
  await page.getByPlaceholder("Rows").fill("2");
  await page.getByPlaceholder("Seats per row").fill("5");
  await page.getByRole("button", { name: "Add screen" }).click();
  await expect(page.getByText("Screen A — capacity: 10")).toBeVisible();

  await page.getByPlaceholder("Screen name").fill("Screen B");
  await page.getByPlaceholder("Licensed screen capacity").fill("20");
  await page.getByPlaceholder("Rows").fill("4");
  await page.getByPlaceholder("Seats per row").fill("5");
  await page.getByRole("button", { name: "Add screen" }).click();
  await expect(page.getByText("Screen B — capacity: 20")).toBeVisible();
});

test("manager can upload multiple attachments and remove one", async ({ page }) => {
  await mockVenueApi(page);
  await openDraft(page);

  await page.getByLabel("Venue photos").setInputFiles([
    { name: "front.png", mimeType: "image/png", buffer: Buffer.from("photo one") },
    { name: "entrance.png", mimeType: "image/png", buffer: Buffer.from("photo two") },
  ]);

  await expect(page.getByText("2 attachments uploaded")).toBeVisible();
  await expect(page.getByText("attachment-1.png")).toBeVisible();
  await expect(page.getByText("attachment-2.png")).toBeVisible();

  await page.getByRole("button", { name: "Remove" }).first().click();
  await expect(page.getByText("attachment-1.png")).toHaveCount(0);
  await expect(page.getByText("attachment-2.png")).toBeVisible();
});