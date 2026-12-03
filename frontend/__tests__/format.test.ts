import { describe, expect, it } from "vitest";
import { formatDate, formatDateTime } from "../lib/format";

describe("format", () => {
  it("formats a date without the time", () => {
    expect(formatDate("2026-12-03T06:30:00Z")).toMatch(/^3 Dec 2026$/);
  });

  it("formats a date and time without seconds", () => {
    const text = formatDateTime(new Date(2026, 11, 3, 19, 35, 9));
    expect(text).toContain("3 Dec 2026");
    expect(text).toMatch(/7:35\s*pm/i);
    expect(text).not.toContain(":09");
  });

  it("shows a dash for missing or invalid dates", () => {
    expect(formatDate(null)).toBe("—");
    expect(formatDateTime("not a date")).toBe("—");
  });
});
