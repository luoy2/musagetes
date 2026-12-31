"""Takes each repair of the second review out of the database, one at a time, and runs the part that must notice. usage: without.py [word in a name]
A check that still passes without its repair would prove nothing. A part that breaks off with an error has noticed too. Eight side by side; about a minute.
A migration may write a function anew. What stood in it before does nothing any more, so a repair is taken out of the last definition, and one that is not found there is a failure.
without.py places: only looks whether each repair is found, at once and without a database. check.sh does that every time."""
import os, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE.parents[1] / "server"))
import postgres
FILES = [HERE.parent / "schema.sql", *postgres.steps()]; SQL = [f.read_text() for f in FILES]
FUNCTION = re.compile(r"^create (?:or replace )?function (\w+)\(.*?\$\$.*?\$\$", re.S | re.M)
OVER = [[m.span() for m in FUNCTION.finditer(s) if any(re.search(rf"^create (?:or replace )?function {m[1]}\(", later, re.M) for later in SQL[n + 1:])] for n, s in enumerate(SQL)]           # written anew further on
def places(text):
    """Where it stands and counts: [(number of the file, position)]."""
    return [(n, m.start()) for n, s in enumerate(SQL) for m in re.finditer(re.escape(text), s) if not any(a <= m.start() < b for a, b in OVER[n])]
def cut(cuts):
    """The files without the repair, or what is wrong."""
    at = [(places(a), a, b) for a, b in cuts]
    for p, a, _ in at:
        if len(p) != 1: return None, f"not one place that counts but {len(p)}: {a[:60]}"
    out = list(SQL)
    for [(n, i)], a, b in sorted(at, key=lambda x: x[0], reverse=True): out[n] = out[n][:i] + b + out[n][i + len(a):]
    return out, None
# name, part, the check that must fail (its beginning), [(what is there, what was there)]
W = [
 ("withdrawal handed on", "letters", "AN APPROVAL IS TAKEN BACK", [("where id = any (old) and read_at is null order by act desc loop", "where false loop")]),
 ("a remark takes the letter's place", "letters", "A REMARK ADDED", [("  if cause is null and d.kind <> 'questions' and exists", "  if false and exists")]),
 ("title cut", "letters", "A TITLE OF ANY LENGTH", [("left(btrim(coalesce(title, ''), E' \\t\\r\\n'), 1000);", "coalesce(title, '');"), ("title       text not null check (length(title) between 1 and 1000),         --", "title       text not null check (title <> ''),   --")]),
 ("one bad letter is parked", "letters", "ONE LETTER CANNOT LEAVE", [("exception when data_exception or integrity_constraint_violation then", "exception when division_by_zero then")]),
 ("empty first line", "letters", "TEXT THAT BEGINS WITH EMPTY LINES", [("btrim(coalesce(words, ''), E' \\t\\r\\n')", "btrim(coalesce(words, ''))")]),
 ("two taps in one phone", "letters", "TWO TAPS ON ONE ROW", [("if found and i.seq > seen and (select credential_id from act where person_id = me() and seq = i.seq) is distinct from my_device() then", "if found and i.seq > seen then")]),
 ("a page that was shown", "letters", "A PAGE THAT WAS SHOWN", [("  update todo set notify_at = null where id = t and page = seen_page;\n", "")]),
 ("a quiet session keeps its questions", "mesh", "A CODEX SESSION THAT WAITS", [("if o.seen_at < clock_timestamp() - interval '1 day' then perform succeed", "if true then perform succeed")]),
 ("a quiet session keeps its mail", "mesh", "the session that was only away", [("if o.seen_at < clock_timestamp() - interval '1 day' then perform succeed", "if true then perform succeed")]),
 ("one name", "mesh", "ONE SESSION, ONE NAME", [("if exists (select from session where person_id = me() and id = s and name is not null) then perform refuse('this session has a name already: give it away or drop it first'); end if;", "")]),
 ("reserved names", "mesh", "no session can be called", [("name not in ('person', 'service')", "name <> 'person'")]),
 ("an old list", "mesh", "AN OLD LIST ON THE PHONE", [("case when n = old then new else coalesce(n, new) end", "new")]),
 ("the same request when the name is gone", "mesh", "THE NAME IS GONE", [("  if request is not null then\n    select * into old from message x", "  if answers is null and whom(whom_) is null then perform refuse('nobody', 'MU404'); end if;\n  if request is not null then\n    select * into old from message x")]),
 ("one's own words", "mesh", "ONE'S OWN WORDS", [(" and from_session is distinct from new", "")]),
 ("who asks stands first", "mesh", "WHO ASKS STANDS FIRST", [("order by x.id = s desc, x.name", "order by x.name")]),
 ("handed out already", "mesh", "IT HAD BEEN HANDED OUT", [("given_to = case when handed_at is null then given_to else to_session end, ", "")]),
 ("two receivers", "mesh", "ONE REQUEST ID FOR TWO", [(" or old.to_name is distinct from whom_ then", " then")]),
 ("answers are seen", "mesh", "TEN ANSWERS TO THE PERSON", [("  update message set read_at = clock_timestamp(), announce_at = null where id = any (words) and to_session is null and read_at is null;\nend", "end")]),
 ("one asker", "mesh", "one of them starts again", [("is distinct from v or take and not many) into", "is distinct from v) into")]),
 ("a dead tick", "mesh", "NO TICK RUNS", [("where warn_at <= clock_timestamp() and what in", "where who is null and warn_at <= clock_timestamp() and what in")]),
 ("an approval becomes words", "letters", "AN APPROVAL THAT WAS SENT IS CHANGED", [(" and (v->>'kind' <> 'note' or i.sent is null and i.stands is null) then", " then")]),
 ("a model's sentence is marked", "sound", "ROWS NOBODY HAS READ", [(" and coalesce(stands->>'summary', '') = ''),", "),")]),
 ("a model's sentence needs the words", "sound", "A MODEL'S SENTENCE", [("check (not stands ? 'by_model' or", "check (true or")]),
 ("a second reading", "sound", "A LATE PIECE CHANGES A SENTENCE", [(" or filled && numrange(q.a, q.b) and not coalesce(said_before(r, q.a, q.b, w->>'text'), false)", "")]),
 ("late seconds must be named", "sound", "sound that fills a hole", [("if filled is null and lower(read - d.used) < upper(d.used) then", "if false then")]),
 ("opened again for named pieces", "sound", "the page was closed, the words are there", [(" or pieces > coalesce(d.expected, 0) and not int4multirange(int4range(0, pieces)) <@ known", "")]),
 ("the number stays", "sound", "the clock does not forget", [("expected = greatest(expected, pieces)", "expected = pieces")]),
 ("silence with holes", "sound", "nothing of the sound ever came", [("r.status in ('heard', 'silent'))", "r.status = 'heard')")]),
 ("silence told once", "sound", "nothing of the sound ever came", [("and status in ('heard', 'silent');      --", "and status = 'heard';      --")]),
 ("sound kept in a phone", "sound", "A PHONE THAT HELD THE SOUND", [("and todo_id is null;                --", "and (todo_id is null or status = 'recording' and work_at is null and not exists (select from piece where recording_id = recording.id));   --")]),
 ("late words dropped", "sound", "LATE WORDS ARE DROPPED", [("status = case when exists (select from item where recording_id = r.id and sent is not null) then 'sent' else 'discarded' end\n", "status = 'discarded'\n")]),
 ("heard hints outlive the purge", "sound", "LATE WORDS ARE DROPPED", [("and not (read_at is not null and body ? 'live'", "and not (false and body ? 'live'")]),
 ("the file after the words", "sound", "THE WORKER DIES BETWEEN", [("if to_file(r) then update recording set work_at = clock_timestamp() + interval '15 s', tail = '' where id = r; ", "if false then update recording set tail = '' where id = r; ")]),
 ("only what was heard goes into the file", "sound", "A PIECE THAT COMES BETWEEN", [("if not int4range(d.filed, upto) <@ d.used then perform refuse('nobody has listened to it yet', 'MU400'); end if;", "")]),
 ("a failure has listened to nothing", "sound", "NOBODY HAS UNDERSTOOD IT", [("set status = 'failed', sound_by = null, error = a.body->>'error' where", "set status = 'failed', sound_by = null, error = a.body->>'error', used = (a.body->>'used')::int4multirange where")]),
 ("words heard over a hole", "sound", "THE PIECE COMES", [("if n < d.passed and d.status in ('stopped', 'failed') then", "if false then")]),
 ("only what is here was listened to", "sound", "nobody can have listened", [("  if not read <@ s.have then perform refuse('nobody can have listened to what is not here', 'MU400'); end if;\n", "")]),
 ("a piece before the thirty days end", "sound", "THE THIRTY DAYS ARE OVER", [("(d.sound_by is not null or d.work_at is not null) and not (select have <@ tried(d) from sound_of(x))", "false")]),
 ("a piece after the thirty days", "sound", "A PIECE AFTER THE THIRTY DAYS", [("  if d.sound_gone and d.status <> 'discarded' and d.todo_id is not null and not tried(d) @> n then perform refuse('too late', 'MU410'); end if;", "")]),
 ("what came after three failures", "sound", "FAILED THREE TIMES", [("not (select have <@ tried(d) from sound_of(x))", "d.status <> 'failed' and not (select have <@ tried(d) from sound_of(x))")]),
 ("a new piece has three tries", "sound", "A PIECE BETWEEN THE THIRD", [("tries = case when status = 'stopped' then 0 else tries end", "tries = tries")]),
 ("words over an approval given again", "sound", "WORDS OVER AN APPROVAL", [(" union select s.person_id, s.todo_id, s.recording_id from stale(who) s", "")]),
 ("what a letter had is no waste", "sound", "what a letter had stays", [("where l.todo_id = w.todo_id and l.kind = 'left'", "where false and l.kind = 'left'")]),
 ("a moved row still quotes", "sound", "A ROW THAT WAS ONLY MOVED", [("and q.quotes and q.stood)", "and false)")]),
 ("other words leave the sound", "sound", "SPOKEN WORDS IN OTHER WORDS", [("if d.sound_gone or not d.wipe and ids = '{}' and struck is null then continue; end if;", "if d.sound_gone then continue; end if;")]),
 ("shared out seconds", "sound", "SECONDS THAT WERE ONLY SHARED OUT", [("    if not sure then update recording set uncut = true where id = d.id; continue; end if;\n", "")]),
 ("struck seconds", "sound", "A STRUCK SENTENCE", [("jsonb_array_elements(coalesce(said->'spans', jsonb_build_array(jsonb_build_array(said->'start', said->'end'))))", "jsonb_array_elements(jsonb_build_array(jsonb_build_array(said->'start', said->'end')))")]),
 ("no word after the words", "sound", "from then on it can add no word", [("todo_id is not null and status in ('recording', 'stopped') for no key update", "todo_id is not null for no key update")]),
 ("pause after a failure", "sound", "the speech service is down", [("else (array[interval '5 s', '20 s', '60 s'])[least(tries, 2) + 1] end", "else interval '0' end")]),
 ("a renewed computer", "people", "A NEW LOGIN ON THE SAME", [("where id = c.renews and kind = 'computer' and coalesce(revoked_at, signed_in_at) <= c.created_at and signed_in_at <= c.created_at returning id into c.id;", "where false returning id into c.id;")]),
 # Not noticed any more, and no hole: since step 013 credential_one_phone, one address for everybody together, refuses the same thing before this older rule is asked.
 ("one push address once", "people", "one push address in two", [(", unique (person_id, push_id),", ",")]),
 ("a hanging program", "people", "A PROGRAM THAT WENT SILENT", [("idle_in_transaction_session_timeout = '5s'", "idle_in_transaction_session_timeout = '9s'")]),
]
def one(x):
    name, part, must, cuts = x; out, why = cut(cuts)
    if why or ONLY_PLACES: return name, why
    with tempfile.TemporaryDirectory() as t:
        for f, s in zip(FILES, out): (Path(t) / f.name).write_text(s)
        r = subprocess.run([str(HERE / "run.sh"), part], env={**os.environ, "SCHEMA": f"{t}/schema.sql", "MIGRATIONS": t, "OUT": "/dev/null"}, capture_output=True, text=True).stdout
    if "schema.sql loaded" not in r: return name, "the schema did not load: " + r[-200:]
    failed = [l[5:] for l in r.splitlines() if l.startswith("FAIL")]; crash = "PART FAILED" in r and not re.search(r"\d+ passed, \d+ failed\n", r)
    return name, None if crash or any(l.startswith(must) for l in failed) else f"NOT NOTICED by '{must}'; failed: {[l[:60] for l in failed]}"
ONLY_PLACES = sys.argv[1:] == ["places"]; todo = [x for x in W if len(sys.argv) < 2 or ONLY_PLACES or sys.argv[1] in x[0]]; bad = 0
if not todo: sys.exit("no repair of that name")
with ThreadPoolExecutor(8) as ex:
    for name, why in ex.map(one, todo): bad += bool(why); print("FAIL" if why else "ok  ", "without:", name, f"[{why}]" if why else "", flush=True)
print(f"\n{len(todo) - bad} of {len(todo)} repairs are {'found where they count' if ONLY_PLACES else 'missed when they are taken out'}"); sys.exit(bool(bad))
