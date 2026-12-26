-- What the person deleted before it was ever sent goes for good: its words from every table, its seconds from the sound. Ten minutes after the last change to that to-do,
-- when nothing can be taken back any more. A row that ever stood in a letter stays: the agent may have read it. A letter that has left is not touched.
alter table item add column wiped timestamptz;                                -- when its words went. 'epoch': deleted before this step, and left as it is. A date that every program can read
alter table recording
  add column wipe boolean not null default false,                             -- something of it was thrown away that never became a row
  add column shut boolean not null default false,                             -- its words are gone from here, so no more sound can be taken
  add column hush nummultirange,                                              -- the seconds that stay; a worker makes the rest silent. null: nothing to do
  add column hush_tries integer not null default 0,
  add column passed integer not null default 0;                               -- up to this piece somebody has gone on over a hole. What comes from before it is listened to with all the rest, from the start
update item set wiped = 'epoch' where stands is null and sent is null and source <> 'question';                              -- all of it, whatever the rest of its to-do is waiting for
-- `used` is what a finished work has listened to, or what the person has thrown away. Until this step a failure counted as well, and what had come late was never made into rows.
update recording r set used = coalesce((select (a.body->>'used')::int4multirange from act a where a.recording_id = r.id and a.kind = 'heard' order by a.seq desc limit 1), '{}') where status = 'failed';
create or replace function fold(a act) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare open_left boolean;
begin
  case a.kind
  when 'opened' then update todo set opened_at = coalesce(opened_at, a.at) where id = a.todo_id;
  when 'set' then
    insert into item (todo_id, person_id, id, source, said)                   -- a row the person typed, or their tap
      select a.todo_id, a.person_id, k, case when k like 'note-%' then 'typed' else 'tap' end, coalesce(a.body->'said'->k, '{}')
      from jsonb_object_keys(a.body->'rows') k where k like 'note-%' or k = 'tap' or k like 'none-%'
      on conflict (todo_id, id) do nothing;
    update item i set stands = nullif(r.value, 'null'), edit = coalesce(a.body->'edits'->i.id, i.edit), seq = a.seq from jsonb_each(a.body->'rows') r where i.todo_id = a.todo_id and i.id = r.key;
    update todo set page = a.seq, silent = false, leaves_at = case when a.body ? 'hold'
      and exists (select from item where todo_id = a.todo_id and stands is distinct from sent) then a.at + make_interval(secs => (a.body->>'hold')::float) end
    where id = a.todo_id;
  when 'back' then
    update item set stands = sent, seq = a.seq where todo_id = a.todo_id and a.body->'ids' ? id;
    update todo set page = a.seq, leaves_at = case when exists (select from item where todo_id = a.todo_id and stands is distinct from sent) then leaves_at end
    where id = a.todo_id;
  when 'stopped' then                                                         -- rows of an earlier reading stay as the person left them
    update recording set status = 'stopped', error = null where id = a.recording_id;
    update todo set stage = 'working', silent = false, page = a.seq, notify_at = null where id = a.todo_id;
  when 'discarded' then update recording set status = 'discarded', unsent = false where id = a.recording_id;
  when 'heard' then
    insert into item (todo_id, person_id, id, source, recording_id, said, stands, seq)
      select a.todo_id, a.person_id, r.value->>'id', 'spoken', a.recording_id, r.value->'said', r.value->'stands', a.seq from jsonb_array_elements(a.body->'rows') with ordinality r order by r.ordinality;
    update recording set unsent = unsent or a.body->'rows' <> '[]', status = case when unsent or a.body->'rows' <> '[]' then 'heard' else 'silent' end, sound_by = null,
      used = (a.body->>'used')::int4multirange, covered = covered + (a.body->>'covered')::nummultirange where id = a.recording_id;
    perform settle(a.todo_id, a);
  when 'failed' then
    update recording set status = 'failed', sound_by = null, error = a.body->>'error' where id = a.recording_id;             -- body.used: what was there and has been tried. Nobody has understood it, so it is not used
    perform settle(a.todo_id, a);
  when 'retry' then
    update recording set status = 'stopped', error = null where todo_id = a.todo_id and a.body->'recordings' ? id;
    perform settle(a.todo_id, a);
  when 'drop' then                                                            -- what could not be read, or else everything said
    if exists (select from recording where todo_id = a.todo_id and status = 'failed') then
      update recording set used = coalesce((a.body->'used'->>id)::int4multirange, used), status = case when unsent then 'heard' when not isempty(covered) then 'sent' else 'discarded' end where todo_id = a.todo_id and status = 'failed';      -- what was read before stays
    else
      update recording r set unsent = false, status = case when exists (select from item where recording_id = r.id and sent is not null) then 'sent' else 'discarded' end
        where todo_id = a.todo_id and status = 'heard';                       -- sent: a letter rests on what was said before
      update item set stands = null, seq = a.seq where todo_id = a.todo_id and sent is null;
    end if;
    perform settle(a.todo_id, a);
  when 'left' then
    update item set sent = stands, letter_id = a.body->>'letter' where todo_id = a.todo_id and a.body->'rows' ? id;
    update item set sent = null, letter_id = null where todo_id = a.todo_id and a.body->'withdrawn' ? id;
    update recording set status = 'sent', unsent = false where todo_id = a.todo_id and status in ('heard', 'silent');      -- silent: this letter has said what is missing of it
    select exists (select from item where todo_id = a.todo_id and source = 'question' and sent is null) into open_left;
    update todo set stage = case when open_left or nullif(a.body->'letter', 'null') is null then 'open' else 'done' end,          -- without a letter: nobody was told anything
      leaves_at = null, letter_id = a.body->>'letter' where id = a.todo_id;
  when 'imported' then                                                        -- without a stage: only a letter was brought over
    if not a.body ? 'stage' then return; end if;
    update todo set stage = a.body->>'stage', letter_id = a.body->>'letter', opened_at = (a.body->>'opened')::timestamptz,
      leaves_at = (a.body->>'leaves_at')::timestamptz, silent = coalesce((a.body->>'silent')::boolean, false), page = a.seq where id = a.todo_id;
    update item i set stands = nullif(r.value->'stands', 'null'), sent = nullif(r.value->'sent', 'null'), edit = nullif(r.value->'edit', 'null'), letter_id = r.value->>'letter', seq = a.seq
      from jsonb_each(a.body->'items') r where i.todo_id = a.todo_id and i.id = r.key;
    update recording x set status = r.value->>'status', unsent = coalesce((r.value->>'unsent')::boolean, r.value->>'status' = 'heard'), used = (r.value->>'used')::int4multirange, covered = (r.value->>'covered')::nummultirange
      from jsonb_each(a.body->'recordings') r where x.todo_id = a.todo_id and x.id = r.key;
  else null;                                                                  -- arrived, started, send, wrote, aside, moved: a fact without a consequence of its own
  end case;
end $$;
create or replace function claim(r text) returns recording language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording;
begin
  perform hold_me(); select * into d from recording where id = r for no key update;
  if d.work_at is null or d.run is not null and d.work_at > clock_timestamp() then return null; end if;
  d.tries := d.tries + (d.run is not null)::int;                              -- the one before died
  if d.status = 'stopped' and d.tries >= 3 then                               -- the speech service failed three times
    if d.todo_id is null then update recording set status = 'failed', work_at = null, run = null, sound_by = null where id = r; return null; end if;
    update recording set work_at = case when to_file(r) and d.used @> d.filed then clock_timestamp() end, run = null where id = r;
    perform note('failed', 'service', d.todo_id, r, jsonb_build_object('error', coalesce(d.error, 'gave up'), 'used', (select have from sound_of(r)))); return null;
  end if;
  update recording set run = gen_random_uuid(), work_at = clock_timestamp() + interval '15 s', tries = d.tries where id = r returning * into d;
  return d;
end $$;
-- read: the pieces this worker has listened to, and that is all that becomes `used`.
create or replace function said_all(r text, my_run uuid, read int4multirange, rows jsonb default '[]', filled nummultirange default null) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording; s record; c nummultirange := '{}'; x jsonb; made jsonb := '[]'; a numeric; b numeric; again jsonb;
begin
  perform hold_me(); select * into d from recording where id = r and run = my_run and status = 'stopped' for no key update;
  if not found then perform refuse('not yours any more'); end if;
  select * into s from sound_of(r);
  if not s.complete or not s.have <@ read then perform refuse('more sound came', 'MU425'); end if;
  if not read <@ s.have then perform refuse('nobody can have listened to what is not here', 'MU400'); end if;
  if d.todo_id is null then
    delete from piece where recording_id = r; update recording set status = 'heard', tail = '', run = null, work_at = null, sound_by = null where id = r; return 'heard';
  end if;
  if filled is null and lower(read - d.used) < upper(d.used) then perform refuse('sound came late: name its seconds', 'MU400'); end if;
  for x in select value from jsonb_array_elements(rows) with ordinality order by ordinality loop
    a := (x->'said'->>'start')::numeric; b := (x->'said'->>'end')::numeric;
    if coalesce(b <= a, true) then perform refuse('a row needs its seconds', 'MU400'); end if;
    if d.covered @> ((a + b) / 2) then
      if not coalesce(filled && numrange(a, b), false) or said_before(r, a, b, x->'said'->>'quote') then perform refuse('this was made into rows before', 'MU400'); end if;
      again := jsonb_build_object('again', (select coalesce(jsonb_agg(id order by n), '[]') from item where recording_id = r and (said->>'start')::numeric < b and (said->>'end')::numeric > a));
      x := jsonb_build_object('said', x->'said' || again, 'stands', x->'stands' || again);
    end if;
    made := made || x; c := c + nummultirange(numrange(a, b, '[]'));
  end loop;
  if exists (select from jsonb_array_elements(d.heard) w, lateral (select (w->>'start')::numeric, (w->>'end')::numeric) q (a, b)
             where not c @> ((q.a + q.b) / 2) and (not d.covered @> ((q.a + q.b) / 2) or filled && numrange(q.a, q.b) and not coalesce(said_before(r, q.a, q.b, w->>'text'), false)))
    then perform refuse('words without a row', 'MU400'); end if;
  if to_file(r) then update recording set work_at = clock_timestamp() + interval '15 s', tail = '' where id = r;               -- the same worker goes on with the file; if it dies, its lease ends and another one is asked
  else update recording set work_at = null, run = null, tail = '' where id = r; end if;
  perform note('heard', 'service', d.todo_id, r, jsonb_build_object('used', read, 'covered', c, 'rows',                       -- a new name for every try: what the person did to a row never lands on another one
    (select coalesce(jsonb_agg(value || jsonb_build_object('id', r || '.' || left(my_run::text, 6) || '.' || ordinality - 1) order by ordinality), '[]') from jsonb_array_elements(made) with ordinality)));
  perform end_live(r, true) from recording where id = r and status = 'silent';                        -- what an earlier try had passed on was not there
  return (select stage from todo where id = d.todo_id);
end $$;
-- A worker goes on over a hole, from piece a to piece b. False: something has come there meanwhile. Null: the recording is not its own any more.
create function over_hole(r text, my_run uuid, a int, b int) returns boolean language plpgsql set search_path = musagetes, pg_temp as $$
begin
  perform from recording where id = r and run = my_run for no key update; if not found then return null; end if;
  if (select have from sound_of(r)) && int4range(a, b) then return false; end if;
  update recording set passed = greatest(passed, b) where id = r; return true;
end $$;
create index on item (person_id) where stands is null and sent is null and wiped is null and source <> 'question';
create index on recording (person_id) where wipe;

create function stays_wiped() returns trigger language plpgsql set search_path = musagetes, pg_temp as $$ begin
  if old.wiped = 'epoch' then if new.stands is not null then new.wiped := null; end if;                                      -- put back once more: from now on it is a row like any other
  elsif old.source = 'tap' and new.stands->>'kind' in ('approve', 'none') and new.edit is null then new.wiped := null;        -- there is one verdict for each report, and it can be given again. What they had written in its place is gone
  elsif new.stands is not null or new.sent is not null or new.edit is not null or new.said <> old.said then perform refuse('changed'); end if;
  return new; end $$;
create trigger stays_wiped before update on item for each row when (old.wiped is not null) execute function stays_wiped();

-- The only place that says which rows are meant. Of a verdict only one that had been changed into words: the tap itself says nothing of theirs.
create function deleted_rows(who uuid default null) returns setof item language sql stable set search_path = musagetes, pg_temp as $$
  select i.* from item i where i.stands is null and i.sent is null and i.wiped is null and i.source <> 'question' and (who is null or i.person_id = who)
    and (i.source <> 'tap' or exists (select from act a where a.person_id = i.person_id and a.todo_id = i.todo_id and a.kind = 'set' and a.body->'rows'->i.id->>'kind' = 'note' and a.body->'rows'->i.id ? 'summary'))
    and not exists (select from message m where m.person_id = i.person_id and m.todo_id = i.todo_id and m.by = 'person'
      and (m.body->'rows' @> jsonb_build_array(jsonb_build_object('id', i.id)) or m.body->'withdrawn' @> jsonb_build_array(jsonb_build_object('id', i.id)))) $$;
-- What is due now, one line for each recording, and one without a recording for what was typed. It only looks, so it can be counted.
create function to_wipe(who uuid default null) returns table (person_id uuid, todo_id text, recording_id text) language sql stable security definer set search_path = musagetes, pg_temp as $$
  with x as (select i.person_id, i.todo_id, i.recording_id from deleted_rows(who) i union select r.person_id, r.todo_id, r.id from recording r where r.wipe and (who is null or r.person_id = who))
  select x.person_id, x.todo_id, x.recording_id from x join todo t on t.id = x.todo_id left join recording r on r.id = x.recording_id
  where t.stage in ('open', 'done') and t.leaves_at is null and not exists (select from act a where a.todo_id = t.id and a.at > clock_timestamp() - interval '10 min')
    and (r.id is null or r.run is null and r.work_at is null and r.status in ('heard', 'silent', 'sent', 'discarded')
      and (r.status = 'discarded' or r.sound_gone or r.sound_by is null and (select s.have <@ r.used                           -- what has come is listened to first, however old it is: the phone has thrown it away
          and (r.started_at < clock_timestamp() - interval '7 days' or r.expected is not null and isempty(s.missing)) from sound_of(r.id) s))) $$;          -- the phone may still have the rest; nobody waits longer than a week

-- An act without the words of these rows. What happened stays, and in what order, so the log still leads to the same state.
create function without_words(kind text, body jsonb, ids text[]) returns jsonb language sql immutable set search_path = musagetes, pg_temp as $$
  select case kind
    when 'heard' then body || jsonb_build_object('rows', (select coalesce(jsonb_agg(case when r->>'id' = any (ids)
      then jsonb_build_object('id', r->'id', 'said', present(jsonb_build_object('start', r->'said'->'start', 'end', r->'said'->'end')), 'stands', '{"kind": "note"}'::jsonb) else r end order by n), '[]') from jsonb_array_elements(body->'rows') with ordinality x (r, n)))
    when 'set' then body || present(jsonb_build_object(
      'rows', (select jsonb_object_agg(key, case when key = any (ids) and value <> 'null' and value->>'kind' <> 'none' and not (key = 'tap' and value->>'kind' = 'approve') then '{"kind": "note"}' else value end) from jsonb_each(body->'rows')),
      'said', (body->'said') - ids, 'edits', (body->'edits') - ids,
      'was', (select jsonb_object_agg(key, case when key = any (ids) then jsonb_build_object('stands', case when value->'stands' <> 'null' then '{"kind": "note"}'::jsonb end, 'edit', null) else value end) from jsonb_each(body->'was'))))
    when 'imported' then case when jsonb_typeof(body->'items') = 'object' then body || jsonb_build_object('items', (select coalesce(jsonb_object_agg(key, case when key = any (ids) then value - 'stands' - 'edit' else value end), '{}') from jsonb_each(body->'items'))) else body end          -- one for a letter has none
    else body end $$;

create or replace function throw_sound(r text) returns void language sql set search_path = musagetes, pg_temp as $$
  select from recording where id = r for update;                              -- first, so that what stands below sees the file that a worker has just put in place of another
  delete from piece where recording_id = r;
  update file set drop_at = clock_timestamp() where key in (select unnest(array[file, film]) from recording where id = r);
  update recording set file = null, filed = 0, film = null, sound_gone = true, run = null, work_at = null, sound_by = null, hush = null,
    heard = case when status = 'discarded' then '[]' else heard end, tail = '', tail_at = '[]', looks = case when status = 'discarded' then '{}' else looks end where id = r $$;

-- As the owner of the tables, for the program itself can change no act and no word that was said. It takes nothing from outside: whose rows, says me(), and which, deleted_rows.
-- t and r: only this line of to_wipe. The program takes each in a transaction of its own, so that one that fails holds up none of the others.
create function wipe_deleted(t text default null, r text default null) returns integer language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare x record; d recording; ids text[]; stay nummultirange; lost nummultirange; n int := 0;
begin
  perform hold_me();
  for x in select * from to_wipe(me()) w where t is null or w.todo_id = t and w.recording_id is not distinct from r loop
    if x.recording_id is not null then                                        -- a piece may be on its way in: it is there before this, or it finds the recording shut
      select * into d from recording where id = x.recording_id for update;
      continue when not exists (select from to_wipe(me()) w where w.recording_id = x.recording_id);
    end if;
    ids := array(select id from deleted_rows(me()) i where i.todo_id = x.todo_id and i.recording_id is not distinct from x.recording_id);
    update act a set body = without_words(a.kind, a.body, ids) where a.person_id = me() and a.todo_id = x.todo_id and a.kind in ('heard', 'set', 'imported') and cardinality(ids) > 0;
    update item set said = case when source = 'tap' then said else present(jsonb_build_object('start', said->'start', 'end', said->'end')) end, edit = null, wiped = clock_timestamp() where person_id = me() and todo_id = x.todo_id and id = any (ids);
    n := n + 1;
    if x.recording_id is null then continue; end if;
    -- The seconds of the rows that stay, and of all else that was understood.
    select range_agg(numrange((said->>'start')::numeric, greatest((said->>'start')::numeric, (said->>'end')::numeric), '[]')) into stay from item where recording_id = d.id and coalesce(wiped, 'epoch') = 'epoch';
    select range_agg(q) - coalesce(stay, '{}') into lost from (
      select numrange((said->>'start')::numeric, (said->>'end')::numeric, '[]') from item where recording_id = d.id and wiped > 'epoch' and said ?& '{start,end}' union all
      select numrange((w->>'start')::numeric, greatest((w->>'start')::numeric, (w->>'end')::numeric), '[]') from jsonb_array_elements(d.heard) w) l (q);
    update recording set heard = '[]', tail = '', tail_at = '[]', wipe = false, shut = true, sound_by = null where id = d.id;
    if d.sound_gone then continue; end if;
    if stay is null then perform throw_sound(d.id); update recording set looks = '{}' where id = d.id; continue; end if;
    -- A little more than each row that stays, as speech begins softly: at most 0.15 s, and never more than half the way to what goes.
    update recording set tries = 0, hush_tries = 0, work_at = clock_timestamp(), hush = (select range_agg(numrange(
        greatest(lower(s) - least(0.15, coalesce((lower(s) - (select max(upper(l)) from unnest(lost) l where upper(l) <= lower(s))) / 2, 0.15)), 0),
        upper(s) + least(0.15, coalesce(((select min(lower(l)) from unnest(lost) l where lower(l) >= upper(s)) - upper(s)) / 2, 0.15)))) from unnest(stay) s)
      where id = d.id and not exists (select from item where recording_id = d.id and coalesce(wiped, 'epoch') = 'epoch' and not said ?& '{start,end}')          -- a row of the old program without its seconds: nobody knows what may go
        and not isempty((select have from sound_of(d.id)));
  end loop;
  return n;
end $$;

-- The new sound takes the place of the old one, which goes at the next sweep.
create function hushed(r text, my_run uuid, k text, upto int) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording;
begin
  select * into d from recording where id = r and run = my_run and hush is not null for no key update;
  if not found then perform refuse('not yours any more'); end if;
  update file set drop_at = null where key = k and drop_at > clock_timestamp(); if not found then perform refuse('no such file', 'MU404'); end if;
  update recording set file = k, filed = upto, hush = null, hush_tries = 0, tries = 0, run = null, work_at = null where id = r;
  update file set drop_at = clock_timestamp() where key = d.file; delete from piece where recording_id = r;
end $$;
-- It could not be made silent. After the third time all of its sound goes, and the words stay: true. A worker that only died does not count.
create function hush_failed(r text, my_run uuid) returns boolean language plpgsql set search_path = musagetes, pg_temp as $$
declare n int;
begin
  update recording set hush_tries = hush_tries + 1, run = null, work_at = clock_timestamp() + case hush_tries when 0 then interval '1 min' else '10 min' end where id = r and run = my_run and hush is not null returning hush_tries into n;
  if n >= 3 then perform throw_sound(r); return true; end if; return false;
end $$;

create or replace function drop_said(t text, failed boolean default false) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare unread boolean;
begin                                                                         -- failed: only what could not be read is meant, so the same call a second time does not take the rest
  perform hold_me(); unread := exists (select from recording where todo_id = t and status = 'failed');
  if failed and not unread then return; end if;
  if not exists (select from todo where id = t and stage in ('ready', 'failed')) then perform refuse('changed'); end if;
  update recording set wipe = true where todo_id = t and case when unread then status = 'failed' else status in ('heard', 'silent') end;
  perform note('drop', 'person', t, null, case when unread then jsonb_build_object('used', (select jsonb_object_agg(id, (select have from sound_of(id))) from recording where todo_id = t and status = 'failed')) else '{}' end);      -- decided, though nobody has understood it
  perform end_live(id, true) from recording where todo_id = t and status in ('discarded', 'sent');                               -- sent: only what came after the letter was dropped
end $$;

-- Sound that comes after a recording was shut is refused, and the phone keeps it: MU410. A piece that was listened to is only a repetition.
create or replace function put_piece(r text, n int, sound bytea) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording;
begin
  select * into d from recording where id = r for no key update;
  if not found then perform refuse('no such recording', 'MU404'); end if;
  if d.shut and d.status <> 'discarded' then if d.used @> n then return 'gone'; end if; perform refuse('too late', 'MU410'); end if;
  if d.status = 'discarded' or d.sound_gone or d.todo_id is null and d.status not in ('recording', 'stopped') then return 'gone'; end if;
  if n >= d.filed then
    insert into piece (recording_id, n, person_id, sound) values (r, n, me(), sound) on conflict do nothing;
    if found then
      update recording set sound_by = case when status = 'stopped' and expected is not null then sound_by else clock_timestamp() + interval '90 s' end,          -- also when the closed page is back and goes on
        work_at = case when status in ('recording', 'stopped') then coalesce(work_at, clock_timestamp()) else work_at end where id = r;
      if n < d.passed and d.status in ('stopped', 'failed') then              -- the words that are there were heard without it. Whoever listens now is shut out, and the next one waits a little for what else is on its way
        update recording set heard = '[]', tail = '', passed = 0, run = null, work_at = case when status = 'stopped' then clock_timestamp() else work_at end,
          sound_by = case when status = 'stopped' and expected is not null then clock_timestamp() + interval '30 s' else sound_by end where id = r;
      end if;
    end if;
  end if;
  return case when wants_worker(r) then 'start' else 'kept' end;
end $$;
create or replace function stop_recording(r text, pieces int default null, why text default 'person') returns jsonb language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording; s record; known int4multirange;
begin
  perform hold_me(); select * into d from recording where id = r for no key update;
  if not found then perform refuse('no such recording', 'MU404'); end if;
  if d.shut and d.status <> 'discarded' then
    if not int4multirange(int4range(0, greatest(pieces, 0))) <@ d.used then perform refuse('too late', 'MU410'); end if;
    return jsonb_build_object('status', d.status, 'missing', '[]'::jsonb, 'start', false);
  end if;
  select * into s from sound_of(r); known := d.used;
  if d.status = 'failed' then known := known + coalesce((select (a.body->>'used')::int4multirange from act a where a.recording_id = r and a.kind = 'failed' order by a.seq desc limit 1), '{}'); end if;      -- tried three times: only the person tries it again
  if d.todo_id is null and why <> 'person' then delete from recording where id = r; return '{"status": "discarded", "missing": []}';                         -- the phone went away: no words
  elsif isempty(s.have) and d.status = 'recording' and why = 'person' and coalesce(pieces, 0) = 0 then return jsonb_build_object('status', discard_recording(r), 'missing', '[]'::jsonb);
  elsif isempty(s.have) and d.status = 'recording' and why <> 'person' then update recording set sound_by = null, work_at = null, run = null where id = r;   -- a piece that comes later wakes it up
  elsif d.status = 'stopped' then
    if pieces > coalesce(d.expected, 0) then update recording set expected = pieces, sound_by = clock_timestamp() + interval '30 s' where id = r; end if;
  elsif d.status = 'recording' or d.todo_id is not null and d.status <> 'discarded' and not d.sound_gone                           -- finished: only for sound nobody has listened to, or that the phone names for the first time
        and (not s.have <@ known or pieces > coalesce(d.expected, 0) and not int4multirange(int4range(0, pieces)) <@ known) then
    if exists (select from todo where id = d.todo_id and leaves_at is not null) then perform leave(d.todo_id); end if;               -- it belongs to the letter before
    update recording set expected = greatest(expected, pieces), sound_by = clock_timestamp() + case when pieces is null then interval '0' else interval '30 s' end, tries = 0, passed = case when lower(s.have - d.used) < upper(d.used) then 0 else passed end,
      heard = case when lower(s.have - d.used) < upper(d.used) then '[]' else heard end,                                             -- a hole was filled: listen to all of it again. Only seconds that are in no row yet become rows
      status = case when todo_id is null then 'stopped' else status end where id = r;
    if d.todo_id is not null then perform note('stopped', case why when 'person' then 'person' else 'service' end, d.todo_id, r, jsonb_build_object('why', why)); end if;
    update recording set work_at = case when run is null then clock_timestamp() else work_at end where id = r;                       -- whoever listens already goes on; a pause after a failure ends here
  else update recording set sound_by = null, expected = greatest(pieces, expected) where id = r;                                    -- the page was closed first: now it is known that all of it is here
  end if;
  return (select jsonb_build_object('status', x.status, 'missing', coalesce((select jsonb_agg(n) from unnest(y.missing) g, generate_series(lower(g), upper(g) - 1) n), '[]'), 'start', wants_worker(r))
          from recording x, sound_of(r) y where x.id = r);
end $$;

-- Into the file goes only what somebody has listened to. A piece that came while the sound was put away stays by itself: its seconds are known only as long as it does.
create or replace function file_sound(r text, my_run uuid, k text, upto int) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording;
begin
  select * into d from recording where id = r and run = my_run for no key update;
  if not found then perform refuse('not yours any more'); end if;
  if upto <= d.filed or not int4range(0, upto) <@ (select have from sound_of(r)) then perform refuse('a piece is missing', 'MU400'); end if;
  if not int4range(d.filed, upto) <@ d.used then perform refuse('nobody has listened to it yet', 'MU400'); end if;
  update file set drop_at = null where key = k and drop_at > clock_timestamp(); if not found then perform refuse('no such file', 'MU404'); end if;
  update recording set file = k, filed = upto where id = r;
  update file set drop_at = clock_timestamp() where key = d.file;
  delete from piece where recording_id = r and n < upto;
  if d.status not in ('recording', 'stopped') and not (to_file(r) and d.used @> upto) then update recording set run = null, work_at = null where id = r; end if;      -- what came late has its own clock, sound_by
end $$;

-- What was deleted from the files, and when: a store that keeps what was deleted for some days, and a backup, can follow. A key and a time, and nothing about whom.
create table dropped (key text primary key, at timestamptz not null);
alter table dropped enable row level security;
create or replace function spent_files(gone text[] default '{}') returns setof text language sql security definer set search_path = musagetes, pg_temp as $$
  with g as (delete from file where key = any (gone) and drop_at <= clock_timestamp() returning key)            -- first delete the object, then say so here; the next ones come back
    insert into dropped select key, clock_timestamp() from g on conflict (key) do update set at = excluded.at;
  select key from file where drop_at <= clock_timestamp() and key <> all (gone) order by drop_at limit 500 $$;
create function dropped_files() returns table (key text, at timestamptz) language sql stable security definer set search_path = musagetes, pg_temp as $$
  select d.key, d.at from dropped d where not exists (select from file f where f.key = d.key) $$;
create or replace function purge(keep_sound interval default null) returns int language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare n int;
begin
  perform throw_sound(id) from recording where not sound_gone and todo_id is not null and status in ('heard', 'silent', 'sent', 'failed', 'discarded') and started_at < clock_timestamp() - keep_sound; get diagnostics n = row_count;
  delete from recording where started_at < clock_timestamp() - interval '1 day' and todo_id is null;                -- one over a report stays, also without a piece: the phone may still have the sound
  delete from message where by = 'agent' and to_session is not null and at < clock_timestamp() - interval '30 days' or by = 'service' and expires_at < clock_timestamp() - interval '1 day'
    and not (read_at is not null and body ? 'live' and exists (select from recording r where r.id = body->>'recording' and r.status in ('recording', 'stopped', 'heard', 'failed')));      -- heard, and not decided yet: the agent may have to be told to forget it
  delete from session s where s.seen_at < clock_timestamp() - interval '30 days' and s.name is null and not exists (select from todo t where t.person_id = s.person_id and t.session = s.id)
    and not exists (select from message m where m.person_id = s.person_id and (m.to_session = s.id or m.from_session = s.id));
  delete from dropped where at < clock_timestamp() - interval '60 days';
  delete from credential where kind = 'link' and expires_at < clock_timestamp() - interval '1 day' or revoked_at < clock_timestamp() - interval '30 days'; return n;
end $$;
revoke all on function over_hole, stays_wiped, deleted_rows, to_wipe, without_words, wipe_deleted, hushed, hush_failed, dropped_files from public;
grant execute on function over_hole, to_wipe, wipe_deleted, hushed, hush_failed, dropped_files to musagetes_app;
