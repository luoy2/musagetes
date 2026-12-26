-- Somebody deletes their account. All that is theirs goes with the row in person; what was paid for today stays in the sum of everybody together,
-- or who deletes and signs up again would begin anew at the limit for all. A day and a number, and nothing about whom.
create table used_before (
  day   date primary key,
  sound bigint not null
);
alter table used_before enable row level security;
create function keep_sum() returns trigger language plpgsql security definer set search_path = musagetes, pg_temp as $$ begin
  delete from used_before where day < current_date;
  insert into used_before values (old.day, old.sound) on conflict (day) do update set sound = used_before.sound + excluded.sound; return null; end $$;
create trigger keep_sum after delete on used for each row when (old.day >= current_date and old.sound > 0) execute function keep_sum();
create or replace function sound_today() returns bigint language sql stable security definer set search_path = musagetes, pg_temp as     -- of everybody together, and nothing about anybody
$$ select (coalesce((select sum(sound) from used where day = current_date), 0) + coalesce((select sound from used_before where day = current_date), 0))::bigint $$;
revoke all on function keep_sum from public;
