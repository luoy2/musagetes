-- An agent's program says that it needs its keys no more (RFC 7009). Its connection ends as when the service ends one: who signs that computer in again may say that it is the same, and then it has its questions and letters back.
-- token: either of its two keys, whichever it names. client: who asks, if it says so. That of another program ends nothing.
create function sign_out(token bytea, client text) returns void language plpgsql security definer set search_path = musagetes, pg_temp as $$
declare t ticket;
begin
  select * into t from ticket where hash = sha256(token) and kind in ('access', 'refresh');
  if not found then return; end if;
  perform hold_review(t.person_id); perform from credential where person_id = t.person_id and id = t.credential_id for update;
  perform from ticket where hash = t.hash and expires_at > clock_timestamp();          -- only now: they may have signed that computer in again meanwhile, and then this key is none of its keys any more
  if not found or client <> '' and not exists (select from ticket r where r.credential_id = t.credential_id and r.kind = 'refresh' and r.asked->>'client' = client) then return; end if;
  perform lapse(t.person_id, t.credential_id);
end $$;
revoke all on function sign_out from public;
grant execute on function sign_out to musagetes_app;
