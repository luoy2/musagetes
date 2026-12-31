-- PostHog is told which first steps an account reaches, each once. It is told a number that is made here by chance: nothing of the account is in it, and only this table says whose it is. The table goes with the account.
create table counted (
  person_id uuid primary key references person on delete cascade,
  number    uuid not null unique default gen_random_uuid(),
  steps     text[] not null default '{}' check (steps <@ '{signed up,connected an agent,received something,answered it,spoke over a report}')
);
alter table counted enable row level security;                                -- no rule and no right: the service comes to it by first_time alone

-- The number of me(), if this step is the first of its kind, else nothing. Who was here before anybody counted has done the first five at some time, nobody knows when: they are not told as new.
create function first_time(step text) returns uuid language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare n uuid;
begin
  insert into counted (person_id, steps) select id, case when created_at > clock_timestamp() - interval '10 min' then '{}' else '{signed up,connected an agent,received something,answered it,spoke over a report}'::text[] end from person where id = me() on conflict do nothing;
  update counted set steps = steps || step where person_id = me() and step <> all (steps) returning number into n;
  return n;
end $$;
revoke all on function first_time from public; grant execute on function first_time to musagetes_app;
