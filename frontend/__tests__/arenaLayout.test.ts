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

  it("verifies exact geometry, coordinates, rotations, blocks, and natural row sorting", () => {
    // Natural row sorting: A, B, 2, 10 -> "2", "A", "B", "10" (Wait: length first! "2","A","B" len=1, "10" len=2)
    const multiSeats = [
      { show_seat_id: "r10", row_label: "10", seat_number: 1, seat_type: "standard", section_name: null },
      { show_seat_id: "r2", row_label: "2", seat_number: 12, seat_type: "standard", section_name: "Upper" },
      { show_seat_id: "ra1", row_label: "A", seat_number: 1, seat_type: "premium", section_name: "Lower" },
      { show_seat_id: "ra2", row_label: "A", seat_number: 2, seat_type: "standard", section_name: "Lower" },
    ];
    const gFront = computeArena(multiSeats, [ZONES[1]], "front");
    expect(gFront.a0).toBe(-15);
    expect(gFront.a1).toBe(195);
    expect(gFront.stageR).toBe(75);
    expect(gFront.stageW).toBe(260); // min(2 * 130, 420)
    expect(gFront.width).toBeCloseTo(gFront.cx * 2, 5);
    expect(gFront.height).toBeGreaterThan(gFront.cy);
    expect(gFront.bands[0].name).toBe("Upper");
    expect(gFront.bands[0].color).toBe("#6366f1");
    expect(gFront.bands[1].name).toBe("Lower");
    // Exact half premium (1 of 2): 1*2 > 2 is false -> non-premium BAND_COLORS[1]
    expect(gFront.bands[1].color).toBe("#14b8a6");
    expect(gFront.bands[2].name).toBe("Stands");
    expect(gFront.bands[2].color).toBe("#0ea5e9");
    expect(gFront.rowLabels.map((r) => r.label)).toEqual(["2", "A", "10"]);
    expect(gFront.rings[0].rIn).toBe(0);
    expect(gFront.rings[0].rOut).toBe(92);
    expect(gFront.rings[0].labelX).toBe(gFront.cx);
    expect(gFront.rings[0].labelY).toBe(gFront.cy + 46);

    const p1 = gFront.seats.get("ra1")!;
    const p2 = gFront.seats.get("r2")!;
    expect(p1.rotate).toBeGreaterThan(p2.rotate); // front runs from a1 towards a0

    const gCenter = computeArena(multiSeats, [ZONES[0], ZONES[1]], "center");
    expect(gCenter.rings[0].rIn).toBe(89);
    expect(gCenter.rings[0].rOut).toBe(181);
    expect(gCenter.rings[1].rIn).toBe(189);
    expect(gCenter.rings[1].rOut).toBe(281);
    expect(gCenter.stageW).toBe(420); // clamped at 420
    expect(gCenter.sectionLabels[0].x).toBe(gCenter.cx);
    expect(gCenter.sectionLabels[0].y).toBeCloseTo(gCenter.cy - (gCenter.bands[0].rIn + gCenter.bands[0].rOut) / 2 + 4, 5);

    const exactCircle = ringPath(50, 60, 0, 20, 0, 359.9);
    expect(exactCircle).toBe("M 30 60 A 20 20 0 1 0 70 60 A 20 20 0 1 0 30 60 Z ");

    // Exact arithmetic checks for seat positioning, rowPitch=46, aisleUnits=1.4, minSeatSpacing=44, PAD=60
    const single = computeArena(
      [
        { show_seat_id: "x1", row_label: "A", seat_number: 1, seat_type: "standard", section_name: "Sec" },
        { show_seat_id: "x2", row_label: "B", seat_number: 2, seat_type: "standard", section_name: "Sec" },
      ],
      [],
      "front"
    );
    // maxSeat=2 -> blocks=2 -> perBlock=1 -> units=3.4 -> step=210/3.4 -> rFirst=max(130+56=186, 44/(210/3.4 * pi/180)) = 186
    // rLast = 186 + 46 = 232, rMax = 232 + 34 = 266
    // above = max(266*sin(15)+34, 110) = 110 -> cy = 60+110+30 = 200; cx = 60+170+266+30 = 526
    expect(single.cx).toBeCloseTo(526, 2);
    expect(single.cy).toBeCloseTo(200, 2);
    expect(single.width).toBeCloseTo(1052, 2);
    expect(single.height).toBeCloseTo(200 + 266 + 60 + 30, 2);
    expect(single.bands[0].rIn).toBeCloseTo(186 - 6, 2);
    expect(single.bands[0].rOut).toBeCloseTo(186 + 46 + 34 + 6, 2);
    const sx1 = single.seats.get("x1")!;
    const sx2 = single.seats.get("x2")!;
    expect(sx1.x).toBeGreaterThan(0);
    expect(sx2.x).toBeGreaterThan(sx1.x);
    expect(Math.abs(sx1.rotate - sx2.rotate)).toBeGreaterThan(50);

    // Center bowl exact entry aisle math
    const bowl = computeArena(
      [{ show_seat_id: "c1", row_label: "A", seat_number: 1, seat_type: "premium", section_name: "Bowl" }],
      [],
      "center"
    );
    // blocks=4, perBlock=1, usedBlocks=1, units=1+6=7, step=360/7, a0=270+3*(360/7), a1=270+360-3*(360/7)
    const bowlStep = 360 / 7;
    expect(bowl.a0).toBeCloseTo(270 + 3 * bowlStep, 3);
    expect(bowl.a1).toBeCloseTo(270 + 360 - 3 * bowlStep, 3);
    expect(bowl.cy).toBeCloseTo(bowl.cx, 2); // symmetric bowl without sideRoom
  });
});
