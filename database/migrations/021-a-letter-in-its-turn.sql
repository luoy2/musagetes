-- An id never leads to the next letter before the minute of that one is over: until then the person can take it back.
-- It leads to the newest one whose turn has come. A letter that nobody has read and that was taken back, or that another has replaced, is not given any more: the other says all that still stands.
-- No id: all that is unread. `due`, which is no id: only what is unread and whose minute is over, for a session that looks by itself while it works. A service from before finds no letter of that name and gives none.
-- `=` before an id: this very letter and none that came after it, for a task that has ended and says the same for ever.
create or replace function agent_read(self text, which text default null) returns table (id text, from_person boolean, sender text, title text, at timestamptz, body jsonb, answers text, instead_of text, files jsonb, given_to text) language plpgsql security definer set search_path = musagetes, pg_temp as $$
#variable_conflict use_column
declare s text; just_this boolean := coalesce(which like '=%', false);
begin
  perform hold_me(); s := my_session(self); which := ltrim(which, '=');
  return query with recursive chain as (select l.id, l.replaced_by, 0 as n from message l where l.person_id = me() and l.id = which
      union all select l.id, l.replaced_by, c.n + 1 from chain c join message l on l.id = c.replaced_by and l.person_id = me() where not just_this),
    m as (update message l set handed_at = clock_timestamp() where l.person_id = me() and l.to_session = s and l.by <> 'service'
      and case when which is null or which = 'due' then (which is null or l.told_at is null or l.told_at <= clock_timestamp()) and l.read_at is null and l.replaced_by is null and l.aside_at is null and (l.expires_at is null or l.expires_at > clock_timestamp())
        else l.id = (select c.id from chain c join message x on x.id = c.id where (c.n = 0 or x.told_at is null or x.told_at <= clock_timestamp()) and (x.read_at is not null or x.replaced_by is null and x.aside_at is null) order by c.n desc limit 1) end returning l.*)
    select m.id, m.by = 'person', coalesce(f.name, f.id, 'person'), m.title, m.at, m.body, m.reply_to, case when m.id <> which and which <> 'due' then which end,
      (select jsonb_agg(f) from (select jsonb_build_object('what', 'report', 'key', t.file, 'sha256', t.sha256) from todo t where t.id = m.todo_id and t.file is not null union all
        select jsonb_build_object('what', 'film', 'key', x.film, 'recording', x.id) from recording x where x.todo_id = m.todo_id and x.film is not null and exists (select from item i where i.recording_id = x.id and i.letter_id = m.id)) l (f)), m.given_to from m left join session f on f.person_id = me() and f.id = m.from_session order by m.by desc, m.at;
end $$;
