import { describe, expect, it } from "vitest";
import { LAYOUT_LABELS, layoutFits, layoutWarning } from "@/lib/layouts";

describe("venue layout helpers", () => {
  it("checks natural layout fit per event type", () => {
    expect(layoutFits("movie", "cinema")).toBe(true);
    expect(layoutFits("MOVIE", "CINEMA")).toBe(true);
    expect(layoutFits("movie", "concert")).toBe(false);
    expect(layoutFits("concert", "concert")).toBe(true);
    expect(layoutFits("concert", "other")).toBe(true);
    expect(layoutFits("concert", "cinema")).toBe(false);
    expect(layoutFits("concert", "theatre")).toBe(false);
    expect(layoutFits("theatre", "theatre")).toBe(true);
    expect(layoutFits("theatre", "concert")).toBe(false);
    expect(layoutFits("comedy", "theatre")).toBe(true);
    expect(layoutFits("comedy", "concert")).toBe(true);
    expect(layoutFits("comedy", "other")).toBe(true);
    expect(layoutFits("comedy", "cinema")).toBe(false);
    expect(layoutFits(null, null)).toBe(true);
    expect(layoutFits(undefined, "concert")).toBe(false);
    expect(layoutFits("concert", undefined)).toBe(false);
  });

  it("returns contextual warnings for mismatched combinations", () => {
    expect(layoutWarning("movie", "cinema")).toBeNull();
    expect(layoutWarning("comedy", "theatre")).toBeNull();
    expect(layoutWarning("movie", "concert")).toContain(LAYOUT_LABELS.concert);
    expect(layoutWarning("movie", "theatre")).toContain(LAYOUT_LABELS.theatre);
    expect(layoutWarning("movie", "other")).toContain(LAYOUT_LABELS.other);
    expect(layoutWarning("movie", "custom")).toContain("custom layout");
    expect(layoutWarning(null, "concert")).toContain(LAYOUT_LABELS.concert);
    expect(layoutWarning("concert", "cinema")).toContain("cinema screen");
    expect(layoutWarning("concert", null)).toContain("cinema screen");
    expect(layoutWarning("concert", "theatre")).toContain("concert arena");
    expect(layoutWarning("theatre", "concert")).toContain("theatre layout");
    expect(layoutWarning("other", "cinema")).toContain("cinema screen");
    expect(layoutWarning("other", "theatre")).toBeNull();
  });
});
