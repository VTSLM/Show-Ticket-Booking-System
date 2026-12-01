import { beforeEach, describe, expect, it, vi } from "vitest";

const {
  getMock,
  postMock,
  patchMock,
  deleteMock,
  downloadFileMock,
  getIdTokenMock,
  authMock,
} = vi.hoisted(() => {
  const getIdTokenMock = vi.fn();
  return {
    getMock: vi.fn(),
    postMock: vi.fn(),
    patchMock: vi.fn(),
    deleteMock: vi.fn(),
    downloadFileMock: vi.fn(),
    getIdTokenMock,
    authMock: {
      currentUser: { getIdToken: getIdTokenMock } as { getIdToken: () => Promise<string> } | null,
    },
  };
});
const fetchMock = vi.fn();

vi.mock("@/lib/api", () => ({
  api: {
    get: (...args: unknown[]) => getMock(...args),
    post: (...args: unknown[]) => postMock(...args),
    patch: (...args: unknown[]) => patchMock(...args),
    delete: (...args: unknown[]) => deleteMock(...args),
  },
  downloadFile: (...args: unknown[]) => downloadFileMock(...args),
}));

vi.mock("@/lib/firebase", () => ({
  auth: authMock,
}));

import { analyticsApi } from "@/lib/analyticsApi";
import { cancellationsApi } from "@/lib/cancellationsApi";
import { notificationsApi } from "@/lib/notificationsApi";
import { BIO_MAX, PHOTO_MAX_BYTES, PHOTO_TYPES, profileApi } from "@/lib/profileApi";
import { reviewsApi } from "@/lib/reviewsApi";
import { supportAdminApi } from "@/lib/supportAdminApi";
import { BOOKING_REQUIRED, CATEGORY_LABELS, formatDateTime, STATUS_LABELS, supportApi } from "@/lib/supportApi";
import { TRANSFER_STATUS_STYLES, transfersApi } from "@/lib/transfersApi";

describe("typed frontend API client modules", () => {
  beforeEach(() => {
    getMock.mockReset().mockResolvedValue({});
    postMock.mockReset().mockResolvedValue({});
    patchMock.mockReset().mockResolvedValue({});
    deleteMock.mockReset().mockResolvedValue({});
    downloadFileMock.mockReset().mockResolvedValue(new Blob());
    getIdTokenMock.mockReset().mockResolvedValue("tok-xyz");
    authMock.currentUser = { getIdToken: getIdTokenMock };
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });

  it("covers analyticsApi query building", async () => {
    await analyticsApi.get({ start: "2026-11-01", end: "2026-11-30", event_id: "e1" });
    expect(getMock).toHaveBeenCalledWith(
      "/api/manager/insights?start=2026-11-01&end=2026-11-30&event_id=e1"
    );

    await analyticsApi.transfers({ days: 7 });
    expect(getMock).toHaveBeenCalledWith("/api/manager/insights/transfers?days=7");

    await analyticsApi.event("ev-9", { days: 30 });
    expect(getMock).toHaveBeenCalledWith("/api/manager/insights/event/ev-9?days=30");
  });

  it("covers cancellationsApi and notificationsApi endpoints", async () => {
    await cancellationsApi.checkEligibility("b1");
    expect(getMock).toHaveBeenCalledWith("/api/bookings/b1/cancel-eligibility");
    await cancellationsApi.cancel("b1", { reason: "Plans", comments: "note" });
    expect(postMock).toHaveBeenCalledWith("/api/bookings/b1/cancel", {
      reason: "Plans",
      comments: "note",
    });
    await cancellationsApi.getRefundStatus("b1");
    expect(getMock).toHaveBeenCalledWith("/api/bookings/b1/refund-status");
    await cancellationsApi.listAdminCancellations({ search: "A", refund_status: "PENDING" });
    expect(getMock).toHaveBeenCalledWith(
      "/api/bookings/admin/cancellations?search=A&refund_status=PENDING"
    );

    await notificationsApi.list(10);
    expect(getMock).toHaveBeenCalledWith("/api/notifications?limit=10");
    await notificationsApi.markAsRead("n1");
    expect(patchMock).toHaveBeenCalledWith("/api/notifications/n1/read", {});
    await notificationsApi.markAllAsRead();
    expect(patchMock).toHaveBeenCalledWith("/api/notifications/read-all", {});
  });

  it("covers profileApi JSON routes and multipart upload", async () => {
    expect(PHOTO_MAX_BYTES).toBe(2 * 1024 * 1024);
    expect(PHOTO_TYPES).toContain("image/jpeg");
    expect(BIO_MAX).toBe(300);

    await profileApi.get();
    await profileApi.update({ name: "Rishi" });
    await profileApi.removePhoto();
    expect(getMock).toHaveBeenCalledWith("/api/profile");
    expect(patchMock).toHaveBeenCalledWith("/api/profile", { name: "Rishi" });
    expect(deleteMock).toHaveBeenCalledWith("/api/profile/photo");

    const file = new File(["img"], "avatar.jpg", { type: "image/jpeg" });
    fetchMock.mockResolvedValueOnce({ ok: true, json: async () => ({ id: "u1" }) });
    const prof = await profileApi.uploadPhoto(file);
    expect(prof.id).toBe("u1");

    authMock.currentUser = null;
    await expect(profileApi.uploadPhoto(file)).rejects.toThrow("Not authenticated");
  });

  it("covers supportApi, supportAdminApi, and transfersApi", async () => {
    expect(CATEGORY_LABELS.payment).toBe("Payment issue");
    expect(STATUS_LABELS.resolved).toBe("Resolved");
    expect(BOOKING_REQUIRED).toEqual(["booking", "refund"]);
    expect(typeof formatDateTime("2026-12-01T10:00:00Z")).toBe("string");

    await supportApi.create({ category: "payment", subject: "Help", message: "Msg" });
    await supportApi.list("open");
    await supportApi.get("r1");
    await supportApi.reply("r1", "Hi");
    await supportApi.reopen("r1", "Again");
    expect(getMock).toHaveBeenCalledWith("/api/support/requests?status=open");

    await supportAdminApi.list({ status: "in_progress", category: "refund", search: "raj" });
    expect(getMock).toHaveBeenCalledWith(
      "/api/admin/support/requests?status=in_progress&category=refund&search=raj"
    );
    await supportAdminApi.reply("r1", { message: "Fixed", status: "resolved" });
    await supportAdminApi.setStatus("r1", "closed");

    expect(TRANSFER_STATUS_STYLES.accepted.label).toBe("Accepted");
    await transfersApi.overview();
    await transfersApi.forward("t1", { seat_ids: ["s1"], recipient: "a@b.com" });
    await transfersApi.forBooking("b1");
    await transfersApi.send({ booking_id: "b1", seat_ids: ["s1"], zones: [], recipient: "a@b.com" });
    await transfersApi.received();
    await transfersApi.demoCheckout("t1");
    await transfersApi.checkDemoCheckout("t1");
    await transfersApi.accept("t1");
    await transfersApi.decline("t1");
    await transfersApi.cancel("t1");
    await transfersApi.pdf("t1");
    expect(downloadFileMock).toHaveBeenCalledWith("/api/transfers/t1/pdf");
  });

  it("covers reviewsApi fetch wrapper and query options", async () => {
    fetchMock.mockResolvedValue({ ok: true, json: async () => ({ items: [] }) });

    await reviewsApi.aiSummary("ev1");
    expect(fetchMock.mock.calls[0][0]).toContain("/api/reviews/events/ev1/ai-summary");

    await reviewsApi.forEvent("ev1", { audience: "critics", sortBy: "highest", token: "tok" });
    expect(fetchMock.mock.calls[1][0]).toContain("critic_only=true&sort_by=highest");
    expect(fetchMock.mock.calls[1][1].headers.Authorization).toBe("Bearer tok");

    await reviewsApi.forEvent("ev1", { audience: "audience" });
    expect(fetchMock.mock.calls[2][0]).toContain("audience_only=true&sort_by=newest");

    await reviewsApi.comment("tok", "r1", "Nice", "p1");
    await reviewsApi.report("tok", "r1", "spam", "  promo link  ");
    await reviewsApi.reports("tok", "all");
    await reviewsApi.resolveReports("tok", "r1", "reviewed");
    await reviewsApi.toggleUpvote("tok", "r1");
    await reviewsApi.remove("tok", "r1");

    fetchMock.mockResolvedValueOnce({
      ok: false,
      status: 400,
      json: async () => ({ detail: "Already reviewed" }),
    });
    await expect(
      reviewsApi.submit("tok", { event_id: "e1", rating: 5, headline: "Great", content: "Loved it" })
    ).rejects.toThrow("Already reviewed");
  });
});
