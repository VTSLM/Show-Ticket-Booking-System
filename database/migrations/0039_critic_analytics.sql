-- 0039: Critic analytics tracking (FR-24)
-- Tracks review views and shares so critics have views, helpful votes, shares, and comments on their dashboard.

ALTER TABLE public.reviews
    ADD COLUMN IF NOT EXISTS views_count integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS shares_count integer NOT NULL DEFAULT 0;

ALTER TABLE public.reviews DROP CONSTRAINT IF EXISTS chk_reviews_views_nonneg;
ALTER TABLE public.reviews
    ADD CONSTRAINT chk_reviews_views_nonneg CHECK (views_count >= 0);

ALTER TABLE public.reviews DROP CONSTRAINT IF EXISTS chk_reviews_shares_nonneg;
ALTER TABLE public.reviews
    ADD CONSTRAINT chk_reviews_shares_nonneg CHECK (shares_count >= 0);
