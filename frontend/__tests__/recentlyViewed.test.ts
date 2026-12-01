import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  addRecentlyViewed,
  clearRecentlyViewed,
  getRecentlyViewed,
  RECENTLY_VIEWED_KEY,
  RECENTLY_VIEWED_MAX,
} from "@/lib/recentlyViewed";

describe("recentlyViewed localStorage helpers", () => {
  const store = new Map<string, string>();

  beforeEach(() => {
    store.clear();
    vi.stubGlobal("window", {
      localStorage: {
        getItem: (k: string) => store.get(k) ?? null,
        setItem: (k: string, v: string) => {
          store.set(k, v);
        },
        removeItem: (k: string) => {
          store.delete(k);
        },
      },
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("adds items newest-first, deduplicates, and caps at RECENTLY_VIEWED_MAX", () => {
    expect(RECENTLY_VIEWED_MAX).toBe(10);
    expect(getRecentlyViewed()).toEqual([]);

    // Invalid entries ignored
    addRecentlyViewed({ title: "", event_id: "e0" });
    addRecentlyViewed({ title: "No ID" });
    expect(getRecentlyViewed()).toEqual([]);

    for (let i = 1; i <= 12; i++) {
      addRecentlyViewed({ title: `Show ${i}`, event_id: `e${i}` });
    }
    const items = getRecentlyViewed();
    expect(items).toHaveLength(10);
    expect(items[0].event_id).toBe("e12");
    expect(items[9].event_id).toBe("e3");

    // Re-viewing moves existing item to the front without duplicating
    addRecentlyViewed({ title: "Show 5", event_id: "e5" });
    const reordered = getRecentlyViewed();
    expect(reordered).toHaveLength(10);
    expect(reordered[0].event_id).toBe("e5");
  });

  it("handles corrupted storage safely and clears stored history", () => {
    store.set(RECENTLY_VIEWED_KEY, "{not-json");
    expect(getRecentlyViewed()).toEqual([]);

    store.set(RECENTLY_VIEWED_KEY, JSON.stringify({ not: "array" }));
    expect(getRecentlyViewed()).toEqual([]);

    addRecentlyViewed({ title: "Play", show_id: "s1" });
    expect(getRecentlyViewed()).toHaveLength(1);
    clearRecentlyViewed();
    expect(getRecentlyViewed()).toEqual([]);
  });
});
