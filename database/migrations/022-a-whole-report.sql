-- Where speech is used up they type over a report that they have open. It goes the way of a tap: a minute, and it can be taken back. It is a remark and never an approval. On a page that was never opened nobody can have remarked anything, so there it stays as it was.
-- The function of step 012 anew, one condition in it; the program before this step runs with it.
create or replace function set_rows(t text, rows jsonb, request text default null, seen bigint default null, said jsonb default null, edits jsonb default null) returns bigint language plpgsql set search_path = musagetes, pg_temp as $$
declare d todo; k text; v jsonb; i item; a act; before bigint;
begin
  perform hold_me(); select * into d from todo where id = t;
  if not found then perform refuse('no such to-do', 'MU404'); end if;
  before := done_before(request, 'set', t); if before is not null then return before; end if;
  if d.stage in ('working', 'failed') then perform refuse('changed'); end if;
  for k, v in select key, nullif(value, 'null') from jsonb_each(rows) loop
    select * into i from item where todo_id = t and id = k;
    if found and i.seq > seen and (select credential_id from act where person_id = me() and seq = i.seq) is distinct from my_device() then perform refuse('changed'); end if;
    if v->>'kind' = 'approve' and k <> 'tap' and i.source is distinct from 'summary' then perform refuse('an approval is a tap', 'MU400'); end if;
    if d.stage = 'ready' then
      if i.id is not null and (i.sent is not null or i.source = 'tap') or i.id is null and k not like 'note-%' then perform refuse('changed'); end if;
    elsif d.kind = 'questions' and i.source = 'question' then
      if v->>'choice' is not null and not exists (select from jsonb_array_elements(coalesce(nullif(i.said->'options', 'null'), '[]')) o where o->>'label' = v->>'choice') then perform refuse('unknown choice', 'MU400'); end if;
    elsif d.kind = 'report' and k = 'tap' then
      if v->>'kind' = 'approve' and v->>'target' is distinct from d.approve or v->>'kind' not in ('approve', 'none') and (v->>'kind' <> 'note' or i.sent is null and i.stands is null) then perform refuse('no such verdict', 'MU400'); end if;       -- a verdict can be changed into words, also while it waits
      if d.stage = 'done' and i.sent is null and i.stands is null then perform refuse('changed'); end if;
    elsif k like 'note-%' then
      if d.letter_id is null and d.leaves_at is null and (d.kind = 'questions' or d.stage <> 'open' or d.opened_at is null and not exists (select from act where todo_id = t and by = 'person' and (kind = 'send' or kind = 'set' and body ? 'hold'))) then perform refuse('changed'); end if;
    elsif i.id is null then perform refuse('no such row', 'MU404');
    elsif i.sent is null and i.stands is null then perform refuse('changed');              -- one that was put back after it had left stands and is told within the minute
    end if;
  end loop;
  a := note('set', 'person', t, null, present(jsonb_build_object('hold', case when d.stage <> 'ready' then 60 end, 'said', said, 'edits', edits, 'was', case when d.stage <> 'ready' then
    (select jsonb_object_agg(r, jsonb_build_object('stands', x.stands, 'edit', x.edit)) from jsonb_object_keys(rows) r left join item x on x.todo_id = t and x.id = r) end)) || jsonb_build_object('rows', rows), request);
  if d.stage <> 'ready' then perform gather(d.session); end if;
  return a.seq;
end $$;

-- One report goes for good, because its person has no more room: the report, what was said and written about it, its sound and pictures, and every letter. For six seconds it can be taken back; so long it stays where it is and only its room counts as free.
alter table todo add column drop_at timestamptz; create index on todo (drop_at) where drop_at is not null;
-- What is left of it: that there was one, for the session that sent it and may still ask. Nothing of what it said.
create table removed (
  todo_id   text primary key, person_id uuid not null references person on delete cascade,
  session   text not null, letters text[] not null,                           -- who sent it, and the numbers of the letters about it
  added_at  timestamptz not null, at timestamptz not null default clock_timestamp(),
  heard_at  timestamptz                                                       -- since when the session knows
);
create index on removed (person_id);
alter table removed enable row level security; create policy own on removed using (person_id = (select me())) with check (person_id = (select me()));
grant select, update (heard_at) on removed to musagetes_app;
-- Whoever takes a session over asks in its place, here as for everything else (succeed).
create function removed_follows() returns trigger language plpgsql security definer set search_path = musagetes, pg_temp as $$ begin update removed set session = new.heir where person_id = new.person_id and session = new.id; return null; end $$;
create trigger removed_follows after update of heir on session for each row when (new.heir is not null) execute function removed_follows();
alter table erased drop constraint erased_what_check, add constraint erased_what_check check (what in ('person', 'item', 'recording', 'part', 'credential', 'back', 'read', 'aside', 'keys', 'todo'));          -- todo: a whole report
alter table message drop constraint message_check, drop constraint message_check1,
  add constraint message_check check (case by when 'person' then act is not null and from_session is null and to_session is not null and expires_at is null
                 when 'service' then act is null and from_session is null and to_session is not null and (todo_id is not null or body ?| '{moved_to,removed}') and expires_at is not null
                 else act is null and from_session is not null and todo_id is null and (expires_at is null) = (to_session is null) end),
  add constraint message_check1 check (case by when 'person' then jsonb_array_length(coalesce(body->'rows', '[]')) + jsonb_array_length(coalesce(body->'withdrawn', '[]')) > 0 or coalesce(body->>'text', '') <> ''
                 when 'service' then body ?| '{recording,moved_to,removed}' and not body ? 'rows'
                 else body = jsonb_build_object('text', body->>'text') end);          -- as before, and one kind more of what the service itself says: removed

create function stored() returns bigint language sql stable set search_path = musagetes, pg_temp as $$          -- the bytes that count for me(), now
  select coalesce(sum(bytes), 0)::bigint from file f where person_id = me() and (drop_at is null or drop_at > clock_timestamp())
    and key not in (select k from todo t left join recording r on r.todo_id = t.id, unnest(array[t.file, r.file, r.film]) k where t.person_id = me() and t.drop_at is not null and k is not null) $$;
-- The three that take the most room, with their sound: that is what comes free.
create function largest() returns table (id text, title text, bytes bigint) language sql stable set search_path = musagetes, pg_temp as $$
  select t.id, t.title, b.n from todo t, lateral (select sum(f.bytes)::bigint as n from file f where f.key = t.file or f.key in (select unnest(array[r.file, r.film]) from recording r where r.todo_id = t.id)) b
    where t.person_id = me() and t.kind = 'report' and t.drop_at is null and b.n > 0 order by b.n desc, t.id limit 3 $$;
create function drop_report(t text) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$ begin
  perform hold_me(); update todo set drop_at = clock_timestamp() + interval '6 s' where id = t and person_id = me() and kind = 'report' and drop_at is null;
  if not found and not exists (select from todo where id = t and person_id = me() and drop_at is not null) and not exists (select from removed where todo_id = t and person_id = me()) then perform refuse('no such report', 'MU404'); end if;
end $$;
create function keep_report(t text) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$ begin
  perform hold_me(); update todo set drop_at = null where id = t and person_id = me() and drop_at > clock_timestamp();
  if not found and not exists (select from todo where id = t and person_id = me() and drop_at is null) then perform refuse('it is gone'); end if;
end $$;
create function to_drop() returns table (person_id uuid, id text) language sql stable security definer set search_path = musagetes, pg_temp as $$ select person_id, id from todo where drop_at <= clock_timestamp() order by drop_at limit 100 $$;
-- All of it at once. The recordings first, as in every place that takes several locks; the files follow by their triggers, and the backup by `dropped`.
create function away(d todo) returns void language plpgsql set search_path = musagetes, pg_temp as $$ begin
  perform from recording where person_id = d.person_id and (todo_id = d.id or device->>'about' = d.id) order by id for update;
  insert into removed (todo_id, person_id, session, letters, added_at) values (d.id, d.person_id, d.session, array(select id from message where todo_id = d.id and by = 'person'), d.added_at) on conflict do nothing;
  insert into erased values ('todo', d.id) on conflict do nothing;
  delete from recording where person_id = d.person_id and todo_id is null and device->>'about' = d.id;          -- words for a field over it
  delete from todo where id = d.id;
end $$;
create function drop_now(t text) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare d todo; waits boolean;
begin
  perform hold_me(); select * into d from todo where id = t and person_id = me() and drop_at <= clock_timestamp(); if not found then return; end if;
  -- Does its session still wait for something about it, or has it heard words that were not sent yet? Then it is told that there will be none. One that has read the last letter knows all there was.
  waits := coalesce((select read_at is null and aside_at is null from message where todo_id = t and by = 'person' order by act desc limit 1), not d.final and d.stage <> 'done')
    or exists (select from message where todo_id = t and by = 'service' and body ? 'live' and read_at is not null);
  perform away(d);
  if waits then insert into message (person_id, by, to_session, title, body, announce_at, expires_at) values (me(), 'service', d.session, 'removed', jsonb_build_object('removed', d.id), clock_timestamp(), clock_timestamp() + interval '30 days'); end if;
end $$;
revoke all on function removed_follows, stored, largest, drop_report, keep_report, to_drop, away, drop_now from public; grant execute on function stored, largest, drop_report, keep_report, to_drop, drop_now to musagetes_app;

-- A restore, as in steps 010 and 018, and new: the reports.
alter function erased_here() rename to erased_words; alter function erase_again(jsonb) rename to erase_sentences;
create function erased_here() returns jsonb language sql stable set search_path = musagetes, pg_temp as $$
  select erased_words() || jsonb_build_object('reports', (select coalesce(jsonb_agg(id), '[]') from (select key from erased where what = 'todo' union select id from todo where drop_at is not null) x (id))) $$;
create function erase_again(gone jsonb default '{}') returns jsonb language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare d todo; reports int := 0;
begin
  -- A whole report first: nothing of it is looked at any more. No session is told, it was told there; whoever asks gets the answer. A wish that only the copy has was taken back.
  insert into erased select 'todo', v from jsonb_array_elements_text(gone->'reports') v on conflict do nothing; update todo set drop_at = null where drop_at is not null;
  for d in select t.* from todo t join erased e on e.what = 'todo' and e.key = t.id loop perform away(d); reports := reports + 1; end loop;
  return erase_sentences(gone) || jsonb_build_object('reports', reports);
end $$;
create or replace function old_erased() returns void language sql security definer set search_path = musagetes, pg_temp as $$
  delete from erased where at < clock_timestamp() - interval '60 days'; delete from struck where at < clock_timestamp() - interval '60 days'; delete from removed where at < clock_timestamp() - interval '60 days' $$;
revoke all on function erased_here, erase_again from public;
