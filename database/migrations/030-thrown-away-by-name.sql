-- What is thrown away is named: a call whose answer was lost comes again, and by then something else may have been said over the same report. drop_said, which takes whatever there is, stays for a page from before.
-- The person's log says which ones it were (only), so that what is folded again is the same.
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
    if a.body ? 'only' then                                                   -- by name (drop_these): `used` for those that could not be read. No row stood for the others, or it would have been refused
      update recording set used = (a.body->'used'->>id)::int4multirange, status = case when unsent then 'heard' when not isempty(covered) then 'sent' else 'discarded' end where todo_id = a.todo_id and a.body->'only' ? id and a.body->'used' ? id;
      update recording r set unsent = false, status = case when exists (select from item where recording_id = r.id and sent is not null) then 'sent' else 'discarded' end where todo_id = a.todo_id and a.body->'only' ? id and not coalesce(a.body->'used' ? id, false) and status = 'heard';
      update item set stands = null, seq = a.seq where todo_id = a.todo_id and sent is null and not a.body ? 'used' and (recording_id is null or a.body->'only' ? recording_id);
    elsif exists (select from recording where todo_id = a.todo_id and status = 'failed') then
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
create or replace function sound_ended(d recording) returns timestamptz language sql stable set search_path = musagetes, pg_temp as $$
  select coalesce(greatest((select max(ended(a, i.id)) from item i join act a on a.person_id = i.person_id and a.seq = i.seq where i.recording_id = d.id and i.stands is null and i.sent is null),
    (select max(ended(a, '')) from act a where a.recording_id = d.id and a.kind = 'discarded' or a.todo_id = d.todo_id and a.kind = 'drop' and coalesce(a.body->'only' ? d.id, true))), clock_timestamp()) $$;
-- What a recording is at this moment: the last time it was heard, failed or had something of it thrown away (seq), and the pieces that are there (have).
create or replace function named(d recording) returns jsonb language sql stable set search_path = musagetes, pg_temp as $$
  select jsonb_build_object('have', (select have from sound_of(d.id))::text, 'seq', coalesce((select max(seq) from act a where a.person_id = d.person_id and (a.recording_id = d.id and a.kind in ('heard', 'failed') or a.todo_id = d.todo_id and a.kind = 'drop' and coalesce(a.body->'only' ? d.id, true))), 0)) $$;
-- The recordings that would be thrown away now, each as it is: what could not be read, or else everything that was heard. None as long as a piece of one of them is there that nobody has tried.
create or replace function to_throw(t text) returns jsonb language sql stable set search_path = musagetes, pg_temp as $$
  select case when bool_and(s.have <@ tried(r)) then jsonb_object_agg(r.id, named(r)) else '{}' end from recording r, sound_of(r.id) s
    where r.todo_id = t and case when exists (select from recording where todo_id = t and status = 'failed') then r.status = 'failed' else r.status = 'heard' or r.status = 'silent' and not r.wipe and not r.sound_gone end $$;
-- these: as to_throw named them. failed: they saw that something could not be read, and meant only that. If that has changed, nothing goes. All of them or none: what is not as it was then is no longer what they saw. One that is discarded, or that nobody knows, is done already; so is a request that comes twice.
create function drop_these(t text, these jsonb, failed boolean, request text default null) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording; meant text[] := '{}'; bad text[] := '{}';
begin
  perform hold_me();
  if done_before(request, 'drop', t) is not null then return; end if;
  if jsonb_typeof(these) is distinct from 'object' or these = '{}' then perform refuse('which ones?', 'MU400'); end if;
  if exists (select from recording where these ? id and todo_id is distinct from t) then perform refuse('of something else', 'MU400'); end if;
  for d in select * from recording where these ? id order by id for no key update loop                          -- a piece takes the recording and not the person
    continue when d.status = 'discarded';
    if d.status not in ('heard', 'silent', 'failed') or these->d.id is distinct from named(d) then perform refuse('changed'); end if;
    if d.status = 'failed' then bad := bad || d.id; end if; meant := meant || d.id;
  end loop;
  if meant = '{}' then return; end if;
  if failed is distinct from exists (select from recording where todo_id = t and status = 'failed') or bad <> (case when failed then meant else '{}' end) or not exists (select from todo where id = t and stage in ('ready', 'failed')) or not failed and exists (select from item where todo_id = t and sent is null and stands is not null) then perform refuse('changed'); end if;
  update recording set wipe = true where id = any (meant);
  perform note('drop', 'person', t, null, jsonb_build_object('only', (select jsonb_object_agg(x, these->x) from unnest(meant) x)) || case when failed then jsonb_build_object('used', (select jsonb_object_agg(x, (select have from sound_of(x))) from unnest(bad) x)) else '{}' end, request);
  perform end_live(id, true) from recording where todo_id = t and status in ('discarded', 'sent');
end $$;
revoke all on function named, to_throw, drop_these from public;
grant execute on function named, to_throw, drop_these to musagetes_app;
