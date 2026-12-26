-- Ulubiona drużyna gracza: jej koszulka jest zdjęciem profilowym. Listy klubów pilnuje serwer (liga/clubs.py).
alter table liga.players add column club text check (club <> '' and length(club) <= 40);
