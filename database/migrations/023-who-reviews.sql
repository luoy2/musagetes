-- The directories of plugins want a name and a password with which their reviewers come in at once. They open one account, made for this, with examples in it, and no other: whom they let in stands here and is nowhere asked for.
create table review (
  one       boolean primary key default true check (one),                     -- there is one at most
  person_id uuid not null unique references person,                           -- no cascade: as long as it stands here, nobody can delete it
  name      text not null check (name <> ''),
  hash      bytea not null check (octet_length(hash) = 32),                   -- SHA-256 of the password. That is 32 letters from a generator, so nobody finds it by trying
  open      boolean not null
);
alter table review enable row level security;                                 -- no policy and no grant: the service cannot read it, it can only ask the two functions below
-- Which account it is does not hang on that row alone: it is the one that was made for this and carries this name. Anything else is refused.
create function for_reviewers(who uuid) returns boolean language sql stable security definer set search_path = musagetes, pg_temp as $$ select exists (select from person where id = who and issuer = 'review' and subject = 'demo') $$;
create function review_open() returns boolean language sql stable security definer set search_path = musagetes, pg_temp as $$ select exists (select from review where open and for_reviewers(person_id)) $$;
create function review_in(called text, password text, cookie bytea, device text) returns uuid language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare p uuid;
begin
  select person_id into p from review r where r.open and r.name = called and r.hash = sha256(convert_to(password, 'UTF8')) for share;       -- who closes it meanwhile comes before this or after it
  if p is null or not for_reviewers(p) then return null; end if;
  insert into credential (person_id, kind, name, hash) values (p, 'browser', device, cookie); return p;
end $$;
-- An account for reviewers that is closed, or has given its place to a new one. Nothing that anybody still has of it is worth anything, also what the closing did not find.
create function shut(who uuid) returns boolean language sql stable security definer set search_path = musagetes, pg_temp as $$
  select exists (select from person where id = who and issuer = 'review') and not (for_reviewers(who) and exists (select from review where person_id = who and open)) $$;

-- Who closes it and who is just getting a key there go one after the other, or a key that is made at that moment would outlive the closing. Everybody takes the locks in this order: the person, this row, then the keys.
create function hold_review(who uuid) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin if exists (select from person where id = who and issuer = 'review') then perform from review where person_id = who for share; end if; end $$;
-- What the program puts there itself, a code for an agent or for one more browser: not for somebody who was signed out while they asked.
create function not_when_shut() returns trigger language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin
  if not exists (select from review where person_id = new.person_id) then return new; end if;                    -- everybody else, and one that is only being made
  perform hold_review(new.person_id);
  if shut(new.person_id) or exists (select from credential where id = my_device() and revoked_at is not null) then perform refuse('signed out', 'MU403'); end if;
  return new;
end $$;
create trigger not_when_shut before insert on credential for each row execute function not_when_shut();
create trigger not_when_shut before insert on ticket for each row execute function not_when_shut();

-- For whoever runs the service, as the owner of the tables. What is null stays as it is. Every call ends for good all that is signed in there, each phone, agent and code, and the sound that is on its way.
-- fresh: another account takes the place, with what was used before: moved, not copied, for what goes with a person is added to the sum of the day.
create function review_put(fresh uuid default null, called text default null, password_hash bytea default null, opened boolean default null) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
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
create function review_state() returns jsonb language sql stable security definer set search_path = musagetes, pg_temp as $$
  select jsonb_build_object('left', (select coalesce(jsonb_agg(id order by id), '[]') from person where issuer = 'review' and id not in (select person_id from review))) || coalesce((select jsonb_build_object('person', person_id, 'made', for_reviewers(person_id), 'name', name, 'open', open,
      'logins', (select count(*) from credential c where c.person_id = r.person_id and revoked_at is null and kind <> 'link' and hash is not null),
      'sound', (select coalesce(sum(sound), 0) from used u where u.person_id = r.person_id and day > current_date - 30), 'sent', (select coalesce(sum(sent), 0) from used u where u.person_id = r.person_id and day > current_date - 30),
      'bytes', (select coalesce(sum(bytes), 0) from file f where f.person_id = r.person_id and (drop_at is null or drop_at > clock_timestamp()))) from review r), '{}') $$;

-- After every restore, by whichever way (step 010): the account in the copy may have been deleted since, and then its row here goes first, or nothing could be restored at all. One that is there still may stand open, with a password
-- that was changed since: it is shut, with all that was signed in there, and whoever runs the service opens it again.
alter function erase_again(jsonb) rename to erase_words;
create function erase_again(gone jsonb default '{}') returns jsonb language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare n jsonb;
begin
  delete from review where digest_of(person_id) in (select key from erased where what = 'person' union all select v->>1 from jsonb_array_elements(gone->'erased') v where v->>0 = 'person');
  n := erase_words(gone);
  update review set open = false; perform review_put() from review where for_reviewers(person_id);
  perform set_config('musagetes.person', '', true), set_config('musagetes.credential', '', true); return n;
end $$;
revoke all on function erase_again from public;
revoke all on function for_reviewers, review_open, review_in, shut, hold_review, not_when_shut, review_put, review_state from public; grant execute on function review_open, review_in to musagetes_app;

-- As in step 017, and not into an account that is shut. For everybody else nothing changes, also for the program before this step.
create or replace function sign_in(secret bytea) returns table (person_id uuid, credential_id text, kind text, signed_in_at timestamptz) language sql stable security definer set search_path = musagetes, pg_temp as $$
  select c.person_id, c.id, c.kind, c.signed_in_at from credential c where c.hash = sha256(secret) and c.kind <> 'link' and c.revoked_at is null and (c.expires_at is null or c.expires_at > clock_timestamp()) and not shut(c.person_id)
  union all select c.person_id, c.id, c.kind, c.signed_in_at from ticket t join credential c on c.person_id = t.person_id and c.id = t.credential_id
    where t.hash = sha256(secret) and t.kind = 'access' and t.expires_at > clock_timestamp() and c.revoked_at is null and not shut(c.person_id) $$;
create or replace function trade_code(code bytea, client text, redirect text, challenge text, access bytea, refresh bytea) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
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
create or replace function renew_keys(old bytea, client text, access bytea, refresh bytea) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare t ticket;
begin
  perform hold_review((select person_id from ticket where hash = sha256(old)));
  select * into t from ticket where hash = sha256(old) and kind = 'refresh' for update;
  if not found or shut(t.person_id) or t.asked->>'client' is distinct from client or t.expires_at <= clock_timestamp() or not exists (select from credential where id = t.credential_id and revoked_at is null) then return null; end if;
  if t.used_at < clock_timestamp() - interval '5 min' then perform lapse(t.person_id, t.credential_id); return null; end if;
  update ticket set used_at = coalesce(used_at, clock_timestamp()) where hash = t.hash;
  perform give_keys(t.person_id, t.credential_id, client, access, refresh); return t.credential_id;
end $$;
create or replace function redeem(link bytea, secret_hash bytea, called text) returns text language plpgsql security definer set search_path = musagetes, pg_temp as $$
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

-- As in step 020, and nothing for reviewers: they shall see the examples and not what concerns our own people.
create or replace view unopened with (security_invoker = true) as
  select p.id as person_id, n.id, n.title, n.at, p.created_at < n.at as there, m.told_at from announcement n cross join person p left join announced m on m.person_id = p.id and m.announcement_id = n.id
  where p.issuer is distinct from 'review' and m.opened_at is null and not exists (select from announcement x where x.instead = n.id) and (p.created_at < n.at or n.until is null or p.created_at < n.until);
