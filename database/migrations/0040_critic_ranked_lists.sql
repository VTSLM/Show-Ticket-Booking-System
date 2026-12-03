-- 0040: Critic ranked lists (FR-23)
-- Critics can curate and publish ranked lists (e.g. "Top 10 Films of the Year").

CREATE TABLE IF NOT EXISTS public.critic_lists (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         uuid NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    title           varchar(255) NOT NULL,
    description     text,
    is_published    boolean NOT NULL DEFAULT false,
    published_at    timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_critic_lists_user_id ON public.critic_lists(user_id);
CREATE INDEX IF NOT EXISTS idx_critic_lists_published ON public.critic_lists(published_at DESC) WHERE is_published = true;

CREATE TABLE IF NOT EXISTS public.critic_list_items (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    list_id         uuid NOT NULL REFERENCES public.critic_lists(id) ON DELETE CASCADE,
    event_id        uuid NOT NULL REFERENCES public.events(id) ON DELETE CASCADE,
    rank            integer NOT NULL CHECK (rank >= 1),
    commentary      text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT unique_list_event UNIQUE (list_id, event_id),
    CONSTRAINT unique_list_rank  UNIQUE (list_id, rank)
);

CREATE INDEX IF NOT EXISTS idx_critic_list_items_list_id ON public.critic_list_items(list_id);

ALTER TABLE public.critic_lists ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.critic_list_items ENABLE ROW LEVEL SECURITY;
