-- Musagetes. Plain Postgres 17: no extension, no superuser. Works through a transaction pooler: nothing here outlives a transaction.
-- One way of delivering: a row of `message` is one thing for one session: from the person (a letter), from an agent (a word from a colleague),
-- or from the service (live: what the person is saying over a report right now; a hint, never an instruction).
-- Four sorts of state, kept apart:
--   inputs   what came in and is never changed: the report file, item.said, piece, message.title/body
--   act      what the person, an agent or the service did to a to-do, in order; rows are only ever added
--   derived  todo.stage/silent/leaves_at/page/letter_id/opened_at, item.stands/sent/edit/letter_id/seq, recording.status/unsent/used/covered
--   delivery message.announce_at/said/handed_at/read_at/replaced_by/aside_at: how far a message has come. Each fact has its own column
-- Derived columns are written by one function, fold(act), in the transaction that adds the act.
-- *_at columns that lie in the future are the only timers and queues. A hint may start a program sooner; the row is the promise.
-- One lock per person (hold_me) orders everything that writes. Questions without news and pieces of sound do not take it.
-- Nothing here is understood by anybody: speech becomes words, words become rows by their seconds. What they mean is for the agent that reads the letter.
-- One exception, made by the program and marked in the row: the agent could not be reached at the stop, so a model summed up. Its sentence stands beside the person's words, never instead of them.
begin;
create schema musagetes;                                                      -- not "public": Supabase's Data API exposes that one
set local search_path = musagetes, pg_temp;

do $$ begin                                                                   -- roles belong to the whole server, so they may be there already
  if not exists (select from pg_roles where rolname = 'musagetes_app')   then create role musagetes_app login; end if;
  if not exists (select from pg_roles where rolname = 'musagetes_agent') then create role musagetes_agent nologin; end if;
end $$;
grant musagetes_agent to musagetes_app with inherit false, set true;          -- a request from an agent runs as musagetes_agent (set local role)
grant musagetes_app to current_user with inherit true, set true;
alter role musagetes_app set search_path = musagetes, pg_temp;                -- belongs to the role, so it also holds behind a pooler
alter role musagetes_app set idle_in_transaction_session_timeout = '5s';      -- a program that lost its network inside a transaction holds the person's lock no longer than this
alter role musagetes_app set lock_timeout = '8s';                             -- longer than the line above, so whoever waits for such a program gets through
alter role musagetes_app set statement_timeout = '15s';                       -- purge asks for more, for its own transaction

create function me() returns uuid language sql stable set search_path = '' as -- whom this transaction works for; without it no row is visible
$$ select nullif(current_setting('musagetes.person', true), '')::uuid $$;
create function my_device() returns text language sql stable set search_path = '' as
$$ select nullif(current_setting('musagetes.credential', true), '') $$;

-- ---------------------------------------------------------------- tables
create table person (                                                         -- the owner of everything else
  id                uuid primary key default gen_random_uuid(),
  issuer            text, subject text,                                       -- who vouches for them, and what it calls them. Never the mail address: that can change hands
  name              text not null,
  seq               bigint not null default 0,                                -- number of the last act; this row's lock orders one person's work
  speech_allowed_at timestamptz,                                              -- may the sound go to the outside speech service? Nothing else goes anywhere
  created_at        timestamptz not null default clock_timestamp(),
  unique (issuer, subject),
  check ((issuer is null) = (subject is null))
);

create table credential (                                                     -- a one-time code, a phone or browser, a computer
  id         text primary key default replace(gen_random_uuid()::text, '-', ''),
  person_id  uuid not null references person on delete cascade,
  kind       text not null check (kind in ('link', 'browser', 'computer')),
  buys       text check (buys in ('browser', 'computer')),
  hash       bytea unique check (octet_length(hash) = 32),                    -- SHA-256 of the secret, which is shown once and kept nowhere. Null: cannot sign in
  name       text not null default '',
  push       bytea,                                                           -- push address and its keys, sealed with a key that is not in this database
  push_id    bytea,                                                           -- keyed hash of the push address: one phone is told once, and revoking it stops that
  push_host  text check (push_host ~ '^([a-z0-9-]+\.)*push\.apple\.com$|^fcm\.googleapis\.com$|^updates\.push\.services\.mozilla\.com$'),
  created_at timestamptz not null default clock_timestamp(),
  expires_at timestamptz, revoked_at timestamptz,
  renews     text,                                                            -- a code for a computer the person knows already: it gets a new key and keeps its sessions
  unique (person_id, id), unique (person_id, push_id),
  foreign key (person_id, renews) references credential (person_id, id) on delete cascade,
  check (renews is null or kind = 'link' and buys = 'computer'),
  check ((kind = 'link') = (buys is not null)),
  check (kind <> 'link' or expires_at is not null and hash is not null),
  check (kind <> 'computer' or hash is not null),
  check ((push is null) = (push_host is null) and (push is null) = (push_id is null) and (push is null or kind = 'browser'))
);
create index on credential (person_id);

create table file (                                                           -- what lies in object storage or in the local folder: reports and finished sound
  key       text primary key,
  person_id uuid not null,                                                    -- no foreign key: the list must outlive the person until the object is gone
  drop_at   timestamptz default clock_timestamp() + interval '1 day'          -- null: in use. A new object is listed before it is written, so a crash leaves nothing behind
);
create index on file (drop_at) where drop_at is not null;

create table session (                                                        -- one conversation with an agent, on one computer
  person_id   uuid not null references person on delete cascade,
  id          text not null check (id ~ '^[a-z][a-z0-9]{1,20}-[0-9a-f]{8}$'), -- what others write to; made once, never reused
  computer_id text,                                                           -- the only computer that may speak and read for it
  host        text not null check (host ~ '^[a-z][a-z0-9]{1,20}:[A-Za-z0-9._-]{1,100}$'),      -- client:its own id. No vendor is known here
  name        text check (name ~ '^[a-z][a-z0-9-]{1,30}(/[a-z][a-z0-9-]{1,30})?$' and name !~ '-[0-9a-f]{8}$' and name not in ('person', 'service')),   -- a role such as "ops" or "mini/ops"; it can move to another session
  heir        text,                                                           -- the session that took its place: what is written to this one goes there
  about       text not null default '',                                       -- what it works on, so that others can find it
  voice       text, voice_until timestamptz,                                  -- the one process that can wake it, and until when that is believed
  seen_at     timestamptz not null default clock_timestamp(),
  chatter     integer not null default 0, chatter_at timestamptz,             -- how often agents woke it since the person last did, and when they may again
  primary key (person_id, id),
  unique (person_id, computer_id, host), unique (person_id, name),
  foreign key (person_id, computer_id) references credential (person_id, id) on delete set null (computer_id),
  foreign key (person_id, heir) references session (person_id, id) on delete set null (heir),
  check (heir <> id)
);

create table todo (                                                           -- a report or a questionnaire
  id          text primary key default replace(gen_random_uuid()::text, '-', '') check (id ~ '^[a-z0-9-]{4,40}$'),   -- today's ids stay valid
  person_id   uuid not null references person on delete cascade,
  session     text not null,
  kind        text not null check (kind in ('report', 'questions')),
  title       text not null check (length(title) between 1 and 1000),         -- as in message: a letter takes it over
  source      text,
  file        text unique references file (key), sha256 text,
  approve     text check (approve <> ''),                                     -- the one act that one tap approves
  final       boolean not null default false,
  imported    boolean not null default false,                                 -- from the time before this database, when something could end without a letter
  added_at    timestamptz not null default clock_timestamp(),
  -- derived
  stage       text not null default 'open' check (stage in ('open', 'working', 'ready', 'failed', 'done')),
  silent      boolean not null default false,
  leaves_at   timestamptz,                                                    -- a tap or correction has left when this time has come, whoever is running then
  page        bigint not null default 0,                                      -- the act that last changed what the person sees
  letter_id   text,                                                           -- the last letter
  opened_at   timestamptz,
  -- timer
  notify_at   timestamptz, notify_text text, notify_tries integer not null default 0,
  unique (person_id, id),
  foreign key (person_id, session) references session (person_id, id) deferrable initially deferred,        -- deferred: deleting a person takes both
  check ((kind = 'report') = (file is not null and sha256 is not null)),
  check (kind = 'report' or approve is null and not final and stage in ('open', 'done')),
  check (leaves_at is null or stage in ('open', 'done')),                     -- no hold while speech is read or checked
  check (stage <> 'done' or letter_id is not null or imported)                -- nothing is done without a letter
);
create index on todo (person_id, added_at desc);
create index on todo (person_id, leaves_at) where leaves_at is not null;
create index on todo (notify_at) where notify_at is not null;
create index on todo (person_id, session);

create table recording (                                                      -- speech over a report; without a to-do: into a text field
  id         text primary key default replace(gen_random_uuid()::text, '-', '') check (id ~ '^[a-z0-9-]{4,40}$'),
  person_id  uuid not null references person on delete cascade,
  todo_id    text,
  device     jsonb,                                                           -- what the phone is; for a text field also {"about": to-do}, whose names the speech service is told to expect
  started_at timestamptz not null default clock_timestamp(),
  looks      jsonb not null default '{}',                                     -- what was on the screen, looked at and tapped; sent again whole every 5 s
  -- derived (a dictation has no acts: its words come back inside an answer)
  status     text not null default 'recording' check (status in ('recording', 'stopped', 'heard', 'silent', 'sent', 'failed', 'discarded')),
  unsent     boolean not null default false,                                  -- the person is checking rows of it
  used       int4multirange not null default '{}',                            -- the pieces that finished work has listened to; what is not in it never came
  covered    nummultirange not null default '{}',                             -- the seconds that were made into rows: they are never made into rows again
  error      text,
  -- the sound: pieces 0 to filed-1 in one file, later ones as rows of piece
  file       text unique references file (key), filed integer not null default 0,
  film       text unique references file (key),                               -- moving pictures of the screen, where a device can make them. Handed over, never looked at here
  sound_gone boolean not null default false,                                  -- deleted by the retention rule
  expected   integer,                                                         -- how many pieces the phone says there are
  sound_by   timestamptz,                                                     -- nobody waits for sound longer than this: past, an open recording stops and a stopped one goes on with what is there
  -- listening: only the holder of `run` may write here
  heard      jsonb not null default '[]',                                     -- finished sentences [{start, end, text}]; the next worker starts listening after the last one
  tail       text not null default '',                                        -- the unfinished sentence
  run        uuid, tries integer not null default 0,                          -- tries: failures in a row
  work_at    timestamptz,                                                     -- past: a worker is wanted, to listen or, once that is done, to put the sound into one file. future: one was asked for, or holds it until then
  unique (person_id, id),
  foreign key (person_id, todo_id) references todo (person_id, id) on delete cascade,
  check (work_at is null or not sound_gone),
  check (status <> 'stopped' or sound_by is not null),                        -- nobody waits for sound without an end
  check ((file is null) = (filed = 0)),
  check (todo_id is not null or film is null and status in ('recording', 'stopped', 'heard', 'failed'))
);
create index on recording (todo_id);
create index on recording (work_at) where work_at is not null;
create index on recording (sound_by) where sound_by is not null;

create table piece (                                                          -- sound as it came; the key makes a repeated piece harmless
  recording_id text not null, n integer not null check (n between 0 and 200000),
  person_id    uuid not null,
  sound        bytea not null check (octet_length(sound) between 1 and 5000000),
  primary key (recording_id, n),
  foreign key (person_id, recording_id) references recording (person_id, id) on delete cascade
);
alter table piece alter sound set storage external;                           -- it is compressed already

create table act (                                                            -- the log
  person_id    uuid not null references person on delete cascade,
  seq          bigint not null,
  at           timestamptz not null,
  kind         text not null check (kind in ('arrived', 'opened', 'set', 'back', 'started', 'stopped', 'discarded', 'heard', 'failed', 'retry', 'drop', 'send', 'left', 'wrote', 'aside', 'moved', 'imported')),
  by           text not null check (by in ('person', 'agent', 'service')),
  credential_id text,                                                         -- the device or computer; kept after that is deleted
  todo_id      text, recording_id text,
  request_id   text,                                                          -- a retry carries the same one
  body         jsonb not null default '{}',
  primary key (person_id, seq),
  unique (person_id, request_id),
  unique (person_id, seq, by),                                                -- a letter points here
  foreign key (person_id, todo_id) references todo (person_id, id) on delete cascade,
  check (kind not in ('set', 'back', 'drop', 'send', 'retry', 'wrote', 'aside') or by = 'person')     -- only the person decides
);
create index on act (todo_id, seq);

create table message (                                                        -- the mesh: one thing for one session. The text never changes
  id          text primary key default replace(gen_random_uuid()::text, '-', '') check (id ~ '^[a-z0-9-]{4,40}$'),
  person_id   uuid not null references person on delete cascade,
  by          text not null check (by in ('person', 'agent', 'service')),
  act         bigint,                                                         -- a letter: the act of the person it comes from. It says everything up to that act
  from_session text,                                                          -- a word from an agent: which session wrote it
  to_session  text,                                                           -- null: for the person, as an answer to something they wrote
  to_name     text,                                                           -- the receiver as the sender wrote it. What was written to a name goes with the name
  todo_id     text,
  reply_to    text references message on delete set null, hops integer not null default 0 check (hops between 0 and 12),       -- a chain of answers ends
  request_id  text,
  title       text not null check (length(title) between 1 and 1000),
  body        jsonb not null,
  at          timestamptz not null default clock_timestamp(),
  expires_at  timestamptz,                                                    -- a word nobody read in time is not delivered any more. A letter has no end
  replaced_by text,
  announce_at timestamptz, said integer not null default 0,                   -- when a process shall say it in the session, and how often that was done
  warn_at     timestamptz,                                                    -- a letter that is still unread then: the person is told
  handed_at   timestamptz, read_at timestamptz,                               -- handed: the text went out. read: the client said it arrived
  given_to    text,                                                           -- a session that had been handed the text before it moved to this one: it may have acted on it
  aside_at    timestamptz,                                                    -- the person dealt with it otherwise
  unique (person_id, id),
  unique (person_id, act),                                                    -- the same decision can never leave twice
  unique (person_id, from_session, request_id),
  foreign key (person_id, act, by) references act (person_id, seq, by) on delete cascade,                 -- "by the person" holds only next to an act of the person
  foreign key (person_id, todo_id) references todo (person_id, id) on delete cascade,
  foreign key (person_id, from_session) references session (person_id, id) deferrable initially deferred,
  foreign key (person_id, to_session) references session (person_id, id) deferrable initially deferred,
  foreign key (person_id, replaced_by) references message (person_id, id) deferrable initially deferred,
  check (case by when 'person' then act is not null and from_session is null and to_session is not null and expires_at is null
                 when 'service' then act is null and from_session is null and to_session is not null and (todo_id is not null or body ? 'moved_to') and expires_at is not null
                 else act is null and from_session is not null and todo_id is null and (expires_at is null) = (to_session is null) end),
  check (case by when 'person' then jsonb_array_length(coalesce(body->'rows', '[]')) + jsonb_array_length(coalesce(body->'withdrawn', '[]')) > 0 or coalesce(body->>'text', '') <> ''
                 when 'service' then (body ? 'recording' or body ? 'moved_to') and not body ? 'rows'
                 else body = jsonb_build_object('text', body->>'text') end),  -- silence is never a letter; an agent's word is a text and cannot hold rows or an approval
  check (announce_at is null and warn_at is null or read_at is null and replaced_by is null and aside_at is null)
);
create index on message (person_id, to_session) where read_at is null and replaced_by is null and aside_at is null;
create index on message (person_id, at desc);
create index on message (warn_at) where warn_at is not null;
create index on message (person_id, todo_id) where todo_id is not null;       -- the last three: deleting must not read the whole table
create index on message (reply_to) where reply_to is not null;
create index on message (person_id, replaced_by) where replaced_by is not null;
create index on message (person_id, from_session) where from_session is not null;
alter table todo add foreign key (person_id, letter_id) references message (person_id, id) deferrable initially deferred;
create index on todo (person_id, letter_id) where letter_id is not null;

create table item (                                                           -- one question, one thing said, one typed row, one tap
  todo_id      text not null, id text not null check (length(id) between 1 and 100),
  person_id    uuid not null,
  n            bigint generated always as identity,
  source       text not null check (source in ('question', 'spoken', 'typed', 'tap', 'summary')),     -- summary: a model wrote the whole row for the old program; brought over, never made here
  recording_id text,
  said         jsonb not null,                                                -- the agent's question, or the words as spoken with their seconds and the passage they were said over, and a model's `summary` of them with `by_model`, if one was needed
  -- derived
  stands       jsonb,                                                         -- what the agent would get if it left now; null: nothing
  sent         jsonb,                                                         -- what the agent was told last; null: nothing
  edit         jsonb,                                                         -- the correction as the phone sent it, for the check page
  letter_id    text,                                                          -- the letter that told it
  seq          bigint not null default 0,                                     -- the act that last changed it
  primary key (todo_id, id),
  foreign key (person_id, todo_id) references todo (person_id, id) on delete cascade,
  foreign key (person_id, recording_id) references recording (person_id, id) on delete cascade,
  foreign key (person_id, letter_id) references message (person_id, id) deferrable initially deferred,
  check (source <> 'spoken' or recording_id is not null), check (recording_id is null or source in ('spoken', 'summary')),
  check ((sent is null) = (letter_id is null)),
  check (stands->>'kind' is distinct from 'approve' or source in ('tap', 'summary') and coalesce(stands->>'target', '') <> '' and not stands ? 'unresolved'),  -- an approval is a tap on one named act. Nobody here reads one out of words
  check (not stands ? 'by_model' or source in ('spoken', 'summary') and coalesce(stands->>'quote', '') <> ''
    and stands->>'kind' is distinct from 'approve' and not stands ? 'edited_by_owner')                                     -- a model's sentence never stands without the person's words, never approves, and is gone once the person wrote their own
);
create index on item (person_id);
create index on item (recording_id) where recording_id is not null;
create index on item (person_id, letter_id) where letter_id is not null;

create table health (                                                         -- when something that must happen regularly last happened
  what text primary key check (what in ('tick', 'backup')), at timestamptz not null default clock_timestamp(), warn_at timestamptz not null default clock_timestamp()
);
insert into health (what) values ('tick'), ('backup');                        -- a backup that was never set up is an old backup

-- ---------------------------------------------------------------- the log and its fold
create function refuse(why text, code text default 'MU409') returns void language plpgsql set search_path = musagetes, pg_temp as
$$ begin raise exception '%', why using errcode = code; end $$;               -- MU409 changed, MU404 not found, MU403 not allowed, MU400 wrong, MU425 more sound came, MU429 too much

create function present(j jsonb) returns jsonb language sql immutable set search_path = '' as                -- without the empty keys of the outermost level
$$ select coalesce(jsonb_object_agg(key, value), '{}') from jsonb_each(j) where value <> 'null' $$;

create function settle(t text, a act) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare s text; quiet boolean := false;                                       -- after a recording was worked through: what does the person see?
begin
  s := case when exists (select from recording where todo_id = t and status = 'stopped') then 'working'
            when exists (select from recording where todo_id = t and status = 'failed')  then 'failed'
            when exists (select from recording where todo_id = t and status = 'heard')   then 'ready' end;
  if s is null then quiet := a.kind = 'heard'; end if;
  update todo set stage = coalesce(s, case when letter_id is null then 'open' else 'done' end), silent = quiet, page = a.seq, notify_tries = 0,
    notify_at   = case when a.kind in ('heard', 'failed') and s is distinct from 'working' then a.at + interval '4 s' end,
    notify_text = case when quiet then 'silent' else s end
  where id = t;
end $$;

create function fold(a act) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare open_left boolean;
begin
  case a.kind
  when 'opened' then update todo set opened_at = coalesce(opened_at, a.at) where id = a.todo_id;
  when 'set' then
    insert into item (todo_id, person_id, id, source, said)                   -- a row the person typed, or their tap
      select a.todo_id, a.person_id, k, case when k like 'note-%' then 'typed' else 'tap' end, coalesce(a.body->'said'->k, '{}')
      from jsonb_object_keys(a.body->'rows') k where k like 'note-%' or k = 'tap' or k like 'none-%'
      on conflict (todo_id, id) do nothing;
    update item i set stands = nullif(r.value, 'null'), edit = coalesce(a.body->'edits'->i.id, i.edit), seq = a.seq from jsonb_each(a.body->'rows') r where i.todo_id = a.todo_id and i.id = r.key;
    update todo set page = a.seq, silent = false, leaves_at = case when a.body ? 'hold'
      and exists (select from item where todo_id = a.todo_id and stands is distinct from sent) then a.at + make_interval(secs => (a.body->>'hold')::float) end
    where id = a.todo_id;
  when 'back' then
    update item set stands = sent, seq = a.seq where todo_id = a.todo_id and a.body->'ids' ? id;
    update todo set page = a.seq, leaves_at = case when exists (select from item where todo_id = a.todo_id and stands is distinct from sent) then leaves_at end
    where id = a.todo_id;
  when 'stopped' then                                                         -- rows of an earlier reading stay as the person left them
    update recording set status = 'stopped', error = null where id = a.recording_id;
    update todo set stage = 'working', silent = false, page = a.seq, notify_at = null where id = a.todo_id;
  when 'discarded' then update recording set status = 'discarded', unsent = false where id = a.recording_id;
  when 'heard' then
    insert into item (todo_id, person_id, id, source, recording_id, said, stands, seq)
      select a.todo_id, a.person_id, r.value->>'id', 'spoken', a.recording_id, r.value->'said', r.value->'stands', a.seq from jsonb_array_elements(a.body->'rows') with ordinality r order by r.ordinality;
    update recording set unsent = unsent or a.body->'rows' <> '[]', status = case when unsent or a.body->'rows' <> '[]' then 'heard' else 'silent' end, sound_by = null,
      used = (a.body->>'used')::int4multirange, covered = covered + (a.body->>'covered')::nummultirange where id = a.recording_id;
    perform settle(a.todo_id, a);
  when 'failed' then
    update recording set status = 'failed', sound_by = null, error = a.body->>'error', used = (a.body->>'used')::int4multirange where id = a.recording_id;
    perform settle(a.todo_id, a);
  when 'retry' then
    update recording set status = 'stopped', error = null where todo_id = a.todo_id and a.body->'recordings' ? id;
    perform settle(a.todo_id, a);
  when 'drop' then                                                            -- what could not be read, or else everything said
    if exists (select from recording where todo_id = a.todo_id and status = 'failed') then
      update recording set status = case when unsent then 'heard' when not isempty(covered) then 'sent' else 'discarded' end where todo_id = a.todo_id and status = 'failed';      -- what was read before stays
    else
      update recording r set unsent = false, status = case when exists (select from item where recording_id = r.id and sent is not null) then 'sent' else 'discarded' end
        where todo_id = a.todo_id and status = 'heard';                       -- sent: a letter rests on what was said before
      update item set stands = null, seq = a.seq where todo_id = a.todo_id and sent is null;
    end if;
    perform settle(a.todo_id, a);
  when 'left' then
    update item set sent = stands, letter_id = a.body->>'letter' where todo_id = a.todo_id and a.body->'rows' ? id;
    update item set sent = null, letter_id = null where todo_id = a.todo_id and a.body->'withdrawn' ? id;
    update recording set status = 'sent', unsent = false where todo_id = a.todo_id and status in ('heard', 'silent');      -- silent: this letter has said what is missing of it
    select exists (select from item where todo_id = a.todo_id and source = 'question' and sent is null) into open_left;
    update todo set stage = case when open_left then 'open' else 'done' end, leaves_at = null, letter_id = a.body->>'letter' where id = a.todo_id;
  when 'imported' then                                                        -- without a stage: only a letter was brought over
    if not a.body ? 'stage' then return; end if;
    update todo set stage = a.body->>'stage', letter_id = a.body->>'letter', opened_at = (a.body->>'opened')::timestamptz,
      leaves_at = (a.body->>'leaves_at')::timestamptz, silent = coalesce((a.body->>'silent')::boolean, false), page = a.seq where id = a.todo_id;
    update item i set stands = nullif(r.value->'stands', 'null'), sent = nullif(r.value->'sent', 'null'), edit = nullif(r.value->'edit', 'null'), letter_id = r.value->>'letter', seq = a.seq
      from jsonb_each(a.body->'items') r where i.todo_id = a.todo_id and i.id = r.key;
    update recording x set status = r.value->>'status', unsent = coalesce((r.value->>'unsent')::boolean, r.value->>'status' = 'heard'), used = (r.value->>'used')::int4multirange, covered = (r.value->>'covered')::nummultirange
      from jsonb_each(a.body->'recordings') r where x.todo_id = a.todo_id and x.id = r.key;
  else null;                                                                  -- arrived, started, send, wrote, aside, moved: a fact without a consequence of its own
  end case;
end $$;

create function note(kind text, by text, todo text, recording text, body jsonb, request text default null) returns act
language plpgsql set search_path = musagetes, pg_temp as $$
declare a act;                                                                -- the only place that adds an act
begin
  update person set seq = seq + 1 where id = me() returning seq into a.seq;
  insert into act (person_id, seq, at, kind, by, credential_id, todo_id, recording_id, request_id, body)
    values (me(), a.seq, clock_timestamp(), kind, by, my_device(), todo, recording, request, body) returning * into a;
  perform fold(a); return a;
end $$;

-- ---------------------------------------------------------------- a letter leaves
-- The letter, what it replaces, the act and the state: all of it happens or none. The caller holds the person's lock.
-- cause: the act that let it go, when that is not the last one the page shows (send).
-- looked: what the person looked at while they spoke, worded by the program.
create function leave(t text, at timestamptz default clock_timestamp(), cause bigint default null, looked jsonb default null) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare d todo; new_id text := replace(gen_random_uuid()::text, '-', ''); old text[]; before text[]; warned jsonb; lost bigint; ids text[]; changed text[]; gone jsonb; rows jsonb; body jsonb; l message;
begin
  select * into d from todo where id = t;
  if not exists (select from item where todo_id = t and stands is distinct from sent) then return null; end if;
  select array_agg(distinct letter_id), array_agg(id order by n) filter (where stands is not null),
         jsonb_agg(jsonb_build_object('id', id, 'was', sent) order by n) filter (where stands is null)
    into old, changed, gone from item where todo_id = t and sent is not null and stands is distinct from sent;
  -- a remark added to a review that has left belongs to that letter. Only what was said and sent anew (send, with a cause) is a letter beside it
  if cause is null and d.kind = 'report' and exists (select from item where todo_id = t and sent is null and stands is not null) and d.letter_id is not null and d.letter_id <> all (coalesce(old, '{}')) then old := old || d.letter_id; end if;
  -- a letter that replaces another says all that still stands from it, so the old one can be thrown away unread
  select array_agg(id order by n), jsonb_agg(stands || jsonb_build_object('id', id) order by n) into ids, rows
    from item where todo_id = t and stands is not null and (sent is null or letter_id = any (old));
  -- and one that nobody has read hands on what it took back, changed and replaced itself: the agent still believes what it read before that
  before := old;
  for l in select * from message where id = any (old) and read_at is null order by act desc loop
    before := array(select jsonb_array_elements_text(l.body->'replaces') except select unnest(before)) || before;
    changed := array(select id from item where todo_id = t and id = any (ids) and (id = any (changed) or l.body->'changed' ? id) order by n);
    gone := coalesce(gone, '[]') || coalesce((select jsonb_agg(w) from jsonb_array_elements(l.body->'withdrawn') w where not exists (select from item where todo_id = t and id = w->>'id' and stands is not null)
      and not coalesce(gone, '[]') @> jsonb_build_array(jsonb_build_object('id', w->'id'))), '[]');
  end loop;
  -- the same for what the person had not seen, and for sound that was missing
  select jsonb_agg(x order by m.act), (select sum((o.body->>'sound_missing')::int) from message o where o.id = any (old) and o.read_at is null) into warned, lost
    from message m, jsonb_array_elements(case jsonb_typeof(m.body->'attention') when 'array' then m.body->'attention' when 'object' then jsonb_build_array(m.body->'attention') else '[]' end) x where m.id = any (old);
  body := present(jsonb_build_object('rows', coalesce(rows, '[]'), 'changed', nullif(to_jsonb(changed), '[]'), 'withdrawn', nullif(gone, '[]'), 'replaces', to_jsonb(before),
    'no_comment', case when not exists (select from jsonb_array_elements(rows) r where r->>'kind' is distinct from 'none') and rows is not null then true end,
    'still_open', (select jsonb_agg(said->>'text' order by n) from item where todo_id = t and source = 'question' and stands is null),
    'as_spoken', (select jsonb_agg(id order by n) from item where todo_id = t and id = any (ids) and source = 'spoken' and coalesce(stands->>'summary', '') = ''),       -- nobody has read these: words from speech recognition, no label, no approval. A row that the person or a model has put into words says so itself
    'sound_missing', nullif(coalesce(lost, 0) + (select coalesce(sum(upper(x) - lower(x)), 0) from recording r, unnest(int4multirange(int4range(0, greatest(r.expected, upper(r.used), 0))) - r.used) x where r.todo_id = t and r.status in ('heard', 'silent')), 0),
    'attention', nullif(coalesce(warned, '[]') || (select coalesce(jsonb_agg(x), '[]') from (values (looked), ((select said->'attention' from item where todo_id = t and id = 'tap' and sent is null and stands is not null))) l (x) where x is not null), '[]')));
  insert into message (id, person_id, by, act, to_session, todo_id, title, body, at, announce_at, warn_at)
    values (new_id, me(), 'person', coalesce(cause, d.page), d.session, t, d.title, body, leave.at, leave.at, leave.at + interval '1 day');
  perform end_live(id, false) from recording where todo_id = t and status = 'heard';                                                           -- the letter holds it all
  update message set replaced_by = new_id, announce_at = null, warn_at = null where id = any (old);
  perform note('left', 'service', t, null, jsonb_build_object('letter', new_id, 'rows', to_jsonb(coalesce(ids, '{}')), 'withdrawn', coalesce((select jsonb_agg(x->'id') from jsonb_array_elements(gone) x), '[]')));
  return new_id;
end $$;

-- One lock per person. Every transition takes it first, so two transitions of one person never overlap and cannot deadlock.
-- With the lock comes the clock: what was due has left before anything else is looked at or changed. So no program has to run at that moment.
create function hold_me() returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare d todo;
begin
  perform from person where id = me() for no key update;
  if not found then perform refuse('nobody', 'MU404'); end if;
  for d in select * from todo where person_id = me() and leaves_at <= clock_timestamp() order by leaves_at, id loop
    begin perform leave(d.id, d.leaves_at);
    exception when data_exception or integrity_constraint_violation then      -- a mistake in one to-do must not shut the person out of all others: this one waits, the person is told, every hour
      update todo set leaves_at = clock_timestamp() + interval '1 h', notify_at = clock_timestamp(), notify_text = 'stuck', notify_tries = 0 where id = d.id;
      raise warning 'letter of to-do % did not leave: % %', d.id, sqlstate, sqlerrm;
    end;
  end loop;
end $$;

-- The first statement of every request, for its transaction only. A page or a list read after it shows the world after the clock.
create function begin_as(who uuid, device text default null) returns void language plpgsql set search_path = musagetes, pg_temp as $$
begin
  perform set_config('musagetes.person', coalesce(who::text, ''), true), set_config('musagetes.credential', coalesce(device, ''), true);
  if exists (select from todo where person_id = who and leaves_at <= clock_timestamp()) then perform hold_me(); end if;
end $$;

-- ---------------------------------------------------------------- what the person does
create function done_before(request text, k text, t text) returns bigint language plpgsql stable set search_path = musagetes, pg_temp as $$
declare a act;                                                                -- the act this request made when it came the first time
begin
  if request is null then return null; end if;
  select * into a from act where person_id = me() and request_id = request;
  if found and (a.kind, a.todo_id) is distinct from (k, t) then perform refuse('this request id was used for something else', 'MU400'); end if;
  return a.seq;
end $$;

-- One tap, one answer, one correction, one typed row: {row id: what the agent shall get, or null}. The program words it, this decides whether it may.
-- seen: the page number the phone had. A tap that waited in a phone does not undo what was done elsewhere meanwhile; what the same phone did before it does not count as elsewhere.
create function set_rows(t text, rows jsonb, request text default null, seen bigint default null, said jsonb default null, edits jsonb default null) returns bigint language plpgsql set search_path = musagetes, pg_temp as $$
declare d todo; k text; v jsonb; i item; hold int; a act; before bigint;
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
      if v->>'kind' = 'approve' and v->>'target' is distinct from d.approve or v->>'kind' not in ('approve', 'none') and (v->>'kind' <> 'note' or i.sent is null) then perform refuse('no such verdict', 'MU400'); end if;       -- a verdict that was sent can be changed into words
      if d.stage = 'done' and i.sent is null then perform refuse('changed'); end if;
    elsif k like 'note-%' then
      if d.letter_id is null then perform refuse('changed'); end if;
    elsif i.id is null then perform refuse('no such row', 'MU404');
    elsif i.sent is null then perform refuse('changed');
    end if;
  end loop;
  hold := case when d.stage = 'ready' then null
    when exists (select from item where todo_id = t and source = 'question' and sent is null and case when rows ? id then rows->id = 'null' else stands is null end) then 40 else 8 end;
  a := note('set', 'person', t, null, present(jsonb_build_object('hold', hold, 'said', said, 'edits', edits)) || jsonb_build_object('rows', rows), request);
  return a.seq;
end $$;

create function take_back(t text, ids text[], request text default null) returns bigint language plpgsql set search_path = musagetes, pg_temp as $$
declare d todo; a act; before bigint;
begin
  perform hold_me(); select * into d from todo where id = t;
  if not found then perform refuse('no such to-do', 'MU404'); end if;
  before := done_before(request, 'back', t); if before is not null then return before; end if;
  if d.leaves_at is null or (select count(*) from item where todo_id = t and id = any (ids) and stands is distinct from sent) <> cardinality(ids) then perform refuse('it has left'); end if;
  a := note('back', 'person', t, null, jsonb_build_object('ids', to_jsonb(ids)), request); return a.seq;
end $$;

create function press_send(t text, seen_page bigint, shown text[], request text default null, looked jsonb default null) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare d todo; a act; before bigint;
begin
  perform hold_me(); select * into d from todo where id = t;
  if not found then perform refuse('no such to-do', 'MU404'); end if;
  before := done_before(request, 'send', t);                                  -- only a retry of this very request gets the letter it made
  if before is not null then return (select body->>'letter' from act where todo_id = t and kind = 'left' and seq > before order by seq limit 1); end if;
  if d.stage <> 'ready' or d.page <> seen_page then perform refuse('changed'); end if;
  if exists (select from item where todo_id = t and stands is not null and sent is null and id <> all (shown)) then perform refuse('a row was not seen'); end if;
  a := note('send', 'person', t, null, jsonb_build_object('page', seen_page, 'shown', to_jsonb(shown)), request);
  if not exists (select from item where todo_id = t and stands is not null and sent is null) then         -- every row was deleted, and send was pressed
    perform note('set', 'person', t, null, jsonb_build_object('rows', jsonb_build_object('none-' || a.seq, '{"kind": "none"}'::jsonb)));
  end if;
  return leave(t, cause => a.seq, looked => looked);
end $$;

create function drop_said(t text, failed boolean default false) returns void language plpgsql set search_path = musagetes, pg_temp as $$
begin                                                                         -- failed: only what could not be read is meant, so the same call a second time does not take the rest
  perform hold_me();
  if failed and not exists (select from recording where todo_id = t and status = 'failed') then return; end if;
  if not exists (select from todo where id = t and stage in ('ready', 'failed')) then perform refuse('changed'); end if;
  perform note('drop', 'person', t, null, '{}');                              -- its sound stays as long as other sound, as today
  perform end_live(id, true) from recording where todo_id = t and status in ('discarded', 'sent');                               -- sent: only what came after the letter was dropped
end $$;

-- What the phone shows needs no push: the page of a to-do, by its number, and answers from sessions (words), which count as read from now on.
create function seen(t text default null, seen_page bigint default null, words text[] default '{}') returns void language plpgsql set search_path = musagetes, pg_temp as $$
begin
  if not exists (select from todo where id = t and page = seen_page and notify_at is not null) and not exists (select from message where id = any (words) and to_session is null and read_at is null) then return; end if;
  perform hold_me();
  update todo set notify_at = null where id = t and page = seen_page;
  update message set read_at = clock_timestamp(), announce_at = null where id = any (words) and to_session is null and read_at is null;
end $$;

-- ---------------------------------------------------------------- the mesh
-- One session takes the place of another: everything unread, every to-do, so that later answers follow too, and the name, unless it has one of its own:
-- then the name stays where it is and leads to it. The old one is told, unless it did this itself.
create function succeed(old text, new text, by text) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare o session; n session;
begin
  select * into o from session where person_id = me() and id = old for no key update; select * into n from session where person_id = me() and id = new for no key update;
  if old = new or o.id is null or n.id is null then perform refuse('no such session', 'MU404'); end if;
  update session set heir = new, name = case when n.name is not null then name end where person_id = me() and id = old;
  update session set heir = null, name = coalesce(n.name, o.name), chatter_at = null where person_id = me() and id = new;
  update todo set session = new where person_id = me() and session = old;
  update message set aside_at = clock_timestamp(), announce_at = null where person_id = me() and to_session = new and body ? 'moved_to' and read_at is null and aside_at is null;            -- it has the place back
  perform pass_on(old, new, null); if by = 'person' then perform tell_moved(old, new, o.name, true); end if;
  perform note('moved', by, null, null, jsonb_build_object('from', old, 'to', new, 'name', o.name));
end $$;

-- Unread mail goes to another session: all of one session, or what was written to a name. It says who had been handed the text already.
create function pass_on(old text, new text, called text) returns void language sql set search_path = musagetes, pg_temp as $$
  update message set to_session = new, announce_at = clock_timestamp(), said = 0, given_to = case when handed_at is null then given_to else to_session end, handed_at = null
    where person_id = me() and case when called is null then to_session = old else to_name = called and to_session <> new end and not body ? 'moved_to'
      and read_at is null and replaced_by is null and aside_at is null and (expires_at is null or expires_at > clock_timestamp()) $$;
create function tell_moved(old text, new text, called text, everything boolean) returns void language sql set search_path = musagetes, pg_temp as $$
  insert into message (person_id, by, to_session, title, body, announce_at, expires_at)
    values (me(), 'service', old, coalesce(called, old), jsonb_build_object('moved_to', new, 'name', called, 'everything', everything), clock_timestamp(), clock_timestamp() + interval '30 days') $$;

-- What the person can do with mail that nobody takes: hand the whole place of that session to another one, on any computer, or put one message aside.
-- The list on the phone may be old: a session that has been succeeded itself stands for the one that has its place, except to give that place back.
create function hand_over(old text, new text) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare n text;
begin
  perform hold_me(); n := whom(new);
  if exists (select from session where person_id = me() and id = old and heir is not null) then perform refuse('changed'); end if;
  perform succeed(old, case when n = old then new else coalesce(n, new) end, 'person');
end $$;
create function put_aside(m text) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare t text;
begin
  perform hold_me();
  update message set aside_at = clock_timestamp(), announce_at = null, warn_at = null where id = m and read_at is null and replaced_by is null returning todo_id into t;
  if not found then perform refuse('changed'); end if;
  perform note('aside', 'person', t, null, jsonb_build_object('message', m));
end $$;

create function whom(t text) returns text language sql stable set search_path = musagetes, pg_temp as $$      -- a name or an id, followed to the session that has the place now
  with recursive r as (select id, heir from session where person_id = me() and (name = t or id = t)
                       union all select s.id, s.heir from r join session s on s.person_id = me() and s.id = r.heir) select id from r where heir is null $$;

create function first_line(words text) returns text language sql immutable set search_path = '' as           -- the title of a text; empty: there is no text
$$ select left(split_part(btrim(coalesce(words, ''), E' \t\r\n'), E'\n', 1), 80) $$;

-- The person writes to a session. It is a letter like any other.
create function write_to(whom_ text, words text, answers text default null, request text default null) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare a act; m text; s text;
begin
  perform hold_me(); s := whom(whom_);
  if done_before(request, 'wrote', null) is not null then return (select id from message where person_id = me() and act = (select seq from act where person_id = me() and request_id = request)); end if;
  if s is null then perform refuse('no such session', 'MU404'); end if;
  if first_line(words) = '' then perform refuse('nothing written', 'MU400'); end if;
  a := note('wrote', 'person', null, null, jsonb_build_object('to', s), request);
  insert into message (person_id, by, act, to_session, to_name, reply_to, title, body, announce_at, warn_at)
    values (me(), 'person', a.seq, s, whom_, answers, first_line(words), jsonb_build_object('text', words), clock_timestamp(), clock_timestamp() + interval '1 day') returning id into m;
  return m;
end $$;

-- ---------------------------------------------------------------- sound
-- complete: stopped, and every piece is here or it is too late for the rest.
create function sound_of(r text) returns table (have int4multirange, missing int4multirange, complete boolean) language sql stable set search_path = musagetes, pg_temp as $$
  with x as (select d.*, int4multirange(int4range(0, d.filed)) + coalesce((select range_agg(int4range(p.n, p.n + 1)) from piece p where p.recording_id = d.id), '{}') as h from recording d where d.id = r),
       y as (select x.*, int4multirange(int4range(0, greatest(x.expected, upper(x.h), 0))) - x.h as m from x)
  select h, m, status = 'stopped' and (expected is not null and isempty(m) or sound_by <= clock_timestamp()) from y $$;

create function wants_worker(r text) returns boolean language plpgsql set search_path = musagetes, pg_temp as $$
begin                                                                         -- true for one caller in ten seconds: that one starts a worker. One whose lease has run out is shut out
  update recording set work_at = clock_timestamp() + interval '10 s', tries = tries + (run is not null)::int, run = null where id = r and work_at <= clock_timestamp(); return found;
end $$;

create function throw_sound(r text) returns void language sql set search_path = musagetes, pg_temp as $$
  delete from piece where recording_id = r;
  update file set drop_at = clock_timestamp() where key in (select unnest(array[file, film]) from recording where id = r);
  update recording set file = null, filed = 0, film = null, sound_gone = true, run = null, work_at = null, sound_by = null,
    heard = case when status = 'discarded' then '[]' else heard end, tail = '', looks = case when status = 'discarded' then '{}' else looks end where id = r $$;

create function start_recording(t text, device jsonb default null, request text default null) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare r text; before bigint;                                                -- t null: words for a text field
begin
  perform hold_me();
  before := done_before(request, 'started', t); if before is not null then return (select recording_id from act where person_id = me() and seq = before); end if;
  if not exists (select from person where id = me() and speech_allowed_at is not null) then perform refuse('sound may not go to the speech service', 'MU403'); end if;
  if t is not null and not exists (select from todo where id = t and kind = 'report') then perform refuse('not a report', 'MU404'); end if;
  insert into recording (person_id, todo_id, device, work_at, sound_by) values (me(), t, device, clock_timestamp(), clock_timestamp() + interval '90 s') returning id into r;
  if t is not null then perform note('started', 'person', t, r, '{}', request); end if;
  return r;
end $$;

-- Whoever takes the piece, it is stored when this returns. 'gone': the recording was thrown away. 'start': kept, and a worker is wanted. 'kept': kept.
create function put_piece(r text, n int, sound bytea) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording;
begin
  select * into d from recording where id = r for no key update;
  if not found then perform refuse('no such recording', 'MU404'); end if;
  if d.status = 'discarded' or d.sound_gone or d.todo_id is null and d.status not in ('recording', 'stopped') then return 'gone'; end if;
  if n >= d.filed then
    insert into piece (recording_id, n, person_id, sound) values (r, n, me(), sound) on conflict do nothing;
    if found then
      update recording set sound_by = case when status = 'stopped' and expected is not null then sound_by else clock_timestamp() + interval '90 s' end,          -- also when the closed page is back and goes on
        work_at = case when status in ('recording', 'stopped') then coalesce(work_at, clock_timestamp()) else work_at end where id = r;
    end if;
  end if;
  return case when wants_worker(r) then 'start' else 'kept' end;
end $$;

-- The person stopped (pieces: how many there are), or nothing came for 90 s. The reply names what is missing; the phone sends it and calls again.
-- The first call fixes the moment after which the work goes on without the missing pieces. Calling again does not move it.
create function stop_recording(r text, pieces int default null, why text default 'person') returns jsonb language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording; s record;
begin
  perform hold_me(); select * into d from recording where id = r for no key update;
  if not found then perform refuse('no such recording', 'MU404'); end if;
  select * into s from sound_of(r);
  if d.todo_id is null and why <> 'person' then delete from recording where id = r; return '{"status": "discarded", "missing": []}';                         -- the phone went away: no words
  elsif isempty(s.have) and d.status = 'recording' and why = 'person' and coalesce(pieces, 0) = 0 then return jsonb_build_object('status', discard_recording(r), 'missing', '[]'::jsonb);
  elsif isempty(s.have) and d.status = 'recording' and why <> 'person' then update recording set sound_by = null, work_at = null, run = null where id = r;   -- a piece that comes later wakes it up
  elsif d.status = 'stopped' then
    if pieces > coalesce(d.expected, 0) then update recording set expected = pieces, sound_by = clock_timestamp() + interval '30 s' where id = r; end if;
  elsif d.status = 'recording' or d.todo_id is not null and d.status <> 'discarded' and not d.sound_gone                           -- finished: only for sound nobody has listened to, or that the phone names for the first time
        and (not s.have <@ d.used or pieces > coalesce(d.expected, 0) and not int4multirange(int4range(0, pieces)) <@ d.used) then
    if exists (select from todo where id = d.todo_id and leaves_at is not null) then perform leave(d.todo_id); end if;               -- it belongs to the letter before
    update recording set expected = greatest(expected, pieces), sound_by = clock_timestamp() + case when pieces is null then interval '0' else interval '30 s' end, tries = 0,
      heard = case when lower(s.have - d.used) < upper(d.used) then '[]' else heard end,                                             -- a hole was filled: listen to all of it again. Only seconds that are in no row yet become rows
      status = case when todo_id is null then 'stopped' else status end where id = r;
    if d.todo_id is not null then perform note('stopped', case why when 'person' then 'person' else 'service' end, d.todo_id, r, jsonb_build_object('why', why)); end if;
    update recording set work_at = case when run is null then clock_timestamp() else work_at end where id = r;                       -- whoever listens already goes on; a pause after a failure ends here
  else update recording set sound_by = null where id = r;
  end if;
  return (select jsonb_build_object('status', x.status, 'missing', coalesce((select jsonb_agg(n) from unnest(y.missing) g, generate_series(lower(g), upper(g) - 1) n), '[]'), 'start', wants_worker(r))
          from recording x, sound_of(r) y where x.id = r);
end $$;

-- Moving pictures, once they lie in the storage. The letter's reader gets them as a file, also when they come after the letter.
create function add_film(r text, k text) returns void language plpgsql set search_path = musagetes, pg_temp as $$
begin
  perform hold_me();
  update file set drop_at = null where key = k and drop_at > clock_timestamp(); if not found then perform refuse('no such file', 'MU404'); end if;
  update recording set film = k where id = r and film is null and status <> 'discarded' and not sound_gone; if not found then perform refuse('changed'); end if;
end $$;

create function discard_recording(r text) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording;
begin
  perform hold_me(); select * into d from recording where id = r for no key update;
  if not found then return 'discarded'; end if;
  if d.todo_id is null then delete from recording where id = r; return 'discarded'; end if;
  if d.status = 'discarded' then return 'discarded'; end if;
  if d.status <> 'recording' then perform refuse('changed'); end if;
  perform note('discarded', 'person', d.todo_id, r, '{}'); perform throw_sound(r); perform end_live(r, true); return 'discarded';
end $$;

create function retry_said(t text) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare ids text[];
begin
  perform hold_me();
  select array_agg(id) into ids from recording where todo_id = t and status = 'failed' and not sound_gone;
  if ids is null then perform refuse('changed'); end if;
  update recording set tries = 0, run = null, sound_by = clock_timestamp() where id = any (ids);
  perform note('retry', 'person', t, null, jsonb_build_object('recordings', to_jsonb(ids)));
  update recording set work_at = clock_timestamp() where id = any (ids);
end $$;

-- ---------------------------------------------------------------- the worker: it listens, and nothing else
create function to_file(r text) returns boolean language sql stable set search_path = musagetes, pg_temp as         -- is there sound that can go into the file? What lies behind a hole waits until the hole is filled
$$ select exists (select from piece p join recording d on d.id = p.recording_id where d.id = r and p.n = d.filed) $$;

-- claim: this worker has the recording now. `status` says what is to do: recording or stopped: listen from the end of the last sentence in `heard`; anything else: put the sound into one file.
-- Null: another one has it. A new run shuts out the writer before it.
create function claim(r text) returns recording language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording;
begin
  perform hold_me(); select * into d from recording where id = r for no key update;
  if d.work_at is null or d.run is not null and d.work_at > clock_timestamp() then return null; end if;
  d.tries := d.tries + (d.run is not null)::int;                              -- the one before died
  if d.status = 'stopped' and d.tries >= 3 then                               -- the speech service failed three times
    if d.todo_id is null then update recording set status = 'failed', work_at = null, run = null, sound_by = null where id = r; return null; end if;
    update recording set work_at = case when to_file(r) then clock_timestamp() end, run = null where id = r;
    perform note('failed', 'service', d.todo_id, r, jsonb_build_object('error', coalesce(d.error, 'gave up'), 'used', (select have from sound_of(r)))); return null;
  end if;
  update recording set run = gen_random_uuid(), work_at = clock_timestamp() + interval '15 s', tries = d.tries where id = r returning * into d;
  return d;
end $$;

-- keep: every few seconds and at every finished sentence. False: somebody else took over, stop at once.
create function keep(r text, my_run uuid, more jsonb default '[]', now_saying text default '') returns boolean language plpgsql set search_path = musagetes, pg_temp as $$
begin
  update recording set heard = case when more = '[]' then heard else (select jsonb_agg(w order by (w->>'start')::real) from jsonb_array_elements(heard || more) w) end, tail = now_saying, work_at = clock_timestamp() + interval '15 s',
    tries = case when more <> '[]' and status = 'recording' then 0 else tries end where id = r and run = my_run and work_at is not null and (more = '[]' or status in ('recording', 'stopped'));      -- finished: only the file is left, no word is added
  return found;
end $$;

-- let_go: this worker's time is nearly up, more sound came, or a try broke off (why).
-- back_to: the speech service ended with an error, so nothing it said from that second on is believed; the next one listens again from there. A try that ended in an error never counts as complete.
-- After a failure the next one waits 5 s, then 20, then 60, also while the person talks: a speech service that is down is not called thirty times a minute. The third failure after the stop ends it at once.
create function let_go(r text, my_run uuid, why text default null, back_to real default null) returns boolean language plpgsql set search_path = musagetes, pg_temp as $$
begin
  update recording set run = null, tries = tries + (why is not null)::int, error = coalesce(why, error), tail = '',
    heard = case when back_to is null or status not in ('recording', 'stopped') then heard else coalesce((select jsonb_agg(w order by (w->>'start')::real) from jsonb_array_elements(heard) w where (w->>'end')::real <= back_to), '[]') end,
    work_at = clock_timestamp() + case when why is null or status = 'stopped' and tries >= 2 then interval '0' else (array[interval '5 s', '20 s', '60 s'])[least(tries, 2) + 1] end where id = r and run = my_run and work_at is not null;
  return found;
end $$;


-- live: what was said since the last time goes to the session that asked, while the person still talks. rows: as in said_all, made from the sentences that start at or after the second this returns.
-- Every message costs the agent a turn, so there is one in 15 s; after the stop the rest goes at once. A hint: handed out once, never repeated, not confirmed, gone when the letter leaves.
create function tell_live(r text, my_run uuid, rows jsonb default '[]') returns numeric language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording; t todo; upto numeric; last timestamptz; new_ jsonb;
begin
  perform hold_me(); select * into d from recording where id = r and run = my_run and todo_id is not null and status in ('recording', 'stopped') for no key update;
  if not found then perform refuse('not yours any more'); end if;
  select * into t from todo where id = d.todo_id;
  select max((body->>'upto')::numeric), max(at) into upto, last from message where person_id = me() and todo_id = t.id and by = 'service' and body->>'recording' = r and body ? 'live';
  upto := greatest(upto, upper(d.covered), 0);
  select jsonb_agg(value order by ordinality) into new_ from jsonb_array_elements(rows) with ordinality where (value->>'start')::numeric >= upto;
  if new_ is null or d.status = 'recording' and coalesce(last, d.started_at) > clock_timestamp() - interval '15 s' then return upto; end if;
  upto := (select max((value->>'end')::numeric) from jsonb_array_elements(new_));
  insert into message (person_id, by, to_session, todo_id, title, body, announce_at, expires_at)
    values (me(), 'service', t.session, t.id, t.title, jsonb_build_object('recording', r, 'live', new_, 'upto', upto, 'first', last is null, 'last', d.status = 'stopped'), clock_timestamp(), clock_timestamp() + interval '10 min');
  return upto;
end $$;

-- The hints of a recording are over. thrown_away: the words are deleted here, and a session that has heard any of them is told once to forget them, from which second on: what was said before may stand in a letter.
create function end_live(r text, thrown_away boolean) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare t text := (select todo_id from recording where id = r and person_id = me()); since numeric;            -- as the owner of the table: the program itself can delete no message
begin
  select min((w->>'start')::numeric) into since from message m, jsonb_array_elements(m.body->'live') w where m.person_id = me() and m.by = 'service' and m.todo_id = t and m.body->>'recording' = r and m.read_at is not null;
  delete from message where person_id = me() and by = 'service' and todo_id = t and body->>'recording' = r and body ? 'live';
  if thrown_away and since is not null then
    insert into message (person_id, by, to_session, todo_id, title, body, announce_at, expires_at)
      select me(), 'service', session, id, title, jsonb_build_object('recording', r, 'forget', true, 'from', since), clock_timestamp(), clock_timestamp() + interval '30 days' from todo where id = t;
  end if;
end $$;

-- The sound in one file: pieces 0 to upto-1, none missing. From now on it is read from there. The worker does it after said_all, so nobody waits for it; if it dies before, the next one is asked for it.
create function file_sound(r text, my_run uuid, k text, upto int) returns void language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording;
begin
  select * into d from recording where id = r and run = my_run for no key update;
  if not found then perform refuse('not yours any more'); end if;
  if upto <= d.filed or not int4range(0, upto) <@ (select have from sound_of(r)) then perform refuse('a piece is missing', 'MU400'); end if;
  update file set drop_at = null where key = k and drop_at > clock_timestamp(); if not found then perform refuse('no such file', 'MU404'); end if;
  update recording set file = k, filed = upto where id = r;
  update file set drop_at = clock_timestamp() where key = d.file;
  delete from piece where recording_id = r and n < upto;
  if d.status not in ('recording', 'stopped') and not to_file(r) then update recording set run = null, work_at = null where id = r; end if;
end $$;

-- Did an earlier row about these seconds hold the same words? Signs and spaces do not count.
create function said_before(r text, a numeric, b numeric, words text) returns boolean language sql stable set search_path = musagetes, pg_temp as $$
  select strpos(regexp_replace(lower(string_agg(said->>'quote', '' order by n)), '[[:space:][:punct:]。，、？！；：…“”‘’]', '', 'g'), regexp_replace(lower(words), '[[:space:][:punct:]。，、？！；：…“”‘’]', '', 'g')) > 0
    from item where recording_id = r and (said->>'start')::numeric < b and (said->>'end')::numeric > a $$;

-- The words are complete. rows: [{said, stands}] in order, made by rule from the sentences in `heard`: said has its seconds (start, end). If the agent could not be reached, both also have `summary` and `by_model`. read: the pieces they come from.
-- What was said is never dropped in silence: every sentence must lie in a row. What was made into rows before is not made into rows again, so a deleted row cannot come back.
-- The middle of a sentence decides, because a second listening moves its ends a little. For a text field there are no rows: the words stay a day, the sound goes at once.
-- filled: the seconds of pieces that came after others behind them had been listened to. A sentence there may have been heard wrongly ("do ... delete it"): if it reads differently now,
-- it must become a row, marked with the ones it is a second reading of, also when those were deleted or sent. The person chooses.
create function said_all(r text, my_run uuid, read int4multirange, rows jsonb default '[]', filled nummultirange default null) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare d recording; s record; c nummultirange := '{}'; x jsonb; made jsonb := '[]'; a numeric; b numeric; again jsonb;
begin
  perform hold_me(); select * into d from recording where id = r and run = my_run and status = 'stopped' for no key update;
  if not found then perform refuse('not yours any more'); end if;
  select * into s from sound_of(r);
  if not s.complete or not s.have <@ read then perform refuse('more sound came', 'MU425'); end if;
  if d.todo_id is null then
    delete from piece where recording_id = r; update recording set status = 'heard', tail = '', run = null, work_at = null, sound_by = null where id = r; return 'heard';
  end if;
  if filled is null and lower(read - d.used) < upper(d.used) then perform refuse('sound came late: name its seconds', 'MU400'); end if;
  for x in select value from jsonb_array_elements(rows) with ordinality order by ordinality loop
    a := (x->'said'->>'start')::numeric; b := (x->'said'->>'end')::numeric;
    if coalesce(b <= a, true) then perform refuse('a row needs its seconds', 'MU400'); end if;
    if d.covered @> ((a + b) / 2) then
      if not coalesce(filled && numrange(a, b), false) or said_before(r, a, b, x->'said'->>'quote') then perform refuse('this was made into rows before', 'MU400'); end if;
      again := jsonb_build_object('again', (select coalesce(jsonb_agg(id order by n), '[]') from item where recording_id = r and (said->>'start')::numeric < b and (said->>'end')::numeric > a));
      x := jsonb_build_object('said', x->'said' || again, 'stands', x->'stands' || again);
    end if;
    made := made || x; c := c + nummultirange(numrange(a, b, '[]'));
  end loop;
  if exists (select from jsonb_array_elements(d.heard) w, lateral (select (w->>'start')::numeric, (w->>'end')::numeric) q (a, b)
             where not c @> ((q.a + q.b) / 2) and (not d.covered @> ((q.a + q.b) / 2) or filled && numrange(q.a, q.b) and not coalesce(said_before(r, q.a, q.b, w->>'text'), false)))
    then perform refuse('words without a row', 'MU400'); end if;
  if to_file(r) then update recording set work_at = clock_timestamp() + interval '15 s', tail = '' where id = r;               -- the same worker goes on with the file; if it dies, its lease ends and another one is asked
  else update recording set work_at = null, run = null, tail = '' where id = r; end if;
  perform note('heard', 'service', d.todo_id, r, jsonb_build_object('used', read, 'covered', c, 'rows',                       -- a new name for every try: what the person did to a row never lands on another one
    (select coalesce(jsonb_agg(value || jsonb_build_object('id', r || '.' || left(my_run::text, 6) || '.' || ordinality - 1) order by ordinality), '[]') from jsonb_array_elements(made) with ordinality)));
  perform end_live(r, true) from recording where id = r and status = 'silent';                        -- what an earlier try had passed on was not there
  return (select stage from todo where id = d.todo_id);
end $$;

-- ---------------------------------------------------------------- what an agent may do: the functions named agent_ and nothing else
-- self is what the agent's client calls itself (claude:… or codex:…). The computer comes from its token, so a session of another computer cannot even be named.
create function my_session(self text, acts boolean default false) returns text language plpgsql set search_path = musagetes, pg_temp as $$
declare s text;
begin
  if not exists (select from credential where id = my_device() and person_id = me() and kind = 'computer' and revoked_at is null) then perform refuse('not a computer', 'MU403'); end if;
  if self is null then return null; end if;
  insert into session (person_id, id, computer_id, host) values (me(), split_part(self, ':', 1) || '-' || left(replace(gen_random_uuid()::text, '-', ''), 8), my_device(), self)
    on conflict (person_id, computer_id, host) do nothing;
  if acts then update session set seen_at = clock_timestamp(), heir = null where person_id = me() and computer_id = my_device() and host = self returning id into s;      -- it is back, and answers to itself again
  else select id into s from session where person_id = me() and computer_id = my_device() and host = self; end if;
  return s;
end $$;

-- A report or questions for the person. The answer comes back to the session that calls this, or to the one that takes its place.
create function agent_put(self text, kind text, title text, source text, request text, file_key text default null, sha text default null, questions jsonb default null, approve text default null, final boolean default false)
returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_column
declare s text; t text; b jsonb; q jsonb; a act; name text := left(btrim(coalesce(title, ''), E' \t\r\n'), 1000);             -- a title taken from a page can be of any length
begin
  perform hold_me(); s := my_session(self, true);
  if name = '' then perform refuse('a title is missing', 'MU400'); end if;
  b := jsonb_strip_nulls(jsonb_build_object('title', name, 'sha256', coalesce(sha, encode(sha256(convert_to(coalesce(questions::text, ''), 'UTF8')), 'hex')), 'host', self, 'approve', agent_put.approve));
  if request is not null then                                                 -- the same request id: the same to-do. Anything else is new, also with the same words
    select * into a from act where person_id = me() and request_id = request;
    if found then if a.body = b then return a.todo_id; end if; perform refuse('this request id was used for something else', 'MU400'); end if;
  end if;
  if agent_put.kind = 'report' then
    update file set drop_at = null where key = file_key and person_id = me() and drop_at > clock_timestamp(); if not found then perform refuse('no such file', 'MU404'); end if;
  end if;
  insert into todo (person_id, session, kind, title, source, file, sha256, approve, final, notify_at, notify_text)
    values (me(), s, agent_put.kind, name, agent_put.source, file_key, sha, agent_put.approve, agent_put.final, clock_timestamp(), 'new') returning id into t;
  if agent_put.kind = 'questions' then
    if jsonb_typeof(questions) is distinct from 'array' or jsonb_array_length(questions) = 0 then perform refuse('no questions', 'MU400'); end if;
    for q in select value from jsonb_array_elements(questions) loop
      if coalesce(q->>'text', '') = '' or coalesce(q->>'id', '') = '' or q->>'id' ~ '^(note-|none-|tap$)' then perform refuse('bad question', 'MU400'); end if;
      insert into item (todo_id, person_id, id, source, said) values (t, me(), q->>'id', 'question', q);
    end loop;
  end if;
  perform note('arrived', 'agent', t, null, b, request); return t;
end $$;

-- A word to a colleague: to a name or an id, or as the answer to a message (which confirms that one in the same step).
-- To the person only as an answer to something they wrote; what they shall look at or decide goes through agent_put.
create function agent_send(self text, whom_ text, words text, answers text default null, request text default null) returns table (id text, goes_to text, wakes boolean)
language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_column
declare s text; dest text; m message; old message; h int := 0; new_id text;
begin
  perform hold_me(); s := my_session(self, true);
  if first_line(words) = '' or length(words) > 32000 then perform refuse('a message has 1 to 32,000 characters', 'MU400'); end if;
  if answers is not null then
    select * into m from message x where x.person_id = me() and x.id = answers and x.to_session = s and x.handed_at is not null and x.by <> 'service';
    if not found or whom_ is not null then perform refuse('no such message to answer', 'MU404'); end if;
    h := m.hops + 1; dest := whom(m.from_session);                            -- null: the person
  else
    dest := whom(whom_); if dest is null then perform refuse('nobody is called ' || coalesce(whom_, '?'), 'MU404'); end if;
  end if;
  if request is not null then
    select * into old from message x where x.person_id = me() and x.from_session = s and x.request_id = request;
    if found then
      if old.body->>'text' <> words or old.reply_to is distinct from answers or old.to_name is distinct from whom_ then perform refuse('this request id was used for something else', 'MU400'); end if;
      return query select old.id, coalesce(old.to_session, 'person'), exists (select from session x where x.person_id = me() and x.id = old.to_session and x.voice_until > clock_timestamp()); return;
    end if;
  end if;
  if dest = s then perform refuse('that is this session itself', 'MU400'); end if;
  if h > 12 then perform refuse('twelve answers in a row: put it before the person', 'MU429'); end if;
  if (select count(*) from message x where x.person_id = me() and x.from_session = s and x.to_session is not distinct from dest and x.read_at is null and x.aside_at is null and (x.expires_at is null or x.expires_at > clock_timestamp())) >= 10
    then perform refuse('ten messages are unread there: wait', 'MU429'); end if;
  insert into message (person_id, by, from_session, to_session, to_name, reply_to, hops, request_id, title, body, announce_at, expires_at)
    values (me(), 'agent', s, dest, whom_, answers, h, request, first_line(words), jsonb_build_object('text', words), clock_timestamp(), case when dest is not null then clock_timestamp() + interval '1 day' end) returning message.id into new_id;
  update message x set read_at = coalesce(x.read_at, clock_timestamp()), announce_at = null, warn_at = null where x.id = answers and x.person_id = me();
  return query select new_id, coalesce(dest, 'person'), coalesce((select x.voice_until > clock_timestamp() from session x where x.person_id = me() and x.id = dest), false);
end $$;

-- Is there anything this session shall be woken for now? A letter or a live hint always. A word only when agents have not woken it a moment ago.
create function news(x session) returns boolean language sql stable set search_path = musagetes, pg_temp as $$
  select exists (select from message l where l.person_id = x.person_id and l.to_session = x.id and l.read_at is null and l.replaced_by is null and l.aside_at is null and l.announce_at <= clock_timestamp()
    and (l.by = 'person' or l.expires_at > clock_timestamp() and (l.by = 'service' or x.chatter_at is null or x.chatter_at <= clock_timestamp()))) $$;

-- wait: what shall this process say in its session now? All of it comes at once and is said as one notice.
-- self: its session; or several, with commas, for one process that asks for all the sessions that are open on this computer; or 'codex:*' for a helper that speaks for every session of that client which nobody else speaks for.
-- take: this process has just started and speaks for the session from now on; it hears of everything unread at once.
-- note: what the service itself says (sender 'service'), complete, so that nothing has to be read: words said right now (live), words to forget (forget), or who has taken this session's name or place (moved_to). It counts as read the moment it is handed out.
-- What else is handed out here goes to nobody else for 60 s. `told` says it was said in the session. Unread, a letter comes back after 10 min, 1 h, 4 h, then daily; a word after 10 min and 1 h, then only when it is asked for.
-- Words wake a session at most every 20 s, after ten wakes every 2 min, after thirty every 15 min. A letter from the person, or an hour without words, starts the count again.
create function agent_wait(self text, process text, take boolean default false, told text[] default '{}') returns table (session text, id text, title text, sender text, n int, note jsonb) language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_column
declare many boolean := self like '%:*'; v text := case when self like '%:*' then '*' else '' end || process; mine text[]; fresh text[]; scope text[]; now_ timestamptz := clock_timestamp();
begin
  if many then perform my_session(null); else perform my_session(h) from unnest(string_to_array(self, ',')) h; end if;
  scope := array(select x.id from session x where x.person_id = me() and x.computer_id = my_device() and (x.host = any (string_to_array(self, ',')) or many and split_part(x.host, ':', 1) = split_part(self, ':', 1)));
  if not take and told = '{}' and not exists (select from session x where x.person_id = me() and x.id = any (scope)
    and case when x.voice = v then x.voice_until <= now_ + interval '35 s' or news(x) else x.voice_until is null or x.voice_until <= now_ end) then return; end if;      -- nothing new: nothing is locked or written
  perform hold_me(); now_ := clock_timestamp();
  select array_agg(x.id), array_agg(x.id) filter (where x.voice is distinct from v or take and not many) into mine, fresh from session x
    where x.person_id = me() and x.id = any (scope) and (take and not many or x.voice is null or x.voice = v or x.voice_until <= now_);
  update session x set voice = v, voice_until = now_ + interval '70 s', seen_at = case when many then x.seen_at else now_ end,
    chatter_at = case when x.id = any (fresh) and not many then null else x.chatter_at end where x.person_id = me() and x.id = any (mine);
  update message l set said = l.said + 1, announce_at = now_ + case l.by when 'person' then (array[interval '10 min', '1 h', '4 h', '24 h'])[least(l.said, 3) + 1] else (array[interval '10 min', '1 h'])[l.said + 1] end
    where l.person_id = me() and l.to_session = any (mine) and not coalesce(l.to_session = any (fresh), false) and l.id = any (told) and l.announce_at is not null;
  if not many then update message l set announce_at = now_, said = 0 where l.person_id = me() and l.to_session = any (fresh) and l.read_at is null and l.replaced_by is null and l.aside_at is null and (l.expires_at is null or l.expires_at > now_); end if;
  return query
    with w as (select x.id, x.chatter_at is null or x.chatter_at <= now_ as quiet, case when x.chatter_at < now_ - interval '1 h' then 0 else x.chatter end as c,
                 exists (select from message l where l.person_id = me() and l.to_session = x.id and l.by = 'person' and l.announce_at <= now_) as letter from session x where x.person_id = me() and x.id = any (mine)),
         m as (update message l set announce_at = case when l.by <> 'service' then now_ + interval '60 s' end, handed_at = case when l.by = 'service' then now_ else l.handed_at end, read_at = case when l.by = 'service' then now_ end
                 from w where l.person_id = me() and l.to_session = w.id and l.announce_at <= now_ and (l.by = 'person' or l.expires_at > now_ and (l.by = 'service' or w.quiet or w.letter)) returning l.*),
         c as (update session x set chatter = case when w.letter then 0 else w.c + 1 end, chatter_at = case when not w.letter then now_ + case when w.c < 10 then interval '20 s' when w.c < 30 then interval '2 min' else interval '15 min' end end
                 from w where x.person_id = me() and x.id = w.id and exists (select from m where m.to_session = x.id and m.by <> 'service'))
    select m.to_session, m.id, m.title, case m.by when 'service' then 'service' else coalesce(f.name, f.id, 'person') end, m.said, case when m.by = 'service' then m.body end
      from m left join session f on f.person_id = me() and f.id = m.from_session order by array_position(array['person', 'service', 'agent'], m.by), m.at;
end $$;

-- read hands the text out; only `got` marks it read. A reply that never arrived leaves it unread. An old id leads to the newest letter that took its place.
-- from_person is a column of the database, never of the text: this is where the client learns whether it may count as a decision.
-- given_to: another session had been handed this text before it moved here. Whether that one acted on it is not known: check first.
-- files: the report the letter is about, as the person saw it, and moving pictures if there are any. The program hands out a file only when it is named here.
create function agent_read(self text, which text default null) returns table (id text, from_person boolean, sender text, title text, at timestamptz, body jsonb, answers text, instead_of text, files jsonb, given_to text) language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_column
declare s text;
begin
  perform hold_me(); s := my_session(self);
  return query with recursive chain as (select l.id, l.replaced_by from message l where l.person_id = me() and l.id = which union all select l.id, l.replaced_by from chain c join message l on l.id = c.replaced_by and l.person_id = me()),
    m as (update message l set handed_at = clock_timestamp() where l.person_id = me() and l.to_session = s and l.by <> 'service'
      and case when which is null then l.read_at is null and l.replaced_by is null and l.aside_at is null and (l.expires_at is null or l.expires_at > clock_timestamp()) else l.id = (select c.id from chain c where c.replaced_by is null) end returning l.*)
    select m.id, m.by = 'person', coalesce(f.name, f.id, 'person'), m.title, m.at, m.body, m.reply_to, case when m.id <> which then which end,
      (select jsonb_agg(f) from (select jsonb_build_object('what', 'report', 'key', t.file, 'sha256', t.sha256) from todo t where t.id = m.todo_id and t.file is not null union all
        select jsonb_build_object('what', 'film', 'key', x.film, 'recording', x.id) from recording x where x.todo_id = m.todo_id and x.film is not null and exists (select from item i where i.recording_id = x.id and i.letter_id = m.id)) l (f)), m.given_to from m left join session f on f.person_id = me() and f.id = m.from_session order by m.by desc, m.at;
end $$;
create function agent_got(self text, ids text[]) returns int language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare n int; s text;
begin
  perform hold_me(); s := my_session(self);
  update message l set read_at = coalesce(l.read_at, clock_timestamp()), announce_at = null, warn_at = null where l.person_id = me() and l.to_session = s and l.id = any (ids) and l.handed_at is not null;
  get diagnostics n = row_count; return n;
end $$;

-- What became of the words this session sent. Saved, said, handed out, read and answered are different facts.
create function agent_sent(self text) returns table (id text, goes_to text, title text, at timestamptz, said boolean, handed_at timestamptz, read_at timestamptz, answered_by text, expired boolean) language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_column
declare s text := my_session(self);
begin
  return query select l.id, coalesce(l.to_session, 'person'), l.title, l.at, l.said > 0, l.handed_at, l.read_at, (select a.id from message a where a.reply_to = l.id order by a.at limit 1), l.read_at is null and coalesce(l.expires_at <= clock_timestamp(), false)
  from message l where l.person_id = me() and l.from_session = s order by l.at desc limit 20;
end $$;

-- Who is there. Also the way a session says what it works on.
create function agent_sessions(self text, about_ text default null) returns table (id text, name text, client text, computer text, about text, this_one boolean, wakes boolean, seen_at timestamptz) language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_column
declare s text := my_session(self);
begin
  update session x set about = left(about_, 200), seen_at = clock_timestamp() where x.person_id = me() and x.id = s and about_ is not null;
  return query select x.id, x.name, split_part(x.host, ':', 1), c.name, x.about, x.id = s, coalesce(x.voice_until > clock_timestamp(), false), x.seen_at
    from session x left join credential c on c.id = x.computer_id where x.person_id = me() and x.heir is null and (x.name is not null or x.seen_at > clock_timestamp() - interval '7 days') order by x.name nulls last, x.seen_at desc limit 100;
end $$;

-- Take a name, give it away, or drop it (wanted null). A session has one name. Given away, everything goes along: unread mail and to-dos.
-- Taken from a session that was not heard of for a moment, only the name and what was written to it move: that session may just be quiet, and its questions are its own. After a day without a sign everything moves.
-- The one it was taken from is told. Not from a session that is surely there, and not from another computer: letters would follow, and only the person may send those to another computer.
create function agent_name(self text, wanted text, give_to text default null) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare s text; o session; d session;
begin
  perform hold_me(); s := my_session(self, true);
  if wanted is null then update session set name = null where person_id = me() and id = s; return s; end if;
  select * into o from session x where x.person_id = me() and x.name = wanted;
  if give_to is not null then
    select * into d from session x where x.person_id = me() and x.id = whom(give_to);
    if o.id is distinct from s or d.id is null then perform refuse('not yours to give, or nobody to take it', 'MU404'); end if;
    if d.computer_id is distinct from my_device() then perform refuse('on another computer: only the person can move it there', 'MU403'); end if;
    if d.name is not null then perform refuse('that session is called ' || d.name || ' already'); end if;
    perform succeed(s, d.id, 'agent'); return d.id;
  end if;
  if o.id = s then return s; end if;
  if exists (select from session where person_id = me() and id = s and name is not null) then perform refuse('this session has a name already: give it away or drop it first'); end if;
  if o.id is null then update session set name = wanted where person_id = me() and id = s; return s; end if;
  if o.computer_id is distinct from my_device() then perform refuse('held on another computer: only the person can move it', 'MU403'); end if;
  if o.voice not like '*%' and o.voice_until > clock_timestamp() or coalesce(o.voice, '*') like '*%' and o.seen_at > clock_timestamp() - interval '10 min' then perform refuse('held by a session that is still there', 'MU409'); end if;
  if o.seen_at < clock_timestamp() - interval '1 day' then perform succeed(o.id, s, 'agent');
  else
    update session set name = null where person_id = me() and id = o.id; update session set name = wanted where person_id = me() and id = s;
    perform pass_on(null, s, wanted); perform note('moved', 'agent', null, null, jsonb_build_object('from', o.id, 'to', s, 'name', wanted, 'only', 'name'));
  end if;
  perform tell_moved(o.id, s, wanted, o.seen_at < clock_timestamp() - interval '1 day'); return s;
end $$;

-- ---------------------------------------------------------------- the few things that look across people (run as the owner of the tables)
create function due(max_rows int default 50) returns table (what text, person_id uuid, id text) language sql stable security definer set search_path = musagetes, pg_temp as $$
  (select distinct on (person_id) 'leave', person_id, id from todo where leaves_at <= clock_timestamp() limit max_rows) union all             -- begin_as(person) is all it takes
  (select 'work', person_id, id from recording where work_at <= clock_timestamp() order by work_at limit max_rows) union all
  (select 'quiet', person_id, id from recording where sound_by <= clock_timestamp() and status <> 'stopped' order by sound_by limit max_rows) $$;

-- What must happen regularly and did not. /health answers with an error while this names anything, and a monitor outside watches /health.
create function overdue() returns setof text language sql stable set search_path = musagetes, pg_temp as
$$ select what from health where at < clock_timestamp() - case what when 'tick' then interval '10 min' else interval '26 h' end $$;

-- What the phones shall be told. Each notice goes to one caller. After a push that worked the caller empties notify_at (announce_at of a word); otherwise it comes back twice more.
create function take_notices(who uuid default null) returns table (what text, person_id uuid, id text, title text) language sql security definer set search_path = musagetes, pg_temp as $$
  with a as (update todo set notify_tries = notify_tries + 1, notify_at = case when notify_tries < 2 then clock_timestamp() + interval '2 min' end
               where notify_at <= clock_timestamp() and (who is null or person_id = who) returning notify_text, person_id, id, title),
       b as (update message set warn_at = clock_timestamp() + interval '1 day' where warn_at <= clock_timestamp() and (who is null or person_id = who) returning person_id, id, title),
       e as (update message set said = said + 1, announce_at = case when said < 2 then clock_timestamp() + interval '2 min' end
               where to_session is null and announce_at <= clock_timestamp() and (who is null or person_id = who) returning person_id, id, title),
       c as (update health set warn_at = clock_timestamp() + interval '1 day' where warn_at <= clock_timestamp() and what in (select overdue()) returning what)          -- whoever asks: a tick that stands still cannot ask
  select * from a union all select 'unread', person_id, id, title from b union all select 'word', person_id, id, title from e union all select 'old ' || what, null, null, null from c $$;        -- person null: for whoever runs the service

-- The one place where a verified identity becomes a person. The program has checked who vouches (Supabase Auth, an OpenID provider, Tailscale) before it calls.
-- may_join: may a new person come in? Self-hosted only the configured owner; hosted by the rules of that service.
create function person_of(who_says text, who text, called text, may_join boolean default false) returns uuid language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare p uuid;
begin
  if may_join then insert into person (issuer, subject, name) values (who_says, who, called) on conflict (issuer, subject) do nothing; end if;
  select id into p from person where issuer = who_says and subject = who; return p;
end $$;
create function sign_in(secret bytea) returns table (person_id uuid, credential_id text, kind text) language sql stable security definer set search_path = musagetes, pg_temp as $$
  select c.person_id, c.id, c.kind from credential c where c.hash = sha256(secret) and c.kind <> 'link' and c.revoked_at is null and (c.expires_at is null or c.expires_at > clock_timestamp()) $$;
create function redeem(link bytea, secret_hash bytea, called text) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare c credential;                                                         -- a code works once, also when it is used twice at the same moment. renews: the same computer with a new key; the old key ends
begin
  update credential set revoked_at = clock_timestamp() where hash = sha256(link) and kind = 'link' and revoked_at is null and expires_at > clock_timestamp() returning * into c;
  if not found then return null; end if;
  if c.renews is not null then update credential set hash = secret_hash, revoked_at = null where id = c.renews and kind = 'computer' returning id into c.id; return c.id; end if;
  insert into credential (person_id, kind, hash, name) values (c.person_id, c.buys, secret_hash, called) returning id into c.id; return c.id;
end $$;
-- keep_sound null: sound is kept until the person deletes it, as today. Rows and letters are not touched, also when they were never sent.
-- Talk between agents goes after 30 days, and with it sessions that nothing refers to any more.
create function purge(keep_sound interval default null) returns int language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare n int;
begin
  perform throw_sound(id) from recording where not sound_gone and todo_id is not null and status in ('heard', 'silent', 'sent', 'failed', 'discarded') and started_at < clock_timestamp() - keep_sound; get diagnostics n = row_count;
  delete from recording where started_at < clock_timestamp() - interval '1 day' and todo_id is null;                -- one over a report stays, also without a piece: the phone may still have the sound
  delete from message where by = 'agent' and to_session is not null and at < clock_timestamp() - interval '30 days' or by = 'service' and expires_at < clock_timestamp() - interval '1 day'
    and not (read_at is not null and body ? 'live' and exists (select from recording r where r.id = body->>'recording' and r.status in ('recording', 'stopped', 'heard', 'failed')));      -- heard, and not decided yet: the agent may have to be told to forget it
  delete from session s where s.seen_at < clock_timestamp() - interval '30 days' and s.name is null and not exists (select from todo t where t.person_id = s.person_id and t.session = s.id)
    and not exists (select from message m where m.person_id = s.person_id and (m.to_session = s.id or m.from_session = s.id));
  delete from credential where kind = 'link' and expires_at < clock_timestamp() - interval '1 day' or revoked_at < clock_timestamp() - interval '30 days'; return n;
end $$;
create function spent_files(gone text[] default '{}') returns setof text language sql security definer set search_path = musagetes, pg_temp as $$
  delete from file where key = any (gone) and drop_at <= clock_timestamp();   -- first delete the object, then say so here; the next ones come back
  select key from file where drop_at <= clock_timestamp() and key <> all (gone) order by drop_at limit 500 $$;
create function drop_file() returns trigger language plpgsql security definer set search_path = musagetes, pg_temp as
$$ begin update file set drop_at = clock_timestamp() where key = to_jsonb(old)->>coalesce(tg_argv[0], 'file'); return null; end $$;
create trigger drop_file after delete on todo for each row when (old.file is not null) execute function drop_file();
create trigger drop_file after delete on recording for each row when (old.file is not null) execute function drop_file();
create trigger drop_film after delete on recording for each row when (old.film is not null) execute function drop_file('film');

-- ---------------------------------------------------------------- rights
do $$ declare t text; begin
  foreach t in array array['credential', 'file', 'session', 'todo', 'recording', 'piece', 'act', 'message', 'item'] loop
    execute format('alter table %I enable row level security; create policy own on %I using (person_id = (select me())) with check (person_id = (select me()))', t, t);
  end loop; end $$;
alter table person enable row level security; create policy own on person using (id = (select me())) with check (id = (select me()));

revoke all on all functions in schema musagetes from public;
grant usage, create on schema musagetes to musagetes_app;                     -- create: only while the agents' functions change hands, below
grant usage on schema musagetes to musagetes_agent;
grant select on all tables in schema musagetes to musagetes_app;
grant update (issuer, subject, name, seq, speech_allowed_at), delete on person to musagetes_app;
grant insert, update (name, push, push_id, push_host, revoked_at) on credential to musagetes_app;
grant insert, update (drop_at) on file to musagetes_app;
grant insert, update on session to musagetes_app;
grant insert, update (session, stage, silent, leaves_at, page, letter_id, opened_at, notify_at, notify_text, notify_tries), delete on todo to musagetes_app;
grant insert, update, delete on recording to musagetes_app;
grant insert, delete on piece to musagetes_app;
grant insert on act to musagetes_app;                                         -- no update, no delete: the log only grows
grant insert, update (to_session, replaced_by, announce_at, warn_at, said, handed_at, read_at, given_to, aside_at) on message to musagetes_app;  -- who wrote it and what it says never change
grant insert, update (stands, sent, edit, letter_id, seq) on item to musagetes_app;
grant update on health to musagetes_app;
grant execute on all functions in schema musagetes to musagetes_app;
do $$ declare f regprocedure; begin                                           -- they run with the rights of musagetes_app, so row security holds inside them as well
  for f in select oid from pg_proc where pronamespace = 'musagetes'::regnamespace and proname like 'agent\_%' loop
    execute format('grant execute on function %s to musagetes_agent', f); execute format('alter function %s owner to musagetes_app', f);
  end loop; end $$;
revoke create on schema musagetes from musagetes_app;
commit;
