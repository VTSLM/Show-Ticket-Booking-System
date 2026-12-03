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
  adminApi,
  adminUsersApi,
  api,
  ApiError,
  authApi,
  bookingsApi,
  browseApi,
  chatApi,
  downloadFile,
  getActiveSessionId,
  managerApi,
  onSessionExpired,
  organizerAdminApi,
  organizerVerificationApi,
  paymentsApi,
  recommendationsApi,
  seatsApi,
  setActiveSessionId,
  ticketsApi,
  venueDocumentsApi,
  venueVerificationApi,
  wishlistApi,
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

  it("covers all exported API namespaces, uploads, downloads, and SSE chat streaming", async () => {
    fetchMock.mockImplementation(async () => ({
      ok: true,
      status: 200,
      json: async () => ({ ok: true }),
    }));

    const calls = () =>
      fetchMock.mock.calls.map(([url, init]) => [
        url,
        init?.method ?? "GET",
        init?.body ? JSON.parse(String(init.body)) : undefined,
        Boolean((init?.headers as Record<string, string>)?.Authorization),
      ]);

    const expected: [string, string, unknown, boolean][] = [];
    const rec = (path: string, method: string, body: unknown, auth = true) =>
      expected.push([`http://localhost:8000${path}`, method, body, auth]);

    // authApi & browseApi remaining endpoints
    await authApi.register({ email: "a@b.com" });
    rec("/auth/register", "POST", { email: "a@b.com" }, false);
    await authApi.verifyToken("tok", "sid-1");
    rec("/auth/verify-token", "POST", { id_token: "tok", session_id: "sid-1" }, false);
    await authApi.heartbeat("sid-1");
    rec("/auth/session/heartbeat", "POST", { session_id: "sid-1" }, true);
    await authApi.logoutSession("sid-1");
    rec("/auth/session/logout", "POST", { session_id: "sid-1" }, false);
    await authApi.getSessionPolicy();
    rec("/auth/session/policy", "GET", undefined, false);
    await browseApi.showDetail("s1");
    rec("/api/browse/shows/s1", "GET", undefined, false);
    await browseApi.eventDetail("e1");
    rec("/api/browse/events/e1", "GET", undefined, false);
    await browseApi.cities();
    rec("/api/browse/cities", "GET", undefined, false);
    await browseApi.indiaCities();
    rec("/api/browse/india-cities", "GET", undefined, false);

    // recommendationsApi & wishlistApi
    await recommendationsApi.get();
    rec("/api/recommendations", "GET", undefined, true);
    await recommendationsApi.get({ lat: 19.07, lng: 72.87 });
    rec("/api/recommendations?lat=19.07&lng=72.87", "GET", undefined, true);
    await recommendationsApi.recordView("e1");
    rec("/api/recommendations/views/e1", "POST", undefined, true);
    await recommendationsApi.preferences();
    rec("/api/recommendations/preferences", "GET", undefined, true);
    await recommendationsApi.savePreferences({ genres: ["Sci-Fi"], artists: [], cities: ["Mumbai"] });
    rec("/api/recommendations/preferences", "PUT", { genres: ["Sci-Fi"], artists: [], cities: ["Mumbai"] }, true);
    await recommendationsApi.preferenceOptions();
    rec("/api/recommendations/preference-options", "GET", undefined, false);
    await wishlistApi.list();
    rec("/api/wishlist", "GET", undefined, true);
    await wishlistApi.ids();
    rec("/api/wishlist/ids", "GET", undefined, true);
    await wishlistApi.add("e1");
    rec("/api/wishlist/e1", "POST", undefined, true);
    await wishlistApi.remove("e1");
    rec("/api/wishlist/e1", "DELETE", undefined, true);

    // seatsApi, bookingsApi, paymentsApi, ticketsApi
    await seatsApi.map("s1");
    rec("/api/seats/s1/map", "GET", undefined, true);
    await seatsApi.terms("s1");
    rec("/api/seats/s1/terms", "GET", undefined, false);
    await seatsApi.lock("s1", ["st1"]);
    rec("/api/seats/s1/lock", "POST", { seat_ids: ["st1"] }, true);
    await seatsApi.release("s1", ["st1"]);
    rec("/api/seats/s1/release", "POST", { seat_ids: ["st1"] }, true);
    await seatsApi.lockZone("s1", "z1", 2);
    rec("/api/seats/s1/lock-zone", "POST", { zone_id: "z1", quantity: 2 }, true);
    await seatsApi.releaseZone("s1", "z1", 2);
    rec("/api/seats/s1/release-zone", "POST", { zone_id: "z1", quantity: 2 }, true);

    await bookingsApi.joinWaitlist("s1");
    rec("/api/bookings/waitlist/s1", "POST", undefined, true);
    await bookingsApi.myWaitlist();
    rec("/api/bookings/waitlist", "GET", undefined, true);
    await bookingsApi.leaveWaitlist("s1");
    rec("/api/bookings/waitlist/s1", "DELETE", undefined, true);
    await bookingsApi.create("s1", ["st1"]);
    rec("/api/bookings", "POST", { show_id: "s1", seat_ids: ["st1"] }, true);
    await bookingsApi.create("s2");
    rec("/api/bookings", "POST", { show_id: "s2", seat_ids: [] }, true);
    await bookingsApi.create({ show_id: "s1", seat_ids: ["st2"], coupon_code: "SAVE10" });
    rec("/api/bookings", "POST", { show_id: "s1", seat_ids: ["st2"], coupon_code: "SAVE10" }, true);
    await bookingsApi.acceptTerms("b1", { terms_hash: "h1", terms_text: "agree" });
    rec("/api/bookings/b1/accept-terms", "POST", { terms_hash: "h1", terms_text: "agree" }, true);
    await bookingsApi.get("b1");
    rec("/api/bookings/b1", "GET", undefined, true);
    await bookingsApi.list();
    rec("/api/bookings", "GET", undefined, true);

    await paymentsApi.createOrder("b1");
    rec("/api/payments/orders", "POST", { booking_id: "b1" }, true);
    await paymentsApi.verify("b1", { razorpay_payment_id: "p1" });
    rec("/api/payments/orders/b1/verify", "POST", { razorpay_payment_id: "p1" }, true);

    await ticketsApi.confirm("b1");
    rec("/api/tickets/bookings/b1/confirm", "POST", undefined, true);
    expect(ticketsApi.pdfUrl("b1")).toBe("http://localhost:8000/api/tickets/bookings/b1/pdf");
    await ticketsApi.verify("b1");
    rec("/api/tickets/bookings/b1/verify", "GET", undefined, false);
    await ticketsApi.scan({ qr_data: "qr-1" });
    rec("/api/tickets/scan", "POST", { qr_data: "qr-1" }, true);

    // managerApi
    await managerApi.venues();
    rec("/api/manager/venues", "GET", undefined, true);
    await managerApi.createVenue({ name: "V" });
    rec("/api/manager/venues", "POST", { name: "V" }, true);
    await managerApi.screens("v1");
    rec("/api/manager/venues/v1/screens", "GET", undefined, true);
    await managerApi.createScreen("v1", { name: "S1" });
    rec("/api/manager/venues/v1/screens", "POST", { name: "S1" }, true);
    await managerApi.events();
    rec("/api/manager/events", "GET", undefined, true);
    await managerApi.createEvent({ title: "E" });
    rec("/api/manager/events", "POST", { title: "E" }, true);
    await managerApi.updateEvent("e1", { title: "E2" });
    rec("/api/manager/events/e1", "PATCH", { title: "E2" }, true);
    await managerApi.shows();
    rec("/api/manager/shows", "GET", undefined, true);
    await managerApi.createShow({ event_id: "e1" });
    rec("/api/manager/shows", "POST", { event_id: "e1" }, true);
    await managerApi.deleteShow("s1");
    rec("/api/manager/shows/s1", "DELETE", undefined, true);
    await managerApi.setDynamicPricing("s1", true);
    rec("/api/manager/shows/s1", "PATCH", { dynamic_pricing: true }, true);
    await managerApi.coupons();
    rec("/api/manager/coupons", "GET", undefined, true);
    await managerApi.createCoupon({ code: "OFF20", percent_off: 20 });
    rec("/api/manager/coupons", "POST", { code: "OFF20", percent_off: 20 }, true);
    await managerApi.setCouponActive("A/B", false);
    rec("/api/manager/coupons/A%2FB", "PATCH", { is_active: false }, true);
    await managerApi.updateSeatTier("sc1", { row_label: "A", seat_type: "vip" });
    rec("/api/manager/screens/sc1/seats/tier", "PUT", { row_label: "A", seat_type: "vip" }, true);
    await managerApi.getShowZones("s1");
    rec("/api/manager/shows/s1/zones", "GET", undefined, true);
    await managerApi.addShowZone("s1", { name: "Pit" });
    rec("/api/manager/shows/s1/zones", "POST", { name: "Pit" }, true);
    await managerApi.deleteShowZone("s1", "z1");
    rec("/api/manager/shows/s1/zones/z1", "DELETE", undefined, true);

    // adminApi & adminUsersApi
    await adminApi.pending();
    rec("/admin/pending", "GET", undefined, true);
    await adminApi.approve("u1", "approve");
    rec("/admin/pending/u1", "POST", { action: "approve" }, true);
    await adminUsersApi.list({});
    rec("/api/admin/users", "GET", undefined, true);
    await adminUsersApi.list({ q: "rishi", role: "manager", status: "active", page: 2, page_size: 25 });
    rec("/api/admin/users?q=rishi&role=manager&status=active&page=2&page_size=25", "GET", undefined, true);
    await adminUsersApi.get("u1");
    rec("/api/admin/users/u1", "GET", undefined, true);
    await adminUsersApi.changeRole("u1", "manager", "add", "promo");
    rec("/api/admin/users/u1/roles", "PATCH", { role: "manager", action: "add", reason: "promo" }, true);
    await adminUsersApi.changeStatus("u1", "blocked", "spam");
    rec("/api/admin/users/u1/status", "PATCH", { status: "blocked", reason: "spam" }, true);

    // organizerVerificationApi & organizerAdminApi & venueVerificationApi & venueDocumentsApi
    await organizerVerificationApi.checklist("COMPANY");
    rec("/api/verification/organizer/checklist?business_type=COMPANY", "GET", undefined, true);
    await organizerVerificationApi.myApplications();
    rec("/api/verification/organizer/applications/me", "GET", undefined, true);
    await organizerVerificationApi.saveDraft({ legal_name: "Org" });
    rec("/api/verification/organizer/applications", "POST", { legal_name: "Org" }, true);
    await organizerVerificationApi.submit("app1");
    rec("/api/verification/organizer/applications/app1/submit", "POST", undefined, true);
    await organizerVerificationApi.getViewUrl("doc1");
    rec("/api/verification/documents/doc1/view", "GET", undefined, true);
    await organizerVerificationApi.listDocuments("c1");
    rec("/api/verification/cases/c1/documents", "GET", undefined, true);
    await organizerVerificationApi.getMyPayoutEligibility();
    rec("/api/verification/organizer/payout-eligibility", "GET", undefined, true);

    await organizerAdminApi.getReviewQueue();
    rec("/api/admin/organizers/reviews", "GET", undefined, true);
    await organizerAdminApi.getReviewQueue("submitted");
    rec("/api/admin/organizers/reviews?status=submitted", "GET", undefined, true);
    await organizerAdminApi.getWorkspace("c1");
    rec("/api/admin/organizers/c1", "GET", undefined, true);
    await organizerAdminApi.claimCase("c1");
    rec("/api/admin/organizers/c1/claim", "POST", undefined, true);
    await organizerAdminApi.releaseCase("c1");
    rec("/api/admin/organizers/c1/release", "POST", undefined, true);
    await organizerAdminApi.reviewDocument("d1", "approved", "looks good");
    rec("/api/admin/organizers/documents/d1/review", "POST", { review_status: "approved", reviewer_comment: "looks good" }, true);
    await organizerAdminApi.makeDecision("c1", "approved", "ok", "none");
    rec("/api/admin/organizers/c1/decision", "POST", { decision: "approved", comments: "ok", rejection_reason: "none" }, true);
    await organizerAdminApi.listOrganizers();
    rec("/api/admin/organizers", "GET", undefined, true);
    await organizerAdminApi.listOrganizers({ q: "org", status: "active", tier: "A", limit: 10, offset: 5 });
    rec("/api/admin/organizers?q=org&status=active&tier=A&limit=10&offset=5", "GET", undefined, true);
    await organizerAdminApi.suspendOrganizer("o1", "fraud");
    rec("/api/admin/organizers/o1/suspend", "POST", { reason: "fraud" }, true);
    await organizerAdminApi.reactivateOrganizer("o1", "cleared");
    rec("/api/admin/organizers/o1/reactivate", "POST", { reason: "cleared" }, true);
    await organizerAdminApi.getPayoutEligibility("o1");
    rec("/api/admin/organizers/o1/payout-eligibility", "GET", undefined, true);

    await venueVerificationApi.mine();
    rec("/api/venue-verification/mine", "GET", undefined, true);
    await venueVerificationApi.create({ name: "V", city: "Mumbai" });
    rec("/api/venue-verification", "POST", { name: "V", city: "Mumbai" }, true);
    await venueVerificationApi.update("vc1", { name: "V2", city: "Pune" });
    rec("/api/venue-verification/vc1", "PUT", { name: "V2", city: "Pune" }, true);
    await venueVerificationApi.submit("vc1");
    rec("/api/venue-verification/vc1/submit", "POST", undefined, true);
    await venueVerificationApi.queue();
    rec("/api/venue-verification/admin/queue", "GET", undefined, true);
    await venueVerificationApi.claim("vc1");
    rec("/api/venue-verification/admin/vc1/claim", "POST", undefined, true);
    await venueVerificationApi.details("vc1");
    rec("/api/venue-verification/admin/vc1", "GET", undefined, true);
    await venueVerificationApi.decide("vc1", { expected_version: 2, decision: "approve", reason: "ok" });
    rec("/api/venue-verification/admin/vc1/decision", "POST", { expected_version: 2, decision: "approve", reason: "ok" }, true);
    await venueVerificationApi.audit("vc1");
    rec("/api/venue-verification/admin/vc1/audit", "GET", undefined, true);
    await venueDocumentsApi.list("vc1");
    rec("/api/venue-verification/vc1/documents", "GET", undefined, true);

    await chatApi.send("hi", [{ role: "user", content: "yo" }], { event_id: "e1" });
    rec("/api/chat", "POST", { message: "hi", history: [{ role: "user", content: "yo" }], context: { event_id: "e1" } }, true);
    await chatApi.feedback("rep-1", 1);
    rec("/api/chat/feedback", "POST", { reply_id: "rep-1", rating: 1 }, true);

    expect(calls()).toEqual(expected);

    // Also verify optional-auth endpoints work when logged out (auth=optional sends no Authorization header)
    authMock.currentUser = null;
    fetchMock.mockClear();
    await recommendationsApi.get();
    await seatsApi.map("s1");
    await chatApi.feedback("rep-2", -1);
    expect(calls()).toEqual([
      ["http://localhost:8000/api/recommendations", "GET", undefined, false],
      ["http://localhost:8000/api/seats/s1/map", "GET", undefined, false],
      ["http://localhost:8000/api/chat/feedback", "POST", { reply_id: "rep-2", rating: -1 }, false],
    ]);
    authMock.currentUser = { getIdToken: getIdTokenMock };
    fetchMock.mockClear();

    // Multipart uploads (uploadEventImage, uploadDocument, venueDocumentsApi.upload)
    const file = new File(["bytes"], "img.png", { type: "image/png" });
    setActiveSessionId("sess-up");
    const upRes = await managerApi.uploadEventImage("poster", file);
    expect(upRes).toEqual({ ok: true });
    const lastUp = fetchMock.mock.calls.at(-1)!;
    expect(lastUp[0]).toBe("http://localhost:8000/api/manager/event-images");
    expect(lastUp[1].method).toBe("POST");
    expect(lastUp[1].headers).toEqual({ Authorization: "Bearer tok-123", "X-Session-ID": "sess-up" });
    expect((lastUp[1].body as FormData).get("kind")).toBe("poster");

    const fd = new FormData();
    fd.append("file", file);
    await organizerVerificationApi.uploadDocument("c1", fd);
    expect(fetchMock.mock.calls.at(-1)![0]).toBe("http://localhost:8000/api/verification/cases/c1/documents");
    expect(fetchMock.mock.calls.at(-1)![1].method).toBe("POST");
    expect(fetchMock.mock.calls.at(-1)![1].headers).toEqual({ Authorization: "Bearer tok-123" });

    await venueDocumentsApi.upload("vc1", "seating_plan", file);
    expect(fetchMock.mock.calls.at(-1)![0]).toBe("http://localhost:8000/api/venue-verification/vc1/documents");
    expect(fetchMock.mock.calls.at(-1)![1].method).toBe("POST");
    expect((fetchMock.mock.calls.at(-1)![1].body as FormData).get("kind")).toBe("seating_plan");

    // venueDocumentsApi.download creates anchor & revokes objectURL
    const clickSpy = vi.fn();
    const origCreateObjectURL = URL.createObjectURL;
    const origRevokeObjectURL = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn(() => "blob:mock-url");
    URL.revokeObjectURL = vi.fn();
    vi.stubGlobal("document", { createElement: () => ({ href: "", download: "", click: clickSpy }) });
    fetchMock.mockResolvedValueOnce({ ok: true, blob: async () => new Blob(["pdf"]) });
    await venueDocumentsApi.download("vc1", "doc1", "plan.pdf");
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:mock-url");
    URL.createObjectURL = origCreateObjectURL;
    URL.revokeObjectURL = origRevokeObjectURL;

    // Upload auth & error failure branches
    fetchMock.mockResolvedValueOnce({ ok: false, status: 400, json: async () => ({ detail: "Too big" }) });
    await expect(managerApi.uploadEventImage("backdrop", file)).rejects.toThrow("Too big");

    fetchMock.mockResolvedValueOnce({ ok: false, status: 500, json: async () => ({}) });
    await expect(venueDocumentsApi.download("vc1", "doc1", "plan.pdf")).rejects.toThrow("Could not download attachment");

    authMock.currentUser = null;
    await expect(managerApi.uploadEventImage("poster", file)).rejects.toThrow("Not authenticated");
    await expect(venueDocumentsApi.upload("vc1", "venue_photo", file)).rejects.toThrow("Not authenticated");
    await expect(venueDocumentsApi.download("vc1", "doc1", "plan.pdf")).rejects.toThrow("Not authenticated");

    // chatApi.stream SSE parsing across multiple chunks & error status
    authMock.currentUser = { getIdToken: getIdTokenMock };
    const enc = new TextEncoder();
    const chunks = [
      enc.encode('data: {"type":"status","tool":"search","text":"Searching"}\n\n'),
      enc.encode('data: {"type":"delta","text":"Hi"}\n\nignored line\n\n'),
      enc.encode('data: {"type":"done","reply_id":"r1"}\n\n'),
    ];
    let idx = 0;
    fetchMock.mockResolvedValueOnce({
      ok: true,
      body: {
        getReader: () => ({
          read: async () =>
            idx < chunks.length ? { done: false, value: chunks[idx++] } : { done: true, value: undefined },
        }),
      },
    });
    const events: unknown[] = [];
    await chatApi.stream("hello", [], {}, (ev) => events.push(ev));
    expect(events).toEqual([
      { type: "status", tool: "search", text: "Searching" },
      { type: "delta", text: "Hi" },
      { type: "done", reply_id: "r1" },
    ]);

    fetchMock.mockResolvedValueOnce({ ok: false, status: 503, body: null, json: async () => ({ detail: "Busy" }) });
    await expect(chatApi.stream("hello", [], {}, () => {})).rejects.toThrow("temporarily unavailable");
  });
});
