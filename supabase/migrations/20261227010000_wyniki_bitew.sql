-- Bitwy, o których wyniku gracze już wiedzą. O dotychczasowych nie przypominamy.
create table liga.battle_notices (
  battle_id uuid primary key references liga.battles(id) on delete cascade,
  created_at timestamptz not null default now()
);
insert into liga.battle_notices (battle_id)
  select b.id from liga.battles b join liga.matches m on m.id = b.match_id where m.status <> 'open';
alter table liga.battle_notices enable row level security;
