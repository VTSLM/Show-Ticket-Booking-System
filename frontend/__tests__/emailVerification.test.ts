import { beforeEach, describe, expect, it, vi } from "vitest";

const sendEmailVerificationMock = vi.fn();

vi.mock("firebase/auth", () => ({
  sendEmailVerification: (...args: unknown[]) => sendEmailVerificationMock(...args),
}));

import {
  EMAIL_VERIFICATION_REQUIRED,
  needsEmailVerification,
  sendVerificationEmail,
  verifyEmailPath,
} from "@/lib/emailVerification";

describe("emailVerification helpers", () => {
  beforeEach(() => {
    sendEmailVerificationMock.mockReset();
  });

  it("detects when an email/password user still needs verification", () => {
    expect(EMAIL_VERIFICATION_REQUIRED).toBe(true);
    expect(needsEmailVerification(null)).toBe(false);
    expect(needsEmailVerification({ email: null, emailVerified: false })).toBe(false);
    expect(needsEmailVerification({ email: "a@b.com", emailVerified: true })).toBe(false);
    expect(needsEmailVerification({ email: "a@b.com", emailVerified: false })).toBe(true);
  });

  it("builds verify-email redirect paths", () => {
    expect(verifyEmailPath()).toBe("/auth/verify-email");
    expect(verifyEmailPath("/bookings")).toBe("/auth/verify-email?redirect=%2Fbookings");
    expect(verifyEmailPath("/bookings", true)).toBe(
      "/auth/verify-email?redirect=%2Fbookings&sent=1"
    );
    expect(verifyEmailPath(null, true)).toBe("/auth/verify-email?sent=1");
  });

  it("sends verification email and retries without continue URL on unauthorized-continue-uri", async () => {
    const fakeUser = { email: "u@example.com" } as any;
    sendEmailVerificationMock.mockResolvedValueOnce(undefined);
    await sendVerificationEmail(fakeUser, "/browse");
    expect(sendEmailVerificationMock).toHaveBeenCalledTimes(1);

    sendEmailVerificationMock.mockReset();
    sendEmailVerificationMock
      .mockRejectedValueOnce({ code: "auth/unauthorized-continue-uri" })
      .mockResolvedValueOnce(undefined);
    await sendVerificationEmail(fakeUser, "/browse");
    expect(sendEmailVerificationMock).toHaveBeenCalledTimes(2);
    expect(sendEmailVerificationMock.mock.calls[1]).toEqual([fakeUser]);

    sendEmailVerificationMock.mockReset();
    sendEmailVerificationMock.mockRejectedValueOnce({ code: "auth/too-many-requests" });
    await expect(sendVerificationEmail(fakeUser)).rejects.toEqual({
      code: "auth/too-many-requests",
    });
  });
});
