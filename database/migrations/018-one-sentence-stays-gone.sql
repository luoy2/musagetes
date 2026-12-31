-- A sentence taken out of a row that stays: a copy from before it still has it, in the words that were spoken or in an earlier wording. So for every wording that goes it is written down which part of it was taken out, in numbers. Kept as long as `erased`.
create table struck (
  todo_id text not null, id text not null, seq bigint not null,                -- the row, and the step that wrote the wording
  at    timestamptz not null default clock_timestamp(),
  gone  int4multirange,                                                       -- the letters of the spoken words that were taken out. Empty: nothing was, it was only put otherwise. Null: nobody can say, or the wording was typed: then all of it counts as taken out
  spans jsonb,                                                                -- the seconds of the row that stay, if they are certain
  primary key (todo_id, id, seq)
);
alter table struck enable row level security;

-- For the program, every minute: the to-dos in which a wording is out of use and was not looked at since the last thing that happened there. While somebody is still looking a report through, nothing is decided.
create function to_judge(who uuid default null) returns table (person_id uuid, todo_id text) language sql stable security definer set search_path = musagetes, pg_temp as $$
  select distinct s.person_id, s.todo_id from stale(who) s join todo t on t.id = s.todo_id where t.stage in ('open', 'done') and s.id <> 'tap'
    and not exists (select from struck x where x.todo_id = s.todo_id and x.id = s.id and x.seq = s.seq and x.at >= (select max(a.at) from act a where a.person_id = s.person_id and a.todo_id = s.todo_id)) $$;
-- What it needs to say which: the wording, null for the spoken words, those with their sentences, and every wording that stays.
create function out_of_use(t text) returns table (id text, seq bigint, was text, said jsonb, heard jsonb, words text[]) language sql stable security definer set search_path = musagetes, pg_temp as $$
  with w as (select * from wordings(me()) x where x.todo_id = t)
  select s.id, s.seq, case when s.recording_id is null then (select concat_ws(' ', v->>'summary', v->>'answer') from act a, lateral (select a.body->'rows'->s.id) r (v) where a.person_id = me() and a.seq = s.seq) end, i.said, r.heard,
      array(select w.words from w where w.id = s.id and w.stays and w.words is not null) || case when s.recording_id is null and exists (select from w where w.id = s.id and w.stays and w.recording_id is not null) then array[i.said->>'quote'] else '{}' end
    from stale(me()) s join item i on i.todo_id = s.todo_id and i.id = s.id left join recording r on r.id = i.recording_id where s.todo_id = t and s.id <> 'tap' $$;
-- Something of that recording was deleted, so a copy in which nobody had listened to it yet gives it to nobody but the person.
create function note_part() returns trigger language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin
  insert into erased select 'part', i.recording_id, clock_timestamp() from item i where i.todo_id = new.todo_id and i.id = new.id and i.recording_id is not null and exists (select from act a where a.person_id = i.person_id and a.seq = new.seq and a.kind = 'heard') on conflict do nothing;
  return null;
end $$;
create trigger note_part after insert or update on struck for each row when (new.gone is null or not isempty(new.gone)) execute function note_part();
create function judged(t text, rows jsonb) returns void language sql security definer set search_path = musagetes, pg_temp as $$
  insert into struck select t, r->>'id', (r->>'seq')::bigint, clock_timestamp(), (r->>'gone')::int4multirange, nullif(r->'spans', 'null') from jsonb_array_elements(rows) r
    where exists (select from stale(me()) s where s.todo_id = t and s.id = r->>'id' and s.seq = (r->>'seq')::bigint) on conflict (todo_id, id, seq) do update set at = excluded.at, gone = excluded.gone, spans = excluded.spans $$;
-- No wording goes without its entry, whoever clears up: the program before this step says nothing.
alter function forget_stale(text, text, jsonb) rename to forget_words;
create function forget_stale(t text, r text, struck_ jsonb) returns void language plpgsql set search_path = musagetes, pg_temp as $$
begin
  insert into struck (todo_id, id, seq) select s.todo_id, s.id, s.seq from stale(me()) s where s.todo_id = t and s.id <> 'tap' and (s.recording_id is null or s.recording_id = r)
    on conflict (todo_id, id, seq) do update set gone = null, spans = null, at = excluded.at where struck.at < (select max(a.at) from act a where a.person_id = me() and a.todo_id = t);
  perform forget_words(t, r, struck_);
end $$;
-- What went before this step: nobody knows any more whether it was a sentence or only put otherwise.
insert into struck (todo_id, id, seq, spans) select i.todo_id, i.id, a.seq, i.said->'spans' from item i join act a on a.person_id = i.person_id and a.todo_id = i.todo_id and a.kind = 'heard' and a.body->'rows' @> jsonb_build_array(jsonb_build_object('id', i.id)) where i.source = 'spoken' and i.wiped is null and not i.said ? 'quote';
insert into struck (todo_id, id, seq) select a.todo_id, v.key, a.seq from act a, jsonb_each(a.body->'rows') v join item i on i.id = v.key where i.todo_id = a.todo_id and i.wiped is null and a.kind = 'set' and v.key <> 'tap' and jsonb_typeof(v.value) = 'object' and v.value->>'kind' = 'note' and not v.value ?| '{summary,answer,quote}' on conflict do nothing;

create or replace function old_erased() returns void language sql security definer set search_path = musagetes, pg_temp as $$ delete from erased where at < clock_timestamp() - interval '60 days'; delete from struck where at < clock_timestamp() - interval '60 days' $$;

-- A restore, as in step 010, with three things more. A connection may be taken up again only if that is so in the database that goes, as the copy does not know what the person did since. Keys that somebody had put new ones in the place of are not good again. And what was struck out of a row is struck out of it again.
alter function erased_here() rename to erased_rows; alter function erase_again(jsonb) rename to erase_rows;
create function erased_here() returns jsonb language sql stable set search_path = musagetes, pg_temp as $$
  with w as (select * from wordings()), x as (select todo_id, id, seq, at, gone, spans from struck
    union all select s.todo_id, s.id, s.seq, clock_timestamp(), null, null from stale() s join todo t on t.id = s.todo_id where s.id <> 'tap' and t.stage in ('open', 'done')                 -- not a minute old: the program has not looked at it
      and not exists (select from struck k where k.todo_id = s.todo_id and k.id = s.id and k.seq = s.seq and k.at >= (select max(a.at) from act a where a.person_id = s.person_id and a.todo_id = s.todo_id)))
  select erased_rows() || jsonb_build_object('lapsed', (select coalesce(jsonb_agg(id), '[]') from credential where lapsed),
    'struck', (select coalesce(jsonb_agg(jsonb_build_array(todo_id, id, seq, at, gone, spans)), '[]') from (select distinct on (todo_id, id, seq) * from x order by todo_id, id, seq, at desc) y
      where not exists (select from w where w.todo_id = y.todo_id and w.id = y.id and w.seq = y.seq and w.stays))) $$;                                                                       -- they put it back since

-- The text without these letters, counted from 0.
create function without_letters(words text, gone int4multirange) returns text language sql immutable set search_path = musagetes, pg_temp as $$
  select btrim(coalesce(string_agg(l, '' order by n), '')) from regexp_split_to_table(words, '') with ordinality x (l, n) where not gone @> (n - 1)::int $$;
create function erase_again(gone jsonb default '{}') returns jsonb language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare n jsonb; ids text[]; list jsonb; x record; kept text; sentences int := 0;
begin
  insert into struck select v->>0, v->>1, (v->>2)::bigint, (v->>3)::timestamptz, (v->>4)::int4multirange, nullif(v->5, 'null') from jsonb_array_elements(gone->'struck') v on conflict (todo_id, id, seq) do update set at = excluded.at, gone = excluded.gone, spans = excluded.spans;
  update person p set seq = greatest(p.seq, (select max(s.seq) from struck s join todo t on t.id = s.todo_id where t.person_id = p.id));                       -- a number stands for one step for ever
  -- A row of which nobody can say what is left goes altogether: typed, or spoken and its sentences are not certain, or its spoken words are gone from the copy too.
  select coalesce(jsonb_agg(v), '[]') into list from jsonb_array_elements(gone->'erased') v where v->>0 <> 'keys';
  list := list || (select coalesce(jsonb_agg(jsonb_build_array('item', i.todo_id || '/' || i.id, a.at)), '[]') from item i join act a on a.person_id = i.person_id and a.seq = i.seq
      left join lateral (select s.* from struck s join act h on h.person_id = i.person_id and h.seq = s.seq and h.kind = 'heard' where s.todo_id = i.todo_id and s.id = i.id order by s.seq desc limit 1) h on true
      left join struck o on o.todo_id = i.todo_id and o.id = i.id and o.seq = i.seq and o.gone is null
    where i.source in ('spoken', 'typed') and i.wiped is null and i.sent is null and i.stands is not null
      and case when not own_words(i.stands) then h.id is not null and h.gone is null when o.id is null then false else i.source = 'typed' or h.id is not null and h.gone is null or not i.said ? 'quote' end);
  -- A row can be in both: after a restore it is written down already, and the next one finds it in the copy again.
  n := erase_rows(gone || jsonb_build_object('erased', (select coalesce(jsonb_agg(jsonb_build_array(what, key, at)), '[]') from (select v->>0, v->>1, max((v->>2)::timestamptz) from jsonb_array_elements(list) v group by 1, 2) x (what, key, at))));
  -- The others: as if the person had put the row in these words, and the ones before are cleared at once. The seconds follow with the next clearing up.
  for x in select i.person_id, i.todo_id, i.recording_id, jsonb_object_agg(i.id, (i.stands - '{quote,answer,by_model}'::text[]) || jsonb_build_object('summary', w.kept)) as rows, jsonb_object_agg(i.id, jsonb_build_object('summary', w.kept)) as edits, count(*) as n
      from item i left join lateral (select s.* from struck s join act h on h.person_id = i.person_id and h.seq = s.seq and h.kind = 'heard' where s.todo_id = i.todo_id and s.id = i.id order by s.seq desc limit 1) h on true
        left join struck o on o.todo_id = i.todo_id and o.id = i.id and o.seq = i.seq and o.gone is null, lateral (select without_letters(i.said->>'quote', coalesce(h.gone, '{}')) as kept) w
      where i.source = 'spoken' and i.wiped is null and i.sent is null and i.stands is not null and i.said ? 'quote' and case when own_words(i.stands) then o.id is not null else not isempty(h.gone) end group by 1, 2, 3 loop
    perform set_config('musagetes.person', x.person_id::text, true), set_config('musagetes.credential', '', true);
    perform note('set', 'person', x.todo_id, null, jsonb_build_object('rows', x.rows, 'edits', x.edits, 'restored', '{}'::jsonb));
    -- Whatever of this recording is cleared with it and has no certain seconds leaves its sound as one that could not be cut.
    update recording set wipe = true, uncut = uncut or exists (select from stale(x.person_id) s left join struck k on k.todo_id = s.todo_id and k.id = s.id and k.seq = s.seq where s.recording_id = x.recording_id and k.gone is distinct from '{}' and k.spans is null) where id = x.recording_id and not sound_gone;
    perform forget_words(x.todo_id, x.recording_id, (select jsonb_object_agg(k.id, k.spans) from stale(x.person_id) s join struck k on k.todo_id = s.todo_id and k.id = s.id and k.seq = s.seq where s.recording_id = x.recording_id and k.spans is not null));
    sentences := sentences + x.n;
  end loop;
  perform set_config('musagetes.person', '', true);
  insert into erased select v->>0, v->>1, (v->>2)::timestamptz from jsonb_array_elements(gone->'erased') v where v->>0 = 'keys' on conflict (what, key) do update set at = greatest(erased.at, excluded.at);
  with old as (update credential c set hash = sha256(convert_to(gen_random_uuid()::text || gen_random_uuid()::text, 'UTF8')) from erased e where e.what = 'keys' and e.key = c.id and c.kind = 'computer' and c.signed_in_at < e.at returning c.id) select coalesce(array_agg(id), '{}') into ids from old;
  delete from ticket where credential_id = any (ids);                         -- the connection stays: its person signs in and says that it is this one
  update credential set lapsed = revoked_at is not null and coalesce(gone->'lapsed', '[]') ? id where kind = 'computer' and (lapsed or coalesce(gone->'lapsed', '[]') ? id);
  return n || jsonb_build_object('sentences', sentences, 'connections with older keys', cardinality(ids));
end $$;
revoke all on function to_judge, out_of_use, judged, note_part, forget_stale, without_letters, erased_here, erase_again from public;
grant execute on function to_judge, out_of_use, judged to musagetes_app;
