-- 0044: gateway settlement records (payment gateway FR-14) used by the
-- reconciliation report (FR-11). Amounts are stored in paise, as Razorpay sends them.
-- Re-importing the same period updates rows in place, so there are never duplicates.

CREATE TABLE IF NOT EXISTS public.payment_settlements (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    gateway varchar(20) NOT NULL DEFAULT 'razorpay',
    gateway_settlement_id text NOT NULL,
    status text NOT NULL,
    gross_paise bigint NOT NULL,       -- before deductions (net + fees)
    fees_paise bigint NOT NULL DEFAULT 0,   -- gateway fee including tax
    tax_paise bigint NOT NULL DEFAULT 0,    -- tax part of the fee
    net_paise bigint NOT NULL,         -- amount paid out to the bank
    currency varchar(3) NOT NULL DEFAULT 'INR',
    utr text,
    settled_at timestamptz,
    source text NOT NULL DEFAULT 'api' CHECK (source IN ('api', 'fixture')),
    imported_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_payment_settlements_gateway_id UNIQUE (gateway, gateway_settlement_id),
    CONSTRAINT chk_payment_settlements_amounts CHECK (gross_paise >= 0 AND fees_paise >= 0 AND tax_paise >= 0)
);

-- One row per transaction inside a settlement (payment, refund or adjustment).
CREATE TABLE IF NOT EXISTS public.payment_settlement_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    gateway_settlement_id text NOT NULL,
    entity_id text NOT NULL,           -- pay_..., rfnd_..., adj_...
    entity_type text NOT NULL,         -- payment | refund | adjustment | ...
    gateway_order_id text,
    gateway_payment_id text,
    amount_paise bigint NOT NULL,
    fee_paise bigint NOT NULL DEFAULT 0,
    tax_paise bigint NOT NULL DEFAULT 0,
    credit_paise bigint NOT NULL DEFAULT 0,
    debit_paise bigint NOT NULL DEFAULT 0,
    currency varchar(3) NOT NULL DEFAULT 'INR',
    settled_at timestamptz,
    imported_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_payment_settlement_items UNIQUE (gateway_settlement_id, entity_id, entity_type)
);

CREATE INDEX IF NOT EXISTS idx_payment_settlements_settled_at ON public.payment_settlements (settled_at DESC);
CREATE INDEX IF NOT EXISTS idx_settlement_items_payment ON public.payment_settlement_items (gateway_payment_id);
CREATE INDEX IF NOT EXISTS idx_settlement_items_order ON public.payment_settlement_items (gateway_order_id);

-- Only the backend reads and writes these tables.
ALTER TABLE public.payment_settlements ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.payment_settlement_items ENABLE ROW LEVEL SECURITY;
