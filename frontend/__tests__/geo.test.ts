import { describe, expect, it } from "vitest";
import {
  formatDistance,
  haversineKm,
  IndiaCity,
  labelForPoint,
  NEARBY_RADIUS_KM,
} from "@/lib/geo";

const CITIES: IndiaCity[] = [
  { name: "Ahmedabad", state: "Gujarat", lat: 23.0225, lng: 72.5714 },
  { name: "Mumbai", state: "Maharashtra", lat: 19.076, lng: 72.8777 },
];

describe("geo helpers", () => {
  it("exports standard nearby radius", () => {
    expect(NEARBY_RADIUS_KM).toBe(100);
  });

  it("computes haversine distance accurately", () => {
    expect(haversineKm(23.0225, 72.5714, 23.0225, 72.5714)).toBe(0);
    // Exact distance Ahmedabad -> Mumbai is ~440.1 km (kills cos division mutants)
    const d = haversineKm(23.0225, 72.5714, 19.076, 72.8777);
    expect(d).toBeCloseTo(440.1, 0);
    // Exact 1 degree latitude ~ 111.19 km
    expect(haversineKm(10, 77, 11, 77)).toBeCloseTo(111.19, 1);
  });

  it("labels nearby points as city name within 15km and Near city otherwise", () => {
    expect(labelForPoint(23.03, 72.58, CITIES)).toBe("Ahmedabad");
    expect(labelForPoint(23.3, 72.58, CITIES)).toBe("Near Ahmedabad");
    expect(labelForPoint(19.08, 72.88, CITIES)).toBe("Mumbai");
    expect(labelForPoint(23.1234, 72.5678, [])).toBe("23.12, 72.57");
  });

  it("formats exact and approximate distances properly including default argument", () => {
    expect(formatDistance(null)).toBeNull();
    expect(formatDistance(undefined)).toBeNull();
    expect(formatDistance(Number.NaN)).toBeNull();
    // Default exact = true
    expect(formatDistance(0.85)).toBe("850 m away");
    expect(formatDistance(0.85, true)).toBe("850 m away");
    expect(formatDistance(1.0, true)).toBe("1.0 km away");
    expect(formatDistance(4.24, true)).toBe("4.2 km away");
    expect(formatDistance(0.85, false)).toBe("≈ 0.8 km away");
    expect(formatDistance(4.24, false)).toBe("≈ 4.2 km away");
  });
});
