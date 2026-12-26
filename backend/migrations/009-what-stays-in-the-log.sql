-- The log keeps what was sent and what still stands. Every other wording goes, the words that were spoken too when the person has put their own in their place.
-- Which step wrote a wording decides that, never how it reads: two may be alike, and one may be kept in several forms. This replaces the search by words of the step before.

-- The step itself touches nothing that is there; what the program before it was about to clear is cleared by this one.
update act set kept = true where not kept and todo_id not in (select u.todo_id from unsaid() u);

create function own_words(j jsonb) returns boolean language sql immutable set search_path = musagetes, pg_temp as $$ select j ?| '{summary,answer}' and coalesce(j->>'kind', '') not in ('approve', 'none') $$;
-- Every wording of a row, the step that wrote it, and whether it stays: it stands now, or it stood when a letter left. The spoken words also stay as long as a wording that stays still quotes them: such a row was only moved.
create function wordings(who uuid default null) returns table (person_id uuid, todo_id text, seq bigint, id text, recording_id text, words text, stays boolean) language sql stable set search_path = musagetes, pg_temp as $$
  with w as (
    select a.person_id, a.todo_id, a.seq, v.key as id, null::text as recording_id, v.value->>'summary' as words, v.value ? 'quote' as quotes, own_words(v.value) as own
      from act a, jsonb_each(a.body->'rows') v where a.kind = 'set' and not a.kept and (who is null or a.person_id = who) and jsonb_typeof(v.value) = 'object'
    union all select a.person_id, a.todo_id, a.seq, v->>'id', a.recording_id, null, true, true
      from act a, jsonb_array_elements(a.body->'rows') v where a.kind = 'heard' and not a.kept and (who is null or a.person_id = who) and v->'said' ?| '{quote,summary}'
    -- Words for a row that is out of the letter, from a page that still showed it: they stand only in the correction beside it. The same words as in the correction before are only carried on.
    union all select a.person_id, a.todo_id, a.seq, v.key, null, null, null, true
      from act a, jsonb_each(a.body->'edits') v where a.kind = 'set' and not a.kept and (who is null or a.person_id = who) and not a.body ? 'undoes' and a.body->'rows'->v.key = 'null' and jsonb_typeof(v.value) = 'object' and v.value ?| '{summary,answer}'
        and not exists (select from (select p.body->'edits'->v.key as e from act p where p.todo_id = a.todo_id and p.kind = 'set' and p.seq < a.seq and p.body->'edits' ? v.key order by p.seq desc limit 1) q
          where q.e->'summary' is not distinct from v.value->'summary' and q.e->'answer' is not distinct from v.value->'answer')),
  s as (select w.*, w.quotes is not null and (i.stands is not null and i.seq = w.seq or exists (select from act l where l.todo_id = w.todo_id and l.kind = 'left' and l.seq > w.seq and l.body->'rows' ? w.id
      and not exists (select from act e where e.todo_id = w.todo_id and e.seq > w.seq and e.seq < l.seq and (e.kind = 'set' and e.body->'rows' ? w.id or e.kind = 'back' and e.body->'ids' ? w.id)))) as stood
    from w join item i on i.person_id = w.person_id and i.todo_id = w.todo_id and i.id = w.id where i.source in ('spoken', 'typed', 'tap') and i.wiped is null)
  select s.person_id, s.todo_id, s.seq, s.id, s.recording_id, s.words, s.stood or s.recording_id is not null and exists (select from s q where q.person_id = s.person_id and q.todo_id = s.todo_id and q.id = s.id and q.quotes and q.stood)
    from s where s.own $$;
-- What goes. A row that was deleted altogether goes the way of the step before (`deleted_rows`).
create function stale(who uuid default null) returns table (person_id uuid, todo_id text, seq bigint, id text, recording_id text) language sql stable set search_path = musagetes, pg_temp as $$
  select w.person_id, w.todo_id, w.seq, w.id, w.recording_id from wordings(who) w where not w.stays and not exists (select from deleted_rows(w.person_id) d where d.todo_id = w.todo_id and d.id = w.id) $$;
-- For the program: the rows of a recording whose spoken words go, and every wording that stays. It says which whole sentences were struck.
create function reworded(r text) returns table (id text, said jsonb, words text[]) language sql stable security definer set search_path = musagetes, pg_temp as $$
  select i.id, i.said, array(select w.words from wordings(me()) w where w.todo_id = i.todo_id and w.id = i.id and w.stays and w.words is not null)
    from item i join stale(me()) s on s.person_id = i.person_id and s.todo_id = i.todo_id and s.id = i.id and s.recording_id = i.recording_id where i.person_id = me() and i.recording_id = r $$;

-- A wording is in the act that wrote it, in the correction beside it, in the note of what was there before a later act, and in the row. So the log is gone through from the beginning, and it is known at every step who wrote what stands and what stands in the correction.
-- struck: of a row that lost whole sentences, the seconds that stay. An act whose `was` held such words cannot be taken back any more.
create function forget_stale(t text, r text, struck jsonb) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare a act; b jsonb; k text; v jsonb; me_ text; own boolean; by_ text; dead text[]; spoken text[]; stands_by jsonb := '{}'; edit_by jsonb := '{}'; before jsonb := '{}'; was_ jsonb; first jsonb := '{}';
  gone constant text[] := '{summary,answer,quote,by_model}';
begin
  select coalesce(array_agg(s.seq || ' ' || s.id) filter (where s.recording_id is null), '{}'), coalesce(array_agg(s.id) filter (where s.recording_id = r), '{}') into dead, spoken from stale(me()) s where s.todo_id = t;
  if dead = '{}' and spoken = '{}' then return; end if;
  dead := dead || array(select 'spoken ' || x from unnest(spoken) x);
  for a in select * from act where todo_id = t and kind in ('heard', 'set', 'back') order by seq loop
    b := a.body;
    if a.kind = 'heard' then
      stands_by := stands_by || coalesce((select jsonb_object_agg(x->>'id', 'spoken ' || (x->>'id')) from jsonb_array_elements(b->'rows') x), '{}');
      b := b || jsonb_build_object('rows', (select coalesce(jsonb_agg(case when x->>'id' = any (spoken) then x || jsonb_build_object('said', (x->'said') - gone || present(jsonb_build_object('spans', struck->(x->>'id'))), 'stands', (x->'stands') - gone) else x end order by n), '[]')
        from jsonb_array_elements(b->'rows') with ordinality y (x, n)));
    elsif a.kind = 'back' then stands_by := stands_by - array(select jsonb_array_elements_text(b->'ids'));                      -- what a letter had stands again; the correction stays what it was
    else
      for k, v in select * from jsonb_each(a.body->'rows') loop
        me_ := a.seq || ' ' || k; own := coalesce(own_words(nullif(v, 'null')), false);
        if stands_by->>k = any (dead) or edit_by->>k = any (dead) then b := b - 'was'; end if;
        before := before || jsonb_build_object(me_, jsonb_build_object('edit', edit_by->k, 'stands', stands_by->k)); was_ := before->((a.body->>'undoes') || ' ' || k);
        -- Taking back puts the row and its correction back, and they may be two: a letter had one, and the other was put aside. Only when one step wrote both is the correction what this step writes.
        by_ := case when a.body ? 'undoes' and (not own or was_->'edit' is distinct from was_->'stands') then was_->>'edit' when own then me_ when v ? 'quote' then 'spoken ' || k when me_ = any (dead) then me_ else edit_by->>k end;
        if own and me_ = any (dead) then b := jsonb_set(b, array['rows', k], v - gone); elsif v ? 'quote' and k = any (spoken) then b := jsonb_set(b, array['rows', k], v - 'quote'); end if;
        if by_ = any (dead) and jsonb_typeof(b->'edits'->k) = 'object' then b := jsonb_set(b, array['edits', k], (b->'edits'->k) - gone); end if;
        if me_ = any (dead) and jsonb_typeof(b->'said'->k) = 'object' then
          b := jsonb_set(b, array['said', k], (b->'said'->k) - gone); if not first ? k then update item set said = said - gone where todo_id = t and id = k and source = 'typed'; end if;
        end if;
        if a.body->'said' ? k then first := first || jsonb_build_object(k, true); end if;
        stands_by := case when own then stands_by || jsonb_build_object(k, me_) when v ? 'quote' then stands_by || jsonb_build_object(k, 'spoken ' || k) else stands_by - k end;
        if jsonb_typeof(a.body->'edits'->k) = 'object' then edit_by := edit_by || jsonb_build_object(k, by_); end if;
      end loop;
    end if;
    if b <> a.body and not a.kept then update act set body = b where person_id = a.person_id and seq = a.seq; end if;
  end loop;
  update item set edit = edit - gone where todo_id = t and edit is not null and edit_by->>id = any (dead);
  update item set said = said - gone || present(jsonb_build_object('spans', struck->id)) where todo_id = t and recording_id = r and id = any (spoken);
end $$;
create or replace function to_wipe(who uuid default null) returns table (person_id uuid, todo_id text, recording_id text) language sql stable security definer set search_path = musagetes, pg_temp as $$
  with x as (select i.person_id, i.todo_id, i.recording_id from deleted_rows(who) i union select s.person_id, s.todo_id, s.recording_id from stale(who) s union select r.person_id, r.todo_id, r.id from recording r where r.wipe and (who is null or r.person_id = who))
  select x.person_id, x.todo_id, x.recording_id from x join todo t on t.id = x.todo_id left join recording r on r.id = x.recording_id
  where t.stage in ('open', 'done') and t.leaves_at is null and not exists (select from act a where a.todo_id = t.id and a.at > clock_timestamp() - interval '10 min')
    and (r.id is null or r.run is null and r.work_at is null and r.status in ('heard', 'silent', 'sent', 'discarded')
      and (r.status = 'discarded' or r.sound_gone or r.sound_by is null and (select s.have <@ r.used                           -- what has come is listened to first, however old it is: the phone has thrown it away
          and (r.started_at < clock_timestamp() - interval '7 days' or r.expected is not null and isempty(s.missing)) from sound_of(r.id) s))) $$;
drop function wipe_deleted(text, text);
create function wipe_deleted(t text default null, r text default null, struck jsonb default null) returns integer language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare x record; d recording; ids text[]; stay nummultirange; lost nummultirange; sure boolean; n int := 0;
begin
  perform hold_me();
  for x in select * from to_wipe(me()) w where t is null or w.todo_id = t and w.recording_id is not distinct from r loop
    if x.recording_id is not null then                                        -- a piece may be on its way in: it is there before this, or it finds the recording shut
      select * into d from recording where id = x.recording_id for update;
      continue when not exists (select from to_wipe(me()) w where w.recording_id = x.recording_id);
    end if;
    ids := array(select id from deleted_rows(me()) i where i.todo_id = x.todo_id and i.recording_id is not distinct from x.recording_id);
    -- All but the rows that stay will be silent. So the seconds of each row have to be those that were heard (`exact`): shared out by length, they may lie over the row beside it. Else the sound waits for its thirty days.
    sure := not exists (select from item where recording_id = x.recording_id and coalesce(wiped, 'epoch') = 'epoch' and said->'exact' is distinct from 'true');
    update act a set body = without_words(a.kind, a.body, ids) where a.person_id = me() and a.todo_id = x.todo_id and a.kind in ('heard', 'set', 'imported') and cardinality(ids) > 0;
    update item set said = case when source = 'tap' then said else present(jsonb_build_object('start', said->'start', 'end', said->'end')) end, edit = null, wiped = clock_timestamp() where person_id = me() and todo_id = x.todo_id and id = any (ids);
    n := n + 1;
    perform forget_stale(x.todo_id, x.recording_id, struck); if x.recording_id is null then continue; end if;
    -- The seconds of the rows that stay, and of all else that was understood.
    select range_agg(numrange((p->>0)::numeric, greatest((p->>0)::numeric, (p->>1)::numeric), '[]')) into stay from item, jsonb_array_elements(coalesce(said->'spans', jsonb_build_array(jsonb_build_array(said->'start', said->'end')))) p where recording_id = d.id and coalesce(wiped, 'epoch') = 'epoch';
    select range_agg(q) - coalesce(stay, '{}') into lost from (
      select numrange((said->>'start')::numeric, (said->>'end')::numeric, '[]') from item where recording_id = d.id and wiped > 'epoch' and said ?& '{start,end}' union all
      select numrange((w->>'start')::numeric, greatest((w->>'start')::numeric, (w->>'end')::numeric), '[]') from jsonb_array_elements(d.heard) w) l (q);
    update recording set heard = '[]', tail = '', tail_at = '[]', wipe = false, shut = true, sound_by = null where id = d.id;
    if d.sound_gone or not d.wipe and ids = '{}' and struck is null then continue; end if;                               -- they only said it in other words: the sound stays as it is
    if stay is null then perform throw_sound(d.id); update recording set looks = '{}' where id = d.id; continue; end if;
    if not sure then continue; end if;
    -- A little more than each row that stays, as speech begins softly: at most 0.15 s, and never more than half the way to what goes.
    update recording set tries = 0, hush_tries = 0, work_at = clock_timestamp(), hush = (select range_agg(numrange(
        greatest(lower(s) - least(0.15, coalesce((lower(s) - (select max(upper(l)) from unnest(lost) l where upper(l) <= lower(s))) / 2, 0.15)), 0),
        upper(s) + least(0.15, coalesce(((select min(lower(l)) from unnest(lost) l where lower(l) >= upper(s)) - upper(s)) / 2, 0.15)))) from unnest(stay) s)
      where id = d.id and not exists (select from item where recording_id = d.id and coalesce(wiped, 'epoch') = 'epoch' and not said ?& '{start,end}')          -- a row of the old program without its seconds: nobody knows what may go
        and not isempty((select have from sound_of(d.id)));
  end loop;
  return n;
end $$;
drop function forget_unsaid; drop function unsaid; drop function as_kept;

revoke all on function own_words, wordings, stale, reworded, forget_stale, wipe_deleted from public;
grant execute on function reworded, wipe_deleted to musagetes_app;
