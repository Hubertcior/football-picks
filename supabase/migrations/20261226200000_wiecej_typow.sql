-- Dodatkowe typy: linie goli 0.5-5.5, obie strzelą, podwójna szansa. Istniejące kupony bez zmian.
alter table liga.picks drop constraint picks_sel_check;
alter table liga.picks add constraint picks_sel_check check (sel in ('h', 'd', 'a', 'o', 'u', 'hd', 'da', 'ha', 'by', 'bn',
  'o05', 'u05', 'o15', 'u15', 'o35', 'u35', 'o45', 'u45', 'o55', 'u55'));
