BEGIN;

ALTER TABLE public.coupons
    DROP CONSTRAINT IF EXISTS coupons_discount_percent_check,
    ADD CONSTRAINT coupons_discount_percent_check
        CHECK (discount_percent > 0 AND discount_percent <= 100);

COMMIT;
