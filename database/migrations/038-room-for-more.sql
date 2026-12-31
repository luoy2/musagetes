-- What is built upon this may have tables of its own, and people in them. These three are asked about those, and here they know nothing:
-- more_erased, what a restore has to take along of them, under names of their own. erase_more, after a restore, with all that was taken along: gives what whoever restores is told. old_more, every hour: what has been gone for long enough.
-- Whoever builds upon this makes them in a step of its own that comes before this one, so that nothing of theirs is missing in between.
-- Without them a database is left alone when it has a table with something in it that no step of this program made: it is in use by one that has more upon it.
do $do$ declare t text; begin if to_regprocedure('more_erased()') is null then
for t in select tablename from pg_tables where schemaname = 'musagetes' and tablename <> all ('{act,announced,announcement,auth_due,called,counted,credential,dropped,erased,file,health,item,listener,message,number,person,piece,post,recording,removed,review,sentence,session,struck,ticket,todo,used,used_before}') loop
  execute format('select %L where exists (select from %I)', t, t) into t;
  if t is not null then raise exception 'this database belongs to a program that has more upon it than this one: there is something in the table %. If nobody needs that any more, empty it, and once more', t; end if;
end loop;
create function more_erased() returns jsonb language sql stable set search_path = musagetes, pg_temp as $$ select '{}'::jsonb $$;
create function erase_more(gone jsonb) returns jsonb language sql set search_path = musagetes, pg_temp as $$ select '{}'::jsonb $$;
create function old_more() returns void language sql set search_path = musagetes, pg_temp as $$ $$;
-- One from before may still give somebody the larger allowance.
create or replace function pays() returns boolean language sql stable set search_path = musagetes, pg_temp as $$ select false $$;
end if; end $do$;
revoke all on function more_erased, erase_more, old_more from public;

-- As in step 034, and new: the computers that are switched off, for a backup from before that would let them hear and write again; and among the sentences those that any session was told of, for a backup from before that would call the sessions a second time for the same thing.
create or replace function erased_here() returns jsonb language sql stable set search_path = musagetes, pg_temp as $$
  select erased_words() || jsonb_build_object('auth', jsonb_build_object('asked', (select coalesce(jsonb_agg(subject), '[]') from person where auth_asked is not null), 'due', (select coalesce(jsonb_object_agg(subject, at), '{}') from auth_due)),
    'numbers', (select coalesce(jsonb_agg(id), '[]') from number where gone_at is not null),
    'sentences', (select coalesce(jsonb_agg(id), '[]') from sentence s where todo_id is not null or coalesce(out_at, read_at, given_at) is not null or exists (select from called c where c.sentence_id = s.id)),
    'off', (select coalesce(jsonb_agg(id), '[]') from credential where not board),
    'reports', (select coalesce(jsonb_agg(id), '[]') from (select key from erased where what = 'todo' union select id from todo where drop_at is not null) x (id))) || more_erased() $$;
create or replace function erase_again(gone jsonb default '{}') returns jsonb language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare n jsonb; k int;
begin
  delete from review where digest_of(person_id) in (select key from erased where what = 'person' union all select v->>1 from jsonb_array_elements(gone->'erased') v where v->>0 = 'person');
  update person set auth_asked = clock_timestamp() where auth_asked is null and issuer = 'https://accounts.google.com' and subject in (select jsonb_array_elements_text(gone->'auth'->'asked'));          -- before anybody goes: whoever does is written down then
  n := erase_words(gone); n := n || erase_more(gone);
  insert into auth_due select key, value::timestamptz from jsonb_each_text(gone->'auth'->'due') on conflict (subject) do update set at = excluded.at;          -- as it stood before the restore, not as in the backup
  insert into auth_due select x, clock_timestamp() + interval '7 days' from jsonb_array_elements_text(gone->'auth'->'asked') x where not exists (select from person p where p.subject = x and p.issuer = 'https://accounts.google.com') on conflict (subject) do update set at = excluded.at;          -- who came only after the backup: they may come back, or this restore may be taken back
  insert into erased select 'number', v from jsonb_array_elements_text(gone->'numbers') v on conflict do nothing; delete from number where id in (select key from erased where what = 'number');
  delete from sentence where id in (select key from erased where what = 'sentence');
  delete from sentence where todo_id is null and id in (select jsonb_array_elements_text(gone->'sentences')); get diagnostics k = row_count; n := n || jsonb_build_object('said to any agent', k);
  update credential set board = false where board and id in (select jsonb_array_elements_text(gone->'off'));
  update review set open = false; perform review_put() from review where for_reviewers(person_id);
  perform set_config('musagetes.person', '', true), set_config('musagetes.credential', '', true); return n;
end $$;
-- As in step 022, and new: old_more, and erase_more above. Written down once more for the databases that did that step in another wording.
create or replace function erase_words(gone jsonb default '{}') returns jsonb language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare d todo; reports int := 0;
begin
  -- A whole report first: nothing of it is looked at any more. No session is told, it was told there; whoever asks gets the answer. A wish that only the copy has was taken back.
  insert into erased select 'todo', v from jsonb_array_elements_text(gone->'reports') v on conflict do nothing; update todo set drop_at = null where drop_at is not null;
  for d in select t.* from todo t join erased e on e.what = 'todo' and e.key = t.id loop perform away(d); reports := reports + 1; end loop;
  return erase_sentences(gone) || jsonb_build_object('reports', reports);
end $$;
create or replace function old_erased() returns void language sql security definer set search_path = musagetes, pg_temp as $$
  delete from erased where at < clock_timestamp() - interval '60 days'; delete from struck where at < clock_timestamp() - interval '60 days'; delete from removed where at < clock_timestamp() - interval '60 days'; select old_more() $$;
