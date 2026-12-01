-- 0041: Two-factor authentication via Email OTP for critic accounts (NFR-12)

ALTER TABLE public.users
    ADD COLUMN IF NOT EXISTS is_2fa_enabled boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS twofa_verified_at timestamptz;

CREATE TABLE IF NOT EXISTS public.user_otp_codes (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     uuid NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    code_hash   varchar(64) NOT NULL,
    purpose     varchar(50) NOT NULL,
    expires_at  timestamptz NOT NULL,
    used_at     timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_user_otp_codes_lookup
    ON public.user_otp_codes (user_id, purpose, created_at DESC);

ALTER TABLE public.user_otp_codes ENABLE ROW LEVEL SECURITY;
