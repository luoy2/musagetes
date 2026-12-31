-- Whoever runs the service tells everybody who has an account something. It is written once and belongs to nobody; of a person there is only the mark that they were told, or have opened it.
-- So it is no to-do: no session sent it, no letter comes of it, and it counts in no limit.
create table announcement (
  id      text primary key default replace(gen_random_uuid()::text, '-', ''),
  title   jsonb not null check (title ?& '{zh,en}'),
  page    text not null,                                                      -- both languages in one page; the service shows the one that is asked for
  words   text not null,                                                      -- what a search finds
  until   timestamptz,                                                        -- who registers after this is not shown it any more. Null: it is in force until another takes its place
  instead text unique references announcement,                                -- the one whose place it takes: each has one successor at most
  digest  bytea not null unique,                                              -- the same call again is the same announcement
  at      timestamptz not null default clock_timestamp()
);
create table announced (
  person_id uuid not null references person on delete cascade, announcement_id text not null references announcement,
  told_at   timestamptz, opened_at timestamptz,
  primary key (person_id, announcement_id)
);
alter table announcement enable row level security; create policy everybody on announcement for select using (true); create policy ours on announcement for insert with check (true);
alter table announced enable row level security; create policy own on announced using (person_id = (select me())) with check (person_id = (select me()));
grant select, insert on announcement to musagetes_app;                        -- no update, no delete: once sent it stands
grant select, insert, update (opened_at) on announced to musagetes_app;

-- What still waits for whom: for all who were there when it was sent, and of the others for who came while it is in force.
create view unopened with (security_invoker = true) as
  select p.id as person_id, n.id, n.title, n.at, p.created_at < n.at as there, m.told_at from announcement n cross join person p left join announced m on m.person_id = p.id and m.announcement_id = n.id
  where m.opened_at is null and not exists (select from announcement x where x.instead = n.id) and (p.created_at < n.at or n.until is null or p.created_at < n.until);
grant select on unopened to musagetes_app;

create function people() returns bigint language sql stable security definer set search_path = musagetes, pg_temp as $$ select count(*) from person $$;          -- a number, and nothing about anybody
-- One person whose phones have not been told, and from now on they have: it is told once, also when that fails. After a day nobody is told any more: it waits in the app, and who turns notifications on later is there already.
create function tell_one() returns table (person_id uuid, id text, title jsonb) language sql security definer set search_path = musagetes, pg_temp as $$
  with m as (insert into announced (person_id, announcement_id, told_at) select u.person_id, u.id, clock_timestamp() from unopened u
      where u.there and u.told_at is null and u.at > clock_timestamp() - interval '1 day' and exists (select from credential c where c.person_id = u.person_id and c.push is not null and c.revoked_at is null) limit 1
    on conflict do nothing returning announced.person_id, announcement_id)
  select m.person_id, n.id, n.title from m join announcement n on n.id = m.announcement_id $$;
revoke all on function people, tell_one from public; grant execute on function people, tell_one to musagetes_app;
