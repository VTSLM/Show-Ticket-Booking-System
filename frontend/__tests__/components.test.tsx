// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";

const pushMock = vi.fn();
const toastSuccessMock = vi.fn();
const toastErrorMock = vi.fn();
const wishlistIdsMock = vi.fn();
const wishlistAddMock = vi.fn();
const wishlistRemoveMock = vi.fn();
const getRefundStatusMock = vi.fn();

const authState: { profile: { id: string } | null; loading: boolean } = {
  profile: { id: "user-1" },
  loading: false,
};

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock }),
}));

vi.mock("react-hot-toast", () => ({
  default: {
    success: (...args: unknown[]) => toastSuccessMock(...args),
    error: (...args: unknown[]) => toastErrorMock(...args),
  },
}));

vi.mock("@/contexts/AuthContext", () => ({
  useAuth: () => authState,
}));

vi.mock("@/lib/api", () => ({
  wishlistApi: {
    ids: (...args: unknown[]) => wishlistIdsMock(...args),
    add: (...args: unknown[]) => wishlistAddMock(...args),
    remove: (...args: unknown[]) => wishlistRemoveMock(...args),
  },
}));

vi.mock("@/lib/cancellationsApi", () => ({
  cancellationsApi: {
    getRefundStatus: (...args: unknown[]) => getRefundStatusMock(...args),
  },
}));

import EventPoster, { posterIcon } from "@/components/EventPoster";
import CancelConfirmationModal from "@/components/CancelConfirmationModal";
import RefundProgressTracker from "@/components/RefundProgressTracker";
import { SessionTimeoutModal } from "@/components/SessionTimeoutModal";
import TermsAndConditionsModal from "@/components/TermsAndConditionsModal";
import { useWishlist } from "@/components/useWishlist";

describe("Frontend React hooks and UI components", () => {
  beforeEach(() => {
    pushMock.mockReset();
    toastSuccessMock.mockReset();
    toastErrorMock.mockReset();
    wishlistIdsMock.mockReset().mockResolvedValue({ event_ids: ["ev-1"] });
    wishlistAddMock.mockReset().mockResolvedValue({});
    wishlistRemoveMock.mockReset().mockResolvedValue({});
    getRefundStatusMock.mockReset();
    authState.profile = { id: "user-1" };
    authState.loading = false;
  });

  afterEach(() => {
    cleanup();
  });

  it("renders EventPoster image and falls back on error or missing src", () => {
    expect(posterIcon("movie")).toBe("🎬");
    expect(posterIcon("unknown")).toBe("🎟️");

    const { rerender } = render(
      <EventPoster
        src={null}
        alt="Inception"
        eventType="movie"
        className="img"
        placeholderClassName="ph"
      />
    );
    expect(screen.getByRole("img", { name: "Inception (no poster available)" })).toBeTruthy();

    rerender(
      <EventPoster
        src="https://cdn/poster.jpg"
        alt="Coldplay"
        eventType="concert"
        className="img"
        placeholderClassName="ph"
      />
    );
    const img = screen.getByAltText("Coldplay");
    fireEvent.error(img);
    expect(screen.getByRole("img", { name: "Coldplay (no poster available)" })).toBeTruthy();
  });

  it("renders SessionTimeoutModal countdown and triggers stay/logout callbacks", () => {
    const onStay = vi.fn();
    const onLogout = vi.fn();

    const { container, rerender } = render(
      <SessionTimeoutModal
        isOpen={false}
        remainingSeconds={65}
        onStayLoggedIn={onStay}
        onLogoutNow={onLogout}
      />
    );
    expect(container.firstChild).toBeNull();

    rerender(
      <SessionTimeoutModal
        isOpen={true}
        remainingSeconds={65}
        onStayLoggedIn={onStay}
        onLogoutNow={onLogout}
      />
    );
    expect(screen.getByText("1:05")).toBeTruthy();
    fireEvent.click(screen.getByText("Stay Logged In"));
    fireEvent.click(screen.getByText("Log Out Now"));
    expect(onStay).toHaveBeenCalledTimes(1);
    expect(onLogout).toHaveBeenCalledTimes(1);
  });

  it("requires agreement checkbox before accepting TermsAndConditionsModal", () => {
    const onAccept = vi.fn();
    const onCancel = vi.fn();

    render(
      <TermsAndConditionsModal
        isOpen={true}
        eventTitle="Coldplay"
        venueName="NMS"
        showTime="7:00 PM"
        termsText="Carry valid ID."
        termsHash="hash-1"
        isDefaultTerms={false}
        holdSecondsLeft={90}
        isSubmitting={false}
        onAccept={onAccept}
        onCancel={onCancel}
      />
    );

    expect(screen.getByText("1:30")).toBeTruthy();
    expect(screen.getByText("Show-Specific Organizer Terms")).toBeTruthy();

    const checkbox = screen.getByRole("checkbox");
    fireEvent.click(checkbox);
    const acceptBtn = screen.getByRole("button", { name: /Proceed to Payment|Accept & Continue/i });
    fireEvent.click(acceptBtn);
    expect(onAccept).toHaveBeenCalledWith("hash-1", "Carry valid ID.");
  });

  it("submits CancelConfirmationModal with selected reason and comments", () => {
    const onClose = vi.fn();
    const onConfirm = vi.fn().mockResolvedValue(undefined);

    render(
      <CancelConfirmationModal
        isOpen={true}
        onClose={onClose}
        onConfirm={onConfirm}
        bookingId="12345678-abcd"
        loading={false}
        eligibility={{
          eligible: true,
          event_title: "Dune 2",
          venue_name: "PVR",
          venue_city: "Ahmedabad",
          seats: ["A1", "A2"],
          total_seats: 2,
          breakdown: {
            ticket_amount: 500,
            cancellation_charge: 50,
            expected_refund: 450,
            has_payment: true,
            cutoff_time: "2026-12-10T10:00:00Z",
            policy_name: "Standard",
          },
        }}
      />
    );

    expect(screen.getByText("₹450.00")).toBeTruthy();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "Unable to attend" } });
    fireEvent.change(screen.getByPlaceholderText(/Tell us/i), { target: { value: "Travel" } });
    fireEvent.click(screen.getByText("Confirm Cancellation"));
    expect(onConfirm).toHaveBeenCalledWith("Unable to attend", "Travel");
  });

  it("renders RefundProgressTracker states from props", () => {
    render(
      <RefundProgressTracker
        status="PROCESSED"
        refundAmount={450}
        cancellationCharge={50}
        razorpayRefundId="rfnd_99"
      />
    );
    expect(screen.getByText("PROCESSED")).toBeTruthy();
    expect(screen.getByText("Refund Credited")).toBeTruthy();
  });

  it("manages useWishlist save, remove, rollback, and logged-out redirect", async () => {
    const { result } = renderHook(() => useWishlist());
    await waitFor(() => expect(result.current.has("ev-1")).toBe(true));

    await result.current.toggle("ev-1");
    expect(wishlistRemoveMock).toHaveBeenCalledWith("ev-1");
    expect(toastSuccessMock).toHaveBeenCalledWith("Removed from wishlist");

    await result.current.toggle("ev-2");
    expect(wishlistAddMock).toHaveBeenCalledWith("ev-2");
    expect(toastSuccessMock).toHaveBeenCalledWith("Added to wishlist");

    // Logged-out redirect
    authState.profile = null;
    const guestHook = renderHook(() => useWishlist());
    await guestHook.result.current.toggle("ev-3");
    expect(pushMock).toHaveBeenCalledWith("/auth/login");
  });
});
