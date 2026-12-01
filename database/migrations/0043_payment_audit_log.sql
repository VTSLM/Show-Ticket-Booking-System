-- 0043: append-only payment audit trail (payment gateway NFR-01).
-- One row per payment operation: order creation, verification, webhook, refund,
-- settlement import. Request/response bodies are sanitized by the backend before
-- they are written (no card data, secrets, signatures or extra personal data).
--
-- Retention: rows are kept for PAYMENT_AUDIT_RETENTION (8 years, matching the
-- books-of-account period in the Companies Act 2013, s.128) and then removed
-- only through purge_payment_audit_log().

CREATE TABLE IF NOT EXISTS public.payment_audit_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    operation text NOT NULL,
    source text NOT NULL CHECK (source IN ('api', 'webhook', 'gateway', 'admin', 'job')),
    outcome text NOT NULL
        CHECK (outcome IN ('success', 'pending', 'rejected', 'gateway_error', 'app_error')),
    -- Plain references, not foreign keys: the trail must outlive the rows it describes.
    booking_id uuid,
    actor_user_id uuid,
    gateway_order_id text,
    gateway_payment_id text,
    gateway_refund_id text,
    gateway_settlement_id text,
    gateway_event_id text,
    amount_paise bigint,
    currency varchar(3),
    http_status integer,
    duration_ms integer,
    request jsonb NOT NULL DEFAULT '{}'::jsonb,
    response jsonb NOT NULL DEFAULT '{}'::jsonb,
    error text
);

CREATE INDEX IF NOT EXISTS idx_payment_audit_created ON public.payment_audit_log (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_payment_audit_booking ON public.payment_audit_log (booking_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_payment_audit_payment ON public.payment_audit_log (gateway_payment_id);
CREATE INDEX IF NOT EXISTS idx_payment_audit_order ON public.payment_audit_log (gateway_order_id);
CREATE INDEX IF NOT EXISTS idx_payment_audit_operation ON public.payment_audit_log (operation, created_at DESC);

-- Append-only: UPDATE, DELETE and TRUNCATE fail for every role, including the
-- table owner the backend connects as. The only exception is the purge function
-- below, and only for rows older than the retention period.
CREATE OR REPLACE FUNCTION public.payment_audit_log_block_changes()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE'
       AND current_setting('ticketflow.payment_audit_purge', true) = 'on'
       AND OLD.created_at < now() - interval '8 years' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'payment_audit_log is append-only (% not allowed)', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$;

DROP TRIGGER IF EXISTS trg_payment_audit_log_no_update ON public.payment_audit_log;
CREATE TRIGGER trg_payment_audit_log_no_update
    BEFORE UPDATE OR DELETE ON public.payment_audit_log
    FOR EACH ROW EXECUTE FUNCTION public.payment_audit_log_block_changes();

DROP TRIGGER IF EXISTS trg_payment_audit_log_no_truncate ON public.payment_audit_log;
CREATE TRIGGER trg_payment_audit_log_no_truncate
    BEFORE TRUNCATE ON public.payment_audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION public.payment_audit_log_block_changes();

CREATE OR REPLACE FUNCTION public.purge_payment_audit_log()
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    removed integer;
BEGIN
    PERFORM set_config('ticketflow.payment_audit_purge', 'on', true);
    DELETE FROM public.payment_audit_log WHERE created_at < now() - interval '8 years';
    GET DIAGNOSTICS removed = ROW_COUNT;
    PERFORM set_config('ticketflow.payment_audit_purge', 'off', true);
    RETURN removed;
END;
$$;

-- Browser clients (anon / authenticated) get nothing; only the backend writes.
ALTER TABLE public.payment_audit_log ENABLE ROW LEVEL SECURITY;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON public.payment_audit_log FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON public.payment_audit_log FROM authenticated;
    END IF;
END;
$$;
