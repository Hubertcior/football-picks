-- Typy na kartki (k), rzuty rożne (r) i faule (f), np. ko45 = powyżej 4,5 kartki. Istniejące kupony bez zmian.
alter table liga.picks drop constraint picks_sel_check;
alter table liga.picks add constraint picks_sel_check check (sel in ('h', 'd', 'a', 'o', 'u', 'hd', 'da', 'ha', 'by', 'bn',
  'o05', 'u05', 'o15', 'u15', 'o35', 'u35', 'o45', 'u45', 'o55', 'u55') or sel ~ '^[krf][ou][0-9]{2,3}$');
alter table liga.matches add column stats jsonb;  -- {"k": 5, "r": 9, "f": 24}; przychodzi później niż wynik

-- Jednorazowe linki do ustawienia nowego hasła. Tworzy je administrator ligi.
create table liga.resets (
  code_hash text primary key,                -- samego kodu nie przechowujemy
  player_id uuid not null references liga.players(id) on delete cascade,
  expires_at timestamptz not null default now() + interval '24 hours',
  used_at timestamptz
);
alter table liga.resets enable row level security;
