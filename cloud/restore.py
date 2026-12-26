"""Back to a nightly dump, inside the cloud: nothing of anybody comes to the computer from which it is asked for. restore.sh starts it as the task musagetes-restore.
  restore.py list                  the dumps in the bucket, newest first, each by its time (UTC). `before`: what was in use until a restore took its place
  restore.py try [TIME]            a rehearsal: the dump is read in, looked at and taken back, all in one transaction. The service runs on
  restore.py now TIME [anyway]     what is in use goes into the bucket, and the dump takes its place. The way back is `now` with the time it prints
  restore.py start [anyway]        goes on after a `now` that was cut off: the login goes, newer steps, files, and when all is there the service may log in
What was deleted for good after the dump was made is deleted from it again, before the service may log in: the database that goes says what that is (backend/migrations/010).
`anyway`: also when files are lost for good, when there is nobody in it, or when nobody can say any more what was deleted since.
There is one database in use at any moment. `now` first takes the login away from the service, and everything up to the new data is one transaction over the connection that holds the lock:
whatever breaks before its end leaves the database as it was, and after it the new one is in use. While the login is away, something is left to do, and `start` does it.
It ends with 0: done; after `now` and `start` the service may log in. 4: refused or failed; the database is as it was, and so is the login, which was there. Anything else: nobody may start the service because of it.
It prints times, numbers and kinds of errors, never the text of one: that can hold what somebody wrote."""
import functools, hashlib, os, re, secrets, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
import files, postgres
from config import database

LOCK, BEFORE = 7220174310923501, "backup/before/"
WRONG, HALF, AS_IT_WAS, BUSY = 2, 3, 4, 5
code, at = 1, "the beginning"                                                   # what it would end with now, and where it is
class Stop(Exception): pass
def step(what): global at; at = what
def ends(n): global code; code = n
def stamp(t): return time.strftime("%Y%m%d_%H%M%S", t)
def one(c, q, *a): return c.execute(q, a or None).fetchone()[0]

# ---------- the bucket ----------
def bucket():
    b = files.place()
    if not b: raise Stop("no bucket in the settings")
    return files.client(b.get("region"), b.get("endpoint"), 20, 2), b["bucket"], b.get("prefix", "")
def versions(under=""):
    """Everything that lies in the bucket, also what was written over or deleted: (key, version, when, size, whether it is the one in use)."""
    s3, b, p = bucket()
    for page in s3.get_paginator("list_object_versions").paginate(Bucket=b, Prefix=p + under):
        for v in page.get("Versions", []): yield v["Key"][len(p):], v["VersionId"], v["LastModified"], v["Size"], v["IsLatest"]
def dumps():
    """{time: (key, version, length)}. What a restore saved counts only with its mark, which is written when all of it is there: so the dump goes first of all that when its days are over."""
    all_ = list(versions("backup/")); whole = {k for k, *_ in all_ if k.endswith(".whole")}
    return dict(sorted(((stamp(w.utctimetuple()), (k, v, n)) for k, v, w, n, _ in all_ if k.endswith(".dump") and (not k.startswith(BEFORE) or k.removesuffix("dump") + "whole" in whole)), reverse=True))
def fetch(key, version, to):
    s3, b, p = bucket()
    with open(to, "wb") as f:
        for piece in s3.get_object(Bucket=b, Key=p + key, VersionId=version)["Body"].iter_chunks(1 << 20): f.write(piece)
def named(c):
    """The files in use, as the tables have them: {key: (length, digest)}, None where it is not known. It may be a damaged database that is asked."""
    has = lambda t: one(c, "select to_regclass(%s) is not null", "musagetes." + t)
    if not has("file"): return {}
    return {k: (n, d) for k, n, d in c.execute(f"select key, nullif((to_jsonb(f) ->> 'bytes')::bigint, 0), {'(select sha256 from musagetes.todo where file = f.key)' if has('todo') else 'null'} from musagetes.file f where drop_at is null")}
@functools.cache                                                                # a version never changes
def digest(k, v): s3, b, p = bucket(); return hashlib.sha256(s3.get_object(Bucket=b, Key=p + k, VersionId=v)["Body"].read()).hexdigest()
def find(want):
    """Where each of these files lies: {key: (key in the bucket, version, length, whether it is in its place)}. First what is in its place, then the newest version from before (they are kept for seven days),
    then what any restore has saved. The length has to be right, and the digest that the tables have of a report; nothing that is kept here is empty. What is in none of them is lost."""
    some = {}
    for k, v, w, n, now in versions():
        key = re.sub(f"^{BEFORE}[^/]+/", "", k)
        if key in want and n and want[key][0] in (None, n): some.setdefault(key, []).append((now and k == key, k == key, w, k, v, n))
    def best(key): return key, next(((k, v, n, here) for here, _, _, k, v, n in sorted(some[key], reverse=True) if not want[key][1] or digest(k, v) == want[key][1]), None)
    with ThreadPoolExecutor(8) as x: return {key: way for key, way in x.map(best, some) if way}
def copy(c, some):
    """(key, version, to), inside the bucket, eight at a time. Without its connection it does not hold the lock any more, and somebody else may be at it: then it ends at once and waits for no answer."""
    s3, b, p = bucket(); x = ThreadPoolExecutor(8)
    try:
        left = {x.submit(s3.copy_object, Bucket=b, Key=p + to, CopySource={"Bucket": b, "Key": p + k, "VersionId": v}) for k, v, to in some}
        while left:
            done, left = wait(left, .5); c.execute("select 1")
            for d in done: d.result()
    finally: x.shutdown(wait=not c.closed, cancel_futures=True)

# ---------- dumps ----------
def tool(what, *a):
    """pg_dump or pg_restore. What it says stays here."""
    d = conninfo_to_dict(postgres.owner(database())); key = d.pop("password", None)
    r = subprocess.run([what, *map(str, a), *(["-d", make_conninfo(**d)] if what == "pg_dump" else [])], capture_output=True, text=True, env={**os.environ, **({"PGPASSWORD": key} if key else {})})
    if r.returncode: raise Stop(f"{what} failed")
    return r.stdout
def unfold(f):
    """All of a dump as SQL, in a file beside it: only what can be read to its end is one. The schema itself is left out, see `fill`."""
    toc, out = Path(f"{f}.list"), Path(f"{f}.sql")
    toc.write_text("".join(l for l in tool("pg_restore", "-l", f).splitlines(True) if " SCHEMA - musagetes " not in l or " ACL " in l or " COMMENT " in l)); tool("pg_restore", "-L", toc, "-f", out, f); return out
def take(when, t):
    step("fetching the dump"); all_ = dumps(); when = when or next(iter(all_), None)
    if when not in all_: raise Stop(f"no dump of {when}. `list` names them" if when else "no dump in the bucket")
    fetch(*all_[when][:2], t / "dump"); print("dump of", when, flush=True); step("reading the dump to its end"); return unfold(t / "dump")
def save(c, t):
    """What is in use, into the bucket, and every file of it that can still be found, in a folder beside it: so nothing that happens to a file later touches the way back.
    It counts only once it was fetched from there again, is the same, and could be read to its end, and each file has its length."""
    step("saving what is in use"); f, back, sum_ = t / "now", t / "back", lambda p: hashlib.file_digest(open(p, "rb"), "sha256").digest()
    tool("pg_dump", "-Fc", "-n", "musagetes", "-f", f); key = f"{BEFORE}{stamp(time.gmtime())}-{secrets.token_hex(4)}.dump"; s3, b, p = bucket()
    with open(f, "rb") as d: version = s3.put_object(Bucket=b, Key=p + key, Body=d)["VersionId"]
    step("reading again what was saved"); fetch(key, version, back)
    if back.stat().st_size != f.stat().st_size or sum_(back) != sum_(f): raise Stop("the bucket gave something else back")
    unfold(back); step("saving its files"); folder, want = key.removesuffix(".dump") + "/", named(c); found = find(want); copy(c, [(k, v, folder + key) for key, (k, v, _, _) in found.items()])
    if {k: n for k, _, _, n, now in versions(folder) if now} != {folder + key: n for key, (_, _, n, _) in found.items()}: raise Stop("not every file was saved as it is")
    s3.put_object(Bucket=b, Key=p + key.removesuffix("dump") + "whole", Body=b"")
    print(f"{len(found)} files saved with what was in use, {len(want) - len(found)} were lost before", flush=True); return next(when for when, (k, v, _) in dumps().items() if (k, v) == (key, version))

# ---------- the database ----------
def there(c): return bool(one(c, "select count(*) from pg_namespace where nspname = 'musagetes'"))
def may(c): return bool(one(c, "select bool_and(rolcanlogin) from pg_roles where rolname = 'musagetes_app'"))
def clean(c): c.execute("reset all; set statement_timeout = 0; set lock_timeout = 0; set transaction_timeout = 0; set idle_in_transaction_session_timeout = 0")          # a hosted database may set limits of its own
def feed(c, f):
    """The SQL of a dump: statements, and rows after each COPY. It begins with settings of its own, which do not stay: under one of them the service could read nothing."""
    with open(f, "rb") as lines:
        some = []
        for l in lines:
            if l.startswith((b"\\restrict ", b"\\unrestrict ")): continue           # meant for psql
            if not (l.startswith(b"COPY ") and l.endswith(b" FROM stdin;\n")): some.append(l); continue
            c.execute(b"".join(some)); some = []
            with c.cursor().copy(l) as rows:
                for l in lines:
                    if l == b"\\.\n": break
                    rows.write(l)
        c.execute(b"".join(some)); clean(c)
def newer(c):
    """The steps that this program knows and the data has not seen."""
    step("the steps that are newer than the data"); v = postgres.version(c)
    for f in postgres.steps():
        if v is not None and f.stem > v: c.execute(f"set local search_path = musagetes, pg_temp;\n{f.read_text()}\n; comment on schema musagetes is '{f.stem}'")
def check(c, anyway):
    """Every table that the scripts make, the rows that have to be there, what the service does first of all, somebody in it, and no file lost. It returns the files that are to be fetched."""
    step("looking whether all is there"); has = {r[0] for r in c.execute("select tablename from pg_tables where schemaname = 'musagetes'")}
    if gone := {t for f in (postgres.HERE / "backend/schema.sql", *postgres.steps()) for t in re.findall(r"^create table (\w+)", f.read_text(), re.M)} - has: raise Stop(f"{len(gone)} tables are missing in it")
    if one(c, "select count(*) from musagetes.health where what in ('tick', 'backup')") != 2: raise Stop("the rows of `health` are missing in it")
    step("looking whether the service can use it")
    with c.transaction(force_rollback=True): c.execute("set local role musagetes_app; set local search_path = musagetes; select begin_as(null, null); select measured('{}')")
    step("counting")
    n = c.execute("select (select count(*) from musagetes.person), (select count(*) from musagetes.todo), (select count(*) from musagetes.message where by = 'person'), (select count(*) from musagetes.recording)").fetchone(); want = named(c); found = find(want); old = [(k, v, key) for key, (k, v, _, here) in found.items() if not here]; lost = len(want) - len(found)
    print(f"{n[0]} people, {n[1]} questions and reports, {n[2]} letters, {n[3]} recordings; step {postgres.version(c)}\n{len(want)} files: {len(found) - len(old)} there, {len(old)} to be fetched, {lost} lost", flush=True)
    if not n[0] and not anyway: raise Stop("nobody is in it. To go on: `anyway`")
    if lost and not anyway: raise Stop(f"{lost} files are lost for good. To go on without them: `anyway`")
    return old
def erased(c):
    """What was deleted for good in the database that is in use, so that a dump does not bring it back. None: it cannot be read there."""
    step("reading what was deleted since")
    try:
        with c.transaction(): c.execute("set local search_path = musagetes, pg_temp"); return one(c, "select musagetes.erased_here()::text")
    except psycopg.DatabaseError as e:
        if c.closed: raise
        print("WHAT WAS DELETED SINCE THE DUMP CANNOT BE READ in what is in use:", getattr(e, "sqlstate", None) or type(e).__name__, "- it comes back with the dump", flush=True)
def fill(c, f, anyway, gone):
    """A new schema from a dump. Some functions belong to musagetes_app, and who gets a function has to be allowed to make some in that schema. The dump gives rights at its very end, and only a superuser may do without:
    so the schema is made first, with that right, and the right goes at the end."""
    step("filling the tables"); c.execute("create schema musagetes; grant create on schema musagetes to musagetes_app"); feed(c, f)
    c.execute("revoke create on schema musagetes from musagetes_app"); newer(c)
    step("deleting again what was deleted since"); n = one(c, "select musagetes.erase_again(%s)", gone or "{}"); print("deleted again:", ", ".join(f"{v} {k}" for k, v in n.items()), flush=True); check(c, anyway)
def shut(c):
    """The service may not log in any more, and nobody of it is left inside."""
    step("sending the service away"); ends(HALF); c.execute("alter role musagetes_app nologin"); quiet = 0
    for _ in range(60):
        quiet = 0 if one(c, "select count(pg_terminate_backend(pid)) from pg_stat_activity where usename = 'musagetes_app' and datname = current_database()") else quiet + 1
        if quiet == 3: return                                                   # one that was just coming in would show by then
        time.sleep(.2)
    raise Stop("the service does not let go")
def finish(c, anyway):
    """The only way by which the service gets into a database that was filled: one look finds everything there, and the login is part of it."""
    with c.transaction(): newer(c)
    postgres.reader(postgres.owner(database())); old = check(c, anyway); step("fetching files"); copy(c, old)
    with c.transaction():
        if left := check(c, anyway): raise Stop(f"{len(left)} files are still missing")
        step("letting the service in"); c.execute("alter role musagetes_app login")
    ends(0)

def rehearse(c, t, when):
    f = take(when, t)
    with c.transaction(force_rollback=True): gone = erased(c); c.execute("alter schema musagetes rename to musagetes_meanwhile") if there(c) else None; fill(c, f, False, gone)          # nobody else sees any of it
    ends(0); print("DONE: it can be restored, and nothing was changed")
def now(c, t, when, anyway):
    f, open_, same, saved = take(when, t), may(c), True, None                   # same: it is certain that the database is what it was
    try:
        shut(c)
        with c.transaction():
            rows = []
            if there(c):
                for r in c.execute("select tablename from pg_tables where schemaname = 'musagetes'").fetchall(): c.execute(sql.SQL("lock table musagetes.{} in share row exclusive mode").format(sql.Identifier(r[0])))          # read, yes; nobody writes between the saving and the end
            if (gone := erased(c)) is None and not anyway: raise Stop("what was deleted since the dump would come back. To go on: `anyway`")
            if there(c):
                saved = save(c, t); step("taking away what was saved")
                if one(c, "select to_regclass('musagetes.file') is not null"): rows = c.execute("select key, person_id from musagetes.file").fetchall()
                c.execute("drop schema musagetes cascade")
            fill(c, f, anyway, gone)
            # What the new one does not know would lie there for ever: the service takes it away as usual. What was saved is not touched by that
            c.execute("insert into musagetes.file (key, person_id, drop_at) select k, p, clock_timestamp() from unnest(%s::text[], %s::uuid[]) x (k, p) on conflict do nothing", ([r[0] for r in rows], [r[1] for r in rows]))
            c.execute("update musagetes.file set drop_at = clock_timestamp() where drop_at > clock_timestamp()")          # and an upload that nobody had taken yet: it has to come again, for under its key there may lie something else by now
            step("the end of the transaction"); same = False
    except BaseException:
        if open_ and same: c.execute("alter role musagetes_app login"); ends(AS_IT_WAS); print("The database is as it was", flush=True)          # over a broken connection this fails too, and then the login stays away
        raise
    if saved: print(f"What was in use is saved. Back to it: now {saved}", flush=True)
    finish(c, anyway); print("DONE")
def show(c):
    for w, (k, _, n) in dumps().items(): print(f"dump   {w}  {n / 1e6:.1f} MB{'  before' if k.startswith(BEFORE) else ''}")
    ends(0); print("in use:", "the service may log in" if may(c) else "THE SERVICE MAY NOT LOG IN: something is left to do, see `start`")

def main(a):
    what, *more = a or [""]; anyway = more[-1:] == ["anyway"]; more = more[:-1] if anyway else more; when = more[0] if more else None
    if len(more) not in {"list": (0,), "try": (0, 1), "now": (1,), "start": (0,)}.get(what, ()) or anyway and what not in ("now", "start") or when and not re.fullmatch(r"\d{8}_\d{6}", when): print(__doc__, file=sys.stderr); return WRONG
    try:
        with tempfile.TemporaryDirectory() as t, psycopg.connect(postgres.owner(database()), autocommit=True, keepalives_idle=5, keepalives_interval=2, keepalives_count=3, tcp_user_timeout=10_000) as c:
            t = Path(t); clean(c)
            if what == "list": show(c); return code
            if not one(c, "select pg_try_advisory_lock(%s)", LOCK): ends(BUSY); raise Stop("somebody else is at it")
            ends(AS_IT_WAS if may(c) else HALF)
            if what == "try": rehearse(c, t, when)
            if what == "now": now(c, t, when, anyway)
            if what == "start": shut(c); finish(c, anyway); print("DONE")
    except Stop as e: print(f"STOPPED at {at}: {e}", file=sys.stderr)
    except BaseException as e: print(f"STOPPED at {at}: {type(e).__name__} {getattr(e, 'sqlstate', None) or ''}", file=sys.stderr)
    if code == HALF: print("THE SERVICE MAY NOT LOG IN YET. `start` goes on, or `now` with another time", file=sys.stderr)
    return code
if __name__ == "__main__": n = main(sys.argv[1:]); sys.stdout.flush(); sys.stderr.flush(); os._exit(n)          # it waits for no request that is still under way
