-- One minute: what the person answers, changes and sends reaches a session as one notice, a minute after the last of it. At most five after the first: that limit is ours.
-- Everything is stored at once. Only the telling waits. All of it is times in the tables, so nothing has to run meanwhile, and a restart neither loses nor repeats it.
alter table session add column if not exists batch_since timestamptz, add column if not exists batch_at timestamptz;       -- what waits for this session: since when, and when it is told
alter table message add column if not exists told_at timestamptz;             -- when a letter is told for the first time. In the future: it waits. Null: from before this step, or not a letter about a to-do
grant update (told_at) on message to musagetes_app;

-- After an act: all that still waits for the session moves to the same moment. The last act keeps the seconds in which it can be taken back, also when the five minutes are over.
-- When nothing is left to tell, because all of it was taken back, the next act begins anew. more: the act moves the moment. sure: its letter is about to be made.
create or replace function gather(s text, more boolean default true, sure boolean default false) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare now_ timestamptz := clock_timestamp(); since timestamptz; upto timestamptz; alive boolean;
begin
  alive := sure or exists (select from message m where m.person_id = me() and m.to_session = s and m.by = 'person' and m.told_at > now_ and m.read_at is null and m.replaced_by is null and m.aside_at is null
      and (m.body ? 'replaces' or exists (select from item i where i.letter_id = m.id and i.stands is not null)))
    or exists (select from todo t join item i on i.todo_id = t.id where t.person_id = me() and t.session = s and t.leaves_at > now_ and i.stands is distinct from i.sent
      and (i.stands is not null or not exists (select from message m where m.id = i.letter_id and m.told_at > now_ and m.read_at is null and m.handed_at is null and not m.body ? 'replaces')));
  if not alive then update session set batch_since = null, batch_at = null where person_id = me() and id = s and batch_at > now_; end if;
  if not more then return; end if;
  select case when batch_at > now_ then least(batch_since, now_) else now_ end into since from session where person_id = me() and id = s;
  upto := greatest(least(now_ + interval '1 min', since + interval '5 min'), now_ + interval '8 s');
  if alive then update session set batch_since = since, batch_at = upto where person_id = me() and id = s; end if;
  update todo set leaves_at = upto where person_id = me() and session = s and leaves_at > now_;
  update message set told_at = upto, announce_at = upto, warn_at = upto + interval '1 day' where person_id = me() and to_session = s and by = 'person' and told_at > now_ and read_at is null and replaced_by is null and aside_at is null;
end $$;
revoke all on function gather from public; grant execute on function gather to musagetes_app;

-- One change, and not another, is put back to what was there before it: `was` in the log. of: the request that made it. Undone once, it stays undone, however often the phone asks.
create or replace function undo_set(t text, of text, request text default null) returns bigint language plpgsql set search_path = musagetes, pg_temp as $$
declare d todo; a act; before bigint;
begin
  perform hold_me(); select * into d from todo where id = t;
  if not found then perform refuse('no such to-do', 'MU404'); end if;
  select * into a from act where person_id = me() and request_id = of and todo_id = t and kind = 'set' and body ? 'was';
  if not found then perform refuse('no such change', 'MU404'); end if;
  select seq into before from act where person_id = me() and todo_id = t and kind = 'set' and body->'undoes' = to_jsonb(a.seq); if before is not null then return before; end if;
  perform done_before(request, 'set', t);
  if d.stage not in ('open', 'done') or exists (select from item where todo_id = t and a.body->'was' ? id and seq <> a.seq) then perform refuse('changed'); end if;
  before := (note('set', 'person', t, null, jsonb_build_object('hold', 60, 'undoes', a.seq, 'rows', (select jsonb_object_agg(key, value->'stands') from jsonb_each(a.body->'was')),
    'edits', (select jsonb_object_agg(key, coalesce(nullif(value->'edit', 'null'), '{}')) from jsonb_each(a.body->'was'))), request)).seq;
  perform gather(d.session, exists (select from todo where id = t and leaves_at is not null) or not exists (select from session where person_id = me() and id = d.session and batch_at > clock_timestamp())); return before;        -- the letter whose last row it was waits again: its minute begins
end $$;
revoke all on function undo_set from public; grant execute on function undo_set to musagetes_app;

-- The functions below stand in schema.sql as well; from here on this is what they do.
create or replace function take_back(t text, ids text[], request text default null) returns bigint language plpgsql set search_path = musagetes, pg_temp as $$
declare d todo; a act; before bigint;
begin
  perform hold_me(); select * into d from todo where id = t;
  if not found then perform refuse('no such to-do', 'MU404'); end if;
  before := done_before(request, 'back', t); if before is not null then return before; end if;
  if d.leaves_at is null or (select count(*) from item where todo_id = t and id = any (ids) and stands is distinct from sent) <> cardinality(ids) then perform refuse('it has left'); end if;
  a := note('back', 'person', t, null, jsonb_build_object('ids', to_jsonb(ids)), request); perform gather(d.session, false); return a.seq;
end $$;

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
    update recording set status = 'failed', sound_by = null, error = a.body->>'error', used = (a.body->>'used')::int4multirange where id = a.recording_id;
    perform settle(a.todo_id, a);
  when 'retry' then
    update recording set status = 'stopped', error = null where todo_id = a.todo_id and a.body->'recordings' ? id;
    perform settle(a.todo_id, a);
  when 'drop' then                                                            -- what could not be read, or else everything said
    if exists (select from recording where todo_id = a.todo_id and status = 'failed') then
      update recording set status = case when unsent then 'heard' when not isempty(covered) then 'sent' else 'discarded' end where todo_id = a.todo_id and status = 'failed';      -- what was read before stays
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

create or replace function leave(t text, at timestamptz default clock_timestamp(), cause bigint default null, looked jsonb default null) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare d todo; unseen text[]; told timestamptz; new_id text := replace(gen_random_uuid()::text, '-', ''); old text[]; before text[]; warned jsonb; lost bigint; ids text[]; changed text[]; gone jsonb; rows jsonb; body jsonb; l message;
begin
  select * into d from todo where id = t;
  if not exists (select from item where todo_id = t and stands is distinct from sent) then return null; end if;
  -- Letters that nobody was told about and nobody has read: for the agent they never were. What a row was before is what the letter before them said.
  -- >=: what is let go at the moment such a letter is due comes before it was told. aside: all of it was taken back while it waited.
  unseen := array(select id from message where person_id = me() and todo_id = t and by = 'person' and (told_at >= leave.at or aside_at <= told_at) and handed_at is null and read_at is null);
  with x as (select i.id, i.n, i.stands, i.letter_id, case when not coalesce(i.letter_id = any (unseen), false) then i.sent else
                    (select r - 'id' from message w, jsonb_array_elements_text(w.body->'replaces') e, message o, jsonb_array_elements(o.body->'rows') r where w.id = i.letter_id and o.id = e and r->>'id' = i.id order by o.act desc limit 1) end as was
               from item i where i.todo_id = t and i.sent is not null and i.stands is distinct from i.sent)
  select array_agg(distinct letter_id), array_agg(id order by n) filter (where stands is not null and was is not null and stands <> was),
         -- was: what the agent was given of it last, not what stood in a letter that nobody has read
         jsonb_agg(jsonb_build_object('id', id, 'was', coalesce((select r - 'id' from message w, jsonb_array_elements(w.body->'rows') r where w.person_id = me() and w.todo_id = t and w.by = 'person' and coalesce(w.read_at, w.handed_at) is not null and r->>'id' = x.id order by w.act desc limit 1), was)) order by n) filter (where stands is null and was is not null)
    into old, changed, gone from x;
  -- a remark added to a review that has left belongs to that letter. Only what was said and sent anew (send, with a cause) is a letter beside it
  if cause is null and d.kind = 'report' and exists (select from item where todo_id = t and sent is null and stands is not null) and d.letter_id is not null and d.letter_id <> all (coalesce(old, '{}')) then old := old || d.letter_id; end if;
  -- a letter that nobody has read, and that takes back what is said anew here, is replaced as well: read after this one it would take the new words back
  old := coalesce(old, '{}') || array(select m.id from message m where m.person_id = me() and m.todo_id = t and m.by = 'person' and m.read_at is null and m.replaced_by is null and m.aside_at is null and m.id <> all (coalesce(old, '{}'))
    and exists (select from jsonb_array_elements(m.body->'withdrawn') w join item i on i.todo_id = t and i.id = w->>'id' where i.stands is not null and i.sent is null));
  -- a letter that replaces another says all that still stands from it, so the old one can be thrown away unread
  select array_agg(id order by n), jsonb_agg(stands || jsonb_build_object('id', id) order by n) into ids, rows
    from item where todo_id = t and stands is not null and (sent is null or letter_id = any (old));
  -- and one that nobody has read hands on what it took back, changed and replaced itself: the agent still believes what it read before that
  before := old;
  for l in select * from message where id = any (old) and read_at is null order by act desc loop
    before := array(select jsonb_array_elements_text(l.body->'replaces') except select unnest(before)) || before;
    changed := array(select id from item where todo_id = t and id = any (ids) and (id = any (changed) or exists (select from jsonb_array_elements(l.body->'withdrawn') w where w->>'id' = id and w->'was' is distinct from stands) or l.body->'changed' ? id and (l.id <> all (unseen) or stands is not distinct from sent)) order by n);
    gone := coalesce(gone, '[]') || coalesce((select jsonb_agg(w) from jsonb_array_elements(l.body->'withdrawn') w where not exists (select from item where todo_id = t and id = w->>'id' and stands is not null)
      and not coalesce(gone, '[]') @> jsonb_build_array(jsonb_build_object('id', w->'id'))), '[]');
  end loop;
  before := array(select u from unnest(before) with ordinality b (u, n) where u <> all (unseen) order by n);
  if rows is null and coalesce(gone, '[]') = '[]' then                                       -- all of it was taken back before anybody was told: silence is not a letter
    update message set aside_at = leave.at, announce_at = null, warn_at = null where id = any (old);
    select id into new_id from message where todo_id = t and by = 'person' and aside_at is null and replaced_by is null order by act desc limit 1;               -- none: the to-do waits again
    perform note('left', 'service', t, null, jsonb_build_object('letter', new_id, 'rows', '[]'::jsonb, 'withdrawn', (select jsonb_agg(id) from item where todo_id = t and sent is not null and stands is null)));
    return null;
  end if;
  -- the same for what the person had not seen, and for sound that was missing
  select jsonb_agg(x order by m.act), (select sum((o.body->>'sound_missing')::int) from message o where o.id = any (old) and o.read_at is null) into warned, lost
    from message m, jsonb_array_elements(case jsonb_typeof(m.body->'attention') when 'array' then m.body->'attention' when 'object' then jsonb_build_array(m.body->'attention') else '[]' end) x where m.id = any (old);
  body := present(jsonb_build_object('rows', coalesce(rows, '[]'), 'changed', nullif(to_jsonb(changed), '[]'), 'withdrawn', nullif(gone, '[]'), 'replaces', nullif(to_jsonb(before), '[]'),
    'no_comment', case when not exists (select from jsonb_array_elements(rows) r where r->>'kind' is distinct from 'none') and rows is not null then true end,
    'still_open', (select jsonb_agg(said->>'text' order by n) from item where todo_id = t and source = 'question' and stands is null),
    'as_spoken', (select jsonb_agg(id order by n) from item where todo_id = t and id = any (ids) and source = 'spoken' and coalesce(stands->>'summary', '') = ''),       -- nobody has read these: words from speech recognition, no label, no approval. A row that the person or a model has put into words says so itself
    'sound_missing', nullif(coalesce(lost, 0) + (select coalesce(sum(upper(x) - lower(x)), 0) from recording r, unnest(int4multirange(int4range(0, greatest(r.expected, upper(r.used), 0))) - r.used) x where r.todo_id = t and r.status in ('heard', 'silent')), 0),
    'attention', nullif(coalesce(warned, '[]') || (select coalesce(jsonb_agg(x), '[]') from (values (looked), ((select said->'attention' from item where todo_id = t and id = 'tap' and sent is null and stands is not null))) l (x) where x is not null), '[]')));
  -- What the clock let go has waited. What the person sent, or what makes room for new words, waits with the rest of its session.
  told := case when cause is null and leave.at = d.leaves_at then leave.at else greatest(leave.at, (select batch_at from session where person_id = me() and id = d.session)) end;
  insert into message (id, person_id, by, act, to_session, todo_id, title, body, at, told_at, announce_at, warn_at)
    values (new_id, me(), 'person', coalesce(cause, d.page), d.session, t, d.title, body, leave.at, told, told, told + interval '1 day');
  perform end_live(id, false) from recording where todo_id = t and status = 'heard';                                                           -- the letter holds it all
  update message set replaced_by = new_id, announce_at = null, warn_at = null where id = any (old);
  perform note('left', 'service', t, null, jsonb_build_object('letter', new_id, 'rows', to_jsonb(coalesce(ids, '{}')), 'withdrawn', coalesce((select jsonb_agg(id) from item where todo_id = t and sent is not null and stands is null), '[]')));      -- all that is gone, also what nobody was told of
  return new_id;
end $$;

-- hold: the to-do waits. The moment itself is the session's (gather), so the log says only that it waits.
-- was: each row before this act, so that it can be undone.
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
      if d.letter_id is null and d.leaves_at is null then perform refuse('changed'); end if;
    elsif i.id is null then perform refuse('no such row', 'MU404');
    elsif i.sent is null and i.stands is null then perform refuse('changed');              -- one that was put back after it had left stands and is told within the minute
    end if;
  end loop;
  a := note('set', 'person', t, null, present(jsonb_build_object('hold', case when d.stage <> 'ready' then 60 end, 'said', said, 'edits', edits, 'was', case when d.stage <> 'ready' then
    (select jsonb_object_agg(r, jsonb_build_object('stands', x.stands, 'edit', x.edit)) from jsonb_object_keys(rows) r left join item x on x.todo_id = t and x.id = r) end)) || jsonb_build_object('rows', rows), request);
  if d.stage <> 'ready' then perform gather(d.session); end if;
  return a.seq;
end $$;

create or replace function press_send(t text, seen_page bigint, shown text[], request text default null, looked jsonb default null) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare d todo; a act; before bigint;
begin
  perform hold_me(); select * into d from todo where id = t;
  if not found then perform refuse('no such to-do', 'MU404'); end if;
  before := done_before(request, 'send', t);                                  -- only a retry of this very request gets the letter it made
  if before is not null then return (select body->>'letter' from act where todo_id = t and kind = 'left' and seq > before order by seq limit 1); end if;
  if d.stage <> 'ready' or d.page <> seen_page then perform refuse('changed'); end if;
  if exists (select from item where todo_id = t and stands is not null and sent is null and id <> all (shown)) then perform refuse('a row was not seen'); end if;
  a := note('send', 'person', t, null, jsonb_build_object('page', seen_page, 'shown', to_jsonb(shown)), request);
  if not exists (select from item where todo_id = t and stands is not null and sent is null) then         -- every row was deleted, and send was pressed
    perform note('set', 'person', t, null, jsonb_build_object('rows', jsonb_build_object('none-' || a.seq, '{"kind": "none"}'::jsonb)));
  end if;
  perform gather(d.session, sure => true); return leave(t, cause => a.seq, looked => looked);
end $$;

create or replace function hold_me() returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare d todo; now_ timestamptz := clock_timestamp(); s text;
begin
  perform from person where id = me() for no key update;
  if not found then perform refuse('nobody', 'MU404'); end if;
  for s in select id from session where person_id = me() and batch_since > now_ + interval '5 s' loop                    -- the clock was set back: nobody knows how long these have waited, so they go now
    update todo set leaves_at = now_ where person_id = me() and session = s and leaves_at > now_;
    update message set told_at = now_, announce_at = now_, warn_at = now_ + interval '1 day' where person_id = me() and to_session = s and by = 'person' and told_at > now_ and read_at is null and replaced_by is null and aside_at is null;
    update session set batch_since = null, batch_at = null where person_id = me() and id = s;
  end loop;
  for d in select * from todo where person_id = me() and leaves_at <= clock_timestamp() order by leaves_at, id loop
    begin perform leave(d.id, d.leaves_at);
    exception when data_exception or integrity_constraint_violation then      -- a mistake in one to-do must not shut the person out of all others: this one waits, the person is told, every hour
      update todo set leaves_at = clock_timestamp() + interval '1 h', notify_at = clock_timestamp(), notify_text = 'stuck', notify_tries = 0 where id = d.id;
      raise warning 'letter of to-do % did not leave: % %', d.id, sqlstate, sqlerrm;
    end;
  end loop;
end $$;

create or replace function begin_as(who uuid, device text default null) returns void language plpgsql set search_path = musagetes, pg_temp as $$
begin
  perform set_config('musagetes.person', coalesce(who::text, ''), true), set_config('musagetes.credential', coalesce(device, ''), true);
  if exists (select from todo where person_id = who and leaves_at <= clock_timestamp())
    or exists (select from session where person_id = who and batch_since > clock_timestamp() + interval '5 s') then perform hold_me(); end if;
end $$;

create or replace function succeed(old text, new text, by text) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare o session; n session;
begin
  select * into o from session where person_id = me() and id = old for no key update; select * into n from session where person_id = me() and id = new for no key update;
  if old = new or o.id is null or n.id is null then perform refuse('no such session', 'MU404'); end if;
  update session set heir = new, name = case when n.name is not null then name end where person_id = me() and id = old;
  update session set heir = null, name = coalesce(n.name, o.name), chatter_at = null where person_id = me() and id = new;
  update todo set session = new where person_id = me() and session = old;
  update message set aside_at = clock_timestamp(), announce_at = null where person_id = me() and to_session = new and body ? 'moved_to' and read_at is null and aside_at is null;            -- it has the place back
  if o.batch_at > clock_timestamp() then                                      -- what waits goes along and keeps its moment
    update session set batch_since = case when n.batch_at > clock_timestamp() then least(o.batch_since, n.batch_since) else o.batch_since end, batch_at = greatest(o.batch_at, n.batch_at) where person_id = me() and id = new;
    update session set batch_since = null, batch_at = null where person_id = me() and id = old;
  end if;
  perform pass_on(old, new, null); if by = 'person' then perform tell_moved(old, new, o.name, true); end if;
  perform note('moved', by, null, null, jsonb_build_object('from', old, 'to', new, 'name', o.name));
end $$;

create or replace function pass_on(old text, new text, called text) returns void language sql set search_path = musagetes, pg_temp as $$
  update message set to_session = new, announce_at = greatest(clock_timestamp(), told_at), said = 0, given_to = case when handed_at is null then given_to else to_session end, handed_at = null
    where person_id = me() and case when called is null then to_session = old else to_name = called and to_session <> new end and not body ? 'moved_to'
      and read_at is null and replaced_by is null and aside_at is null and (expires_at is null or expires_at > clock_timestamp()) $$;

-- A process that has just started hears of everything unread, except what still waits.
create or replace function agent_wait(self text, process text, take boolean default false, told text[] default '{}') returns table (session text, id text, title text, sender text, n int, note jsonb) language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_column
declare many boolean := self like '%:*'; v text := case when self like '%:*' then '*' else '' end || process; mine text[]; fresh text[]; scope text[]; now_ timestamptz := clock_timestamp();
begin
  if many then perform my_session(null); else perform my_session(h) from unnest(string_to_array(self, ',')) h; end if;
  scope := array(select x.id from session x where x.person_id = me() and x.computer_id = my_device() and (x.host = any (string_to_array(self, ',')) or many and split_part(x.host, ':', 1) = split_part(self, ':', 1)));
  if not take and told = '{}' and not exists (select from session x where x.person_id = me() and x.id = any (scope)
    and case when x.voice = v then x.voice_until <= now_ + interval '35 s' or news(x) else x.voice_until is null or x.voice_until <= now_ end) then return; end if;      -- nothing new: nothing is locked or written
  perform hold_me(); now_ := clock_timestamp();
  select array_agg(x.id), array_agg(x.id) filter (where x.voice is distinct from v or take and not many) into mine, fresh from session x
    where x.person_id = me() and x.id = any (scope) and (take and not many or x.voice is null or x.voice = v or x.voice_until <= now_);
  update session x set voice = v, voice_until = now_ + interval '70 s', seen_at = case when many then x.seen_at else now_ end,
    chatter_at = case when x.id = any (fresh) and not many then null else x.chatter_at end where x.person_id = me() and x.id = any (mine);
  update message l set said = l.said + 1, announce_at = now_ + case l.by when 'person' then (array[interval '10 min', '1 h', '4 h', '24 h'])[least(l.said, 3) + 1] else (array[interval '10 min', '1 h'])[l.said + 1] end
    where l.person_id = me() and l.to_session = any (mine) and not coalesce(l.to_session = any (fresh), false) and l.id = any (told) and l.announce_at is not null;
  if not many then update message l set announce_at = now_, said = 0 where l.person_id = me() and l.to_session = any (fresh) and l.read_at is null and l.replaced_by is null and l.aside_at is null
    and (l.told_at is null or l.told_at <= now_) and (l.expires_at is null or l.expires_at > now_); end if;
  return query
    with w as (select x.id, x.chatter_at is null or x.chatter_at <= now_ as quiet, case when x.chatter_at < now_ - interval '1 h' then 0 else x.chatter end as c,
                 exists (select from message l where l.person_id = me() and l.to_session = x.id and l.by = 'person' and l.announce_at <= now_) as letter from session x where x.person_id = me() and x.id = any (mine)),
         m as (update message l set announce_at = case when l.by <> 'service' then now_ + interval '60 s' end, handed_at = case when l.by = 'service' then now_ else l.handed_at end, read_at = case when l.by = 'service' then now_ end
                 from w where l.person_id = me() and l.to_session = w.id and l.announce_at <= now_ and (l.by = 'person' or l.expires_at > now_ and (l.by = 'service' or w.quiet or w.letter)) returning l.*),
         c as (update session x set chatter = case when w.letter then 0 else w.c + 1 end, chatter_at = case when not w.letter then now_ + case when w.c < 10 then interval '20 s' when w.c < 30 then interval '2 min' else interval '15 min' end end
                 from w where x.person_id = me() and x.id = w.id and exists (select from m where m.to_session = x.id and m.by <> 'service'))
    select m.to_session, m.id, m.title, case m.by when 'service' then 'service' else coalesce(f.name, f.id, 'person') end, m.said, case when m.by = 'service' then m.body end
      from m left join session f on f.person_id = me() and f.id = m.from_session order by array_position(array['person', 'service', 'agent'], m.by), m.at;
end $$;
