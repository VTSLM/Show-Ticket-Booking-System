import { describe, expect, it } from "vitest";
import { googleMapsUrl } from "@/lib/maps";

describe("maps helpers", () => {
  it("prefers pinned coordinates over text address", () => {
    const url = googleMapsUrl(
      { latitude: 23.0225, longitude: 72.5714, venue_name: "Hall", city: "Ahmedabad" },
      { lat: 23.1, lng: 72.6 }
    );
    expect(url).toBe(
      "https://www.google.com/maps/dir/?api=1&destination=23.0225%2C72.5714&origin=23.1%2C72.6"
    );
  });

  it("falls back to venue address and handles missing/invalid coordinates", () => {
    expect(googleMapsUrl({ venue_name: "PVR", address: "SG Hwy", city: "Ahmedabad" })).toBe(
      "https://www.google.com/maps/dir/?api=1&destination=PVR%2C+SG+Hwy%2C+Ahmedabad"
    );
    expect(googleMapsUrl({ latitude: undefined, longitude: 72.5 })).toBeNull();
    expect(googleMapsUrl({ latitude: null, longitude: null })).toBeNull();
    expect(googleMapsUrl({ latitude: "", longitude: "72.5", venue_name: "" })).toBeNull();
    expect(googleMapsUrl({ latitude: "bad", longitude: 72.5, city: "Surat" })).toBe(
      "https://www.google.com/maps/dir/?api=1&destination=Surat"
    );
  });
});
