-- What the person says about Musagetes itself, with the feedback button. It is a to-do that the person makes: no report, no question, and nothing of it waits before something was said.
-- The configuration says which agent gets it. A rule grows and three functions change by a word; the program before this step runs with it.
alter table todo drop constraint todo_kind_check, drop constraint todo_check1,
  add constraint todo_kind check (kind in ('report', 'questions', 'feedback')),
  add constraint todo_by_kind check (case kind when 'report' then true when 'feedback' then approve is null and not final and file is null else approve is null and not final and stage in ('open', 'done') end);

-- A report or questions for the person. The answer comes back to the session that calls this, or to the one that takes its place.
create or replace function agent_put(self text, kind text, title text, source text, request text, file_key text DEFAULT NULL::text, sha text DEFAULT NULL::text, questions jsonb DEFAULT NULL::jsonb, approve text DEFAULT NULL::text, final boolean DEFAULT false) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
#variable_conflict use_column
declare s text; t text; b jsonb; q jsonb; a act; name text := left(btrim(coalesce(title, ''), E' \t\r\n'), 1000);             -- a title taken from a page can be of any length
begin
  perform hold_me(); s := my_session(self, true);
  if agent_put.kind not in ('report', 'questions') then perform refuse('no such kind', 'MU400'); end if;                -- only the person makes the third: a letter of that kind opens issues
  if name = '' then perform refuse('a title is missing', 'MU400'); end if;
  b := jsonb_strip_nulls(jsonb_build_object('title', name, 'sha256', coalesce(sha, encode(sha256(convert_to(coalesce(questions::text, ''), 'UTF8')), 'hex')), 'host', self, 'approve', agent_put.approve));
  if request is not null then                                                 -- the same request id: the same to-do. Anything else is new, also with the same words
    select * into a from act where person_id = me() and request_id = request;
    if found then if a.body = b then return a.todo_id; end if; perform refuse('this request id was used for something else', 'MU400'); end if;
  end if;
  if agent_put.kind = 'report' then
    update file set drop_at = null where key = file_key and person_id = me() and drop_at > clock_timestamp(); if not found then perform refuse('no such file', 'MU404'); end if;
  end if;
  insert into todo (person_id, session, kind, title, source, file, sha256, approve, final, notify_at, notify_text)
    values (me(), s, agent_put.kind, name, agent_put.source, file_key, sha, agent_put.approve, agent_put.final, clock_timestamp(), 'new') returning id into t;
  if agent_put.kind = 'questions' then
    if jsonb_typeof(questions) is distinct from 'array' or jsonb_array_length(questions) = 0 then perform refuse('no questions', 'MU400'); end if;
    for q in select value from jsonb_array_elements(questions) loop
      if coalesce(q->>'text', '') = '' or coalesce(q->>'id', '') = '' or q->>'id' ~ '^(note-|none-|tap$)' then perform refuse('bad question', 'MU400'); end if;
      insert into item (todo_id, person_id, id, source, said) values (t, me(), q->>'id', 'question', q);
    end loop;
  end if;
  perform note('arrived', 'agent', t, null, b, request); return t;
end $$;

create or replace function leave(t text, at timestamp with time zone DEFAULT clock_timestamp(), cause bigint DEFAULT NULL::bigint, looked jsonb DEFAULT NULL::jsonb) RETURNS text LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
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
  if cause is null and d.kind <> 'questions' and exists (select from item where todo_id = t and sent is null and stands is not null) and d.letter_id is not null and d.letter_id <> all (coalesce(old, '{}')) then old := old || d.letter_id; end if;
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

create or replace function start_recording(t text, device jsonb DEFAULT NULL::jsonb, request text DEFAULT NULL::text) RETURNS text LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare r text;                                                               -- t null: words for a text field
begin
  perform hold_me();
  r := begun(t, request); if r is not null then return r; end if;
  if not exists (select from person where id = me() and speech_allowed_at is not null) then perform refuse('sound may not go to the speech service', 'MU403'); end if;
  if t is not null and not exists (select from todo where id = t and kind <> 'questions') then perform refuse('not a report', 'MU404'); end if;
  insert into recording (person_id, todo_id, device, work_at, sound_by, request_id) values (me(), t, device, clock_timestamp(), clock_timestamp() + interval '90 s', case when t is null then request end) returning id into r;
  if t is not null then perform note('started', 'person', t, r, '{}', request); end if;
  return r;
end $$;

-- It can be deleted for good like a report, with its pictures and its sound, from the same place on the account page.
create or replace function largest() RETURNS TABLE(id text, title text, bytes bigint) LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select t.id, t.title, b.n from todo t, lateral (select sum(f.bytes)::bigint as n from file f where f.key = t.file or f.key in (select unnest(array[r.file, r.film]) from recording r where r.todo_id = t.id)) b
    where t.person_id = me() and t.kind <> 'questions' and t.drop_at is null and b.n > 0 order by b.n desc, t.id limit 3 $$;
create or replace function drop_report(t text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ begin
  perform hold_me(); update todo set drop_at = clock_timestamp() + interval '6 s' where id = t and person_id = me() and kind <> 'questions' and drop_at is null;
  if not found and not exists (select from todo where id = t and person_id = me() and drop_at is not null) and not exists (select from removed where todo_id = t and person_id = me()) then perform refuse('no such report', 'MU404'); end if;
end $$;
