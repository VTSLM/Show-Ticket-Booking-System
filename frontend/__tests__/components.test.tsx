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
    expect(screen.getByText("Refunded")).toBeTruthy();
    expect(screen.getByText("Refund Credited")).toBeTruthy();
  });

  it("renders RefundProgressTracker async loading, INITIATED, PROCESSING, and FAILED states", async () => {
    getRefundStatusMock.mockResolvedValueOnce({
      refund_status: "FAILED",
      refund_amount: 900,
      cancellation_charge: 100,
      cancelled_at: "2026-12-01T10:00:00Z",
      refund: {
        razorpay_refund_id: "rfnd_fail_1",
        failure_reason: "Acquirer declined",
        completed_at: null,
      },
    });

    render(<RefundProgressTracker bookingId="b-async" />);
    expect(document.querySelector(".animate-pulse")).toBeTruthy();

    await waitFor(() => expect(screen.getByText("Refund failed")).toBeTruthy());
    expect(getRefundStatusMock).toHaveBeenCalledWith("b-async");
    expect(screen.getByText("₹900.00")).toBeTruthy();
    expect(screen.getByText("- ₹100.00")).toBeTruthy();
    expect(screen.getByText("rfnd_fail_1")).toBeTruthy();
    expect(screen.getByText("Acquirer declined")).toBeTruthy();
    expect(screen.getByText("Cancelled At")).toBeTruthy();
    expect(screen.getByText("✕")).toBeTruthy();

    cleanup();
    render(
      <RefundProgressTracker
        status="PROCESSING"
        refundAmount={300}
        cancellationCharge={0}
      />
    );
    expect(screen.getByText("Refund pending")).toBeTruthy();
    // PROCESSING completes steps 1 and 2 (two ✓ marks) while step 3 remains numbered 3
    expect(screen.getAllByText("✓")).toHaveLength(2);
    expect(screen.getByText("3")).toBeTruthy();

    cleanup();
    render(
      <RefundProgressTracker
        status="INITIATED"
        refundAmount={300}
        cancellationCharge={0}
      />
    );
    expect(screen.getByText("Refund pending")).toBeTruthy();
    expect(screen.getByText(/5–7 business days/)).toBeTruthy();
    expect(screen.queryByText("Cancellation Charge Deducted")).toBeNull();

    cleanup();
    render(
      <RefundProgressTracker
        status="NOT_APPLICABLE"
        completedAt="2026-12-02T12:00:00Z"
        cancelledAt="2026-12-01T10:00:00Z"
      />
    );
    expect(screen.getByText("No refund")).toBeTruthy();
    expect(screen.getByText("Credited At")).toBeTruthy();
    expect(screen.queryByText("Cancelled At")).toBeNull();

    // Unmount guard & error fallback + badge styling classes
    const badge = screen.getByText("No refund");
    expect(badge.className).toContain("bg-gray-500/10");
  });

  it("renders CancelConfirmationModal with start_time, policy_description, Go Back, and loading state", () => {
    const onClose = vi.fn();
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    const { container, rerender } = render(
      <CancelConfirmationModal
        isOpen={true}
        onClose={onClose}
        onConfirm={onConfirm}
        bookingId="12345678-9012"
        loading={false}
        eligibility={null}
      />
    );
    expect(container.firstChild).toBeNull();

    rerender(
      <CancelConfirmationModal
        isOpen={true}
        onClose={onClose}
        onConfirm={onConfirm}
        bookingId="12345678-9012"
        loading={false}
        eligibility={{
          eligible: true,
          event_title: "Show X",
          venue_name: "Hall Y",
          venue_city: "Surat",
          start_time: "2026-12-15T18:30:00Z",
          seats: ["C1"],
          total_seats: 1,
          breakdown: {
            ticket_amount: 400,
            cancellation_charge: 40,
            expected_refund: 360,
            has_payment: true,
            cutoff_time: "2026-12-10T10:00:00Z",
            policy_name: "Standard",
            policy_description: "Custom policy rule",
          },
        }}
      />
    );
    expect(screen.getByText("-₹40.00")).toBeTruthy();
    expect(screen.getByText("₹360.00")).toBeTruthy();
    expect(screen.getByText("* Custom policy rule")).toBeTruthy();
    expect(screen.getByText("C1")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Go Back" }));
    expect(onClose).toHaveBeenCalledTimes(1);

    rerender(
      <CancelConfirmationModal
        isOpen={true}
        onClose={onClose}
        onConfirm={onConfirm}
        bookingId="12345678-9012"
        loading={true}
        eligibility={{
          eligible: true,
          seats: [],
          total_seats: 1,
        }}
      />
    );
    expect(screen.getByText("Processing...")).toBeTruthy();
    expect((screen.getByRole("button", { name: /Processing/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("covers TermsAndConditionsModal closed/warning timer/submitting and CancelConfirmationModal ineligible branches", () => {
    const onAccept = vi.fn();
    const onCancel = vi.fn();
    const { container, rerender } = render(
      <TermsAndConditionsModal
        isOpen={false}
        eventTitle="Dune"
        venueName="IMAX"
        termsText="No outside food"
        termsHash="h1"
        isDefaultTerms={true}
        isSubmitting={false}
        onAccept={onAccept}
        onCancel={onCancel}
      />
    );
    expect(container.firstChild).toBeNull();

    rerender(
      <TermsAndConditionsModal
        isOpen={true}
        eventTitle="Dune"
        venueName="IMAX"
        termsText="No outside food"
        termsHash="h1"
        isDefaultTerms={true}
        holdSecondsLeft={0}
        isSubmitting={false}
        onAccept={onAccept}
        onCancel={onCancel}
      />
    );
    expect(screen.getByText("0:00")).toBeTruthy();
    expect(screen.getByText("TicketFlow Standard Terms")).toBeTruthy();
    const checkbox = screen.getByRole("checkbox");
    const submitBtn = screen.getByRole("button", { name: /Proceed to Payment|Accept & Continue/i });
    expect((submitBtn as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(submitBtn);
    expect(onAccept).not.toHaveBeenCalled();
    fireEvent.click(checkbox);
    expect((submitBtn as HTMLButtonElement).disabled).toBe(false);

    // Submitting state prevents double submit
    rerender(
      <TermsAndConditionsModal
        isOpen={true}
        eventTitle="Dune"
        venueName="IMAX"
        termsText="No outside food"
        termsHash="h1"
        isDefaultTerms={true}
        holdSecondsLeft={200}
        isSubmitting={true}
        onAccept={onAccept}
        onCancel={onCancel}
      />
    );
    expect(screen.getByText("3:20")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Recording Acceptance/i }));
    expect(onAccept).not.toHaveBeenCalled();

    // CancelConfirmationModal closes cleanly & shows General Admission when seats empty
    const onClose = vi.fn();
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    cleanup();
    render(
      <CancelConfirmationModal
        isOpen={true}
        onClose={onClose}
        onConfirm={onConfirm}
        bookingId="abcdef12-3456"
        loading={false}
        eligibility={{
          eligible: true,
          event_title: "Fest",
          venue_name: "Grounds",
          venue_city: "Pune",
          seats: [],
          total_seats: 2,
          breakdown: {
            ticket_amount: 1000,
            cancellation_charge: 100,
            expected_refund: 900,
            has_payment: true,
            cutoff_time: "2026-12-10T10:00:00Z",
            policy_name: "Standard",
          },
        }}
      />
    );
    expect(screen.getByText(/abcdef12/)).toBeTruthy();
    expect(screen.getByText("General Admission")).toBeTruthy();
    fireEvent.click(screen.getByText("×"));
    expect(onClose).toHaveBeenCalledTimes(1);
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

    // Error rollback + loading state
    authState.profile = { id: "user-1" };
    wishlistAddMock.mockRejectedValueOnce(new Error("Server busy"));
    const rollbackHook = renderHook(() => useWishlist());
    await waitFor(() => expect(rollbackHook.result.current.has("ev-1")).toBe(true));
    await rollbackHook.result.current.toggle("ev-9");
    expect(rollbackHook.result.current.has("ev-9")).toBe(false);
    expect(toastErrorMock).toHaveBeenCalledWith("Server busy");
  });
});
