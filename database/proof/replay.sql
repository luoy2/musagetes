-- Proof only: folds the log of one to-do again and says whether it leads to the state that is there. Timers are not part of the log: whether a tap waits is, until when is the session's. Spoken rows are made again from the log alone.
-- Everything it does is undone at the end.
set search_path = musagetes, pg_temp;
create function replay(t text) returns boolean language plpgsql set search_path = musagetes, pg_temp as $$
declare a act; was jsonb; is_now jsonb;
  q constant text := $q$ select jsonb_build_object(
      'todo', (select jsonb_build_array(stage, silent, leaves_at is not null, page, letter_id, opened_at) from todo where id = $1),
      'item', (select jsonb_agg(jsonb_build_array(id, source, said, stands, sent, letter_id, edit, seq) order by id) from item where todo_id = $1 and seq > 0),
      'recording', (select jsonb_agg(jsonb_build_array(id, status, unsent, used, covered) order by id) from recording where todo_id = $1)) $q$;
begin
  perform hold_me(); execute q into was using t;
  begin
    update item set wiped = null where todo_id = t;                             -- or what was deleted for good would refuse to stand again, even for a moment
    delete from item where todo_id = t and source = 'spoken' and id in (select r->>'id' from act, jsonb_array_elements(body->'rows') r where todo_id = t and kind = 'heard');
    update recording set status = 'recording', unsent = false, used = '{}', covered = '{}', work_at = null, sound_by = clock_timestamp() where todo_id = t;
    update item set stands = null, sent = null, letter_id = null, edit = null, seq = 0 where todo_id = t;
    update todo set stage = 'open', silent = false, leaves_at = null, page = 0, letter_id = null, opened_at = null where id = t;
    for a in select * from act where todo_id = t order by seq loop
      if a.kind = 'stopped' then update recording set sound_by = clock_timestamp() where id = a.recording_id; end if;          -- a timer the log does not know
      if a.kind = 'retry' then update recording set sound_by = clock_timestamp() where todo_id = t and a.body->'recordings' ? id; end if;
      perform fold(a);
    end loop;
    execute q into is_now using t; raise exception 'undo' using errcode = 'MU000';
  exception when sqlstate 'MU000' then null; end;
  return was = is_now;
end $$;
grant execute on function replay to musagetes_app; grant delete, update (wiped) on item to musagetes_app;
