-- 0049: A reader can send a personal request to the author of a public review
-- (for example "please hide the spoiler"). The author is notified and answers
-- with "resolved" or "declined". One request per reader per review.

CREATE TABLE IF NOT EXISTS public.review_author_requests (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    review_id       uuid NOT NULL REFERENCES public.reviews(id) ON DELETE CASCADE,
    requester_id    uuid NOT NULL REFERENCES public.users(id)   ON DELETE CASCADE,
    message         varchar(500) NOT NULL,
    status          varchar(20)  NOT NULL DEFAULT 'open',
    reply           varchar(500),
    created_at      timestamptz NOT NULL DEFAULT now(),
    responded_at    timestamptz,
    CONSTRAINT chk_review_author_requests_status CHECK (status IN ('open', 'resolved', 'declined')),
    CONSTRAINT chk_review_author_requests_message CHECK (length(btrim(message)) > 0),
    UNIQUE (review_id, requester_id)
);

CREATE INDEX IF NOT EXISTS idx_review_author_requests_review ON public.review_author_requests (review_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_review_author_requests_requester ON public.review_author_requests (requester_id);

ALTER TABLE public.review_author_requests ENABLE ROW LEVEL SECURITY;
