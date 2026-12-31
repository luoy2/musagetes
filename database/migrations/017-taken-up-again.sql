-- The service ends a connection by itself when an old key comes back: it may be a theft. More often the agent could not keep its new key. Its person signs in again, and what they answered meanwhile lay with the old connection, where nobody could fetch it.
-- Now they may say that it is the same agent. A new connection takes over the sessions, with their letters; the old one stays ended for good, with every key it had. What the person ended is never offered.
alter table credential add column if not exists lapsed boolean not null default false;      -- ended by the service, and nobody has taken over yet. Of what was ended before this step nobody knows who did it: so by the person
-- Since when it has had its keys. Whoever renews them in an hour keeps them; somebody who signs in again puts new ones in their place, and then nothing that was agreed to, asked or copied before counts any more.
alter table credential add column if not exists signed_in_at timestamptz; update credential set signed_in_at = created_at where signed_in_at is null; alter table credential alter column signed_in_at set default clock_timestamp(), alter column signed_in_at set not null;
create function generation(c credential) returns text language sql stable set search_path = musagetes, pg_temp as $$ select concat_ws('/', extract(epoch from c.signed_in_at), coalesce(extract(epoch from c.revoked_at)::text, '-'), c.lapsed) $$;
alter table erased drop constraint erased_what_check, add constraint erased_what_check check (what in ('person', 'item', 'recording', 'part', 'credential', 'back', 'read', 'aside', 'keys'));          -- keys: no deletion. Those that a connection had before this moment are void
create function new_keys() returns trigger language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin
  new.signed_in_at := clock_timestamp(); insert into erased values ('keys', new.id, new.signed_in_at) on conflict (what, key) do update set at = excluded.at; return new;
end $$;
create trigger new_keys before update of hash on credential for each row when (new.kind = 'computer' and new.hash is distinct from old.hash) execute function new_keys();
revoke all on function generation, new_keys from public; grant execute on function generation to musagetes_app;
drop function sign_in(bytea);
create function sign_in(secret bytea) returns table (person_id uuid, credential_id text, kind text, signed_in_at timestamptz) language sql stable security definer set search_path = musagetes, pg_temp as $$
  select c.person_id, c.id, c.kind, c.signed_in_at from credential c where c.hash = sha256(secret) and c.kind <> 'link' and c.revoked_at is null and (c.expires_at is null or c.expires_at > clock_timestamp())
  union all select c.person_id, c.id, c.kind, c.signed_in_at from ticket t join credential c on c.person_id = t.person_id and c.id = t.credential_id
    where t.hash = sha256(secret) and t.kind = 'access' and t.expires_at > clock_timestamp() and c.revoked_at is null $$;
revoke all on function sign_in from public; grant execute on function sign_in to musagetes_app;

create function lapse(who uuid, connection text) returns void language sql security definer set search_path = musagetes, pg_temp as $$
  update credential set revoked_at = clock_timestamp(), lapsed = true where person_id = who and id = connection and kind = 'computer' and revoked_at is null;
  delete from ticket where person_id = who and credential_id = connection and kind = 'access' $$;
revoke all on function lapse from public;
create or replace function end_connection(who uuid, connection text) returns void language sql security definer set search_path = musagetes, pg_temp as $$      -- by the person, from now on: also one that lapsed while they looked at it
  update credential set revoked_at = coalesce(revoked_at, clock_timestamp()), lapsed = false where person_id = who and id = connection and kind = 'computer';
  delete from ticket where person_id = who and credential_id = connection and kind = 'access' $$;

create or replace function trade_code(code bytea, client text, redirect text, challenge text, access bytea, refresh bytea) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare t ticket; o credential; c text;
begin
  select * into t from ticket where hash = sha256(code) and kind = 'code' for update;
  if not found then return null; end if;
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

create or replace function renew_keys(old bytea, client text, access bytea, refresh bytea) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare t ticket;
begin
  select * into t from ticket where hash = sha256(old) and kind = 'refresh' for update;
  if not found or t.asked->>'client' is distinct from client or t.expires_at <= clock_timestamp() or not exists (select from credential where id = t.credential_id and revoked_at is null) then return null; end if;
  if t.used_at < clock_timestamp() - interval '5 min' then perform lapse(t.person_id, t.credential_id); return null; end if;
  update ticket set used_at = coalesce(used_at, clock_timestamp()) where hash = t.hash;
  perform give_keys(t.person_id, t.credential_id, client, access, refresh); return t.credential_id;
end $$;

-- The other way in, by a code for this computer: what was ended, or got new keys, after the code was made stays as it is.
create or replace function redeem(link bytea, secret_hash bytea, called text) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare c credential;                                                         -- a code works once, also when it is used twice at the same moment. renews: the same computer with a new key; the old key ends
begin
  update credential set revoked_at = clock_timestamp() where hash = sha256(link) and kind = 'link' and revoked_at is null and expires_at > clock_timestamp() returning * into c;
  if not found then return null; end if;
  if c.renews is not null then
    update credential set hash = secret_hash, revoked_at = null, lapsed = false where id = c.renews and kind = 'computer' and coalesce(revoked_at, signed_in_at) <= c.created_at and signed_in_at <= c.created_at returning id into c.id;
    delete from ticket where person_id = c.person_id and credential_id = c.id; return c.id;
  end if;
  insert into credential (person_id, kind, hash, name) values (c.person_id, c.buys, secret_hash, called) returning id into c.id; return c.id;
end $$;
