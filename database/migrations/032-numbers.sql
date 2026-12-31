-- Numbers that the person keeps an eye on. A script of an agent brings each one again and again; what is kept is the last value, as text, and nothing of those before it.
-- The program before this step runs with it.
create table number (
  id        text primary key default replace(gen_random_uuid()::text, '-', ''),
  person_id uuid not null references person on delete cascade,
  name      text not null check (char_length(name) between 1 and 40),
  project   text check (char_length(project) between 1 and 40),
  value     text check (char_length(value) between 1 and 24),                 -- null: named, and nothing came yet. It is shown nowhere
  at        timestamptz,                                                      -- when the value came
  first_at  timestamptz not null default clock_timestamp(),                   -- their order, which stays
  gone_at   timestamptz                                                       -- the person has taken it away. For a minute they can have it back, then the row goes
);
create unique index number_of_a_name on number (person_id, coalesce(project, ''), name) where gone_at is null;
alter table number enable row level security;
create policy own on number using (person_id = (select me())) with check (person_id = (select me()));
grant select on number to musagetes_app;
alter table erased drop constraint erased_what_check, add constraint erased_what_check check (what in ('person', 'item', 'recording', 'part', 'credential', 'back', 'read', 'aside', 'keys', 'todo', 'number'));

-- Whether the connection that asks still has the keys it was given its address for. It is held until this is through: whoever ends it meanwhile waits, and nothing of it comes after that.
create function still_connected(keyed timestamptz) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin
  perform from credential where id = my_device() and person_id = me() and kind = 'computer' and revoked_at is null and (expires_at is null or expires_at > clock_timestamp()) and signed_in_at = keyed for share;
  if not found or shut(me()) then perform refuse('not connected any more', 'MU403'); end if;
end $$;
create function numbers_full() returns boolean language sql stable security definer set search_path = musagetes, pg_temp as $$ select count(*) >= 8 from number where person_id = me() and value is not null and gone_at is null $$;

-- An agent names a number and gets its id. The same name in the same project is the same number, whoever asks. One that nothing came for yet takes no place among the eight; twenty of those are kept, and the oldest makes room.
create function name_number(keyed timestamptz, called text, of text default null) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare i text;
begin
  perform from person where id = me() for no key update; perform still_connected(keyed);
  update number set first_at = case when value is null then clock_timestamp() else first_at end where person_id = me() and name = called and project is not distinct from of and gone_at is null returning id into i;
  if found then return i; end if;
  if numbers_full() then perform refuse('There are 8 numbers already, and that is the most. The person can take one away by tapping it.', 'MU400'); end if;
  delete from number where id in (select id from number where person_id = me() and value is null order by first_at desc, id offset 19);
  insert into number (person_id, name, project) values (me(), called, of) returning id into i; return i;
end $$;

-- What a script brings; the last one that is written stays. In the minute in which the person can still have it back it is taken as ever, so that no agent removes its script too early.
create function bring_number(keyed timestamptz, i text, brought text) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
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

-- The person takes it away, or wants it back.
create function drop_number(i text) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin
  update number set gone_at = coalesce(gone_at, clock_timestamp()) where id = i and person_id = me(); if not found then perform refuse('no such number', 'MU404'); end if;
end $$;
create function undo_number(i text) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare n number;
begin
  perform from person where id = me() for no key update;
  select * into n from number where id = i and person_id = me() and (gone_at is null or gone_at > clock_timestamp() - interval '1 minute') for update; if not found then perform refuse('no such number', 'MU404'); end if;
  if n.gone_at is null then return; end if;
  if numbers_full() or exists (select from number where person_id = me() and name = n.name and project is not distinct from n.project and gone_at is null) then perform refuse('its place is taken'); end if;
  update number set gone_at = null where id = i;
end $$;

-- Once a minute: those that nobody can have back.
create function clear_numbers() returns void language sql security definer set search_path = musagetes, pg_temp as $$
  with x as (delete from number where gone_at < clock_timestamp() - interval '1 minute' returning id) insert into erased select 'number', id from x on conflict do nothing $$;

-- As in step 022, and new: the numbers that are taken away and not cleared yet.
create or replace function erased_here() returns jsonb language sql stable set search_path = musagetes, pg_temp as $$
  select erased_words() || jsonb_build_object('numbers', (select coalesce(jsonb_agg(id), '[]') from number where gone_at is not null),
    'reports', (select coalesce(jsonb_agg(id), '[]') from (select key from erased where what = 'todo' union select id from todo where drop_at is not null) x (id))) $$;

-- As in step 023, and new: a number that was taken away since the backup was made goes. One that was just taken away in the backup stays away, also if the person had it back within that minute: they can ask for it again.
create or replace function erase_again(gone jsonb default '{}') returns jsonb language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare n jsonb;
begin
  delete from review where digest_of(person_id) in (select key from erased where what = 'person' union all select v->>1 from jsonb_array_elements(gone->'erased') v where v->>0 = 'person');
  n := erase_words(gone);
  insert into erased select 'number', v from jsonb_array_elements_text(gone->'numbers') v on conflict do nothing; delete from number where id in (select key from erased where what = 'number');
  update review set open = false; perform review_put() from review where for_reviewers(person_id);
  perform set_config('musagetes.person', '', true), set_config('musagetes.credential', '', true); return n;
end $$;
revoke all on function still_connected, numbers_full, name_number, bring_number, drop_number, undo_number, clear_numbers from public;
grant execute on function name_number, bring_number, drop_number, undo_number, clear_numbers to musagetes_app;
