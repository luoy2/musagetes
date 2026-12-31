-- A start whose answer was lost comes again under the same number, and gets the recording that is there. The number of one over a report stands in the log; words for a text field are in no log, so theirs stands here and goes with them.
alter table recording add column request_id text, add constraint recording_one_start unique (person_id, request_id);

create function begun(t text, request text) returns text language plpgsql stable set search_path = musagetes, pg_temp as $$
declare d recording;                                                          -- the recording that this number opened when it came the first time
begin
  if request is null then return null; end if;
  select * into d from recording where person_id = me() and request_id = request;
  if not found then return (select recording_id from act where person_id = me() and seq = done_before(request, 'started', t)); end if;
  if t is not null then perform refuse('this request id was used for something else', 'MU400'); end if;
  return d.id;
end $$;
create or replace function start_recording(t text, device jsonb default null, request text default null) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare r text;                                                               -- t null: words for a text field
begin
  perform hold_me();
  r := begun(t, request); if r is not null then return r; end if;
  if not exists (select from person where id = me() and speech_allowed_at is not null) then perform refuse('sound may not go to the speech service', 'MU403'); end if;
  if t is not null and not exists (select from todo where id = t and kind = 'report') then perform refuse('not a report', 'MU404'); end if;
  insert into recording (person_id, todo_id, device, work_at, sound_by, request_id) values (me(), t, device, clock_timestamp(), clock_timestamp() + interval '90 s', case when t is null then request end) returning id into r;
  if t is not null then perform note('started', 'person', t, r, '{}', request); end if;
  return r;
end $$;
revoke all on function begun from public; grant execute on function begun to musagetes_app;
