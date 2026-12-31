-- Speech is counted apart for whoever has the larger allowance, so that neither uses up what the other may. The totals stay what they were: the program before this step counts on, and all it counts is of the ordinary one.
create function pays() returns boolean language sql stable set search_path = musagetes, pg_temp as     -- the one place that says whether me() has the larger allowance. Nobody does here: what is built upon this can say otherwise
$$ select false $$;
revoke all on function pays from public; grant execute on function pays to musagetes_app;
alter table recording add column if not exists paid boolean not null default false;         -- whoever had it when they began to speak is counted as that to the end of it
alter table recording alter column paid set default pays();
alter table used add column if not exists paid bigint not null default 0;                  -- so many of the bytes in `sound` came from such recordings
alter table used_before add column if not exists paid bigint not null default 0;
create or replace function keep_sum() returns trigger language plpgsql security definer set search_path = musagetes, pg_temp as $$ begin
  delete from used_before where day < current_date;
  insert into used_before values (old.day, old.sound, old.paid) on conflict (day) do update set sound = used_before.sound + excluded.sound, paid = used_before.paid + excluded.paid; return null; end $$;
create function sound_today(larger boolean) returns bigint language sql stable security definer set search_path = musagetes, pg_temp as     -- of all who have it, or of all who do not; nothing about anybody
$$ select coalesce(sum(case when larger then paid else sound - paid end), 0)::bigint from (select sound, paid from used where day = current_date union all select sound, paid from used_before where day = current_date) t $$;
revoke all on function sound_today(boolean) from public; grant execute on function sound_today(boolean) to musagetes_app;
