import { describe, expect, it } from "vitest";
import { computeArena, isFanPitZone, ringPath, SEAT } from "@/components/arenaLayout";

const SEATS = [
  { show_seat_id: "s1", row_label: "A", seat_number: 1, seat_type: "standard", section_name: "North" },
  { show_seat_id: "s2", row_label: "A", seat_number: 2, seat_type: "standard", section_name: "North" },
  { show_seat_id: "s3", row_label: "B", seat_number: 1, seat_type: "premium", section_name: "VIP" },
  { show_seat_id: "s4", row_label: "B", seat_number: 2, seat_type: "premium", section_name: "VIP" },
  { show_seat_id: "s5", row_label: "B", seat_number: 3, seat_type: "standard", section_name: "VIP" },
];

const ZONES = [
  { id: "z-ga", name: "General Standing", zone_type: "standing", display_order: 2 },
  { id: "z-pit", name: "Front Fan Pit", zone_type: "standing", display_order: 1 },
  { id: "z-pit2", name: "Zone A", zone_type: "fan_pit", display_order: 0 },
];

describe("arenaLayout geometry helpers", () => {
  it("exports seat size constant and detects fan pit zones", () => {
    expect(SEAT).toBe(34);
    expect(isFanPitZone(ZONES[0])).toBe(false);
    expect(isFanPitZone(ZONES[1])).toBe(true);
    expect(isFanPitZone(ZONES[2])).toBe(true);
  });

  it("computes horseshoe front-stage layout with sorted rings and premium bands", () => {
    const geom = computeArena(SEATS, ZONES, "front");
    expect(geom.center).toBe(false);
    expect(geom.seats.size).toBe(5);
    expect(geom.rings).toHaveLength(3);
    expect(geom.rings[0].isFanPit).toBe(true);
    expect(geom.rings[2].isFanPit).toBe(false);
    expect(geom.bands).toHaveLength(2);
    expect(geom.bands[0].name).toBe("North");
    expect(geom.bands[1].name).toBe("VIP");
    expect(geom.bands[1].color).toBe("#f59e0b"); // majority premium
    expect(geom.rowLabels).toHaveLength(2); // right end only for horseshoe
    expect(geom.sectionLabels.every((l) => l.anchor === "end")).toBe(true);
    expect(geom.stageW).toBeLessThanOrEqual(420);
  });

  it("computes full 360-degree bowl layout for center stage", () => {
    const geom = computeArena(SEATS, [], "center");
    expect(geom.center).toBe(true);
    expect(geom.rowLabels).toHaveLength(4); // both ends of entry aisle per row
    expect(geom.sectionLabels.every((l) => l.anchor === "middle")).toBe(true);
    expect(geom.a1 - geom.a0).toBeGreaterThan(170);
    expect(geom.a1 - geom.a0).toBeLessThan(360);
  });

  it("generates SVG ring sector and full-circle even-odd paths", () => {
    const fullWithHole = ringPath(100, 100, 40, 80, 0, 360);
    expect(fullWithHole).toContain("A 80 80");
    expect(fullWithHole).toContain("A 40 40");

    const fullDisc = ringPath(100, 100, 0, 80, 0, 360);
    expect(fullDisc.trim().endsWith("Z")).toBe(true);

    const smallArc = ringPath(100, 100, 40, 80, 10, 100);
    expect(smallArc).toContain("0 0 1");
    expect(smallArc).toContain("0 0 0");

    const largeArc = ringPath(100, 100, 40, 80, 0, 210);
    expect(largeArc).toContain("0 1 1");
    expect(largeArc).toContain("0 1 0");
  });
});
