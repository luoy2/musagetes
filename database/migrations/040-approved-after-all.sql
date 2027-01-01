-- Whoever had sent remarks about a report and not approved it can approve it after all: the button stays below what they sent. Until now a first verdict was refused once a letter had gone out.
-- The function of step 022 anew, one condition in it. What is typed over a report that they have open goes the way of a tap, and is a remark and never an approval.
-- The program before this step runs with it: it asks for no such thing, and refuses by itself a verdict from a page that does not know of the letter.
create or replace function set_rows(t text, rows jsonb, request text DEFAULT NULL::text, seen bigint DEFAULT NULL::bigint, said jsonb DEFAULT NULL::jsonb, edits jsonb DEFAULT NULL::jsonb) RETURNS bigint LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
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
      if d.stage = 'done' and i.sent is null and i.stands is null and v->>'kind' is distinct from 'approve' then perform refuse('changed'); end if;       -- who sent remarks can still approve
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