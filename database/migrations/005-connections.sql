-- An agent that comes in by the MCP address: its user agrees once in the browser, and the agent gets keys of its own that last an hour and are renewed.
-- What the person sees and revokes is the connection, a credential of kind computer. Every key hangs on it and ends with it.
create table ticket (
  hash          bytea primary key check (octet_length(hash) = 32),            -- SHA-256 of the secret, as in credential
  person_id     uuid not null references person on delete cascade,
  credential_id text,                                                         -- the connection. A code has none until it was used
  kind          text not null check (kind in ('code', 'access', 'refresh')),
  asked         jsonb not null default '{}',                                  -- what a code was given for: client, redirect, challenge, name, renews. Of a refresh key: client
  expires_at    timestamptz not null, used_at timestamptz,
  foreign key (person_id, credential_id) references credential (person_id, id) on delete cascade,
  check (kind = 'code' or credential_id is not null)
);
create index on ticket (person_id, credential_id); create index on ticket (expires_at);
alter table ticket enable row level security; create policy own on ticket using (person_id = (select me())) with check (person_id = (select me()));
grant select, insert, delete on ticket to musagetes_app;

create or replace function sign_in(secret bytea) returns table (person_id uuid, credential_id text, kind text) language sql stable security definer set search_path = musagetes, pg_temp as $$
  select c.person_id, c.id, c.kind from credential c where c.hash = sha256(secret) and c.kind <> 'link' and c.revoked_at is null and (c.expires_at is null or c.expires_at > clock_timestamp())
  union all select c.person_id, c.id, c.kind from ticket t join credential c on c.person_id = t.person_id and c.id = t.credential_id
    where t.hash = sha256(secret) and t.kind = 'access' and t.expires_at > clock_timestamp() and c.revoked_at is null $$;

-- The two keys of a connection. Whoever has them has its rights until it is revoked.
create function give_keys(who uuid, connection text, client text, access bytea, refresh bytea) returns void language sql security definer set search_path = musagetes, pg_temp as $$
  delete from ticket where expires_at < clock_timestamp() - interval '1 day';
  insert into ticket (hash, person_id, credential_id, kind, asked, expires_at) values (sha256(access), who, connection, 'access', '{}', clock_timestamp() + interval '1 h'),
    (sha256(refresh), who, connection, 'refresh', jsonb_build_object('client', client), clock_timestamp() + interval '90 days') $$;
create function end_connection(who uuid, connection text) returns void language sql security definer set search_path = musagetes, pg_temp as $$
  update credential set revoked_at = coalesce(revoked_at, clock_timestamp()) where person_id = who and id = connection and kind = 'computer';
  delete from ticket where person_id = who and credential_id = connection and kind = 'access' $$;

-- A code works once, for the client, the address and the secret it was given for. Used a second time, somebody has it who should not: what it bought ends.
create function trade_code(code bytea, client text, redirect text, challenge text, access bytea, refresh bytea) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare t ticket; c text;
begin
  select * into t from ticket where hash = sha256(code) and kind = 'code' for update;
  if not found then return null; end if;
  if t.used_at is not null then perform end_connection(t.person_id, t.credential_id); return null; end if;
  if t.expires_at <= clock_timestamp() or (t.asked->>'client', t.asked->>'redirect', t.asked->>'challenge') is distinct from (client, redirect, challenge) then return null; end if;
  if t.asked->>'renews' is not null then                                      -- the same computer again: it keeps its questions and letters, and its old keys end
    update credential set revoked_at = null, name = t.asked->>'name' where person_id = t.person_id and id = t.asked->>'renews' and kind = 'computer' returning id into c;
    if c is null then return null; end if;
    delete from ticket where person_id = t.person_id and credential_id = c;
  else
    insert into credential (person_id, kind, hash, name) values (t.person_id, 'computer', sha256(convert_to(gen_random_uuid()::text || gen_random_uuid()::text, 'UTF8')), t.asked->>'name') returning id into c;
  end if;
  update ticket set used_at = clock_timestamp(), credential_id = c where hash = t.hash;
  perform give_keys(t.person_id, c, client, access, refresh); return c;
end $$;

-- Every renewal gives a new refresh key. The old one still works for five minutes: a reply can be lost, and several processes of one agent share their keys. After that its use is a theft.
create function renew_keys(old bytea, client text, access bytea, refresh bytea) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare t ticket;
begin
  select * into t from ticket where hash = sha256(old) and kind = 'refresh' for update;
  if not found or t.asked->>'client' is distinct from client or t.expires_at <= clock_timestamp() or not exists (select from credential where id = t.credential_id and revoked_at is null) then return null; end if;
  if t.used_at < clock_timestamp() - interval '5 min' then perform end_connection(t.person_id, t.credential_id); return null; end if;
  update ticket set used_at = coalesce(used_at, clock_timestamp()) where hash = t.hash;
  perform give_keys(t.person_id, t.credential_id, client, access, refresh); return t.credential_id;
end $$;

revoke all on function give_keys, end_connection, trade_code, renew_keys from public;
grant execute on function end_connection, trade_code, renew_keys to musagetes_app;

-- What somebody has used, so that one person cannot use up what all of them share. The limits stand in the configuration file; without them nobody is stopped.
alter table file add column bytes bigint;                                     -- null: from before this step, or from the program before it. The service measures those when it starts
create function measured(sizes jsonb default '{}') returns setof text language sql security definer set search_path = musagetes, pg_temp as $$
  update file set bytes = (sizes ->> key)::bigint where bytes is null and sizes ? key;
  select key from file where bytes is null and not sizes ? key order by key limit 500 $$;                -- the update is not seen here yet, hence the second condition
create function unlisted(k text, failed boolean default false) returns boolean language sql security definer set search_path = musagetes, pg_temp as     -- it could not be written, and no to-do has it: as if it had never been asked for
$$ delete from file where key = k and person_id = me() and drop_at is not null and (not failed or coalesce(bytes, 0) = 0) returning true $$;     -- failed: only what is known not to have been written, see write() in store.py
revoke all on function measured, unlisted from public; grant execute on function measured, unlisted to musagetes_app;
create table used (
  person_id uuid not null references person on delete cascade,
  day       date not null default current_date,
  sound     bigint not null default 0,                                        -- bytes that came in to be turned into text, also of what was thrown away: it has been paid for
  sent      integer not null default 0,                                       -- reports and questionnaires
  primary key (person_id, day)
);
alter table used enable row level security; create policy own on used using (person_id = (select me())) with check (person_id = (select me()));
grant select, insert, update on used to musagetes_app;
create function sound_today() returns bigint language sql stable security definer set search_path = musagetes, pg_temp as     -- of everybody together, and nothing about anybody
$$ select coalesce(sum(sound), 0)::bigint from used where day = current_date $$;
revoke all on function sound_today from public; grant execute on function sound_today to musagetes_app;
