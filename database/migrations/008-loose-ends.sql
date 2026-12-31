-- What the step before left open.

-- Words somebody wrote in the place of their approval, and took away again before any letter had them. A verdict stands once for each report, so `deleted_rows` sees only its last state:
-- when it was given again, the words stayed in the log. Here each act is looked at by itself. The step itself touches nothing that is there.
alter table act add column kept boolean not null default true;
alter table act alter column kept set default false;
-- The acts whose words were taken away: something else came in their place, and no letter left between.
create function unsaid(who uuid default null) returns table (person_id uuid, todo_id text, seq bigint) language sql stable set search_path = musagetes, pg_temp as $$
  select a.person_id, a.todo_id, a.seq from item i join act a on a.person_id = i.person_id and a.todo_id = i.todo_id
    cross join lateral (select min(e.seq) from act e where e.todo_id = a.todo_id and e.seq > a.seq and (e.kind = 'set' and e.body->'rows' ? 'tap' and e.body->'rows'->'tap'->>'kind' is distinct from 'note' or e.kind = 'back' and e.body->'ids' ? 'tap')) g (at)
  where i.source = 'tap' and i.id = 'tap' and (who is null or i.person_id = who) and a.kind = 'set' and not a.kept and a.body->'rows'->'tap'->>'kind' = 'note' and a.body->'rows'->'tap' ? 'summary'
    and g.at is not null and not exists (select from act l where l.todo_id = a.todo_id and l.kind = 'left' and l.seq > a.seq and l.seq < g.at and l.body->'rows' ? 'tap') $$;
-- They go from the act, from the note of what was there before, and from the row. Taking back a step that would bring them back is refused from then on. The same words elsewhere, sent or still standing, stay.
-- The program before this one kept no more than 4000 characters of a correction, and the whole of it in the row.
create function as_kept(j jsonb) returns text language sql immutable set search_path = musagetes, pg_temp as $$ select left(btrim(j->>'summary', E' \t\n\r\f\x0b\u3000'), 4000) $$;
create function forget_unsaid(t text) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare dead bigint[]; words text[];
begin
  dead := array(select seq from unsaid(me()) u where u.todo_id = t); if dead = '{}' then return; end if;
  words := array(select as_kept(body->'rows'->'tap') from act where todo_id = t and seq = any (dead) except
    select as_kept(body->'rows'->'tap') from act where todo_id = t and kind = 'set' and seq <> all (dead) and body->'rows'->'tap'->>'kind' = 'note' and body->'rows'->'tap' ? 'summary');
  update act set body = case when as_kept(body->'was'->'tap'->'stands') = any (words) and body->'was'->'tap'->'stands'->>'kind' = 'note' then body - 'was'
      when as_kept(body->'was'->'tap'->'edit') = any (words) then jsonb_set(body, '{was,tap,edit}', 'null') else body end
    || case when seq = any (dead) then jsonb_build_object('rows', jsonb_set(body->'rows', '{tap}', '{"kind": "note"}')) else '{}' end
    || case when seq = any (dead) and body ? 'edits' or as_kept(body->'edits'->'tap') = any (words) then jsonb_build_object('edits', (body->'edits') - 'tap') else '{}' end
    where todo_id = t and kind = 'set' and not kept;
  update item set edit = (select body->'edits'->'tap' from act where todo_id = t and kind = 'set' and body->'edits' ? 'tap' order by seq desc limit 1) where todo_id = t and id = 'tap' and as_kept(edit) = any (words);
end $$;
create or replace function to_wipe(who uuid default null) returns table (person_id uuid, todo_id text, recording_id text) language sql stable security definer set search_path = musagetes, pg_temp as $$
  with x as (select i.person_id, i.todo_id, i.recording_id from deleted_rows(who) i union select w.person_id, w.todo_id, null from unsaid(who) w union select r.person_id, r.todo_id, r.id from recording r where r.wipe and (who is null or r.person_id = who))
  select x.person_id, x.todo_id, x.recording_id from x join todo t on t.id = x.todo_id left join recording r on r.id = x.recording_id
  where t.stage in ('open', 'done') and t.leaves_at is null and not exists (select from act a where a.todo_id = t.id and a.at > clock_timestamp() - interval '10 min')
    and (r.id is null or r.run is null and r.work_at is null and r.status in ('heard', 'silent', 'sent', 'discarded')
      and (r.status = 'discarded' or r.sound_gone or r.sound_by is null and (select s.have <@ r.used                           -- what has come is listened to first, however old it is: the phone has thrown it away
          and (r.started_at < clock_timestamp() - interval '7 days' or r.expected is not null and isempty(s.missing)) from sound_of(r.id) s))) $$;
create or replace function wipe_deleted(t text default null, r text default null) returns integer language plpgsql security definer set search_path = musagetes, pg_temp as $$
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
    if x.recording_id is null then perform forget_unsaid(x.todo_id); continue; end if;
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

-- The pieces somebody has listened to, and of what failed three times those that were tried as well.
create function tried(d recording) returns int4multirange language sql stable set search_path = musagetes, pg_temp as $$
  select d.used + case when d.status = 'failed' then coalesce((select (a.body->>'used')::int4multirange from act a where a.recording_id = d.id and a.kind = 'failed' order by a.seq desc limit 1), '{}') else '{}' end $$;
-- The thirty days of a recording. A piece that comes when they are over is refused, as after a wiping, and one that came just before is listened to first.
create or replace function purge(keep_sound interval default null) returns int language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare n int := 0; x text; d recording;
begin
  for x in select id from recording where not sound_gone and todo_id is not null and status in ('heard', 'silent', 'sent', 'failed', 'discarded') and started_at < clock_timestamp() - keep_sound loop
    select * into d from recording where id = x for update;                   -- a piece may have come just before: it is listened to first, and goes with the rest the next time
    continue when not found or d.sound_gone or d.status in ('recording', 'stopped')
      or not d.shut and (d.sound_by is not null or d.work_at is not null) and not (select have <@ tried(d) from sound_of(x));                  -- shut: a hole in it stays one, and nobody waits for it
    perform throw_sound(x); n := n + 1;
  end loop;
  delete from recording where started_at < clock_timestamp() - interval '1 day' and todo_id is null;                -- one over a report stays, also without a piece: the phone may still have the sound
  delete from message where by = 'agent' and to_session is not null and at < clock_timestamp() - interval '30 days' or by = 'service' and expires_at < clock_timestamp() - interval '1 day'
    and not (read_at is not null and body ? 'live' and exists (select from recording r where r.id = body->>'recording' and r.status in ('recording', 'stopped', 'heard', 'failed')));      -- heard, and not decided yet: the agent may have to be told to forget it
  delete from session s where s.seen_at < clock_timestamp() - interval '30 days' and s.name is null and not exists (select from todo t where t.person_id = s.person_id and t.session = s.id)
    and not exists (select from message m where m.person_id = s.person_id and (m.to_session = s.id or m.from_session = s.id));
  delete from dropped where at < clock_timestamp() - interval '60 days';
  delete from credential where kind = 'link' and expires_at < clock_timestamp() - interval '1 day' or revoked_at < clock_timestamp() - interval '30 days'; return n;
end $$;
create or replace function put_piece(r text, n int, sound bytea) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording;
begin
  select * into d from recording where id = r for no key update;
  if not found then perform refuse('no such recording', 'MU404'); end if;
  if d.shut and d.status <> 'discarded' then if d.used @> n then return 'gone'; end if; perform refuse('too late', 'MU410'); end if;
  if d.sound_gone and d.status <> 'discarded' and d.todo_id is not null and not tried(d) @> n then perform refuse('too late', 'MU410'); end if;      -- its time was over before this came: the phone is not told that it was taken
  if d.status = 'discarded' or d.sound_gone or d.todo_id is null and d.status not in ('recording', 'stopped') then return 'gone'; end if;
  if n >= d.filed then
    insert into piece (recording_id, n, person_id, sound) values (r, n, me(), sound) on conflict do nothing;
    if found then
      update recording set sound_by = case when status = 'stopped' and expected is not null then sound_by else clock_timestamp() + interval '90 s' end,          -- also when the closed page is back and goes on
        work_at = case when status in ('recording', 'stopped') then coalesce(work_at, clock_timestamp()) else work_at end,
        tries = case when status = 'stopped' then 0 else tries end where id = r;                                                         -- nobody has tried this one yet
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
  if d.shut and d.status <> 'discarded' or d.sound_gone and d.todo_id is not null and d.status in ('heard', 'silent', 'sent', 'failed') then
    if not int4multirange(int4range(0, greatest(pieces, 0))) <@ tried(d) then perform refuse('too late', 'MU410'); end if;
    return jsonb_build_object('status', d.status, 'missing', '[]'::jsonb, 'start', false);
  end if;
  select * into s from sound_of(r); known := tried(d);                                -- tried three times: only the person tries it again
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

revoke all on function unsaid, as_kept, tried, forget_unsaid from public;
grant execute on function tried to musagetes_app;
