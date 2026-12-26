"""The only file with SQL. A call is one transaction for one person: whatever was due has left before anything is read or changed.
What a function takes and gives is in backend/contract.md, what the database decides in backend/schema.sql."""
import base64, contextlib, functools, hashlib, hmac, json, os, secrets, subprocess, threading, time
from contextlib import contextmanager
from datetime import datetime
from html.parser import HTMLParser
from typing import NamedTuple
from urllib.parse import urlparse
import psycopg
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
import rules
import files
from config import ROOT, config, database
from files import Down                         # the database or the bucket does not answer
from rules import Changed, bare
from words import say

class Who(NamedTuple): person: str | None = None; device: str | None = None
class TooMuch(Exception): pass
class Spent(Exception): """A limit of this installation is reached. what: sound, sent or files; today: the sound of all together."""
class MoreSound(Exception): pass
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
def dsn():
    if d := database(): return d
    raise RuntimeError("no database is named: put `database` into the configuration file")
@contextmanager
def tx(who=Who()):
    if not ROOM.acquire(timeout=10): raise Down("busy")
    c = None
    try:
        while True:
            try: c = IDLE.pop(); kept = True
            except IndexError: c = psycopg.connect(dsn(), autocommit=True, prepare_threshold=None, row_factory=dict_row, connect_timeout=5); kept = False
            try: c.execute("begin"); c.execute("select begin_as(%s, %s)", who); break
            except psycopg.Error:
                if not (kept and c.closed): raise                               # the database was started again since this one was used
        yield c
        c.execute("commit")
    except psycopg.Error as e: raise worded(e) from e
    finally:
        if c and not c.closed:
            try:
                if c.info.transaction_status: c.execute("rollback")
                IDLE.append(c)
            except psycopg.Error: c.close()
        ROOM.release()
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
    """From `limits` in the configuration file: speech_minutes and reports in 30 days, storage_mb, each for one person; speech_minutes_a_day_for_all. None: no limit."""
    try: return (config().get("limits") or {}).get(name)
    except RuntimeError: return None
def spend(c, what, n):
    c.execute(f"insert into used (person_id, {what}) values (me(), %s) on conflict (person_id, day) do update set {what} = used.{what} + excluded.{what}", (n,))
def room(c, what):
    """Refuses what begins now. What has begun goes on: words that were said are never dropped for a limit."""
    name, per = {"sound": ("speech_minutes", 480_000), "sent": ("reports", 1), "files": ("storage_mb", 1_000_000)}[what]      # 64 kbit/s, as the phone records: 480 kB a minute
    if what == "sound" and (all_ := limit("speech_minutes_a_day_for_all")) is not None and do(c, "sound_today") >= all_ * per: raise Spent("today")
    if (most := limit(name)) is None: return
    n = one(c, "select coalesce(sum(bytes), 0) as n from file where person_id = me() and (drop_at is null or drop_at > clock_timestamp())" if what == "files" else f"select coalesce(sum({what}), 0) as n from used where day > current_date - 30")["n"]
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
    with tx() as c: r = c.execute("select * from sign_in(%s)", (secret,)).fetchone()
    return r and (Who(str(r["person_id"]), r["credential_id"]), r["kind"])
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
def device(who, sub, lang="zh"):
    """True for a phone that is new here. lang: what it is told in."""
    v = {"endpoint": sub["endpoint"], "keys": {k: sub["keys"][k] for k in ("p256dh", "auth")}, "lang": lang}; i = hmac.new(seal_key(), v["endpoint"].encode(), hashlib.sha256).digest(); push = seal(v), i, urlparse(v["endpoint"]).hostname
    with tx(who) as c:
        do(c, "hold_me"); known = c.execute("select id from credential where push_id = %s and revoked_at is null", (i,)).fetchone()
        if known and who.device in (None, known["id"]): c.execute("update credential set push = %s where id = %s", (push[0], known["id"])); return False
        c.execute("update credential set push = null, push_id = null, push_host = null where push_id = %s", (i,))
        if who.device: c.execute("update credential set push = %s, push_id = %s, push_host = %s where id = %s and kind = 'browser'", (*push, who.device))
        else: c.execute("insert into credential (person_id, kind, push, push_id, push_host) values (me(), 'browser', %s, %s, %s)", push)
        return not known
def phones(person):
    with tx(Who(person)) as c: rs = c.execute("select id, push from credential where push is not null and revoked_at is null").fetchall()
    return [(r["id"], unseal(r["push"])) for r in rs]
def forget_phone(person, i):
    with tx(Who(person)) as c: c.execute("update credential set push = null, push_id = null, push_host = null where id = %s", (i,))

# ---------- agents that came in by the MCP address ----------
def give_code(who, asked):
    """For ten minutes and one use. asked: client, redirect, challenge, name, renews."""
    code = secrets.token_urlsafe(32)
    with tx(who) as c: c.execute("insert into ticket (hash, person_id, kind, asked, expires_at) values (%s, me(), 'code', %s, clock_timestamp() + interval '10 min')", (sha(code.encode()), J(asked)))
    return code
def keys(fn, *a):
    """fn: trade_code or renew_keys. The new access and refresh key, or None."""
    new = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    with tx() as c: return new if do(c, fn, *a, *(k.encode() for k in new)) else None
def connections(who):
    """Phones, browsers and agents that may come in, the last one first."""
    with tx(who) as c: return [{"id": r["id"], "kind": r["kind"], "name": r["name"], "since": when(r["created_at"]), "this": r["id"] == who.device} for r in c.execute("select id, kind, name, created_at from credential where kind <> 'link' and hash is not null and revoked_at is null order by created_at desc")]
def connected(who):
    with tx(who) as c: return bool(c.execute("select 1 from credential where id = %s and revoked_at is null", (who.device,)).fetchone())
def called(who):
    with tx(who) as c: return one(c, "select name from person where id = me()")["name"]
def disconnect(who, i):
    with tx(who) as c:
        r = one(c, "update credential set revoked_at = clock_timestamp() where id = %s and kind <> 'link' and revoked_at is null returning kind", i)
        if r["kind"] == "computer": do(c, "end_connection", who.person, i)
def forget(who):
    """The person goes, and all that is theirs with them. Their files follow with the next sweeps. What no report has taken yet may still be on its way to where it lies: a little later, or it would arrive after it was deleted."""
    for tries in (2, 1, 0):
        try:
            with tx(who) as c:
                do(c, "hold_me"); c.execute("select from recording where person_id = me() order by id for update")          # before the files, as whoever puts a sound away: the other way round the two wait for each other
                c.execute("update file set drop_at = least(drop_at, clock_timestamp() + interval '10 min') where person_id = me() and drop_at is not null"); c.execute("delete from person where id = me()"); return
        except Down as e:                                                       # the clearing up goes through many recordings, whoever they belong to, and may have held one: nothing was deleted yet, so once more from the start
            if not tries or getattr(e.__cause__, "sqlstate", None) != "40P01": raise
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
def speech(p):
    """Their sound may go to the speech service that this installation names."""
    with tx(Who(p)) as c: c.execute("update person set speech_allowed_at = coalesce(speech_allowed_at, now()) where id = me()")
    return p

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
DONE = f"""select x.*, d.final, (select jsonb_build_object('name', s.name, 'id', s.id, 'folder', s.folder, 'client', split_part(s.host, ':', 1), 'program', (select c.name from credential c where c.id = s.computer_id)) from session s where s.person_id = d.person_id and s.id = d.session) as asker from (
    select m.id, m.title, coalesce((select a.at from act a where a.person_id = m.person_id and case when t.leaves_at is not null and (t.kind = 'questions' or t.letter_id = m.id) then a.seq = t.page else a.seq = m.act and m.told_at is not null end), m.at) as at,
      m.todo_id, m.body, coalesce(m.read_at, m.aside_at) is not null as picked, t.kind, t.page, {STAGE} as at_work, t.kind = 'questions' or t.letter_id = m.id as latest, false as unread,
      coalesce(t.kind = 'questions', m.body @? '$.rows[*].question') as asked, coalesce(m.told_at, m.at) as tells from message m left join todo t on t.id = m.todo_id
      where m.by = 'person' and not {UNTOLD.replace("%s", "m")} and case when t.kind = 'questions' then exists (select from item i where i.todo_id = t.id and i.source in ('question', 'typed') and i.sent is not null)
          and m.id = (select x.id from message x where x.todo_id = t.id and x.by = 'person' and not {UNTOLD.replace("%s", "x")}
            order by exists (select from jsonb_array_elements(x.body->'rows') r where r->>'id' not like 'note-%%') desc, coalesce(x.body->'rows', '[]') <> '[]' desc, x.at desc, x.id desc limit 1)
        else m.replaced_by is null and m.body ? 'rows' end
    union all select t.id, t.title, t.added_at, t.id, null, null, 'product', t.page, null, false, t.opened_at is null, false, null from todo t where t.final and {STAGE} is null and not {HELD}        -- what was said about it stands there in its place
      and not exists (select from message m where m.todo_id = t.id and m.by = 'person' and m.replaced_by is null and m.body ? 'rows' and not {UNTOLD.replace("%s", "m")})
    union all select t.id, t.title, (select a.at from act a where a.person_id = t.person_id and a.seq = t.page), t.id, jsonb_build_object('rows', (select jsonb_agg(i.stands || jsonb_build_object('id', i.id) order by i.n) from item i where i.todo_id = t.id and i.stands is not null)),
      false, t.kind, t.page, null, true, false, t.kind = 'questions', t.leaves_at from todo t where {HELD}) x left join todo d on d.id = x.todo_id
  where (%(at)s::timestamptz is null or (x.at, x.id) < (%(at)s::timestamptz, %(id)s)) and (%(asked)s::boolean is null or x.asked = %(asked)s) and (%(todo)s::text is null or x.todo_id = %(todo)s)
    and (%(words)s::text[] is null or (select bool_and(position(lower(w {ANY}) in s.all) > 0) from unnest(%(words)s::text[]) w, lateral (select lower(concat_ws(' ', x.title, d.words,
      (select string_agg(v #>> '{{}}', ' ') from jsonb_array_elements(x.body->'rows') r, jsonb_path_query(r, {SAID}) v), (select string_agg(v #>> '{{}}', ' ') from item i, jsonb_path_query(i.stands, {SAID}) v where i.todo_id = x.todo_id and x.latest)) {ANY}) as all) s))
  order by x.at desc, x.id desc limit %(n)s"""
PAGE = 40
def done(c, words=None, tag=None, before=None, todo=None):
    """What is finished, the newest first, a page at a time: the letters, one for a questionnaire and one for each review, and the finished work. next: where the page after it begins."""
    at, _, i = (before or "").partition("~")
    if at: datetime.fromisoformat(at)
    ls = c.execute(DONE, {"at": at or None, "id": i, "asked": {"questions": True, "artifact": False}.get(tag), "todo": todo, "words": words or None, "n": PAGE + 1}).fetchall(); more = ls[PAGE:]; ls = ls[:PAGE]; items = {}
    for i in c.execute("select todo_id, id, source, said, stands, sent from item where todo_id = any(%s) order by n", ([l["todo_id"] for l in ls if l["latest"]],)): items.setdefault(i["todo_id"], {})[i["id"]] = i
    asked = lambda l: l["kind"] == "questions" or not l["kind"] and any("question" in r for r in l["body"]["rows"])          # one without a to-do is older than the database
    def rows(l):
        its = items.get(l["todo_id"], {}) if l["latest"] else {}; out = []
        if asked(l): out = [{"id": k, "about": s["question"], "choice": s.get("choice"), "text": "；".join(str(x) for x in (s.get("choice"), s.get("text")) if x), "more": bool(s.get("needs_context")), "approve": False} for k, s in ([(k, i["stands"]) for k, i in its.items() if i["source"] == "question"] if l["kind"] else [(r["id"], r) for r in l["body"]["rows"]]) if s]
        else:
            mine = [(r.get("id") or str(n), r, its[r["id"]]["stands"] if r.get("id") in its else r) for n, r in enumerate(l["body"]["rows"])]; told = {k for k, _, _ in mine}
            mine += [(k, i["said"], i["stands"]) for k, i in its.items() if k not in told and not i["sent"] and not l["at_work"]]; order = {k: n for n, k in enumerate(its)}                  # added since, or put back: not sent yet. One that was sent with an earlier review belongs to that one
            for k, r, s in sorted(mine, key=lambda x: order.get(x[0], -1)):
                if s and s.get("kind") != "none": b = s.get("block") or r.get("block") or {}; out.append({"id": k, "text": say("批准：{0}", s["target"]) if s.get("target") and s.get("summary") == "批准：" + s["target"] else s.get("summary") or s.get("quote") or s.get("text") or "", "approve": s.get("kind") == "approve", "more": None, **({"path": b["path"], "place": b.get("text")} if b.get("path") else {})})
        have = {x["id"] for x in out}; return out + [{"id": k, "text": i["stands"]["summary"], "approve": False} for k, i in its.items() if asked(l) and i["source"] == "typed" and i["stands"] and k not in have]
    def silent(l):
        """They said that they have no comment, in this letter. No rows alone may also be: they took back all of it."""
        its = items.get(l["todo_id"], {}) if l["latest"] else {}; told = {r.get("id"): r for r in l["body"]["rows"]}
        return any(s and s.get("kind") == "none" for s in [*(its[k]["stands"] if k in its else r for k, r in told.items()), *(i["stands"] for k, i in its.items() if k not in told and not i["sent"])])
    return {"entries": [{"id": l["id"], "title": l["title"], "at": when(l["at"]), "added": when(l["at"]), "kind": "product", "unread": l["unread"], "page": l["page"]} if l["kind"] == "product" else
                {"id": l["id"], "title": l["title"], "at": when(l["at"]), "todo": l["todo_id"], "kind": "answers" if asked(l) else "review", "rows": rows(l), "silent": silent(l), "picked": l["picked"], "left": when(l["tells"]), "editable": bool(l["latest"] and not l["at_work"]), "page": l["page"], "session": (a := l["asker"] or {}).get("name") or a.get("id"), "asker": asker(a), "final": bool(l["final"])} for l in ls],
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
def home(who):
    with tx(who) as c:
        ts = c.execute(f"select t.*, {STAGE} as at_work, {HELD} as held, (select jsonb_agg(i.said order by i.n) {OPEN}) as open, (select count(*) {ROWS}) as rows from todo t where t.stage <> 'done' order by t.added_at desc, t.id").fetchall(); past = done(c)
    head = lambda t: {"id": t["id"], "title": t["title"], "added": when(t["added_at"]), "page": t["page"]}
    surveys = [{**head(t), "questions": [{**{k: q.get(k) for k in ("id", "text", "why", "recommended")}, "options": q.get("options") or [], "saved": None} for q in t["open"]]} for t in ts if t["open"]]
    docs = [{**head(t), "approve": t["approve"], "stage": t["at_work"], "silent": t["silent"], "count": t["rows"] if t["at_work"] else 0} for t in ts if t["kind"] == "report" and not t["held"] and (t["at_work"] or not t["final"])]
    return {"surveys": surveys, "docs": docs, "done": past}
def waiting(who):
    with tx(who) as c: return one(c, f"select count(*) as n from todo t where t.stage in ('open', 'ready', 'failed') and not (t.final and t.stage = 'open') and case t.kind when 'report' then not {HELD} else exists (select {OPEN}) end")["n"]
def look_up(c, t):
    r = one(c, f"select t.*, {STAGE} as at_work, m.at as done_at from todo t left join message m on m.id = t.letter_id where t.id = %s", t)
    return {"id": t, "type": "report" if r["kind"] == "report" else "question", "title": r["title"], "source": r["source"], "stage": r["at_work"], "done": when(r["done_at"] or r["added_at"]) if r["stage"] == "done" else None, "silent": r["silent"], "approve": r["approve"],
            "final": r["final"], "opened": when(r["opened_at"]), "letter": r["letter_id"], "held": r["leaves_at"] is not None, "page": r["page"], "sha256": r["sha256"], "file": r["file"]}
def todo(who, t):
    with tx(who) as c: return look_up(c, t)
def ask_list(c, t):
    if look_up(c, t)["type"] != "question": raise ValueError("not a question")
    return [r["said"] for r in c.execute("select said from item where todo_id = %s and source = 'question' order by n", (t,))]
def questions(who, t):
    with tx(who) as c: return ask_list(c, t)
def report(who, t, opened=False):
    with tx(who) as c:
        d = look_up(c, t)
        if not d["file"]: raise KeyError(t)
        if opened and not d["opened"]: do(c, "hold_me"); do(c, "note", "opened", "person", t, None, J({}))
    return files.get(d["file"])
def about(who, t):
    d = todo(who, t); return report(who, t).decode(errors="replace") if d["type"] == "report" else questions(who, t)
def whole(i): return {**rules.item(i["id"]), **(i["said"] or {}), "id": i["id"]}
def draft(who, t, watched=True):
    """What the person checks: their own words, as they stand."""
    with tx(who) as c:
        d = look_up(c, t); rs = c.execute(f"select i.* {ROWS} order by i.n".replace("t.id", "%s"), (t,)).fetchall() if d["stage"] else []
        if watched: do(c, "seen", t, d["page"])
    return {"stage": d["stage"], "silent": d["silent"], "items": [rules.corrected(whole(i), {i["id"]: i["edit"] or {}}) for i in rs], "page": d["page"]}

# ---------- what the person does ----------
@contextmanager
def held(who, t):
    """With the person's lock, so that what is read here still holds when the database decides."""
    with tx(who) as c: do(c, "hold_me"); d = look_up(c, t); yield c, d, {i["id"]: i for i in c.execute("select * from item where todo_id = %s order by n", (t,))}
def stands(i, edit): r = rules.settled(rules.corrected(whole(i), {i["id"]: edit})); return r and bare(r)
def edited(i, change): w = {"edits": {i["id"]: dict(i.get("edit") or {})}}; rules.keep(w, {i["id"]: change}); return w["edits"][i["id"]]
def keep_answer(who, t, qid, a, request=None, page=None):
    with held(who, t) as (c, d, items):
        if d["type"] != "question": raise ValueError("not a question")
        i = items[qid]
        if a: do(c, "set_rows", t, J({qid: bare(rules.reply(i["said"], a))}), request, page)
        elif i["stands"] != i["sent"]: do(c, "take_back", t, [qid], request)
        elif i["sent"]: raise Changed
def tap(who, t, what, log, request=None, page=None):
    with held(who, t) as (c, d, items):
        rules.allowed(d, what)
        if d["done"]:
            if ((items.get("tap") or {}).get("stands") or {}).get("kind") == what: return     # a retry after a lost reply
            raise Changed                                                       # another device was first: they have to see that this one does not count
        row = {"kind": "none"} if what == "none" else {"kind": "approve", "target": d["approve"], "summary": "批准：" + d["approve"], "block": {"text": d["approve"]}}
        do(c, "set_rows", t, J({"tap": row}), request, page, J({"tap": {"attention": rules.attention(log, [])}}))
def undo(who, t, request=None, of=None):
    """Takes back the verdict, or the one change that the request `of` made."""
    with tx(who) as c: do(c, "undo_set", t, of, request) if of else do(c, "take_back", t, ["tap"], request)
def change(who, t, changes, request=None, page=None):
    """The person changes what was sent, or waits to be: {row id: new words, an answer as the phone gives it, null to take it back, or false to leave it as it was sent}. undo() with the same request puts it back."""
    with held(who, t) as (c, d, items):
        if request and c.execute("select 1 from act where request_id = %s and todo_id = %s", (request, t)).fetchone(): return      # a retry after a lost reply
        if not d["letter"] and not d["held"] and (d["type"] != "report" or d["stage"]): raise KeyError(t)          # a report that waits again: all of it was taken back within its minute, and they write on
        rows, said, edits = {}, {}, {}; back = [k for k, v in changes.items() if v is False]
        for k, v in changes.items():
            i = items.get(k)
            if v is False and i and not i["sent"] and i["source"] in ("question", "tap"): raise Changed       # it was never sent: that would delete the answer. A page from before the one minute asks so
            if v is False: continue
            if not i and k.startswith("note-") and v: said[k] = bare(rules.note(k, v)); i = {"id": k, "said": said[k]}
            empty = isinstance(v, dict) and v.get("empty")             # the page shows the question without an answer: they had taken it back
            if not i or i.get("source") == "question" and not (i["sent"] or i["stands"] or empty): raise Changed
            if i.get("source") == "question": rows[k] = None if v is None else bare(rules.reply(i["said"], v if isinstance(v, dict) else {"choice": v} if v in [str(o["label"]) for o in i["said"].get("options") or []] else {"text": v}))
            if i.get("source") == "question" and empty and i["stands"] not in (None, rows[k]): raise Changed                       # it was given elsewhere meanwhile
            if i.get("source") == "question": continue
            edits[k] = edited(i, {"gone": True} if v is None else {"gone": False, "summary": v}); was = i.get("sent") or i.get("stands") or {}
            if v is not None: edits[k]["summary"] = v                  # the same words in both places: what is taken away is found again by them
            about = {"text": was["target"]} if was.get("target") else was.get("block")
            if v is None: rows[k] = None
            elif i.get("source") == "tap": rows[k] = {"kind": "note", "summary": v, "edited_by_owner": True, **({"block": about} if about else {})}
            else: rows[k] = {**{x: was[x] for x in ("at", "block", "tapped") if x in was}, **stands(i, edits[k])}
        if back: do(c, "take_back", t, back, request)
        if rows: do(c, "set_rows", t, J(rows), request and request + ":back" if back else request, page, J(said), J(edits))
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
    with held(who, t) as (c, d, _):
        if not d["stage"] and d["done"]: return d["letter"]                     # a retry after a lost reply
        seen = [rules.attention(r["looks"], r["heard"]) for r in c.execute("select looks, heard from recording where todo_id = %s and status = 'heard' order by started_at", (t,))]
        return do(c, "press_send", t, d["page"] if page is None else page, [str(x) for x in shown], request, J(rules.looked(seen)))
def drop(who, t, failed=False):
    with tx(who) as c: do(c, "drop_said", t, failed)
def retry(who, t):
    with held(who, t) as (c, _, _i):
        if ids := [r["id"] for r in c.execute("select id from recording where todo_id = %s and status = 'failed' order by started_at", (t,))]: do(c, "retry_said", t); ids = [r for r in ids if do(c, "wants_worker", r)]
    for r in ids: start_worker(who.person, r)

# ---------- sound from the phone ----------
def start(who, t, device=None, request=None):
    with tx(who) as c: room(c, "sound"); return do(c, "start_recording", t, J(device) if device else None, request)
def put_piece(who, rid, n, data):
    with tx(who) as c:
        new = not one(c, "select r.filed > %s or exists (select from piece where recording_id = r.id and n = %s) as there from recording r where r.id = %s for no key update", n, n, rid)["there"]
        r = do(c, "put_piece", rid, n, data); new and r != "gone" and spend(c, "sound", len(data))                       # a piece whose reply was lost comes again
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
    log = {"events": [{"t": int(e["t"]), "type": str(e["type"]), "id": e.get("id")} for e in log["events"][-2000:]], "duration": int(log["duration"])}; log["blocks"] = {e["id"]: "" for e in log["events"] if isinstance(e["id"], str)}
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
    """{row: the seconds of it that stay} where whole sentences were struck out of what was said."""
    heard = one(c, "select heard from recording where id = %s", r)["heard"]; rows = c.execute("select * from reworded(%s)", (r,)).fetchall()
    return {i["id"]: s for i in rows if (s := rules.unstruck(i["said"], heard, i["words"]))}
def wipe():
    """What was deleted before it was sent goes. The database decides what that is. The trouble of one recording is not that of another."""
    bad = None
    for person, t, r in to_wipe():
        try:
            with tx(Who(person)) as c: do(c, "hold_me"); struck = seconds(c, r) if r else {}; do(c, "wipe_deleted", t, r, J(struck) if struck else None)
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
    with tx() as c: return round(do(c, "sound_today") / 480_000)
def last_backup():
    with tx() as c: return one(c, "select at from health where what = 'backup'")["at"].astimezone()
def overdue():
    with tx() as c: return [r["x"] for r in c.execute("select overdue() as x")]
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
def host(c, who, a): return c.execute("select id, voice_until > clock_timestamp() as there from session where computer_id = %s and host = %s", (who.device, a)).fetchone()
def last_part(folder):
    """The name of a folder as it is kept. A path is none: it is not kept, not even its end, and the next command may tell it right."""
    return rules.line(folder, 60) or None if isinstance(folder, str) and "/" not in folder and "\\" not in folder else None
def there(c, who, a, folder=None):
    """A command came from this session, so it is there. For a Codex thread nothing else says so: the helper that listens for it speaks for all of them. Last in its transaction, for it takes no lock but this row's."""
    c.execute("reset role"); c.execute("update session set seen_at = clock_timestamp(), folder = coalesce(folder, %s) where computer_id = %s and host = %s", (last_part(folder), who.device, a))
def put(who, session, request_id, kind, title, source=None, html=None, questions=None, approve=None, final=False, page=None, folder=None):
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
    try: return put_it(who, session, kind, title, source, request_id, key, digest, questions, approve, final, folder)
    finally: key and not page and untaken(who, key)
def untaken(who, key):
    """A page goes at once if no to-do took it: the call was refused, or a repeated one found its to-do. Without this it would go after a day."""
    with contextlib.suppress(Down, OSError):
        with tx(who) as c: gone = c.execute("update file set drop_at = clock_timestamp() where key = %s and drop_at is not null returning 1 as x", (key,)).fetchone()
        if gone: files.delete(key)                                              # not at the next sweep: whoever is refused again and again would fill the disk until then
def put_it(who, session, kind, title, source, request_id, key, digest, questions, approve, final, folder=None):
    with agent(who) as c:
        t = do(c, "agent_put", session, kind, title, source, request_id, file_key=key, sha=digest, questions=questions and J(questions), approve=approve or None, final=bool(final))
        c.execute("reset role")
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
def read(who, session, i=None, folder=None):
    """i: one letter, several with commas as a notice names them, or nothing for all that is unread."""
    with agent(who) as c:
        ls = list({l["id"]: l for one in (str(i).split(",") if i else [None]) for l in c.execute("select * from agent_read(%s, %s)", (session, one)).fetchall()}.values()); c.execute("reset role")
        of = {r["id"]: r["kind"] for r in c.execute("select m.id, t.kind from message m join todo t on t.id = m.todo_id where m.id = any(%s)", ([l["id"] for l in ls],))} if ls else {}
        there(c, who, session, folder)
    name = lambda f: f["what"] if f["what"] == "report" else f"film-{f['recording']}"
    return [rules.letter({**l, "at": when(l["at"])}, of.get(l["id"]), [{"what": name(f), "url": f"/agent/file/{l['id']}/{name(f)}?session={session}", **({"sha256": f["sha256"]} if f.get("sha256") else {})} for f in l["files"] or []]) for l in ls]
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
def letter_file(who, session, letter, what):
    with agent(who) as c: ls = c.execute("select files from agent_read(%s, %s)", (session, letter)).fetchall()
    for f in ls[0]["files"] or [] if ls else ():
        if what == (f["what"] if f["what"] == "report" else f"film-{f['recording']}"): return files.get(f["key"]), "text/html" if what == "report" else "application/octet-stream"
    raise KeyError(what)
def awaited(who, t, after=""):
    """The first letter about this to-do that came after that one, or None. Whoever asks is there, so the session counts as reachable; the session is the one that sent it, from the same connection."""
    with tx(who) as c:
        s = one(c, "select s.id, s.host, t.added_at from todo t join session s on s.person_id = t.person_id and s.id = t.session where t.id = %s and s.computer_id = %s", t, who.device)
        c.execute("update session set voice = 'mcp', voice_until = clock_timestamp() + interval '70 s', seen_at = clock_timestamp() where id = %s and (voice is null or voice = 'mcp' or voice_until < clock_timestamp()) and (voice_until is null or voice_until < clock_timestamp() + interval '35 s')", (s["id"],))
        r = c.execute("select id from message where todo_id = %s and by = 'person' and to_session = %s and act > coalesce((select act from message where id = %s), 0) order by act limit 1", (t, s["id"], after)).fetchone()
    return s["host"], r and r["id"], s["added_at"]
def asked_for(who):
    """What this connection put before the person in the last 30 days, the newest first, and the newest letter about each."""
    with tx(who) as c: return [{"id": r["id"], "title": r["title"], "at": when(r["added_at"]), "answered": bool(r["letter"]), "collected": bool(r["read_at"])} for r in c.execute("""select t.id, t.title, t.added_at, m.id as letter, m.read_at from todo t join session s on s.person_id = t.person_id and s.id = t.session
        left join lateral (select id, read_at from message where todo_id = t.id and by = 'person' order by act desc limit 1) m on true where s.computer_id = %s and not t.final and t.added_at > now() - interval '30 days' order by t.added_at desc limit 50""", (who.device,))]
