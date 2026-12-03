ALTER TABLE public.events
    ADD COLUMN IF NOT EXISTS trailer_url text;