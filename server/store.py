"""The only file with SQL. A call is one transaction for one person: whatever was due has left before anything is read or changed.
What a function takes and gives is in database/contract.md, what the database decides in database/now.sql."""
import base64, contextlib, functools, hashlib, hmac, json, os, re, secrets, subprocess, threading, time, unicodedata
from contextlib import contextmanager
from datetime import datetime
from html.parser import HTMLParser
from typing import NamedTuple
from urllib.parse import urlparse
import psycopg
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
import bell
import rules
import files
from config import ROOT, config, database
from files import Down                         # the database or the bucket does not answer
from rules import Changed, Told, bare
from words import say, tongue

class Who(NamedTuple): person: str | None = None; device: str | None = None; keyed: datetime | None = None          # keyed: since when an agent has had the keys it came with
class TooMuch(Exception): pass
class Spent(Exception): """A limit of this installation is reached. what: sound, sent or files; today: the sound of all together; deaf: there is no speech service."""
class MoreSound(Exception): pass
class Removed(KeyError): """The person deleted that report for good. at: when it was sent. heard: since when its session knows."""; at = heard = None
class Late(Exception): """What was said there is settled, and part of it deleted for good. No more sound is taken."""
def start_worker(person, rid): pass            # serve puts the real one here

# ---------- one transaction ----------
OURS = {"MU409": Changed, "MU404": KeyError, "MU403": PermissionError, "MU400": ValueError, "MU429": TooMuch, "MU425": MoreSound, "MU410": Late}
def worded(e):
    code, text = e.diag.sqlstate or "", e.diag.message_primary or str(e)
    if code in OURS: return OURS[code](text)
    if code[:2] in ("22", "23") or not code and isinstance(e, psycopg.DataError): return ValueError(text)
    if code[:2] in ("08", "25", "40", "53", "55", "57") or not code and isinstance(e, (psycopg.OperationalError, psycopg.InterfaceError)): return Down(text)
    return e
ROOM = threading.BoundedSemaphore(24); IDLE = []
AGENTS, HERE = threading.BoundedSemaphore(16), threading.local()          # HERE.agent: a session asks. They have no more than so many of them at once, and the rest is there for the pages of the person
def dsn():
    if d := database(): return d
    raise RuntimeError("no database is named: put `database` into the configuration file")
def begun(c, begin):
    """Begins. The connections of a pool are shared with other programs, and what one of them set for its session is still there: whether a transaction may write is set back to what the database itself wants. If that is no writes, because its disk is nearly full, it stays so."""
    for _ in range(40):                                                         # each round frees one connection of the pool, and it has fewer
        r = c.execute(f"{begin}; reset default_transaction_read_only; select current_setting('transaction_read_only') = current_setting('default_transaction_read_only') or pg_is_in_recovery() as own"); r.nextset(); r.nextset()
        if r.fetchone()["own"]: return
        c.execute("commit")
    raise Down("somebody keeps closing it")
also = lambda: ("", ())                       # what else is said to the database as a transaction begins: hosted/ puts it there
@contextmanager
def lent(first):
    """A connection, and what `first` gave on it. It may be done twice: the database can have been started again since a connection was used."""
    agent = getattr(HERE, "agent", False)
    if agent and not AGENTS.acquire(timeout=10): raise Down("busy")
    if not ROOM.acquire(timeout=10): agent and AGENTS.release(); raise Down("busy")
    c = None
    try:
        while True:
            try: c = IDLE.pop(); kept = True
            except IndexError: c = psycopg.connect(dsn(), autocommit=True, prepare_threshold=None, row_factory=dict_row, connect_timeout=5); kept = False
            try: got = first(c); break
            except psycopg.Error:
                if not (kept and c.closed): raise
        yield c, got
    except psycopg.Error as e: raise worded(e) from e
    finally:
        if c and not c.closed:
            try:
                if c.info.transaction_status: c.execute("rollback")
                IDLE.append(c)
            except psycopg.Error: c.close()
        ROOM.release(); agent and AGENTS.release()
@contextmanager
def tx(who=Who(), begin="begin"):
    def start(c): begun(c, begin); more, said = also(); c.execute("select begin_as(%s, %s)" + more, (*who[:2], *said))
    with lent(start) as (c, _): yield c; c.execute("commit")
def J(v): return Jsonb(v, lambda v: json.dumps(v, ensure_ascii=False).encode(errors="replace"))             # a text cut in the middle of an emoji is still a text
def do(c, fn, *a, **kw):
    """One function of the database, with one value as its reply."""
    return c.execute(f"select {fn}({', '.join(['%s'] * len(a) + [f'{k} => %s' for k in kw])}) as x", [*a, *kw.values()]).fetchone()["x"]
def one(c, q, *a):
    r = c.execute(q, a).fetchone()
    if r is None: raise KeyError("not found")
    return r
def when(t): return t and t.astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")
def spans(m): return [[float(r.lower), float(r.upper)] for r in m]
def multi(rs): return "{" + ",".join(f"[{a},{b})" for a, b in rs) + "}"

# ---------- files, limits and the key of this installation ----------
def limit(name):
    """From `limits` in the configuration file: speech_minutes and reports in 30 days, storage_mb, each for one person; speech_minutes_a_day_for_all. None: no limit.
    review: speech_minutes, reports and storage_mb for the account of the reviewers (review.py), whose speech counts for all together as well.
    paid: the same names for who pays, whose speech is counted apart then. Without it there is one count for everybody."""
    try: return (config().get("limits") or {}).get(name)
    except RuntimeError: return None
def spend(c, what, n, paid=False):
    c.execute(f"insert into used (person_id, {what}, paid) values (me(), %s, %s) on conflict (person_id, day) do update set {what} = used.{what} + excluded.{what}, paid = used.paid + excluded.paid", (n, n if paid else 0))
def allowed(name, more):
    """How much one person may. For who pays the room and the reports are those of everybody else, unless `paid` names its own."""
    most, apart = limit(name), limit("paid"); of = (apart or {}).get(name); return most if not more or apart is None or of is None and name in ("storage_mb", "reports") else of
def room(c, what, more=None):
    """Refuses what begins now. What has begun goes on: words that were said are never dropped for a limit. more: whether they have the larger allowance, for whoever has asked that already."""
    name, per = {"sound": ("speech_minutes", 480_000), "sent": ("reports", 1), "files": ("storage_mb", 1_000_000)}[what]      # 64 kbit/s, as the phone records: 480 kB a minute
    apart = limit("paid") is not None; p = apart and (do(c, "pays") if more is None else more); most, count = allowed(name, p), f"sum({what})"
    if what == "sound":
        all_, of = allowed("speech_minutes_a_day_for_all", p), []
        if apart: of, count = [p], "sum(paid)" if p else "sum(sound - paid)"
        if all_ is not None and do(c, "sound_today", *of) >= all_ * per: raise Spent("today")
    if one(c, "select issuer = 'review' as r from person where id = me()")["r"]: most = (limit("review") or {}).get(name, 0)          # who has the password of the reviewers shall not use up more than they need
    if most is None: return
    n = one(c, "select stored() as n" if what == "files" else f"select coalesce({count}, 0) as n from used where day > current_date - 30")["n"]
    if n >= most * per: raise Spent(what)
def write(who, key, b):
    """What cannot be written is not listed either, so the same call can come again."""
    try: files.put(key, b); return key
    except (Down, OSError) as e:
        with contextlib.suppress(Down):
            with tx(who) as c: mine = do(c, "unlisted", key)
            try: mine and files.delete(key)                                     # it may have arrived, and only the answer was lost
            except (Down, OSError):
                with tx(who) as c: c.execute("insert into file (key, person_id) values (%s, %s) on conflict do nothing", (key, who.person))      # without a size: it failed. It goes after a day and not now, or the sweep could take what the next try has just written
        raise e if isinstance(e, Down) else Down(f"could not write: {e.strerror}") from e
def new_file(who, key, b, limited=False):
    with tx(who) as c:
        if limited: do(c, "hold_me"); do(c, "unlisted", key, True); room(c, "files")
        c.execute("insert into file (key, person_id, bytes) values (%s, %s, %s)", (key, who.person, len(b)))
    return write(who, key, b)
def new_page(who, b, request=None):
    """A report, if there is room for it. A repeated request, also one at the same moment, comes to the page that is there already: so it is refused no more than the first one."""
    key = "report/" + (sha(f"{who.person} {request} {hashlib.sha256(b).hexdigest()}".encode()).hex()[:32] if request else secrets.token_hex(16))
    with tx(who) as c:
        do(c, "hold_me"); old = c.execute("select drop_at is null as taken, drop_at <= clock_timestamp() as gone from file where key = %s", (key,)).fetchone()
        if old and not old["gone"] and do(c, "unlisted", key, True): old = None
        if old and old["taken"]: return key
        if not old or old["gone"]:
            room(c, "files"); key = "report/" + secrets.token_hex(16) if old else key                    # one that is being cleared away is not called back
            c.execute("insert into file (key, person_id, bytes) values (%s, %s, %s)", (key, who.person, len(b)))
    return write(who, key, b)
@functools.cache
def key_of(name):
    """A key that `keys` in the configuration has a command for: 32 random bytes in base64 (openssl rand -base64 32). None: it is made here and kept in the state folder."""
    try: c = (config().get("keys") or {}).get(name + "_command")
    except RuntimeError: c = None
    if not c: return None
    try: b = base64.b64decode(subprocess.run(["bash", "-c", c], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL).stdout, validate=False)
    except (ValueError, subprocess.SubprocessError): b = b""
    if len(b) != 32: raise RuntimeError(f"keys.{name}_command gave no 32 bytes in base64")          # a new one in its place would shut everybody out
    return b
def seal_key():
    if b := key_of("seal"): return b
    p = ROOT / "seal.key"
    if not p.exists():
        t = p.with_name(f"seal.key.{secrets.token_hex(4)}"); t.touch(0o600); t.write_bytes(os.urandom(32))
        try: os.link(t, p)                                                      # the first one stays
        except FileExistsError: pass
        t.unlink()
    return p.read_bytes()
def seal(v): n = os.urandom(12); return n + AESGCM(seal_key()).encrypt(n, json.dumps(v).encode(), None)
def unseal(b): return json.loads(AESGCM(seal_key()).decrypt(b[:12], b[12:], None))
def sha(secret): return hashlib.sha256(secret).digest()

# ---------- who is it ----------
def sign_in(secret):
    with lent(lambda c: c.execute("select * from sign_in(%s)", (secret,)).fetchone()) as (_, r): pass          # it only reads, and every request begins with it: one way to the database instead of four
    return r and (Who(str(r["person_id"]), r["credential_id"], r.get("signed_in_at")), r["kind"])
def phone(person, secret, name):
    if secret and (r := sign_in(secret.encode())) and r[1] == "browser" and r[0].person == person: return r[0], None
    new = secrets.token_urlsafe(32)
    with tx(Who(person)) as c: return Who(person, one(c, "insert into credential (person_id, kind, name, hash) values (%s, 'browser', %s, %s) returning id", person, name, sha(new.encode()))["id"]), new
def owner(login, name, new=True):
    with tx() as c: p = do(c, "person_of", "tailscale", login, name, new)
    if not p: return None
    return speech(str(p))
def this_computer(person, token, hostname):
    with tx(Who(person)) as c:
        mine = c.execute("select id, name, hash = %s as known, revoked_at from credential where kind = 'computer'", (sha(token.encode()),)).fetchall()
        if known := next((r for r in mine if r["known"]), None): return not known["revoked_at"]
        mine = [r for r in mine if not r["revoked_at"]]; same = [r for r in mine if r["name"] == hostname] or mine
        if len(same) != 1: c.execute("insert into credential (person_id, kind, name, hash) values (me(), 'computer', %s, %s)", (hostname, sha(token.encode()))); return True
        code = secrets.token_bytes(32); c.execute("insert into credential (person_id, kind, buys, renews, hash, expires_at) values (me(), 'link', 'computer', %s, %s, now() + interval '1 min')", (same[0]["id"], sha(code)))
        do(c, "redeem", code, sha(token.encode()), hostname); return True
def give_key(who, agent, secret, days, hand):
    """hand: puts the key where it is wanted. It does so before the change is final, so that the old one is good until the new one lies there, and one call after the other."""
    with tx(who) as c: do(c, "give_key", agent, sha(secret.encode()), days); hand()
def end_key(who, agent):
    with tx(who) as c: return do(c, "end_key", agent)
def push_id(sub): return hmac.new(seal_key(), sub["endpoint"].encode(), hashlib.sha256).digest()
def device(who, sub, lang="zh"):
    """True for a phone that is new here. lang: what it is told in. Where somebody else was signed in on it before, it is theirs no longer: the database sees to that (013)."""
    v = {"endpoint": sub["endpoint"], "keys": {k: sub["keys"][k] for k in ("p256dh", "auth")}, "lang": lang}; i = push_id(v); push = seal(v), i, urlparse(v["endpoint"]).hostname
    with tx(who) as c:
        do(c, "hold_me"); do(c, "one_phone", i); known = c.execute("select id from credential where push_id = %s and revoked_at is null", (i,)).fetchone()
        if known and who.device in (None, known["id"]): c.execute("update credential set push = %s where id = %s", (push[0], known["id"])); return False
        c.execute("update credential set push = null, push_id = null, push_host = null where push_id = %s", (i,))
        if who.device: c.execute("update credential set push = %s, push_id = %s, push_host = %s where id = %s and kind = 'browser'", (*push, who.device))
        else: c.execute("insert into credential (person_id, kind, push, push_id, push_host) values (me(), 'browser', %s, %s, %s)", push)
        return not known
def phones(person):
    with tx(Who(person)) as c: rs = c.execute("select id, push from credential where push is not null and revoked_at is null").fetchall()
    return [(r["id"], unseal(r["push"])) for r in rs]
def still_has(c, i, sub):
    r = c.execute("select push from credential where id = %s and push is not null and revoked_at is null for update", (i,)).fetchone(); v = r and unseal(r["push"]); return bool(v) and (v["endpoint"], v["keys"]) == (sub["endpoint"], sub["keys"])
def holds(person, i, sub):
    """Asked right before each phone is told. To tell many takes a while, and meanwhile one can be signed out, be somebody else's, or have another address."""
    with tx(Who(person)) as c: return still_has(c, i, sub)
def forget_phone(person, i, sub):
    """Its push service does not know this one any more. A newer one that came meanwhile stays, also with the same address and other keys."""
    with tx(Who(person)) as c: still_has(c, i, sub) and c.execute("update credential set push = null, push_id = null, push_host = null where id = %s", (i,))

# ---------- agents that came in by the MCP address ----------
def give_code(who, asked):
    """For ten minutes and one use. asked: client, redirect, challenge, name, renews, then."""
    code = secrets.token_urlsafe(32)
    with tx(who) as c: c.execute("insert into ticket (hash, person_id, kind, asked, expires_at) values (%s, me(), 'code', %s, clock_timestamp() + interval '10 min')", (sha(code.encode()), J(asked)))
    return code
def keys(fn, *a):
    """fn: trade_code or renew_keys. The new access and refresh key, or None."""
    new = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    with tx() as c: return new if do(c, fn, *a, *(k.encode() for k in new)) else None
def sign_out(token, client):
    with tx() as c: do(c, "sign_out", token, client)
def connections(who):
    """Phones, browsers and agents that may come in, the last one first."""
    with tx(who) as c: return [{"id": r["id"], "kind": r["kind"], "name": r["name"], "since": when(r["created_at"]), "this": r["id"] == who.device, **({"board": r["board"]} if r["kind"] == "computer" else {})} for r in c.execute("select id, kind, name, created_at, board from credential where kind <> 'link' and hash is not null and revoked_at is null order by created_at desc")]
def may_renew(who):
    """The agents that somebody who signs in again may say it is: those that are connected, and those the service ended by itself, as long as something of theirs is here. Never one that the person ended.
    state: changes with everything that happens to it (`generation`). A yes counts only for the one that was shown."""
    with tx(who) as c: rs = c.execute("""select c.id, c.name, c.created_at, c.lapsed, generation(c) as state, t.title, t.added_at from credential c
        left join lateral (select t.title, t.added_at from session s join todo t on t.person_id = s.person_id and t.session = s.id where s.person_id = c.person_id and s.computer_id = c.id order by t.added_at desc limit 1) t on true
        where c.kind = 'computer' and c.hash is not null and (c.revoked_at is null or c.lapsed and t.title is not null) order by c.lapsed desc, coalesce(t.added_at, c.created_at) desc, c.id""").fetchall()
    ago = lambda t: t and max(0, int((datetime.now().astimezone() - t).total_seconds() // 60)); return [{"id": r["id"], "name": r["name"], "ended": r["lapsed"], "state": r["state"], "title": r["title"], "asked": ago(r["added_at"]), "since": ago(r["created_at"])} for r in rs]
def called(who):
    with tx(who) as c: return one(c, "select name from person where id = me()")["name"]
def disconnect(who, i):
    with tx(who) as c:
        r = one(c, "update credential set revoked_at = coalesce(revoked_at, clock_timestamp()) where id = %s and kind <> 'link' and (revoked_at is null or lapsed) returning kind", i)
        if r["kind"] == "computer": do(c, "end_connection", who.person, i)
def forget(who):
    """The person goes, and all that is theirs with them. Their files follow with the next sweeps. What no report has taken yet may still be on its way to where it lies: a little later, or it would arrive after it was deleted."""
    def go(c):
        do(c, "hold_me"); c.execute("select from recording where person_id = me() order by id for update")          # before the files, as whoever puts a sound away: the other way round the two wait for each other
        c.execute("update file set drop_at = least(drop_at, clock_timestamp() + interval '10 min') where person_id = me() and drop_at is not null"); c.execute("delete from person where id = me()")
    deleting(who, go)
def deleting(who, go):
    for tries in (2, 1, 0):
        try:
            with tx(who) as c: return go(c)
        except Down as e:                                                       # the clearing up goes through many recordings, whoever they belong to, and may have held one: nothing was deleted yet, so once more from the start
            if not tries or getattr(e.__cause__, "sqlstate", None) != "40P01": raise
def drop_report(who, t):
    """One report for good. For six seconds keep_report takes it back; then drop_reports, which runs every minute as well."""
    with tx(who) as c: do(c, "drop_report", t)
def keep_report(who, t):
    with tx(who) as c: do(c, "keep_report", t)
def drop_reports():
    with tx() as c: rs = c.execute("select * from to_drop()").fetchall()
    bad = None
    for r in rs:
        try: deleting(Who(str(r["person_id"])), lambda c: do(c, "drop_now", r["id"]))
        except Exception as e: bad = e                                          # one that fails holds up nobody
    if bad: raise bad
def invite(who, minutes=10):
    """A code that signs in one more browser of this person."""
    code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(12))
    with tx(who) as c: c.execute("insert into credential (person_id, kind, buys, hash, expires_at) values (me(), 'link', 'browser', %s, clock_timestamp() + make_interval(mins => %s))", (sha(code.encode()), minutes))
    return code
def enter(code, name):
    """The cookie for a code, or None."""
    new = secrets.token_urlsafe(32)
    with tx() as c: return new if do(c, "redeem", code.encode(), sha(new.encode()), name) else None
def joined(issuer, subject, name, new):
    """The person behind a proven identity; new: may somebody come in who was not here before?"""
    with tx() as c: p = do(c, "person_of", issuer, subject, name, new)
    return p and speech(str(p))
def ask_auth(person):
    """Before the account service is asked about them. Whether they are still here."""
    with tx(Who(person)) as c: return do(c, "ask_auth")
def keep_auth_user(person, u):
    with tx(Who(person)) as c: return do(c, "keep_auth_user", u)
def clear_auth():
    """Each by itself: one that cannot go yet keeps nobody else."""
    with tx() as c: due = [r["s"] for r in c.execute("select auth_dues() as s").fetchall()]
    wrong = None
    for s in due:
        try:
            with tx() as c: do(c, "clear_auth", s)
        except Exception as e: wrong = e
    if wrong: raise wrong
def speech(p):
    """Their sound may go to the speech service that this installation names."""
    with tx(Who(p)) as c: c.execute("update person set speech_allowed_at = coalesce(speech_allowed_at, now()) where id = me()")
    return p

# ---------- the account for reviewers: review.py makes it, the database knows which it is ----------
def review_open():
    with tx() as c: return do(c, "review_open")
def review_in(name, password, device):
    """The cookie for the one account that this opens, or None: whatever was wrong."""
    new = secrets.token_urlsafe(32)
    with tx() as c: return new if do(c, "review_in", name, password, sha(new.encode()), device) else None
def for_review(who):
    with tx(who) as c: return bool(one(c, "select issuer = 'review' as r from person where id = me()")["r"])
def an_agent(person, name):
    """An agent that nobody has the keys of. It puts the examples there."""
    with tx(Who(person)) as c: r = one(c, "insert into credential (person_id, kind, name, hash) values (me(), 'computer', %s, %s) returning id, signed_in_at", name, os.urandom(32)); return Who(person, r["id"], r["signed_in_at"])

# ---------- what the phone shows ----------
STAGE = "case when t.stage in ('working', 'ready', 'failed') then t.stage end"
HELD = "(t.leaves_at is not null and case t.kind when 'questions' then not exists (select from item i where i.todo_id = t.id and i.sent is not null) else t.letter_id is null end)"     # answered, of what the agent was told nothing stands, and it leaves by itself within the minute
UNTOLD = "coalesce(%s.aside_at <= %s.told_at, false)"                           # all of it was taken back before anybody was told: it never was a letter
OPEN = "from item i where i.todo_id = t.id and i.source = 'question' and i.stands is null and i.sent is null"
ROWS = "from item i where i.todo_id = t.id and i.source in ('spoken', 'summary', 'typed') and i.sent is null and i.stands is not null"    # what is being checked
SAID = """'$.keyvalue() ? (@.key like_regex "^(question|choice|text|summary|quote|target|ask|answer)$").value'"""                              # what of a row is words
ANY = "collate pg_catalog.pg_c_utf8"                                            # capital letters of every script; the cluster itself knows only A to Z
PROGRAMS = {"claude": "Claude Code", "codex": "Codex"}                          # what the clients with a plugin are called; one that came by MCP has told its name when it was let in
def asker(a):
    """How the person is told which session gets their answer: by its name, else by the folder it works in, else by its program alone. Never by its number."""
    return {"name": a["name"]} if a.get("name") else {"folder": a.get("folder"), "program": a.get("program") if a.get("client") == "mcp" else PROGRAMS.get(a.get("client"), a.get("client"))}
UNREAD = "from message x where x.todo_id = t.id and x.by = 'person' and x.read_at is null and x.replaced_by is null and x.aside_at is null"          # what the agent has not fetched yet
KNEW = "coalesce(least({0}.told_at, {0}.handed_at, {0}.read_at), {0}.at)"          # when the agent knew of a letter: it was told, or had fetched it before
STOOD = f"""exists (select from message a where a.todo_id = m.todo_id and a.by = 'person' and a.id <> m.id and a.body @> '{{"rows": [{{"kind": "approve"}}]}}' and {KNEW.format("a")} <= {KNEW.format("m")} + interval '1 s'
  and (a.aside_at is null or a.aside_at > {KNEW.format("m")}) and not exists (select from message b where b.id = a.replaced_by and {KNEW.format("b")} <= {KNEW.format("m")}))"""          # when the agent knew of the letter m, another one gave it the approval; two that are fetched together are written down one after the other. What was taken back before that never was one
DONE = f"""select x.*, d.final, d.approve, (select z.text from sentence z where z.todo_id = x.todo_id limit 1) as answers, d.approve is not null and not x.latest and exists (select from message m where m.id = x.id and {STOOD}) as stood, (select jsonb_build_object('name', s.name, 'id', s.id, 'folder', s.folder, 'client', split_part(s.host, ':', 1), 'program', (select c.name from credential c where c.id = s.computer_id)) from session s where s.person_id = d.person_id and s.id = d.session) as asker from (
    select m.id, m.title, coalesce((select a.at from act a where a.person_id = m.person_id and a.seq = case when t.kind = 'questions' or t.leaves_at is not null and t.letter_id = m.id then t.page when m.told_at is not null then m.act end), m.at) as at,
      m.todo_id, m.body, case when m.read_at is not null or m.aside_at is null then (m.read_at is not null or m.replaced_by is not null) and not (coalesce(t.kind = 'questions' or t.letter_id = m.id, false) and (t.leaves_at is not null or exists (select {UNREAD}))) end as picked, t.kind, t.page, {STAGE} as at_work, t.kind = 'questions' or t.letter_id = m.id as latest, false as unread,
      case when t.kind is distinct from 'feedback' then coalesce(t.kind = 'questions', m.body @? '$.rows[*].question') end as asked, case when t.kind = 'questions' or t.letter_id = m.id then coalesce(t.leaves_at, (select max(coalesce(x.told_at, x.at)) {UNREAD}), m.told_at, m.at) else coalesce(m.told_at, m.at) end as tells from message m left join todo t on t.id = m.todo_id
      where m.by = 'person' and not {UNTOLD.replace("%s", "m")} and case when t.kind = 'questions' then exists (select from item i where i.todo_id = t.id and i.source in ('question', 'typed') and i.sent is not null)
          and m.id = (select x.id from message x where x.todo_id = t.id and x.by = 'person' and not {UNTOLD.replace("%s", "x")}
            order by exists (select from jsonb_array_elements(x.body->'rows') r where r->>'id' not like 'note-%%') desc, coalesce(x.body->'rows', '[]') <> '[]' desc, x.at desc, x.id desc limit 1)
        else m.replaced_by is null and m.body ? 'rows' end
    union all select t.id, t.title, t.added_at, t.id, null, null, 'product', t.page, null, false, t.opened_at is null, false, null from todo t where t.final and {STAGE} is null and not {HELD}        -- what was said about it stands there in its place
      and not exists (select from message m where m.todo_id = t.id and m.by = 'person' and m.replaced_by is null and m.body ? 'rows' and not {UNTOLD.replace("%s", "m")})
    union all select t.id, t.title, (select a.at from act a where a.person_id = t.person_id and a.seq = t.page), t.id, jsonb_build_object('rows', (select jsonb_agg(i.stands || jsonb_build_object('id', i.id) order by i.n) from item i where i.todo_id = t.id and i.stands is not null)),
      false, t.kind, t.page, null, true, false, t.kind = 'questions', t.leaves_at from todo t where {HELD}
    union all select n.id, n.title->>%(tongue)s, a.opened_at, n.id, jsonb_build_object('rows', jsonb_build_array(jsonb_build_object('text', n.words))), null, 'product', null, null, false, false, null, n.at from announcement n join announced a on a.announcement_id = n.id where a.opened_at is not null) x left join todo d on d.id = x.todo_id
  where (%(at)s::timestamptz is null or (x.at, x.id) < (%(at)s::timestamptz, %(id)s)) and (%(asked)s::boolean is null or x.asked = %(asked)s) and (%(todo)s::text is null or x.todo_id = %(todo)s)
    and (%(words)s::text[] is null or (select bool_and(position(lower(w {ANY}) in s.all) > 0) from unnest(%(words)s::text[]) w, lateral (select lower(concat_ws(' ', x.title, d.words, (select string_agg(z.text, ' ') from sentence z where z.todo_id = x.todo_id),
      (select string_agg(v #>> '{{}}', ' ') from jsonb_array_elements(x.body->'rows') r, jsonb_path_query(r, {SAID}) v), (select string_agg(v #>> '{{}}', ' ') from item i, jsonb_path_query(i.stands, {SAID}) v where i.todo_id = x.todo_id and x.latest)) {ANY}) as all) s))
  order by x.at desc, x.id desc limit %(n)s"""
PAGE = 40
def done(c, words=None, tag=None, before=None, todo=None):
    """What is finished, the newest first, a page at a time: the letters, one for a questionnaire and one for each review, and the finished work. next: where the page after it begins."""
    at, _, i = (before or "").partition("~")
    if at: datetime.fromisoformat(at)
    ls = c.execute(DONE, {"at": at or None, "id": i, "tongue": tongue(), "asked": {"questions": True, "artifact": False}.get(tag), "todo": todo, "words": words or None, "n": PAGE + 1}).fetchall(); more = ls[PAGE:]; ls = ls[:PAGE]; items = {}
    for i in c.execute("select todo_id, id, source, case when source <> 'question' then said end as said, stands, sent from item where todo_id = any(%s) order by n", ([l["todo_id"] for l in ls if l["latest"]],)): items.setdefault(i["todo_id"], {})[i["id"]] = i
    asked = lambda l: l["kind"] == "questions" or not l["kind"] and any("question" in r for r in l["body"]["rows"])          # one without a to-do is older than the database
    def rows(l):
        its = items.get(l["todo_id"], {}) if l["latest"] else {}; out = []
        if asked(l): out = [{"id": k, "about": s["question"], "choice": s.get("choice"), "text": "；".join(str(x) for x in (s.get("choice"), s.get("text")) if x), "more": bool(s.get("needs_context")), "approve": False} for k, s in ([(k, i["stands"]) for k, i in its.items() if i["source"] == "question"] if l["kind"] else [(r["id"], r) for r in l["body"]["rows"]]) if s]
        else:
            mine = [(r.get("id") or str(n), r, its[r["id"]]["stands"] if r.get("id") in its else r) for n, r in enumerate(l["body"]["rows"])]; told = {k for k, _, _ in mine}
            mine += [(k, i["said"], i["stands"]) for k, i in its.items() if k not in told and not i["sent"] and not l["at_work"]]; order = {k: n for n, k in enumerate(its)}                  # added since, or put back: not sent yet. One that was sent with an earlier review belongs to that one
            for k, r, s in sorted(mine, key=lambda x: order.get(x[0], -1)):
                if s and s.get("kind") != "none": b = s.get("block") or (its.get(k) or {}).get("source") != "typed" and r.get("block") or {}; out.append({"id": k, "text": say("批准：{0}", s["target"]) if s.get("target") and s.get("summary") == "批准：" + s["target"] else s.get("summary") or s.get("quote") or s.get("text") or "", "approve": s.get("kind") == "approve", "more": None, **({"path": b["path"], "place": b.get("text")} if b.get("path") else {})})
        have = {x["id"] for x in out}; return out + [{"id": k, "text": i["stands"]["summary"], "approve": False} for k, i in its.items() if asked(l) and i["source"] == "typed" and i["stands"] and k not in have]
    def silent(l):
        """They said that they have no comment, in this letter. No rows alone may also be: they took back all of it."""
        its = items.get(l["todo_id"], {}) if l["latest"] else {}; told = {r.get("id"): r for r in l["body"]["rows"]}
        return any(s and s.get("kind") == "none" for s in [*(its[k]["stands"] if k in its else r for k, r in told.items()), *(i["stands"] for k, i in its.items() if k not in told and not i["sent"])])
    def stood(l, rs):
        """The approval holds, and another letter has it: then this one leaves nothing open."""
        return l["stood"] or l["latest"] and any((i["stands"] or {}).get("kind") == "approve" for k, i in items.get(l["todo_id"], {}).items() if k not in {x["id"] for x in rs})
    return {"entries": [{"id": l["id"], "title": l["title"], "at": when(l["at"]), "added": when(l["tells"] or l["at"]), "kind": "product", "unread": l["unread"], "page": l["page"], **({"notice": True} if l["final"] is None else {}), **({"asked": l["answers"]} if l["answers"] else {})} if l["kind"] == "product" else
                {"id": l["id"], "title": l["title"], "at": when(l["at"]), "todo": l["todo_id"], "kind": "answers" if asked(l) else "feedback" if l["kind"] == "feedback" else "review", "rows": (rs := rows(l)), "silent": silent(l), "picked": l["picked"], "left": when(l["tells"]), "editable": bool(l["latest"] and not l["at_work"]), "page": l["page"], "session": (a := l["asker"] or {}).get("name") or a.get("id"), "asker": asker(a), "final": bool(l["final"]), **({"approval": l["approve"]} if l["approve"] and not asked(l) and not l["at_work"] and not stood(l, rs) else {}), **({"asked": l["answers"]} if l["answers"] else {})} for l in ls],
            "next": f"{ls[-1]['at'].isoformat()}~{ls[-1]['id']}" if more else None}
class Words(HTMLParser):
    """What a person can read in a page. Words that only look different go on without a space, as they are read: 不<b>上</b>线."""
    LOOK = frozenset("a abbr b bdi bdo big cite code del dfn em font i ins kbd mark q s samp small span strike strong sub sup time tt u var wbr".split())
    def __init__(self, page): super().__init__(); self.out, self.off = [], 0; self.feed(page); self.close(); self.text = " ".join("".join(self.out).split()).replace("\0", "")
    def handle_starttag(self, t, _): self.off += t in ("script", "style"); t in self.LOOK or self.out.append(" ")
    def handle_endtag(self, t): self.off -= t in ("script", "style") and self.off > 0; t in self.LOOK or self.out.append(" ")
    def handle_data(self, s): self.off or self.out.append(s)
READING = threading.Lock()
def archive(who, words="", tag=None, before=None, todo=None):
    """A page of what is done. With words also `waiting`: the reports that still wait and have them, in the title or the text."""
    ws = words.split()
    if not ws:
        with tx(who) as c: return done(c, None, tag, before, todo)
    with READING:                                                               # each report is read once, however many searches ask meanwhile
        with tx(who) as c: new = c.execute("select id, file from todo where file is not null and words is null").fetchall()
        for t in new:
            try: s = Words(files.get(t["file"]).decode(errors="replace")).text
            except FileNotFoundError: s = ""
            with tx(who) as c: c.execute("update todo set words = %s where id = %s", (s, t["id"]))
    with tx(who) as c:
        found = c.execute(f"select id from todo t where kind = 'report' and stage <> 'done' and (select bool_and(position(lower(w {ANY}) in lower(concat_ws(' ', t.title, t.words) {ANY})) > 0) from unnest(%s::text[]) w)", (ws,)).fetchall()
        return {**done(c, ws, tag, before, todo), "waiting": [t["id"] for t in found]}
def one_moment(who, look):
    """What is read in several steps, as it stood at one moment: what is sent meanwhile is in none of them."""
    for tries in (2, 1, 0):
        try:
            with tx(who, "begin isolation level repeatable read") as c: return look(c)
        except Down as e:
            if not tries or getattr(e.__cause__, "sqlstate", None) != "40001": raise          # something became due just then
def home(who):
    def look(c):
        takes = bool(feedback_to(c)); ts = c.execute(f"select t.id, t.title, t.added_at, t.page, t.kind, t.approve, t.silent, t.final, {STAGE} as at_work, {HELD} as held, (select jsonb_agg(i.said order by i.n) {OPEN}) as open, (select count(*) {ROWS}) as rows from todo t where t.stage <> 'done' order by t.added_at desc, t.id").fetchall(); past = done(c); ours = c.execute("select id, title->>%s as title, at as added_at, null as page from unopened order by at desc", (tongue(),)).fetchall(); ns = numbers(c); said = open_sentences(c); asked = answered_by(c, [t["id"] for t in ts]); return takes, ts, past, ours, ns, said, asked
    takes, ts, past, ours, ns, said, asked = one_moment(who, look)
    head = lambda t: {"id": t["id"], "title": t["title"], "added": when(t["added_at"]), "page": t["page"], **({"asked": asked[t["id"]]} if t["id"] in asked else {})}
    surveys = [{**head(t), "questions": [{**{k: q.get(k) for k in ("id", "text", "why", "recommended")}, "options": q.get("options") or [], "saved": None} for q in t["open"]]} for t in ts if t["open"]]
    docs = [{**head(t), "approve": t["approve"], "stage": t["at_work"], "silent": t["silent"], "count": t["rows"] if t["at_work"] else 0, **({"kind": "feedback"} if t["kind"] == "feedback" else {})}
            for t in ts if t["kind"] == "report" and not t["held"] and (t["at_work"] or not t["final"]) or t["kind"] == "feedback" and t["at_work"]]          # feedback in which nothing was said, or that was thrown away, asks for nothing
    docs += [{**head(t), "approve": None, "stage": None, "silent": False, "count": 0, "notice": True} for t in ours]          # from whoever runs the service: it is read, and nothing is answered
    return {"surveys": surveys, "docs": sorted(docs, key=lambda d: datetime.fromisoformat(d["added"]), reverse=True), "done": past, "numbers": ns, "said": said, **({"feedback": True} if takes else {})}
def numbers(c): return [{**n, "at": when(n["at"])} for n in c.execute("select id, name, project, value, at from number where value is not null and gone_at is null order by first_at, id")]
def one_line(v, most, what):
    """Words that stand in one line. Every kind of space becomes a plain one."""
    if not isinstance(v, str): raise ValueError(f"{what}: a text")
    if len(v.strip().splitlines()) > 1: raise ValueError(f"{what}: one line")
    v = " ".join(v.split())
    if not v or len(v) > most or not v.isprintable(): raise ValueError(f"{what}: 1 to {most} characters that can be seen")
    return v
def name_number(who, name, project=None):
    name, project = one_line(name, 40, "name"), one_line(project, 40, "project") if project else None
    with tx(who) as c: return do(c, "name_number", who.keyed, name, project)
def bring_number(who, i, value):
    """Kept as the script gave it, but for the end of the line."""
    value = value.removesuffix("\n").removesuffix("\r")
    if not value.strip() or len(value) > 24 or not all(c.isprintable() or unicodedata.category(c) == "Zs" for c in value): raise ValueError("value: one line of 1 to 24 characters that can be seen")
    with tx(who) as c: do(c, "bring_number", who.keyed, i, value)
def drop_number(who, i):
    with tx(who) as c: do(c, "drop_number", i)
def undo_number(who, i):
    with tx(who) as c: do(c, "undo_number", i)
def put_ring(who, b):
    with tx(who) as c: do(c, "put_ring", who.keyed, b)
def take_ring(who, mark):
    with tx(who) as c: return bytes(do(c, "take_ring", who.keyed, mark))
def ring_over(who):
    with tx(who) as c: return do(c, "ring_over")
def due_rings():
    with tx() as c: return c.execute("select * from due_rings()").fetchall()
def rang(d, how):
    with tx() as c: do(c, "rang", d["credential"], d["closed"], d["letters"], how)
def clear_numbers():
    with tx() as c: do(c, "clear_numbers")

# ---------- something said to no agent in particular ----------
def say_to_any(who, text, request):
    text = text.replace("\0", "").strip() if isinstance(text, str) else ""
    if not 0 < len(text) <= 4000: raise ValueError("text: 1 to 4000 characters")
    if not isinstance(request, str) or not 0 < len(request) <= 200: raise ValueError("request_id is needed")
    with tx(who) as c: i = do(c, "say_sentence", text, request)
    bell.ring(who.person, 8.2); return i          # until then they can take it back (due_for)
def unsay(who, i):
    """Whether an agent may have it already."""
    with tx(who) as c: return do(c, "drop_sentence", i)
def open_sentences(c):
    """What is not answered yet. at: with an agent that has it, looking for one, or nobody is there."""
    some = c.execute("select exists (select from around()) as x").fetchone()["x"]
    return [{"id": s["id"], "text": s["text"], "added": when(s["at"]), "at": "agent" if s["has"] else "looking" if some or s["waits"] else "nobody", "with": (s["about"] or s["name"]) if s["has"] else None, "since": when(s["read_at"]) if s["has"] else None}
            for s in c.execute("select s.*, l.about, d.name, s.read_at is not null and not has_left(d.id) as has, s.read_at is null and not has_left(d.id) or exists (select from called c join listener o on o.id = c.listener_id where c.sentence_id = s.id and c.read_at > clock_timestamp() - interval '5 minutes' and not has_left(o.computer_id)) as waits from sentence s left join listener l on l.id = s.listener left join credential d on d.id = l.computer_id where s.todo_id is null order by s.at desc, s.id")]
def answered_by(c, ts):
    """{report: the sentence it answers}"""
    return {r["todo_id"]: r["text"] for r in c.execute("select todo_id, text from sentence where todo_id = any(%s)", ([t for t in ts if t],))}
def listen(who, after=None, about=None):
    """The name of a wait of this agent, for whatever the person says. Asked for twice it is the same one."""
    about = rules.line(about, 160) or None if isinstance(about, str) else None
    with tx(who) as c: return do(c, "wait_for_anything", who.keyed, after or None, about)
def line(p): return {"from": p["session"], "about": p["about"], "computer": p["computer"], "text": p["text"], "at": when(p["at"]), **({"to": p["to_session"]} if p["to_session"] else {})}
def sessions_there(c, s=None, mine=None):
    """The other sessions, with what each is at: whoever was called for this sentence in the order in which they were, then who waits besides. And whether nobody stands before this one: all of them see the same order."""
    rs = c.execute("""select distinct on (session) * from (select c.session, l.about, d.name, 0 as late, c.at, c.id from called c join sentence s on s.id = c.sentence_id and s.round = c.round join listener l on l.id = c.listener_id join credential d on d.id = l.computer_id where s.id = %s and d.board and not has_left(d.id)
        union all select session_of(a), a.about, d.name, 1, a.at, a.id from around() a join credential d on d.id = a.computer_id) x order by session, late, at""", (s,)).fetchall()
    rs.sort(key=lambda r: (r["late"], r["at"], r["id"])); return [{"to": r["session"], "about": r["about"], "computer": r["name"]} for r in rs if r["session"] != mine][:40], bool(rs) and rs[0]["session"] == mine
def hear(who, i, itself=True):
    """(the letter this wait has to bring, or None; since when it waits; whether the agent has it already). Its id is this session's own: it says who answers, and which wait comes after it."""
    with tx(who) as c:
        h = one(c, "select h.*, l.at from (select) x left join lateral hear_anything(%s, %s, %s) h on true left join listener l on l.id = %s", who.keyed, i, itself, i); at = h["at"]
        if not h["letter"]: return None, at, False
        if not itself: return h["letter"], at, h["had"]
        me = one(c, "select session_of(l) as s from listener l where id = %s", i)["s"]
        if h["post"]:
            p = one(c, "select p.*, s.text as of, s.todo_id is null as open from post p left join sentence s on s.id = p.sentence_id where p.id = %s", h["post"])
            return {"id": p["id"], "kind": "line of a session", "from_session": {"to": p["session"], "about": p["about"], "computer": p["computer"]}, "text": p["text"], "written": when(p["at"]), **({"about_what_the_person_said": p["of"], "answered": not p["open"]} if p["of"] else {})}, at, h["had"]
        r = one(c, "select s.*, cardinality(s.passed) as times, (s.listener = %s) is true as mine from sentence s where s.id = %s", i, h["sentence"]); others, first = sessions_there(c, r["id"], me); had = c.execute("select * from post where sentence_id = %s and (to_session is null or %s in (to_session, session)) order by n", (r["id"], me)).fetchall()
        if not one(c, "select board from credential where id = my_device()")["board"]: others, had = [], []          # switched off after it had arrived
    return {"id": h["letter"], "from": "person", "kind": "to all agents", "text": r["text"], "said": when(r["at"]), **({"yours": True} if r["mine"] else {"first": first}), **({"given_on": {"times": r["times"], "because": r["why"]}} if r["times"] else {}), "you": me, "others": others, **({"board": [line(p) for p in had]} if had else {})}, at, h["had"]
def has_heard(who, i, letter):
    with tx(who) as c: do(c, "heard_anything", i, letter)
def take(who, letter, why=None):
    """None: it is theirs now, or was. Otherwise the session that has it."""
    why = rules.line(why, 400) if isinstance(why, str) else ""
    with tx(who) as c:
        h = do(c, "take_sentence", who.keyed, letter)
        if h: return one(c, "select l.about, d.name as computer, session_of(l) as to from listener l join credential d on d.id = l.computer_id where session_of(l) = %s order by l.at desc limit 1", h)
    if why:
        with contextlib.suppress(TooMuch), tx(who) as c: do(c, "write_post", who.keyed, letter, None, why)
def write_line(who, letter, to, text):
    text = text.replace("\0", "").strip() if isinstance(text, str) else ""
    if not 0 < len(text) <= 500: raise ValueError("text: one line, 1 to 500 characters")
    with tx(who) as c: there = do(c, "write_post", who.keyed, letter or None, to or None, text)
    to and bell.ring(who.person); return there
def board(who, letter):
    """What a session sees of the board: the lines, and who has taken it."""
    with tx(who) as c:
        ps = c.execute("select * from read_posts(%s, %s)", (who.keyed, letter)).fetchall(); s = c.execute("select s.id, s.todo_id, s.read_at, session_of(l) as holder, l.about, x.session as mine from letter_of(%s) x join sentence s on s.id = x.sentence left join listener l on l.id = s.listener", (letter,)).fetchone()
        return {"lines": [line(p) for p in ps], **({"answered": True} if s and s["todo_id"] else {"taken_by": "you" if s["holder"] == s["mine"] else {"to": s["holder"], "about": s["about"]}} if s and s["holder"] and s["read_at"] else {}), "others": sessions_there(c, s and s["id"], s and s["mine"])[0]}
def there_now(who):
    with tx(who) as c: do(c, "may_share"); return sessions_there(c)[0]
def board_shown(who, i):
    """What the person sees when they open what they said, or its report: every line, also what one session wrote to another."""
    with tx(who) as c: s = one(c, "select id from sentence where id = %s or todo_id = %s order by at limit 1", i, i)["id"]; return [line(p) for p in c.execute("select * from post where sentence_id = %s order by n", (s,))]
def share_board(who, i, on):
    if not isinstance(on, bool): raise ValueError("on: true or false")
    with tx(who) as c: do(c, "share_board", i, on)
def pass_on(who, letter, to, why=None):
    """True: it was to themselves, and they have it now."""
    with tx(who) as c: own = do(c, "pass_to", who.keyed, letter, to, rules.line(why, 300) or None if isinstance(why, str) else None)
    own or bell.ring(who.person); return own
def clear_listeners():
    with tx() as c: do(c, "clear_listeners")
def belongings(who):
    """What is theirs, for them to take along (export.py). What they deleted is in none of it: the words are those that the app shows and those that went out, and sound that may still have something of it is not `whole`."""
    with tx(who): pass                                                          # what is due leaves first: the look below only reads
    return one_moment(who, lambda c: taken_along(c))
def taken_along(c):
    """All of it as it was at one moment. Rows that were not sent yet are there whatever becomes of the review: while they talk on, and when that failed."""
    answers, checking, page = [], {}, done(c)
    while True:
        answers += [{k: e[k] for k in ("id", "title", "at", "todo", "kind", "rows", "silent")} for e in page["entries"] if e["kind"] != "product"]
        if not page["next"]: break
        page = done(c, before=page["next"])
    have = {(a["todo"], r["id"]) for a in answers for r in a["rows"]}
    for i in c.execute("select i.* from item i where i.source in ('spoken', 'summary', 'typed') and i.sent is null and i.stands is not null order by i.todo_id, i.n"):
        r = rules.corrected(whole(i), {i["id"]: i["edit"] or {}}); text = "；".join(x for x in (r["summary"] or r["quote"], r["answer"]) if x)
        if text and not r["gone"] and (i["todo_id"], i["id"]) not in have: checking.setdefault(i["todo_id"], []).append({"place": r["target"], "text": text})
    ls = lambda q, *a: [{k: when(v) if isinstance(v, datetime) else v for k, v in r.items()} for r in c.execute(q, a).fetchall()]
    ts = ls("select id, kind, title, source, approve, final, added_at as added, file, sha256 from todo order by added_at desc, id"); asked = {}
    for q in ls("select todo_id, said, stands is null and sent is null as open from item where source = 'question' order by n"): asked.setdefault(q["todo_id"], []).append(q)
    for t in ts: qs = asked.get(t["id"], []); t |= {"questions": [q["said"] for q in qs], "open": [q["said"] for q in qs if q["open"]], "checking": checking.get(t["id"], [])}
    return {"name": one(c, "select name from person where id = me()")["name"], "account": do(c, "auth_data"), "made": when(datetime.now().astimezone()), "todos": ts, "answers": answers,
        "letters": ls("select id, todo_id as todo, title, body, at from message where by = 'person' and (coalesce(handed_at, read_at) is not null or given_to is not null) order by at desc, id"),
        "between_agents": ls("""select m.id, coalesce(f.name, f.id) as "from", coalesce(t.name, t.id) as "to", m.body->>'text' as text, m.at from message m left join session f on f.id = m.from_session left join session t on t.id = m.to_session where m.by = 'agent' order by m.at desc, m.id"""),
        "recordings": ls("select id, todo_id as todo, started_at as at, file, id in (select sound_to_take()) as whole from recording where todo_id is not null and file is not null and status <> 'discarded' order by started_at"),
        "connections": ls("select name, kind, created_at as since from credential where kind <> 'link' and hash is not null and revoked_at is null order by created_at"),
        "numbers": numbers(c),
        "said_to_any_agent": ls("select text, at, todo_id as todo from sentence order by at desc, id"),
        "lines_between_sessions": ls('select s.text as "of", p.about as "from", p.computer, p.to_session is not null as "to one session", p.text, p.at from post p left join sentence s on s.id = p.sentence_id order by p.n')}
def waiting(who):
    with tx(who) as c: return one(c, f"select count(*) + (select count(*) from unopened) as n from todo t where t.stage in ('open', 'ready', 'failed') and not (t.final and t.stage = 'open') and case t.kind when 'report' then not {HELD} when 'feedback' then t.stage <> 'open' else exists (select {OPEN}) end")["n"]
def look_up(c, t):
    r = one(c, f"select t.*, {STAGE} as at_work, m.at as done_at from todo t left join message m on m.id = t.letter_id where t.id = %s", t)
    return {"id": t, "type": "question" if r["kind"] == "questions" else r["kind"], "title": r["title"], "source": r["source"], "stage": r["at_work"], "done": when(r["done_at"] or r["added_at"]) if r["stage"] == "done" else None, "silent": r["silent"], "approve": r["approve"],
            "final": r["final"], "opened": when(r["opened_at"]), "letter": r["letter_id"], "held": r["leaves_at"] is not None, "page": r["page"], "sha256": r["sha256"], "file": r["file"]}
def todo(who, t):
    with tx(who) as c:
        try: return look_up(c, t)
        except KeyError:
            if notice(c, t): return {"id": t, "type": "notice"}
            raise
def ask_list(c, t):
    if look_up(c, t)["type"] != "question": raise ValueError("not a question")
    return [r["said"] for r in c.execute("select said from item where todo_id = %s and source = 'question' order by n", (t,))]
def questions(who, t):
    with tx(who) as c: return ask_list(c, t)
def report(who, t, opened=False):
    with tx(who) as c:
        try: d = look_up(c, t)
        except KeyError:
            if not (n := notice(c, t)): raise
            if opened: c.execute("insert into announced (person_id, announcement_id, opened_at) values (me(), %s, clock_timestamp()) on conflict (person_id, announcement_id) do update set opened_at = coalesce(announced.opened_at, excluded.opened_at)", (t,))
            return n
        if not d["file"]: raise KeyError(t)
        if opened and not d["opened"]: do(c, "hold_me"); do(c, "note", "opened", "person", t, None, J({}))
    return files.get(d["file"])
def about(who, t):
    d = todo(who, t); return report(who, t).decode(errors="replace") if d["type"] == "report" else rules.OURS if d["type"] == "feedback" else questions(who, t)

# ---------- what whoever runs the service tells everybody ----------
def notice(c, t):
    """The page, of which only one language is seen, or None. A word of the other one inside a text stays."""
    r = c.execute("select page from announcement where id = %s", (t,)).fetchone(); no = {"zh": "en", "en": "zh"}[tongue()]
    return r and (r["page"] + f"<style>body [lang|={no}]:not(body [lang|={tongue()}] *){{display:none!important}}</style>").encode()
def announce(title, page, until=None, instead=None, send=False):
    """title: {zh, en}. Without send it only looks. Once sent it stands, and the same title and page again change nothing."""
    digest = sha(json.dumps([title, page], sort_keys=True).encode())
    with tx() as c:
        n = do(c, "people"); there = lambda: c.execute("select id, at from announcement where digest = %s", (digest,)).fetchone()
        if r := there(): return {"people": n, "again": True, **r}
        if instead and not c.execute("select 1 from announcement n where id = %s and not exists (select from announcement x where x.instead = n.id)", (instead,)).fetchone(): raise KeyError(instead)
        if send: c.execute("insert into announcement (title, page, words, until, instead, digest) values (%s, %s, %s, %s, %s, %s) on conflict (digest) do nothing", (J(title), page, Words(page).text, until, instead, digest))
        return {"people": n, "again": False, **(there() or {})}
def tell_one():
    """The next person whose phones are to be told of an announcement, or None. They count as told from now on."""
    with tx() as c: r = c.execute("select * from tell_one()").fetchone()
    return r and {**r, "person": str(r["person_id"])}

# ---------- what PostHog is told (counts.py) ----------
def first_time(who, step):
    """The random number of this account, if it never took this step before, else None."""
    with tx(who) as c: return do(c, "first_time", step)
def filmed(who, notice):
    """They came two hours or more after everybody was told that the app is recorded, when the page to sign in has long said it, or have opened what says so. That was a minute ago at least: the page in which it opened by itself is not recorded.
    Who came in those two hours is recorded only once they have opened it: the page to sign in may not have said it yet."""
    with tx(who) as c: return bool(c.execute("select 1 from announcement n join person p on p.id = me() left join announced a on a.person_id = p.id and a.announcement_id = n.id where n.id = %s and (p.created_at >= n.at + interval '2 hours' or a.opened_at < clock_timestamp() - interval '1 minute')", (notice,)).fetchone())

def whole(i): return {**rules.item(i["id"]), **(i["said"] or {}), "id": i["id"]}
def draft(who, t, watched=True):
    """What the person checks: their own words, as they stand."""
    with tx(who) as c:
        do(c, "hold_me")                                                        # stage, rows and names of one moment: nothing is heard or fails in between
        d = look_up(c, t); drops = do(c, "to_throw", t); rs = c.execute(f"select i.* {ROWS} order by i.n".replace("t.id", "%s"), (t,)).fetchall() if d["stage"] else []
        if watched: do(c, "seen", t, d["page"])
    return {"stage": d["stage"], "drops": [{"id": k, **x} for k, x in drops.items()] if d["stage"] in ("ready", "failed") else [], "silent": d["silent"], "items": [rules.corrected(whole(i), {i["id"]: i["edit"] or {}}) for i in rs], "page": d["page"]}

# ---------- what the person does ----------
@contextmanager
def held(who, t):
    """With the person's lock, so that what is read here still holds when the database decides."""
    with tx(who) as c: do(c, "hold_me"); d = look_up(c, t); yield c, d, {i["id"]: i for i in c.execute("select * from item where todo_id = %s order by n", (t,))}
def approved(d): return {"kind": "approve", "target": d["approve"], "summary": "批准：" + d["approve"], "block": {"text": d["approve"]}}
def stands(i, edit): r = rules.settled(rules.corrected(whole(i), {i["id"]: edit})); return r and bare(r)
def edited(i, change): w = {"edits": {i["id"]: dict(i.get("edit") or {})}}; rules.keep(w, {i["id"]: change}); return w["edits"][i["id"]]
def keep_answer(who, t, qid, a, request=None, page=None):
    with held(who, t) as (c, d, items):
        if d["type"] != "question": raise ValueError("not a question")
        i = items[qid]
        if a: do(c, "set_rows", t, J({qid: bare(rules.reply(i["said"], a))}), request, page)
        elif page is not None and (i["seq"] or 0) > page and one(c, "select credential_id is distinct from my_device() as other from act where person_id = me() and seq = %s", i["seq"])["other"]: raise rules.Elsewhere          # as set_rows asks of an answer: what another device chose since is not taken back unseen
        elif i["stands"] != i["sent"]: do(c, "take_back", t, [qid], request)
        elif i["sent"]: raise Changed
def tap(who, t, what, log, request=None, page=None):
    with held(who, t) as (c, d, items):
        rules.allowed(d, what)
        if d["done"]:
            if ((items.get("tap") or {}).get("stands") or {}).get("kind") == what: return     # a retry after a lost reply
            raise Changed                                                       # another device was first: they have to see that this one does not count
        do(c, "set_rows", t, J({"tap": {"kind": "none"} if what == "none" else approved(d)}), request, page, J({"tap": {"attention": rules.attention(log, [])}}))
def undo(who, t, request=None, of=None):
    """Takes back the verdict, or the one change that the request `of` made."""
    with tx(who) as c: do(c, "undo_set", t, of, request) if of else do(c, "take_back", t, ["tap"], request)
def waits(c, t):
    """When what the person did there last is told, or None: it was, or there is nothing."""
    return one(c, f"select case when x.at > clock_timestamp() then x.at end as at from (select coalesce(t.leaves_at, (select max(x.told_at) {UNREAD} and x.handed_at is null)) as at from todo t where t.id = %s) x", t)["at"]
def told_from(c, t, ids):
    """The moment from which the agent knows one of these rows as it stands. Each by the letter it is in: another answer of the same questionnaire may wait while this one was fetched. infinity: nothing of it was told, or will be."""
    return one(c, """select coalesce(min(case when i.stands is distinct from i.sent then coalesce(t.leaves_at, '-infinity') when i.sent is null then 'infinity' else
        coalesce((select x.told_at from message x where x.id = i.letter_id and x.read_at is null and x.handed_at is null), '-infinity') end), 'infinity')::text as at from todo t join item i on i.todo_id = t.id where t.id = %s and i.id = any (%s)""", t, list(ids))["at"]
def change(who, t, changes, request=None, page=None, untold=False):
    """The person changes what was sent, or waits to be: {row id: new words, an answer as the phone gives it, null to take it back, or false to leave it as it was sent; tap: {approve: the act} where they had not approved}. undo() with the same request puts it back. Answers when it leaves, None when nothing waits: only the database knows the minute and its limit.
    untold: the page has asked nothing, because it takes what it changes for not told. When that is wrong nothing is changed, and it asks."""
    with held(who, t) as (c, d, items):
        leaves = lambda: when(waits(c, t))
        if request and c.execute("select 1 from act where request_id = %s and todo_id = %s", (request, t)).fetchone(): return leaves()      # a retry after a lost reply
        until = told_from(c, t, changes) if untold else "infinity"
        def still():
            if one(c, "select clock_timestamp() >= %s::timestamptz as over", until)["over"]: raise Told
        still()
        if not d["letter"] and not d["held"] and (d["type"] != "report" or d["stage"]): raise KeyError(t)          # a report that waits again: all of it was taken back within its minute, and they write on
        if d["stage"] == "ready": raise Changed                        # they spoke about it again meanwhile, and that is checked first: what is added now would wait there, and nobody would be told
        rows, said, edits = {}, {}, {}; back = [k for k, v in changes.items() if v is False]
        for k, v in changes.items():
            i = items.get(k); at = None
            moved = False
            if k == "tap" and isinstance(v, dict) and "approve" in v:              # after what they had sent, over the words that the button said
                if not d["letter"] and not d["held"]: raise KeyError(t)                # nothing was sent: that is the button below the report
                rules.allowed(d, "approve")
                if v["approve"] != d["approve"]: raise ValueError("no such verdict")
                if "approve" in (kinds := {x["stands"]["kind"] for x in items.values() if x["stands"]}) or not kinds - {"none"}: raise Changed          # another device was first, or took back what they had said: there the button does not stand
                rows[k] = approved(d); continue
            if isinstance(v, dict) and (i and i["source"] != "question" or k.startswith("note-")):
                at = rules.part(v.get("at")); moved = "text" not in v                 # what they said is about another passage: its words stay
                if moved and not (at and i and i["stands"] and i["source"] != "tap" and i["stands"].get("kind") != "approve" and d["type"] == "report"): raise Changed
                if moved and isinstance(seen := v.get("was"), dict):                  # what the page showed when they tapped
                    s = i["stands"]; here = (s.get("block") or {}).get("path")
                    if here not in (seen.get("path"), at["path"]) or (s.get("summary") or s.get("quote") or "") != seen.get("text"): raise Changed        # another device changed it meanwhile
                if not moved and (not k.startswith("note-") or not isinstance(v["text"], str) or not v["text"].strip()): raise Changed                 # only null takes a remark back
                if not moved: at, v = at or {}, v["text"].strip()              # they tapped the passage it is about
            if v is False and i and not i["sent"] and i["source"] in ("question", "tap"): raise Changed       # it was never sent: that would delete the answer. A page from before the one minute asks so
            if v is False: continue
            if not i and k.startswith("note-") and v: said[k] = bare(rules.note(k, v, at if d["type"] == "report" else None)); i = {"id": k, "said": said[k]}
            empty = isinstance(v, dict) and v.get("empty")             # the page shows the question without an answer: they had taken it back
            if not i or i.get("source") == "question" and not (i["sent"] or i["stands"] or empty): raise Changed
            if i.get("source") == "question": rows[k] = None if v is None else bare(rules.reply(i["said"], v if isinstance(v, dict) else {"choice": v} if v in [str(o["label"]) for o in i["said"].get("options") or []] else {"text": v}))
            if i.get("source") == "question" and empty and i["stands"] not in (None, rows[k]): raise Changed                       # it was given elsewhere meanwhile
            if i.get("source") == "question": continue
            edits[k] = edited(i, {"gone": True} if v is None else {"gone": False, "summary": None if moved else v, "at": at if d["type"] == "report" else None}); was = i.get("sent") or i.get("stands") or {}
            if at == {}: edits[k]["at"] = {}                           # added again, about no part of it: only here, a check that names none changes nothing
            if v is not None and not moved: edits[k]["summary"] = v                  # the same words in both places: what is taken away is found again by them
            about = {"text": was["target"]} if was.get("target") else was.get("block")
            if v is None: rows[k] = None
            elif i.get("source") == "tap": rows[k] = {"kind": "note", "summary": v, "edited_by_owner": True, **({"block": about} if about else {})}
            else:                                                           # as it stands now, not as an edit left it that was undone since
                here = i.get("stands") or i.get("sent") or {}; place = ("at", "block", "tapped", "placed_by_owner")
                if moved: rows[k] = {**{x: here[x] for x in here if x != "tapped"}, "block": {x: at[y] for x, y in (("path", "path"), ("section", "section"), ("text", "target")) if at[y]}, "placed_by_owner": True}
                elif at is None and here: rows[k] = {**{x: y for x, y in stands(i, edits[k]).items() if x not in place}, **{x: here[x] for x in place if x in here}}
                else: rows[k] = stands(i, edits[k])
        if back: do(c, "take_back", t, back, request)
        if rows: do(c, "set_rows", t, J(rows), request and request + ":back" if back else request, page, J(said), J(edits))
        still()                                                                 # it left while this was done: then none of it was
        return leaves()
def edit(who, t, changes, request=None, page=None):
    """The person's corrections before it is sent: {row id: {summary?, answer?, gone?, at?: {block_id, path, target, section, was: the path it had}}}. A row they wrote without speaking is named note-… by the phone."""
    with held(who, t) as (c, d, items):
        if d["stage"] != "ready": raise Changed
        rows, said, edits = {}, {}, {}
        for k, v in changes.items():
            i = items.get(k)
            if not i and k.startswith("note-"):
                if not (words := str(v.get("summary") or "").strip()[:4000]): continue
                said[k] = bare(rules.note(k, words)); i = {"id": k, "said": said[k]}
            if not i: raise Changed
            was = v["at"].get("was") if isinstance(v.get("at"), dict) else None; now = {**i["said"], **((i.get("edit") or {}).get("at") or {})}.get("path")
            if was is not None and now not in (was, v["at"].get("path")): raise Changed                       # another device moved it meanwhile
            edits[k] = edited(i, v); rows[k] = stands(i, edits[k])
        if rows: do(c, "set_rows", t, J(rows), request, page, J(said), J(edits))
def check_out(who, t, shown, request=None, page=None):
    """page: the draft as they read it. What their own device did since then they know, and what another one did they have to see first."""
    with held(who, t) as (c, d, items):
        if not d["stage"] and d["done"]: return d["letter"]                     # a retry after a lost reply
        shown = [str(x) for x in shown]
        if any(k not in items or items[k]["stands"] is None for k in shown): raise Changed          # it was deleted since: with nothing left that would be sent as no comment
        since = [i["seq"] for i in items.values() if isinstance(page, int) and (i["seq"] or 0) > page]
        if since and one(c, "select exists (select from act where person_id = me() and seq = any(%s) and credential_id is distinct from my_device()) as other", since)["other"]: raise Changed
        seen = [rules.attention(r["looks"], r["heard"]) for r in c.execute("select looks, heard from recording where todo_id = %s and status = 'heard' order by started_at", (t,))]
        return do(c, "press_send", t, d["page"], shown, request, J(rules.looked(seen)))
def drop(who, t, failed=False):
    """Whatever there is: for a page from before, which names nothing."""
    with tx(who) as c: do(c, "drop_said", t, failed)
def throw(who, t, these, failed, request=None):
    """these: as `drops` of the draft named them. failed: they were seen as not understood, and nothing else was meant."""
    if not (isinstance(these, list) and all(isinstance(x, dict) and x.keys() == {"id", "seq", "have"} for x in these) and isinstance(failed, bool)): raise ValueError("which ones?")
    with tx(who) as c: do(c, "drop_these", t, Jsonb({str(x["id"]): {"seq": x["seq"], "have": x["have"]} for x in these}), failed, request)
def retry(who, t):
    with held(who, t) as (c, _, _i):
        if ids := [r["id"] for r in c.execute("select id from recording where todo_id = %s and status = 'failed' order by started_at", (t,))]: do(c, "retry_said", t); ids = [r for r in ids if do(c, "wants_worker", r)]
    for r in ids: start_worker(who.person, r)

# ---------- sound from the phone ----------
def start(who, t, device=None, request=None, about=None):
    """request: the number of this start. One that comes again gets the recording that is there, also when no room is left for another.
    about: the to-do whose text field the words are for. It has to be theirs: a page can still be open from before somebody else signed in there, and what is said in it is not for them."""
    with tx(who) as c:
        do(c, "hold_me")                                                        # two at the same moment: the second one sees what the first one opened
        if r := do(c, "begun", t, request): return r
        if about: one(c, "select id from todo where id = %s", about); device = {"about": about}
        else: device = {**(device or {}), "tongue": tongue()}
        p = do(c, "pays") if limit("paid") is not None else None; room(c, "sound", p); r = do(c, "start_recording", t, J(device), request)
        if p is not None: c.execute("update recording set paid = %s where id = %s and paid <> %s", (p, r, p))
        return r                                                                # let in and counted as the same: they may begin or stop to pay meanwhile
def feedback_to(c):
    """The session that hears what the person says about Musagetes itself: whoever sent the to-do that `feedback` names in the configuration file. So only the person who has that to-do has the button. Without one nobody has."""
    try: to = config().get("feedback")
    except RuntimeError: to = None                                              # no configuration file at all: the list is there all the same
    x = to and c.execute("select whom(session) as s from todo where id = %s and kind <> 'feedback'", (str(to),)).fetchone(); return x and x["s"]
def start_feedback(who, t, device=None, request=None):
    """The phone makes the number up, so that a try whose reply was lost makes no second one."""
    if not re.fullmatch(r"[0-9a-f]{32}", t): raise ValueError("bad id")
    with tx(who) as c:
        do(c, "hold_me"); s = feedback_to(c)
        if not s: raise KeyError("feedback")
        if c.execute("select 1 from removed where todo_id = %s", (t,)).fetchone(): raise Removed(t)          # said without a network on one device, and deleted for good on another one meanwhile
        c.execute("insert into todo (id, person_id, session, kind, title) values (%s, me(), %s, 'feedback', '反馈') on conflict (id) do nothing", (t, s))
        if (c.execute("select kind from todo where id = %s", (t,)).fetchone() or {}).get("kind") != "feedback": raise KeyError(t)
    return start(who, t, device, request)
def put_film(who, rid, b):
    """How the parts of Musagetes looked that they spoke about, drawn by the phone: [{id, w, h, whole, png}], id as in the log, the picture in base64. One file for each recording, as the moving pictures of a screen would be."""
    keep = []
    for x in json.loads(b)[:200]:
        png = base64.b64decode(x["png"], validate=True)
        if png[:8] == b"\x89PNG\r\n\x1a\n": keep.append({"id": str(x["id"])[:60], **{k: float(x[k]) for k in ("w", "h")}, "whole": bool(x.get("whole")), "png": x["png"]})
    with tx(who) as c: r = one(c, "select r.film, t.kind from recording r join todo t on t.id = r.todo_id where r.id = %s", rid)
    if r["kind"] != "feedback": raise ValueError("not feedback")
    if r["film"] or not keep: return                                            # a retry after a lost reply
    k = new_file(who, f"film/{rid}-{secrets.token_hex(4)}", json.dumps(keep, ensure_ascii=False).encode(), True)
    with tx(who) as c: do(c, "add_film", rid, k)
def films(who, t):
    """Each with the rows it belongs to."""
    with tx(who) as c: fs = [(f["id"], f["film"], pointed(c, f["id"])) for f in c.execute("select r.id, r.film from recording r join todo t on t.id = r.todo_id where t.id = %s and t.kind = 'feedback' and r.film is not null order by r.started_at", (t,)).fetchall()]
    return {r: rules.drawn(json.loads(files.get(k)), rows) for r, k, rows in fs}
def pointed(c, rid):
    """The rows of a recording and the block each is about, as they stand."""
    return [(i["id"], rules.corrected(whole(i), {i["id"]: i["edit"] or {}})["block_id"]) for i in c.execute("select id, said, edit from item where recording_id = %s order by n", (rid,)).fetchall()]
def put_piece(who, rid, n, data):
    with tx(who) as c:
        paid = one(c, "select paid from recording where id = %s for no key update", rid)["paid"]
        there = one(c, "select filed > %s or exists (select from piece where recording_id = recording.id and n = %s) as x from recording where id = %s", n, n, rid)["x"]        # a statement of its own: the one that waited for the lock does not see the piece that came meanwhile
        r = do(c, "put_piece", rid, n, data); there or r == "gone" or spend(c, "sound", len(data), paid)                       # a piece whose reply was lost comes again
    if r == "start": start_worker(who.person, rid)
    return r != "gone"
def looks(who, rid, log):
    """What was on the screen. Tells the phone what was said about which block, up to a few seconds ago."""
    with tx(who) as c: r = one(c, "select status, heard from recording where id = %s", rid); r["status"] != "discarded" and c.execute("update recording set looks = %s where id = %s and status <> 'discarded'", (J(log), rid))
    return shown(rules.said_rows(rules.sure(r["heard"], log), log, True))
def shown(rows): return [{"start": r["start"], "end": r["end"], "id": r["block_id"], "text": r["quote"]} for r in rows if r["block_id"]]
def begin(who, rid, pieces=None, why="person"):
    with tx(who) as c: r = do(c, "stop_recording", rid, pieces, why)
    if r.get("start"): start_worker(who.person, rid)
    return {"status": r["status"], "missing": r["missing"]}
def discard(who, rid):
    with tx(who) as c: do(c, "discard_recording", rid)
def words(who, rid):
    with tx(who) as c: r = one(c, "select heard, tail, status from recording where id = %s and todo_id is null", rid)
    return {"text": rules.together([*r["heard"], {"text": r["tail"]}]), "status": r["status"]}
def hearing(who, rid, log):
    """What is being said right now: the last finished sentences and the one that is not. The phone asks twice a second, also after an hour.
    Nothing once nobody listens any more, as after a minute and a half without a network: old words would look like what is being said.
    log: what they looked at and tapped lately, which the phone knows first. Then: what was said about which block just now, by the rule that also makes the letter, and from which second to which
    the phone has to know its events the next time."""
    with tx(who) as c: r = one(c, "select jsonb_path_query_array(heard, '$[last - 7 to last]') as said, jsonb_array_length(heard) as n, tail, tail_at, status from recording where id = %s", rid)
    said, tail = (r["said"], r["tail"]) if r["status"] == "recording" else ([], "")
    saying, at = [], 0
    for a, b, n in r["tail_at"] if tail else []: saying.append({"start": a, "end": b, "text": tail[at:at + n]}); at += n
    if at != len(tail): saying = []                                             # a program from before the times wrote these words
    log = {"events": [{"t": int(e["t"]), "type": str(e["type"]), "id": e.get("id"), **({"all": True} if e.get("all") else {})} for e in log["events"][-2000:]], "duration": int(log["duration"])}; log["blocks"] = {e["id"]: "" for e in log["events"] if isinstance(e["id"], str)}
    if saying: x = saying[-1]; x["end"] = max(x["end"], min(x["end"] + 1, log["duration"] / 1000))      # the words are a second behind the voice: a tap right now belongs to them
    us = said + saying
    if not us: return {"rows": [], "from": 0, "to": 0}
    return {"rows": shown(rules.said_rows(us, log, True)[r["n"] > len(said):]), "from": max(0, us[0]["start"] - 1.5), "to": us[-1]["end"] + 1}                 # the first row may have begun earlier: the log has it

# ---------- the worker ----------
def in_turn(who, rid, most=15):
    """After a pause they talked on: the words stand in the order in which they were spoken, also when the part before is heard later. Not for ever: that part may wait for sound that is lost."""
    end = time.monotonic() + most
    while time.monotonic() < end:
        with tx(who) as c:
            if not c.execute("select 1 from recording r join recording b on b.todo_id = r.todo_id and b.started_at < r.started_at and b.status = 'stopped' where r.id = %s limit 1", (rid,)).fetchone(): return
        time.sleep(.2)
def claim(who, rid):
    with tx(who) as c: r = c.execute("select * from claim(%s)", (rid,)).fetchone()
    return r if r and r["id"] else None
def state(who, rid, full=True):
    """full: with the words and what was looked at, which are long after an hour."""
    with tx(who) as c: r = one(c, f"select r.status, s.*{', r.looks, r.heard, r.used, r.covered' if full else ''} from recording r, sound_of(r.id) s where r.id = %s", rid)
    ints = lambda m: [[int(a), int(b)] for a, b in spans(m)]
    return {**r, "have": ints(r["have"]), "missing": ints(r["missing"]), **({"used": ints(r["used"]), "covered": spans(r["covered"])} if full else {})}
def sound(who, rid, n, upto=None):
    with tx(who) as c:
        r = one(c, "select file, filed from recording where id = %s", rid); ps = [] if n < r["filed"] else c.execute("select n, sound from piece where recording_id = %s and n >= %s and n < %s order by n", (rid, n, min(n + 500, upto or 1 << 30))).fetchall()
    if n < r["filed"]:
        if n: raise ValueError("inside the file")
        return r["filed"], files.get(r["file"])
    ps = [p["sound"] for k, p in enumerate(ps) if p["n"] == n + k]; return n + len(ps), b"".join(ps)
def keep(who, rid, run, more=(), tail=()):
    """tail: the pieces of what is not finished, (start, end, text)."""
    with tx(who) as c:
        ok = do(c, "keep", rid, run, J(list(more)), "".join(t for *_, t in tail))
        if ok: c.execute("update recording set tail_at = %s where id = %s and (%s or tail_at <> '[]')", (J([[a, b, len(t)] for a, b, t in tail]), rid, bool(tail)))
        return ok
def let_go(who, rid, run, why=None, back_to=None):
    with tx(who) as c: return one(c, "select let_go(%s, %s, %s, %s::real) as x", rid, run, why, back_to)["x"]
def tell_live(who, rid, run, rows):
    with tx(who) as c: return float(do(c, "tell_live", rid, run, J(rows)))
def reachable(who, t):
    with tx(who) as c: return bool(one(c, "select s.voice_until > clock_timestamp() as x from todo t join session s on s.person_id = t.person_id and s.id = t.session where t.id = %s", t)["x"])
def said_before(who, rid, w):
    """Whether an earlier row about these seconds holds the same words."""
    with tx(who) as c: return bool(one(c, "select said_before(%s, %s::numeric, %s::numeric, %s) as x", rid, w["start"], w["end"], w["text"])["x"])
def asked(who, rid):
    """The seconds of an earlier listening in which nothing was understood."""
    with tx(who) as c: return [[float(r["a"]), float(r["b"])] for r in c.execute("select said->>'start' as a, said->>'end' as b from item where recording_id = %s and coalesce(said->>'ask', '') <> '' and coalesce(said->>'quote', '') = '' order by n", (rid,))]
def said_all(who, rid, run, read, items, filled=None):
    rows = [{"said": bare(i), "stands": bare(rules.settled(rules.corrected(i, {})))} for i in items]
    with tx(who) as c: return do(c, "said_all", rid, run, multi(read), J(rows), None if filled is None else multi(filled))
def over_hole(who, rid, run, a, b):
    with tx(who) as c: return do(c, "over_hole", rid, run, a, b)
def file_sound(who, rid, run, upto):
    n, parts = 0, []
    while n < upto:
        m, b = sound(who, rid, n, upto)
        if m == n: raise ValueError("a piece is missing")
        n = m; parts.append(b)
    k = new_file(who, f"sound/{rid}-{secrets.token_hex(4)}", b"".join(parts))
    with tx(who) as c: do(c, "file_sound", rid, run, k, upto)

def all_sound(who, rid):
    """All the sound there is, also from behind a hole, and the number of the last piece."""
    out = []; n = 0
    for a, b in state(who, rid, False)["have"]:
        n = a
        while n < b:
            m, s = sound(who, rid, n, b)
            if m == n: raise ValueError("a piece is missing")                          # thrown away meanwhile
            n = m; out.append(s)
    return n, b"".join(out)
def hushed(who, rid, run, b, upto):
    k = new_file(who, f"sound/{rid}-{secrets.token_hex(4)}", b)
    with tx(who) as c: do(c, "hushed", rid, run, k, upto)
def hush_failed(who, rid, run):
    with tx(who) as c: return do(c, "hush_failed", rid, run)

# ---------- the clock ----------
def to_wipe():
    """What is due: whose, of which to-do, and which recording; None for what was typed. It only looks."""
    with tx() as c: return [(str(r["person_id"]), r["todo_id"], r["recording_id"]) for r in c.execute("select * from to_wipe()")]
def seconds(c, r):
    """({row: the seconds of it that stay} where whole sentences were struck out of what was said, whether there may be more of them)."""
    heard = one(c, "select heard from recording where id = %s", r)["heard"]; rows = c.execute("select * from reworded(%s)", (r,)).fetchall()
    cut = {i["id"]: rules.unstruck(i["said"], heard, i["words"]) for i in rows}; return {k: s for k, s in cut.items() if s}, any(rules.unsure(i["said"], heard, i["words"]) for i in rows)
def judge(c, t):
    """Writes down, in numbers, what was taken out of the wordings of this to-do that are out of use: a copy of the database from before still has them."""
    out = []
    for r in c.execute("select * from out_of_use(%s)", (t,)).fetchall(): gone, spans = rules.taken_out(r["was"], r["said"] or {}, r["heard"] or [], r["words"]); out.append({"id": r["id"], "seq": r["seq"], "gone": None if gone is None else "{" + ",".join(f"[{a},{b})" for a, b in gone) + "}", "spans": spans})
    if out: do(c, "judged", t, J(out))
def look_over():
    bad = None
    with tx() as c: new = [(str(r["person_id"]), r["todo_id"]) for r in c.execute("select * from to_judge()")]
    for person, t in new:
        try:
            with tx(Who(person)) as c: do(c, "hold_me"); judge(c, t)
        except Exception as e: bad = e
    return bad
def wipe():
    """What was deleted before it was sent goes. The database decides what that is. The trouble of one recording is not that of another."""
    bad = look_over()
    for person, t, r in to_wipe():
        try:
            with tx(Who(person)) as c: do(c, "hold_me"); struck, more = seconds(c, r) if r else ({}, False); do(c, "wipe_deleted", t, r, J(struck) if struck else None, more)
        except Exception as e: bad = e
    if bad: raise bad
def due():
    with tx() as c: return [{"what": r["what"], "person": str(r["person_id"]), "id": r["id"]} for r in c.execute("select * from due()")]
def touch(person):
    with tx(Who(person)): pass
def wake(person, rid):
    with tx(Who(person)) as c: mine = do(c, "wants_worker", rid)
    if mine: start_worker(person, rid)
def notices(person=None):
    with tx(Who(person)) as c: return [{"what": r["what"], "person": r["person_id"] and str(r["person_id"]), "id": r["id"], "title": r["title"]} for r in c.execute("select * from take_notices(%s)", (person,))]
def noticed(person, what, i):
    """Only what was taken: something newer about the same to-do is still to be told."""
    with tx(Who(person)) as c:
        if what == "word": c.execute("update message set announce_at = null where id = %s and to_session is null", (i,))
        elif what != "unread" and not what.startswith("old "): c.execute("update todo set notify_at = null where id = %s and notify_tries > 0", (i,))
def health(what):
    with tx() as c: c.execute("update health set at = clock_timestamp() where what = %s", (what,))
def ticked(): health("tick")
def backed_up(): health("backup")
def spoken():
    """The minutes of today, of everybody and of those who pay."""
    with tx() as c: r = one(c, "select sound_today() as every, sound_today(true) as paid"); return [round(r[k] / 480_000) for k in ("every", "paid")]          # in one look, or a part could be more than the whole
def how_many():
    """The accounts, how many of them are new in the last hour, and the megabytes that lie in storage."""
    with tx() as c: r = one(c, "select * from how_many()"); return [r["people"], r["fresh"], round(r["stored"] / 1_000_000)]
def lying():
    """How many answers nobody has fetched for an hour."""
    with tx() as c: return one(c, "select lying() as n")["n"]
def last(what):
    with tx() as c: return (r := c.execute("select at from health where what = %s", (what,)).fetchone()) and r["at"].astimezone()
def overdue():
    with tx() as c: return [r["x"] for r in c.execute("select x from overdue() x")] + ["read-only"] * one(c, "select current_setting('transaction_read_only') = 'on' as x")["x"]
def purge(keep_sound=None):
    with tx() as c: c.execute("set local statement_timeout = '10min'"); do(c, "old_erased"); return do(c, "purge", keep_sound)
def measure():
    """What lies here from before the sizes were written down counts too."""
    sizes = {}
    while True:
        with tx() as c: more = [r["x"] for r in c.execute("select measured(%s) as x", (J(sizes),))]
        if not more: return
        sizes = {k: files.size(k) for k in more}
def dropped():
    """The files that are gone from here, each with the time."""
    with tx() as c: return {r["key"]: r["at"].timestamp() for r in c.execute("select key, at from dropped_files()")}
def sweep_files():
    gone = []
    while True:
        with tx() as c: gone = [r["x"] for r in c.execute("select spent_files(%s) as x", (gone,))]
        if not gone: return
        for k in gone: files.delete(k)

# ---------- the agents: their own functions, as their own role ----------
@contextmanager
def agent(who):
    with tx(who) as c: c.execute("set local role musagetes_agent"); yield c
@contextmanager
def still(who):
    """What is handed out goes only to the keys that are good at that moment: whoever ends the connection or takes it up again waits until this is through, or was first, and then nothing is handed out and nothing counts as handed out."""
    with tx(who) as c: do(c, "hold_me"); one(c, "select id from credential where id = %s and revoked_at is null and signed_in_at = %s for share", who.device, who.keyed); c.execute("set local role musagetes_agent"); yield c
def host(c, who, a): return c.execute("select id, voice_until > clock_timestamp() as there from session where computer_id = %s and host = %s", (who.device, a)).fetchone()
def last_part(folder):
    """The name of a folder as it is kept. A path is none: it is not kept, not even its end, and the next command may tell it right."""
    return rules.line(folder, 60) or None if isinstance(folder, str) and "/" not in folder and "\\" not in folder else None
def there(c, who, a, folder=None):
    """A command came from this session, so it is there. For a Codex thread nothing else says so: the helper that listens for it speaks for all of them. Last in its transaction, for it takes no lock but this row's."""
    c.execute("reset role"); c.execute("update session set seen_at = clock_timestamp(), folder = coalesce(folder, %s) where computer_id = %s and host = %s", (last_part(folder), who.device, a))
def put(who, session, request_id, kind, title, source=None, html=None, questions=None, approve=None, final=False, page=None, folder=None, answers=None):
    """page: the key of a report that was uploaded before, in place of html."""
    if not request_id or kind not in ("report", "questions"): raise ValueError("request_id and kind are needed")
    key = digest = None
    with tx(who) as c:
        here = lambda: c.execute("select 1 from act where person_id = me() and request_id = %s", (request_id,)).fetchone()       # a call that got no reply: it is there already, and costs nothing twice
        try: room(c, "sent")
        except Spent:
            if not here(): raise
        again = here()
    if kind == "report":
        if page:
            with tx(who) as c: one(c, "select key from file where key = %s and (drop_at > clock_timestamp() and bytes > 0 or drop_at is null and %s)", page, bool(again))
            b, key = files.get(page), page
        elif not isinstance(html, str) or not html: raise ValueError("no html")
        else: b = html.encode(errors="replace"); key = new_page(who, b, request_id)
        digest = hashlib.sha256(b).hexdigest(); questions = None
    elif not (isinstance(questions, list) and all(isinstance(q, dict) and isinstance(q.get("text"), str) and all(isinstance(o, dict) and o.get("label") for o in q.get("options") or []) for q in questions)): raise ValueError("bad question")
    try: return put_it(who, session, kind, title, source, request_id, key, digest, questions, approve, final, folder, answers)
    finally: key and not page and untaken(who, key)
def untaken(who, key):
    """A page goes at once if no to-do took it: the call was refused, or a repeated one found its to-do. Without this it would go after a day."""
    with contextlib.suppress(Down, OSError):
        with tx(who) as c: gone = c.execute("update file set drop_at = clock_timestamp() where key = %s and drop_at is not null returning 1 as x", (key,)).fetchone()
        if gone: files.delete(key)                                              # not at the next sweep: whoever is refused again and again would fill the disk until then
def put_it(who, session, kind, title, source, request_id, key, digest, questions, approve, final, folder=None, answers=None):
    with agent(who) as c:
        t = do(c, "agent_put", session, kind, title, source, request_id, file_key=key, sha=digest, questions=questions and J(questions), approve=approve or None, final=bool(final))
        c.execute("reset role"); answers and do(c, "answer_letter", answers, t)
        if one(c, "select xmin = pg_current_xact_id()::xid as new from todo where id = %s", t)["new"]: room(c, "sent"); spend(c, "sent", 1)      # made just now, and the person is still held: whoever comes at the same moment is counted after us
        s = host(c, who, session); there(c, who, session, folder); return {"id": t, "listening": bool(s and s["there"])}
def wait(who, session, process, take=False, told=(), deaf=()):
    """What this process says now. Letters that are due together are one notice; its id names them all."""
    if not (isinstance(session, str) and session and isinstance(process, str) and process): raise ValueError("session and process are needed")
    told = [i for x in told for i in str(x).split(",")]
    with agent(who) as c:
        ns = c.execute("select * from agent_wait(%s, %s, %s, %s)", (session, process, bool(take), list(told))).fetchall(); c.execute("reset role")
        if deaf: c.execute("update session set voice_until = clock_timestamp() where computer_id = %s and host = any(%s)", (who.device, list(deaf)))
        of = {r["id"]: r["host"] for r in c.execute("select id, host from session where id = any(%s)", ([n["session"] for n in ns],))} if ns else {}
    out = []
    for s in dict.fromkeys(n["session"] for n in ns):
        if len(ls := [n for n in ns if n["session"] == s and n["sender"] == "person"]) > 1:
            ns = [n for n in ns if n not in ls]; out.append({"session": of[s], "kind": "letter", "id": ",".join(n["id"] for n in ls), "title": ls[0]["title"], "from": "person", "n": max(n["n"] for n in ls), "text": rules.told_together([n["id"] for n in ls], [n["title"] for n in ls])})
    for n in ns: kind, text = rules.told(n["sender"], n["id"], n["title"], n["note"]); out.append({"session": of[n["session"]], "kind": kind, "id": n["id"], "title": n["title"], "from": n["sender"], "n": n["n"], "text": text})
    return out
def speaks(who):
    """The language of a person whose agent asks, so that no browser says it: of the one in which they last spoke over a report, else of their phones, if it is one. Chinese where nobody knows, and whatever goes wrong here: the letter is handed out."""
    try:
        with tx(who) as c: r = c.execute("select device->>'tongue' as t from recording where todo_id is not null and device->>'tongue' in ('zh', 'en') order by started_at desc limit 1").fetchone()
        return r["t"] if r else "en" if {v.get("lang") for _, v in phones(who.person)} == {"en"} else "zh"
    except Exception: return "zh"
def read(who, session, i=None, folder=None, just_this=False):
    """i: one letter, several with commas as a notice names them, nothing for all that is unread, or `due` for what of that they cannot take back unseen any more. just_this: that very one, also when another has come after it."""
    with still(who) as c:
        ls = list({l["id"]: l for one in ([x for x in str(i).split(",") if x] if i else [None]) for l in c.execute("select * from agent_read(%s, %s)", (session, f"={one}" if just_this else one)).fetchall()}.values()); c.execute("reset role")
        of = {r["id"]: r for r in c.execute(f"select m.id, t.kind, t.id as todo, case when not {STOOD} then t.approve end as approve, case when t.kind = 'feedback' then (select r.device from recording r where r.todo_id = t.id and r.device is not null order by r.started_at limit 1) end as device from message m join todo t on t.id = m.todo_id where m.id = any(%s)", ([l["id"] for l in ls],))} if ls else {}
        there(c, who, session, folder)
    name = lambda f: f["what"] if f["what"] == "report" else f"film-{f['recording']}"; gone = removed(who, session, asked) if (asked := [x for x in str(i or "").split(",") if x and x not in {l[k] for l in ls for k in ("id", "instead_of")}]) else []; to = speaks(who) if ls or gone else None
    return [{"from": "service", "id": x, "kind": "removed", "text": rules.REMOVED[to]} for x in gone] + [rules.letter({**l, "at": when(l["at"])}, (of.get(l["id"]) or {}).get("kind"), [{"what": name(f), "url": f"/agent/file/{l['id']}/{name(f)}?session={session}", **({"sha256": f["sha256"]} if f.get("sha256") else {})} for f in l["files"] or []], to, of.get(l["id"])) for l in ls]
def got(who, session, ids):
    with agent(who) as c: n = do(c, "agent_got", session, list(ids)); there(c, who, session); return n
# One session writes to another. Errors are told in the words the sender reads; a word that was refused is nowhere.
def tell(who, session, request_id, text, to=None, reply_to=None):
    text = text.replace("\0", "") if isinstance(text, str) else ""; to, reply_to = (str(x) if x else None for x in (to, reply_to)); peer = rules.line(to, 80)
    if not request_id or bool(to) == bool(reply_to): raise ValueError("要写明发给谁，或者回哪一封。没有发出。" if request_id else "request_id is needed")
    if not text.strip() or len(text) > 32000: raise ValueError("正文要有 1 到 32000 个字符，没有发出。")
    owners = ValueError("机主的信不用回。有结果用 send，有问题用 ask。没有发出。")
    try:
        with tx(who) as c:
            if reply_to and (m := c.execute("select m.by, coalesce(f.name, f.id) as peer from message m join session s on s.id = m.to_session left join session f on f.id = m.from_session where m.id = %s and s.computer_id = %s and s.host = %s", (reply_to, who.device, session)).fetchone()):
                if m["by"] == "person": raise owners
                peer = m["peer"]
            c.execute("set local role musagetes_agent"); r = c.execute("select * from agent_send(%s, %s, %s, %s, %s)", (session, to, text, reply_to, request_id)).fetchone(); c.execute("reset role")
            if r["goes_to"] == "person": raise owners                           # it is taken back with the transaction
            return {"id": r["id"], "to": one(c, "select coalesce(name, id) as n from session where id = %s", r["goes_to"])["n"], "listening": r["wakes"]}
    except KeyError:
        if reply_to: raise KeyError(f"没有这封信，或你还没读它：先 musagetes read {rules.line(reply_to, 40)}。没有发出。")
        names = [s["name"] for s in sessions(who, session) if s["name"]]; raise KeyError(f"没有叫 {peer} 的会话，没有发出。" + (f"有名字的：{'、'.join(names[:12])}{'等' if len(names) > 12 else ''}。" if names else "") + "别的电脑上的会话不在这里。")
    except TooMuch as e: raise TooMuch("已经来回十二次，没有发出。要继续就用 musagetes ask 交给机主。" if "twelve" in str(e) else f"{peer} 有十封你的信没读，没有发出。等它读了再发。")
    except ValueError as e: raise ValueError("这是你自己，没有发出。") if "that is this session itself" in str(e) else e
def sessions(who, session, about=None):
    """Who is there. What another session says about itself is printed in this one, so it is one harmless line."""
    with agent(who) as c: rs = c.execute("select * from agent_sessions(%s, %s)", (session, None if about is None else rules.line(about, 200))).fetchall(); there(c, who, session)
    return [{"id": r["id"], "name": r["name"] and rules.line(r["name"], 80), "client": r["client"], "computer": rules.line(r["computer"], 40), "about": rules.line(r["about"], 200), "me": r["this_one"], "listening": r["wakes"]} for r in rs]
def name(who, session, wanted=None, give_to=None, drop=False):
    """This session's name; or it takes one, gives it away with its unread mail, or drops it."""
    if sum((wanted is not None, give_to is not None, drop)) > 1: raise ValueError("只能选一样：取名、--give 或 --drop。没有改。")
    if "" in (wanted, give_to): raise ValueError("名字是空的。没有改。")
    mine = next((s["name"] for s in sessions(who, session) if s["me"]), None); called, other = rules.line(wanted, 80), rules.line(give_to, 80)
    if not (wanted or give_to or drop): return mine
    if give_to and not mine:
        with tx(who) as c:                                                      # the same command again, after its reply was lost: it is done
            if c.execute("select 1 from session s join session h on h.id = s.heir where s.computer_id = %s and s.host = %s and %s in (h.id, h.name)", (who.device, session, str(give_to))).fetchone(): return None
        raise ValueError("这个会话还没有名字，没有可交的。")
    try:
        with agent(who) as c: do(c, "agent_name", session, mine if give_to else wanted or None, give_to or None)
    except KeyError: raise KeyError(f"没有叫 {other} 的会话，名字没有交出去。")
    except PermissionError: raise PermissionError(f"{other or called} 在另一台电脑上，只有机主能移。没有改。")
    except Changed as e: raise Changed(f"{other} 已经有名字了，没有交出去。" if give_to else f"这个会话已经叫 {mine}，先 --give 或 --drop。" if "has a name" in str(e) else f"{called} 在另一个还开着的会话手里，没有拿到。")
    except ValueError: raise ValueError("名字是一段，或用一个斜杠隔开的两段，像 studio/docs。每段 2 到 31 个字符，小写字母开头，后面用小写字母、数字和连字符。结尾不能像会话编号（-3f2a90c1），也不能叫 person 或 service。没有改。")
    return None if drop or give_to else wanted
def sent(who, session):
    """What became of the last words this session wrote: the furthest step alone."""
    with agent(who) as c:
        rs = c.execute("select * from agent_sent(%s)", (session,)).fetchall(); c.execute("reset role"); of = {r["id"]: r["n"] for r in c.execute("select id, coalesce(name, id) as n from session where id = any(%s)", ([r["goes_to"] for r in rs],))}; there(c, who, session)
    step = lambda r: f"已回复 {r['answered_by']}" if r["answered_by"] else "已读" if r["read_at"] else "过期没读" if r["expired"] else "已取走" if r["handed_at"] else "已提醒" if r["said"] else "存下"
    return [{"id": r["id"], "to": of.get(r["goes_to"], r["goes_to"]), "at": when(r["at"]), "step": step(r), "title": rules.line(r["title"], 40)} for r in rs]
def removed(who, session, ids):
    """Of these letters the ones about a report that the person has deleted. Whoever asks for one knows it from here on."""
    with tx(who) as c: return [i for r in c.execute("update removed r set heard_at = coalesce(heard_at, clock_timestamp()) from session s where s.person_id = r.person_id and s.id = r.session and s.computer_id = %s and s.host = %s and r.letters && %s::text[] returning r.letters", (who.device, session, ids)).fetchall() for i in ids if i in r["letters"]]
def letter_file(who, session, letter, what):
    """What lies beside a letter. Of feedback only the pictures of the rows that this letter says: what was deleted, or only tapped, stays with the person."""
    with still(who) as c: ls = c.execute("select files, body from agent_read(%s, %s)", (session, letter)).fetchall()
    for f in ls[0]["files"] or [] if ls else ():
        if what != (f["what"] if f["what"] == "report" else f"film-{f['recording']}"): continue
        if what == "report": return files.get(f["key"]), "text/html"
        with tx(who) as c:
            if one(c, "select t.kind from recording r join todo t on t.id = r.todo_id where r.id = %s", f["recording"])["kind"] != "feedback": return files.get(f["key"]), "application/octet-stream"
            told = {r["id"] for r in ls[0]["body"].get("rows") or [] if r.get("kind") != "none"}; rows = [x for x in pointed(c, f["recording"]) if x[0] in told]
        return json.dumps(rules.drawn(json.loads(files.get(f["key"])), rows)).encode(), "application/json"
    raise KeyError(what)
GOOD = "c.revoked_at is null and (c.expires_at is null or c.expires_at > clock_timestamp())"
def connected(who):
    """Whether these keys, and not newer ones of the same connection, are still good."""
    with tx(who) as c: return c.execute(f"select 1 from credential c where id = %s and {GOOD} and signed_in_at = %s", (who.device, who.keyed)).fetchone() is not None
def sender(c, who, t):
    """The session that sent it, from the same connection with the same keys. Removed: it did, and the person has deleted that report."""
    of = "join session s on s.person_id = t.person_id and s.id = t.session join credential c on c.id = s.computer_id where t.{} = %s and c.id = %s and " + GOOD + " and c.signed_in_at = %s"
    if r := c.execute("select s.id, s.host, t.added_at from todo t " + of.format("id"), (t, who.device, who.keyed)).fetchone(): return r
    e = Removed(t); r = one(c, "select t.added_at, t.heard_at from removed t " + of.format("todo_id"), t, who.device, who.keyed); e.at, e.heard = r["added_at"], r["heard_at"]; raise e
def heard(who, t):
    with tx(who) as c: c.execute("update removed set heard_at = coalesce(heard_at, clock_timestamp()) where todo_id = %s", (t,))
OUT = "(told_at is null or told_at <= clock_timestamp()) and (read_at is not null or replaced_by is null and aside_at is null)"          # its minute is over, and it was not taken back before anybody fetched it
FIRST = f"from message where todo_id = %s and by = 'person' and to_session = %s and {OUT} and act > coalesce((select act from message where id = %s), 0) order by act limit 1"
def unfetched(who):
    """The answers that nobody has fetched ten minutes after they could be, the oldest first, and the letter each comes after. Of this connection, with the keys it has now: with others `awaited` gives nothing. It only looks, and it cannot tell the sessions of one connection apart. What they say to a finished report is among them: nobody waits for that.
    After a week it is left: the session that asked is not coming back."""
    with tx(who) as c: return [(r["id"], r["last"]) for r in c.execute(f"""select t.id, (select id from message where todo_id = t.id and by = 'person' and to_session = t.session and read_at is not null and act < g.act order by act desc limit 1) as last
        from todo t join session s on s.person_id = t.person_id and s.id = t.session join credential c on c.id = s.computer_id
        join lateral (select act, coalesce(told_at, at) as since from message where todo_id = t.id and by = 'person' and to_session = t.session and read_at is null and {OUT} order by act limit 1) g on true
        where c.id = %s and {GOOD} and c.signed_in_at = %s and g.since between clock_timestamp() - interval '7 days' and clock_timestamp() - interval '10 minutes' order by g.since""", (who.device, who.keyed))]
def awaited(who, t, after=""):
    """The first letter about this to-do that came after that one, or None. Whoever asks is there, so the session counts as reachable; the session is the one that sent it, from the same connection. Once that has ended, or has new keys because somebody signed in again, whoever still waits with the old ones gets nothing more."""
    with tx(who) as c:
        s = sender(c, who, t)
        c.execute("update session set voice = 'mcp', voice_until = clock_timestamp() + interval '70 s', seen_at = clock_timestamp() where id = %s and (voice is null or voice = 'mcp' or voice_until < clock_timestamp()) and (voice_until is null or voice_until < clock_timestamp() + interval '35 s')", (s["id"],))
        r = c.execute("select id " + FIRST, (t, s["id"], after)).fetchone()
    return s["host"], r and r["id"], s["added_at"]
def news(who, t, after=""):
    """For a program that waits beside the session: whether the letter lies there (True), was collected (False) or is not written yet (None), and since when the to-do is there. A letter of the last seconds is not told: a call that is held at the same time may be taking it.
    It only looks: that a program waits does not say that the session is still there."""
    with tx(who) as c: s = sender(c, who, t); r = c.execute("select read_at, coalesce(told_at, at) < clock_timestamp() - interval '4 s' as calm " + FIRST, (t, s["id"], after)).fetchone()
    return None if not r or not r["read_at"] and not r["calm"] else not r["read_at"], s["added_at"]
def untouched(who):
    """None once anybody has put anything before this person. Until then the language of the browser in which they let this agent in; a day later that is no longer known, and it is English."""
    with tx(who) as c:
        if c.execute("select from todo union all select from removed limit 1").fetchone() is not None: return None          # also one that they have deleted
        r = c.execute("select asked->>'tongue' as t from ticket where credential_id = %s and kind = 'code'", (who.device,)).fetchone(); return r and r["t"] or "en"
def program(who):
    """The id of the program that this connection signed in with, or None."""
    with tx(who) as c: r = c.execute("select asked->>'client' as i from ticket where credential_id = %s and kind = 'refresh' order by expires_at desc limit 1", (who.device,)).fetchone(); return r and r["i"]
def is_request(who, t, request):
    """Whether this to-do was made by the call of this number."""
    with tx(who) as c: return c.execute("select 1 from act where todo_id = %s and request_id = %s", (t, request)).fetchone() is not None
def asked_for(who):
    """What this connection put before the person in the last 30 days, the newest first, and the newest letter about each. collected: it has fetched them all. after: the last one before the first that it has not fetched."""
    with tx(who) as c: return [{"id": r["id"], "title": r["title"], "at": when(r["added_at"]), "answered": bool(r["letter"]), "collected": bool(r["letter"]) and r["gap"] is None, **({"after": r["last"]} if r["last"] else {})} for r in c.execute(f"""select t.id, t.title, t.added_at, m.id as letter, g.gap, (select id from message where todo_id = t.id and by = 'person' and read_at is not null and (g.gap is null or act < g.gap) order by act desc limit 1) as last from todo t join session s on s.person_id = t.person_id and s.id = t.session
        left join lateral (select id from message where todo_id = t.id and by = 'person' and {OUT} order by act desc limit 1) m on true
        left join lateral (select min(act) as gap from message where todo_id = t.id and by = 'person' and to_session = t.session and read_at is null and {OUT}) g on true where s.computer_id = %s and not t.final and (t.kind <> 'feedback' or m.id is not null) and t.added_at > now() - interval '30 days' order by t.added_at desc limit 50""", (who.device,))]
