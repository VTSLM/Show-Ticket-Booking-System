"use client";
import { useState, useEffect, useCallback, useRef, Suspense } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import Script from "next/script";
import toast from "react-hot-toast";
import { friendlyErrorMessage } from "@/lib/errorMessages";
import { bookingsApi, paymentsApi, ticketsApi, type BookingPaymentStatus, type PaymentAttempts } from "@/lib/api";
import { useAuth } from "@/contexts/AuthContext";

interface PaymentVerification {
  razorpay_order_id: string;
  razorpay_payment_id: string;
  razorpay_signature: string;
}

interface RazorpayOptions {
  key: string;
  amount: number;
  currency: string;
  name: string;
  description: string;
  order_id: string;
  prefill: { name?: string; email?: string; contact: string };
  theme: { color: string };
  retry: { enabled: boolean };
  handler: (response: PaymentVerification) => Promise<void>;
  modal: { ondismiss: () => void };
}

declare global {
  interface Window {
    Razorpay?: new (options: RazorpayOptions) => {
      open: () => void;
      on: (event: "payment.failed", handler: () => void) => void;
    };
  }
}

const METHOD_LABELS: Record<string, string> = {
  card: "card", upi: "UPI", netbanking: "net banking", wallet: "wallet", emi: "EMI", paylater: "pay later",
};

function PaymentForm() {
  const params = useSearchParams();
  const router = useRouter();
  const { user, profile, loading: authLoading } = useAuth();
  const bookingId = params.get("booking_id") || "";
  const [booking, setBooking] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [paying, setPaying] = useState(false);
  const [confirmingFree, setConfirmingFree] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [checkoutReady, setCheckoutReady] = useState(false);
  const [checkoutError, setCheckoutError] = useState("");
  const [verification, setVerification] = useState<PaymentVerification | null>(null);
  const [paymentState, setPaymentState] = useState<BookingPaymentStatus["status"] | "checking">("checking");
  const [attempts, setAttempts] = useState<PaymentAttempts | null>(null);
  const [checkingAttempts, setCheckingAttempts] = useState(false);
  const [phone, setPhone] = useState<string | null>(null);
  const contact = phone ?? profile?.phone ?? "";

  useEffect(() => {
    if (!bookingId || authLoading || !user) return;
    let active = true;
    setLoading(true);
    setVerification(null);
    setPaymentState("checking");
    setAttempts(null);
    setCheckoutError("");
    bookingsApi.get(bookingId)
      .then((result) => { if (active) setBooking(result); })
      .catch(() => { if (active) setBooking(null); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [bookingId, authLoading, user]);

  // Both the Razorpay handler and the status poll can see the payment succeed.
  // Finish checkout once so the user gets one confirmation message.
  const checkoutDone = useRef(false);
  const completeCheckout = useCallback(async () => {
    if (checkoutDone.current) return;
    checkoutDone.current = true;
    router.replace(`/bookings/${bookingId}`);
    const toastId = `payment-confirmed-${bookingId}`;
    try {
      await ticketsApi.confirm(bookingId);
      toast.success("Payment confirmed. Your ticket is available in My Bookings.", { id: toastId });
    } catch {
      toast.error("Payment confirmed. Open My Bookings to try downloading your ticket.", { id: toastId });
    }
  }, [bookingId, router]);

  const refreshAttempts = useCallback(async () => {
    setCheckingAttempts(true);
    try {
      const result = await paymentsApi.attempts(bookingId);
      setAttempts(result);
    } catch {
      // Checkout still checks the gateway before allowing an existing order to reopen.
    } finally {
      setCheckingAttempts(false);
    }
  }, [bookingId]);

  const watchPayment = !!booking && booking.status !== "confirmed" && Number(booking.total_amount) > 0;
  useEffect(() => {
    if (!watchPayment || verifying) return;
    let stopped = false;
    let lastStatus: BookingPaymentStatus["status"] | undefined;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const current = await paymentsApi.status(bookingId);
        if (stopped) return;
        setPaymentState(current.status);
        if (current.status === "success") {
          await completeCheckout();
          return;
        }
        if (["needs_review", "expired", "cancelled"].includes(current.status)) return;
        if (current.status === "open" && lastStatus !== "open") void refreshAttempts();
        lastStatus = current.status;
      } catch {
        // A transient status error should never prompt a second payment.
      }
      if (!stopped) timer = setTimeout(poll, 4000);
    };
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [watchPayment, bookingId, completeCheckout, refreshAttempts, verifying]);

  const verifyCheckout = async (response: PaymentVerification) => {
    setVerification(response);
    setVerifying(true);
    setCheckoutError("");
    try {
      const result = await paymentsApi.verify(bookingId, response);
      setPaymentState(result.status);
      setVerification(null);
      if (result.status !== "success") {
        setCheckoutError(
          "Your payment has not been confirmed. Check its status before trying to pay again."
        );
        setVerifying(false);
        setPaying(false);
        return;
      }

      await completeCheckout();
    } catch {
      setCheckoutError("We could not confirm your payment. Retry verification before trying to pay again.");
    } finally {
      setVerifying(false);
      setPaying(false);
    }
  };

  const handlePay = async () => {
    const Razorpay = window.Razorpay;
    if (!Razorpay || !booking || booking.status !== "pending" || paying || verification
        || paymentState !== "open" || attempts?.retry_allowed === false || checkingAttempts) return;

    const digits = contact.trim().replace(/[\s()-]/g, "");
    const paymentContact = /^\d{10}$/.test(digits) ? `+91${digits}` : digits;
    if (!/^\+[1-9]\d{7,14}$/.test(paymentContact)) {
      setCheckoutError("Enter a valid mobile number with its country code for Razorpay.");
      return;
    }

    setCheckoutError("");
    setPaying(true);
    try {
      const order = await paymentsApi.createOrder(bookingId);
      const checkout = new Razorpay({
        key: order.key_id,
        amount: order.amount,
        currency: order.currency,
        name: "TicketFlow",
        description: `Booking ${bookingId.slice(0, 8)}`,
        order_id: order.razorpay_order_id,
        prefill: { name: profile?.name, email: profile?.email, contact: paymentContact },
        theme: { color: "#e94560" },
        retry: { enabled: false },
        handler: verifyCheckout,
        modal: { ondismiss: () => setPaying(false) },
      });
      checkout.on("payment.failed", () => {
        setCheckoutError("Razorpay could not complete this attempt. Checking its status before you try again.");
        void refreshAttempts();
      });
      checkout.open();
    } catch (error) {
      setCheckoutError(friendlyErrorMessage(error, "Could not open checkout. Please try again."));
      setPaying(false);
    }
  };

  const handleConfirmFree = async () => {
    setCheckoutError("");
    setConfirmingFree(true);
    try {
      await ticketsApi.confirmFree(bookingId);
      toast.success("Booking confirmed. Your ticket is available in My Bookings.");
      router.push(`/bookings/${bookingId}`);
    } catch (error) {
      setCheckoutError(friendlyErrorMessage(error, "Could not confirm your free booking. Please try again."));
      setConfirmingFree(false);
    }
  };

  const handleDownloadPdf = async () => {
    try {
      const token = await user?.getIdToken();

      if (!token) {
        toast.error("Please log in again");
        return;
      }

      const API_URL =
        process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

      const response = await fetch(
        `${API_URL}/api/tickets/bookings/${bookingId}/pdf`,
        {
          method: "GET",
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      );

      if (!response.ok) {
        const error = await response.text();
        console.error("PDF download failed:", error);
        toast.error("Could not download ticket PDF");
        return;
      }

      const blob = await response.blob();

      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");

      a.href = url;
      a.download = `ticket_${bookingId.slice(0, 8)}.pdf`;

      document.body.appendChild(a);
      a.click();
      a.remove();

      window.URL.revokeObjectURL(url);

      toast.success("Ticket PDF downloaded");
    } catch (error) {
      console.error("PDF download error:", error);
      toast.error("Could not download ticket PDF");
    }
  };

  if (!user) return (
    <div className="text-center py-20">
      <p>Please <a href="/auth/login" className="text-red-500 underline">log in</a> to continue.</p>
    </div>
  );

  if (loading) return <div className="text-center py-20 text-gray-400">Loading booking...</div>;
  if (!booking) return <div className="text-center py-20 text-red-400">Booking not found.</div>;

  const seats = booking.seats_info || [];
  const total = Number(booking.total_amount);
  const discount = Number(booking.discount_amount);
  const canConfirmFree = booking.status === "pending" && total === 0;
  const canPay = booking.status === "pending" && total > 0;
  const statusStyle = booking.status === "confirmed"
    ? "bg-emerald-400/10 text-emerald-300"
    : booking.status === "pending"
      ? "bg-amber-400/10 text-amber-200"
      : "bg-[var(--surface-raised)] text-[var(--muted)]";

  return (
    <div className="mx-auto w-full max-w-lg px-4 py-8 sm:py-12">
      <section aria-labelledby="checkout-title" className="card space-y-6 p-6 sm:p-8">
        <header className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-widest text-[var(--muted)]">Booking checkout</p>
          <h1 id="checkout-title" className="text-2xl font-bold tracking-tight">
            {total === 0 ? "Free booking" : "Complete Payment"}
          </h1>
          {booking.event_title && (
            <p className="break-words text-sm text-[var(--muted)]">{booking.event_title}</p>
          )}
        </header>
        <dl className="space-y-4 border-t border-[var(--border)] pt-5 text-sm text-[var(--muted)]">
          <div className="flex items-start justify-between gap-4">
            <dt className="shrink-0">Booking ID</dt>
            <dd className="min-w-0 break-all text-right font-mono text-xs leading-5 text-[var(--foreground)]">
              {booking.booking_number || bookingId}
            </dd>
          </div>
          {seats.length > 0 && (
            <div className="flex items-start justify-between gap-4">
              <dt className="shrink-0">Seats</dt>
              <dd className="min-w-0 break-words text-right text-[var(--foreground)]">
                {seats.map((s: any) => `${s.row_label}${s.seat_number}`).join(", ")}
              </dd>
            </div>
          )}
          <div className="flex items-center justify-between gap-4">
            <dt>Status</dt>
            <dd className={`rounded-full px-2.5 py-1 text-xs font-medium capitalize ${statusStyle}`}>
              {booking.status}
            </dd>
          </div>
        </dl>

        <dl className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] p-4 text-sm tabular-nums">
          {discount > 0 && (
            <>
              <div className="flex justify-between gap-3">
                <dt className="text-[var(--muted)]">Subtotal</dt>
                <dd className="shrink-0">₹{Number(booking.subtotal_amount).toFixed(2)}</dd>
              </div>
              <div className="flex justify-between gap-3 pb-2 text-emerald-300">
                <dt className="min-w-0 break-words">
                  Coupon {booking.coupon_code ? `(${booking.coupon_code})` : ""}
                </dt>
                <dd className="shrink-0">−₹{discount.toFixed(2)}</dd>
              </div>
            </>
          )}
          <div className={`flex items-baseline justify-between gap-3 ${discount > 0 ? "border-t border-[var(--border)] pt-3" : ""}`}>
            <dt className="font-semibold">Total</dt>
            <dd className="text-xl font-bold">₹{total.toFixed(2)}</dd>
          </div>
        </dl>

        <div className="space-y-3">
          {booking.status === "confirmed" ? (
            <div className="space-y-3">
              <p className="text-sm font-semibold text-emerald-300">
                {total === 0 ? "Booking confirmed" : "Payment confirmed"}
              </p>
              <button onClick={handleDownloadPdf} className="btn-primary w-full">
                Download Ticket PDF
              </button>
            </div>
          ) : canConfirmFree ? (
            <button onClick={handleConfirmFree} disabled={confirmingFree} className="btn-primary w-full">
              {confirmingFree ? "Confirming booking…" : "Confirm free booking"}
            </button>
          ) : paymentState === "success" ? (
            <p role="status">Payment confirmed. Opening your booking…</p>
          ) : paymentState === "needs_review" ? (
            <p role="status">Your payment was received but the booking needs review. Contact support with your booking ID.</p>
          ) : paymentState === "expired" || paymentState === "cancelled" ? (
            <p role="status">This booking is no longer available. Select tickets again to start a new booking.</p>
          ) : verification ? (
            <button onClick={() => verifyCheckout(verification)} disabled={verifying} className="btn-primary w-full py-3">
              {verifying ? "Verifying payment…" : "Retry payment verification"}
            </button>
          ) : paymentState === "pending" || (canPay && attempts?.retry_allowed === false) ? (
            <div className="space-y-3">
              <p role="status">{paymentState === "pending"
                ? "We’re checking your payment. You can close this page and check My Bookings later."
                : attempts?.message}</p>
              <button onClick={refreshAttempts} disabled={checkingAttempts} className="btn-primary w-full">
                {checkingAttempts ? "Checking payment…" : "Check payment status again"}
              </button>
            </div>
          ) : canPay && paymentState === "checking" ? (
            <p>Checking booking status…</p>
          ) : canPay ? (
            <>
              {attempts?.state === "failed" && (
                <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-300">
                  Your last payment{attempts.last_method
                    ? ` by ${METHOD_LABELS[attempts.last_method] ?? attempts.last_method}`
                    : ""} did not go through. Choose another payment method in Razorpay to try again.
                </p>
              )}
              <Script
                src="https://checkout.razorpay.com/v1/checkout.js"
                onReady={() => setCheckoutReady(true)}
                onError={() => setCheckoutError("Razorpay could not load. Refresh this page to try again.")}
              />
              <div className="space-y-2">
                <label htmlFor="payment-contact" className="block text-sm font-medium">Mobile number for Razorpay</label>
                <input
                  id="payment-contact"
                  type="tel"
                  autoComplete="tel"
                  placeholder="+91 90000 90000"
                  className="input"
                  value={contact}
                  onChange={(event) => setPhone(event.target.value)}
                  disabled={paying}
                />
              </div>
              <button onClick={handlePay} disabled={!checkoutReady || paying || checkingAttempts} className="btn-primary w-full">
                {paying ? "Opening Razorpay…" : attempts?.state === "failed"
                  ? `Try another payment method · ₹${total.toFixed(2)}`
                  : `Pay ₹${total.toFixed(2)}`}
              </button>
            </>
          ) : (
            <p className="text-sm text-[var(--muted)]">
              {booking.status === "pending"
                ? "Online payment requires a booking total greater than ₹0."
                : "This booking is no longer available for payment."}
            </p>
          )}
          {checkoutError && (
            <p role="alert" className="rounded-lg border border-red-400/20 bg-red-400/10 px-3 py-2 text-sm text-red-300">
              {checkoutError}
            </p>
          )}
        </div>
      </section>
    </div>
  );
}

export default function PaymentPage() {
  return <Suspense><PaymentForm /></Suspense>;
}