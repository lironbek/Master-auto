-- Password reset: one-time, time-limited reset tokens.
-- Only the SHA-256 hash of the token is stored; the raw token exists solely in
-- the reset link sent to the user's email.

create table if not exists password_reset_tokens (
  id               text primary key,
  organization_id  text not null,
  user_id          text not null references users(id) on delete cascade,
  token_hash       text not null unique,
  expires_at       timestamptz not null,
  used_at          timestamptz,
  created_at       timestamptz not null default now(),
  data             jsonb not null default '{}'::jsonb
);

create index if not exists idx_password_reset_tokens_user on password_reset_tokens(user_id);
create index if not exists idx_password_reset_tokens_expires on password_reset_tokens(expires_at);

alter table password_reset_tokens enable row level security;
