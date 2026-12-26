-- Who takes back all they said about a report within its minute can still write a remark on that page when the minute is over and the report waits again.
-- Only where something of theirs was on its way before (a set that is held, or send): what was corrected and thrown away on the check page is no answer, and a report without one is answered on its own page.
-- One function anew, one condition in it; the program before this step runs with it.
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
      if d.letter_id is null and d.leaves_at is null and (d.kind = 'questions' or d.stage <> 'open' or not exists (select from act where todo_id = t and by = 'person' and (kind = 'send' or kind = 'set' and body ? 'hold'))) then perform refuse('changed'); end if;
    elsif i.id is null then perform refuse('no such row', 'MU404');
    elsif i.sent is null and i.stands is null then perform refuse('changed');              -- one that was put back after it had left stands and is told within the minute
    end if;
  end loop;
  a := note('set', 'person', t, null, present(jsonb_build_object('hold', case when d.stage <> 'ready' then 60 end, 'said', said, 'edits', edits, 'was', case when d.stage <> 'ready' then
    (select jsonb_object_agg(r, jsonb_build_object('stands', x.stands, 'edit', x.edit)) from jsonb_object_keys(rows) r left join item x on x.todo_id = t and x.id = r) end)) || jsonb_build_object('rows', rows), request);
  if d.stage <> 'ready' then perform gather(d.session); end if;
  return a.seq;
end $$;
