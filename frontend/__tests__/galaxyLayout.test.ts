import { describe, expect, it } from "vitest";
import type { RecommendedEvent } from "@/lib/api";
import {
  MAX_PICKS,
  PICK_RADIUS_MAX,
  PICK_RADIUS_MIN,
  TRENDING_RADIUS,
  galaxyLayout,
  laneOf,
  matchStrength,
  ringLayout,
} from "@/lib/galaxyLayout";

const ev = (id: string, extra: Partial<RecommendedEvent> = {}): RecommendedEvent => ({
  event_id: id,
  title: `Event ${id}`,
  event_type: "movie",
  genre: "Thriller",
  language: "Hindi",
  poster_url: null,
  next_show_time: null,
  city: "Ahmedabad",
  price_from: 200,
  avg_rating: null,
  review_count: 0,
  link: `/events/${id}`,
  ...extra,
});

const dist = (p: [number, number, number]) => Math.hypot(...p);

describe("matchStrength", () => {
  it("uses the backend score when every pick has one", () => {
    const picks = [ev("a", { score: 9 }), ev("b", { score: 6 }), ev("c", { score: 3 })];
    expect(picks.map((_, i) => matchStrength(picks, i))).toEqual([1, 0.5, 0]);
  });
  it("falls back to the rank when scores are missing", () => {
    const picks = [ev("a"), ev("b", { score: 2 }), ev("c")];
    expect(picks.map((_, i) => matchStrength(picks, i))).toEqual([1, 0.5, 0]);
  });
  it("gives a single pick full strength", () => {
    expect(matchStrength([ev("a")], 0)).toBe(1);
  });
});

describe("galaxyLayout", () => {
  it("puts the best match closest to the core and the worst furthest", () => {
    const nodes = galaxyLayout([ev("a", { score: 9 }), ev("b", { score: 5 }), ev("c", { score: 1 })], []);
    const [a, b, c] = nodes;
    expect(a.radius).toBeCloseTo(PICK_RADIUS_MIN);
    expect(c.radius).toBeCloseTo(PICK_RADIUS_MAX);
    expect(a.radius).toBeLessThan(b.radius);
    expect(b.radius).toBeLessThan(c.radius);
    // the 3D position really is at that distance from the core
    nodes.forEach((n) => expect(dist(n.position)).toBeCloseTo(n.radius, 2));
  });

  it("gives each genre its own tilted lane", () => {
    const nodes = galaxyLayout(
      [ev("a", { genre: "Comedy" }), ev("b", { genre: "Thriller" }), ev("c", { genre: "Comedy" })],
      []
    );
    expect(nodes[0].lane).toBe("comedy");
    expect(nodes[0].tilt).toBe(nodes[2].tilt);
    expect(nodes[0].tilt).not.toBe(nodes[1].tilt);
  });

  it("puts trending events on the outer ring and drops ones already picked", () => {
    const nodes = galaxyLayout([ev("a")], [ev("a"), ev("t1"), ev("t2")]);
    const trending = nodes.filter((n) => n.kind === "trending");
    expect(trending.map((n) => n.event.event_id)).toEqual(["t1", "t2"]);
    trending.forEach((n) => expect(dist(n.position)).toBeCloseTo(TRENDING_RADIUS, 2));
  });

  it("caps the number of picks", () => {
    const many = Array.from({ length: 20 }, (_, i) => ev(`e${i}`));
    expect(galaxyLayout(many, []).length).toBe(MAX_PICKS);
  });

  it("handles no data", () => {
    expect(galaxyLayout([], [])).toEqual([]);
  });
});

describe("ringLayout", () => {
  it("puts every card on one flat ring, the first one facing the camera", () => {
    const nodes = ringLayout([ev("a"), ev("b")], [ev("t")]);
    expect(nodes.map((n) => n.kind)).toEqual(["pick", "pick", "trending"]);
    nodes.forEach((n) => {
      expect(n.position[1]).toBeCloseTo(0);
      expect(dist(n.position)).toBeCloseTo(n.radius, 2);
    });
    expect(nodes[0].position[2]).toBeCloseTo(nodes[0].radius, 2); // straight in front (+z)
  });
});

describe("laneOf", () => {
  it("uses the genre, else the event type", () => {
    expect(laneOf(ev("a", { genre: "Stand-up" }))).toBe("stand-up");
    expect(laneOf(ev("a", { genre: null, event_type: "Concert" }))).toBe("concert");
  });
});
