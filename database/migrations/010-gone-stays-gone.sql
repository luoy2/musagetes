-- What was deleted for good stays deleted when an older copy of the database takes the place of this one. The copy does not know what went after it was made, so that is written down here:
-- what kind of thing, its name and when the person deleted it, nothing of what it said, and of an account only a digest of its number. For sixty days, longer than any copy is kept.
create table erased (
  what text not null check (what in ('person', 'item', 'recording', 'part', 'credential', 'back', 'read', 'aside')),        -- item: to-do/row. recording: all of it was thrown away; part: something of it. credential: a phone, browser or computer that may not come in any more. No deletions, and only a restore writes them: back, a row that a letter had and that the person took back; read, aside, a letter that needs no telling any more
  key  text not null,
  at   timestamptz not null default clock_timestamp(),                        -- the moment of the deletion, not of the clearing up, and the same after every restore: what came later under the same name stays
  primary key (what, key)
);
alter table erased enable row level security;
create function digest_of(who uuid) returns text language sql immutable set search_path = '' as $$ select encode(sha256(convert_to(who::text, 'UTF8')), 'hex') $$;
-- When what act `s` had written into a row was deleted. An act of a restore names the moment that it repeats (`restored`), or none: then it only took back what had not left yet. Null as well for words that were put right with others.
create function ended(a act, row_ text) returns timestamptz language sql stable set search_path = musagetes, pg_temp as $$
  select case when a.body ? 'restored' then (a.body->'restored'->>row_)::timestamptz when a.kind = 'set' and a.body->'rows'->row_->>'kind' = 'note' then null else a.at end $$;
create function next_over(t text, s bigint) returns act language sql stable set search_path = musagetes, pg_temp as $$
  select e.* from act e where e.todo_id = t and e.seq > s and (e.kind = 'set' and e.body->'rows' ? 'tap' or e.kind = 'back' and e.body->'ids' ? 'tap') order by e.seq limit 1 $$;
-- Whether nothing of a recording is left to anybody: every piece was listened to, and every row of it was deleted. A row that a letter had is one that stays.
create function all_gone(d recording) returns boolean language sql stable set search_path = musagetes, pg_temp as $$
  select (select have <@ d.used from sound_of(d.id)) and not exists (select from item i where i.recording_id = d.id and coalesce(i.wiped, 'epoch') = 'epoch' and not exists (select from deleted_rows(i.person_id) g where g.todo_id = i.todo_id and g.id = i.id)) $$;

-- When something of a recording was last deleted, or all of it thrown away.
create function sound_ended(d recording) returns timestamptz language sql stable set search_path = musagetes, pg_temp as $$
  select coalesce(greatest((select max(ended(a, i.id)) from item i join act a on a.person_id = i.person_id and a.seq = i.seq where i.recording_id = d.id and i.stands is null and i.sent is null),
    (select max(ended(a, '')) from act a where a.recording_id = d.id and a.kind = 'discarded' or a.todo_id = d.todo_id and a.kind = 'drop')), clock_timestamp()) $$;

create function note_erased() returns trigger language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare w text := 'item'; k text; t timestamptz := clock_timestamp();
begin
  case tg_table_name
    when 'person' then w := 'person'; k := digest_of(old.id);
    when 'item' then k := new.todo_id || '/' || new.id; t := (select ended(a, new.id) from act a where a.person_id = new.person_id and a.seq = new.seq);
    when 'act' then k := new.todo_id || '/tap'; t := (select ended(a, 'tap') from next_over(new.todo_id, new.seq) a);                                   -- words in the place of a verdict
    when 'recording' then
      if new.status = 'discarded' or all_gone(new) then w := 'recording';
      elsif old.wipe or exists (select from item where recording_id = new.id and wiped > 'epoch') then w := 'part'; else return null; end if;             -- else they only said it in other words
      k := new.id; t := sound_ended(new);
    when 'credential' then
      if new.revoked_at is null then delete from erased where what = 'credential' and key = new.id; return null; end if;                                 -- it was let in again
      w := 'credential'; k := new.id; t := new.revoked_at;
  end case;
  if t is not null then insert into erased values (w, k, t) on conflict (what, key) do update set at = greatest(erased.at, excluded.at) where excluded.what in ('item', 'credential'); end if; return null;
end $$;
create trigger note_erased after delete on person for each row execute function note_erased();
create trigger note_erased after update of wiped on item for each row when (old.wiped is null and new.wiped is not null) execute function note_erased();
create trigger note_erased after update of body on act for each row when (new.kind = 'set' and old.body->'rows'->'tap' ? 'summary' and not coalesce(new.body->'rows'->'tap' ? 'summary', false)) execute function note_erased();
create trigger note_discarded after update of status on recording for each row when (new.status = 'discarded' and old.status <> 'discarded' and new.todo_id is not null) execute function note_erased();
create trigger note_erased after update of shut on recording for each row when (new.shut and not old.shut) execute function note_erased();
create trigger note_erased after update of revoked_at on credential for each row when ((old.revoked_at is null) <> (new.revoked_at is null) and new.kind <> 'link') execute function note_erased();

-- What was deleted before this step, as far as the tables still say it.
insert into erased select 'item', i.todo_id || '/' || i.id, ended(a, i.id) from item i join act a on a.person_id = i.person_id and a.seq = i.seq where i.wiped > 'epoch' and ended(a, i.id) is not null;
insert into erased select case when r.status = 'discarded' or r.sound_gone and all_gone(r) then 'recording' else 'part' end, r.id, sound_ended(r)
  from recording r where r.todo_id is not null and (r.status = 'discarded' or r.shut and exists (select from item i where i.recording_id = r.id and i.wiped > 'epoch') or exists (select from act a where a.todo_id = r.todo_id and a.kind = 'drop' and a.body->'used' ? r.id));
insert into erased select 'credential', id, revoked_at from credential where revoked_at is not null and kind <> 'link';

-- All of that, what was deleted and is only waiting to be cleared away, and which letters were read or are out of date. This is asked of the database that goes. What is struck out on a page that is still being looked through is not deleted yet.
create function erased_here() returns jsonb language sql stable set search_path = musagetes, pg_temp as $$
  with recursive waiting as (select g.todo_id, g.id, g.recording_id, ended(a, g.id) as at from deleted_rows() g join todo t on t.id = g.todo_id join act a on a.person_id = g.person_id and a.seq = g.seq
      where t.stage in ('open', 'done') or exists (select from act l where l.todo_id = g.todo_id and l.kind in ('left', 'drop') and l.seq >= g.seq)),
  sound as (select r from recording r where r.todo_id is not null and (r.wipe or r.id in (select recording_id from waiting))),
  unread as (select id, body from message m where read_at is null and aside_at is null and replaced_by is null and not exists (select from item i where i.letter_id = m.id and i.stands is distinct from i.sent)          -- they were about to change it
    union all select m.id, m.body from message m join unread u on u.id = m.replaced_by where m.read_at is null and m.aside_at is null and (u.body->'rows') @> (m.body->'rows') and coalesce(u.body->'withdrawn', '[]') @> coalesce(m.body->'withdrawn', '[]')),          -- another took its place, and says all of it as well
  x as (select what, key, at from erased
    union all select 'item', todo_id || '/' || id, at from waiting
    union all select 'item', s.todo_id || '/tap', ended(e, 'tap') from stale() s, next_over(s.todo_id, s.seq) e where s.id = 'tap'
    union all select case when (r).sound_by is null and all_gone(r) then 'recording' else 'part' end, (r).id, sound_ended(r) from sound where not exists (select from erased where what in ('recording', 'part') and key = (r).id)
    -- A row that a letter had, and that the person does not want any more: they took it back, or put words in the place of the approval. As long as the last letter that the session got about it still says it, it has to stand there: the session believes in it.
    union all select 'back', i.todo_id || '/' || i.id, a.at from item i join act a on a.person_id = i.person_id and a.seq = i.seq where a.at > clock_timestamp() - interval '60 days' and not a.body ? 'restored'
      and case when i.stands is null then i.sent is not null or exists (select from act l where l.todo_id = i.todo_id and l.kind = 'left' and l.seq > i.seq and l.body->'withdrawn' ? i.id) else i.source = 'tap' and i.stands->>'kind' <> 'approve' end
      and not coalesce((select (m.body->'rows') @> jsonb_build_array(jsonb_build_object('id', i.id) || case when i.source = 'tap' then '{"kind": "approve"}' else '{}'::jsonb end) from message m where m.todo_id = i.todo_id and m.by = 'person' and coalesce(m.read_at, m.handed_at) is not null
        and ((m.body->'rows') @> jsonb_build_array(jsonb_build_object('id', i.id)) or (m.body->'withdrawn') @> jsonb_build_array(jsonb_build_object('id', i.id))) order by m.act desc limit 1), false)
    union all select case when read_at is null then 'aside' else 'read' end, id, coalesce(read_at, aside_at, told_at, at) from message where at > clock_timestamp() - interval '60 days' and id not in (select id from unread))
  select jsonb_build_object('erased', (select coalesce(jsonb_agg(jsonb_build_array(what, key, at)), '[]') from (select what, key, max(at) as at from x where at is not null group by 1, 2) y),
    'dropped', (select coalesce(jsonb_agg(jsonb_build_array(key, at)), '[]') from dropped)) $$;

-- And this of the one that takes its place, before anybody uses it: what the other one had written down is added, never taken away, and all of it is deleted again. All of it or nothing.
-- After it nothing leaves by itself, and no session hears a second time what it has heard. A letter that the other one does not know of (the way back to a newer copy) stays as it is, and so do all of them without `gone`.
create function erase_again(gone jsonb default '{}') returns jsonb language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare x record; a act; persons int; credentials int; items int := 0; recordings int := 0; parts text[] := '{}'; back int := 0; letters int;
begin
  insert into erased select v->>0, v->>1, (v->>2)::timestamptz from jsonb_array_elements(gone->'erased') v on conflict (what, key) do update set at = case when excluded.what in ('item', 'credential', 'back') then greatest(erased.at, excluded.at) else least(erased.at, excluded.at) end;
  insert into dropped select v->>0, (v->>1)::timestamptz from jsonb_array_elements(gone->'dropped') v on conflict (key) do update set at = greatest(dropped.at, excluded.at);
  delete from person p using erased e where e.what = 'person' and e.key = digest_of(p.id); get diagnostics persons = row_count;
  update credential c set revoked_at = e.at from erased e where e.what = 'credential' and e.key = c.id and c.revoked_at is null and c.created_at <= e.at; get diagnostics credentials = row_count;
  delete from ticket t using credential c where c.person_id = t.person_id and c.id = t.credential_id and c.revoked_at is not null;
  delete from message where by = 'service' and body ? 'live';                 -- what a session was told while they talked: the letter counts
  delete from recording where todo_id is null;                                -- words for a field that is not open any more
  -- What the person had taken back does not stand again: the next letter of that to-do would say it once more. Nobody is told, the session knows it.
  with gone_ as (update item i set sent = null, letter_id = null, stands = case when i.stands is distinct from i.sent then i.stands end from erased e, act l where e.what = 'back' and e.key = i.todo_id || '/' || i.id and i.sent is not null
      and l.person_id = i.person_id and l.seq = i.seq and (l.at < e.at or l.at = e.at and i.stands is distinct from i.sent) returning i.todo_id, i.id)
    update todo t set letter_id = null, stage = case when t.stage = 'done' then 'open' else t.stage end where id in (select todo_id from gone_) and not exists (select from item i where i.todo_id = t.id and i.sent is not null and (i.todo_id, i.id) not in (select * from gone_));
  -- The words go at once: while somebody is still looking a report through, a row that was only taken back stands there struck out, and one tap brings it back. A verdict has no such place; the clearing up of every minute takes its words.
  for x in select i.person_id, i.todo_id, array_agg(i.id) filter (where i.stands is not null) as ids, jsonb_object_agg(i.id, e.at) as times, array_agg(i.id) filter (where i.source <> 'tap') as words, array_agg(distinct i.recording_id) filter (where i.recording_id is not null) as sounds, count(*) as n
      from item i join erased e on e.what = 'item' and e.key = i.todo_id || '/' || i.id
      where i.source <> 'question' and i.wiped is null and case when i.source = 'tap' then i.stands->>'kind' = 'note' and i.stands is distinct from i.sent else i.sent is null end
        and not exists (select from act l where l.person_id = i.person_id and l.seq = i.seq and l.at > e.at) group by 1, 2 loop
    perform set_config('musagetes.person', x.person_id::text, true), set_config('musagetes.credential', '', true);
    if x.ids is not null then perform note('back', 'person', x.todo_id, null, jsonb_build_object('ids', to_jsonb(x.ids), 'restored', x.times)); end if;
    update act l set kept = false where l.person_id = x.person_id and l.todo_id = x.todo_id and l.kind = 'set' and l.body->'rows' ? 'tap' and 'tap' = any (x.ids);          -- step 009 keeps every wording of a copy that is older
    update act l set body = without_words(l.kind, l.body, x.words) where l.person_id = x.person_id and l.todo_id = x.todo_id and l.kind in ('heard', 'set', 'imported') and x.words is not null;
    update item set said = present(jsonb_build_object('start', said->'start', 'end', said->'end')), edit = null, wiped = clock_timestamp() where person_id = x.person_id and todo_id = x.todo_id and id = any (x.words);
    update recording set wipe = true where id = any (x.sounds) and not sound_gone; items := items + x.n;                                     -- their seconds in the sound: as soon as nobody is looking through it
  end loop;
  -- What was waiting to leave by itself: as if the person had taken it back. Perhaps they had, or it has left long ago.
  for x in select t.person_id, t.id, (select array_agg(i.id) from item i where i.todo_id = t.id and i.stands is distinct from i.sent) as ids from todo t where t.leaves_at is not null loop
    perform set_config('musagetes.person', x.person_id::text, true), set_config('musagetes.credential', '', true);
    if x.ids is not null then perform note('back', 'person', x.id, null, jsonb_build_object('ids', to_jsonb(x.ids), 'restored', '{}'::jsonb)); back := back + cardinality(x.ids); end if;
    update todo set leaves_at = null where id = x.id;
  end loop;
  -- What was read, or taken back or replaced before anybody read it: it stays as it is and is not told again.
  update message m set read_at = r.at, aside_at = case when r.at is null then greatest(clock_timestamp(), m.told_at + interval '1 ms') end, announce_at = null, warn_at = null
    from message l left join erased r on r.what = 'read' and r.key = l.id where m.id = l.id and m.read_at is null and m.aside_at is null and m.replaced_by is null and exists (select from erased e where e.what in ('read', 'aside') and e.key = m.id); get diagnostics letters = row_count;
  -- Thrown away altogether: it goes, whatever the copy knew of it. Something of it deleted, and the copy has or expects sound that nobody has listened to: nobody can say which words those were, so only the person has it listened to (`tried`).
  for x in select r.person_id, r.todo_id, r.id, bool_or(e.what = 'recording') as whole, bool_and(r.sound_by is null and r.status not in ('recording', 'stopped', 'failed') and (select have <@ r.used from sound_of(r.id))) as heard
      from recording r join erased e on e.what in ('recording', 'part') and e.key = r.id where r.status <> 'discarded' and not r.sound_gone group by 1, 2, 3 loop
    perform set_config('musagetes.person', x.person_id::text, true), set_config('musagetes.credential', '', true);
    if x.whole and not exists (select from item where recording_id = x.id and sent is not null) then
      a := note('discarded', 'person', x.todo_id, x.id, '{"restored": {}}'); perform throw_sound(x.id); update recording set shut = true, wipe = false where id = x.id; perform settle(x.todo_id, a); recordings := recordings + 1;
    elsif x.heard then update recording set shut = true where id = x.id;       -- a piece that comes now comes too late, as it did there
    else
      update recording set work_at = null, run = null, heard = '[]', passed = 0, tail = '', tail_at = '[]' where id = x.id;          -- from the beginning, or a piece in the middle would be left out
      perform note('failed', 'service', x.todo_id, x.id, jsonb_build_object('error', 'restored', 'used', (select have from sound_of(x.id)), 'restored', '{}'::jsonb)); parts := parts || x.todo_id;
    end if;
  end loop;
  update todo set notify_at = null where id = any (parts) and id not in (select distinct on (person_id) id from todo where id = any (parts) order by person_id, added_at desc);          -- the phone rings once, however many there are
  perform set_config('musagetes.person', '', true);
  return jsonb_build_object('accounts', persons, 'rows', items, 'recordings', recordings, 'recordings to try again', cardinality(parts), 'connections', credentials, 'taken back before leaving', back, 'letters not told again', letters);
end $$;
-- As before, and one that a restore has stopped counts as tried to its end, whatever still comes: it is taken, and only the person has it listened to.
create or replace function tried(d recording) returns int4multirange language sql stable set search_path = musagetes, pg_temp as $$
  select case when d.status = 'failed' and d.error = 'restored' then '{[0,)}' else d.used + case when d.status = 'failed' then coalesce((select (a.body->>'used')::int4multirange from act a where a.recording_id = d.id and a.kind = 'failed' order by a.seq desc limit 1), '{}') else '{}' end end $$;
create function old_erased() returns void language sql security definer set search_path = musagetes, pg_temp as $$ delete from erased where at < clock_timestamp() - interval '60 days' $$;
revoke all on function digest_of, ended, next_over, all_gone, sound_ended, note_erased, erased_here, erase_again, old_erased from public;
grant execute on function old_erased to musagetes_app;
