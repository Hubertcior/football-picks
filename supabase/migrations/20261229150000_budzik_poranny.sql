-- Poranny budzik typów: harmonogram GitHuba spóźnia się o godziny, więc o 7:00 przebieg `run` zleca baza.
-- Ten sam token co w budziku wyników (Supabase Vault, github_actions). Bez niego nic się nie dzieje.
create function liga.wake_picks() returns boolean language plpgsql set search_path = '' as $$
declare
  token text;
begin
  -- pg_cron liczy w UTC: budzimy o 5:00 i 6:00, a przechodzi tylko ta, która w Polsce jest siódmą (lato/zima).
  if extract(hour from now() at time zone 'Europe/Warsaw') <> 7 then
    return false;
  end if;
  select decrypted_secret into token from vault.decrypted_secrets where name = 'github_actions';
  if token is null then
    return false;
  end if;
  perform net.http_post(
    url := 'https://api.github.com/repos/Hubertcior/football-picks/actions/workflows/daily.yml/dispatches',
    body := '{"ref": "main", "inputs": {"tryb": "run"}}'::jsonb,
    headers := jsonb_build_object('Authorization', 'Bearer ' || token, 'Accept', 'application/vnd.github+json',
                                  'Content-Type', 'application/json', 'User-Agent', 'football-picks'));
  return true;
end $$;
revoke all on function liga.wake_picks() from public;

-- Zwykły Postgres w testach nie ma tych rozszerzeń.
do $$
begin
  if (select count(*) from pg_available_extensions where name in ('pg_cron', 'pg_net')) = 2 then
    perform cron.schedule('budzik-poranny', '0 5,6 * * *', 'select liga.wake_picks()');
  end if;
end $$;
