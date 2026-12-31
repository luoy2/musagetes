-- One push address belongs to one person: whoever signed in on a phone last. Without this the person before went on being told there what is theirs, on a screen that is somebody else's now.
-- The program before this step runs with it: the database itself takes the address off the others.
-- Where two register the same phone at once, one of them by the program before, or where two phones change persons at the same moment, Postgres may refuse one of them (40P01, a 503 for the app).
-- Nothing is half written then and nobody is told what is not theirs; that phone registers when the app is opened again.
lock table credential in share row exclusive mode;                            -- nobody registers a phone between the clearing and the index
-- Where two have the same one, nothing here says who was the last, not even that one of them has signed out: the other may be the one from before. Neither keeps it, whoever is signed in stays so, and the app registers again when it is opened.
-- Who has signed out alone needs none either.
update credential set push = null, push_id = null, push_host = null where push_id is not null and (revoked_at is not null or push_id in (select push_id from credential where push_id is not null group by push_id having count(*) > 1));
create unique index credential_one_phone on credential (push_id) where push_id is not null;

create function one_phone(i bytea) returns void language sql set search_path = musagetes, pg_temp as     -- who registers the same phone at the same moment waits here, before any row is held
$$ select pg_advisory_xact_lock(hashtextextended(encode(i, 'hex'), 0)) $$;
create function take_phone() returns trigger language plpgsql security definer set search_path = musagetes, pg_temp as $$ begin
  if tg_op = 'UPDATE' and new.push_id is not distinct from old.push_id then
    if old.push_id is null then new.push := null; end if;                     -- the program from before this step has read that the phone is here, somebody else took it over, and now it writes new keys: there is nothing left to renew
    return new; end if;
  if new.push_id is null then return new; end if;                             -- the rules of the table say what comes of it
  perform one_phone(new.push_id);
  update credential set push = null, push_id = null, push_host = null where push_id = new.push_id and person_id <> new.person_id; return new; end $$;
create trigger take_phone before insert or update of push, push_id on credential for each row when (new.push is not null or new.push_id is not null) execute function take_phone();
revoke all on function one_phone, take_phone from public; grant execute on function one_phone to musagetes_app;
