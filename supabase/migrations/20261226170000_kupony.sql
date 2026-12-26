-- Kupony łączone: kilka typów, jedna stawka 1 pkt. Edycja całego kuponu do 10 minut przed pierwszym meczem.
drop trigger guard_pick on liga.picks;
drop trigger guard_pick_delete on liga.picks;
drop function liga.guard_pick();
drop function liga.guard_pick_delete();

create table liga.coupons (
  id uuid primary key default gen_random_uuid(),
  player_id uuid not null references liga.players(id) on delete cascade,
  signature text not null,                   -- posortowane typy; blokuje dwa identyczne kupony
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  status text not null default 'open' check (status in ('open', 'won', 'lost', 'void')),
  profit numeric(14, 2),
  unique (player_id, signature)
);
alter table liga.coupons enable row level security;

-- dotychczasowe typy stają się kuponami z jednym typem
alter table liga.picks add column coupon_id uuid;
update liga.picks set coupon_id = gen_random_uuid();
insert into liga.coupons (id, player_id, signature, created_at, updated_at, status, profit)
  select coupon_id, player_id, match_id || ':' || sel, created_at, updated_at, status, profit from liga.picks;
alter table liga.picks alter column coupon_id set not null,
  add foreign key (coupon_id) references liga.coupons(id) on delete cascade,
  drop column market, drop column player_id, drop column profit, drop column created_at, drop column updated_at,
  add unique (coupon_id, match_id);

create function liga.editable(coupon uuid) returns boolean language sql volatile set search_path = '' as $$
  select not exists (select 1 from liga.picks p join liga.matches m on m.id = p.match_id
                     where p.coupon_id = coupon
                       and (m.status <> 'open' or m.kickoff - interval '10 minutes' <= clock_timestamp()));
$$;

create function liga.guard_coupon() returns trigger language plpgsql set search_path = '' as $$
begin
  if tg_op = 'DELETE' then
    if exists (select 1 from liga.players where id = old.player_id)  -- inaczej: kaskada po usunięciu konta
       and (old.status <> 'open' or not liga.editable(old.id)) then
      raise exception 'edycja kuponu jest zamknięta' using errcode = 'LG001';
    end if;
    return old;
  end if;
  if old.status <> 'open' or new.player_id <> old.player_id or new.created_at <> old.created_at then
    raise exception 'tego kuponu nie można zmienić' using errcode = 'LG002';
  end if;
  if (new.signature <> old.signature or new.updated_at <> old.updated_at) and not liga.editable(old.id) then
    raise exception 'edycja kuponu jest zamknięta' using errcode = 'LG001';
  end if;
  return new;
end $$;
create trigger guard_coupon before update or delete on liga.coupons
  for each row execute function liga.guard_coupon();

create function liga.guard_pick() returns trigger language plpgsql set search_path = '' as $$
declare
  c liga.coupons;
  m liga.matches;
  margin interval := interval '0';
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
  new.odds := (m.odds ->> new.sel)::numeric; -- kurs zawsze z bazy, nigdy od użytkownika
  new.status := 'open';
  return new;
end $$;
create trigger guard_pick before insert or update or delete on liga.picks
  for each row execute function liga.guard_pick();
