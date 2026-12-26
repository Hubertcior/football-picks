-- Usunięcie gracza kasuje też jego typy z rozpoczętych meczów. Pojedynczych typów nadal nie da się usunąć.
alter table liga.invites drop constraint invites_used_by_fkey, drop constraint invites_created_by_fkey,
  add constraint invites_used_by_fkey foreign key (used_by) references liga.players(id) on delete set null,
  add constraint invites_created_by_fkey foreign key (created_by) references liga.players(id) on delete set null;

drop trigger guard_pick on liga.picks;
create trigger guard_pick before insert or update on liga.picks
  for each row execute function liga.guard_pick();
create function liga.guard_pick_delete() returns trigger language plpgsql set search_path = '' as $$
begin
  if not exists (select 1 from liga.players where id = old.player_id) then
    return old;                              -- kaskada po usunięciu konta
  end if;
  if exists (select 1 from liga.matches where id = old.match_id and (status <> 'open' or kickoff <= clock_timestamp())) then
    raise exception 'mecz już się rozpoczął' using errcode = 'LG001';
  end if;
  return old;
end $$;
create trigger guard_pick_delete before delete on liga.picks
  for each row execute function liga.guard_pick_delete();
