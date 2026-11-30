-- 0038: Critic rating scale selection (FR-08)
-- Allows verified critics to rate using out_of_5, out_of_10, or percentage
-- while keeping `rating` normalized to 1.0–10.0 for platform aggregates.

ALTER TABLE public.reviews
    ADD COLUMN IF NOT EXISTS rating_scale varchar(20) NOT NULL DEFAULT 'out_of_10',
    ADD COLUMN IF NOT EXISTS display_rating numeric(5,1);

ALTER TABLE public.reviews DROP CONSTRAINT IF EXISTS chk_reviews_rating_scale;
ALTER TABLE public.reviews
    ADD CONSTRAINT chk_reviews_rating_scale
    CHECK (rating_scale IN ('out_of_5', 'out_of_10', 'percentage'));

UPDATE public.reviews
SET display_rating = rating
WHERE display_rating IS NULL;

ALTER TABLE public.review_versions
    ADD COLUMN IF NOT EXISTS rating_scale varchar(20) NOT NULL DEFAULT 'out_of_10',
    ADD COLUMN IF NOT EXISTS display_rating numeric(5,1);

ALTER TABLE public.review_deletions
    ADD COLUMN IF NOT EXISTS rating_scale varchar(20) NOT NULL DEFAULT 'out_of_10',
    ADD COLUMN IF NOT EXISTS display_rating numeric(5,1);
