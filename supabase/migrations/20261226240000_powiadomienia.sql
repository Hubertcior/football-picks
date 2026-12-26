-- Powiadomienia: urządzenia, na których gracz je włączył. Adres wysyłki i klucze wydaje przeglądarka.
create table liga.devices (
  endpoint text primary key check (length(endpoint) <= 1000),
  player_id uuid not null references liga.players(id) on delete cascade,
  p256dh text not null,
  auth text not null,
  created_at timestamptz not null default now()
);
create index devices_player on liga.devices (player_id);
alter table liga.devices enable row level security;

-- Wygrana czeka na poranny przebieg, bo kupony rozliczają się w nocy. O dotychczasowych nie przypominamy.
-- Osobna tabela, bo rozliczonego kuponu nie wolno już zmieniać.
create table liga.win_notices (
  coupon_id uuid primary key references liga.coupons(id) on delete cascade,
  created_at timestamptz not null default now()
);
insert into liga.win_notices (coupon_id) select id from liga.coupons where status = 'won';
alter table liga.win_notices enable row level security;
