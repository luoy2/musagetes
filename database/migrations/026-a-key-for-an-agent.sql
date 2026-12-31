-- `musagetes key`: a key that stays the same, for one agent that no browser signs in. given: whoever runs the service gave out the key this connection has now. Whatever else puts a new one in its place (new_keys) ends that, and the last day with it.
alter table credential add column given boolean not null default false;
create or replace function new_keys() returns trigger language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin
  new.signed_in_at := clock_timestamp(); new.given := false; new.expires_at := null; insert into erased values ('keys', new.id, new.signed_in_at) on conflict (what, key) do update set at = excluded.at; return new;
end $$;
-- A new key for the agent of this name: in the place of the one it was given before, with all that is its own, or for a new connection. Never in the place of what a browser signed in. days: null for no last day.
create function give_key(agent text, secret_hash bytea, days int) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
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
create function end_key(agent text) returns boolean language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare i text;
begin
  perform hold_me(); select id into i from credential where person_id = me() and kind = 'computer' and given and name = agent and revoked_at is null for update;
  if not found then return false; end if;
  perform end_connection(me(), i); return true;
end $$;
revoke all on function give_key, end_key from public; grant execute on function give_key, end_key to musagetes_app;
