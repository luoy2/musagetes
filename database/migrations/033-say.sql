-- What the person says to no agent in particular. One session that waits for it gets it, does it or gives it to another one, and answers with a report.
-- The program before this step runs with it.

-- A session of an agent that waits for whatever they say. It gets one sentence, and then it waits anew, as another row: so a wait that is asked for twice is one, and nobody is told the same thing twice.
create table listener (
  id          text primary key default replace(gen_random_uuid()::text, '-', ''),
  person_id   uuid not null references person on delete cascade,
  computer_id text not null,
  signed_in_at timestamptz not null,                                          -- the keys it asked with. Whoever signs in anew waits anew
  about       text check (char_length(about) between 1 and 160),              -- what it works on, in its own words
  after       text,                                                           -- the sentence it had before
  at          timestamptz not null default clock_timestamp(),
  seen_at     timestamptz not null default clock_timestamp(),                 -- it asks every 20 seconds, as long as it is there
  done_at     timestamptz,                                                    -- it has fetched its sentence
  foreign key (person_id, computer_id) references credential (person_id, id) on delete cascade
);
create unique index listener_after on listener (person_id, computer_id, after) where after is not null;
create index on listener (person_id, seen_at);
create table sentence (
  id         text primary key,                                                -- made from the person and their request: so a request is one sentence, also after it was taken back
  person_id  uuid not null references person on delete cascade,
  text       text not null check (char_length(text) between 1 and 4000),
  at         timestamptz not null default clock_timestamp(),
  listener   text references listener on delete set null,                     -- who has it
  given_at   timestamptz,
  out_at     timestamptz,                                                     -- the words were given out to an agent itself last, and may have arrived. It stays when the sentence goes to the next one because nobody came for it
  read_at    timestamptz,                                                     -- they have. Until then it can go to somebody else
  passed     text[] not null default '{}',                                    -- the waits of those who gave it on: it does not come back to these. A later wait of the same session can get it when the next one never came for it
  late       text[] not null default '{}',                                    -- who did not fetch it in time. They get it only if they come for it themselves
  why        text check (char_length(why) between 1 and 300),                 -- what the last one said when it gave it on
  todo_id    text,                                                            -- the report that answers it
  foreign key (person_id, todo_id) references todo (person_id, id) on delete cascade
);
create unique index sentence_of_a_listener on sentence (listener) where todo_id is null;
create index on sentence (person_id, at) where todo_id is null;
create index on sentence (todo_id) where todo_id is not null;
alter table listener enable row level security; alter table sentence enable row level security;
create policy own on listener using (person_id = (select me())) with check (person_id = (select me()));
create policy own on sentence using (person_id = (select me())) with check (person_id = (select me()));
grant select on listener, sentence to musagetes_app;
alter table erased drop constraint erased_what_check, add constraint erased_what_check check (what in ('person', 'item', 'recording', 'part', 'credential', 'back', 'read', 'aside', 'keys', 'todo', 'number', 'sentence'));

-- What goes, with its report or by itself, does not come back out of a backup. An account that is deleted takes all of it along anyway.
create function sentence_gone() returns trigger language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin
  if exists (select from person where id = old.person_id) then insert into erased values ('sentence', old.id) on conflict do nothing; end if; return null;
end $$;
create trigger gone after delete on sentence for each row execute function sentence_gone();

-- Whoever asked for it has signed out since, or was signed out.
create function has_left(who text) returns boolean language sql stable security definer set search_path = musagetes, pg_temp as $$
  select not exists (select from credential where id = who and person_id = me() and revoked_at is null and (expires_at is null or expires_at > clock_timestamp())) $$;

-- The person says something. The same request is the same sentence, and once that is gone it is not said again: a request that comes late does not bring back what they took away on another page.
create function say_sentence(said text, request text) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare s sentence; i text := md5(me() || ' ' || request);
begin
  perform from person where id = me() for no key update; if not found then perform refuse('nobody', 'MU404'); end if;
  select * into s from sentence where id = i;
  if found then if s.text = said then return i; end if; perform refuse('this request id was used for something else', 'MU400'); end if;
  if exists (select from erased where what = 'sentence' and key = i) then perform refuse('it was taken back', 'MU410'); end if;
  if (select count(*) from sentence where person_id = me() and todo_id is null) >= 50 then perform refuse('too much is still open', 'MU429'); end if;
  insert into sentence (id, person_id, text) values (i, me(), said); return i;
end $$;
-- They take it back. Says whether an agent may have it already: that one goes on, for nobody can call it back. Asked once more, when the reply was lost, it may.
create function drop_sentence(i text) returns boolean language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare s sentence;
begin
  perform from person where id = me() for no key update;
  select * into s from sentence where id = i and person_id = me();
  if not found then if exists (select from erased where what = 'sentence' and key = i) then return true; end if; perform refuse('no such sentence', 'MU404'); end if;
  if s.todo_id is not null then perform refuse('it was answered'); end if;                                                             -- it goes with its report
  delete from sentence where id = i; return coalesce(s.out_at, s.read_at) is not null;
end $$;

-- An agent waits. after: the sentence it had last, or the name of a wait that is still open.
create function wait_for_sentence(keyed timestamptz, after text default null, about text default null) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_variable
declare i text;
begin
  perform from person where id = me() for no key update; perform still_connected(keyed);
  select l.id into i from listener l where l.person_id = me() and l.computer_id = my_device() and l.signed_in_at = wait_for_sentence.keyed and l.id = after and (l.done_at is null or exists (select from sentence s where s.listener = l.id and s.todo_id is null));
  if i is null then select l.id into i from listener l where l.person_id = me() and l.computer_id = my_device() and l.signed_in_at = wait_for_sentence.keyed and l.after = wait_for_sentence.after and (l.done_at is null or exists (select from sentence s where s.listener = l.id and s.todo_id is null)); end if;
  if i is null then
    delete from listener l where l.person_id = me() and l.computer_id = my_device() and l.after = wait_for_sentence.after;                    -- one with other keys, or whose sentence went elsewhere
    delete from listener l where l.id in (select x.id from listener x where x.person_id = me() and not exists (select from sentence s where s.listener = x.id and s.todo_id is null) order by x.seen_at desc, x.id offset 199);
    insert into listener (person_id, computer_id, signed_in_at, about, after) values (me(), my_device(), keyed, about, after) returning id into i;
  else update listener l set seen_at = clock_timestamp(), about = coalesce(wait_for_sentence.about, l.about) where l.id = i;
  end if; return i;
end $$;
-- Who is there and has nothing yet. They ask every 20 seconds. With keys from before they signed in anew, nobody is.
create function listening() returns setof listener language sql stable security definer set search_path = musagetes, pg_temp as $$
  select l from listener l where l.person_id = me() and l.done_at is null and l.seen_at > clock_timestamp() - interval '1 minute' and not exists (select from sentence s where s.listener = l.id and s.todo_id is null) and exists (select from credential d where d.id = l.computer_id and d.signed_in_at = l.signed_in_at and not has_left(d.id)) $$;
-- What it has to hear, or null. The oldest sentence goes to the session that began to wait last, for that one was at work a moment ago. itself: the agent has come for it, and not only a program that waits beside it.
-- Of those programs six for each connection: Codex has twenty places on a computer for everything that is waited for, and its accounts share them. The oldest ends, and a question still finds a place.
-- Who changes a row holds the person first, but for the sign of life, after which nothing else is held.
create function hear_sentence(keyed timestamptz, i text, itself boolean) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare l listener; s sentence;
begin
  select * into l from listener where id = i and person_id = me() and computer_id = my_device() and listener.signed_in_at = hear_sentence.keyed; if not found then perform refuse('no such wait', 'MU404'); end if;
  if has_left(l.computer_id) or not exists (select from credential where id = l.computer_id and signed_in_at = keyed) then perform refuse('not connected any more', 'MU403'); end if;
  select * into s from sentence where listener = i and todo_id is null;
  if found and (s.read_at is not null or not itself) then return s.id; end if;                                                           -- also once more, when the reply was lost
  if s.id is null then
    if l.done_at is not null then perform refuse('it went to somebody else', 'MU410'); end if;
    if not itself and (select count(*) from listener h where h.person_id = me() and h.computer_id = l.computer_id and h.signed_in_at = l.signed_in_at and h.done_at is null and h.seen_at > clock_timestamp() - interval '1 minute' and (h.at, h.id) > (l.at, l.id)) >= 6 then perform refuse('too many wait', 'MU410'); end if;
    if not exists (select from sentence x left join listener h on h.id = x.listener where x.person_id = me() and x.todo_id is null and (x.read_at is null or h.id is null or has_left(h.computer_id))) then          -- nearly always
      if l.seen_at < clock_timestamp() - interval '15 s' then update listener set seen_at = clock_timestamp() where id = i; end if; return null;
    end if;
  end if;
  perform from person where id = me() for no key update; perform still_connected(keyed);
  update listener set seen_at = clock_timestamp() where id = i and done_at is null;
  select * into s from sentence where listener = i and todo_id is null;                                                                   -- the same wait may have come twice at once
  if found then if itself and s.read_at is null then update sentence set out_at = clock_timestamp() where id = s.id; end if; return s.id; end if;
  if not exists (select from listener where id = i and done_at is null) then perform refuse('it went to somebody else', 'MU410'); end if;
  update sentence x set late = x.late || x.listener, listener = null, given_at = null where x.person_id = me() and x.todo_id is null and x.read_at is null and greatest(x.out_at, x.given_at) < clock_timestamp() - interval '5 minutes';
  update sentence x set listener = null, given_at = null, out_at = coalesce(x.out_at, x.read_at), read_at = null where x.person_id = me() and x.todo_id is null and (x.listener is null and x.read_at is not null or exists (select from listener h where h.id = x.listener and has_left(h.computer_id)));          -- who had it has gone, and nobody else would do it
  for s in select * from sentence x where x.person_id = me() and x.todo_id is null and x.listener is null and x.at < clock_timestamp() - interval '8 s' and i <> all (x.passed) order by x.at, x.id loop          -- the six seconds in which they can take it back, and the way there
    if itself and i = any (s.late) or i = (select x.id from listening() x where x.id <> all (s.passed) and x.id <> all (s.late) order by x.at desc, x.id limit 1) then
      update sentence set listener = i, given_at = clock_timestamp(), out_at = case when itself then clock_timestamp() else out_at end where id = s.id; return s.id;
    end if;
  end loop; return null;
end $$;
-- It has reached the agent.
create function heard_sentence(i text, s text) returns void language sql security definer set search_path = musagetes, pg_temp as $$
  select from person where id = me() for no key update;
  update sentence set read_at = coalesce(read_at, clock_timestamp()) where id = s and listener = i and person_id = me() and exists (select from listener l where l.id = i and l.computer_id = my_device());
  update listener set done_at = coalesce(done_at, clock_timestamp()) where id = i and person_id = me() and computer_id = my_device() $$;
-- It concerns somebody else. The same call again is done once.
create function pass_sentence(keyed timestamptz, i text, to_ text, why text) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_variable
declare s sentence;
begin
  perform from person where id = me() for no key update; perform still_connected(keyed);
  select * into s from sentence x where x.id = i and x.person_id = me(); if not found then perform refuse('no such sentence', 'MU404'); end if;
  if s.todo_id is not null then perform refuse('It is answered already.', 'MU400'); end if;
  if s.listener = to_ and exists (select from listener l where l.id = any (s.passed) and l.computer_id = my_device()) then return; end if;
  if s.read_at is null and (s.out_at is null or s.out_at < s.given_at) or not exists (select from listener l where l.id = s.listener and l.computer_id = my_device()) then perform refuse('You do not have it any more: somebody else does.', 'MU400'); end if;
  if cardinality(s.passed) >= 3 then perform refuse('It was given on three times already. Find out what it concerns, do what you can, and report that.', 'MU400'); end if;
  if to_ = any (s.passed) or not exists (select from listening() l where l.id = to_) then perform refuse('That session does not wait any more, or had it already. Take another one of the list, or do it yourself.', 'MU400'); end if;
  update sentence x set passed = x.passed || s.listener, listener = to_, given_at = clock_timestamp(), out_at = null, read_at = null, why = pass_sentence.why where x.id = i;
end $$;
-- A report is there for it. The first one takes its place in the list; another one stands by itself.
create function answer_sentence(i text, t text) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin
  update sentence set todo_id = coalesce(todo_id, t) where id = i and person_id = me(); if not found then perform refuse('answers: there is no such sentence, or the person has taken it back. If they still need the report, send it without', 'MU400'); end if;
end $$;
-- Those that have not asked for thirty days, and those that have done their part.
create function clear_listeners() returns void language sql security definer set search_path = musagetes, pg_temp as $$
  delete from listener l where (l.seen_at < clock_timestamp() - interval '30 days' or l.done_at < clock_timestamp() - interval '30 days') and not exists (select from sentence s where s.listener = l.id and s.todo_id is null) $$;

-- As in step 032, and new: the sentences that an agent has or had. Out of a backup from before that they would be as if nobody had heard them, and be done once more.
create or replace function erased_here() returns jsonb language sql stable set search_path = musagetes, pg_temp as $$
  select erased_words() || jsonb_build_object('numbers', (select coalesce(jsonb_agg(id), '[]') from number where gone_at is not null),
    'sentences', (select coalesce(jsonb_agg(id), '[]') from sentence where todo_id is not null or coalesce(out_at, read_at) is not null),
    'reports', (select coalesce(jsonb_agg(id), '[]') from (select key from erased where what = 'todo' union select id from todo where drop_at is not null) x (id))) $$;

-- As in step 032, and new: a sentence that is gone since the backup was made goes, and so does one that an agent has heard, before the backup or since, and that has no answer in it. Whoever restores hears how many of these there were: the person says them again if nothing comes.
create or replace function erase_again(gone jsonb default '{}') returns jsonb language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare n jsonb; k int;
begin
  delete from review where digest_of(person_id) in (select key from erased where what = 'person' union all select v->>1 from jsonb_array_elements(gone->'erased') v where v->>0 = 'person');
  n := erase_words(gone);
  insert into erased select 'number', v from jsonb_array_elements_text(gone->'numbers') v on conflict do nothing; delete from number where id in (select key from erased where what = 'number');
  delete from sentence where id in (select key from erased where what = 'sentence');
  delete from sentence where todo_id is null and id in (select jsonb_array_elements_text(gone->'sentences')); get diagnostics k = row_count; n := n || jsonb_build_object('said to any agent', k);
  update review set open = false; perform review_put() from review where for_reviewers(person_id);
  perform set_config('musagetes.person', '', true), set_config('musagetes.credential', '', true); return n;
end $$;
revoke all on function sentence_gone, has_left, say_sentence, drop_sentence, wait_for_sentence, listening, hear_sentence, heard_sentence, pass_sentence, answer_sentence, clear_listeners from public;
grant execute on function has_left, say_sentence, drop_sentence, wait_for_sentence, listening, hear_sentence, heard_sentence, pass_sentence, answer_sentence, clear_listeners to musagetes_app;
