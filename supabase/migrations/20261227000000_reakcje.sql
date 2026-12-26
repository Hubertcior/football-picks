-- Reakcje emotkami na kupony i bitwy: jedna na gracza, można ją zmienić albo cofnąć.
create table liga.reactions (
  id bigint generated always as identity primary key,
  player_id uuid not null references liga.players(id) on delete cascade,
  coupon_id uuid references liga.coupons(id) on delete cascade,
  battle_id uuid references liga.battles(id) on delete cascade,
  emoji text not null check (emoji in ('🔥', '👏', '😂', '😮', '🤞')),
  created_at timestamptz not null default now(),
  check (num_nonnulls(coupon_id, battle_id) = 1),
  unique (coupon_id, player_id),
  unique (battle_id, player_id)
);
create index reactions_player on liga.reactions (player_id);
alter table liga.reactions enable row level security;
