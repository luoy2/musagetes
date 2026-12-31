-- The number that the account service (Supabase Auth, in this same database) has for this person. Here nobody is known by it: that two had the same mail address, one after the other, does not make them one person.
-- No reference to its table: a backup may hold somebody who was deleted since, and then nothing could be restored.
-- That service is this product's own. Were it shared with another one, whoever goes here could not sign in there any more: then this has to change first.
-- auth_asked: that service was asked about them, and may have something of them even if the answer never came. Of anybody else nothing there is ours, and nothing is touched.
alter table person add column auth_user uuid unique, add column auth_asked timestamptz;
-- Accounts that went here and have to go there, from that moment on. It is done more than once, for a day: an answer can come after the account has gone.
create table auth_due (subject text primary key, at timestamptz not null default clock_timestamp());
alter table auth_due enable row level security;

-- Before that service is asked. What was due from an earlier account of the same person is off, for from now on it is theirs again. False: they are gone meanwhile, and nothing is asked.
create function ask_auth() returns boolean language sql security definer set search_path = musagetes, pg_temp as $$
  with x as (update person set auth_asked = clock_timestamp() where id = me() and issuer = 'https://accounts.google.com' returning subject), off as (delete from auth_due d using x where d.subject = x.subject) select exists (select from x) $$;
-- The number is kept when nobody else hangs on it, and then it stays, but for one that is not there any more. True: it stands.
create function keep_auth_user(u uuid) returns boolean language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare alone boolean;
begin
  execute 'select from auth.users where id = $1 for update' using u;          -- whoever joins it or goes from it comes before or after
  execute 'select count(*) = 1 and bool_and(i.provider = ''google'' and i.provider_id = p.subject) from auth.identities i, musagetes.person p where i.user_id = $1 and p.id = $2 and p.issuer = ''https://accounts.google.com''' into alone using u, me();
  if alone then execute 'update musagetes.person p set auth_user = $1 where p.id = $2 and (p.auth_user is null or not exists (select from auth.users x where x.id = p.auth_user))' using u, me(); end if;
  return alone and exists (select from person where id = me() and auth_user = u);
exception when unique_violation then return false; end $$;

-- What that service keeps of this account, for them to take along. Null where it never was asked.
create function auth_data() returns jsonb language plpgsql stable security definer set search_path = musagetes, pg_temp as $$
declare d jsonb;
begin
  if not exists (select from person where id = me() and auth_asked is not null) or to_regclass('auth.identities') is null then return null; end if;
  execute $q$select jsonb_strip_nulls(jsonb_build_object('email', i.identity_data->>'email', 'name', i.identity_data->>'full_name', 'picture', i.identity_data->>'avatar_url', 'signed_in', i.last_sign_in_at)) from auth.identities i join musagetes.person p on i.provider = 'google' and i.provider_id = p.subject
    where p.id = musagetes.me() and p.issuer = 'https://accounts.google.com' limit 1$q$ into d; return d;
end $$;

-- Whoever goes here has to go there: by their button, or once more after a restore. It is only written down, so that nothing over there can hold them up here.
create function auth_is_due() returns trigger language plpgsql security definer set search_path = musagetes, pg_temp as $$
begin insert into auth_due values (old.subject) on conflict (subject) do update set at = excluded.at; return null; end $$;
create trigger auth_is_due after delete on person for each row when (old.auth_asked is not null) execute function auth_is_due();
create function auth_dues() returns setof text language sql stable security definer set search_path = musagetes, pg_temp as $$ select subject from auth_due where at <= clock_timestamp() $$;
-- One of them. The account goes there, and its user when no other account hangs on it; when one does, that user is left with what that one said and nothing of who went.
create function clear_auth(s text) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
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

-- As in step 033, and new: of whom that service was asked, and who is still due there.
create or replace function erased_here() returns jsonb language sql stable set search_path = musagetes, pg_temp as $$
  select erased_words() || jsonb_build_object('auth', jsonb_build_object('asked', (select coalesce(jsonb_agg(subject), '[]') from person where auth_asked is not null), 'due', (select coalesce(jsonb_object_agg(subject, at), '{}') from auth_due)),
    'numbers', (select coalesce(jsonb_agg(id), '[]') from number where gone_at is not null),
    'sentences', (select coalesce(jsonb_agg(id), '[]') from sentence where todo_id is not null or coalesce(out_at, read_at) is not null),
    'reports', (select coalesce(jsonb_agg(id), '[]') from (select key from erased where what = 'todo' union select id from todo where drop_at is not null) x (id))) $$;
-- As in step 033, and new: both are written down again. Somebody may have been asked about, or have gone, only after the backup was made.
create or replace function erase_again(gone jsonb default '{}') returns jsonb language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare n jsonb; k int;
begin
  delete from review where digest_of(person_id) in (select key from erased where what = 'person' union all select v->>1 from jsonb_array_elements(gone->'erased') v where v->>0 = 'person');
  update person set auth_asked = clock_timestamp() where auth_asked is null and issuer = 'https://accounts.google.com' and subject in (select jsonb_array_elements_text(gone->'auth'->'asked'));          -- before anybody goes: whoever does is written down then
  n := erase_words(gone);
  insert into auth_due select key, value::timestamptz from jsonb_each_text(gone->'auth'->'due') on conflict (subject) do update set at = excluded.at;          -- as it stood before the restore, not as in the backup
  insert into auth_due select x, clock_timestamp() + interval '7 days' from jsonb_array_elements_text(gone->'auth'->'asked') x where not exists (select from person p where p.subject = x and p.issuer = 'https://accounts.google.com') on conflict (subject) do update set at = excluded.at;          -- who came only after the backup: they may come back, or this restore may be taken back
  insert into erased select 'number', v from jsonb_array_elements_text(gone->'numbers') v on conflict do nothing; delete from number where id in (select key from erased where what = 'number');
  delete from sentence where id in (select key from erased where what = 'sentence');
  delete from sentence where todo_id is null and id in (select jsonb_array_elements_text(gone->'sentences')); get diagnostics k = row_count; n := n || jsonb_build_object('said to any agent', k);
  update review set open = false; perform review_put() from review where for_reviewers(person_id);
  perform set_config('musagetes.person', '', true), set_config('musagetes.credential', '', true); return n;
end $$;
revoke all on function ask_auth, keep_auth_user, auth_data, auth_is_due, auth_dues, clear_auth from public;
grant execute on function ask_auth, keep_auth_user, auth_data, auth_dues, clear_auth to musagetes_app;
