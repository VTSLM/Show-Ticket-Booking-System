"use client";
import { useState, useEffect, Suspense } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import Script from "next/script";
import toast from "react-hot-toast";
import { friendlyErrorMessage } from "@/lib/errorMessages";
import { bookingsApi, paymentsApi, ticketsApi } from "@/lib/api";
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
  const [phone, setPhone] = useState<string | null>(null);
  const contact = phone ?? profile?.phone ?? "";

  useEffect(() => {
    if (!bookingId || authLoading || !user) return;
    let active = true;
    setLoading(true);
    setVerification(null);
    setCheckoutError("");
    bookingsApi.get(bookingId)
      .then((result) => { if (active) setBooking(result); })
      .catch(() => { if (active) setBooking(null); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [bookingId, authLoading, user]);

  const verifyCheckout = async (response: PaymentVerification) => {
    setVerification(response);
    setVerifying(true);
    setCheckoutError("");
    try {
      await paymentsApi.verify(bookingId, response);
    } catch {
      setCheckoutError("We could not confirm your payment. Retry verification before trying to pay again.");
      setVerifying(false);
      return;
    }
    try {
      await ticketsApi.confirm(bookingId);
      toast.success("Payment confirmed. Your ticket is available in My Bookings.");
    } catch {
      toast.error("Payment confirmed. Open My Bookings to try downloading your ticket.");
    }
    router.push(`/bookings/${bookingId}`);
  };

  const handlePay = async () => {
    const Razorpay = window.Razorpay;
    if (!Razorpay || !booking || booking.status !== "pending" || paying || verification) return;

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
        setCheckoutError("Razorpay could not complete the payment. You can retry with the same booking.");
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
      <section aria-labelledby="checkout-title" className="card space-y-6 p-5 sm:p-8">
        <header>
          <h1 id="checkout-title" className="text-2xl font-bold tracking-tight">
            {total === 0 ? "Free booking" : "Complete Payment"}
          </h1>
          {booking.event_title && (
            <p className="mt-1 break-words text-sm text-[var(--muted)]">{booking.event_title}</p>
          )}
        </header>
        <dl className="space-y-3 text-sm text-[var(--muted)]">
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
          ) : verification ? (
            <button onClick={() => verifyCheckout(verification)} disabled={verifying} className="btn-primary w-full">
              {verifying ? "Verifying payment…" : "Retry payment verification"}
            </button>
          ) : canPay ? (
            <>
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
              <button onClick={handlePay} disabled={!checkoutReady || paying} className="btn-primary w-full">
                {paying ? "Opening Razorpay…" : `Pay ₹${total.toFixed(2)}`}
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