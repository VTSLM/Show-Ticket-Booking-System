-- 0048: "How was the show?" reminders, sent one hour after a show ends.
-- One row per user and event, so a reminder is never sent twice
-- (even when the user watched several shows of the same event).

CREATE TABLE IF NOT EXISTS public.review_reminders (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     uuid NOT NULL REFERENCES public.users(id)  ON DELETE CASCADE,
    event_id    uuid NOT NULL REFERENCES public.events(id) ON DELETE CASCADE,
    show_id     uuid NOT NULL REFERENCES public.shows(id)  ON DELETE CASCADE,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id, event_id)
);

CREATE INDEX IF NOT EXISTS idx_review_reminders_created ON public.review_reminders (created_at);

ALTER TABLE public.review_reminders ENABLE ROW LEVEL SECURITY;
