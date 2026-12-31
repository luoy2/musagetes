-- What the person says to no agent in particular reaches all sessions that wait, and not one after the other. They settle it on a board: one takes it and answers, the others write down what they know. And one session can write to another.
-- Whoever only had step 033 finds everything as it was: a sentence that is given to one session, and given on by it.
alter table listener add column session text;                                 -- the first wait of the same session: a wait ends with what it heard, and the next one of that session keeps this. Null: it is the first
create function session_of(l listener) returns text language sql immutable set search_path = musagetes, pg_temp as $$ select coalesce(l.session, l.id) $$;
alter table credential add column board boolean not null default true;        -- whether the sessions of this computer hear what is said to all, and write to others
alter table sentence add column round int not null default 1,                 -- one more each time it is free again, or goes to one session by name: then a session can hear of it once more
  add column from_at timestamptz;                                             -- since when sessions are called in this round. The person's words themselves are from `at`
create table called (                                                         -- which session was told of it. Its id is the id of the letter that session has: so what comes back says who it is
  id          text primary key default replace(gen_random_uuid()::text, '-', ''),
  person_id   uuid not null references person on delete cascade,
  sentence_id text not null references sentence on delete cascade,
  session     text not null,
  round       int not null,
  listener_id text references listener on delete set null,                    -- the wait it came to
  at          timestamptz not null default clock_timestamp(),
  read_at     timestamptz,
  unique (sentence_id, session, round)
);
create index on called (listener_id); create index on called (person_id);
create table post (                                                           -- what a session wrote, for all that share the sentence or for one session
  n           bigint generated always as identity,
  id          text primary key default replace(gen_random_uuid()::text, '-', ''),
  person_id   uuid not null references person on delete cascade,
  sentence_id text references sentence on delete cascade,                     -- null: it has to do with none
  session     text,                                                           -- who wrote it. Null: a session that has no name yet
  computer    text not null check (char_length(computer) <= 200),
  about       text check (char_length(about) between 1 and 160),              -- both as they were then
  to_session  text,
  text        text not null check (char_length(text) between 1 and 500),
  at          timestamptz not null default clock_timestamp(),
  listener_id text references listener on delete set null,                    -- the wait it woke
  read_at     timestamptz,
  check (sentence_id is not null or to_session is not null)
);
create index on post (sentence_id, n); create index on post (person_id, at); create index on post (person_id, to_session) where read_at is null; create index on post (listener_id);
alter table called enable row level security; alter table post enable row level security;
create policy own on called using (person_id = (select me())) with check (person_id = (select me()));
create policy own on post using (person_id = (select me())) with check (person_id = (select me()));
grant select on called, post to musagetes_app;

-- Who waits and shares the board. Whose computer is switched off hears nothing.
create function around() returns setof listener language sql stable security definer set search_path = musagetes, pg_temp as $$
  select l from listening() l where exists (select from credential d where d.id = l.computer_id and d.board) $$;
-- Nobody works on it any more, though it was somebody's: that connection has ended; it went to one session by name, which did not come for it within five minutes; or whoever took it has not written for half an hour and does not wait any more either. Of one that got it in the way of step 033 that cannot be told: it keeps it.
create function is_free(s sentence) returns boolean language sql stable security definer set search_path = musagetes, pg_temp as $$
  select s.todo_id is null and (s.listener is not null or s.read_at is not null) and not exists (select from listener h where h.id = s.listener and not has_left(h.computer_id) and case when s.read_at is null then s.given_at > clock_timestamp() - interval '5 minutes' else
    s.given_at > clock_timestamp() - interval '30 minutes' or not exists (select from called c where c.sentence_id = s.id) or exists (select from post p where p.sentence_id = s.id and p.session = session_of(h) and p.at > clock_timestamp() - interval '30 minutes')
    or exists (select from listener n where n.person_id = h.person_id and session_of(n) = session_of(h) and n.seen_at > clock_timestamp() - interval '10 minutes') end) $$;
-- What this wait gets of it: `call`: it is told, as the others are; `yours`: nobody has taken it, so it is given to this one; null: nothing.
-- First those that began to wait within the last hour, for to wake one that has lain long costs far more. After a minute without anybody the rest, and whoever comes meanwhile. After three minutes it goes to the one that began to wait last. After the fifth round only sessions that have never heard of it are called: it would wake all of them for ever.
create function due_for(l listener, s sentence) returns text language sql stable security definer set search_path = musagetes, pg_temp as $$
  select case when s.listener is not null or s.read_at is not null or s.todo_id is not null or s.at > clock_timestamp() - interval '8 s' or not exists (select from credential d where d.id = l.computer_id and d.board) then null
    when not exists (select from called c where c.sentence_id = s.id and c.session = session_of(l) and (c.round = s.round or s.round > 5))
      and (l.at > clock_timestamp() - interval '1 hour' or coalesce(s.from_at, s.at + interval '8 s') < clock_timestamp() - interval '1 minute' or s.from_at is null and not exists (select from around() a where a.at > clock_timestamp() - interval '1 hour')) then 'call'
    when s.from_at < clock_timestamp() - interval '3 minutes' and s.round <= 5 and l.id = (select a.id from around() a where a.id <> all (s.late) and not exists (select from called c join sentence x on x.id = c.sentence_id where c.listener_id = a.id and x.todo_id is null) order by a.at desc, a.id limit 1) then 'yours' end $$;
-- Free again, for whoever wants it.
create function free_sentences() returns void language sql security definer set search_path = musagetes, pg_temp as $$
  update sentence x set late = case when x.read_at is null and x.listener is not null then x.late || x.listener else x.late end, listener = null, given_at = null, out_at = coalesce(x.out_at, x.read_at), read_at = null, round = x.round + 1, from_at = null where x.person_id = me() and is_free(x) $$;
create function call_to(s text, l listener) returns text language sql security definer set search_path = musagetes, pg_temp as $$
  insert into called (person_id, sentence_id, session, round, listener_id) select x.person_id, x.id, session_of(l), x.round, l.id from sentence x where x.id = s
    on conflict (sentence_id, session, round) do update set listener_id = excluded.listener_id returning id $$;
-- It belongs to one session from now on, which has still to hear of it.
create function give_to(s text, l listener) returns void language sql security definer set search_path = musagetes, pg_temp as $$
  update sentence set listener = l.id, given_at = clock_timestamp(), read_at = null, round = round + 1, from_at = null where id = s $$;

-- The oldest line of another session that this one has not seen. One from yesterday wakes nobody any more, and one that another wait of the same session is about to bring comes once.
create function post_for(l listener) returns text language sql stable security definer set search_path = musagetes, pg_temp as $$
  select p.id from post p where p.person_id = l.person_id and p.to_session = session_of(l) and p.read_at is null and p.at > clock_timestamp() - interval '1 day' and exists (select from credential d where d.id = l.computer_id and d.board)
    and not exists (select from listener o where o.id = p.listener_id and o.id <> l.id and o.done_at is null and o.seen_at > clock_timestamp() - interval '1 minute') order by p.n limit 1 $$;

-- What a wait has: the letter it brought, as long as that is to be heard again. What another session has taken before it arrived here, it need not hear; but what did arrive is there again for ten minutes, also when it was answered meanwhile: else the program of the agent gets an error and waits no more. On a computer that was switched off what had not arrived stays away. over: it is there only for that, and brings nobody to do it again.
create function has_now(i text) returns table (letter text, sentence text, post text, had boolean, over boolean) language sql stable security definer set search_path = musagetes, pg_temp as $$
  select c.id, s.id, null, c.read_at is not null, s.todo_id is not null or h.id is not null and session_of(h) <> session_of(l) from listener l join called c on c.listener_id = l.id join sentence s on s.id = c.sentence_id left join listener h on h.id = s.listener
    where l.id = i and l.person_id = me() and (c.read_at is not null or exists (select from credential d where d.id = l.computer_id and d.board)) and c.round = (select max(o.round) from called o where o.listener_id = i and o.sentence_id = s.id) and (s.todo_id is null and (h.id is null or session_of(h) = session_of(l)) or c.read_at is not null and l.done_at > clock_timestamp() - interval '10 minutes')
  union all select p.id, null, p.id, p.read_at is not null, false from post p join listener l on l.id = p.listener_id where l.id = i and l.person_id = me() and (p.read_at is not null or exists (select from credential d where d.id = l.computer_id and d.board)) and (p.read_at is null or l.done_at is null or l.done_at > clock_timestamp() - interval '10 minutes')
  limit 1 $$;
-- An agent waits. after: the id of the letter it had last, or the name of a wait that has not come to anything, or whose letter it asks for once more.
create function wait_for_anything(keyed timestamptz, after text default null, about text default null) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_variable
declare i text; w text; was listener;
begin
  perform from person where id = me() for no key update; perform still_connected(keyed);
  select l.id into i from listener l where l.person_id = me() and l.computer_id = my_device() and l.signed_in_at = keyed and l.id = after and (l.done_at is null or exists (select from has_now(l.id) n where not n.over));
  if i is null then select l.id into i from listener l where l.person_id = me() and l.computer_id = my_device() and l.signed_in_at = keyed and l.after = wait_for_anything.after and (l.done_at is null or exists (select from has_now(l.id) n where not n.over)); end if;
  if i is not null then update listener l set seen_at = clock_timestamp(), about = coalesce(wait_for_anything.about, l.about) where l.id = i; return i; end if;
  select coalesce((select c.listener_id from called c where c.id = after and c.person_id = me()), (select p.listener_id from post p where p.id = after and p.person_id = me()), (select l.id from listener l where l.id = after),
    (select min(c.listener_id) from called c join listener l on l.id = c.listener_id where c.sentence_id = after and c.person_id = me() and l.computer_id = my_device() having count(distinct c.session) = 1),
    (select s.listener from sentence s where s.id = after and s.person_id = me() and not exists (select from called c where c.sentence_id = s.id))) into w;          -- the last two: the id of the sentence itself, as in step 033. When several sessions here heard of it, that does not say which one asks
  select * into was from listener l where l.id = w and l.person_id = me() and l.computer_id = my_device();
  if was.id is null and exists (select from sentence s where s.id = after and s.person_id = me()) then after := null; end if;
  update called c set read_at = coalesce(c.read_at, clock_timestamp()) where c.id = after and c.person_id = me() and c.listener_id = was.id; update post p set read_at = coalesce(p.read_at, clock_timestamp()) where p.id = after and p.person_id = me() and p.listener_id = was.id;
  delete from listener l where l.person_id = me() and l.computer_id = my_device() and l.after = wait_for_anything.after;                    -- one with other keys, or that is done with
  update listener l set done_at = coalesce(l.done_at, clock_timestamp()) where l.id = was.id and exists (select from has_now(l.id));
  delete from listener l where l.id in (select y.id from (select x.id, x.done_at, row_number() over (partition by x.done_at is null order by x.seen_at desc, x.id) as n from listener x where x.person_id = me() and not exists (select from sentence s where s.listener = x.id and s.todo_id is null)) y where y.n > case when y.done_at is null then 199 else 999 end);          -- those that are done are still the names of letters
  insert into listener (person_id, computer_id, signed_in_at, about, after, session) values (me(), my_device(), keyed, coalesce(about, was.about), after, case when was.id is not null then session_of(was) end) returning id into i; return i;
end $$;
-- What it has to hear: a sentence of the person or the line of another session, and the id of that letter. No row: nothing. itself: the agent has come for it, and not only a program that waits beside it. The rest as in hear_sentence (033).
create function hear_anything(keyed timestamptz, i text, itself boolean) returns table (letter text, sentence text, post text, had boolean) language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_column
declare l listener; s sentence; r record; what text; k text;
begin
  select * into l from listener x where x.id = i and x.person_id = me() and x.computer_id = my_device() and x.signed_in_at = keyed; if not found then perform refuse('no such wait', 'MU404'); end if;
  if has_left(l.computer_id) or not exists (select from credential d where d.id = l.computer_id and d.signed_in_at = keyed) then perform refuse('not connected any more', 'MU403'); end if;
  select * into r from has_now(i); if found and (r.had or not itself) then return query select r.letter, r.sentence, r.post, r.had; return; end if;
  if r.letter is null and not exists (select from sentence x where x.listener = i and x.todo_id is null) then
    if l.done_at is not null then perform refuse('it went to somebody else', 'MU410'); end if;
    if not itself and (select count(*) from listener h where h.person_id = me() and h.computer_id = l.computer_id and h.signed_in_at = l.signed_in_at and h.done_at is null and h.seen_at > clock_timestamp() - interval '1 minute' and (h.at, h.id) > (l.at, l.id)) >= 6 then perform refuse('too many wait', 'MU410'); end if;
    if not exists (select from sentence x where x.person_id = me() and x.todo_id is null and (is_free(x) or due_for(l, x) is not null)) and post_for(l) is null then          -- nearly always
      if l.seen_at < clock_timestamp() - interval '15 s' then update listener set seen_at = clock_timestamp() where id = i; end if; return;
    end if;
  end if;
  perform from person where id = me() for no key update; perform still_connected(keyed);
  update listener set seen_at = clock_timestamp() where id = i and done_at is null;
  perform free_sentences();
  delete from called c using sentence x join listener h on h.id = x.listener where c.listener_id = i and c.read_at is null and x.id = c.sentence_id and session_of(h) <> session_of(l);          -- somebody took it before it arrived here
  select * into l from listener where id = i; select * into r from has_now(i);                                                                                                       -- the same wait may have come twice at once
  if not found then
    if l.done_at is not null then perform refuse('it went to somebody else', 'MU410'); end if;
    select x.id into k from sentence x where x.listener = i and x.todo_id is null;                                                       -- given to it by name
    if k is null then
      for s in select * from sentence x where x.person_id = me() and x.todo_id is null order by x.at, x.id loop
        what := due_for(l, s); if what is null then continue; end if; k := s.id;
        if what = 'yours' then perform give_to(k, l); else update sentence set from_at = coalesce(from_at, clock_timestamp()) where id = k; end if; exit;
      end loop;
    end if;
    if k is not null then perform call_to(k, l); else update post set listener_id = i where id = post_for(l); end if;
    select * into r from has_now(i); if not found then return; end if;
  end if;
  if itself then update sentence set out_at = clock_timestamp() where id = r.sentence; end if;
  return query select r.letter, r.sentence, r.post, r.had;
end $$;
-- It has reached the agent.
create function heard_anything(i text, letter text) returns void language sql security definer set search_path = musagetes, pg_temp as $$
  select from person where id = me() for no key update;
  update called c set read_at = coalesce(c.read_at, clock_timestamp()) where c.id = letter and c.person_id = me() and c.listener_id = i;
  update post p set read_at = coalesce(p.read_at, clock_timestamp()) where p.id = letter and p.person_id = me() and p.listener_id = i;
  update sentence s set read_at = coalesce(s.read_at, clock_timestamp()) where s.person_id = me() and s.listener = i and s.id = (select c.sentence_id from called c where c.id = letter);
  update listener set done_at = coalesce(done_at, clock_timestamp()) where id = i and person_id = me() and computer_id = my_device() $$;

-- Whose letter this is: the sentence it is about, the session that got it and the wait it came to. letter can also be the id of the sentence itself, as in step 033: then the session is not known.
create function letter_of(letter text) returns table (sentence text, session text, listener text) language sql stable security definer set search_path = musagetes, pg_temp as $$
  select c.sentence_id, c.session, c.listener_id from called c join listener l on l.id = c.listener_id where c.id = letter and c.person_id = me() and l.computer_id = my_device()
  union all select p.sentence_id, p.to_session, p.listener_id from post p join listener l on l.id = p.listener_id where p.id = letter and p.person_id = me() and l.computer_id = my_device()
  union all select s.id, null, null from sentence s where s.id = letter and s.person_id = me() $$;
-- Whoever this belongs to now, or null. For whoever asks with this letter that is null also when it is theirs.
create function held_by(s text, session_ text) returns text language sql stable security definer set search_path = musagetes, pg_temp as $$
  select session_of(h) from sentence x join listener h on h.id = x.listener where x.id = s and x.person_id = me() and x.todo_id is null and not is_free(x) and session_of(h) is distinct from session_ and (session_ is not null or h.computer_id <> my_device()) $$;
create function may_share() returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin
  if not (select board from credential where id = my_device()) then perform refuse('The person has switched this off for this computer: its sessions hear nothing of the others and write nothing to them.', 'MU403'); end if;
end $$;
-- This session will answer it. Only the first gets it; asked for again it is still theirs. Null: it is theirs; otherwise the session that has it.
create function take_sentence(keyed timestamptz, letter text) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare r record; h text;
begin
  perform from person where id = me() for no key update; perform still_connected(keyed); perform may_share();
  select * into r from letter_of(letter); if r.sentence is null or r.session is null then perform refuse('no such letter', 'MU404'); end if;
  if (select todo_id from sentence where id = r.sentence) is not null then perform refuse('It is answered already. You are done with it.', 'MU400'); end if;
  perform free_sentences(); h := held_by(r.sentence, r.session); if h is not null then return h; end if;
  update sentence s set listener = coalesce(s.listener, r.listener), given_at = coalesce(s.given_at, clock_timestamp()), read_at = coalesce(s.read_at, clock_timestamp()) where s.id = r.sentence; return null;
end $$;
-- A line on the board of a sentence, or for one session alone, which wakes that one and nobody else. letter: the letter whoever writes has; without one it has to do with no sentence. Whether that session waits now.
create function write_post(keyed timestamptz, letter text, to_ text, words text) returns boolean language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare r record; me_ listener; s text; who text;
begin
  perform from person where id = me() for no key update; perform still_connected(keyed); perform may_share();
  if letter is not null then
    select * into r from letter_of(letter); if not found or r.session is null then perform refuse('no such letter', 'MU404'); end if;
    s := r.sentence; who := r.session; select * into me_ from listener where id = r.listener;
  elsif (select count(*) from around() a where a.computer_id = my_device()) = 1 then select * into me_ from around() a where a.computer_id = my_device(); who := session_of(me_); end if;          -- who asks without a letter gets a name only where it can be no other
  if to_ is null then
    if s is null then perform refuse('Give the id of a letter that has a board, or say with `to` for whom it is.', 'MU400'); end if;
    if (select todo_id from sentence where id = s) is not null then perform refuse('It is answered already. You are done with it.', 'MU400'); end if;
  elsif to_ = who or not exists (select from listener l join credential d on d.id = l.computer_id where l.person_id = me() and session_of(l) = to_ and d.board and not has_left(d.id)) then perform refuse('There is no such session. Call `board` without `text`: it names those that are there.', 'MU400'); end if;
  if s is not null and (select count(*) from post where sentence_id = s) >= 50 then perform refuse('This board is full: 50 lines.', 'MU429'); end if;
  if to_ is not null and (select count(*) from post where person_id = me() and to_session is not null and at > clock_timestamp() - interval '1 hour') >= 60 then perform refuse('Too many lines from session to session: 60 within an hour.', 'MU429'); end if;
  insert into post (person_id, sentence_id, session, computer, about, to_session, text) select me(), s, who, left(coalesce(d.name, ''), 200), me_.about, to_, words from credential d where d.id = my_device();
  return to_ is not null and exists (select from around() a where session_of(a) = to_);
end $$;
-- What stands on the board for this letter: what is for everybody, what is for this session and what it wrote. What is for it counts as read, and wakes it no more.
create function read_posts(keyed timestamptz, letter text) returns setof post language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare r record;
begin
  select * into r from letter_of(letter); if exists (select from post p where p.sentence_id = r.sentence and p.to_session = r.session and p.read_at is null) then perform from person where id = me() for no key update; end if;          -- before the key is locked, as everywhere
  perform still_connected(keyed); perform may_share(); if r.session is null then perform refuse('no such letter', 'MU404'); end if;
  if exists (select from post p where p.sentence_id = r.sentence and p.to_session = r.session and p.read_at is null) then
    perform from person where id = me() for no key update; update post p set read_at = clock_timestamp() where p.sentence_id = r.sentence and p.to_session = r.session and p.read_at is null;
  end if;
  return query select p.* from post p where p.person_id = me() and (p.sentence_id = r.sentence and (p.to_session is null or r.session in (p.to_session, p.session)) or p.id = letter) order by p.n;
end $$;
-- It plainly concerns another session, which gets it by name. The same call again is done once. To itself: it takes it. A session from before the tool `take` can say it only so. True: it is its own now.
create function pass_to(keyed timestamptz, letter text, to_ text, why text) returns boolean language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_variable
declare r record; s sentence; l listener; mine text;
begin
  perform from person where id = me() for no key update; perform still_connected(keyed); select * into r from letter_of(letter); if r.sentence is null then perform refuse('no such sentence', 'MU404'); end if;
  if to_ in (r.session, r.listener) then if take_sentence(keyed, letter) is not null then perform refuse('Another session has taken it and will answer.', 'MU400'); end if; return true; end if;
  perform free_sentences(); select * into s from sentence x where x.id = r.sentence; mine := coalesce(r.listener, s.listener);
  if s.todo_id is not null then perform refuse('It is answered already.', 'MU400'); end if;
  if exists (select from listener h where h.id = s.listener and to_ in (h.id, session_of(h))) and exists (select from listener x where x.id = any (s.passed) and x.computer_id = my_device() and (r.session is null or session_of(x) = r.session)) then return false; end if;
  if held_by(r.sentence, r.session) is not null or not exists (select from listener x where x.id = mine and x.computer_id = my_device()) then perform refuse('You do not have it any more: somebody else does.', 'MU400'); end if;
  if cardinality(s.passed) >= 3 then perform refuse('It was given on three times already. Find out what it concerns, do what you can, and report that.', 'MU400'); end if;
  select a.* into l from around() a where to_ in (a.id, session_of(a)) and a.id <> mine and not exists (select from called c join sentence x on x.id = c.sentence_id where c.listener_id = a.id and x.todo_id is null) order by a.at desc limit 1;
  if not found or exists (select from listener x where x.id = any (s.passed) and session_of(x) = session_of(l)) then perform refuse('That session does not wait any more, or had it already. Take another one of the list, or do it yourself.', 'MU400'); end if;
  update sentence x set passed = x.passed || mine, why = pass_to.why where x.id = s.id; perform give_to(s.id, l); return false;
end $$;
-- A report is there for it. Nobody needs to have taken it before. What another session has, or has answered, is not answered a second time.
create function answer_letter(letter text, t text) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare r record; was text;
begin
  select * into r from letter_of(letter); if r.sentence is null then perform refuse('answers: there is no such sentence, or the person has taken it back. If they still need the report, send it without', 'MU400'); end if;
  perform from person where id = me() for no key update; select todo_id into was from sentence where id = r.sentence; if was = t then return; end if;
  if was is not null then perform refuse('answers: it is answered already, by another report. If they need yours as well, send it without', 'MU400'); end if;
  if held_by(r.sentence, r.session) is not null then perform refuse('answers: another session has taken it and will answer. What you know belongs on the board', 'MU400'); end if;
  update sentence set todo_id = t where id = r.sentence;
end $$;
-- The person switches a computer on or off for all of this. What a session of it has taken it finishes.
create function share_board(i text, on_ boolean) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin
  update credential set board = on_ where id = i and person_id = me() and kind = 'computer' and revoked_at is null; if not found then perform refuse('no such connection', 'MU404'); end if;
end $$;

-- The program from before, when we have to go back to it: as in step 033, and it knows the letters that sessions got meanwhile. Otherwise what one of them has taken stays open though it is answered, and is done once more when the new program comes again.
create function sentence_of(letter text) returns text language sql stable security definer set search_path = musagetes, pg_temp as $$ select coalesce((select c.sentence_id from called c where c.id = letter and c.person_id = me()), letter) $$;
create or replace function wait_for_sentence(keyed timestamptz, after text default null, about text default null) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_variable
declare i text;
begin
  perform from person where id = me() for no key update; perform still_connected(keyed);
  select l.id into i from listener l where l.person_id = me() and l.computer_id = my_device() and l.signed_in_at = wait_for_sentence.keyed and l.id = after and (l.done_at is null or exists (select from sentence s where s.listener = l.id and s.todo_id is null));
  if i is null then select l.id into i from listener l where l.person_id = me() and l.computer_id = my_device() and l.signed_in_at = wait_for_sentence.keyed and l.after = wait_for_sentence.after and (l.done_at is null or exists (select from sentence s where s.listener = l.id and s.todo_id is null)); end if;
  if i is null then
    delete from listener l where l.person_id = me() and l.computer_id = my_device() and l.after = wait_for_sentence.after;                    -- one with other keys, or whose sentence went elsewhere
    delete from listener l where l.id in (select x.id from listener x where x.person_id = me() and not exists (select from sentence s where s.listener = x.id and s.todo_id is null) order by x.seen_at desc, x.id offset 199);
    update called c set read_at = coalesce(c.read_at, clock_timestamp()) where c.id = after and c.person_id = me();
    insert into listener (person_id, computer_id, signed_in_at, about, after, session) values (me(), my_device(), keyed, about, after, (select session_of(l) from called c join listener l on l.id = c.listener_id where c.id = after and l.person_id = me() and l.computer_id = my_device())) returning id into i;
  else update listener l set seen_at = clock_timestamp(), about = coalesce(wait_for_sentence.about, l.about) where l.id = i;
  end if; return i;
end $$;
create or replace function pass_sentence(keyed timestamptz, i text, to_ text, why text) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_variable
declare s sentence;
begin
  perform from person where id = me() for no key update; perform still_connected(keyed);
  i := sentence_of(i); to_ := coalesce((select l.id from listening() l where session_of(l) = to_ order by l.at desc limit 1), to_);
  select * into s from sentence x where x.id = i and x.person_id = me(); if not found then perform refuse('no such sentence', 'MU404'); end if;
  if s.todo_id is not null then perform refuse('It is answered already.', 'MU400'); end if;
  if s.listener = to_ and exists (select from listener l where l.id = any (s.passed) and l.computer_id = my_device()) then return; end if;
  if s.read_at is null and (s.out_at is null or s.out_at < s.given_at) or not exists (select from listener l where l.id = s.listener and l.computer_id = my_device()) then perform refuse('You do not have it any more: somebody else does.', 'MU400'); end if;
  if cardinality(s.passed) >= 3 then perform refuse('It was given on three times already. Find out what it concerns, do what you can, and report that.', 'MU400'); end if;
  if to_ = any (s.passed) or not exists (select from listening() l where l.id = to_) then perform refuse('That session does not wait any more, or had it already. Take another one of the list, or do it yourself.', 'MU400'); end if;
  update sentence x set passed = x.passed || s.listener, listener = to_, given_at = clock_timestamp(), out_at = null, read_at = null, why = pass_sentence.why where x.id = i;
end $$;
create or replace function answer_sentence(i text, t text) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin
  update sentence set todo_id = coalesce(todo_id, t) where id = sentence_of(i) and person_id = me(); if not found then perform refuse('answers: there is no such sentence, or the person has taken it back. If they still need the report, send it without', 'MU400'); end if;
end $$;

-- As in step 034, and new: what one session wrote to another without a sentence goes after thirty days. The rest goes with its sentence.
create or replace function clear_listeners() returns void language sql security definer set search_path = musagetes, pg_temp as $$
  delete from listener l where (l.seen_at < clock_timestamp() - interval '30 days' or l.done_at < clock_timestamp() - interval '30 days') and not exists (select from sentence s where s.listener = l.id and s.todo_id is null);
  delete from post where sentence_id is null and at < clock_timestamp() - interval '30 days' $$;
revoke all on function sentence_of, session_of, around, is_free, due_for, free_sentences, call_to, give_to, post_for, has_now, wait_for_anything, hear_anything, heard_anything, letter_of, held_by, may_share, take_sentence, write_post, read_posts, pass_to, answer_letter, share_board from public;
grant execute on function may_share, session_of, around, is_free, wait_for_anything, hear_anything, heard_anything, letter_of, held_by, take_sentence, write_post, read_posts, pass_to, answer_letter, share_board to musagetes_app;
