import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { getIdTokenMock, authMock } = vi.hoisted(() => {
  const getIdTokenMock = vi.fn();
  return {
    getIdTokenMock,
    authMock: {
      currentUser: { getIdToken: getIdTokenMock } as { getIdToken: () => Promise<string> } | null,
    },
  };
});

vi.mock("@/lib/firebase", () => ({
  auth: authMock,
}));

import {
  api,
  ApiError,
  authApi,
  browseApi,
  downloadFile,
  getActiveSessionId,
  onSessionExpired,
  setActiveSessionId,
} from "@/lib/api";

describe("core API client and wrappers", () => {
  const storage = new Map<string, string>();
  const fetchMock = vi.fn();

  beforeEach(() => {
    storage.clear();
    getIdTokenMock.mockReset();
    getIdTokenMock.mockResolvedValue("tok-123");
    authMock.currentUser = { getIdToken: getIdTokenMock };
    fetchMock.mockReset();

    vi.stubGlobal("window", {});
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => storage.get(k) ?? null,
      setItem: (k: string, v: string) => {
        storage.set(k, v);
      },
      removeItem: (k: string) => {
        storage.delete(k);
      },
    });
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("manages active session id in localStorage", () => {
    expect(getActiveSessionId()).toBeNull();
    setActiveSessionId("sess-42");
    expect(getActiveSessionId()).toBe("sess-42");
    setActiveSessionId(null);
    expect(getActiveSessionId()).toBeNull();
  });

  it("injects Authorization + X-Session-ID headers and parses JSON/204 responses", async () => {
    setActiveSessionId("sess-99");
    fetchMock.mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => ({ id: "u1" }),
    });

    const me = await authApi.me();
    expect(me).toEqual({ id: "u1" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toContain("/auth/me");
    expect(init.headers.Authorization).toBe("Bearer tok-123");
    expect(init.headers["X-Session-ID"]).toBe("sess-99");

    fetchMock.mockResolvedValueOnce({ ok: true, status: 204 });
    const delRes = await api.delete("/api/wishlist/1");
    expect(delRes).toBeUndefined();
  });

  it("handles unauthenticated calls, 401 session expiry callback, and network/JSON errors", async () => {
    authMock.currentUser = null;
    await expect(api.get("/api/private")).rejects.toThrow("Not authenticated");

    // Optional auth skips missing token
    fetchMock.mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => [],
    });
    await browseApi.shows({ city: "Ahmedabad" });
    expect(fetchMock.mock.calls[0][0]).toContain("/api/browse/shows?city=Ahmedabad");
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBeUndefined();

    // Session expiry handler triggered on 401 session revoked detail
    authMock.currentUser = { getIdToken: getIdTokenMock };
    const expiredSpy = vi.fn();
    onSessionExpired(expiredSpy);
    fetchMock.mockResolvedValueOnce({
      ok: false,
      status: 401,
      json: async () => ({ detail: "Session expired due to inactivity" }),
    });
    await expect(api.post("/api/test", { a: 1 })).rejects.toBeInstanceOf(ApiError);
    expect(expiredSpy).toHaveBeenCalledTimes(1);

    // Network failure friendly message
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await expect(api.get("/api/test", false)).rejects.toThrow("Unable to connect");

    // Non-JSON 200 body throws unexpected response error
    fetchMock.mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => {
        throw new SyntaxError("bad json");
      },
    });
    await expect(api.get("/api/test", false)).rejects.toThrow("unexpected response");
  });

  it("downloads file blobs with auth header and rejects failed responses", async () => {
    const fakeBlob = new Blob(["%PDF"]);
    fetchMock.mockResolvedValueOnce({ ok: true, blob: async () => fakeBlob });
    const blob = await downloadFile("/api/tickets/1/pdf");
    expect(blob).toBe(fakeBlob);

    fetchMock.mockResolvedValueOnce({
      ok: false,
      status: 403,
      json: async () => ({ detail: "Forbidden" }),
    });
    await expect(downloadFile("/api/tickets/1/pdf")).rejects.toThrow("permission");
  });
});
