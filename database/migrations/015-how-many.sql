-- Whoever runs the service sees how many people came in and how much lies in storage: three numbers, and nothing about anybody.
create function how_many() returns table (people bigint, fresh bigint, stored bigint) language sql stable security definer set search_path = musagetes, pg_temp as     -- fresh: in the last hour. Who has left again is in neither
$$ select (select count(*) from person), (select count(*) from person where created_at > clock_timestamp() - interval '1 hour'), (select coalesce(sum(bytes), 0)::bigint from file) $$;
revoke all on function how_many from public; grant execute on function how_many to musagetes_app;
