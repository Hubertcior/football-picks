-- Kilka typów z jednego meczu na kuponie. Typy są powiązane, więc kurs łączny nie jest zwykłym iloczynem.
-- Te same wzory ma docs/coupon.js (kurs na ekranie); zgodność obu pilnuje test w liga/tests.
alter table liga.matches add column grid jsonb not null default '{}'; -- szanse wyników, np. {"2:1": 0.09}

-- Rodzaj typu: w wynik, g liczba goli, b obie strzelą, k kartki, r rożne, f faule. Na mecz po jednym z rodzaju.
create function liga.market(sel text) returns text language sql immutable set search_path = '' as $$
  select case when sel ~ '^[ou]' then 'g' when sel in ('by', 'bn') then 'b' when sel ~ '^[krf][ou]' then left(sel, 1) else 'w' end;
$$;

create function liga.goal_hit(sel text, h int, a int) returns boolean language sql immutable set search_path = '' as $$
  select case sel when 'h' then h > a when 'd' then h = a when 'a' then h < a when 'hd' then h >= a when 'da' then h <= a when 'ha' then h <> a
    when 'by' then h > 0 and a > 0 when 'bn' then h = 0 or a = 0
    else (h + a > case length(sel) when 1 then 2.5 else substr(sel, 2)::numeric / 10 end) = (left(sel, 1) = 'o') end;
$$;

create function liga.grid_chance(grid jsonb, sels text[]) returns float8 language sql immutable set search_path = '' as $$
  select coalesce(sum(value::text::float8), 0) from jsonb_each(grid)
  where not exists (select 1 from unnest(sels) s where not liga.goal_hit(s, split_part(key, ':', 1)::int, split_part(key, ':', 2)::int));
$$;

-- Kurs łączny typów z jednego meczu. Dołożenie typu nigdy go nie obniża.
create function liga.price(m liga.matches, sels text[]) returns numeric language plpgsql immutable set search_path = '' as $$
declare
  goal text[] := array(select s from unnest(sels) s where liga.market(s) in ('w', 'g', 'b'));
  k text := (select s from unnest(sels) s where liga.market(s) = 'k');
  f text := (select s from unnest(sels) s where liga.market(s) = 'f');
  part text[];
  goals float8 := 1;
  fouls float8;
  total float8;
begin
  if exists (select 1 from unnest(sels) s where m.odds ->> s is null) then
    return null;
  end if;
  if cardinality(goal) > 1 then
    if m.grid = '{}' then
      raise exception 'brak rozkładu wyników' using errcode = 'LG008';
    end if;
    if liga.grid_chance(m.grid, goal) < 0.0001 then
      raise exception 'typy wykluczają się' using errcode = 'LG007';
    end if;
  end if;
  for mask in 1 .. (1 << cardinality(goal)) - 1 loop
    part := array(select goal[i] from generate_series(1, cardinality(goal)) i where mask & (1 << (i - 1)) <> 0);
    total := (select exp(sum(ln((m.odds ->> s)::float8))) from unnest(part) s);
    if cardinality(part) > 1 then            -- iloczyn poprawiony o to, jak często typy wchodzą razem
      total := total * (select exp(sum(ln(liga.grid_chance(m.grid, array[s])))) from unnest(part) s) / liga.grid_chance(m.grid, part);
    end if;
    goals := greatest(goals, total);
  end loop;
  fouls := greatest(1, (m.odds ->> k)::float8, (m.odds ->> f)::float8);
  if k is not null and f is not null then    -- kartki i faule idą w parze; 0.8 zmierzone na 13 200 meczach
    fouls := greatest(fouls, (m.odds ->> k)::float8 * (m.odds ->> f)::float8
      / (1 + case when substr(k, 2, 1) = substr(f, 2, 1) then 0.8 else -0.8 end * (1 - (m.probs ->> k)::float8) * (1 - (m.probs ->> f)::float8)));
  end if;
  return round((goals * fouls * coalesce((select (m.odds ->> s)::float8 from unnest(sels) s where liga.market(s) = 'r'), 1))::numeric, 2);
end $$;

-- Każdy typ trzyma swój udział w kursie łącznym, więc iloczyn typów nadal jest kursem kuponu i rozliczanie się nie zmienia.
alter table liga.picks drop constraint picks_odds_check, alter column odds type numeric(14, 6), add check (odds >= 1);
alter table liga.picks drop constraint picks_coupon_id_match_id_key;
create unique index picks_one_per_market on liga.picks (coupon_id, match_id, liga.market(sel));

create or replace function liga.guard_pick() returns trigger language plpgsql set search_path = '' as $$
declare
  c liga.coupons;
  m liga.matches;
  margin interval := interval '0';
  others text[];
  before numeric;
begin
  if tg_op = 'UPDATE' then                   -- wolno tylko raz rozliczyć
    if old.status <> 'open' or new.sel <> old.sel or new.odds <> old.odds
       or new.match_id <> old.match_id or new.coupon_id <> old.coupon_id then
      raise exception 'tego typu nie można zmienić' using errcode = 'LG002';
    end if;
    return new;
  end if;
  if tg_op = 'DELETE' then
    if exists (select 1 from liga.coupons where id = old.coupon_id) and not liga.editable(old.coupon_id) then
      raise exception 'edycja kuponu jest zamknięta' using errcode = 'LG001';
    end if;
    return old;
  end if;
  select * into c from liga.coupons where id = new.coupon_id for update;
  if c.created_at <> now() then              -- dopisanie do istniejącego kuponu, a nie nowy kupon
    if c.status <> 'open' or not liga.editable(c.id) then
      raise exception 'edycja kuponu jest zamknięta' using errcode = 'LG001';
    end if;
    margin := interval '10 minutes';
  end if;
  select * into m from liga.matches where id = new.match_id for share;
  if m.id is null then
    raise exception 'nie ma takiego meczu' using errcode = 'LG003';
  end if;
  if m.status <> 'open' or m.kickoff - margin <= clock_timestamp() then
    raise exception 'mecz już się rozpoczął' using errcode = 'LG004';
  end if;
  select array_agg(sel), coalesce(exp(sum(ln(odds))), 1) into others, before
    from liga.picks where coupon_id = new.coupon_id and match_id = new.match_id;
  new.odds := liga.price(m, others || new.sel) / before; -- kurs zawsze z bazy, nigdy od użytkownika
  if new.odds < 1 then
    new.odds := 1;                           -- zaokrąglenie
  end if;
  new.status := 'open';
  return new;
end $$;
