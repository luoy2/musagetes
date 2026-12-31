-- A number for the line that the service writes once an hour, and nothing about anybody.
-- The program before this step runs with it.

-- The questions and reports whose newest answer could be fetched for an hour and was not. After a day it is left out: that agent is not coming back, and it has been told. The account for reviewers has no agent that stays.
create function lying() returns bigint language sql stable security definer set search_path = musagetes, pg_temp as $$
  select count(*) from message m join person p on p.id = m.person_id where m.by = 'person' and m.todo_id is not null and m.read_at is null and m.replaced_by is null and m.aside_at is null and p.issuer is distinct from 'review'
    and coalesce(m.told_at, m.at) between now() - interval '1 day' and now() - interval '1 hour'
    and not exists (select from message n where n.todo_id = m.todo_id and n.by = 'person' and n.act > m.act and n.replaced_by is null and n.aside_at is null) $$;

revoke all on function lying from public;
grant execute on function lying to musagetes_app;
