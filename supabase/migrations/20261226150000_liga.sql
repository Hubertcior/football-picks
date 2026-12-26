-- Liga znajomych. Osobny schemat, którego Supabase nie wystawia przez REST,
-- a dodatkowo RLS bez żadnych polityk: przeglądarka nie ma tu wstępu, tylko nasz serwer.
create schema if not exists liga;

create table liga.players (
  id uuid primary key,                       -- to samo id co w Supabase Auth
  nick text not null check (nick ~ '^[[:alnum:]_ .-]{3,20}$' and nick = btrim(nick)),
  is_admin boolean not null default false,
  is_model boolean not null default false,
  created_at timestamptz not null default now()
);
create unique index players_nick on liga.players (lower(nick));
create unique index one_model on liga.players (is_model) where is_model;

create table liga.invites (
  code_hash text primary key,                -- samego kodu nie przechowujemy
  created_by uuid references liga.players(id),
  makes_admin boolean not null default false,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default now() + interval '7 days',
  used_at timestamptz,
  used_by uuid references liga.players(id)
);

create table liga.matches (
  id text primary key,
  league text not null, league_name text not null, home text not null, away text not null,
  match_date date not null, kickoff timestamptz not null,
  odds jsonb not null, probs jsonb not null, best text not null,
  odds_at timestamptz not null,
  status text not null default 'open' check (status in ('open', 'finished', 'void')),
  score text
);
create index matches_kickoff on liga.matches (kickoff);

create table liga.picks (
  id bigint generated always as identity primary key,
  player_id uuid not null references liga.players(id) on delete cascade,
  match_id text not null references liga.matches(id),
  sel text not null check (sel in ('h', 'd', 'a', 'o', 'u')),
  market text generated always as (case when sel in ('o', 'u') then 'ou' else '1x2' end) stored,
  odds numeric(8, 2) not null check (odds > 1),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  status text not null default 'open' check (status in ('open', 'won', 'lost', 'void')),
  profit numeric(8, 2),
  unique (player_id, match_id, market)
);
create index picks_match on liga.picks (match_id);

-- Najważniejsza zasada gry pilnowana w bazie: zegar i kurs należą do serwera.
create function liga.guard_pick() returns trigger language plpgsql set search_path = '' as $$
declare
  m liga.matches;
begin
  if tg_op = 'UPDATE' and new.sel = old.sel and new.odds = old.odds and new.match_id = old.match_id
     and new.player_id = old.player_id and new.created_at = old.created_at and new.updated_at = old.updated_at then
    if old.status <> 'open' then
      raise exception 'typ jest już rozliczony' using errcode = 'LG002';
    end if;
    return new;                              -- samo rozliczenie
  end if;
  select * into m from liga.matches where id = coalesce(new.match_id, old.match_id) for share;
  if m.id is null then
    raise exception 'nie ma takiego meczu' using errcode = 'LG003';
  end if;
  if m.status <> 'open' or m.kickoff <= clock_timestamp() then
    raise exception 'mecz już się rozpoczął' using errcode = 'LG001';
  end if;
  if tg_op = 'DELETE' then
    return old;
  end if;
  if tg_op = 'UPDATE' and (new.player_id <> old.player_id or new.match_id <> old.match_id) then
    raise exception 'nie można przenieść typu' using errcode = 'LG002';
  end if;
  new.odds := (m.odds ->> new.sel)::numeric; -- kurs zawsze z bazy, nigdy od użytkownika
  new.updated_at := clock_timestamp();
  new.status := 'open';
  new.profit := null;
  return new;
end $$;
create trigger guard_pick before insert or update or delete on liga.picks
  for each row execute function liga.guard_pick();

alter table liga.players enable row level security;
alter table liga.invites enable row level security;
alter table liga.matches enable row level security;
alter table liga.picks enable row level security;
revoke all on schema liga from public;

insert into liga.players (id, nick, is_model) values ('00000000-0000-4000-8000-000000000001', 'Model', true);
