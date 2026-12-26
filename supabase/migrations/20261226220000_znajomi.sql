-- Znajomi: zaproszenie od from_id do to_id, ważne jako znajomość dopiero po przyjęciu.
create table liga.friends (
  from_id uuid not null references liga.players(id) on delete cascade,
  to_id uuid not null references liga.players(id) on delete cascade,
  created_at timestamptz not null default now(),
  accepted_at timestamptz,
  primary key (from_id, to_id),
  check (from_id <> to_id)
);
-- jedna para to jeden wiersz, niezależnie od tego, kto zaprosił
create unique index friends_pair on liga.friends (least(from_id, to_id), greatest(from_id, to_id));
create index friends_to on liga.friends (to_id);
alter table liga.friends enable row level security;
