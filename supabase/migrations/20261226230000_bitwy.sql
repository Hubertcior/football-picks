-- Bitwy: kilku znajomych typuje ten sam mecz po tych samych kursach. Nie wpływają na kupony ani ranking.
-- Punktów i zwycięzcy nie zapisujemy: wynikają z typów i wyniku meczu (liga/battles.py).
create table liga.battles (
  id uuid primary key default gen_random_uuid(),
  match_id text not null references liga.matches(id),
  created_by uuid references liga.players(id) on delete set null,
  odds jsonb not null default '{}',          -- kursy z chwili wyzwania, wspólne dla wszystkich
  created_at timestamptz not null default now(),
  unique (created_by, match_id)
);
create table liga.battle_players (
  battle_id uuid not null references liga.battles(id) on delete cascade,
  player_id uuid not null references liga.players(id) on delete cascade,
  result text check (result in ('h', 'd', 'a')),
  goals text check (goals in ('o', 'u') or goals ~ '^[ou][01345]5$'),
  both_score text check (both_score in ('by', 'bn')),
  guess_home smallint check (guess_home between 0 and 15),   -- dokładny wynik, rozstrzyga remis
  guess_away smallint check (guess_away between 0 and 15),
  declined boolean not null default false,
  primary key (battle_id, player_id),
  check (num_nulls(result, goals, both_score, guess_home, guess_away) in (0, 5)),  -- komplet typów albo nic
  check (not declined or result is null)
);
create index battle_players_player on liga.battle_players (player_id);
alter table liga.battles enable row level security;
alter table liga.battle_players enable row level security;

create function liga.battle_open(m_id text) returns boolean language sql volatile set search_path = '' as $$
  select exists (select 1 from liga.matches where id = m_id and status = 'open' and kickoff > clock_timestamp());
$$;

-- Kursy i zegar należą do bazy, tak jak w kuponach.
create function liga.guard_battle() returns trigger language plpgsql set search_path = '' as $$
begin
  if tg_op = 'UPDATE' then
    if new.created_by is null and new.match_id = old.match_id and new.odds = old.odds and new.id = old.id then
      return new;                            -- usunięcie konta autora
    end if;
    raise exception 'bitwy nie można zmienić' using errcode = 'LG002';
  end if;
  if not liga.battle_open(coalesce(new.match_id, old.match_id)) then
    raise exception 'mecz już się rozpoczął' using errcode = 'LG005';
  end if;
  if tg_op = 'DELETE' then
    return old;
  end if;
  select coalesce(jsonb_object_agg(key, value), '{}') into new.odds
    from liga.matches m, jsonb_each(m.odds) where m.id = new.match_id and key ~ '^([hdaou]|by|bn|[ou][01345]5)$';
  return new;
end $$;
create trigger guard_battle before insert or update or delete on liga.battles
  for each row execute function liga.guard_battle();

create function liga.guard_battle_player() returns trigger language plpgsql set search_path = '' as $$
declare
  b liga.battles;
begin
  select * into b from liga.battles where id = new.battle_id;
  if not liga.battle_open(b.match_id) then
    raise exception 'mecz już się rozpoczął' using errcode = 'LG005';
  end if;
  if new.result is not null and not (b.odds ?& array[new.result, new.goals, new.both_score]) then
    raise exception 'tego typu nie ma w bitwie' using errcode = 'LG006';
  end if;
  return new;
end $$;
create trigger guard_battle_player before insert or update on liga.battle_players
  for each row execute function liga.guard_battle_player();
