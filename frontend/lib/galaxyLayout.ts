// Positions for the "Taste Galaxy" on /for-you.
// Pure functions, no three.js here, so they can be unit tested.
//
// Galaxy (desktop):
//   - personal picks orbit the core; a better match sits closer to it
//   - each genre gets its own tilted orbit lane
//   - trending events sit on one outer ring
// Ring (phones): every card on one horizontal circle you can swipe round.

import type { RecommendedEvent } from "@/lib/api";

export type GalaxyKind = "pick" | "trending";

export interface GalaxyNode {
  event: RecommendedEvent;
  kind: GalaxyKind;
  rank: number; // 0 = best pick (or most booked trending event)
  lane: string; // genre (or event type) for picks, "trending" for trending
  radius: number; // distance from the core
  angle: number; // radians around the lane
  tilt: number; // radians, tilt of the lane around the x axis
  position: [number, number, number];
}

export const PICK_RADIUS_MIN = 3.2;
export const PICK_RADIUS_MAX = 7.2;
export const TRENDING_RADIUS = 9.6;
export const RING_RADIUS = 5.2;
export const MAX_PICKS = 12;
export const MAX_TRENDING = 10;

/** Genre if known, otherwise the event type, in lower case. */
export function laneOf(e: RecommendedEvent): string {
  return (e.genre || e.event_type || "other").toLowerCase();
}

/** Score in 0..1: the backend score when present, otherwise from the rank. */
export function matchStrength(events: RecommendedEvent[], i: number): number {
  const scores = events.map((e) => e.score).filter((s): s is number => typeof s === "number");
  const s = events[i]?.score;
  if (scores.length === events.length && scores.length > 0 && typeof s === "number") {
    const hi = Math.max(...scores);
    const lo = Math.min(...scores);
    return hi === lo ? 1 : (s - lo) / (hi - lo);
  }
  return events.length <= 1 ? 1 : 1 - i / (events.length - 1);
}

function place(radius: number, angle: number, tilt: number): [number, number, number] {
  // circle in the x-z plane, then tilted round the x axis
  const x = radius * Math.cos(angle);
  const z0 = radius * Math.sin(angle);
  return [x, z0 * Math.sin(tilt), z0 * Math.cos(tilt)];
}

function round3(p: [number, number, number]): [number, number, number] {
  return p.map((v) => Math.round(v * 1000) / 1000) as [number, number, number];
}

/** Desktop layout: picks on genre lanes around the core, trending on an outer ring. */
export function galaxyLayout(recommended: RecommendedEvent[], trending: RecommendedEvent[]): GalaxyNode[] {
  const picks = recommended.slice(0, MAX_PICKS);
  const pickIds = new Set(picks.map((e) => e.event_id));
  const trend = trending.filter((e) => !pickIds.has(e.event_id)).slice(0, MAX_TRENDING);

  const lanes = Array.from(new Set(picks.map(laneOf)));
  const laneTilt = (lane: string) => {
    const i = lanes.indexOf(lane);
    if (lanes.length === 1) return 0.35;
    return -0.55 + (1.1 * i) / (lanes.length - 1); // spread lanes between -0.55 and +0.55 rad
  };
  const laneCount: Record<string, number> = {};
  const laneSeen: Record<string, number> = {};
  picks.forEach((e) => (laneCount[laneOf(e)] = (laneCount[laneOf(e)] ?? 0) + 1));

  const nodes: GalaxyNode[] = picks.map((event, rank) => {
    const lane = laneOf(event);
    const k = (laneSeen[lane] = (laneSeen[lane] ?? -1) + 1);
    const strength = matchStrength(picks, rank);
    const radius = PICK_RADIUS_MAX - strength * (PICK_RADIUS_MAX - PICK_RADIUS_MIN);
    const offset = (lanes.indexOf(lane) * Math.PI) / Math.max(lanes.length, 1);
    const angle = offset + (2 * Math.PI * k) / laneCount[lane];
    const tilt = laneTilt(lane);
    return { event, kind: "pick", rank, lane, radius, angle, tilt, position: round3(place(radius, angle, tilt)) };
  });

  trend.forEach((event, rank) => {
    const angle = (2 * Math.PI * rank) / Math.max(trend.length, 1) + Math.PI / 7;
    nodes.push({
      event, kind: "trending", rank, lane: "trending", radius: TRENDING_RADIUS, angle, tilt: 0.12,
      position: round3(place(TRENDING_RADIUS, angle, 0.12)),
    });
  });
  return nodes;
}

/** Phone layout: one horizontal ring, picks first then trending, evenly spaced. */
export function ringLayout(recommended: RecommendedEvent[], trending: RecommendedEvent[]): GalaxyNode[] {
  const picks = recommended.slice(0, MAX_PICKS);
  const pickIds = new Set(picks.map((e) => e.event_id));
  const trend = trending.filter((e) => !pickIds.has(e.event_id)).slice(0, MAX_TRENDING);
  const all: { event: RecommendedEvent; kind: GalaxyKind; rank: number }[] = [
    ...picks.map((event, rank) => ({ event, kind: "pick" as const, rank })),
    ...trend.map((event, rank) => ({ event, kind: "trending" as const, rank })),
  ];
  const n = Math.max(all.length, 1);
  // keep cards from overlapping: grow the ring when there are many cards
  const radius = Math.max(RING_RADIUS, (n * 1.9) / (2 * Math.PI));
  return all.map(({ event, kind, rank }, i) => {
    const angle = Math.PI / 2 + (2 * Math.PI * i) / n; // first card faces the camera
    return {
      event, kind, rank, lane: kind === "pick" ? laneOf(event) : "trending", radius, angle, tilt: 0,
      position: round3(place(radius, angle, 0)),
    };
  });
}
