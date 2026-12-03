-- Rollback for 0043_payment_audit_log.sql. Removes the payment audit trail and its data.
DROP TABLE IF EXISTS public.payment_audit_log;
DROP FUNCTION IF EXISTS public.purge_payment_audit_log();
DROP FUNCTION IF EXISTS public.payment_audit_log_block_changes();
