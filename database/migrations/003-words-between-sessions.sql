-- What came up when sessions began to write to each other. Three functions anew; no table changes, and the program before this step runs with it.

-- The same request again is known before anything else is asked: whoever it went to may have lost the name since, and it has arrived all the same.
create or replace function agent_send(self text, whom_ text, words text, answers text default null, request text default null) returns table (id text, goes_to text, wakes boolean)
language plpgsql security definer set search_path = musagetes, pg_temp as $$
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

-- What a session wrote itself does not come to it as a colleague's word when it gets the name or the place: it stays with the one it was written to, and runs out there.
create or replace function pass_on(old text, new text, called text) returns void language sql set search_path = musagetes, pg_temp as $$
  update message set to_session = new, announce_at = greatest(clock_timestamp(), told_at), said = 0, given_to = case when handed_at is null then given_to else to_session end, handed_at = null
    where person_id = me() and case when called is null then to_session = old else to_name = called and to_session <> new end and not body ? 'moved_to' and from_session is distinct from new
      and read_at is null and replaced_by is null and aside_at is null and (expires_at is null or expires_at > clock_timestamp()) $$;

-- The one that asks stands first, however many there are.
create or replace function agent_sessions(self text, about_ text default null) returns table (id text, name text, client text, computer text, about text, this_one boolean, wakes boolean, seen_at timestamptz) language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_column
declare s text := my_session(self);
begin
  update session x set about = left(about_, 200), seen_at = clock_timestamp() where x.person_id = me() and x.id = s and about_ is not null;
  return query select x.id, x.name, split_part(x.host, ':', 1), c.name, x.about, x.id = s, coalesce(x.voice_until > clock_timestamp(), false), x.seen_at
    from session x left join credential c on c.id = x.computer_id where x.person_id = me() and (x.id = s or x.heir is null and (x.name is not null or x.seen_at > clock_timestamp() - interval '7 days')) order by x.id = s desc, x.name nulls last, x.seen_at desc limit 100;
end $$;
