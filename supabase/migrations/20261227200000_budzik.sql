-- Budzik wyników: harmonogram GitHuba potrafi spóźnić się o kilka godzin, więc sprawdzenie wyników zleca mu baza.
-- Token (tylko Actions: write w tym repozytorium) leży w Supabase Vault pod nazwą github_actions. Bez niego nic się nie dzieje.
create function liga.wake_results() returns boolean language plpgsql set search_path = '' as $$
declare
  token text;
begin
  -- 110 minut to MATCH_MINUTES z picks/config.py; po 5 godzinach mecz zostawiamy zwykłemu harmonogramowi.
  -- W nocy cisza, bo ten tryb wysyła graczom powiadomienia.
  if extract(hour from now() at time zone 'Europe/Warsaw') < 8 or not exists (
    select 1 from liga.matches where status = 'open' and kickoff between now() - interval '5 hours' and now() - interval '110 minutes'
  ) then
    return false;
  end if;
  select decrypted_secret into token from vault.decrypted_secrets where name = 'github_actions';
  if token is null then
    return false;
  end if;
  perform net.http_post(
    url := 'https://api.github.com/repos/Hubertcior/football-picks/actions/workflows/daily.yml/dispatches',
    body := '{"ref": "main", "inputs": {"tryb": "live"}}'::jsonb,
    headers := jsonb_build_object('Authorization', 'Bearer ' || token, 'Accept', 'application/vnd.github+json',
                                  'Content-Type', 'application/json', 'User-Agent', 'football-picks'));
  return true;
end $$;
revoke all on function liga.wake_results() from public;

-- Zwykły Postgres w testach nie ma tych rozszerzeń.
do $$
begin
  if (select count(*) from pg_available_extensions where name in ('pg_cron', 'pg_net')) = 2 then
    create extension if not exists pg_net with schema extensions;
    create extension if not exists pg_cron;
    perform cron.schedule('budzik-wynikow', '*/20 * * * *', 'select liga.wake_results()');
  end if;
end $$;
