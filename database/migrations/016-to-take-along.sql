-- What somebody takes along (export.py) has no sound in which something can still be heard that they deleted: not before it was made silent, and never where that could not be done, because nobody knows its seconds to the word.
-- The service may not see which words were deleted (deleted_rows, stale), so it is told only which sound is whole. Words that were only put otherwise keep their sound.
alter table recording add column if not exists uncut boolean not null default false;         -- something was deleted for good that this sound may still have
-- Of what was cleared before this step nothing here proves that it was cut out of the sound, so all of that counts as not cut.
update recording set uncut = true where shut and not sound_gone;

-- As in step 009, and it writes down what it could not cut out. unsure: whole sentences may have been struck out of what was said, and `struck` does not have the seconds of all of them. The program before this step does not say, so it counts as unsure.
drop function wipe_deleted(text, text, jsonb);
create function wipe_deleted(t text default null, r text default null, struck jsonb default null, unsure boolean default true) returns integer language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare x record; d recording; ids text[]; stay nummultirange; lost nummultirange; sure boolean; other boolean; n int := 0;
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
    n := n + 1; other := unsure and exists (select from stale(me()) s where s.recording_id = x.recording_id);
    perform forget_stale(x.todo_id, x.recording_id, struck); if x.recording_id is null then continue; end if;
    -- The seconds of the rows that stay, and of all else that was understood.
    select range_agg(numrange((p->>0)::numeric, greatest((p->>0)::numeric, (p->>1)::numeric), '[]')) into stay from item, jsonb_array_elements(coalesce(said->'spans', jsonb_build_array(jsonb_build_array(said->'start', said->'end')))) p where recording_id = d.id and coalesce(wiped, 'epoch') = 'epoch';
    select range_agg(q) - coalesce(stay, '{}') into lost from (
      select numrange((said->>'start')::numeric, (said->>'end')::numeric, '[]') from item where recording_id = d.id and wiped > 'epoch' and said ?& '{start,end}' union all
      select numrange((w->>'start')::numeric, greatest((w->>'start')::numeric, (w->>'end')::numeric), '[]') from jsonb_array_elements(d.heard) w) l (q);
    update recording set heard = '[]', tail = '', tail_at = '[]', wipe = false, shut = true, sound_by = null, uncut = uncut or other where id = d.id;
    if d.sound_gone or not d.wipe and ids = '{}' and struck is null then continue; end if;                               -- they only said it in other words: the sound stays as it is
    if stay is null then perform throw_sound(d.id); update recording set looks = '{}' where id = d.id; continue; end if;
    if not sure then update recording set uncut = true where id = d.id; continue; end if;
    -- A little more than each row that stays, as speech begins softly: at most 0.15 s, and never more than half the way to what goes.
    update recording set tries = 0, hush_tries = 0, work_at = clock_timestamp(), hush = (select range_agg(numrange(
        greatest(lower(s) - least(0.15, coalesce((lower(s) - (select max(upper(l)) from unnest(lost) l where upper(l) <= lower(s))) / 2, 0.15)), 0),
        upper(s) + least(0.15, coalesce(((select min(lower(l)) from unnest(lost) l where lower(l) >= upper(s)) - upper(s)) / 2, 0.15)))) from unnest(stay) s)
      where id = d.id and not exists (select from item where recording_id = d.id and coalesce(wiped, 'epoch') = 'epoch' and not said ?& '{start,end}')          -- a row of the old program without its seconds: nobody knows what may go
        and not isempty((select have from sound_of(d.id)));
    if not found then update recording set uncut = true where id = d.id; end if;
  end loop;
  return n;
end $$;

create function sound_to_take() returns setof text language sql stable security definer set search_path = musagetes, pg_temp as $$
  select r.id from recording r where r.person_id = me() and r.todo_id is not null and r.file is not null and r.status <> 'discarded' and not r.wipe and r.hush is null and not r.uncut
    and not exists (select from deleted_rows(me()) d where d.recording_id = r.id) and not exists (select from stale(me()) s where s.recording_id = r.id) $$;
revoke all on function sound_to_take, wipe_deleted from public; grant execute on function sound_to_take, wipe_deleted to musagetes_app;
