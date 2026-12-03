BEGIN;

ALTER TABLE public.show_seats
    ADD COLUMN IF NOT EXISTS payment_booking_id uuid REFERENCES public.bookings(id) ON DELETE SET NULL;

DO $$
BEGIN
    ALTER TABLE public.show_seats ADD CONSTRAINT show_seats_payment_hold_is_locked
        CHECK (payment_booking_id IS NULL OR status = 'locked');
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

ALTER TABLE public.payment_orders
    ADD COLUMN IF NOT EXISTS next_recovery_at timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN IF NOT EXISTS recovery_attempts integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS next_ticket_email_at timestamptz,
    ADD COLUMN IF NOT EXISTS ticket_email_attempts integer NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS idx_payment_order_recovery
    ON public.payment_orders (next_recovery_at)
    WHERE status IN ('created', 'verification_pending', 'authorized');
CREATE INDEX IF NOT EXISTS idx_payment_ticket_email
    ON public.payment_orders (next_ticket_email_at) WHERE next_ticket_email_at IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_pending_booking_expiry
    ON public.bookings (created_at) WHERE status = 'pending';

CREATE TABLE IF NOT EXISTS public.payment_webhook_events (
    event_id varchar(128) PRIMARY KEY,
    body_sha256 char(64) NOT NULL UNIQUE,
    event_type text NOT NULL CHECK (event_type IN ('payment.captured', 'payment.failed')),
    razorpay_order_id varchar(100) NOT NULL,
    razorpay_payment_id varchar(100) NOT NULL,
    amount_paise bigint NOT NULL CHECK (amount_paise > 0),
    currency varchar(3) NOT NULL,
    provider_created_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    attempts integer NOT NULL DEFAULT 0,
    next_attempt_at timestamptz NOT NULL DEFAULT now(),
    processed_at timestamptz,
    outcome text
);
CREATE INDEX IF NOT EXISTS idx_payment_webhook_pending
    ON public.payment_webhook_events (next_attempt_at) WHERE processed_at IS NULL;
ALTER TABLE public.payment_webhook_events ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS public.payment_capture_exceptions (
    razorpay_payment_id varchar(100) PRIMARY KEY,
    payment_order_id uuid NOT NULL REFERENCES public.payment_orders(id) ON DELETE RESTRICT,
    amount_paise bigint NOT NULL CHECK (amount_paise > 0),
    currency varchar(3) NOT NULL,
    reason text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.payment_capture_exceptions ENABLE ROW LEVEL SECURITY;

COMMIT;
