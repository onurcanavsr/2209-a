-- Faz 17: Kişiselleştirilmiş öğrenme rotası, aralıklı tekrar (SM-2), ön/son/kalıcılık ölçümü, hatırlatma e-postaları.
-- Supabase SQL Editor'de 0001-0011'den SONRA, API yayınından ÖNCE çalıştırılır.
-- Yalnızca EKLEME yapar (tek istisna: flashcards.source kısıtına 'quiz' değeri eklenir). Tekrar çalıştırılabilir.
-- Kullanıcılar kendi kayıtlarını OKUYABİLİR; tüm yazmalar API (service role) üzerinden yapılır,
-- böylece ölçüm verisi (ön/son test, tekrar kayıtları) istemciden değiştirilemez.

-- 1) Kullanıcı tercihleri: hatırlatma + araştırma onayı -------------------------------------------------
create table if not exists public.study_prefs (
  user_id uuid primary key references auth.users(id) on delete cascade,
  timezone text not null default 'Europe/Istanbul',
  reminder_mode text not null default 'missed' check (reminder_mode in ('off','missed','daily')),
  reminder_hour smallint not null default 19 check (reminder_hour between 6 and 22),
  max_reminders_per_week smallint not null default 3 check (max_reminders_per_week between 0 and 7),
  research_consent boolean not null default false,
  research_consent_at timestamptz,
  consent_version text,
  unsubscribe_token uuid not null default gen_random_uuid() unique,
  updated_at timestamptz not null default now()
);

-- 2) Rota: kullanıcının seçtiği TÜM değişkenler ------------------------------------------------------
create table if not exists public.roadmaps (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  document_id uuid not null references public.documents(id) on delete cascade,
  title text not null check (char_length(title) between 1 and 120),
  status text not null default 'pretest' check (status in ('pretest','active','completed','archived')),
  start_date date not null,
  exam_date date not null,
  study_days smallint[] not null default '{1,2,3,4,5,6,7}',      -- ISO: 1=Pzt ... 7=Paz
  daily_minutes int not null check (daily_minutes between 10 and 600),
  target_score int not null default 70 check (target_score between 40 and 100),
  level text not null default 'medium' check (level in ('easy','medium','hard')),
  preferred_tools text[] not null default '{summary,qa,cards,quiz}',
  pretest_questions int not null default 10 check (pretest_questions between 5 and 15),
  retention_days smallint[] not null default '{7,30}',
  coverage numeric(4,3),                -- planlayıcının hesapladığı kapsama oranı (0-1)
  recommended_minutes int,              -- hedef için önerilen günlük dakika
  plan_version int not null default 1,
  character_stage int not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  check (exam_date > start_date and exam_date <= start_date + 180),
  check (cardinality(study_days) between 1 and 7)
);
create index if not exists roadmaps_user_idx on public.roadmaps (user_id, created_at desc);
create unique index if not exists roadmaps_one_live_per_doc
  on public.roadmaps (user_id, document_id) where status in ('pretest','active');

-- 3) Konular (kavram haritasının da düğümleri) -------------------------------------------------------
create table if not exists public.roadmap_topics (
  id uuid primary key default gen_random_uuid(),
  roadmap_id uuid not null references public.roadmaps(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  position int not null check (position >= 1),
  title text not null check (char_length(title) between 1 and 120),
  summary text not null default '' check (char_length(summary) <= 400),
  page_from int, page_to int,
  weight numeric(6,4) not null default 0,
  is_focus boolean not null default false,
  mastery numeric(4,3) not null default 0.5 check (mastery between 0 and 1),
  prereq_positions int[] not null default '{}',
  unique (roadmap_id, position)
);

-- Belgeden çıkarılan konu listesi önbelleği (aynı belge için yapay zekâ tekrar çağrılmaz)
create table if not exists public.roadmap_topic_cache (
  document_id uuid not null references public.documents(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  language text not null default 'tr' check (language in ('tr','en')),
  topics jsonb not null,
  source text not null default 'ai' check (source in ('ai','heuristic')),
  created_at timestamptz not null default now(),
  primary key (document_id, language)
);

-- 4) Aşamalar: her biri bir çalışma günü (haritadaki adalar) -----------------------------------------
create table if not exists public.roadmap_stages (
  id uuid primary key default gen_random_uuid(),
  roadmap_id uuid not null references public.roadmaps(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  stage_no int not null check (stage_no >= 1),
  scheduled_date date not null,
  kind text not null check (kind in ('pretest','learn','review','mixed','mock','posttest','retention')),
  topic_positions int[] not null default '{}',
  planned_minutes int not null default 0,
  status text not null default 'open' check (status in ('open','done','missed')),
  completed_at timestamptz,
  unique (roadmap_id, stage_no)
);
create index if not exists roadmap_stages_date_idx on public.roadmap_stages (roadmap_id, scheduled_date);

-- 5) Görevler: mevcut araçlara bağlanır --------------------------------------------------------------
create table if not exists public.roadmap_tasks (
  id uuid primary key default gen_random_uuid(),
  stage_id uuid not null references public.roadmap_stages(id) on delete cascade,
  roadmap_id uuid not null references public.roadmaps(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  position int not null,
  tool text not null check (tool in ('summary','qa','cards','review','audio','quiz','read','assessment')),
  topic_position int,
  minutes int not null default 10 check (minutes between 1 and 600),
  params jsonb not null default '{}',
  goal jsonb not null default '{}',
  required boolean not null default true,
  status text not null default 'todo' check (status in ('todo','done','skipped')),
  moved_from_stage int,
  started_at timestamptz,
  evidence jsonb not null default '{}',
  completed_at timestamptz
);
create index if not exists roadmap_tasks_stage_idx on public.roadmap_tasks (stage_id, position);
create index if not exists roadmap_tasks_todo_idx on public.roadmap_tasks (roadmap_id, status);

-- 6) Aralıklı tekrar (SM-2): mevcut flashcards tablosuna dokunmadan ---------------------------------
create table if not exists public.card_reviews (
  card_id uuid primary key references public.flashcards(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  roadmap_id uuid references public.roadmaps(id) on delete set null,
  topic_position int,
  ease numeric(4,2) not null default 2.50,
  interval_days int not null default 0,
  repetitions int not null default 0,
  lapses int not null default 0,
  due_at timestamptz not null default now(),
  last_grade smallint,
  updated_at timestamptz not null default now()
);
create index if not exists card_reviews_due_idx on public.card_reviews (user_id, due_at);

create table if not exists public.review_log (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  card_id uuid not null references public.flashcards(id) on delete cascade,
  roadmap_id uuid references public.roadmaps(id) on delete set null,
  grade smallint not null check (grade between 0 and 5),
  prev_interval int not null,
  new_interval int not null,
  reviewed_at timestamptz not null default now()
);
create index if not exists review_log_user_idx on public.review_log (user_id, reviewed_at);
create index if not exists review_log_roadmap_idx on public.review_log (roadmap_id, reviewed_at);

-- Test hatalarından üretilen kartlar için yeni kaynak türü
alter table public.flashcards drop constraint if exists flashcards_source_check;
alter table public.flashcards add constraint flashcards_source_check check (source in ('manual','ai','quiz'));

-- 7) Ön test / son test / kalıcılık ölçümleri --------------------------------------------------------
create table if not exists public.assessments (
  id uuid primary key default gen_random_uuid(),
  roadmap_id uuid not null references public.roadmaps(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  kind text not null check (kind in ('pre','post','retention')),
  offset_days smallint not null default 0,
  scheduled_for date not null,
  quiz_id uuid references public.quizzes(id) on delete set null,
  attempt_id uuid references public.quiz_attempts(id) on delete set null,
  score int, total int,
  topic_scores jsonb not null default '{}',
  completed_at timestamptz,
  unique (roadmap_id, kind, offset_days)
);

-- 8) Günlük etkinlik ("sisteme girdi mi?") -----------------------------------------------------------
create table if not exists public.user_daily_activity (
  user_id uuid not null references auth.users(id) on delete cascade,
  local_date date not null,
  first_seen timestamptz not null default now(),
  last_seen timestamptz not null default now(),
  requests int not null default 1,
  primary key (user_id, local_date)
);

create or replace function public.touch_activity(p_user uuid, p_date date)
returns void language sql security definer set search_path = public as $$
  insert into user_daily_activity (user_id, local_date) values (p_user, p_date)
  on conflict (user_id, local_date) do update
    set last_seen = now(), requests = user_daily_activity.requests + 1;
$$;

-- 9) Hatırlatma günlüğü: kullanıcı başına günde en çok 1 e-posta (benzersiz kısıt = tekrar gönderim kilidi)
create table if not exists public.reminder_log (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  roadmap_id uuid references public.roadmaps(id) on delete set null,
  kind text not null check (kind in ('missed_task','inactive','daily_plan','assessment_due')),
  local_date date not null,
  status text not null default 'pending' check (status in ('pending','sent','failed','dry_run')),
  error text,
  created_at timestamptz not null default now(),
  sent_at timestamptz,
  unique (user_id, local_date)
);
create index if not exists reminder_log_user_idx on public.reminder_log (user_id, created_at desc);

-- 10) Hatırlatma adayları (işçi 15 dakikada bir çağırır) ---------------------------------------------
create or replace function public.reminder_candidates(p_now timestamptz default now())
returns table (user_id uuid, email text, roadmap_id uuid, title text, local_date date,
               kind text, missed_tasks int, inactive_days int, unsubscribe_token uuid)
language sql stable security definer set search_path = public as $$
  with base as (
    select r.id as roadmap_id, r.user_id, r.title, r.study_days, r.exam_date, r.start_date, p.email,
           coalesce(sp.reminder_mode, 'missed') as mode,
           coalesce(sp.reminder_hour, 19) as rh,
           coalesce(sp.max_reminders_per_week, 3) as cap,
           sp.unsubscribe_token,
           (p_now at time zone coalesce(sp.timezone, 'Europe/Istanbul'))::date as ld,
           extract(hour from p_now at time zone coalesce(sp.timezone, 'Europe/Istanbul'))::int as lh
    from roadmaps r
    join profiles p on p.id = r.user_id and p.is_active and p.email is not null
    left join study_prefs sp on sp.user_id = r.user_id
    where r.status = 'active' and coalesce(sp.reminder_mode, 'missed') <> 'off'
  ), scored as (
    select b.*,
      (select count(*) from roadmap_tasks t join roadmap_stages s on s.id = t.stage_id
        where s.roadmap_id = b.roadmap_id and t.status = 'todo' and t.required
          and s.scheduled_date between b.ld - 3 and b.ld - 1)::int as missed,
      (b.ld - greatest(b.start_date, coalesce((select max(a.local_date) from user_daily_activity a
                                                 where a.user_id = b.user_id), b.start_date)))::int as inactive,
      exists (select 1 from assessments x where x.roadmap_id = b.roadmap_id
              and x.completed_at is null and x.scheduled_for <= b.ld) as assess_due
    from base b
    where b.lh = b.rh
      and (extract(isodow from b.ld)::int = any (b.study_days) or b.ld > b.exam_date)
  )
  select s.user_id, s.email, s.roadmap_id, s.title, s.ld,
         case when s.assess_due then 'assessment_due'
              when s.inactive >= 2 then 'inactive'
              when s.missed > 0 then 'missed_task'
              else 'daily_plan' end,
         s.missed, s.inactive, s.unsubscribe_token
  from scored s
  where (s.assess_due or (s.ld <= s.exam_date and (s.inactive >= 2 or s.missed > 0 or s.mode = 'daily')))
    and not exists (select 1 from reminder_log l where l.user_id = s.user_id and l.local_date = s.ld)
    and (select count(*) from reminder_log l where l.user_id = s.user_id and l.status = 'sent'
           and l.created_at > p_now - interval '7 days') < s.cap;
$$;

-- 11) Araştırma dışa aktarımı (yalnızca API/yönetici; yalnızca onay verenler; takma adlı) -----------
create or replace function public.research_export(p_salt text)
returns table (pid text, roadmap_id uuid, days int, daily_minutes int, target int, level text,
               pre_pct numeric, post_pct numeric, ret7_pct numeric, ret30_pct numeric,
               tasks_done int, tasks_total int, reviews int, active_days int, status text)
language sql stable security definer set search_path = public as $$
  select md5(r.user_id::text || p_salt), r.id, (r.exam_date - r.start_date), r.daily_minutes, r.target_score, r.level,
    (select round(100.0*score/nullif(total,0),1) from assessments where roadmap_id=r.id and kind='pre' and completed_at is not null),
    (select round(100.0*score/nullif(total,0),1) from assessments where roadmap_id=r.id and kind='post' and completed_at is not null),
    (select round(100.0*score/nullif(total,0),1) from assessments where roadmap_id=r.id and kind='retention' and offset_days=7 and completed_at is not null),
    (select round(100.0*score/nullif(total,0),1) from assessments where roadmap_id=r.id and kind='retention' and offset_days=30 and completed_at is not null),
    (select count(*) from roadmap_tasks where roadmap_id=r.id and status='done')::int,
    (select count(*) from roadmap_tasks where roadmap_id=r.id)::int,
    (select count(*) from review_log where roadmap_id=r.id)::int,
    (select count(*) from user_daily_activity a where a.user_id=r.user_id
       and a.local_date between r.start_date and r.exam_date)::int,
    r.status
  from roadmaps r join study_prefs sp on sp.user_id = r.user_id and sp.research_consent
  where r.status in ('active','completed');
$$;

revoke all on function public.touch_activity(uuid, date)       from public, anon, authenticated;
revoke all on function public.reminder_candidates(timestamptz) from public, anon, authenticated;
revoke all on function public.research_export(text)            from public, anon, authenticated;

-- RLS: kullanıcı yalnızca kendi kaydını OKUR; yazma yalnızca API (service role) ile -------------------
do $$ declare t text; begin
  foreach t in array array['study_prefs','roadmaps','roadmap_topics','roadmap_topic_cache','roadmap_stages',
                           'roadmap_tasks','card_reviews','review_log','assessments','user_daily_activity',
                           'reminder_log'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from anon', t);
    execute format('drop policy if exists "%s: sahibi okur" on public.%I', t, t);
    execute format('create policy "%s: sahibi okur" on public.%I for select to authenticated using (user_id = auth.uid())', t, t);
  end loop;
end $$;
