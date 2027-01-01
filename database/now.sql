-- What is in force in the database, up to step 040-approved-after-all. Written by `.venv/bin/python database/now.py`: to be read, never run and never changed by hand.
-- A change is a new step in database/migrations; then the command writes this file anew.
-- Here in the words of Postgres: tables and views, then the functions by name, each with its comments and the file that wrote it last.
-- Not here: the comments of the tables, the rights, whom a function belongs to, and the settings of the logins. They stand in schema.sql and the steps.

create table act (
  person_id uuid not null,
  seq bigint not null,
  at timestamp with time zone not null,
  kind text not null,
  by text not null,
  credential_id text,
  todo_id text,
  recording_id text,
  request_id text,
  body jsonb not null default '{}'::jsonb,
  kept boolean not null default false,
  constraint act_pkey PRIMARY KEY (person_id, seq),
  constraint act_person_id_request_id_key UNIQUE (person_id, request_id),
  constraint act_person_id_seq_by_key UNIQUE (person_id, seq, by),
  constraint act_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE,
  constraint act_person_id_todo_id_fkey FOREIGN KEY (person_id, todo_id) REFERENCES todo(person_id, id) ON DELETE CASCADE,
  constraint act_by_check CHECK (by = ANY (ARRAY['person'::text, 'agent'::text, 'service'::text])),
  constraint act_check CHECK ((kind <> ALL (ARRAY['set'::text, 'back'::text, 'drop'::text, 'send'::text, 'retry'::text, 'wrote'::text, 'aside'::text])) OR by = 'person'::text),
  constraint act_kind_check CHECK (kind = ANY (ARRAY['arrived'::text, 'opened'::text, 'set'::text, 'back'::text, 'started'::text, 'stopped'::text, 'discarded'::text, 'heard'::text, 'failed'::text, 'retry'::text, 'drop'::text, 'send'::text, 'left'::text, 'wrote'::text, 'aside'::text, 'moved'::text, 'imported'::text]))
);
CREATE INDEX act_todo_id_seq_idx ON act USING btree (todo_id, seq);
alter table act enable row level security;
create policy own on act using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));
CREATE TRIGGER note_erased AFTER UPDATE OF body ON act FOR EACH ROW WHEN (new.kind = 'set'::text AND ((old.body -> 'rows'::text) -> 'tap'::text) ? 'summary'::text AND NOT COALESCE(((new.body -> 'rows'::text) -> 'tap'::text) ? 'summary'::text, false)) EXECUTE FUNCTION note_erased();

create table announced (
  person_id uuid not null,
  announcement_id text not null,
  told_at timestamp with time zone,
  opened_at timestamp with time zone,
  constraint announced_pkey PRIMARY KEY (person_id, announcement_id),
  constraint announced_announcement_id_fkey FOREIGN KEY (announcement_id) REFERENCES announcement(id),
  constraint announced_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE
);
alter table announced enable row level security;
create policy own on announced using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));

create table announcement (
  id text not null default replace((gen_random_uuid())::text, '-'::text, ''::text),
  title jsonb not null,
  page text not null,
  words text not null,
  until timestamp with time zone,
  instead text,
  digest bytea not null,
  at timestamp with time zone not null default clock_timestamp(),
  constraint announcement_pkey PRIMARY KEY (id),
  constraint announcement_digest_key UNIQUE (digest),
  constraint announcement_instead_key UNIQUE (instead),
  constraint announcement_instead_fkey FOREIGN KEY (instead) REFERENCES announcement(id),
  constraint announcement_title_check CHECK (title ?& '{zh,en}'::text[])
);
alter table announcement enable row level security;
create policy everybody on announcement for select using (true);
create policy ours on announcement for insert with check (true);

create table auth_due (
  subject text not null,
  at timestamp with time zone not null default clock_timestamp(),
  constraint auth_due_pkey PRIMARY KEY (subject)
);
alter table auth_due enable row level security;

create table called (
  id text not null default replace((gen_random_uuid())::text, '-'::text, ''::text),
  person_id uuid not null,
  sentence_id text not null,
  session text not null,
  round integer not null,
  listener_id text,
  at timestamp with time zone not null default clock_timestamp(),
  read_at timestamp with time zone,
  constraint called_pkey PRIMARY KEY (id),
  constraint called_sentence_id_session_round_key UNIQUE (sentence_id, session, round),
  constraint called_listener_id_fkey FOREIGN KEY (listener_id) REFERENCES listener(id) ON DELETE SET NULL,
  constraint called_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE,
  constraint called_sentence_id_fkey FOREIGN KEY (sentence_id) REFERENCES sentence(id) ON DELETE CASCADE
);
CREATE INDEX called_listener_id_idx ON called USING btree (listener_id);
CREATE INDEX called_person_id_idx ON called USING btree (person_id);
alter table called enable row level security;
create policy own on called using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));

create table counted (
  person_id uuid not null,
  number uuid not null default gen_random_uuid(),
  steps text[] not null default '{}'::text[],
  constraint counted_pkey PRIMARY KEY (person_id),
  constraint counted_number_key UNIQUE (number),
  constraint counted_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE,
  constraint counted_steps_check CHECK (steps <@ '{"signed up","connected an agent","received something","answered it","spoke over a report"}'::text[])
);
alter table counted enable row level security;

create table credential (
  id text not null default replace((gen_random_uuid())::text, '-'::text, ''::text),
  person_id uuid not null,
  kind text not null,
  buys text,
  hash bytea,
  name text not null default ''::text,
  push bytea,
  push_id bytea,
  push_host text,
  created_at timestamp with time zone not null default clock_timestamp(),
  expires_at timestamp with time zone,
  revoked_at timestamp with time zone,
  renews text,
  lapsed boolean not null default false,
  signed_in_at timestamp with time zone not null default clock_timestamp(),
  given boolean not null default false,
  board boolean not null default true,
  constraint credential_pkey PRIMARY KEY (id),
  constraint credential_hash_key UNIQUE (hash),
  constraint credential_person_id_id_key UNIQUE (person_id, id),
  constraint credential_person_id_push_id_key UNIQUE (person_id, push_id),
  constraint credential_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE,
  constraint credential_person_id_renews_fkey FOREIGN KEY (person_id, renews) REFERENCES credential(person_id, id) ON DELETE CASCADE,
  constraint credential_buys_check CHECK (buys = ANY (ARRAY['browser'::text, 'computer'::text])),
  constraint credential_check CHECK (renews IS NULL OR kind = 'link'::text AND buys = 'computer'::text),
  constraint credential_check1 CHECK ((kind = 'link'::text) = (buys IS NOT NULL)),
  constraint credential_check2 CHECK (kind <> 'link'::text OR expires_at IS NOT NULL AND hash IS NOT NULL),
  constraint credential_check3 CHECK (kind <> 'computer'::text OR hash IS NOT NULL),
  constraint credential_check4 CHECK ((push IS NULL) = (push_host IS NULL) AND (push IS NULL) = (push_id IS NULL) AND (push IS NULL OR kind = 'browser'::text)),
  constraint credential_hash_check CHECK (octet_length(hash) = 32),
  constraint credential_kind_check CHECK (kind = ANY (ARRAY['link'::text, 'browser'::text, 'computer'::text])),
  constraint credential_push_host_check CHECK (push_host ~ '^([a-z0-9-]+\.)*push\.apple\.com$|^fcm\.googleapis\.com$|^updates\.push\.services\.mozilla\.com$'::text)
);
CREATE UNIQUE INDEX credential_one_phone ON credential USING btree (push_id) WHERE push_id IS NOT NULL;
CREATE INDEX credential_person_id_idx ON credential USING btree (person_id);
alter table credential enable row level security;
create policy own on credential using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));
CREATE TRIGGER new_keys BEFORE UPDATE OF hash ON credential FOR EACH ROW WHEN (new.kind = 'computer'::text AND new.hash IS DISTINCT FROM old.hash) EXECUTE FUNCTION new_keys();
CREATE TRIGGER not_when_shut BEFORE INSERT ON credential FOR EACH ROW EXECUTE FUNCTION not_when_shut();
CREATE TRIGGER note_erased AFTER UPDATE OF revoked_at ON credential FOR EACH ROW WHEN ((old.revoked_at IS NULL) <> (new.revoked_at IS NULL) AND new.kind <> 'link'::text) EXECUTE FUNCTION note_erased();
CREATE TRIGGER take_phone BEFORE INSERT OR UPDATE OF push, push_id ON credential FOR EACH ROW WHEN (new.push IS NOT NULL OR new.push_id IS NOT NULL) EXECUTE FUNCTION take_phone();

create table dropped (
  key text not null,
  at timestamp with time zone not null,
  constraint dropped_pkey PRIMARY KEY (key)
);
alter table dropped enable row level security;

create table erased (
  what text not null,
  key text not null,
  at timestamp with time zone not null default clock_timestamp(),
  constraint erased_pkey PRIMARY KEY (what, key),
  constraint erased_what_check CHECK (what = ANY (ARRAY['person'::text, 'item'::text, 'recording'::text, 'part'::text, 'credential'::text, 'back'::text, 'read'::text, 'aside'::text, 'keys'::text, 'todo'::text, 'number'::text, 'sentence'::text]))
);
alter table erased enable row level security;

create table file (
  key text not null,
  person_id uuid not null,
  drop_at timestamp with time zone default (clock_timestamp() + '1 day'::interval),
  bytes bigint,
  constraint file_pkey PRIMARY KEY (key)
);
CREATE INDEX file_drop_at_idx ON file USING btree (drop_at) WHERE drop_at IS NOT NULL;
alter table file enable row level security;
create policy own on file using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));

create table health (
  what text not null,
  at timestamp with time zone not null default clock_timestamp(),
  warn_at timestamp with time zone not null default clock_timestamp(),
  constraint health_pkey PRIMARY KEY (what),
  constraint health_what_check CHECK (what = ANY (ARRAY['tick'::text, 'backup'::text]))
);

create table item (
  todo_id text not null,
  id text not null,
  person_id uuid not null,
  n bigint not null generated always as identity,
  source text not null,
  recording_id text,
  said jsonb not null,
  stands jsonb,
  sent jsonb,
  edit jsonb,
  letter_id text,
  seq bigint not null default 0,
  wiped timestamp with time zone,
  constraint item_pkey PRIMARY KEY (todo_id, id),
  constraint item_person_id_letter_id_fkey FOREIGN KEY (person_id, letter_id) REFERENCES message(person_id, id) DEFERRABLE INITIALLY DEFERRED,
  constraint item_person_id_recording_id_fkey FOREIGN KEY (person_id, recording_id) REFERENCES recording(person_id, id) ON DELETE CASCADE,
  constraint item_person_id_todo_id_fkey FOREIGN KEY (person_id, todo_id) REFERENCES todo(person_id, id) ON DELETE CASCADE,
  constraint item_check CHECK (source <> 'spoken'::text OR recording_id IS NOT NULL),
  constraint item_check1 CHECK (recording_id IS NULL OR (source = ANY (ARRAY['spoken'::text, 'summary'::text]))),
  constraint item_check2 CHECK ((sent IS NULL) = (letter_id IS NULL)),
  constraint item_check3 CHECK ((stands ->> 'kind'::text) IS DISTINCT FROM 'approve'::text OR (source = ANY (ARRAY['tap'::text, 'summary'::text])) AND COALESCE(stands ->> 'target'::text, ''::text) <> ''::text AND NOT stands ? 'unresolved'::text),
  constraint item_check4 CHECK (NOT stands ? 'by_model'::text OR (source = ANY (ARRAY['spoken'::text, 'summary'::text])) AND COALESCE(stands ->> 'quote'::text, ''::text) <> ''::text AND (stands ->> 'kind'::text) IS DISTINCT FROM 'approve'::text AND NOT stands ? 'edited_by_owner'::text),
  constraint item_id_check CHECK (length(id) >= 1 AND length(id) <= 100),
  constraint item_source_check CHECK (source = ANY (ARRAY['question'::text, 'spoken'::text, 'typed'::text, 'tap'::text, 'summary'::text]))
);
CREATE INDEX item_person_id_idx ON item USING btree (person_id);
CREATE INDEX item_person_id_idx1 ON item USING btree (person_id) WHERE stands IS NULL AND sent IS NULL AND wiped IS NULL AND source <> 'question'::text;
CREATE INDEX item_person_id_letter_id_idx ON item USING btree (person_id, letter_id) WHERE letter_id IS NOT NULL;
CREATE INDEX item_recording_id_idx ON item USING btree (recording_id) WHERE recording_id IS NOT NULL;
alter table item enable row level security;
create policy own on item using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));
CREATE TRIGGER note_erased AFTER UPDATE OF wiped ON item FOR EACH ROW WHEN (old.wiped IS NULL AND new.wiped IS NOT NULL) EXECUTE FUNCTION note_erased();
CREATE TRIGGER stays_wiped BEFORE UPDATE ON item FOR EACH ROW WHEN (old.wiped IS NOT NULL) EXECUTE FUNCTION stays_wiped();

create table listener (
  id text not null default replace((gen_random_uuid())::text, '-'::text, ''::text),
  person_id uuid not null,
  computer_id text not null,
  signed_in_at timestamp with time zone not null,
  about text,
  after text,
  at timestamp with time zone not null default clock_timestamp(),
  seen_at timestamp with time zone not null default clock_timestamp(),
  done_at timestamp with time zone,
  session text,
  constraint listener_pkey PRIMARY KEY (id),
  constraint listener_person_id_computer_id_fkey FOREIGN KEY (person_id, computer_id) REFERENCES credential(person_id, id) ON DELETE CASCADE,
  constraint listener_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE,
  constraint listener_about_check CHECK (char_length(about) >= 1 AND char_length(about) <= 160)
);
CREATE UNIQUE INDEX listener_after ON listener USING btree (person_id, computer_id, after) WHERE after IS NOT NULL;
CREATE INDEX listener_person_id_seen_at_idx ON listener USING btree (person_id, seen_at);
alter table listener enable row level security;
create policy own on listener using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));

create table message (
  id text not null default replace((gen_random_uuid())::text, '-'::text, ''::text),
  person_id uuid not null,
  by text not null,
  act bigint,
  from_session text,
  to_session text,
  to_name text,
  todo_id text,
  reply_to text,
  hops integer not null default 0,
  request_id text,
  title text not null,
  body jsonb not null,
  at timestamp with time zone not null default clock_timestamp(),
  expires_at timestamp with time zone,
  replaced_by text,
  announce_at timestamp with time zone,
  said integer not null default 0,
  warn_at timestamp with time zone,
  handed_at timestamp with time zone,
  read_at timestamp with time zone,
  given_to text,
  aside_at timestamp with time zone,
  told_at timestamp with time zone,
  constraint message_pkey PRIMARY KEY (id),
  constraint message_person_id_act_key UNIQUE (person_id, act),
  constraint message_person_id_from_session_request_id_key UNIQUE (person_id, from_session, request_id),
  constraint message_person_id_id_key UNIQUE (person_id, id),
  constraint message_person_id_act_by_fkey FOREIGN KEY (person_id, act, by) REFERENCES act(person_id, seq, by) ON DELETE CASCADE,
  constraint message_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE,
  constraint message_person_id_from_session_fkey FOREIGN KEY (person_id, from_session) REFERENCES session(person_id, id) DEFERRABLE INITIALLY DEFERRED,
  constraint message_person_id_replaced_by_fkey FOREIGN KEY (person_id, replaced_by) REFERENCES message(person_id, id) DEFERRABLE INITIALLY DEFERRED,
  constraint message_person_id_to_session_fkey FOREIGN KEY (person_id, to_session) REFERENCES session(person_id, id) DEFERRABLE INITIALLY DEFERRED,
  constraint message_person_id_todo_id_fkey FOREIGN KEY (person_id, todo_id) REFERENCES todo(person_id, id) ON DELETE CASCADE,
  constraint message_reply_to_fkey FOREIGN KEY (reply_to) REFERENCES message(id) ON DELETE SET NULL,
  constraint message_by_check CHECK (by = ANY (ARRAY['person'::text, 'agent'::text, 'service'::text])),
  constraint message_check CHECK (
CASE by
    WHEN 'person'::text THEN act IS NOT NULL AND from_session IS NULL AND to_session IS NOT NULL AND expires_at IS NULL
    WHEN 'service'::text THEN act IS NULL AND from_session IS NULL AND to_session IS NOT NULL AND (todo_id IS NOT NULL OR body ?| '{moved_to,removed}'::text[]) AND expires_at IS NOT NULL
    ELSE act IS NULL AND from_session IS NOT NULL AND todo_id IS NULL AND (expires_at IS NULL) = (to_session IS NULL)
END),
  constraint message_check1 CHECK (
CASE by
    WHEN 'person'::text THEN (jsonb_array_length(COALESCE(body -> 'rows'::text, '[]'::jsonb)) + jsonb_array_length(COALESCE(body -> 'withdrawn'::text, '[]'::jsonb))) > 0 OR COALESCE(body ->> 'text'::text, ''::text) <> ''::text
    WHEN 'service'::text THEN body ?| '{recording,moved_to,removed}'::text[] AND NOT body ? 'rows'::text
    ELSE body = jsonb_build_object('text', body ->> 'text'::text)
END),
  constraint message_check2 CHECK (announce_at IS NULL AND warn_at IS NULL OR read_at IS NULL AND replaced_by IS NULL AND aside_at IS NULL),
  constraint message_hops_check CHECK (hops >= 0 AND hops <= 12),
  constraint message_id_check CHECK (id ~ '^[a-z0-9-]{4,40}$'::text),
  constraint message_title_check CHECK (length(title) >= 1 AND length(title) <= 1000)
);
CREATE INDEX message_person_id_at_idx ON message USING btree (person_id, at DESC);
CREATE INDEX message_person_id_from_session_idx ON message USING btree (person_id, from_session) WHERE from_session IS NOT NULL;
CREATE INDEX message_person_id_replaced_by_idx ON message USING btree (person_id, replaced_by) WHERE replaced_by IS NOT NULL;
CREATE INDEX message_person_id_to_session_idx ON message USING btree (person_id, to_session) WHERE read_at IS NULL AND replaced_by IS NULL AND aside_at IS NULL;
CREATE INDEX message_person_id_todo_id_idx ON message USING btree (person_id, todo_id) WHERE todo_id IS NOT NULL;
CREATE INDEX message_reply_to_idx ON message USING btree (reply_to) WHERE reply_to IS NOT NULL;
CREATE INDEX message_warn_at_idx ON message USING btree (warn_at) WHERE warn_at IS NOT NULL;
alter table message enable row level security;
create policy own on message using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));

create table number (
  id text not null default replace((gen_random_uuid())::text, '-'::text, ''::text),
  person_id uuid not null,
  name text not null,
  project text,
  value text,
  at timestamp with time zone,
  first_at timestamp with time zone not null default clock_timestamp(),
  gone_at timestamp with time zone,
  constraint number_pkey PRIMARY KEY (id),
  constraint number_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE,
  constraint number_name_check CHECK (char_length(name) >= 1 AND char_length(name) <= 40),
  constraint number_project_check CHECK (char_length(project) >= 1 AND char_length(project) <= 40),
  constraint number_value_check CHECK (char_length(value) >= 1 AND char_length(value) <= 24)
);
CREATE UNIQUE INDEX number_of_a_name ON number USING btree (person_id, COALESCE(project, ''::text), name) WHERE gone_at IS NULL;
alter table number enable row level security;
create policy own on number using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));

create table person (
  id uuid not null default gen_random_uuid(),
  issuer text,
  subject text,
  name text not null,
  seq bigint not null default 0,
  speech_allowed_at timestamp with time zone,
  created_at timestamp with time zone not null default clock_timestamp(),
  auth_user uuid,
  auth_asked timestamp with time zone,
  constraint person_pkey PRIMARY KEY (id),
  constraint person_auth_user_key UNIQUE (auth_user),
  constraint person_issuer_subject_key UNIQUE (issuer, subject),
  constraint person_check CHECK ((issuer IS NULL) = (subject IS NULL))
);
alter table person enable row level security;
create policy own on person using ((id = ( SELECT me() AS me))) with check ((id = ( SELECT me() AS me)));
CREATE TRIGGER auth_is_due AFTER DELETE ON person FOR EACH ROW WHEN (old.auth_asked IS NOT NULL) EXECUTE FUNCTION auth_is_due();
CREATE TRIGGER note_erased AFTER DELETE ON person FOR EACH ROW EXECUTE FUNCTION note_erased();

create table piece (
  recording_id text not null,
  n integer not null,
  person_id uuid not null,
  sound bytea storage external not null,
  constraint piece_pkey PRIMARY KEY (recording_id, n),
  constraint piece_person_id_recording_id_fkey FOREIGN KEY (person_id, recording_id) REFERENCES recording(person_id, id) ON DELETE CASCADE,
  constraint piece_n_check CHECK (n >= 0 AND n <= 200000),
  constraint piece_sound_check CHECK (octet_length(sound) >= 1 AND octet_length(sound) <= 5000000)
);
alter table piece enable row level security;
create policy own on piece using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));

create table post (
  n bigint not null generated always as identity,
  id text not null default replace((gen_random_uuid())::text, '-'::text, ''::text),
  person_id uuid not null,
  sentence_id text,
  session text,
  computer text not null,
  about text,
  to_session text,
  text text not null,
  at timestamp with time zone not null default clock_timestamp(),
  listener_id text,
  read_at timestamp with time zone,
  constraint post_pkey PRIMARY KEY (id),
  constraint post_listener_id_fkey FOREIGN KEY (listener_id) REFERENCES listener(id) ON DELETE SET NULL,
  constraint post_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE,
  constraint post_sentence_id_fkey FOREIGN KEY (sentence_id) REFERENCES sentence(id) ON DELETE CASCADE,
  constraint post_about_check CHECK (char_length(about) >= 1 AND char_length(about) <= 160),
  constraint post_check CHECK (sentence_id IS NOT NULL OR to_session IS NOT NULL),
  constraint post_computer_check CHECK (char_length(computer) <= 200),
  constraint post_text_check CHECK (char_length(text) >= 1 AND char_length(text) <= 500)
);
CREATE INDEX post_listener_id_idx ON post USING btree (listener_id);
CREATE INDEX post_person_id_at_idx ON post USING btree (person_id, at);
CREATE INDEX post_person_id_to_session_idx ON post USING btree (person_id, to_session) WHERE read_at IS NULL;
CREATE INDEX post_sentence_id_n_idx ON post USING btree (sentence_id, n);
alter table post enable row level security;
create policy own on post using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));

create table recording (
  id text not null default replace((gen_random_uuid())::text, '-'::text, ''::text),
  person_id uuid not null,
  todo_id text,
  device jsonb,
  started_at timestamp with time zone not null default clock_timestamp(),
  looks jsonb not null default '{}'::jsonb,
  status text not null default 'recording'::text,
  unsent boolean not null default false,
  used int4multirange not null default '{}'::int4multirange,
  covered nummultirange not null default '{}'::nummultirange,
  error text,
  file text,
  filed integer not null default 0,
  film text,
  sound_gone boolean not null default false,
  expected integer,
  sound_by timestamp with time zone,
  heard jsonb not null default '[]'::jsonb,
  tail text not null default ''::text,
  run uuid,
  tries integer not null default 0,
  work_at timestamp with time zone,
  tail_at jsonb not null default '[]'::jsonb,
  wipe boolean not null default false,
  shut boolean not null default false,
  hush nummultirange,
  hush_tries integer not null default 0,
  passed integer not null default 0,
  paid boolean not null default pays(),
  uncut boolean not null default false,
  request_id text,
  constraint recording_pkey PRIMARY KEY (id),
  constraint recording_file_key UNIQUE (file),
  constraint recording_film_key UNIQUE (film),
  constraint recording_one_start UNIQUE (person_id, request_id),
  constraint recording_person_id_id_key UNIQUE (person_id, id),
  constraint recording_file_fkey FOREIGN KEY (file) REFERENCES file(key),
  constraint recording_film_fkey FOREIGN KEY (film) REFERENCES file(key),
  constraint recording_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE,
  constraint recording_person_id_todo_id_fkey FOREIGN KEY (person_id, todo_id) REFERENCES todo(person_id, id) ON DELETE CASCADE,
  constraint recording_check CHECK (work_at IS NULL OR NOT sound_gone),
  constraint recording_check1 CHECK (status <> 'stopped'::text OR sound_by IS NOT NULL),
  constraint recording_check2 CHECK ((file IS NULL) = (filed = 0)),
  constraint recording_check3 CHECK (todo_id IS NOT NULL OR film IS NULL AND (status = ANY (ARRAY['recording'::text, 'stopped'::text, 'heard'::text, 'failed'::text]))),
  constraint recording_id_check CHECK (id ~ '^[a-z0-9-]{4,40}$'::text),
  constraint recording_status_check CHECK (status = ANY (ARRAY['recording'::text, 'stopped'::text, 'heard'::text, 'silent'::text, 'sent'::text, 'failed'::text, 'discarded'::text]))
);
CREATE INDEX recording_person_id_idx ON recording USING btree (person_id) WHERE wipe;
CREATE INDEX recording_sound_by_idx ON recording USING btree (sound_by) WHERE sound_by IS NOT NULL;
CREATE INDEX recording_todo_id_idx ON recording USING btree (todo_id);
CREATE INDEX recording_work_at_idx ON recording USING btree (work_at) WHERE work_at IS NOT NULL;
alter table recording enable row level security;
create policy own on recording using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));
CREATE TRIGGER drop_file AFTER DELETE ON recording FOR EACH ROW WHEN (old.file IS NOT NULL) EXECUTE FUNCTION drop_file();
CREATE TRIGGER drop_film AFTER DELETE ON recording FOR EACH ROW WHEN (old.film IS NOT NULL) EXECUTE FUNCTION drop_file('film');
CREATE TRIGGER note_discarded AFTER UPDATE OF status ON recording FOR EACH ROW WHEN (new.status = 'discarded'::text AND old.status <> 'discarded'::text AND new.todo_id IS NOT NULL) EXECUTE FUNCTION note_erased();
CREATE TRIGGER note_erased AFTER UPDATE OF shut ON recording FOR EACH ROW WHEN (new.shut AND NOT old.shut) EXECUTE FUNCTION note_erased();

create table removed (
  todo_id text not null,
  person_id uuid not null,
  session text not null,
  letters text[] not null,
  added_at timestamp with time zone not null,
  at timestamp with time zone not null default clock_timestamp(),
  heard_at timestamp with time zone,
  constraint removed_pkey PRIMARY KEY (todo_id),
  constraint removed_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE
);
CREATE INDEX removed_person_id_idx ON removed USING btree (person_id);
alter table removed enable row level security;
create policy own on removed using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));

create table review (
  one boolean not null default true,
  person_id uuid not null,
  name text not null,
  hash bytea not null,
  open boolean not null,
  constraint review_pkey PRIMARY KEY (one),
  constraint review_person_id_key UNIQUE (person_id),
  constraint review_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id),
  constraint review_hash_check CHECK (octet_length(hash) = 32),
  constraint review_name_check CHECK (name <> ''::text),
  constraint review_one_check CHECK (one)
);
alter table review enable row level security;

create table ring (
  credential_id text not null,
  person_id uuid not null,
  hash bytea not null,
  sealed bytea not null,
  slip boolean not null default true,
  told text[] not null default '{}'::text[],
  tries integer not null default 0,
  next_at timestamp with time zone not null default clock_timestamp(),
  over_at timestamp with time zone,
  constraint ring_pkey PRIMARY KEY (credential_id),
  constraint ring_credential_id_fkey FOREIGN KEY (credential_id) REFERENCES credential(id) ON DELETE CASCADE,
  constraint ring_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE
);
alter table ring enable row level security;
create policy own on ring using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));

create table sentence (
  id text not null,
  person_id uuid not null,
  text text not null,
  at timestamp with time zone not null default clock_timestamp(),
  listener text,
  given_at timestamp with time zone,
  out_at timestamp with time zone,
  read_at timestamp with time zone,
  passed text[] not null default '{}'::text[],
  late text[] not null default '{}'::text[],
  why text,
  todo_id text,
  round integer not null default 1,
  from_at timestamp with time zone,
  constraint sentence_pkey PRIMARY KEY (id),
  constraint sentence_listener_fkey FOREIGN KEY (listener) REFERENCES listener(id) ON DELETE SET NULL,
  constraint sentence_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE,
  constraint sentence_person_id_todo_id_fkey FOREIGN KEY (person_id, todo_id) REFERENCES todo(person_id, id) ON DELETE CASCADE,
  constraint sentence_text_check CHECK (char_length(text) >= 1 AND char_length(text) <= 4000),
  constraint sentence_why_check CHECK (char_length(why) >= 1 AND char_length(why) <= 300)
);
CREATE UNIQUE INDEX sentence_of_a_listener ON sentence USING btree (listener) WHERE todo_id IS NULL;
CREATE INDEX sentence_person_id_at_idx ON sentence USING btree (person_id, at) WHERE todo_id IS NULL;
CREATE INDEX sentence_todo_id_idx ON sentence USING btree (todo_id) WHERE todo_id IS NOT NULL;
alter table sentence enable row level security;
create policy own on sentence using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));
CREATE TRIGGER gone AFTER DELETE ON sentence FOR EACH ROW EXECUTE FUNCTION sentence_gone();

create table session (
  person_id uuid not null,
  id text not null,
  computer_id text,
  host text not null,
  name text,
  heir text,
  about text not null default ''::text,
  voice text,
  voice_until timestamp with time zone,
  seen_at timestamp with time zone not null default clock_timestamp(),
  chatter integer not null default 0,
  chatter_at timestamp with time zone,
  batch_since timestamp with time zone,
  batch_at timestamp with time zone,
  folder text,
  constraint session_pkey PRIMARY KEY (person_id, id),
  constraint session_person_id_computer_id_host_key UNIQUE (person_id, computer_id, host),
  constraint session_person_id_name_key UNIQUE (person_id, name),
  constraint session_person_id_computer_id_fkey FOREIGN KEY (person_id, computer_id) REFERENCES credential(person_id, id) ON DELETE SET NULL (computer_id),
  constraint session_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE,
  constraint session_person_id_heir_fkey FOREIGN KEY (person_id, heir) REFERENCES session(person_id, id) ON DELETE SET NULL (heir),
  constraint session_check CHECK (heir <> id),
  constraint session_folder_check CHECK (char_length(folder) >= 1 AND char_length(folder) <= 60),
  constraint session_host_check CHECK (host ~ '^[a-z][a-z0-9]{1,20}:[A-Za-z0-9._-]{1,100}$'::text),
  constraint session_id_check CHECK (id ~ '^[a-z][a-z0-9]{1,20}-[0-9a-f]{8}$'::text),
  constraint session_name_check CHECK (name ~ '^[a-z][a-z0-9-]{1,30}(/[a-z][a-z0-9-]{1,30})?$'::text AND name !~ '-[0-9a-f]{8}$'::text AND (name <> ALL (ARRAY['person'::text, 'service'::text])))
);
alter table session enable row level security;
create policy own on session using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));
CREATE TRIGGER removed_follows AFTER UPDATE OF heir ON session FOR EACH ROW WHEN (new.heir IS NOT NULL) EXECUTE FUNCTION removed_follows();

create table struck (
  todo_id text not null,
  id text not null,
  seq bigint not null,
  at timestamp with time zone not null default clock_timestamp(),
  gone int4multirange,
  spans jsonb,
  constraint struck_pkey PRIMARY KEY (todo_id, id, seq)
);
alter table struck enable row level security;
CREATE TRIGGER note_part AFTER INSERT OR UPDATE ON struck FOR EACH ROW WHEN (new.gone IS NULL OR NOT isempty(new.gone)) EXECUTE FUNCTION note_part();

create table ticket (
  hash bytea not null,
  person_id uuid not null,
  credential_id text,
  kind text not null,
  asked jsonb not null default '{}'::jsonb,
  expires_at timestamp with time zone not null,
  used_at timestamp with time zone,
  constraint ticket_pkey PRIMARY KEY (hash),
  constraint ticket_person_id_credential_id_fkey FOREIGN KEY (person_id, credential_id) REFERENCES credential(person_id, id) ON DELETE CASCADE,
  constraint ticket_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE,
  constraint ticket_check CHECK (kind = 'code'::text OR credential_id IS NOT NULL),
  constraint ticket_hash_check CHECK (octet_length(hash) = 32),
  constraint ticket_kind_check CHECK (kind = ANY (ARRAY['code'::text, 'access'::text, 'refresh'::text]))
);
CREATE INDEX ticket_expires_at_idx ON ticket USING btree (expires_at);
CREATE INDEX ticket_person_id_credential_id_idx ON ticket USING btree (person_id, credential_id);
alter table ticket enable row level security;
create policy own on ticket using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));
CREATE TRIGGER not_when_shut BEFORE INSERT ON ticket FOR EACH ROW EXECUTE FUNCTION not_when_shut();

create table todo (
  id text not null default replace((gen_random_uuid())::text, '-'::text, ''::text),
  person_id uuid not null,
  session text not null,
  kind text not null,
  title text not null,
  source text,
  file text,
  sha256 text,
  approve text,
  final boolean not null default false,
  imported boolean not null default false,
  added_at timestamp with time zone not null default clock_timestamp(),
  stage text not null default 'open'::text,
  silent boolean not null default false,
  leaves_at timestamp with time zone,
  page bigint not null default 0,
  letter_id text,
  opened_at timestamp with time zone,
  notify_at timestamp with time zone,
  notify_text text,
  notify_tries integer not null default 0,
  words text,
  drop_at timestamp with time zone,
  constraint todo_pkey PRIMARY KEY (id),
  constraint todo_file_key UNIQUE (file),
  constraint todo_person_id_id_key UNIQUE (person_id, id),
  constraint todo_file_fkey FOREIGN KEY (file) REFERENCES file(key),
  constraint todo_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE,
  constraint todo_person_id_letter_id_fkey FOREIGN KEY (person_id, letter_id) REFERENCES message(person_id, id) DEFERRABLE INITIALLY DEFERRED,
  constraint todo_person_id_session_fkey FOREIGN KEY (person_id, session) REFERENCES session(person_id, id) DEFERRABLE INITIALLY DEFERRED,
  constraint todo_approve_check CHECK (approve <> ''::text),
  constraint todo_by_kind CHECK (
CASE kind
    WHEN 'report'::text THEN true
    WHEN 'feedback'::text THEN approve IS NULL AND NOT final AND file IS NULL
    ELSE approve IS NULL AND NOT final AND (stage = ANY (ARRAY['open'::text, 'done'::text]))
END),
  constraint todo_check CHECK ((kind = 'report'::text) = (file IS NOT NULL AND sha256 IS NOT NULL)),
  constraint todo_check2 CHECK (leaves_at IS NULL OR (stage = ANY (ARRAY['open'::text, 'done'::text]))),
  constraint todo_check3 CHECK (stage <> 'done'::text OR letter_id IS NOT NULL OR imported),
  constraint todo_id_check CHECK (id ~ '^[a-z0-9-]{4,40}$'::text),
  constraint todo_kind CHECK (kind = ANY (ARRAY['report'::text, 'questions'::text, 'feedback'::text])),
  constraint todo_stage_check CHECK (stage = ANY (ARRAY['open'::text, 'working'::text, 'ready'::text, 'failed'::text, 'done'::text])),
  constraint todo_title_check CHECK (length(title) >= 1 AND length(title) <= 1000)
);
CREATE INDEX todo_drop_at_idx ON todo USING btree (drop_at) WHERE drop_at IS NOT NULL;
CREATE INDEX todo_notify_at_idx ON todo USING btree (notify_at) WHERE notify_at IS NOT NULL;
CREATE INDEX todo_person_id_added_at_idx ON todo USING btree (person_id, added_at DESC);
CREATE INDEX todo_person_id_leaves_at_idx ON todo USING btree (person_id, leaves_at) WHERE leaves_at IS NOT NULL;
CREATE INDEX todo_person_id_letter_id_idx ON todo USING btree (person_id, letter_id) WHERE letter_id IS NOT NULL;
CREATE INDEX todo_person_id_session_idx ON todo USING btree (person_id, session);
alter table todo enable row level security;
create policy own on todo using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));
CREATE TRIGGER drop_file AFTER DELETE ON todo FOR EACH ROW WHEN (old.file IS NOT NULL) EXECUTE FUNCTION drop_file();

create table used (
  person_id uuid not null,
  day date not null default CURRENT_DATE,
  sound bigint not null default 0,
  sent integer not null default 0,
  paid bigint not null default 0,
  constraint used_pkey PRIMARY KEY (person_id, day),
  constraint used_person_id_fkey FOREIGN KEY (person_id) REFERENCES person(id) ON DELETE CASCADE
);
alter table used enable row level security;
create policy own on used using ((person_id = ( SELECT me() AS me))) with check ((person_id = ( SELECT me() AS me)));
CREATE TRIGGER keep_sum AFTER DELETE ON used FOR EACH ROW WHEN (old.day >= CURRENT_DATE AND old.sound > 0) EXECUTE FUNCTION keep_sum();

create table used_before (
  day date not null,
  sound bigint not null,
  paid bigint not null default 0,
  constraint used_before_pkey PRIMARY KEY (day)
);
alter table used_before enable row level security;

create view unopened with (security_invoker=true) as
 SELECT p.id AS person_id,
    n.id,
    n.title,
    n.at,
    p.created_at < n.at AS there,
    m.told_at
   FROM announcement n
     CROSS JOIN person p
     LEFT JOIN announced m ON m.person_id = p.id AND m.announcement_id = n.id
  WHERE p.issuer IS DISTINCT FROM 'review'::text AND m.opened_at IS NULL AND NOT (EXISTS ( SELECT
           FROM announcement x
          WHERE x.instead = n.id)) AND (p.created_at < n.at OR n.until IS NULL OR p.created_at < n.until);
-- Moving pictures, once they lie in the storage. The letter's reader gets them as a file, also when they come after the letter.
-- schema.sql
create function add_film(r text, k text) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  perform hold_me();
  update file set drop_at = null where key = k and drop_at > clock_timestamp(); if not found then perform refuse('no such file', 'MU404'); end if;
  update recording set film = k where id = r and film is null and status <> 'discarded' and not sound_gone; if not found then perform refuse('changed'); end if;
end $$;

-- schema.sql
create function agent_got(self text, ids text[]) RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare n int; s text;
begin
  perform hold_me(); s := my_session(self);
  update message l set read_at = coalesce(l.read_at, clock_timestamp()), announce_at = null, warn_at = null where l.person_id = me() and l.to_session = s and l.id = any (ids) and l.handed_at is not null;
  get diagnostics n = row_count; return n;
end $$;

-- Take a name, give it away, or drop it (wanted null). A session has one name. Given away, everything goes along: unread mail and to-dos.
-- Taken from a session that was not heard of for a moment, only the name and what was written to it move: that session may just be quiet, and its questions are its own. After a day without a sign everything moves.
-- The one it was taken from is told. Not from a session that is surely there, and not from another computer: letters would follow, and only the person may send those to another computer.
-- schema.sql
create function agent_name(self text, wanted text, give_to text DEFAULT NULL::text) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- A report or questions for the person. The answer comes back to the session that calls this, or to the one that takes its place.
-- migrations/029-feedback.sql
create function agent_put(self text, kind text, title text, source text, request text, file_key text DEFAULT NULL::text, sha text DEFAULT NULL::text, questions jsonb DEFAULT NULL::jsonb, approve text DEFAULT NULL::text, final boolean DEFAULT false) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
#variable_conflict use_column
declare s text; t text; b jsonb; q jsonb; a act; name text := left(btrim(coalesce(title, ''), E' \t\r\n'), 1000);             -- a title taken from a page can be of any length
begin
  perform hold_me(); s := my_session(self, true);
  if agent_put.kind not in ('report', 'questions') then perform refuse('no such kind', 'MU400'); end if;                -- only the person makes the third: a letter of that kind opens issues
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

-- An id never leads to the next letter before the minute of that one is over: until then the person can take it back.
-- It leads to the newest one whose turn has come. A letter that nobody has read and that was taken back, or that another has replaced, is not given any more: the other says all that still stands.
-- No id: all that is unread. `due`, which is no id: only what is unread and whose minute is over, for a session that looks by itself while it works. A service from before finds no letter of that name and gives none.
-- `=` before an id: this very letter and none that came after it, for a task that has ended and says the same for ever.
-- migrations/021-a-letter-in-its-turn.sql
create function agent_read(self text, which text DEFAULT NULL::text) RETURNS TABLE(id text, from_person boolean, sender text, title text, at timestamp with time zone, body jsonb, answers text, instead_of text, files jsonb, given_to text) LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
#variable_conflict use_column
declare s text; just_this boolean := coalesce(which like '=%', false);
begin
  perform hold_me(); s := my_session(self); which := ltrim(which, '=');
  return query with recursive chain as (select l.id, l.replaced_by, 0 as n from message l where l.person_id = me() and l.id = which
      union all select l.id, l.replaced_by, c.n + 1 from chain c join message l on l.id = c.replaced_by and l.person_id = me() where not just_this),
    m as (update message l set handed_at = clock_timestamp() where l.person_id = me() and l.to_session = s and l.by <> 'service'
      and case when which is null or which = 'due' then (which is null or l.told_at is null or l.told_at <= clock_timestamp()) and l.read_at is null and l.replaced_by is null and l.aside_at is null and (l.expires_at is null or l.expires_at > clock_timestamp())
        else l.id = (select c.id from chain c join message x on x.id = c.id where (c.n = 0 or x.told_at is null or x.told_at <= clock_timestamp()) and (x.read_at is not null or x.replaced_by is null and x.aside_at is null) order by c.n desc limit 1) end returning l.*)
    select m.id, m.by = 'person', coalesce(f.name, f.id, 'person'), m.title, m.at, m.body, m.reply_to, case when m.id <> which and which <> 'due' then which end,
      (select jsonb_agg(f) from (select jsonb_build_object('what', 'report', 'key', t.file, 'sha256', t.sha256) from todo t where t.id = m.todo_id and t.file is not null union all
        select jsonb_build_object('what', 'film', 'key', x.film, 'recording', x.id) from recording x where x.todo_id = m.todo_id and x.film is not null and exists (select from item i where i.recording_id = x.id and i.letter_id = m.id)) l (f)), m.given_to from m left join session f on f.person_id = me() and f.id = m.from_session order by m.by desc, m.at;
end $$;

-- The same request again is known before anything else is asked: whoever it went to may have lost the name since, and it has arrived all the same.
-- migrations/003-words-between-sessions.sql
create function agent_send(self text, whom_ text, words text, answers text DEFAULT NULL::text, request text DEFAULT NULL::text) RETURNS TABLE(id text, goes_to text, wakes boolean) LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
#variable_conflict use_column
declare s text; dest text; m message; old message; h int := 0; new_id text;
begin
  perform hold_me(); s := my_session(self, true);
  if first_line(words) = '' or length(words) > 32000 then perform refuse('a message has 1 to 32,000 characters', 'MU400'); end if;
  if request is not null then
    select * into old from message x where x.person_id = me() and x.from_session = s and x.request_id = request;
    if found then
      if old.body->>'text' <> words or old.reply_to is distinct from answers or old.to_name is distinct from whom_ then perform refuse('this request id was used for something else', 'MU400'); end if;
      return query select old.id, coalesce(old.to_session, 'person'), exists (select from session x where x.person_id = me() and x.id = old.to_session and x.voice_until > clock_timestamp()); return;
    end if;
  end if;
  if answers is not null then
    select * into m from message x where x.person_id = me() and x.id = answers and x.to_session = s and x.handed_at is not null and x.by <> 'service';
    if not found or whom_ is not null then perform refuse('no such message to answer', 'MU404'); end if;
    h := m.hops + 1; dest := whom(m.from_session);                            -- null: the person
  else
    dest := whom(whom_); if dest is null then perform refuse('nobody is called ' || coalesce(whom_, '?'), 'MU404'); end if;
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

-- What became of the words this session sent. Saved, said, handed out, read and answered are different facts.
-- schema.sql
create function agent_sent(self text) RETURNS TABLE(id text, goes_to text, title text, at timestamp with time zone, said boolean, handed_at timestamp with time zone, read_at timestamp with time zone, answered_by text, expired boolean) LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
#variable_conflict use_column
declare s text := my_session(self);
begin
  return query select l.id, coalesce(l.to_session, 'person'), l.title, l.at, l.said > 0, l.handed_at, l.read_at, (select a.id from message a where a.reply_to = l.id order by a.at limit 1), l.read_at is null and coalesce(l.expires_at <= clock_timestamp(), false)
  from message l where l.person_id = me() and l.from_session = s order by l.at desc limit 20;
end $$;

-- The one that asks stands first, however many there are.
-- migrations/003-words-between-sessions.sql
create function agent_sessions(self text, about_ text DEFAULT NULL::text) RETURNS TABLE(id text, name text, client text, computer text, about text, this_one boolean, wakes boolean, seen_at timestamp with time zone) LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
#variable_conflict use_column
declare s text := my_session(self);
begin
  update session x set about = left(about_, 200), seen_at = clock_timestamp() where x.person_id = me() and x.id = s and about_ is not null;
  return query select x.id, x.name, split_part(x.host, ':', 1), c.name, x.about, x.id = s, coalesce(x.voice_until > clock_timestamp(), false), x.seen_at
    from session x left join credential c on c.id = x.computer_id where x.person_id = me() and (x.id = s or x.heir is null and (x.name is not null or x.seen_at > clock_timestamp() - interval '7 days')) order by x.id = s desc, x.name nulls last, x.seen_at desc limit 100;
end $$;

-- A process that has just started hears of everything unread, except what still waits.
-- migrations/002-one-minute.sql
create function agent_wait(self text, process text, take boolean DEFAULT false, told text[] DEFAULT '{}'::text[]) RETURNS TABLE(session text, id text, title text, sender text, n integer, note jsonb) LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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
  if not many then update message l set announce_at = now_, said = 0 where l.person_id = me() and l.to_session = any (fresh) and l.read_at is null and l.replaced_by is null and l.aside_at is null
    and (l.told_at is null or l.told_at <= now_) and (l.expires_at is null or l.expires_at > now_); end if;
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

-- Whether nothing of a recording is left to anybody: every piece was listened to, and every row of it was deleted. A row that a letter had is one that stays.
-- migrations/010-gone-stays-gone.sql
create function all_gone(d recording) RETURNS boolean LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select (select have <@ d.used from sound_of(d.id)) and not exists (select from item i where i.recording_id = d.id and coalesce(i.wiped, 'epoch') = 'epoch' and not exists (select from deleted_rows(i.person_id) g where g.todo_id = i.todo_id and g.id = i.id)) $$;

-- A report is there for it. Nobody needs to have taken it before. What another session has, or has answered, is not answered a second time.
-- migrations/035-board.sql
create function answer_letter(letter text, t text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare r record; was text;
begin
  select * into r from letter_of(letter); if r.sentence is null then perform refuse('answers: there is no such sentence, or the person has taken it back. If they still need the report, send it without', 'MU400'); end if;
  perform from person where id = me() for no key update; select todo_id into was from sentence where id = r.sentence; if was = t then return; end if;
  if was is not null then perform refuse('answers: it is answered already, by another report. If they need yours as well, send it without', 'MU400'); end if;
  if held_by(r.sentence, r.session) is not null then perform refuse('answers: another session has taken it and will answer. What you know belongs on the board', 'MU400'); end if;
  update sentence set todo_id = t where id = r.sentence;
end $$;

-- migrations/035-board.sql
create function answer_sentence(i text, t text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  update sentence set todo_id = coalesce(todo_id, t) where id = sentence_of(i) and person_id = me(); if not found then perform refuse('answers: there is no such sentence, or the person has taken it back. If they still need the report, send it without', 'MU400'); end if;
end $$;

-- Who waits and shares the board. Whose computer is switched off hears nothing.
-- migrations/035-board.sql
create function around() RETURNS SETOF listener LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select l from listening() l where exists (select from credential d where d.id = l.computer_id and d.board) $$;

-- Before that service is asked. What was due from an earlier account of the same person is off, for from now on it is theirs again. False: they are gone meanwhile, and nothing is asked.
-- migrations/034-account.sql
create function ask_auth() RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  with x as (update person set auth_asked = clock_timestamp() where id = me() and issuer = 'https://accounts.google.com' returning subject), off as (delete from auth_due d using x where d.subject = x.subject) select exists (select from x) $$;

-- What that service keeps of this account, for them to take along. Null where it never was asked.
-- migrations/034-account.sql
create function auth_data() RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare d jsonb;
begin
  if not exists (select from person where id = me() and auth_asked is not null) or to_regclass('auth.identities') is null then return null; end if;
  execute $q$select jsonb_strip_nulls(jsonb_build_object('email', i.identity_data->>'email', 'name', i.identity_data->>'full_name', 'picture', i.identity_data->>'avatar_url', 'signed_in', i.last_sign_in_at)) from auth.identities i join musagetes.person p on i.provider = 'google' and i.provider_id = p.subject
    where p.id = musagetes.me() and p.issuer = 'https://accounts.google.com' limit 1$q$ into d; return d;
end $$;

-- migrations/034-account.sql
create function auth_dues() RETURNS SETOF text LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ select subject from auth_due where at <= clock_timestamp() $$;

-- Whoever goes here has to go there: by their button, or once more after a restore. It is only written down, so that nothing over there can hold them up here.
-- migrations/034-account.sql
create function auth_is_due() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
begin insert into auth_due values (old.subject) on conflict (subject) do update set at = excluded.at; return null; end $$;

-- All of it at once. The recordings first, as in every place that takes several locks; the files follow by their triggers, and the backup by `dropped`.
-- migrations/022-a-whole-report.sql
create function away(d todo) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$ begin
  perform from recording where person_id = d.person_id and (todo_id = d.id or device->>'about' = d.id) order by id for update;
  insert into removed (todo_id, person_id, session, letters, added_at) values (d.id, d.person_id, d.session, array(select id from message where todo_id = d.id and by = 'person'), d.added_at) on conflict do nothing;
  insert into erased values ('todo', d.id) on conflict do nothing;
  delete from recording where person_id = d.person_id and todo_id is null and device->>'about' = d.id;          -- words for a field over it
  delete from todo where id = d.id;
end $$;

-- migrations/002-one-minute.sql
create function begin_as(who uuid, device text DEFAULT NULL::text) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  perform set_config('musagetes.person', coalesce(who::text, ''), true), set_config('musagetes.credential', coalesce(device, ''), true);
  if exists (select from todo where person_id = who and leaves_at <= clock_timestamp())
    or exists (select from session where person_id = who and batch_since > clock_timestamp() + interval '5 s') then perform hold_me(); end if;
end $$;

-- migrations/019-one-start-one-recording.sql
create function begun(t text, request text) RETURNS text LANGUAGE plpgsql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
declare d recording;                                                          -- the recording that this number opened when it came the first time
begin
  if request is null then return null; end if;
  select * into d from recording where person_id = me() and request_id = request;
  if not found then return (select recording_id from act where person_id = me() and seq = done_before(request, 'started', t)); end if;
  if t is not null then perform refuse('this request id was used for something else', 'MU400'); end if;
  return d.id;
end $$;

-- What a script brings; the last one that is written stays. In the minute in which the person can still have it back it is taken as ever, so that no agent removes its script too early.
-- migrations/032-numbers.sql
create function bring_number(keyed timestamp with time zone, i text, brought text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare n number;
begin
  if exists (select from number where id = i and person_id = me() and value is null) then perform from person where id = me() for no key update; end if;       -- its first value: one after the other, for there is room for eight. The person before the connection, as everywhere
  perform still_connected(keyed);
  select * into n from number where id = i and person_id = me() and (gone_at is null or gone_at > clock_timestamp() - interval '1 minute') for update;
  if not found and not exists (select from number where id = i and person_id = me()) and not exists (select from erased where what = 'number' and key = i) then perform refuse('no such number', 'MU404'); end if;
  if n.id is null then perform refuse('not wanted any more', 'MU410'); end if;
  if n.value is null and numbers_full() then perform refuse('There are 8 numbers already, and that is the most. The person can take one away by tapping it.', 'MU400'); end if;
  update number set value = brought, at = clock_timestamp() where id = i;
end $$;

-- migrations/035-board.sql
create function call_to(s text, l listener) RETURNS text LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  insert into called (person_id, sentence_id, session, round, listener_id) select x.person_id, x.id, session_of(l), x.round, l.id from sentence x where x.id = s
    on conflict (sentence_id, session, round) do update set listener_id = excluded.listener_id returning id $$;

-- migrations/007-gone-for-good.sql
create function claim(r text) RETURNS recording LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare d recording;
begin
  perform hold_me(); select * into d from recording where id = r for no key update;
  if d.work_at is null or d.run is not null and d.work_at > clock_timestamp() then return null; end if;
  d.tries := d.tries + (d.run is not null)::int;                              -- the one before died
  if d.status = 'stopped' and d.tries >= 3 then                               -- the speech service failed three times
    if d.todo_id is null then update recording set status = 'failed', work_at = null, run = null, sound_by = null where id = r; return null; end if;
    update recording set work_at = case when to_file(r) and d.used @> d.filed then clock_timestamp() end, run = null where id = r;
    perform note('failed', 'service', d.todo_id, r, jsonb_build_object('error', coalesce(d.error, 'gave up'), 'used', (select have from sound_of(r)))); return null;
  end if;
  update recording set run = gen_random_uuid(), work_at = clock_timestamp() + interval '15 s', tries = d.tries where id = r returning * into d;
  return d;
end $$;

-- One of them. The account goes there, and its user when no other account hangs on it; when one does, that user is left with what that one said and nothing of who went.
-- migrations/034-account.sql
create function clear_auth(s text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare us uuid[]; u uuid;
begin
  perform from auth_due where subject = s and at <= clock_timestamp() for update; if not found then return; end if;          -- who comes again has taken it away, or waits here
  if exists (select from person p where p.subject = s and p.issuer = 'https://accounts.google.com' and p.auth_asked is not null) then delete from auth_due where subject = s; return; end if;          -- they are here: a restore was taken back
  execute 'select array_agg(distinct user_id order by user_id) from auth.identities where provider = ''google'' and provider_id = $1' into us using s;
  foreach u in array coalesce(us, '{}') loop
    execute 'select from auth.users where id = $1 for update' using u;
    execute 'delete from auth.identities where provider = ''google'' and provider_id = $1 and user_id = $2' using s, u;
    execute 'delete from auth.users u where u.id = $1 and not exists (select from auth.identities i where i.user_id = u.id)' using u;
    execute 'update auth.users u set raw_user_meta_data = (select i.identity_data from auth.identities i where i.user_id = u.id order by i.last_sign_in_at desc limit 1) where u.id = $1' using u;
  end loop;
  delete from auth_due where subject = s and at < clock_timestamp() - interval '1 day';
end $$;

-- As in step 034, and new: what one session wrote to another without a sentence goes after thirty days. The rest goes with its sentence.
-- migrations/035-board.sql
create function clear_listeners() RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  delete from listener l where (l.seen_at < clock_timestamp() - interval '30 days' or l.done_at < clock_timestamp() - interval '30 days') and not exists (select from sentence s where s.listener = l.id and s.todo_id is null);
  delete from post where sentence_id is null and at < clock_timestamp() - interval '30 days' $$;

-- Once a minute: those that nobody can have back.
-- migrations/032-numbers.sql
create function clear_numbers() RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  with x as (delete from number where gone_at < clock_timestamp() - interval '1 minute' returning id) insert into erased select 'number', id from x on conflict do nothing $$;

-- The only place that says which rows are meant. Of a verdict only one that had been changed into words: the tap itself says nothing of theirs.
-- migrations/007-gone-for-good.sql
create function deleted_rows(who uuid DEFAULT NULL::uuid) RETURNS SETOF item LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select i.* from item i where i.stands is null and i.sent is null and i.wiped is null and i.source <> 'question' and (who is null or i.person_id = who)
    and (i.source <> 'tap' or exists (select from act a where a.person_id = i.person_id and a.todo_id = i.todo_id and a.kind = 'set' and a.body->'rows'->i.id->>'kind' = 'note' and a.body->'rows'->i.id ? 'summary'))
    and not exists (select from message m where m.person_id = i.person_id and m.todo_id = i.todo_id and m.by = 'person'
      and (m.body->'rows' @> jsonb_build_array(jsonb_build_object('id', i.id)) or m.body->'withdrawn' @> jsonb_build_array(jsonb_build_object('id', i.id)))) $$;

-- migrations/010-gone-stays-gone.sql
create function digest_of(who uuid) RETURNS text LANGUAGE sql IMMUTABLE SET search_path TO '' as $$ select encode(sha256(convert_to(who::text, 'UTF8')), 'hex') $$;

-- schema.sql
create function discard_recording(r text) RETURNS text LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare d recording;
begin
  perform hold_me(); select * into d from recording where id = r for no key update;
  if not found then return 'discarded'; end if;
  if d.todo_id is null then delete from recording where id = r; return 'discarded'; end if;
  if d.status = 'discarded' then return 'discarded'; end if;
  if d.status <> 'recording' then perform refuse('changed'); end if;
  perform note('discarded', 'person', d.todo_id, r, '{}'); perform throw_sound(r); perform end_live(r, true); return 'discarded';
end $$;

-- schema.sql
create function done_before(request text, k text, t text) RETURNS bigint LANGUAGE plpgsql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
declare a act;                                                                -- the act this request made when it came the first time
begin
  if request is null then return null; end if;
  select * into a from act where person_id = me() and request_id = request;
  if found and (a.kind, a.todo_id) is distinct from (k, t) then perform refuse('this request id was used for something else', 'MU400'); end if;
  return a.seq;
end $$;

-- schema.sql
create function drop_file() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ begin update file set drop_at = clock_timestamp() where key = to_jsonb(old)->>coalesce(tg_argv[0], 'file'); return null; end $$;

-- migrations/022-a-whole-report.sql
create function drop_now(t text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare d todo; waits boolean;
begin
  perform hold_me(); select * into d from todo where id = t and person_id = me() and drop_at <= clock_timestamp(); if not found then return; end if;
  -- Does its session still wait for something about it, or has it heard words that were not sent yet? Then it is told that there will be none. One that has read the last letter knows all there was.
  waits := coalesce((select read_at is null and aside_at is null from message where todo_id = t and by = 'person' order by act desc limit 1), not d.final and d.stage <> 'done')
    or exists (select from message where todo_id = t and by = 'service' and body ? 'live' and read_at is not null);
  perform away(d);
  if waits then insert into message (person_id, by, to_session, title, body, announce_at, expires_at) values (me(), 'service', d.session, 'removed', jsonb_build_object('removed', d.id), clock_timestamp(), clock_timestamp() + interval '30 days'); end if;
end $$;

-- The person takes it away, or wants it back.
-- migrations/032-numbers.sql
create function drop_number(i text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  update number set gone_at = coalesce(gone_at, clock_timestamp()) where id = i and person_id = me(); if not found then perform refuse('no such number', 'MU404'); end if;
end $$;

-- migrations/029-feedback.sql
create function drop_report(t text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ begin
  perform hold_me(); update todo set drop_at = clock_timestamp() + interval '6 s' where id = t and person_id = me() and kind <> 'questions' and drop_at is null;
  if not found and not exists (select from todo where id = t and person_id = me() and drop_at is not null) and not exists (select from removed where todo_id = t and person_id = me()) then perform refuse('no such report', 'MU404'); end if;
end $$;

-- migrations/007-gone-for-good.sql
create function drop_said(t text, failed boolean DEFAULT false) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare unread boolean;
begin                                                                         -- failed: only what could not be read is meant, so the same call a second time does not take the rest
  perform hold_me(); unread := exists (select from recording where todo_id = t and status = 'failed');
  if failed and not unread then return; end if;
  if not exists (select from todo where id = t and stage in ('ready', 'failed')) then perform refuse('changed'); end if;
  update recording set wipe = true where todo_id = t and case when unread then status = 'failed' else status in ('heard', 'silent') end;
  perform note('drop', 'person', t, null, case when unread then jsonb_build_object('used', (select jsonb_object_agg(id, (select have from sound_of(id))) from recording where todo_id = t and status = 'failed')) else '{}' end);      -- decided, though nobody has understood it
  perform end_live(id, true) from recording where todo_id = t and status in ('discarded', 'sent');                               -- sent: only what came after the letter was dropped
end $$;

-- They take it back. Says whether an agent may have it already: that one goes on, for nobody can call it back. Asked once more, when the reply was lost, it may.
-- migrations/033-say.sql
create function drop_sentence(i text) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare s sentence;
begin
  perform from person where id = me() for no key update;
  select * into s from sentence where id = i and person_id = me();
  if not found then if exists (select from erased where what = 'sentence' and key = i) then return true; end if; perform refuse('no such sentence', 'MU404'); end if;
  if s.todo_id is not null then perform refuse('it was answered'); end if;                                                             -- it goes with its report
  delete from sentence where id = i; return coalesce(s.out_at, s.read_at) is not null;
end $$;

-- these: as to_throw named them. failed: they saw that something could not be read, and meant only that. If that has changed, nothing goes. All of them or none: what is not as it was then is no longer what they saw. One that is discarded, or that nobody knows, is done already; so is a request that comes twice.
-- migrations/030-thrown-away-by-name.sql
create function drop_these(t text, these jsonb, failed boolean, request text DEFAULT NULL::text) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare d recording; meant text[] := '{}'; bad text[] := '{}';
begin
  perform hold_me();
  if done_before(request, 'drop', t) is not null then return; end if;
  if jsonb_typeof(these) is distinct from 'object' or these = '{}' then perform refuse('which ones?', 'MU400'); end if;
  if exists (select from recording where these ? id and todo_id is distinct from t) then perform refuse('of something else', 'MU400'); end if;
  for d in select * from recording where these ? id order by id for no key update loop                          -- a piece takes the recording and not the person
    continue when d.status = 'discarded';
    if d.status not in ('heard', 'silent', 'failed') or these->d.id is distinct from named(d) then perform refuse('changed'); end if;
    if d.status = 'failed' then bad := bad || d.id; end if; meant := meant || d.id;
  end loop;
  if meant = '{}' then return; end if;
  if failed is distinct from exists (select from recording where todo_id = t and status = 'failed') or bad <> (case when failed then meant else '{}' end) or not exists (select from todo where id = t and stage in ('ready', 'failed')) or not failed and exists (select from item where todo_id = t and sent is null and stands is not null) then perform refuse('changed'); end if;
  update recording set wipe = true where id = any (meant);
  perform note('drop', 'person', t, null, jsonb_build_object('only', (select jsonb_object_agg(x, these->x) from unnest(meant) x)) || case when failed then jsonb_build_object('used', (select jsonb_object_agg(x, (select have from sound_of(x))) from unnest(bad) x)) else '{}' end, request);
  perform end_live(id, true) from recording where todo_id = t and status in ('discarded', 'sent');
end $$;

-- migrations/007-gone-for-good.sql
create function dropped_files() RETURNS TABLE(key text, at timestamp with time zone) LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select d.key, d.at from dropped d where not exists (select from file f where f.key = d.key) $$;

-- schema.sql
create function due(max_rows integer DEFAULT 50) RETURNS TABLE(what text, person_id uuid, id text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  (select distinct on (person_id) 'leave', person_id, id from todo where leaves_at <= clock_timestamp() limit max_rows) union all             -- begin_as(person) is all it takes
  (select 'work', person_id, id from recording where work_at <= clock_timestamp() order by work_at limit max_rows) union all
  (select 'quiet', person_id, id from recording where sound_by <= clock_timestamp() and status <> 'stopped' order by sound_by limit max_rows) $$;

-- What this wait gets of it: `call`: it is told, as the others are; `yours`: nobody has taken it, so it is given to this one; null: nothing.
-- First those that began to wait within the last hour, for to wake one that has lain long costs far more. After a minute without anybody the rest, and whoever comes meanwhile. After three minutes it goes to the one that began to wait last. After the fifth round only sessions that have never heard of it are called: it would wake all of them for ever.
-- migrations/035-board.sql
create function due_for(l listener, s sentence) RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select case when s.listener is not null or s.read_at is not null or s.todo_id is not null or s.at > clock_timestamp() - interval '8 s' or not exists (select from credential d where d.id = l.computer_id and d.board) then null
    when not exists (select from called c where c.sentence_id = s.id and c.session = session_of(l) and (c.round = s.round or s.round > 5))
      and (l.at > clock_timestamp() - interval '1 hour' or coalesce(s.from_at, s.at + interval '8 s') < clock_timestamp() - interval '1 minute' or s.from_at is null and not exists (select from around() a where a.at > clock_timestamp() - interval '1 hour')) then 'call'
    when s.from_at < clock_timestamp() - interval '3 minutes' and s.round <= 5 and l.id = (select a.id from around() a where a.id <> all (s.late) and not exists (select from called c join sentence x on x.id = c.sentence_id where c.listener_id = a.id and x.todo_id is null) order by a.at desc, a.id limit 1) then 'yours' end $$;

-- Once a minute: where to ring now, and for which letters: as far back as `list_sent` goes. Whoever is stopped between ringing and writing it down rings once more: twice does no harm, and never would. Each is taken for a minute, so that of two services only one rings: what decides that stands where the row is locked, for only that is looked at again when another one had it.
-- migrations/039-ring.sql
create function due_rings() RETURNS TABLE(credential text, closed bytea, letters text[]) LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  delete from ring r using credential c where c.id = r.credential_id and (c.revoked_at is not null or c.expires_at <= clock_timestamp() or c.hash is distinct from r.hash);
  with lie as (select s.computer_id as id, array_agg(m.id) as ids from ring r join session s on s.computer_id = r.credential_id join todo t on t.person_id = s.person_id and t.session = s.id join message m on m.todo_id = t.id and m.to_session = s.id
      where not r.slip and r.over_at is null and not shut(r.person_id) and m.by = 'person' and m.read_at is null and m.replaced_by is null and m.aside_at is null
        and coalesce(m.told_at, m.at) between clock_timestamp() - interval '30 days' and clock_timestamp() and (s.voice_until is null or s.voice_until < clock_timestamp()) group by 1),
    mine as (select r.credential_id, lie.ids from ring r join lie on lie.id = r.credential_id where not r.slip and r.over_at is null and r.next_at <= clock_timestamp() and not lie.ids <@ r.told order by r.next_at limit 40 for update of r skip locked)
  update ring r set next_at = clock_timestamp() + interval '1 minute' from mine where r.credential_id = mine.credential_id returning r.credential_id, r.sealed, mine.ids $$;

-- migrations/017-taken-up-again.sql
create function end_connection(who uuid, connection text) RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$      -- by the person, from now on: also one that lapsed while they looked at it
  update credential set revoked_at = coalesce(revoked_at, clock_timestamp()), lapsed = false where person_id = who and id = connection and kind = 'computer';
  delete from ticket where person_id = who and credential_id = connection and kind = 'access' $$;

-- migrations/026-a-key-for-an-agent.sql
create function end_key(agent text) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare i text;
begin
  perform hold_me(); select id into i from credential where person_id = me() and kind = 'computer' and given and name = agent and revoked_at is null for update;
  if not found then return false; end if;
  perform end_connection(me(), i); return true;
end $$;

-- The hints of a recording are over. thrown_away: the words are deleted here, and a session that has heard any of them is told once to forget them, from which second on: what was said before may stand in a letter.
-- schema.sql
create function end_live(r text, thrown_away boolean) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare t text := (select todo_id from recording where id = r and person_id = me()); since numeric;            -- as the owner of the table: the program itself can delete no message
begin
  select min((w->>'start')::numeric) into since from message m, jsonb_array_elements(m.body->'live') w where m.person_id = me() and m.by = 'service' and m.todo_id = t and m.body->>'recording' = r and m.read_at is not null;
  delete from message where person_id = me() and by = 'service' and todo_id = t and body->>'recording' = r and body ? 'live';
  if thrown_away and since is not null then
    insert into message (person_id, by, to_session, todo_id, title, body, announce_at, expires_at)
      select me(), 'service', session, id, title, jsonb_build_object('recording', r, 'forget', true, 'from', since), clock_timestamp(), clock_timestamp() + interval '30 days' from todo where id = t;
  end if;
end $$;

-- When what act `s` had written into a row was deleted. An act of a restore names the moment that it repeats (`restored`), or none: then it only took back what had not left yet. Null as well for words that were put right with others.
-- migrations/010-gone-stays-gone.sql
create function ended(a act, row_ text) RETURNS timestamp with time zone LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select case when a.body ? 'restored' then (a.body->'restored'->>row_)::timestamptz when a.kind = 'set' and a.body->'rows'->row_->>'kind' = 'note' then null else a.at end $$;

-- migrations/038-room-for-more.sql
create function erase_again(gone jsonb DEFAULT '{}'::jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- migrations/038-room-for-more.sql
create function erase_more(gone jsonb) RETURNS jsonb LANGUAGE sql SET search_path TO 'musagetes', 'pg_temp' as $$ select '{}'::jsonb $$;

-- And this of the one that takes its place, before anybody uses it: what the other one had written down is added, never taken away, and all of it is deleted again. All of it or nothing.
-- After it nothing leaves by itself, and no session hears a second time what it has heard. A letter that the other one does not know of (the way back to a newer copy) stays as it is, and so do all of them without `gone`.
-- migrations/010-gone-stays-gone.sql, there still erase_again
create function erase_rows(gone jsonb DEFAULT '{}'::jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- migrations/018-one-sentence-stays-gone.sql, there still erase_again
create function erase_sentences(gone jsonb DEFAULT '{}'::jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- As in step 022, and new: old_more, and erase_more above. Written down once more for the databases that did that step in another wording.
-- migrations/038-room-for-more.sql
create function erase_words(gone jsonb DEFAULT '{}'::jsonb) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare d todo; reports int := 0;
begin
  -- A whole report first: nothing of it is looked at any more. No session is told, it was told there; whoever asks gets the answer. A wish that only the copy has was taken back.
  insert into erased select 'todo', v from jsonb_array_elements_text(gone->'reports') v on conflict do nothing; update todo set drop_at = null where drop_at is not null;
  for d in select t.* from todo t join erased e on e.what = 'todo' and e.key = t.id loop perform away(d); reports := reports + 1; end loop;
  return erase_sentences(gone) || jsonb_build_object('reports', reports);
end $$;

-- As in step 034, and new: the computers that are switched off, for a backup from before that would let them hear and write again; and among the sentences those that any session was told of, for a backup from before that would call the sessions a second time for the same thing.
-- migrations/038-room-for-more.sql
create function erased_here() RETURNS jsonb LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select erased_words() || jsonb_build_object('auth', jsonb_build_object('asked', (select coalesce(jsonb_agg(subject), '[]') from person where auth_asked is not null), 'due', (select coalesce(jsonb_object_agg(subject, at), '{}') from auth_due)),
    'numbers', (select coalesce(jsonb_agg(id), '[]') from number where gone_at is not null),
    'sentences', (select coalesce(jsonb_agg(id), '[]') from sentence s where todo_id is not null or coalesce(out_at, read_at, given_at) is not null or exists (select from called c where c.sentence_id = s.id)),
    'off', (select coalesce(jsonb_agg(id), '[]') from credential where not board),
    'reports', (select coalesce(jsonb_agg(id), '[]') from (select key from erased where what = 'todo' union select id from todo where drop_at is not null) x (id))) || more_erased() $$;

-- All of that, what was deleted and is only waiting to be cleared away, and which letters were read or are out of date. This is asked of the database that goes. What is struck out on a page that is still being looked through is not deleted yet.
-- migrations/010-gone-stays-gone.sql, there still erased_here
create function erased_rows() RETURNS jsonb LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- they put it back since
-- migrations/018-one-sentence-stays-gone.sql, there still erased_here
create function erased_words() RETURNS jsonb LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  with w as (select * from wordings()), x as (select todo_id, id, seq, at, gone, spans from struck
    union all select s.todo_id, s.id, s.seq, clock_timestamp(), null, null from stale() s join todo t on t.id = s.todo_id where s.id <> 'tap' and t.stage in ('open', 'done')                 -- not a minute old: the program has not looked at it
      and not exists (select from struck k where k.todo_id = s.todo_id and k.id = s.id and k.seq = s.seq and k.at >= (select max(a.at) from act a where a.person_id = s.person_id and a.todo_id = s.todo_id)))
  select erased_rows() || jsonb_build_object('lapsed', (select coalesce(jsonb_agg(id), '[]') from credential where lapsed),
    'struck', (select coalesce(jsonb_agg(jsonb_build_array(todo_id, id, seq, at, gone, spans)), '[]') from (select distinct on (todo_id, id, seq) * from x order by todo_id, id, seq, at desc) y
      where not exists (select from w where w.todo_id = y.todo_id and w.id = y.id and w.seq = y.seq and w.stays))) $$;

-- Into the file goes only what somebody has listened to. A piece that came while the sound was put away stays by itself: its seconds are known only as long as it does.
-- migrations/007-gone-for-good.sql
create function file_sound(r text, my_run uuid, k text, upto integer) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare d recording;
begin
  select * into d from recording where id = r and run = my_run for no key update;
  if not found then perform refuse('not yours any more'); end if;
  if upto <= d.filed or not int4range(0, upto) <@ (select have from sound_of(r)) then perform refuse('a piece is missing', 'MU400'); end if;
  if not int4range(d.filed, upto) <@ d.used then perform refuse('nobody has listened to it yet', 'MU400'); end if;
  update file set drop_at = null where key = k and drop_at > clock_timestamp(); if not found then perform refuse('no such file', 'MU404'); end if;
  update recording set file = k, filed = upto where id = r;
  update file set drop_at = clock_timestamp() where key = d.file;
  delete from piece where recording_id = r and n < upto;
  if d.status not in ('recording', 'stopped') and not (to_file(r) and d.used @> upto) then update recording set run = null, work_at = null where id = r; end if;      -- what came late has its own clock, sound_by
end $$;

-- the title of a text; empty: there is no text
-- schema.sql
create function first_line(words text) RETURNS text LANGUAGE sql IMMUTABLE SET search_path TO '' as $$ select left(split_part(btrim(coalesce(words, ''), E' \t\r\n'), E'\n', 1), 80) $$;

-- The number of me(), if this step is the first of its kind, else nothing. Who was here before anybody counted has done the first five at some time, nobody knows when: they are not told as new.
-- migrations/027-first-steps.sql
create function first_time(step text) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare n uuid;
begin
  insert into counted (person_id, steps) select id, case when created_at > clock_timestamp() - interval '10 min' then '{}' else '{signed up,connected an agent,received something,answered it,spoke over a report}'::text[] end from person where id = me() on conflict do nothing;
  update counted set steps = steps || step where person_id = me() and step <> all (steps) returning number into n;
  return n;
end $$;

-- What is thrown away is named: a call whose answer was lost comes again, and by then something else may have been said over the same report. drop_said, which takes whatever there is, stays for a page from before.
-- The person's log says which ones it were (only), so that what is folded again is the same.
-- migrations/030-thrown-away-by-name.sql
create function fold(a act) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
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
    update recording set status = 'failed', sound_by = null, error = a.body->>'error' where id = a.recording_id;             -- body.used: what was there and has been tried. Nobody has understood it, so it is not used
    perform settle(a.todo_id, a);
  when 'retry' then
    update recording set status = 'stopped', error = null where todo_id = a.todo_id and a.body->'recordings' ? id;
    perform settle(a.todo_id, a);
  when 'drop' then                                                            -- what could not be read, or else everything said
    if a.body ? 'only' then                                                   -- by name (drop_these): `used` for those that could not be read. No row stood for the others, or it would have been refused
      update recording set used = (a.body->'used'->>id)::int4multirange, status = case when unsent then 'heard' when not isempty(covered) then 'sent' else 'discarded' end where todo_id = a.todo_id and a.body->'only' ? id and a.body->'used' ? id;
      update recording r set unsent = false, status = case when exists (select from item where recording_id = r.id and sent is not null) then 'sent' else 'discarded' end where todo_id = a.todo_id and a.body->'only' ? id and not coalesce(a.body->'used' ? id, false) and status = 'heard';
      update item set stands = null, seq = a.seq where todo_id = a.todo_id and sent is null and not a.body ? 'used' and (recording_id is null or a.body->'only' ? recording_id);
    elsif exists (select from recording where todo_id = a.todo_id and status = 'failed') then
      update recording set used = coalesce((a.body->'used'->>id)::int4multirange, used), status = case when unsent then 'heard' when not isempty(covered) then 'sent' else 'discarded' end where todo_id = a.todo_id and status = 'failed';      -- what was read before stays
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
    update todo set stage = case when open_left or nullif(a.body->'letter', 'null') is null then 'open' else 'done' end,          -- without a letter: nobody was told anything
      leaves_at = null, letter_id = a.body->>'letter' where id = a.todo_id;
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

-- Which account it is does not hang on that row alone: it is the one that was made for this and carries this name. Anything else is refused.
-- migrations/023-who-reviews.sql
create function for_reviewers(who uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ select exists (select from person where id = who and issuer = 'review' and subject = 'demo') $$;

-- migrations/018-one-sentence-stays-gone.sql
create function forget_stale(t text, r text, struck_ jsonb) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  insert into struck (todo_id, id, seq) select s.todo_id, s.id, s.seq from stale(me()) s where s.todo_id = t and s.id <> 'tap' and (s.recording_id is null or s.recording_id = r)
    on conflict (todo_id, id, seq) do update set gone = null, spans = null, at = excluded.at where struck.at < (select max(a.at) from act a where a.person_id = me() and a.todo_id = t);
  perform forget_words(t, r, struck_);
end $$;

-- A wording is in the act that wrote it, in the correction beside it, in the note of what was there before a later act, and in the row. So the log is gone through from the beginning, and it is known at every step who wrote what stands and what stands in the correction.
-- struck: of a row that lost whole sentences, the seconds that stay. An act whose `was` held such words cannot be taken back any more.
-- migrations/009-what-stays-in-the-log.sql, there still forget_stale
create function forget_words(t text, r text, struck jsonb) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- Free again, for whoever wants it.
-- migrations/035-board.sql
create function free_sentences() RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  update sentence x set late = case when x.read_at is null and x.listener is not null then x.late || x.listener else x.late end, listener = null, given_at = null, out_at = coalesce(x.out_at, x.read_at), read_at = null, round = x.round + 1, from_at = null where x.person_id = me() and is_free(x) $$;

-- After an act: all that still waits for the session moves to the same moment. The last act keeps the seconds in which it can be taken back, also when the five minutes are over.
-- When nothing is left to tell, because all of it was taken back, the next act begins anew. more: the act moves the moment. sure: its letter is about to be made.
-- migrations/002-one-minute.sql
create function gather(s text, more boolean DEFAULT true, sure boolean DEFAULT false) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare now_ timestamptz := clock_timestamp(); since timestamptz; upto timestamptz; alive boolean;
begin
  alive := sure or exists (select from message m where m.person_id = me() and m.to_session = s and m.by = 'person' and m.told_at > now_ and m.read_at is null and m.replaced_by is null and m.aside_at is null
      and (m.body ? 'replaces' or exists (select from item i where i.letter_id = m.id and i.stands is not null)))
    or exists (select from todo t join item i on i.todo_id = t.id where t.person_id = me() and t.session = s and t.leaves_at > now_ and i.stands is distinct from i.sent
      and (i.stands is not null or not exists (select from message m where m.id = i.letter_id and m.told_at > now_ and m.read_at is null and m.handed_at is null and not m.body ? 'replaces')));
  if not alive then update session set batch_since = null, batch_at = null where person_id = me() and id = s and batch_at > now_; end if;
  if not more then return; end if;
  select case when batch_at > now_ then least(batch_since, now_) else now_ end into since from session where person_id = me() and id = s;
  upto := greatest(least(now_ + interval '1 min', since + interval '5 min'), now_ + interval '8 s');
  if alive then update session set batch_since = since, batch_at = upto where person_id = me() and id = s; end if;
  update todo set leaves_at = upto where person_id = me() and session = s and leaves_at > now_;
  update message set told_at = upto, announce_at = upto, warn_at = upto + interval '1 day' where person_id = me() and to_session = s and by = 'person' and told_at > now_ and read_at is null and replaced_by is null and aside_at is null;
end $$;

-- migrations/017-taken-up-again.sql
create function generation(c credential) RETURNS text LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$ select concat_ws('/', extract(epoch from c.signed_in_at), coalesce(extract(epoch from c.revoked_at)::text, '-'), c.lapsed) $$;

-- A new key for the agent of this name: in the place of the one it was given before, with all that is its own, or for a new connection. Never in the place of what a browser signed in. days: null for no last day.
-- migrations/026-a-key-for-an-agent.sql
create function give_key(agent text, secret_hash bytea, days integer) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare i text;
begin
  perform hold_me();
  if agent = '' or days not between 1 and 3650 then perform refuse('no such key', 'MU400'); end if;
  select id into i from credential where person_id = me() and kind = 'computer' and given and name = agent and revoked_at is null for update;
  if found then update credential set hash = secret_hash where id = i;
  elsif exists (select from credential where person_id = me() and kind = 'computer' and name = agent and revoked_at is null) then perform refuse('signed in with a browser');
  else insert into credential (person_id, kind, hash, name) values (me(), 'computer', secret_hash, agent) returning id into i; end if;
  update credential set given = true, expires_at = clock_timestamp() + make_interval(days => days) where id = i; return i;
end $$;

-- The two keys of a connection. Whoever has them has its rights until it is revoked.
-- migrations/005-connections.sql
create function give_keys(who uuid, connection text, client text, access bytea, refresh bytea) RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  delete from ticket where expires_at < clock_timestamp() - interval '1 day';
  insert into ticket (hash, person_id, credential_id, kind, asked, expires_at) values (sha256(access), who, connection, 'access', '{}', clock_timestamp() + interval '1 h'),
    (sha256(refresh), who, connection, 'refresh', jsonb_build_object('client', client), clock_timestamp() + interval '90 days') $$;

-- It belongs to one session from now on, which has still to hear of it.
-- migrations/035-board.sql
create function give_to(s text, l listener) RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  update sentence set listener = l.id, given_at = clock_timestamp(), read_at = null, round = round + 1, from_at = null where id = s $$;

-- What the person can do with mail that nobody takes: hand the whole place of that session to another one, on any computer, or put one message aside.
-- The list on the phone may be old: a session that has been succeeded itself stands for the one that has its place, except to give that place back.
-- schema.sql
create function hand_over(old text, new text) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare n text;
begin
  perform hold_me(); n := whom(new);
  if exists (select from session where person_id = me() and id = old and heir is not null) then perform refuse('changed'); end if;
  perform succeed(old, case when n = old then new else coalesce(n, new) end, 'person');
end $$;

-- Whoever asked for it has signed out since, or was signed out.
-- migrations/033-say.sql
create function has_left(who text) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select not exists (select from credential where id = who and person_id = me() and revoked_at is null and (expires_at is null or expires_at > clock_timestamp())) $$;

-- What a wait has: the letter it brought, as long as that is to be heard again. What another session has taken before it arrived here, it need not hear; but what did arrive is there again for ten minutes, also when it was answered meanwhile: else the program of the agent gets an error and waits no more. On a computer that was switched off what had not arrived stays away. over: it is there only for that, and brings nobody to do it again.
-- migrations/035-board.sql
create function has_now(i text) RETURNS TABLE(letter text, sentence text, post text, had boolean, over boolean) LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select c.id, s.id, null, c.read_at is not null, s.todo_id is not null or h.id is not null and session_of(h) <> session_of(l) from listener l join called c on c.listener_id = l.id join sentence s on s.id = c.sentence_id left join listener h on h.id = s.listener
    where l.id = i and l.person_id = me() and (c.read_at is not null or exists (select from credential d where d.id = l.computer_id and d.board)) and c.round = (select max(o.round) from called o where o.listener_id = i and o.sentence_id = s.id) and (s.todo_id is null and (h.id is null or session_of(h) = session_of(l)) or c.read_at is not null and l.done_at > clock_timestamp() - interval '10 minutes')
  union all select p.id, null, p.id, p.read_at is not null, false from post p join listener l on l.id = p.listener_id where l.id = i and l.person_id = me() and (p.read_at is not null or exists (select from credential d where d.id = l.computer_id and d.board)) and (p.read_at is null or l.done_at is null or l.done_at > clock_timestamp() - interval '10 minutes')
  limit 1 $$;

-- What it has to hear: a sentence of the person or the line of another session, and the id of that letter. No row: nothing. itself: the agent has come for it, and not only a program that waits beside it. The rest as in hear_sentence (033).
-- migrations/035-board.sql
create function hear_anything(keyed timestamp with time zone, i text, itself boolean) RETURNS TABLE(letter text, sentence text, post text, had boolean) LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- What it has to hear, or null. The oldest sentence goes to the session that began to wait last, for that one was at work a moment ago. itself: the agent has come for it, and not only a program that waits beside it.
-- Of those programs six for each connection: Codex has twenty places on a computer for everything that is waited for, and its accounts share them. The oldest ends, and a question still finds a place.
-- Who changes a row holds the person first, but for the sign of life, after which nothing else is held.
-- migrations/033-say.sql
create function hear_sentence(keyed timestamp with time zone, i text, itself boolean) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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
-- migrations/035-board.sql
create function heard_anything(i text, letter text) RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select from person where id = me() for no key update;
  update called c set read_at = coalesce(c.read_at, clock_timestamp()) where c.id = letter and c.person_id = me() and c.listener_id = i;
  update post p set read_at = coalesce(p.read_at, clock_timestamp()) where p.id = letter and p.person_id = me() and p.listener_id = i;
  update sentence s set read_at = coalesce(s.read_at, clock_timestamp()) where s.person_id = me() and s.listener = i and s.id = (select c.sentence_id from called c where c.id = letter);
  update listener set done_at = coalesce(done_at, clock_timestamp()) where id = i and person_id = me() and computer_id = my_device() $$;

-- It has reached the agent.
-- migrations/033-say.sql
create function heard_sentence(i text, s text) RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select from person where id = me() for no key update;
  update sentence set read_at = coalesce(read_at, clock_timestamp()) where id = s and listener = i and person_id = me() and exists (select from listener l where l.id = i and l.computer_id = my_device());
  update listener set done_at = coalesce(done_at, clock_timestamp()) where id = i and person_id = me() and computer_id = my_device() $$;

-- Whoever this belongs to now, or null. For whoever asks with this letter that is null also when it is theirs.
-- migrations/035-board.sql
create function held_by(s text, session_ text) RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select session_of(h) from sentence x join listener h on h.id = x.listener where x.id = s and x.person_id = me() and x.todo_id is null and not is_free(x) and session_of(h) is distinct from session_ and (session_ is not null or h.computer_id <> my_device()) $$;

-- migrations/002-one-minute.sql
create function hold_me() RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare d todo; now_ timestamptz := clock_timestamp(); s text;
begin
  perform from person where id = me() for no key update;
  if not found then perform refuse('nobody', 'MU404'); end if;
  for s in select id from session where person_id = me() and batch_since > now_ + interval '5 s' loop                    -- the clock was set back: nobody knows how long these have waited, so they go now
    update todo set leaves_at = now_ where person_id = me() and session = s and leaves_at > now_;
    update message set told_at = now_, announce_at = now_, warn_at = now_ + interval '1 day' where person_id = me() and to_session = s and by = 'person' and told_at > now_ and read_at is null and replaced_by is null and aside_at is null;
    update session set batch_since = null, batch_at = null where person_id = me() and id = s;
  end loop;
  for d in select * from todo where person_id = me() and leaves_at <= clock_timestamp() order by leaves_at, id loop
    begin perform leave(d.id, d.leaves_at);
    exception when data_exception or integrity_constraint_violation then      -- a mistake in one to-do must not shut the person out of all others: this one waits, the person is told, every hour
      update todo set leaves_at = clock_timestamp() + interval '1 h', notify_at = clock_timestamp(), notify_text = 'stuck', notify_tries = 0 where id = d.id;
      raise warning 'letter of to-do % did not leave: % %', d.id, sqlstate, sqlerrm;
    end;
  end loop;
end $$;

-- Who closes it and who is just getting a key there go one after the other, or a key that is made at that moment would outlive the closing. Everybody takes the locks in this order: the person, this row, then the keys.
-- migrations/023-who-reviews.sql
create function hold_review(who uuid) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
begin if exists (select from person where id = who and issuer = 'review') then perform from review where person_id = who for share; end if; end $$;

-- Whoever runs the service sees how many people came in and how much lies in storage: three numbers, and nothing about anybody.
-- fresh: in the last hour. Who has left again is in neither
-- migrations/015-how-many.sql
create function how_many() RETURNS TABLE(people bigint, fresh bigint, stored bigint) LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ select (select count(*) from person), (select count(*) from person where created_at > clock_timestamp() - interval '1 hour'), (select coalesce(sum(bytes), 0)::bigint from file) $$;

-- It could not be made silent. After the third time all of its sound goes, and the words stay: true. A worker that only died does not count.
-- migrations/007-gone-for-good.sql
create function hush_failed(r text, my_run uuid) RETURNS boolean LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare n int;
begin
  update recording set hush_tries = hush_tries + 1, run = null, work_at = clock_timestamp() + case hush_tries when 0 then interval '1 min' else '10 min' end where id = r and run = my_run and hush is not null returning hush_tries into n;
  if n >= 3 then perform throw_sound(r); return true; end if; return false;
end $$;

-- The new sound takes the place of the old one, which goes at the next sweep.
-- migrations/007-gone-for-good.sql
create function hushed(r text, my_run uuid, k text, upto integer) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare d recording;
begin
  select * into d from recording where id = r and run = my_run and hush is not null for no key update;
  if not found then perform refuse('not yours any more'); end if;
  update file set drop_at = null where key = k and drop_at > clock_timestamp(); if not found then perform refuse('no such file', 'MU404'); end if;
  update recording set file = k, filed = upto, hush = null, hush_tries = 0, tries = 0, run = null, work_at = null where id = r;
  update file set drop_at = clock_timestamp() where key = d.file; delete from piece where recording_id = r;
end $$;

-- Nobody works on it any more, though it was somebody's: that connection has ended; it went to one session by name, which did not come for it within five minutes; or whoever took it has not written for half an hour and does not wait any more either. Of one that got it in the way of step 033 that cannot be told: it keeps it.
-- migrations/035-board.sql
create function is_free(s sentence) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select s.todo_id is null and (s.listener is not null or s.read_at is not null) and not exists (select from listener h where h.id = s.listener and not has_left(h.computer_id) and case when s.read_at is null then s.given_at > clock_timestamp() - interval '5 minutes' else
    s.given_at > clock_timestamp() - interval '30 minutes' or not exists (select from called c where c.sentence_id = s.id) or exists (select from post p where p.sentence_id = s.id and p.session = session_of(h) and p.at > clock_timestamp() - interval '30 minutes')
    or exists (select from listener n where n.person_id = h.person_id and session_of(n) = session_of(h) and n.seen_at > clock_timestamp() - interval '10 minutes') end) $$;

-- migrations/018-one-sentence-stays-gone.sql
create function judged(t text, rows jsonb) RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  insert into struck select t, r->>'id', (r->>'seq')::bigint, clock_timestamp(), (r->>'gone')::int4multirange, nullif(r->'spans', 'null') from jsonb_array_elements(rows) r
    where exists (select from stale(me()) s where s.todo_id = t and s.id = r->>'id' and s.seq = (r->>'seq')::bigint) on conflict (todo_id, id, seq) do update set at = excluded.at, gone = excluded.gone, spans = excluded.spans $$;

-- keep: every few seconds and at every finished sentence. False: somebody else took over, stop at once.
-- schema.sql
create function keep(r text, my_run uuid, more jsonb DEFAULT '[]'::jsonb, now_saying text DEFAULT ''::text) RETURNS boolean LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  update recording set heard = case when more = '[]' then heard else (select jsonb_agg(w order by (w->>'start')::real) from jsonb_array_elements(heard || more) w) end, tail = now_saying, work_at = clock_timestamp() + interval '15 s',
    tries = case when more <> '[]' and status = 'recording' then 0 else tries end where id = r and run = my_run and work_at is not null and (more = '[]' or status in ('recording', 'stopped'));      -- finished: only the file is left, no word is added
  return found;
end $$;

-- The number is kept when nobody else hangs on it, and then it stays, but for one that is not there any more. True: it stands.
-- migrations/034-account.sql
create function keep_auth_user(u uuid) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare alone boolean;
begin
  execute 'select from auth.users where id = $1 for update' using u;          -- whoever joins it or goes from it comes before or after
  execute 'select count(*) = 1 and bool_and(i.provider = ''google'' and i.provider_id = p.subject) from auth.identities i, musagetes.person p where i.user_id = $1 and p.id = $2 and p.issuer = ''https://accounts.google.com''' into alone using u, me();
  if alone then execute 'update musagetes.person p set auth_user = $1 where p.id = $2 and (p.auth_user is null or not exists (select from auth.users x where x.id = p.auth_user))' using u, me(); end if;
  return alone and exists (select from person where id = me() and auth_user = u);
exception when unique_violation then return false; end $$;

-- migrations/022-a-whole-report.sql
create function keep_report(t text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ begin
  perform hold_me(); update todo set drop_at = null where id = t and person_id = me() and drop_at > clock_timestamp();
  if not found and not exists (select from todo where id = t and person_id = me() and drop_at is null) then perform refuse('it is gone'); end if;
end $$;

-- migrations/014-speech-apart.sql
create function keep_sum() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ begin
  delete from used_before where day < current_date;
  insert into used_before values (old.day, old.sound, old.paid) on conflict (day) do update set sound = used_before.sound + excluded.sound, paid = used_before.paid + excluded.paid; return null; end $$;

-- migrations/017-taken-up-again.sql
create function lapse(who uuid, connection text) RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  update credential set revoked_at = clock_timestamp(), lapsed = true where person_id = who and id = connection and kind = 'computer' and revoked_at is null;
  delete from ticket where person_id = who and credential_id = connection and kind = 'access' $$;

-- It can be deleted for good like a report, with its pictures and its sound, from the same place on the account page.
-- migrations/029-feedback.sql
create function largest() RETURNS TABLE(id text, title text, bytes bigint) LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select t.id, t.title, b.n from todo t, lateral (select sum(f.bytes)::bigint as n from file f where f.key = t.file or f.key in (select unnest(array[r.file, r.film]) from recording r where r.todo_id = t.id)) b
    where t.person_id = me() and t.kind <> 'questions' and t.drop_at is null and b.n > 0 order by b.n desc, t.id limit 3 $$;

-- migrations/029-feedback.sql
create function leave(t text, at timestamp with time zone DEFAULT clock_timestamp(), cause bigint DEFAULT NULL::bigint, looked jsonb DEFAULT NULL::jsonb) RETURNS text LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare d todo; unseen text[]; told timestamptz; new_id text := replace(gen_random_uuid()::text, '-', ''); old text[]; before text[]; warned jsonb; lost bigint; ids text[]; changed text[]; gone jsonb; rows jsonb; body jsonb; l message;
begin
  select * into d from todo where id = t;
  if not exists (select from item where todo_id = t and stands is distinct from sent) then return null; end if;
  -- Letters that nobody was told about and nobody has read: for the agent they never were. What a row was before is what the letter before them said.
  -- >=: what is let go at the moment such a letter is due comes before it was told. aside: all of it was taken back while it waited.
  unseen := array(select id from message where person_id = me() and todo_id = t and by = 'person' and (told_at >= leave.at or aside_at <= told_at) and handed_at is null and read_at is null);
  with x as (select i.id, i.n, i.stands, i.letter_id, case when not coalesce(i.letter_id = any (unseen), false) then i.sent else
                    (select r - 'id' from message w, jsonb_array_elements_text(w.body->'replaces') e, message o, jsonb_array_elements(o.body->'rows') r where w.id = i.letter_id and o.id = e and r->>'id' = i.id order by o.act desc limit 1) end as was
               from item i where i.todo_id = t and i.sent is not null and i.stands is distinct from i.sent)
  select array_agg(distinct letter_id), array_agg(id order by n) filter (where stands is not null and was is not null and stands <> was),
         -- was: what the agent was given of it last, not what stood in a letter that nobody has read
         jsonb_agg(jsonb_build_object('id', id, 'was', coalesce((select r - 'id' from message w, jsonb_array_elements(w.body->'rows') r where w.person_id = me() and w.todo_id = t and w.by = 'person' and coalesce(w.read_at, w.handed_at) is not null and r->>'id' = x.id order by w.act desc limit 1), was)) order by n) filter (where stands is null and was is not null)
    into old, changed, gone from x;
  -- a remark added to a review that has left belongs to that letter. Only what was said and sent anew (send, with a cause) is a letter beside it
  if cause is null and d.kind <> 'questions' and exists (select from item where todo_id = t and sent is null and stands is not null) and d.letter_id is not null and d.letter_id <> all (coalesce(old, '{}')) then old := old || d.letter_id; end if;
  -- a letter that nobody has read, and that takes back what is said anew here, is replaced as well: read after this one it would take the new words back
  old := coalesce(old, '{}') || array(select m.id from message m where m.person_id = me() and m.todo_id = t and m.by = 'person' and m.read_at is null and m.replaced_by is null and m.aside_at is null and m.id <> all (coalesce(old, '{}'))
    and exists (select from jsonb_array_elements(m.body->'withdrawn') w join item i on i.todo_id = t and i.id = w->>'id' where i.stands is not null and i.sent is null));
  -- a letter that replaces another says all that still stands from it, so the old one can be thrown away unread
  select array_agg(id order by n), jsonb_agg(stands || jsonb_build_object('id', id) order by n) into ids, rows
    from item where todo_id = t and stands is not null and (sent is null or letter_id = any (old));
  -- and one that nobody has read hands on what it took back, changed and replaced itself: the agent still believes what it read before that
  before := old;
  for l in select * from message where id = any (old) and read_at is null order by act desc loop
    before := array(select jsonb_array_elements_text(l.body->'replaces') except select unnest(before)) || before;
    changed := array(select id from item where todo_id = t and id = any (ids) and (id = any (changed) or exists (select from jsonb_array_elements(l.body->'withdrawn') w where w->>'id' = id and w->'was' is distinct from stands) or l.body->'changed' ? id and (l.id <> all (unseen) or stands is not distinct from sent)) order by n);
    gone := coalesce(gone, '[]') || coalesce((select jsonb_agg(w) from jsonb_array_elements(l.body->'withdrawn') w where not exists (select from item where todo_id = t and id = w->>'id' and stands is not null)
      and not coalesce(gone, '[]') @> jsonb_build_array(jsonb_build_object('id', w->'id'))), '[]');
  end loop;
  before := array(select u from unnest(before) with ordinality b (u, n) where u <> all (unseen) order by n);
  if rows is null and coalesce(gone, '[]') = '[]' then                                       -- all of it was taken back before anybody was told: silence is not a letter
    update message set aside_at = leave.at, announce_at = null, warn_at = null where id = any (old);
    select id into new_id from message where todo_id = t and by = 'person' and aside_at is null and replaced_by is null order by act desc limit 1;               -- none: the to-do waits again
    perform note('left', 'service', t, null, jsonb_build_object('letter', new_id, 'rows', '[]'::jsonb, 'withdrawn', (select jsonb_agg(id) from item where todo_id = t and sent is not null and stands is null)));
    return null;
  end if;
  -- the same for what the person had not seen, and for sound that was missing
  select jsonb_agg(x order by m.act), (select sum((o.body->>'sound_missing')::int) from message o where o.id = any (old) and o.read_at is null) into warned, lost
    from message m, jsonb_array_elements(case jsonb_typeof(m.body->'attention') when 'array' then m.body->'attention' when 'object' then jsonb_build_array(m.body->'attention') else '[]' end) x where m.id = any (old);
  body := present(jsonb_build_object('rows', coalesce(rows, '[]'), 'changed', nullif(to_jsonb(changed), '[]'), 'withdrawn', nullif(gone, '[]'), 'replaces', nullif(to_jsonb(before), '[]'),
    'no_comment', case when not exists (select from jsonb_array_elements(rows) r where r->>'kind' is distinct from 'none') and rows is not null then true end,
    'still_open', (select jsonb_agg(said->>'text' order by n) from item where todo_id = t and source = 'question' and stands is null),
    'as_spoken', (select jsonb_agg(id order by n) from item where todo_id = t and id = any (ids) and source = 'spoken' and coalesce(stands->>'summary', '') = ''),       -- nobody has read these: words from speech recognition, no label, no approval. A row that the person or a model has put into words says so itself
    'sound_missing', nullif(coalesce(lost, 0) + (select coalesce(sum(upper(x) - lower(x)), 0) from recording r, unnest(int4multirange(int4range(0, greatest(r.expected, upper(r.used), 0))) - r.used) x where r.todo_id = t and r.status in ('heard', 'silent')), 0),
    'attention', nullif(coalesce(warned, '[]') || (select coalesce(jsonb_agg(x), '[]') from (values (looked), ((select said->'attention' from item where todo_id = t and id = 'tap' and sent is null and stands is not null))) l (x) where x is not null), '[]')));
  -- What the clock let go has waited. What the person sent, or what makes room for new words, waits with the rest of its session.
  told := case when cause is null and leave.at = d.leaves_at then leave.at else greatest(leave.at, (select batch_at from session where person_id = me() and id = d.session)) end;
  insert into message (id, person_id, by, act, to_session, todo_id, title, body, at, told_at, announce_at, warn_at)
    values (new_id, me(), 'person', coalesce(cause, d.page), d.session, t, d.title, body, leave.at, told, told, told + interval '1 day');
  perform end_live(id, false) from recording where todo_id = t and status = 'heard';                                                           -- the letter holds it all
  update message set replaced_by = new_id, announce_at = null, warn_at = null where id = any (old);
  perform note('left', 'service', t, null, jsonb_build_object('letter', new_id, 'rows', to_jsonb(coalesce(ids, '{}')), 'withdrawn', coalesce((select jsonb_agg(id) from item where todo_id = t and sent is not null and stands is null), '[]')));      -- all that is gone, also what nobody was told of
  return new_id;
end $$;

-- let_go: this worker's time is nearly up, more sound came, or a try broke off (why).
-- back_to: the speech service ended with an error, so nothing it said from that second on is believed; the next one listens again from there. A try that ended in an error never counts as complete.
-- After a failure the next one waits 5 s, then 20, then 60, also while the person talks: a speech service that is down is not called thirty times a minute. The third failure after the stop ends it at once.
-- schema.sql
create function let_go(r text, my_run uuid, why text DEFAULT NULL::text, back_to real DEFAULT NULL::real) RETURNS boolean LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  update recording set run = null, tries = tries + (why is not null)::int, error = coalesce(why, error), tail = '',
    heard = case when back_to is null or status not in ('recording', 'stopped') then heard else coalesce((select jsonb_agg(w order by (w->>'start')::real) from jsonb_array_elements(heard) w where (w->>'end')::real <= back_to), '[]') end,
    work_at = clock_timestamp() + case when why is null or status = 'stopped' and tries >= 2 then interval '0' else (array[interval '5 s', '20 s', '60 s'])[least(tries, 2) + 1] end where id = r and run = my_run and work_at is not null;
  return found;
end $$;

-- Whose letter this is: the sentence it is about, the session that got it and the wait it came to. letter can also be the id of the sentence itself, as in step 033: then the session is not known.
-- migrations/035-board.sql
create function letter_of(letter text) RETURNS TABLE(sentence text, session text, listener text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select c.sentence_id, c.session, c.listener_id from called c join listener l on l.id = c.listener_id where c.id = letter and c.person_id = me() and l.computer_id = my_device()
  union all select p.sentence_id, p.to_session, p.listener_id from post p join listener l on l.id = p.listener_id where p.id = letter and p.person_id = me() and l.computer_id = my_device()
  union all select s.id, null, null from sentence s where s.id = letter and s.person_id = me() $$;

-- Who is there and has nothing yet. They ask every 20 seconds. With keys from before they signed in anew, nobody is.
-- migrations/033-say.sql
create function listening() RETURNS SETOF listener LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select l from listener l where l.person_id = me() and l.done_at is null and l.seen_at > clock_timestamp() - interval '1 minute' and not exists (select from sentence s where s.listener = l.id and s.todo_id is null) and exists (select from credential d where d.id = l.computer_id and d.signed_in_at = l.signed_in_at and not has_left(d.id)) $$;

-- The questions and reports whose newest answer could be fetched for an hour and was not. After a day it is left out: that agent is not coming back, and it has been told. The account for reviewers has no agent that stays.
-- migrations/036-numbers-of-the-hour.sql
create function lying() RETURNS bigint LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select count(*) from message m join person p on p.id = m.person_id where m.by = 'person' and m.todo_id is not null and m.read_at is null and m.replaced_by is null and m.aside_at is null and p.issuer is distinct from 'review'
    and coalesce(m.told_at, m.at) between now() - interval '1 day' and now() - interval '1 hour'
    and not exists (select from message n where n.todo_id = m.todo_id and n.by = 'person' and n.act > m.act and n.replaced_by is null and n.aside_at is null) $$;

-- migrations/035-board.sql
create function may_share() RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  if not (select board from credential where id = my_device()) then perform refuse('The person has switched this off for this computer: its sessions hear nothing of the others and write nothing to them.', 'MU403'); end if;
end $$;

-- whom this transaction works for; without it no row is visible
-- schema.sql
create function me() RETURNS uuid LANGUAGE sql STABLE SET search_path TO '' as $$ select nullif(current_setting('musagetes.person', true), '')::uuid $$;

-- the update is not seen here yet, hence the second condition
-- migrations/005-connections.sql
create function measured(sizes jsonb DEFAULT '{}'::jsonb) RETURNS SETOF text LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  update file set bytes = (sizes ->> key)::bigint where bytes is null and sizes ? key;
  select key from file where bytes is null and not sizes ? key order by key limit 500 $$;

-- migrations/038-room-for-more.sql
create function more_erased() RETURNS jsonb LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$ select '{}'::jsonb $$;

-- schema.sql
create function my_device() RETURNS text LANGUAGE sql STABLE SET search_path TO '' as $$ select nullif(current_setting('musagetes.credential', true), '') $$;

-- self is what the agent's client calls itself (claude:… or codex:…). The computer comes from its token, so a session of another computer cannot even be named.
-- schema.sql
create function my_session(self text, acts boolean DEFAULT false) RETURNS text LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- An agent names a number and gets its id. The same name in the same project is the same number, whoever asks. One that nothing came for yet takes no place among the eight; twenty of those are kept, and the oldest makes room.
-- migrations/032-numbers.sql
create function name_number(keyed timestamp with time zone, called text, of text DEFAULT NULL::text) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare i text;
begin
  perform from person where id = me() for no key update; perform still_connected(keyed);
  update number set first_at = case when value is null then clock_timestamp() else first_at end where person_id = me() and name = called and project is not distinct from of and gone_at is null returning id into i;
  if found then return i; end if;
  if numbers_full() then perform refuse('There are 8 numbers already, and that is the most. The person can take one away by tapping it.', 'MU400'); end if;
  delete from number where id in (select id from number where person_id = me() and value is null order by first_at desc, id offset 19);
  insert into number (person_id, name, project) values (me(), called, of) returning id into i; return i;
end $$;

-- What a recording is at this moment: the last time it was heard, failed or had something of it thrown away (seq), and the pieces that are there (have).
-- migrations/030-thrown-away-by-name.sql
create function named(d recording) RETURNS jsonb LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select jsonb_build_object('have', (select have from sound_of(d.id))::text, 'seq', coalesce((select max(seq) from act a where a.person_id = d.person_id and (a.recording_id = d.id and a.kind in ('heard', 'failed') or a.todo_id = d.todo_id and a.kind = 'drop' and coalesce(a.body->'only' ? d.id, true))), 0)) $$;

-- migrations/026-a-key-for-an-agent.sql
create function new_keys() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  new.signed_in_at := clock_timestamp(); new.given := false; new.expires_at := null; insert into erased values ('keys', new.id, new.signed_in_at) on conflict (what, key) do update set at = excluded.at; return new;
end $$;

-- Is there anything this session shall be woken for now? A letter or a live hint always. A word only when agents have not woken it a moment ago.
-- schema.sql
create function news(x session) RETURNS boolean LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select exists (select from message l where l.person_id = x.person_id and l.to_session = x.id and l.read_at is null and l.replaced_by is null and l.aside_at is null and l.announce_at <= clock_timestamp()
    and (l.by = 'person' or l.expires_at > clock_timestamp() and (l.by = 'service' or x.chatter_at is null or x.chatter_at <= clock_timestamp()))) $$;

-- migrations/010-gone-stays-gone.sql
create function next_over(t text, s bigint) RETURNS act LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select e.* from act e where e.todo_id = t and e.seq > s and (e.kind = 'set' and e.body->'rows' ? 'tap' or e.kind = 'back' and e.body->'ids' ? 'tap') order by e.seq limit 1 $$;

-- What the program puts there itself, a code for an agent or for one more browser: not for somebody who was signed out while they asked.
-- migrations/023-who-reviews.sql
create function not_when_shut() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  if not exists (select from review where person_id = new.person_id) then return new; end if;                    -- everybody else, and one that is only being made
  perform hold_review(new.person_id);
  if shut(new.person_id) or exists (select from credential where id = my_device() and revoked_at is not null) then perform refuse('signed out', 'MU403'); end if;
  return new;
end $$;

-- schema.sql
create function note(kind text, by text, todo text, recording text, body jsonb, request text DEFAULT NULL::text) RETURNS act LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare a act;                                                                -- the only place that adds an act
begin
  update person set seq = seq + 1 where id = me() returning seq into a.seq;
  insert into act (person_id, seq, at, kind, by, credential_id, todo_id, recording_id, request_id, body)
    values (me(), a.seq, clock_timestamp(), kind, by, my_device(), todo, recording, request, body) returning * into a;
  perform fold(a); return a;
end $$;

-- migrations/010-gone-stays-gone.sql
create function note_erased() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- Something of that recording was deleted, so a copy in which nobody had listened to it yet gives it to nobody but the person.
-- migrations/018-one-sentence-stays-gone.sql
create function note_part() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  insert into erased select 'part', i.recording_id, clock_timestamp() from item i where i.todo_id = new.todo_id and i.id = new.id and i.recording_id is not null and exists (select from act a where a.person_id = i.person_id and a.seq = new.seq and a.kind = 'heard') on conflict do nothing;
  return null;
end $$;

-- migrations/032-numbers.sql
create function numbers_full() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ select count(*) >= 8 from number where person_id = me() and value is not null and gone_at is null $$;

-- migrations/038-room-for-more.sql
create function old_erased() RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  delete from erased where at < clock_timestamp() - interval '60 days'; delete from struck where at < clock_timestamp() - interval '60 days'; delete from removed where at < clock_timestamp() - interval '60 days'; select old_more() $$;

-- migrations/038-room-for-more.sql
create function old_more() RETURNS void LANGUAGE sql SET search_path TO 'musagetes', 'pg_temp' as $$ $$;

-- who registers the same phone at the same moment waits here, before any row is held
-- migrations/013-one-phone-one-person.sql
create function one_phone(i bytea) RETURNS void LANGUAGE sql SET search_path TO 'musagetes', 'pg_temp' as $$ select pg_advisory_xact_lock(hashtextextended(encode(i, 'hex'), 0)) $$;

-- What it needs to say which: the wording, null for the spoken words, those with their sentences, and every wording that stays.
-- migrations/018-one-sentence-stays-gone.sql
create function out_of_use(t text) RETURNS TABLE(id text, seq bigint, was text, said jsonb, heard jsonb, words text[]) LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  with w as (select * from wordings(me()) x where x.todo_id = t)
  select s.id, s.seq, case when s.recording_id is null then (select concat_ws(' ', v->>'summary', v->>'answer') from act a, lateral (select a.body->'rows'->s.id) r (v) where a.person_id = me() and a.seq = s.seq) end, i.said, r.heard,
      array(select w.words from w where w.id = s.id and w.stays and w.words is not null) || case when s.recording_id is null and exists (select from w where w.id = s.id and w.stays and w.recording_id is not null) then array[i.said->>'quote'] else '{}' end
    from stale(me()) s join item i on i.todo_id = s.todo_id and i.id = s.id left join recording r on r.id = i.recording_id where s.todo_id = t and s.id <> 'tap' $$;

-- A worker goes on over a hole, from piece a to piece b. False: something has come there meanwhile. Null: the recording is not its own any more.
-- migrations/007-gone-for-good.sql
create function over_hole(r text, my_run uuid, a integer, b integer) RETURNS boolean LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  perform from recording where id = r and run = my_run for no key update; if not found then return null; end if;
  if (select have from sound_of(r)) && int4range(a, b) then return false; end if;
  update recording set passed = greatest(passed, b) where id = r; return true;
end $$;

-- What must happen regularly and did not. /health answers with an error while this names anything, and a monitor outside watches /health.
-- schema.sql
create function overdue() RETURNS SETOF text LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$ select what from health where at < clock_timestamp() - case what when 'tick' then interval '10 min' else interval '26 h' end $$;

-- migrations/009-what-stays-in-the-log.sql
create function own_words(j jsonb) RETURNS boolean LANGUAGE sql IMMUTABLE SET search_path TO 'musagetes', 'pg_temp' as $$ select j ?| '{summary,answer}' and coalesce(j->>'kind', '') not in ('approve', 'none') $$;

-- What a session wrote itself does not come to it as a colleague's word when it gets the name or the place: it stays with the one it was written to, and runs out there.
-- migrations/003-words-between-sessions.sql
create function pass_on(old text, new text, called text) RETURNS void LANGUAGE sql SET search_path TO 'musagetes', 'pg_temp' as $$
  update message set to_session = new, announce_at = greatest(clock_timestamp(), told_at), said = 0, given_to = case when handed_at is null then given_to else to_session end, handed_at = null
    where person_id = me() and case when called is null then to_session = old else to_name = called and to_session <> new end and not body ? 'moved_to' and from_session is distinct from new
      and read_at is null and replaced_by is null and aside_at is null and (expires_at is null or expires_at > clock_timestamp()) $$;

-- migrations/035-board.sql
create function pass_sentence(keyed timestamp with time zone, i text, to_ text, why text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- It plainly concerns another session, which gets it by name. The same call again is done once. To itself: it takes it. A session from before the tool `take` can say it only so. True: it is its own now.
-- migrations/035-board.sql
create function pass_to(keyed timestamp with time zone, letter text, to_ text, why text) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- One from before may still give somebody the larger allowance.
-- migrations/038-room-for-more.sql
create function pays() RETURNS boolean LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$ select false $$;

-- a number, and nothing about anybody
-- migrations/020-a-word-to-everybody.sql
create function people() RETURNS bigint LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ select count(*) from person $$;

-- The one place where a verified identity becomes a person. The program has checked who vouches (Supabase Auth, an OpenID provider, Tailscale) before it calls.
-- may_join: may a new person come in? Self-hosted only the configured owner; hosted by the rules of that service.
-- schema.sql
create function person_of(who_says text, who text, called text, may_join boolean DEFAULT false) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare p uuid;
begin
  if may_join then insert into person (issuer, subject, name) values (who_says, who, called) on conflict (issuer, subject) do nothing; end if;
  select id into p from person where issuer = who_says and subject = who; return p;
end $$;

-- The oldest line of another session that this one has not seen. One from yesterday wakes nobody any more, and one that another wait of the same session is about to bring comes once.
-- migrations/035-board.sql
create function post_for(l listener) RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select p.id from post p where p.person_id = l.person_id and p.to_session = session_of(l) and p.read_at is null and p.at > clock_timestamp() - interval '1 day' and exists (select from credential d where d.id = l.computer_id and d.board)
    and not exists (select from listener o where o.id = p.listener_id and o.id <> l.id and o.done_at is null and o.seen_at > clock_timestamp() - interval '1 minute') order by p.n limit 1 $$;

-- without the empty keys of the outermost level
-- schema.sql
create function present(j jsonb) RETURNS jsonb LANGUAGE sql IMMUTABLE SET search_path TO '' as $$ select coalesce(jsonb_object_agg(key, value), '{}') from jsonb_each(j) where value <> 'null' $$;

-- migrations/002-one-minute.sql
create function press_send(t text, seen_page bigint, shown text[], request text DEFAULT NULL::text, looked jsonb DEFAULT NULL::jsonb) RETURNS text LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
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
  perform gather(d.session, sure => true); return leave(t, cause => a.seq, looked => looked);
end $$;

-- The thirty days of a recording. A piece that comes when they are over is refused, as after a wiping, and one that came just before is listened to first.
-- migrations/008-loose-ends.sql
create function purge(keep_sound interval DEFAULT NULL::interval) RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare n int := 0; x text; d recording;
begin
  for x in select id from recording where not sound_gone and todo_id is not null and status in ('heard', 'silent', 'sent', 'failed', 'discarded') and started_at < clock_timestamp() - keep_sound loop
    select * into d from recording where id = x for update;                   -- a piece may have come just before: it is listened to first, and goes with the rest the next time
    continue when not found or d.sound_gone or d.status in ('recording', 'stopped')
      or not d.shut and (d.sound_by is not null or d.work_at is not null) and not (select have <@ tried(d) from sound_of(x));                  -- shut: a hole in it stays one, and nobody waits for it
    perform throw_sound(x); n := n + 1;
  end loop;
  delete from recording where started_at < clock_timestamp() - interval '1 day' and todo_id is null;                -- one over a report stays, also without a piece: the phone may still have the sound
  delete from message where by = 'agent' and to_session is not null and at < clock_timestamp() - interval '30 days' or by = 'service' and expires_at < clock_timestamp() - interval '1 day'
    and not (read_at is not null and body ? 'live' and exists (select from recording r where r.id = body->>'recording' and r.status in ('recording', 'stopped', 'heard', 'failed')));      -- heard, and not decided yet: the agent may have to be told to forget it
  delete from session s where s.seen_at < clock_timestamp() - interval '30 days' and s.name is null and not exists (select from todo t where t.person_id = s.person_id and t.session = s.id)
    and not exists (select from message m where m.person_id = s.person_id and (m.to_session = s.id or m.from_session = s.id));
  delete from dropped where at < clock_timestamp() - interval '60 days';
  delete from credential where kind = 'link' and expires_at < clock_timestamp() - interval '1 day' or revoked_at < clock_timestamp() - interval '30 days'; return n;
end $$;

-- schema.sql
create function put_aside(m text) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare t text;
begin
  perform hold_me();
  update message set aside_at = clock_timestamp(), announce_at = null, warn_at = null where id = m and read_at is null and replaced_by is null returning todo_id into t;
  if not found then perform refuse('changed'); end if;
  perform note('aside', 'person', t, null, jsonb_build_object('message', m));
end $$;

-- migrations/008-loose-ends.sql
create function put_piece(r text, n integer, sound bytea) RETURNS text LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare d recording;
begin
  select * into d from recording where id = r for no key update;
  if not found then perform refuse('no such recording', 'MU404'); end if;
  if d.shut and d.status <> 'discarded' then if d.used @> n then return 'gone'; end if; perform refuse('too late', 'MU410'); end if;
  if d.sound_gone and d.status <> 'discarded' and d.todo_id is not null and not tried(d) @> n then perform refuse('too late', 'MU410'); end if;      -- its time was over before this came: the phone is not told that it was taken
  if d.status = 'discarded' or d.sound_gone or d.todo_id is null and d.status not in ('recording', 'stopped') then return 'gone'; end if;
  if n >= d.filed then
    insert into piece (recording_id, n, person_id, sound) values (r, n, me(), sound) on conflict do nothing;
    if found then
      update recording set sound_by = case when status = 'stopped' and expected is not null then sound_by else clock_timestamp() + interval '90 s' end,          -- also when the closed page is back and goes on
        work_at = case when status in ('recording', 'stopped') then coalesce(work_at, clock_timestamp()) else work_at end,
        tries = case when status = 'stopped' then 0 else tries end where id = r;                                                         -- nobody has tried this one yet
      if n < d.passed and d.status in ('stopped', 'failed') then              -- the words that are there were heard without it. Whoever listens now is shut out, and the next one waits a little for what else is on its way
        update recording set heard = '[]', tail = '', passed = 0, run = null, work_at = case when status = 'stopped' then clock_timestamp() else work_at end,
          sound_by = case when status = 'stopped' and expected is not null then clock_timestamp() + interval '30 s' else sound_by end where id = r;
      end if;
    end if;
  end if;
  return case when wants_worker(r) then 'start' else 'kept' end;
end $$;

-- migrations/039-ring.sql
create function put_ring(keyed timestamp with time zone, closed bytea) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  perform still_connected(keyed); delete from ring where credential_id = my_device();
  insert into ring (credential_id, person_id, hash, sealed) select id, person_id, hash, closed from credential where id = my_device();
end $$;

-- What came of it. After the first time it is tried three times more, after 1, 5 and 30 minutes; then these letters are left, and `list_sent` still has them.
-- migrations/039-ring.sql
create function rang(which text, closed bytea, letters text[], how text) RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  update ring set over_at = case when how = 'over' then clock_timestamp() end, told = case when how = 'heard' or tries >= 3 then letters else told end, tries = case when how = 'heard' or tries >= 3 then 0 else tries + 1 end,
    next_at = clock_timestamp() + case when how = 'heard' or tries >= 3 then interval '0' else make_interval(mins => (array[1, 5, 30])[tries + 1]) end
  where credential_id = which and sealed = closed and over_at is null $$;

-- What stands on the board for this letter: what is for everybody, what is for this session and what it wrote. What is for it counts as read, and wakes it no more.
-- migrations/035-board.sql
create function read_posts(keyed timestamp with time zone, letter text) RETURNS SETOF post LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare r record;
begin
  select * into r from letter_of(letter); if exists (select from post p where p.sentence_id = r.sentence and p.to_session = r.session and p.read_at is null) then perform from person where id = me() for no key update; end if;          -- before the key is locked, as everywhere
  perform still_connected(keyed); perform may_share(); if r.session is null then perform refuse('no such letter', 'MU404'); end if;
  if exists (select from post p where p.sentence_id = r.sentence and p.to_session = r.session and p.read_at is null) then
    perform from person where id = me() for no key update; update post p set read_at = clock_timestamp() where p.sentence_id = r.sentence and p.to_session = r.session and p.read_at is null;
  end if;
  return query select p.* from post p where p.person_id = me() and (p.sentence_id = r.sentence and (p.to_session is null or r.session in (p.to_session, p.session)) or p.id = letter) order by p.n;
end $$;

-- migrations/023-who-reviews.sql
create function redeem(link bytea, secret_hash bytea, called text) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare c credential;                                                         -- a code works once, also when it is used twice at the same moment. renews: the same computer with a new key; the old key ends
begin
  perform hold_review((select person_id from credential where hash = sha256(link) and kind = 'link'));
  update credential set revoked_at = clock_timestamp() where hash = sha256(link) and kind = 'link' and revoked_at is null and expires_at > clock_timestamp() returning * into c;
  if not found or shut(c.person_id) then return null; end if;
  if c.renews is not null then
    update credential set hash = secret_hash, revoked_at = null, lapsed = false where id = c.renews and kind = 'computer' and coalesce(revoked_at, signed_in_at) <= c.created_at and signed_in_at <= c.created_at returning id into c.id;
    delete from ticket where person_id = c.person_id and credential_id = c.id; return c.id;
  end if;
  insert into credential (person_id, kind, hash, name) values (c.person_id, c.buys, secret_hash, called) returning id into c.id; return c.id;
end $$;

-- MU409 changed, MU404 not found, MU403 not allowed, MU400 wrong, MU425 more sound came, MU429 too much
-- schema.sql
create function refuse(why text, code text DEFAULT 'MU409'::text) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$ begin raise exception '%', why using errcode = code; end $$;

-- Whoever takes a session over asks in its place, here as for everything else (succeed).
-- migrations/022-a-whole-report.sql
create function removed_follows() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ begin update removed set session = new.heir where person_id = new.person_id and session = new.id; return null; end $$;

-- migrations/023-who-reviews.sql
create function renew_keys(old bytea, client text, access bytea, refresh bytea) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare t ticket;
begin
  perform hold_review((select person_id from ticket where hash = sha256(old)));
  select * into t from ticket where hash = sha256(old) and kind = 'refresh' for update;
  if not found or shut(t.person_id) or t.asked->>'client' is distinct from client or t.expires_at <= clock_timestamp() or not exists (select from credential where id = t.credential_id and revoked_at is null) then return null; end if;
  if t.used_at < clock_timestamp() - interval '5 min' then perform lapse(t.person_id, t.credential_id); return null; end if;
  update ticket set used_at = coalesce(used_at, clock_timestamp()) where hash = t.hash;
  perform give_keys(t.person_id, t.credential_id, client, access, refresh); return t.credential_id;
end $$;

-- schema.sql
create function retry_said(t text) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare ids text[];
begin
  perform hold_me();
  select array_agg(id) into ids from recording where todo_id = t and status = 'failed' and not sound_gone;
  if ids is null then perform refuse('changed'); end if;
  update recording set tries = 0, run = null, sound_by = clock_timestamp() where id = any (ids);
  perform note('retry', 'person', t, null, jsonb_build_object('recordings', to_jsonb(ids)));
  update recording set work_at = clock_timestamp() where id = any (ids);
end $$;

-- migrations/023-who-reviews.sql
create function review_in(called text, password text, cookie bytea, device text) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare p uuid;
begin
  select person_id into p from review r where r.open and r.name = called and r.hash = sha256(convert_to(password, 'UTF8')) for share;       -- who closes it meanwhile comes before this or after it
  if p is null or not for_reviewers(p) then return null; end if;
  insert into credential (person_id, kind, name, hash) values (p, 'browser', device, cookie); return p;
end $$;

-- migrations/023-who-reviews.sql
create function review_open() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ select exists (select from review where open and for_reviewers(person_id)) $$;

-- For whoever runs the service, as the owner of the tables. What is null stays as it is. Every call ends for good all that is signed in there, each phone, agent and code, and the sound that is on its way.
-- fresh: another account takes the place, with what was used before: moved, not copied, for what goes with a person is added to the sum of the day.
-- migrations/023-who-reviews.sql
create function review_put(fresh uuid DEFAULT NULL::uuid, called text DEFAULT NULL::text, password_hash bytea DEFAULT NULL::bytea, opened boolean DEFAULT NULL::boolean) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare r review; was uuid; x text;
begin
  if fresh is not null and (for_reviewers(fresh) or not exists (select from person where id = fresh and issuer = 'review')) then perform refuse('that account is somebody''s own', 'MU400'); end if;
  select person_id into was from review;
  if was is null and fresh is null then perform refuse('there is no account for reviewers', 'MU404'); end if;
  if was is not null then
    if not for_reviewers(was) then perform refuse('what stands there is not the account for reviewers', 'MU400'); end if;
    perform begin_as(was); perform hold_me();
  end if;
  select * into r from review for update;
  if r.person_id is distinct from was then perform refuse('somebody else is changing it right now', 'MU400'); end if;
  for x in select id from recording where person_id = was and status = 'recording' order by id loop perform discard_recording(x); end loop;
  update credential set revoked_at = coalesce(revoked_at, clock_timestamp()), lapsed = false, push = null, push_id = null, push_host = null where person_id in (was, fresh) and (revoked_at is null or lapsed or push is not null);
  delete from ticket where person_id in (was, fresh);                         -- also a code that nobody has used yet: it knows no connection
  if fresh is not null then
    if was is not null then delete from used where person_id = fresh; update used set person_id = fresh where person_id = was; update person set subject = 'before ' || id where id = was; end if;
    update person set subject = 'demo' where id = fresh;
  end if;
  insert into review (person_id, name, hash, open) values (coalesce(fresh, was), coalesce(called, r.name), coalesce(password_hash, r.hash), coalesce(opened, r.open))
    on conflict (one) do update set person_id = excluded.person_id, name = excluded.name, hash = excluded.hash, open = excluded.open;
end $$;

-- left: accounts that were made for this and are not in use: the one before, or one that was not finished.
-- migrations/023-who-reviews.sql
create function review_state() RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select jsonb_build_object('left', (select coalesce(jsonb_agg(id order by id), '[]') from person where issuer = 'review' and id not in (select person_id from review))) || coalesce((select jsonb_build_object('person', person_id, 'made', for_reviewers(person_id), 'name', name, 'open', open,
      'logins', (select count(*) from credential c where c.person_id = r.person_id and revoked_at is null and kind <> 'link' and hash is not null),
      'sound', (select coalesce(sum(sound), 0) from used u where u.person_id = r.person_id and day > current_date - 30), 'sent', (select coalesce(sum(sent), 0) from used u where u.person_id = r.person_id and day > current_date - 30),
      'bytes', (select coalesce(sum(bytes), 0) from file f where f.person_id = r.person_id and (drop_at is null or drop_at > clock_timestamp()))) from review r), '{}') $$;

-- For the program: the rows of a recording whose spoken words go, and every wording that stays. It says which whole sentences were struck.
-- migrations/009-what-stays-in-the-log.sql
create function reworded(r text) RETURNS TABLE(id text, said jsonb, words text[]) LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select i.id, i.said, array(select w.words from wordings(me()) w where w.todo_id = i.todo_id and w.id = i.id and w.stays and w.words is not null)
    from item i join stale(me()) s on s.person_id = i.person_id and s.todo_id = i.todo_id and s.id = i.id and s.recording_id = i.recording_id where i.person_id = me() and i.recording_id = r $$;

-- The agent hears once that its ring is not good any more, and makes another if it wants to.
-- migrations/039-ring.sql
create function ring_over() RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  with x as (delete from ring where credential_id = my_device() and person_id = me() and over_at is not null returning 1) select exists (select from x) $$;

-- read: the pieces this worker has listened to, and that is all that becomes `used`.
-- migrations/007-gone-for-good.sql
create function said_all(r text, my_run uuid, read int4multirange, rows jsonb DEFAULT '[]'::jsonb, filled nummultirange DEFAULT NULL::nummultirange) RETURNS text LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare d recording; s record; c nummultirange := '{}'; x jsonb; made jsonb := '[]'; a numeric; b numeric; again jsonb;
begin
  perform hold_me(); select * into d from recording where id = r and run = my_run and status = 'stopped' for no key update;
  if not found then perform refuse('not yours any more'); end if;
  select * into s from sound_of(r);
  if not s.complete or not s.have <@ read then perform refuse('more sound came', 'MU425'); end if;
  if not read <@ s.have then perform refuse('nobody can have listened to what is not here', 'MU400'); end if;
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

-- Did an earlier row about these seconds hold the same words? Signs and spaces do not count.
-- schema.sql
create function said_before(r text, a numeric, b numeric, words text) RETURNS boolean LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select strpos(regexp_replace(lower(string_agg(said->>'quote', '' order by n)), '[[:space:][:punct:]。，、？！；：…“”‘’]', '', 'g'), regexp_replace(lower(words), '[[:space:][:punct:]。，、？！；：…“”‘’]', '', 'g')) > 0
    from item where recording_id = r and (said->>'start')::numeric < b and (said->>'end')::numeric > a $$;

-- The person says something. The same request is the same sentence, and once that is gone it is not said again: a request that comes late does not bring back what they took away on another page.
-- migrations/033-say.sql
create function say_sentence(said text, request text) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare s sentence; i text := md5(me() || ' ' || request);
begin
  perform from person where id = me() for no key update; if not found then perform refuse('nobody', 'MU404'); end if;
  select * into s from sentence where id = i;
  if found then if s.text = said then return i; end if; perform refuse('this request id was used for something else', 'MU400'); end if;
  if exists (select from erased where what = 'sentence' and key = i) then perform refuse('it was taken back', 'MU410'); end if;
  if (select count(*) from sentence where person_id = me() and todo_id is null) >= 50 then perform refuse('too much is still open', 'MU429'); end if;
  insert into sentence (id, person_id, text) values (i, me(), said); return i;
end $$;

-- What the phone shows needs no push: the page of a to-do, by its number, and answers from sessions (words), which count as read from now on.
-- schema.sql
create function seen(t text DEFAULT NULL::text, seen_page bigint DEFAULT NULL::bigint, words text[] DEFAULT '{}'::text[]) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  if not exists (select from todo where id = t and page = seen_page and notify_at is not null) and not exists (select from message where id = any (words) and to_session is null and read_at is null) then return; end if;
  perform hold_me();
  update todo set notify_at = null where id = t and page = seen_page;
  update message set read_at = clock_timestamp(), announce_at = null where id = any (words) and to_session is null and read_at is null;
end $$;

-- What goes, with its report or by itself, does not come back out of a backup. An account that is deleted takes all of it along anyway.
-- migrations/033-say.sql
create function sentence_gone() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  if exists (select from person where id = old.person_id) then insert into erased values ('sentence', old.id) on conflict do nothing; end if; return null;
end $$;

-- The program from before, when we have to go back to it: as in step 033, and it knows the letters that sessions got meanwhile. Otherwise what one of them has taken stays open though it is answered, and is done once more when the new program comes again.
-- migrations/035-board.sql
create function sentence_of(letter text) RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ select coalesce((select c.sentence_id from called c where c.id = letter and c.person_id = me()), letter) $$;

-- migrations/035-board.sql
create function session_of(l listener) RETURNS text LANGUAGE sql IMMUTABLE SET search_path TO 'musagetes', 'pg_temp' as $$ select coalesce(l.session, l.id) $$;

-- Whoever had sent remarks about a report and not approved it can approve it after all: the button stays below what they sent. Until now a first verdict was refused once a letter had gone out.
-- The function of step 022 anew, one condition in it. What is typed over a report that they have open goes the way of a tap, and is a remark and never an approval.
-- The program before this step runs with it: it asks for no such thing, and refuses by itself a verdict from a page that does not know of the letter.
-- migrations/040-approved-after-all.sql
create function set_rows(t text, rows jsonb, request text DEFAULT NULL::text, seen bigint DEFAULT NULL::bigint, said jsonb DEFAULT NULL::jsonb, edits jsonb DEFAULT NULL::jsonb) RETURNS bigint LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare d todo; k text; v jsonb; i item; a act; before bigint;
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
      if v->>'kind' = 'approve' and v->>'target' is distinct from d.approve or v->>'kind' not in ('approve', 'none') and (v->>'kind' <> 'note' or i.sent is null and i.stands is null) then perform refuse('no such verdict', 'MU400'); end if;       -- a verdict can be changed into words, also while it waits
      if d.stage = 'done' and i.sent is null and i.stands is null and v->>'kind' is distinct from 'approve' then perform refuse('changed'); end if;       -- who sent remarks can still approve
    elsif k like 'note-%' then
      if d.letter_id is null and d.leaves_at is null and (d.kind = 'questions' or d.stage <> 'open' or d.opened_at is null and not exists (select from act where todo_id = t and by = 'person' and (kind = 'send' or kind = 'set' and body ? 'hold'))) then perform refuse('changed'); end if;
    elsif i.id is null then perform refuse('no such row', 'MU404');
    elsif i.sent is null and i.stands is null then perform refuse('changed');              -- one that was put back after it had left stands and is told within the minute
    end if;
  end loop;
  a := note('set', 'person', t, null, present(jsonb_build_object('hold', case when d.stage <> 'ready' then 60 end, 'said', said, 'edits', edits, 'was', case when d.stage <> 'ready' then
    (select jsonb_object_agg(r, jsonb_build_object('stands', x.stands, 'edit', x.edit)) from jsonb_object_keys(rows) r left join item x on x.todo_id = t and x.id = r) end)) || jsonb_build_object('rows', rows), request);
  if d.stage <> 'ready' then perform gather(d.session); end if;
  return a.seq;
end $$;

-- schema.sql
create function settle(t text, a act) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- The person switches a computer on or off for all of this. What a session of it has taken it finishes.
-- migrations/035-board.sql
create function share_board(i text, on_ boolean) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  update credential set board = on_ where id = i and person_id = me() and kind = 'computer' and revoked_at is null; if not found then perform refuse('no such connection', 'MU404'); end if;
end $$;

-- An account for reviewers that is closed, or has given its place to a new one. Nothing that anybody still has of it is worth anything, also what the closing did not find.
-- migrations/023-who-reviews.sql
create function shut(who uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select exists (select from person where id = who and issuer = 'review') and not (for_reviewers(who) and exists (select from review where person_id = who and open)) $$;

-- As in step 017, and not into an account that is shut. For everybody else nothing changes, also for the program before this step.
-- migrations/023-who-reviews.sql
create function sign_in(secret bytea) RETURNS TABLE(person_id uuid, credential_id text, kind text, signed_in_at timestamp with time zone) LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select c.person_id, c.id, c.kind, c.signed_in_at from credential c where c.hash = sha256(secret) and c.kind <> 'link' and c.revoked_at is null and (c.expires_at is null or c.expires_at > clock_timestamp()) and not shut(c.person_id)
  union all select c.person_id, c.id, c.kind, c.signed_in_at from ticket t join credential c on c.person_id = t.person_id and c.id = t.credential_id
    where t.hash = sha256(secret) and t.kind = 'access' and t.expires_at > clock_timestamp() and c.revoked_at is null and not shut(c.person_id) $$;

-- An agent's program says that it needs its keys no more (RFC 7009). Its connection ends as when the service ends one: who signs that computer in again may say that it is the same, and then it has its questions and letters back.
-- token: either of its two keys, whichever it names. client: who asks, if it says so. That of another program ends nothing.
-- migrations/031-an-agent-signs-out.sql
create function sign_out(token bytea, client text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare t ticket;
begin
  select * into t from ticket where hash = sha256(token) and kind in ('access', 'refresh');
  if not found then return; end if;
  perform hold_review(t.person_id); perform from credential where person_id = t.person_id and id = t.credential_id for update;
  perform from ticket where hash = t.hash and expires_at > clock_timestamp();          -- only now: they may have signed that computer in again meanwhile, and then this key is none of its keys any more
  if not found or client <> '' and not exists (select from ticket r where r.credential_id = t.credential_id and r.kind = 'refresh' and r.asked->>'client' = client) then return; end if;
  perform lapse(t.person_id, t.credential_id);
end $$;

-- migrations/030-thrown-away-by-name.sql
create function sound_ended(d recording) RETURNS timestamp with time zone LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select coalesce(greatest((select max(ended(a, i.id)) from item i join act a on a.person_id = i.person_id and a.seq = i.seq where i.recording_id = d.id and i.stands is null and i.sent is null),
    (select max(ended(a, '')) from act a where a.recording_id = d.id and a.kind = 'discarded' or a.todo_id = d.todo_id and a.kind = 'drop' and coalesce(a.body->'only' ? d.id, true))), clock_timestamp()) $$;

-- complete: stopped, and every piece is here or it is too late for the rest.
-- schema.sql
create function sound_of(r text) RETURNS TABLE(have int4multirange, missing int4multirange, complete boolean) LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  with x as (select d.*, int4multirange(int4range(0, d.filed)) + coalesce((select range_agg(int4range(p.n, p.n + 1)) from piece p where p.recording_id = d.id), '{}') as h from recording d where d.id = r),
       y as (select x.*, int4multirange(int4range(0, greatest(x.expected, upper(x.h), 0))) - x.h as m from x)
  select h, m, status = 'stopped' and (expected is not null and isempty(m) or sound_by <= clock_timestamp()) from y $$;

-- migrations/016-to-take-along.sql
create function sound_to_take() RETURNS SETOF text LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select r.id from recording r where r.person_id = me() and r.todo_id is not null and r.file is not null and r.status <> 'discarded' and not r.wipe and r.hush is null and not r.uncut
    and not exists (select from deleted_rows(me()) d where d.recording_id = r.id) and not exists (select from stale(me()) s where s.recording_id = r.id) $$;

-- of everybody together, and nothing about anybody
-- migrations/006-forget.sql
create function sound_today() RETURNS bigint LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ select (coalesce((select sum(sound) from used where day = current_date), 0) + coalesce((select sound from used_before where day = current_date), 0))::bigint $$;

-- of all who have it, or of all who do not; nothing about anybody
-- migrations/014-speech-apart.sql
create function sound_today(larger boolean) RETURNS bigint LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ select coalesce(sum(case when larger then paid else sound - paid end), 0)::bigint from (select sound, paid from used where day = current_date union all select sound, paid from used_before where day = current_date) t $$;

-- migrations/007-gone-for-good.sql
create function spent_files(gone text[] DEFAULT '{}'::text[]) RETURNS SETOF text LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  with g as (delete from file where key = any (gone) and drop_at <= clock_timestamp() returning key)            -- first delete the object, then say so here; the next ones come back
    insert into dropped select key, clock_timestamp() from g on conflict (key) do update set at = excluded.at;
  select key from file where drop_at <= clock_timestamp() and key <> all (gone) order by drop_at limit 500 $$;

-- What goes. A row that was deleted altogether goes the way of the step before (`deleted_rows`).
-- migrations/009-what-stays-in-the-log.sql
create function stale(who uuid DEFAULT NULL::uuid) RETURNS TABLE(person_id uuid, todo_id text, seq bigint, id text, recording_id text) LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select w.person_id, w.todo_id, w.seq, w.id, w.recording_id from wordings(who) w where not w.stays and not exists (select from deleted_rows(w.person_id) d where d.todo_id = w.todo_id and d.id = w.id) $$;

-- migrations/029-feedback.sql
create function start_recording(t text, device jsonb DEFAULT NULL::jsonb, request text DEFAULT NULL::text) RETURNS text LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare r text;                                                               -- t null: words for a text field
begin
  perform hold_me();
  r := begun(t, request); if r is not null then return r; end if;
  if not exists (select from person where id = me() and speech_allowed_at is not null) then perform refuse('sound may not go to the speech service', 'MU403'); end if;
  if t is not null and not exists (select from todo where id = t and kind <> 'questions') then perform refuse('not a report', 'MU404'); end if;
  insert into recording (person_id, todo_id, device, work_at, sound_by, request_id) values (me(), t, device, clock_timestamp(), clock_timestamp() + interval '90 s', case when t is null then request end) returning id into r;
  if t is not null then perform note('started', 'person', t, r, '{}', request); end if;
  return r;
end $$;

-- migrations/007-gone-for-good.sql
create function stays_wiped() RETURNS trigger LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$ begin
  if old.wiped = 'epoch' then if new.stands is not null then new.wiped := null; end if;                                      -- put back once more: from now on it is a row like any other
  elsif old.source = 'tap' and new.stands->>'kind' in ('approve', 'none') and new.edit is null then new.wiped := null;        -- there is one verdict for each report, and it can be given again. What they had written in its place is gone
  elsif new.stands is not null or new.sent is not null or new.edit is not null or new.said <> old.said then perform refuse('changed'); end if;
  return new; end $$;

-- Whether the connection that asks still has the keys it was given its address for. It is held until this is through: whoever ends it meanwhile waits, and nothing of it comes after that.
-- migrations/032-numbers.sql
create function still_connected(keyed timestamp with time zone) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
begin
  perform from credential where id = my_device() and person_id = me() and kind = 'computer' and revoked_at is null and (expires_at is null or expires_at > clock_timestamp()) and signed_in_at = keyed for share;
  if not found or shut(me()) then perform refuse('not connected any more', 'MU403'); end if;
end $$;

-- migrations/008-loose-ends.sql
create function stop_recording(r text, pieces integer DEFAULT NULL::integer, why text DEFAULT 'person'::text) RETURNS jsonb LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare d recording; s record; known int4multirange;
begin
  perform hold_me(); select * into d from recording where id = r for no key update;
  if not found then perform refuse('no such recording', 'MU404'); end if;
  if d.shut and d.status <> 'discarded' or d.sound_gone and d.todo_id is not null and d.status in ('heard', 'silent', 'sent', 'failed') then
    if not int4multirange(int4range(0, greatest(pieces, 0))) <@ tried(d) then perform refuse('too late', 'MU410'); end if;
    return jsonb_build_object('status', d.status, 'missing', '[]'::jsonb, 'start', false);
  end if;
  select * into s from sound_of(r); known := tried(d);                                -- tried three times: only the person tries it again
  if d.todo_id is null and why <> 'person' then delete from recording where id = r; return '{"status": "discarded", "missing": []}';                         -- the phone went away: no words
  elsif isempty(s.have) and d.status = 'recording' and why = 'person' and coalesce(pieces, 0) = 0 then return jsonb_build_object('status', discard_recording(r), 'missing', '[]'::jsonb);
  elsif isempty(s.have) and d.status = 'recording' and why <> 'person' then update recording set sound_by = null, work_at = null, run = null where id = r;   -- a piece that comes later wakes it up
  elsif d.status = 'stopped' then
    if pieces > coalesce(d.expected, 0) then update recording set expected = pieces, sound_by = clock_timestamp() + interval '30 s' where id = r; end if;
  elsif d.status = 'recording' or d.todo_id is not null and d.status <> 'discarded' and not d.sound_gone                           -- finished: only for sound nobody has listened to, or that the phone names for the first time
        and (not s.have <@ known or pieces > coalesce(d.expected, 0) and not int4multirange(int4range(0, pieces)) <@ known) then
    if exists (select from todo where id = d.todo_id and leaves_at is not null) then perform leave(d.todo_id); end if;               -- it belongs to the letter before
    update recording set expected = greatest(expected, pieces), sound_by = clock_timestamp() + case when pieces is null then interval '0' else interval '30 s' end, tries = 0, passed = case when lower(s.have - d.used) < upper(d.used) then 0 else passed end,
      heard = case when lower(s.have - d.used) < upper(d.used) then '[]' else heard end,                                             -- a hole was filled: listen to all of it again. Only seconds that are in no row yet become rows
      status = case when todo_id is null then 'stopped' else status end where id = r;
    if d.todo_id is not null then perform note('stopped', case why when 'person' then 'person' else 'service' end, d.todo_id, r, jsonb_build_object('why', why)); end if;
    update recording set work_at = case when run is null then clock_timestamp() else work_at end where id = r;                       -- whoever listens already goes on; a pause after a failure ends here
  else update recording set sound_by = null, expected = greatest(pieces, expected) where id = r;                                    -- the page was closed first: now it is known that all of it is here
  end if;
  return (select jsonb_build_object('status', x.status, 'missing', coalesce((select jsonb_agg(n) from unnest(y.missing) g, generate_series(lower(g), upper(g) - 1) n), '[]'), 'start', wants_worker(r))
          from recording x, sound_of(r) y where x.id = r);
end $$;

-- migrations/022-a-whole-report.sql
create function stored() RETURNS bigint LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$          -- the bytes that count for me(), now
  select coalesce(sum(bytes), 0)::bigint from file f where person_id = me() and (drop_at is null or drop_at > clock_timestamp())
    and key not in (select k from todo t left join recording r on r.todo_id = t.id, unnest(array[t.file, r.file, r.film]) k where t.person_id = me() and t.drop_at is not null and k is not null) $$;

-- migrations/002-one-minute.sql
create function succeed(old text, new text, by text) RETURNS void LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare o session; n session;
begin
  select * into o from session where person_id = me() and id = old for no key update; select * into n from session where person_id = me() and id = new for no key update;
  if old = new or o.id is null or n.id is null then perform refuse('no such session', 'MU404'); end if;
  update session set heir = new, name = case when n.name is not null then name end where person_id = me() and id = old;
  update session set heir = null, name = coalesce(n.name, o.name), chatter_at = null where person_id = me() and id = new;
  update todo set session = new where person_id = me() and session = old;
  update message set aside_at = clock_timestamp(), announce_at = null where person_id = me() and to_session = new and body ? 'moved_to' and read_at is null and aside_at is null;            -- it has the place back
  if o.batch_at > clock_timestamp() then                                      -- what waits goes along and keeps its moment
    update session set batch_since = case when n.batch_at > clock_timestamp() then least(o.batch_since, n.batch_since) else o.batch_since end, batch_at = greatest(o.batch_at, n.batch_at) where person_id = me() and id = new;
    update session set batch_since = null, batch_at = null where person_id = me() and id = old;
  end if;
  perform pass_on(old, new, null); if by = 'person' then perform tell_moved(old, new, o.name, true); end if;
  perform note('moved', by, null, null, jsonb_build_object('from', old, 'to', new, 'name', o.name));
end $$;

-- The functions below stand in schema.sql as well; from here on this is what they do.
-- migrations/002-one-minute.sql
create function take_back(t text, ids text[], request text DEFAULT NULL::text) RETURNS bigint LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare d todo; a act; before bigint;
begin
  perform hold_me(); select * into d from todo where id = t;
  if not found then perform refuse('no such to-do', 'MU404'); end if;
  before := done_before(request, 'back', t); if before is not null then return before; end if;
  if d.leaves_at is null or (select count(*) from item where todo_id = t and id = any (ids) and stands is distinct from sent) <> cardinality(ids) then perform refuse('it has left'); end if;
  a := note('back', 'person', t, null, jsonb_build_object('ids', to_jsonb(ids)), request); perform gather(d.session, false); return a.seq;
end $$;

-- What the phones shall be told. Each notice goes to one caller. After a push that worked the caller empties notify_at (announce_at of a word); otherwise it comes back twice more.
-- person null: for whoever runs the service
-- schema.sql
create function take_notices(who uuid DEFAULT NULL::uuid) RETURNS TABLE(what text, person_id uuid, id text, title text) LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  with a as (update todo set notify_tries = notify_tries + 1, notify_at = case when notify_tries < 2 then clock_timestamp() + interval '2 min' end
               where notify_at <= clock_timestamp() and (who is null or person_id = who) returning notify_text, person_id, id, title),
       b as (update message set warn_at = clock_timestamp() + interval '1 day' where warn_at <= clock_timestamp() and (who is null or person_id = who) returning person_id, id, title),
       e as (update message set said = said + 1, announce_at = case when said < 2 then clock_timestamp() + interval '2 min' end
               where to_session is null and announce_at <= clock_timestamp() and (who is null or person_id = who) returning person_id, id, title),
       c as (update health set warn_at = clock_timestamp() + interval '1 day' where warn_at <= clock_timestamp() and what in (select overdue()) returning what)          -- whoever asks: a tick that stands still cannot ask
  select * from a union all select 'unread', person_id, id, title from b union all select 'word', person_id, id, title from e union all select 'old ' || what, null, null, null from c $$;

-- migrations/013-one-phone-one-person.sql
create function take_phone() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ begin
  if tg_op = 'UPDATE' and new.push_id is not distinct from old.push_id then
    if old.push_id is null then new.push := null; end if;                     -- the program from before this step has read that the phone is here, somebody else took it over, and now it writes new keys: there is nothing left to renew
    return new; end if;
  if new.push_id is null then return new; end if;                             -- the rules of the table say what comes of it
  perform one_phone(new.push_id);
  update credential set push = null, push_id = null, push_host = null where push_id = new.push_id and person_id <> new.person_id; return new; end $$;

-- What we sign with is given out once. `closed`: of this very one, and not of another that was made since.
-- migrations/039-ring.sql
create function take_ring(keyed timestamp with time zone, closed bytea) RETURNS bytea LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare b bytea;
begin
  perform still_connected(keyed); update ring set slip = false, next_at = clock_timestamp() where credential_id = my_device() and person_id = me() and slip and sha256(sealed) = closed returning sealed into b;
  if not found then perform refuse('this was fetched already', 'MU410'); end if;
  return b;
end $$;

-- This session will answer it. Only the first gets it; asked for again it is still theirs. Null: it is theirs; otherwise the session that has it.
-- migrations/035-board.sql
create function take_sentence(keyed timestamp with time zone, letter text) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare r record; h text;
begin
  perform from person where id = me() for no key update; perform still_connected(keyed); perform may_share();
  select * into r from letter_of(letter); if r.sentence is null or r.session is null then perform refuse('no such letter', 'MU404'); end if;
  if (select todo_id from sentence where id = r.sentence) is not null then perform refuse('It is answered already. You are done with it.', 'MU400'); end if;
  perform free_sentences(); h := held_by(r.sentence, r.session); if h is not null then return h; end if;
  update sentence s set listener = coalesce(s.listener, r.listener), given_at = coalesce(s.given_at, clock_timestamp()), read_at = coalesce(s.read_at, clock_timestamp()) where s.id = r.sentence; return null;
end $$;

-- live: what was said since the last time goes to the session that asked, while the person still talks. rows: as in said_all, made from the sentences that start at or after the second this returns.
-- Every message costs the agent a turn, so there is one in 15 s; after the stop the rest goes at once. A hint: handed out once, never repeated, not confirmed, gone when the letter leaves.
-- schema.sql
create function tell_live(r text, my_run uuid, rows jsonb DEFAULT '[]'::jsonb) RETURNS numeric LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- schema.sql
create function tell_moved(old text, new text, called text, everything boolean) RETURNS void LANGUAGE sql SET search_path TO 'musagetes', 'pg_temp' as $$
  insert into message (person_id, by, to_session, title, body, announce_at, expires_at)
    values (me(), 'service', old, coalesce(called, old), jsonb_build_object('moved_to', new, 'name', called, 'everything', everything), clock_timestamp(), clock_timestamp() + interval '30 days') $$;

-- One person whose phones have not been told, and from now on they have: it is told once, also when that fails. After a day nobody is told any more: it waits in the app, and who turns notifications on later is there already.
-- migrations/020-a-word-to-everybody.sql
create function tell_one() RETURNS TABLE(person_id uuid, id text, title jsonb) LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  with m as (insert into announced (person_id, announcement_id, told_at) select u.person_id, u.id, clock_timestamp() from unopened u
      where u.there and u.told_at is null and u.at > clock_timestamp() - interval '1 day' and exists (select from credential c where c.person_id = u.person_id and c.push is not null and c.revoked_at is null) limit 1
    on conflict do nothing returning announced.person_id, announcement_id)
  select m.person_id, n.id, n.title from m join announcement n on n.id = m.announcement_id $$;

-- migrations/007-gone-for-good.sql
create function throw_sound(r text) RETURNS void LANGUAGE sql SET search_path TO 'musagetes', 'pg_temp' as $$
  select from recording where id = r for update;                              -- first, so that what stands below sees the file that a worker has just put in place of another
  delete from piece where recording_id = r;
  update file set drop_at = clock_timestamp() where key in (select unnest(array[file, film]) from recording where id = r);
  update recording set file = null, filed = 0, film = null, sound_gone = true, run = null, work_at = null, sound_by = null, hush = null,
    heard = case when status = 'discarded' then '[]' else heard end, tail = '', tail_at = '[]', looks = case when status = 'discarded' then '{}' else looks end where id = r $$;

-- migrations/022-a-whole-report.sql
create function to_drop() RETURNS TABLE(person_id uuid, id text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ select person_id, id from todo where drop_at <= clock_timestamp() order by drop_at limit 100 $$;

-- is there sound that can go into the file? What lies behind a hole waits until the hole is filled
-- schema.sql
create function to_file(r text) RETURNS boolean LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$ select exists (select from piece p join recording d on d.id = p.recording_id where d.id = r and p.n = d.filed) $$;

-- For the program, every minute: the to-dos in which a wording is out of use and was not looked at since the last thing that happened there. While somebody is still looking a report through, nothing is decided.
-- migrations/018-one-sentence-stays-gone.sql
create function to_judge(who uuid DEFAULT NULL::uuid) RETURNS TABLE(person_id uuid, todo_id text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  select distinct s.person_id, s.todo_id from stale(who) s join todo t on t.id = s.todo_id where t.stage in ('open', 'done') and s.id <> 'tap'
    and not exists (select from struck x where x.todo_id = s.todo_id and x.id = s.id and x.seq = s.seq and x.at >= (select max(a.at) from act a where a.person_id = s.person_id and a.todo_id = s.todo_id)) $$;

-- The recordings that would be thrown away now, each as it is: what could not be read, or else everything that was heard. None as long as a piece of one of them is there that nobody has tried.
-- migrations/030-thrown-away-by-name.sql
create function to_throw(t text) RETURNS jsonb LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select case when bool_and(s.have <@ tried(r)) then jsonb_object_agg(r.id, named(r)) else '{}' end from recording r, sound_of(r.id) s
    where r.todo_id = t and case when exists (select from recording where todo_id = t and status = 'failed') then r.status = 'failed' else r.status = 'heard' or r.status = 'silent' and not r.wipe and not r.sound_gone end $$;

-- migrations/009-what-stays-in-the-log.sql
create function to_wipe(who uuid DEFAULT NULL::uuid) RETURNS TABLE(person_id uuid, todo_id text, recording_id text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
  with x as (select i.person_id, i.todo_id, i.recording_id from deleted_rows(who) i union select s.person_id, s.todo_id, s.recording_id from stale(who) s union select r.person_id, r.todo_id, r.id from recording r where r.wipe and (who is null or r.person_id = who))
  select x.person_id, x.todo_id, x.recording_id from x join todo t on t.id = x.todo_id left join recording r on r.id = x.recording_id
  where t.stage in ('open', 'done') and t.leaves_at is null and not exists (select from act a where a.todo_id = t.id and a.at > clock_timestamp() - interval '10 min')
    and (r.id is null or r.run is null and r.work_at is null and r.status in ('heard', 'silent', 'sent', 'discarded')
      and (r.status = 'discarded' or r.sound_gone or r.sound_by is null and (select s.have <@ r.used                           -- what has come is listened to first, however old it is: the phone has thrown it away
          and (r.started_at < clock_timestamp() - interval '7 days' or r.expected is not null and isempty(s.missing)) from sound_of(r.id) s))) $$;

-- migrations/023-who-reviews.sql
create function trade_code(code bytea, client text, redirect text, challenge text, access bytea, refresh bytea) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare t ticket; o credential; c text;
begin
  perform hold_review((select person_id from ticket where hash = sha256(code)));
  select * into t from ticket where hash = sha256(code) and kind = 'code' for update;
  if not found or shut(t.person_id) then return null; end if;
  if t.used_at is not null then perform lapse(t.person_id, t.credential_id); return null; end if;
  if t.expires_at <= clock_timestamp() or (t.asked->>'client', t.asked->>'redirect', t.asked->>'challenge') is distinct from (client, redirect, challenge) then return null; end if;
  if t.asked->>'renews' is not null then                                      -- the same computer again: it keeps its questions and letters, and its old keys end
    select * into o from credential where person_id = t.person_id and id = t.asked->>'renews' and kind = 'computer' for update;
    if not found or generation(o) is distinct from t.asked->>'then' then return null; end if;          -- it is not as it was when they agreed: they or the service have ended it, or another one has its place
  end if;
  if o.id is not null and o.revoked_at is null then
    update credential set name = t.asked->>'name', hash = sha256(convert_to(gen_random_uuid()::text || gen_random_uuid()::text, 'UTF8')) where id = o.id returning id into c;
    delete from ticket where person_id = t.person_id and credential_id = c;
  else
    insert into credential (person_id, kind, hash, name) values (t.person_id, 'computer', sha256(convert_to(gen_random_uuid()::text || gen_random_uuid()::text, 'UTF8')), t.asked->>'name') returning id into c;
    if o.id is not null then
      update session set computer_id = c where person_id = t.person_id and computer_id = o.id; update credential set lapsed = false where id = o.id;
    end if;
  end if;
  update ticket set used_at = clock_timestamp(), credential_id = c where hash = t.hash;
  perform give_keys(t.person_id, c, client, access, refresh); return c;
end $$;

-- As before, and one that a restore has stopped counts as tried to its end, whatever still comes: it is taken, and only the person has it listened to.
-- migrations/010-gone-stays-gone.sql
create function tried(d recording) RETURNS int4multirange LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select case when d.status = 'failed' and d.error = 'restored' then '{[0,)}' else d.used + case when d.status = 'failed' then coalesce((select (a.body->>'used')::int4multirange from act a where a.recording_id = d.id and a.kind = 'failed' order by a.seq desc limit 1), '{}') else '{}' end end $$;

-- migrations/032-numbers.sql
create function undo_number(i text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
declare n number;
begin
  perform from person where id = me() for no key update;
  select * into n from number where id = i and person_id = me() and (gone_at is null or gone_at > clock_timestamp() - interval '1 minute') for update; if not found then perform refuse('no such number', 'MU404'); end if;
  if n.gone_at is null then return; end if;
  if numbers_full() or exists (select from number where person_id = me() and name = n.name and project is not distinct from n.project and gone_at is null) then perform refuse('its place is taken'); end if;
  update number set gone_at = null where id = i;
end $$;

-- One change, and not another, is put back to what was there before it: `was` in the log. of: the request that made it. Undone once, it stays undone, however often the phone asks.
-- migrations/002-one-minute.sql
create function undo_set(t text, of text, request text DEFAULT NULL::text) RETURNS bigint LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
declare d todo; a act; before bigint;
begin
  perform hold_me(); select * into d from todo where id = t;
  if not found then perform refuse('no such to-do', 'MU404'); end if;
  select * into a from act where person_id = me() and request_id = of and todo_id = t and kind = 'set' and body ? 'was';
  if not found then perform refuse('no such change', 'MU404'); end if;
  select seq into before from act where person_id = me() and todo_id = t and kind = 'set' and body->'undoes' = to_jsonb(a.seq); if before is not null then return before; end if;
  perform done_before(request, 'set', t);
  if d.stage not in ('open', 'done') or exists (select from item where todo_id = t and a.body->'was' ? id and seq <> a.seq) then perform refuse('changed'); end if;
  before := (note('set', 'person', t, null, jsonb_build_object('hold', 60, 'undoes', a.seq, 'rows', (select jsonb_object_agg(key, value->'stands') from jsonb_each(a.body->'was')),
    'edits', (select jsonb_object_agg(key, coalesce(nullif(value->'edit', 'null'), '{}')) from jsonb_each(a.body->'was'))), request)).seq;
  perform gather(d.session, exists (select from todo where id = t and leaves_at is not null) or not exists (select from session where person_id = me() and id = d.session and batch_at > clock_timestamp())); return before;        -- the letter whose last row it was waits again: its minute begins
end $$;

-- it could not be written, and no to-do has it: as if it had never been asked for
-- failed: only what is known not to have been written, see write() in store.py
-- migrations/005-connections.sql
create function unlisted(k text, failed boolean DEFAULT false) RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$ delete from file where key = k and person_id = me() and drop_at is not null and (not failed or coalesce(bytes, 0) = 0) returning true $$;

-- An agent waits. after: the id of the letter it had last, or the name of a wait that has not come to anything, or whose letter it asks for once more.
-- migrations/035-board.sql
create function wait_for_anything(keyed timestamp with time zone, after text DEFAULT NULL::text, about text DEFAULT NULL::text) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- migrations/035-board.sql
create function wait_for_sentence(keyed timestamp with time zone, after text DEFAULT NULL::text, about text DEFAULT NULL::text) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- schema.sql
create function wants_worker(r text) RETURNS boolean LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
begin                                                                         -- true for one caller in ten seconds: that one starts a worker. One whose lease has run out is shut out
  update recording set work_at = clock_timestamp() + interval '10 s', tries = tries + (run is not null)::int, run = null where id = r and work_at <= clock_timestamp(); return found;
end $$;

-- schema.sql
create function whom(t text) RETURNS text LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$      -- a name or an id, followed to the session that has the place now
  with recursive r as (select id, heir from session where person_id = me() and (name = t or id = t)
                       union all select s.id, s.heir from r join session s on s.person_id = me() and s.id = r.heir) select id from r where heir is null $$;

-- migrations/016-to-take-along.sql
create function wipe_deleted(t text DEFAULT NULL::text, r text DEFAULT NULL::text, struck jsonb DEFAULT NULL::jsonb, unsure boolean DEFAULT true) RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- The text without these letters, counted from 0.
-- migrations/018-one-sentence-stays-gone.sql
create function without_letters(words text, gone int4multirange) RETURNS text LANGUAGE sql IMMUTABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select btrim(coalesce(string_agg(l, '' order by n), '')) from regexp_split_to_table(words, '') with ordinality x (l, n) where not gone @> (n - 1)::int $$;

-- An act without the words of these rows. What happened stays, and in what order, so the log still leads to the same state.
-- migrations/007-gone-for-good.sql
create function without_words(kind text, body jsonb, ids text[]) RETURNS jsonb LANGUAGE sql IMMUTABLE SET search_path TO 'musagetes', 'pg_temp' as $$
  select case kind
    when 'heard' then body || jsonb_build_object('rows', (select coalesce(jsonb_agg(case when r->>'id' = any (ids)
      then jsonb_build_object('id', r->'id', 'said', present(jsonb_build_object('start', r->'said'->'start', 'end', r->'said'->'end')), 'stands', '{"kind": "note"}'::jsonb) else r end order by n), '[]') from jsonb_array_elements(body->'rows') with ordinality x (r, n)))
    when 'set' then body || present(jsonb_build_object(
      'rows', (select jsonb_object_agg(key, case when key = any (ids) and value <> 'null' and value->>'kind' <> 'none' and not (key = 'tap' and value->>'kind' = 'approve') then '{"kind": "note"}' else value end) from jsonb_each(body->'rows')),
      'said', (body->'said') - ids, 'edits', (body->'edits') - ids,
      'was', (select jsonb_object_agg(key, case when key = any (ids) then jsonb_build_object('stands', case when value->'stands' <> 'null' then '{"kind": "note"}'::jsonb end, 'edit', null) else value end) from jsonb_each(body->'was'))))
    when 'imported' then case when jsonb_typeof(body->'items') = 'object' then body || jsonb_build_object('items', (select coalesce(jsonb_object_agg(key, case when key = any (ids) then value - 'stands' - 'edit' else value end), '{}') from jsonb_each(body->'items'))) else body end          -- one for a letter has none
    else body end $$;

-- Every wording of a row, the step that wrote it, and whether it stays: it stands now, or it stood when a letter left. The spoken words also stay as long as a wording that stays still quotes them: such a row was only moved.
-- migrations/009-what-stays-in-the-log.sql
create function wordings(who uuid DEFAULT NULL::uuid) RETURNS TABLE(person_id uuid, todo_id text, seq bigint, id text, recording_id text, words text, stays boolean) LANGUAGE sql STABLE SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- A line on the board of a sentence, or for one session alone, which wakes that one and nobody else. letter: the letter whoever writes has; without one it has to do with no sentence. Whether that session waits now.
-- migrations/035-board.sql
create function write_post(keyed timestamp with time zone, letter text, to_ text, words text) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'musagetes', 'pg_temp' as $$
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

-- The person writes to a session. It is a letter like any other.
-- schema.sql
create function write_to(whom_ text, words text, answers text DEFAULT NULL::text, request text DEFAULT NULL::text) RETURNS text LANGUAGE plpgsql SET search_path TO 'musagetes', 'pg_temp' as $$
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
