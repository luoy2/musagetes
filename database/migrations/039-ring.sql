-- An agent that nothing wakes, such as a bot on somebody else's computers, says itself where a request begins a new turn of it. When an answer lies there and nobody waits for it, the service rings there. Nothing but that an answer is there goes out.
-- One row for each connection. The program before this step runs with it.
create table ring (
  credential_id text primary key references credential on delete cascade,
  person_id     uuid not null references person on delete cascade,
  hash          bytea not null,                                               -- of the keys that asked for it: with others, also after a restore, it is not theirs any more
  sealed        bytea not null,                                               -- where, and what we sign with. The database cannot read it
  slip          boolean not null default true,                                -- nobody has fetched yet what we sign with. Until then nothing rings
  told          text[] not null default '{}',                                 -- the letters it has been rung for and that nobody has fetched yet
  tries         int not null default 0,
  next_at       timestamptz not null default clock_timestamp(),
  over_at       timestamptz                                                   -- they said that it is not good any more
);
alter table ring enable row level security;
create policy own on ring using (person_id = (select me())) with check (person_id = (select me()));

create function put_ring(keyed timestamptz, closed bytea) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin
  perform still_connected(keyed); delete from ring where credential_id = my_device();
  insert into ring (credential_id, person_id, hash, sealed) select id, person_id, hash, closed from credential where id = my_device();
end $$;
-- What we sign with is given out once. `closed`: of this very one, and not of another that was made since.
create function take_ring(keyed timestamptz, closed bytea) returns bytea language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare b bytea;
begin
  perform still_connected(keyed); update ring set slip = false, next_at = clock_timestamp() where credential_id = my_device() and person_id = me() and slip and sha256(sealed) = closed returning sealed into b;
  if not found then perform refuse('this was fetched already', 'MU410'); end if;
  return b;
end $$;

-- Once a minute: where to ring now, and for which letters: as far back as `list_sent` goes. Whoever is stopped between ringing and writing it down rings once more: twice does no harm, and never would. Each is taken for a minute, so that of two services only one rings: what decides that stands where the row is locked, for only that is looked at again when another one had it.
create function due_rings() returns table (credential text, closed bytea, letters text[]) language sql security definer set search_path = musagetes, pg_temp as $$
  delete from ring r using credential c where c.id = r.credential_id and (c.revoked_at is not null or c.expires_at <= clock_timestamp() or c.hash is distinct from r.hash);
  with lie as (select s.computer_id as id, array_agg(m.id) as ids from ring r join session s on s.computer_id = r.credential_id join todo t on t.person_id = s.person_id and t.session = s.id join message m on m.todo_id = t.id and m.to_session = s.id
      where not r.slip and r.over_at is null and not shut(r.person_id) and m.by = 'person' and m.read_at is null and m.replaced_by is null and m.aside_at is null
        and coalesce(m.told_at, m.at) between clock_timestamp() - interval '30 days' and clock_timestamp() and (s.voice_until is null or s.voice_until < clock_timestamp()) group by 1),
    mine as (select r.credential_id, lie.ids from ring r join lie on lie.id = r.credential_id where not r.slip and r.over_at is null and r.next_at <= clock_timestamp() and not lie.ids <@ r.told order by r.next_at limit 40 for update of r skip locked)
  update ring r set next_at = clock_timestamp() + interval '1 minute' from mine where r.credential_id = mine.credential_id returning r.credential_id, r.sealed, mine.ids $$;
-- What came of it. After the first time it is tried three times more, after 1, 5 and 30 minutes; then these letters are left, and `list_sent` still has them.
create function rang(which text, closed bytea, letters text[], how text) returns void language sql security definer set search_path = musagetes, pg_temp as $$
  update ring set over_at = case when how = 'over' then clock_timestamp() end, told = case when how = 'heard' or tries >= 3 then letters else told end, tries = case when how = 'heard' or tries >= 3 then 0 else tries + 1 end,
    next_at = clock_timestamp() + case when how = 'heard' or tries >= 3 then interval '0' else make_interval(mins => (array[1, 5, 30])[tries + 1]) end
  where credential_id = which and sealed = closed and over_at is null $$;
-- The agent hears once that its ring is not good any more, and makes another if it wants to.
create function ring_over() returns boolean language sql security definer set search_path = musagetes, pg_temp as $$
  with x as (delete from ring where credential_id = my_device() and person_id = me() and over_at is not null returning 1) select exists (select from x) $$;
revoke all on function put_ring, take_ring, due_rings, rang, ring_over from public;
grant execute on function put_ring, take_ring, due_rings, rang, ring_over to musagetes_app;
