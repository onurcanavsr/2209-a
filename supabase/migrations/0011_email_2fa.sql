-- E-posta ile iki adımlı doğrulama (2FA). Ayrıntı: docs/EPOSTA_2FA.md
-- Tablolara yalnızca API (service role) erişir; RLS açık ve politika YOK → anon/authenticated hiçbir şey okuyamaz/yazamaz.

-- Bekleyen kod: oturum başına tek satır. Düz kod saklanmaz, yalnızca HMAC özeti.
create table if not exists public.login_2fa_challenges (
  session_id uuid primary key,
  user_id    uuid not null references auth.users(id) on delete cascade,
  code_hash  text not null,
  expires_at timestamptz not null,
  attempts   int  not null default 0,
  sent_at    timestamptz not null default now()
);
create index if not exists login_2fa_challenges_user_idx on public.login_2fa_challenges (user_id);

-- Doğrulanmış oturumlar. session_id = Supabase JWT'sindeki `session_id` taleği.
create table if not exists public.login_2fa_sessions (
  session_id  uuid primary key,
  user_id     uuid not null references auth.users(id) on delete cascade,
  verified_at timestamptz not null default now(),
  expires_at  timestamptz not null
);
create index if not exists login_2fa_sessions_user_idx on public.login_2fa_sessions (user_id);

alter table public.login_2fa_challenges enable row level security;
alter table public.login_2fa_sessions   enable row level security;
revoke all on public.login_2fa_challenges from anon, authenticated;
revoke all on public.login_2fa_sessions   from anon, authenticated;

-- Hatalı deneme sayacını tek SQL deyiminde (atomik) artırır; eşzamanlı isteklerle deneme sınırı aşılamasın.
create or replace function public.login_2fa_bump(p_session uuid) returns int
language sql security definer set search_path = public as $$
  update public.login_2fa_challenges set attempts = attempts + 1 where session_id = p_session returning attempts;
$$;
revoke all on function public.login_2fa_bump(uuid) from public, anon, authenticated;
grant execute on function public.login_2fa_bump(uuid) to service_role;
