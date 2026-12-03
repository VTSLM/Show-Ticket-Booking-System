-- Rollback for 0044_payment_settlements.sql. Removes imported settlement data.
DROP TABLE IF EXISTS public.payment_settlement_items;
DROP TABLE IF EXISTS public.payment_settlements;
