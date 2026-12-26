"""cloud/restore.py against a Postgres over the network and a bucket that keeps older versions; restore.sh, watch.sh and watch.yaml against a played `aws`. Needs Postgres 17. Run with .venv/bin/python -m unittest test_restore"""
import http.server, json, os, re, subprocess, sys, threading, time, unittest, urllib.parse
from pathlib import Path
import psycopg
import test_box, test_cloud
HERE, BIN = test_box.HERE, test_box.BIN

class Kept:
    """S3 with versions, as far as we ask: list them, get one, put one, copy one to the front. `on` is called before each answer with what is asked, and may say: refuse."""
    def __init__(self):
        me = self; self.all, self.n, self.token, self.page, self.on = [], 0, 1766600000, 2, lambda what, key: False          # two at a time, so that it has to ask again                 # (key, version, bytes or None for deleted, when), oldest first
        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def log_message(self, *a): pass
            def say(self, code, b=b""): self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            def do_GET(self):
                p, _, q = self.path.partition("?"); q = dict(urllib.parse.parse_qsl(q, keep_blank_values=True)); k = urllib.parse.unquote(p).removeprefix("/b").lstrip("/")
                if me.on("list" if "versions" in q else "get", k or q.get("prefix")): return self.say(403, b"<Error><Code>AccessDenied</Code></Error>")
                if "versions" not in q: b = next((x[2] for x in me.all if x[0] == k and x[1] == q["versionId"]), None) if "versionId" in q else me.now(k); return self.say(200, b) if b is not None else self.say(404, b"<Error><Code>NoSuchKey</Code></Error>")
                last = {x[0]: x[1] for x in me.all}; mine = sorted((x for x in me.all if x[0].startswith(q["prefix"])), key=lambda x: (x[0], -x[3])); start = int(q.get("key-marker") or 0); page = mine[start:start + me.page]
                when = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t)); row = lambda x: "<{0}><Key>{1}</Key><VersionId>{2}</VersionId><IsLatest>{3}</IsLatest><LastModified>{4}</LastModified><Size>{5}</Size></{0}>".format("DeleteMarker" if x[2] is None else "Version", x[0], x[1], str(last[x[0]] == x[1]).lower(), when(x[3]), len(x[2] or b""))
                more = start + me.page < len(mine); self.say(200, f"<ListVersionsResult><IsTruncated>{str(more).lower()}</IsTruncated>{f'<NextKeyMarker>{start + me.page}</NextKeyMarker><NextVersionIdMarker>x</NextVersionIdMarker>' if more else ''}{''.join(map(row, page))}</ListVersionsResult>".encode())
            def do_HEAD(self): b = me.now(urllib.parse.unquote(self.path).removeprefix("/b/")); self.send_response(200 if b is not None else 404); self.send_header("Content-Length", str(len(b or b""))); self.end_headers()
            def do_DELETE(self): k = urllib.parse.unquote(self.path).removeprefix("/b/"); me.on("delete", k); me.all.append((k, f"gone{len(me.all)}", None, me.token + 9999)); self.send_response(204); self.end_headers()
            def do_PUT(self):
                k = urllib.parse.unquote(self.path.partition("?")[0]).removeprefix("/b/"); copy = self.headers.get("x-amz-copy-source"); body = b"" if copy else self.chunked() if "chunked" in (self.headers.get("Transfer-Encoding") or self.headers.get("Content-Encoding") or "") else self.rfile.read(int(self.headers["Content-Length"]))
                if me.on("copy" if copy else "put", k): return self.say(403, b"<Error><Code>AccessDenied</Code></Error>")
                if copy: _, _, v = urllib.parse.unquote(copy).partition("?versionId="); body = next(x[2] for x in me.all if x[1] == v)
                me.put(k, body); self.send_response(200); self.send_header("x-amz-version-id", me.all[-1][1]); b = b"<CopyObjectResult><ETag>x</ETag></CopyObjectResult>" if copy else b""; self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            def chunked(self):
                b = b""
                while n := int(self.rfile.readline().split(b";")[0], 16): b += self.rfile.read(n); self.rfile.readline()
                while self.rfile.readline().strip(): pass
                return b
        self.s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); self.s.handle_error = lambda *a: None; threading.Thread(target=self.s.serve_forever, daemon=True).start(); self.url = f"http://127.0.0.1:{self.s.server_port}"          # whoever is killed hangs up
    def put(self, k, b): self.n += 1; self.all.append((k, f"v{self.n}", b, self.token + 60 * self.n)); return time.strftime("%Y%m%d_%H%M%S", time.gmtime(self.token + 60 * self.n))
    def now(self, k): return next((x[2] for x in reversed(self.all) if x[0] == k), None)
    def end(self): self.s.shutdown(); self.s.server_close()

ALL = ["Anna", "Berta", "Clara"]
class Restore(test_box.Box):
    def setUp(self):
        self.b = Kept(); self.addCleanup(self.b.end)
        with self.sql("postgres") as c: c.execute("drop database if exists box with (force)"); c.execute("alter role musagetes_app login")          # it belongs to the whole server, and a test may have ended in the middle
        self.env = {**type(self).env, "MUSAGETES_BACKUP_PASSWORD": "reads", "MUSAGETES_SETTINGS": json.dumps({"files": {"bucket": "b", "prefix": "p/", "region": "us-east-1", "endpoint": self.b.url}, "backup": {"to": "bucket"}}), "AWS_ACCESS_KEY_ID": "a", "AWS_SECRET_ACCESS_KEY": "s"}
        r = subprocess.run([HERE / "musagetes", "setup"], env=self.env, capture_output=True, text=True); self.assertEqual(r.returncode, 0, r.stderr); self.quiet()
        self.add("Anna"); self.q("insert into musagetes.credential (person_id, kind, name, hash) select id, 'computer', 'c', sha256('c') from musagetes.person"); self.b.put("p/report/one", b"1"); self.first = self.dump(0); self.add("Berta"); self.second = self.dump(1); self.add("Clara")
    def q(self, s, *a, db="box"):
        with self.sql(db) as c: r = c.execute(s, a); return [x[0] for x in r] if r.description else None
    def quiet(self): self.q("update musagetes.health set at = clock_timestamp() - interval '5 min'")
    def add(self, who): self.q("insert into musagetes.person (issuer, subject, name) values ('x', %s, %s)", who, who); self.q("insert into musagetes.file (key, person_id, drop_at) select 'report/one', id, null from musagetes.person where name = 'Anna' on conflict do nothing")
    def app(self, code):
        """The program itself, with its own login: who is a computer of Anna."""
        who = self.q("select person_id::text || ' ' || id from musagetes.credential")[0].split(); r = subprocess.run([HERE / ".venv/bin/python", "-c", f"import mcp, store; who = store.Who(*{who!r})\n" + code], cwd=HERE, env={k: v for k, v in self.env.items() if "ADMIN" not in k}, capture_output=True, text=True, timeout=60); self.assertEqual(r.returncode, 0, r.stderr[-800:]); return r.stdout.split()
    def a_week_later(self): last = {x[0]: x[1] for x in self.b.all}; self.b.all = [x for x in self.b.all if last[x[0]] == x[1] and x[2] is not None or x[0].startswith("p/backup/")]          # of the files only what is in use is left
    def dump(self, day): return self.b.put(f"p/backup/musagetes-{day}.dump", self.dumped())
    def dumped(self, *a): return subprocess.run([BIN + "pg_dump", *a, "-Fc", "-n", "musagetes", "-d", f"host=127.0.0.1 port={self.at} dbname=box user=host password={self.key}"], capture_output=True, check=True).stdout
    def start(self, *a, by=()): p = subprocess.Popen([HERE / ".venv/bin/python", *by, HERE / "cloud/restore.py", *a], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); self.addCleanup(p.stdout.close); return p
    def run_(self, *a, by=()): p = self.start(*a, by=by); said = p.communicate(timeout=60)[0]; self.assertNotIn("Anna", said); return p.returncode, said
    def people(self): return self.q("select name from musagetes.person order by name")
    def saved(self): return [x for x in self.b.all if x[0].startswith("p/backup/before/")]
    def file(self, key, who, b=b"1"): self.b.put("p/" + key, b); self.q("insert into musagetes.file (key, person_id, drop_at) select %s, id, null from musagetes.person where name = %s", key, who)
    def without(self, *keys): self.b.all += [("p/" + k, f"gone{len(self.b.all)}", None, self.b.token + 9999) for k in keys]
    def comes_in(self):
        try: psycopg.connect(self.named("box", self.pw)).close(); return True
        except psycopg.OperationalError: return False
    def is_as_it_was(self): self.assertEqual((self.people(), self.comes_in(), self.q("select nspname from pg_namespace where nspname like 'musagetes%%'")), (ALL, True, ["musagetes"]))
    def shape(self): return sorted(l for l in subprocess.run([BIN + "pg_dump", "-s", "-n", "musagetes", "-d", f"host=127.0.0.1 port={self.at} dbname=box user=super password={self.key}"], capture_output=True, text=True, check=True).stdout.splitlines() if l and not l.startswith(("--", "\\")))
    # ---------- what it does ----------
    def test_the_dumps_are_named_newest_first(self):
        self.b.put("p/backup/musagetes-0.dump", b"x" * 100); code, said = self.run_("list"); self.assertEqual(code, 0, said); self.assertEqual([l.split()[1] for l in said.splitlines() if l.startswith("dump")][1:], [self.second, self.first]); self.assertIn("may log in", said)          # also the one that was written over
    def test_a_rehearsal_changes_nothing_and_nobody_waits_for_it(self):
        did = []
        def on(what, key):
            if what == "list" and key == "p/" and not did:                      # it is in the middle: all is read in
                did.append(1)
                with psycopg.connect(self.named("box", self.pw)) as c: c.execute("set lock_timeout = '2s'"); c.execute("select musagetes.overdue()")
                self.q("set lock_timeout = '2s'; insert into musagetes.person (issuer, subject, name) values ('x', 'Dora', 'Dora')"); self.assertEqual(self.people(), [*ALL, "Dora"]); did.append(2)
        shape, n = self.shape(), len(self.b.all); self.b.on = on; code, said = self.run_("try"); self.assertEqual(code, 0, said); self.assertEqual(did, [1, 2])
        self.assertIn(f"dump of {self.second}", said); self.assertIn("2 people", said); self.assertIn("1 files: 1 there", said); self.assertEqual((self.people(), self.shape(), len(self.b.all)), ([*ALL, "Dora"], shape, n)); self.assertTrue(self.comes_in())
    def test_to_a_dump_and_back_again(self):
        self.without("report/one"); shape = self.shape(); code, said = self.run_("now", self.first); self.assertEqual(code, 0, said); self.assertEqual(self.people(), ["Anna"]); self.assertEqual(self.b.now("p/report/one"), b"1")
        with psycopg.connect(self.named("box", self.pw)) as c: self.assertEqual(c.execute("select count(*) from musagetes.person").fetchone()[0], 0)          # the program comes in, and sees nobody without a name
        with psycopg.connect(self.named("box", "reads").replace("musagetes_app", "musagetes_backup")) as c: self.assertEqual(c.execute("select count(*) from musagetes.person").fetchone()[0], 1)
        self.assertEqual(self.shape(), shape)                                   # tables, functions, owners and rights are what they were
        (before,) = re.findall(r"Back to it: now (\S+)", said); self.assertIn(f"dump   {before}", self.run_("list")[1]); self.assertEqual(sorted(x[0].partition(".")[2] or x[0][-11:] for x in self.saved()), ["/report/one", "dump", "whole"]); code, said = self.run_("now", before); self.assertEqual(code, 0, said); self.is_as_it_was(); self.assertEqual(self.shape(), shape)
    def test_an_older_dump_gets_the_newer_steps(self):
        last = max(f.stem for f in (HERE / "backend/migrations").glob("[0-9]*.sql")); shape = self.shape(); self.q("drop schema musagetes cascade")
        subprocess.run([HERE / ".venv/bin/python", "-c", "import postgres; from config import database; all_ = postgres.steps; postgres.steps = lambda: [f for f in all_() if f.stem < '006']; postgres.load(postgres.owner(database()))"], cwd=HERE, env=self.env, check=True)
        for who in ALL: self.add(who)
        old = self.dump(2); self.assertEqual(self.q("select obj_description('musagetes'::regnamespace)"), ["005-connections"]); self.q("drop schema musagetes cascade"); code, said = self.run_("now", old); self.assertEqual(code, 4, said); self.assertIn("would come back", said); self.assertEqual(self.q("select nspname from pg_namespace where nspname like 'musagetes%%'"), [])
        code, said = self.run_("now", old, "anyway"); self.assertEqual(code, 0, said); self.assertNotIn("is saved", said); self.is_as_it_was()          # and into a database that had nothing
        self.assertEqual(self.q("select obj_description('musagetes'::regnamespace)"), [last]); self.assertEqual(self.shape(), shape)
    def test_what_was_deleted_since_does_not_come_back(self):
        """An account and a computer that was signed out. In the same transaction: when it fails, all is as it was. And when nobody can say what was deleted, a person decides."""
        self.q("delete from musagetes.person where name = 'Berta'"); self.q("update musagetes.credential set revoked_at = clock_timestamp()"); left = ["Anna", "Clara"]; at = self.q("select revoked_at from musagetes.credential")
        code, said = self.run_("try", self.second); self.assertEqual(code, 0, said); self.assertIn("1 accounts", said); self.assertIn("1 connections", said); self.assertEqual(self.people(), left)
        self.q("alter function musagetes.erased_here() rename to x"); code, said = self.run_("now", self.second); self.assertEqual(code, 4, said); self.assertIn("would come back", said); self.assertEqual((self.people(), self.comes_in()), (left, True)); self.q("alter function musagetes.x() rename to erased_here")
        code, said = self.run_("now", self.second); self.assertEqual(code, 0, said); self.assertEqual((self.people(), self.q("select revoked_at from musagetes.credential")), (["Anna"], at)); self.assertEqual(self.q("select count(*) from musagetes.erased"), [2])
        code, said = self.run_("now", self.second); self.assertEqual(code, 0, said); self.assertEqual(self.people(), ["Anna"])          # and once more: the record went along
        self.q("alter function musagetes.erased_here() rename to x"); code, said = self.run_("now", self.second, "anyway"); self.assertEqual(code, 0, said); self.assertIn("CANNOT BE READ", said); self.assertEqual(self.people(), ["Anna", "Berta"])
    def test_the_commands_of_self_hosting(self):
        """As they stand there, pasted in one piece; only the containers are played. When the record cannot be read, no database changes its name and the service does not start."""
        md = (HERE / "docs/self-hosting.md").read_text(); doc = md[md.index("    ( set -e", md.index("## Back from a backup")):md.index("\n\nPaste all of it")]; h = self.home; (h / "backup/files").mkdir(parents=True, exist_ok=True); (h / "kept").mkdir(exist_ok=True); (h / "backup/files/one").write_text("1"); here = {"dbname": "musagetes", "user": "musagetes_app", "password": self.pw}
        env = {**self.env, "MUSAGETES_DATABASE": psycopg.conninfo.make_conninfo(f"host=127.0.0.1 port={self.at}", **here), "MUSAGETES_ADMIN": "super", "PGPORT": str(self.at), "HERE": str(HERE), "BOX": str(h)}
        play = """docker() { shift; case "$1 $*" in stop*) ;; up*) echo STARTED ;; *entrypoint*) for x; do :; done; sh -ec "$(printf %s "$x" | sed "s#PGHOST=postgres#PGHOST=127.0.0.1#; s#cd /app#cd $HERE#; s#/backup/#$BOX/backup/#; s#/state/#$BOX/kept/#")" ;; *) "$HERE/musagetes" setup ;; esac; }\n"""
        self.q("alter database box rename to musagetes", db="postgres"); ask = lambda s, db="musagetes": self.q(s, db=db); names = lambda: ask("select datname from pg_database where datname in ('musagetes', 'before', 'restored') order by 1", "postgres")
        def tidy():
            for d in ("musagetes", "before", "restored"): self.q(f"drop database if exists {d} with (force)", db="postgres")
        self.addCleanup(tidy); (h / "backup/musagetes-3.dump").write_bytes(subprocess.run([BIN + "pg_dump", "-Fc", "-d", f"host=127.0.0.1 port={self.at} dbname=musagetes user=super password={self.key}"], capture_output=True, check=True).stdout)
        ask("delete from musagetes.person where name = 'Berta'"); ask("update musagetes.credential set revoked_at = clock_timestamp()"); paste = lambda: subprocess.run(["/bin/bash", "-c", play + doc], env=env, capture_output=True, text=True, timeout=90)
        ask("alter function musagetes.erased_here() rename to x"); r = paste(); self.assertNotEqual(r.returncode, 0); self.assertNotIn("STARTED", r.stdout); self.assertEqual(names(), ["musagetes", "restored"]); self.assertEqual(ask("select name from musagetes.person order by 1"), ["Anna", "Clara"]); self.assertFalse((h / "kept/files").exists())
        ask("alter function musagetes.x() rename to erased_here"); ask("drop database restored", "postgres"); r = paste(); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("STARTED", r.stdout); self.assertEqual(names(), ["before", "musagetes"]); self.assertTrue((h / "kept/files/one").exists())
        self.assertEqual(ask("select name from musagetes.person order by 1"), ["Anna", "Clara"]); self.assertEqual(ask("select count(*) from musagetes.credential where revoked_at is null"), [0])
    # ---------- the old data is always either here or, read again, in the bucket ----------
    def test_what_fails_leaves_everything_as_it_was(self):
        good = self.b.now("p/backup/musagetes-1.dump"); short, cut = self.b.put("p/backup/musagetes-2.dump", good[:2000]), self.b.put("p/backup/musagetes-3.dump", good[:-3000])          # the second one has its whole list of contents
        self.q("create role stranger"); self.q("grant select on musagetes.person to stranger"); bad = self.dump(4); self.q("drop owned by stranger"); self.q("drop role stranger")          # it breaks at the very end, when all rows are in
        for a, why in ((("now", short), "pg_restore failed"), (("now", cut), "pg_restore failed"), (("try", cut), "pg_restore failed"), (("now", bad), "UndefinedObject 42704"), (("try", bad), "UndefinedObject 42704"), (("now", "20200101_000000"), "no dump of")):
            with self.subTest(a): code, said = self.run_(*a); self.assertEqual(code, 4, said); self.assertNotIn("stranger", said); self.assertIn("STOPPED at", said); self.assertIn(why, said); self.is_as_it_was()
    def test_a_copy_that_is_not_good_stops_it(self):
        def spoiled(what, key):
            if what == "get" and key.startswith("p/backup/before/"): x = self.b.all[-1]; self.b.all[-1] = (*x[:2], bytes([x[2][0]]) + x[2][1:-1] + b"?", x[3])
        for on in (lambda what, key: what == "put", lambda what, key: what == "get" and "before" in key, spoiled): self.b.on = on; code, said = self.run_("now", self.first); self.assertEqual(code, 4, said); self.is_as_it_was()
    def test_nobody_writes_between_the_saving_and_the_end(self):
        did = []
        def on(what, key):
            if what == "put":
                self.assertFalse(self.comes_in())
                try: self.q("set lock_timeout = '300ms'; update musagetes.person set name = 'x'")
                except psycopg.errors.LockNotAvailable: did.append(1)
        with psycopg.connect(self.named("box", self.pw)) as c:
            c.execute("select 1"); self.b.on = on; code, said = self.run_("now", self.first); self.assertEqual((code, did), (0, [1, 1]), said)          # the dump, and the mark at the end
            with self.assertRaises(psycopg.OperationalError): c.execute("select 1")          # it was sent away
    def test_cut_off_at_any_moment(self):
        """Its connection breaks, or it is killed, at each thing that it asks of the bucket. Until the end of the transaction the old data is in use, after it the new, and `start` leads out."""
        self.file("report/two", "Anna"); day = self.dump(2); self.add("Dora"); asked = []; self.without("report/two"); all_ = list(self.b.all); self.b.on = lambda *a: asked.append(a); self.assertEqual(self.run_("now", day)[0], 0); points = [i for i, x in enumerate(asked) if i in (0, len(asked) - 1) or x != asked[i - 1]]; self.assertGreater(len(points), 8); self.assertEqual(self.run_("now", max(self.times()))[0], 0)
        for kill in (False, True):
            for n in points:                                                    # a list that comes in pages is one thing
                with self.subTest(kill=kill, n=n):
                    self.b.all, seen, was = list(all_), [], self.people(); self.assertEqual(was, [*ALL, "Dora"])
                    def on(what, key):
                        seen.append((what, key))
                        if len(seen) != n + 1: return
                        if kill: p.kill()
                        else: self.q("select pg_terminate_backend(pid) from pg_locks where locktype = 'advisory' and granted")
                    self.b.on = on; p = self.start("now", day); said = p.communicate(timeout=60)[0]; self.b.on = lambda *a: False; self.assertNotEqual(p.returncode, 0, said); self.assertEqual(p.returncode == 4, not kill and self.comes_in(), said); self.until(lambda: not self.q("select 1 from pg_locks where locktype = 'advisory'"))
                    copied = self.b.now("p/report/two"); people = self.people(); self.assertIn(people, (was, ALL)); self.assertTrue(people == was or self.saved()); self.assertEqual(self.q("select count(*) from pg_namespace where nspname like 'musagetes%%'"), [1])
                    code, said = self.run_("start"); self.assertEqual(code, 0, said); self.assertTrue(self.comes_in()); self.assertEqual(self.people(), people)
                    if people == ALL: self.assertEqual(self.b.now("p/report/two"), b"1"); self.assertEqual(self.run_("now", self.times()[0])[0], 0); self.assertEqual(self.people(), was)
    def times(self): return [l.split()[1] for l in self.run_("list")[1].splitlines() if l.endswith("before")]
    def until(self, f):
        end = time.time() + 20
        while not f(): self.assertLess(time.time(), end); time.sleep(.05)
    def test_one_at_a_time(self):
        go, began = threading.Event(), threading.Event(); self.b.on = lambda what, key: what == "put" and (began.set(), go.wait(30)) and False; p = self.start("now", self.first); self.assertTrue(began.wait(30))
        for a in (("now", self.second), ("try",), ("start",)): code, said = self.run_(*a); self.assertEqual(code, 5, said); self.assertIn("somebody else", said); self.assertFalse(self.comes_in())
        go.set(); said = p.communicate(timeout=60)[0]; self.assertEqual(p.returncode, 0, said); self.assertEqual(self.people(), ["Anna"]); self.assertTrue(self.comes_in())
    # ---------- the service may log in only where all is there ----------
    def test_a_dump_that_lacks_something(self):
        for t in self.q("select tablename from pg_tables where schemaname = 'musagetes' order by 1"):
            with self.subTest(t): self.q(f"alter table musagetes.{t} rename to x"); bad = self.dump(2); self.q(f"alter table musagetes.x rename to {t}"); code, said = self.run_("now", bad); self.assertEqual(code, 4, said); self.is_as_it_was()
        self.q("delete from musagetes.health where what = 'tick'"); bad = self.dump(2); self.q("insert into musagetes.health (what) values ('tick')"); code, said = self.run_("now", bad); self.assertEqual(code, 4, said); self.assertIn("`health`", said); self.is_as_it_was()
        self.q("alter role musagetes_app nologin; alter table musagetes.act rename to x"); code, said = self.run_("start"); self.assertEqual(code, 3, said); self.assertFalse(self.comes_in()); self.q("alter table musagetes.x rename to act"); self.assertEqual(self.run_("start")[0], 0); self.is_as_it_was()
    def test_nobody_in_it(self):
        c = self.b.now("p/backup/musagetes-1.dump"); self.q("create temp table x as select 1; delete from musagetes.file; delete from musagetes.person; delete from musagetes.erased"); empty = self.dump(2);          # lost, and nobody deleted them
        self.b.put("p/backup/musagetes-3.dump", c); self.assertEqual(self.run_("now", self.second)[0], 0)
        for a in (("try", empty), ("now", empty)): code, said = self.run_(*a); self.assertEqual(code, 4, said); self.assertIn("nobody is in it", said); self.assertEqual(self.people(), ["Anna", "Berta"])
        code, said = self.run_("now", empty, "anyway"); self.assertEqual(code, 0, said); self.assertEqual(self.people(), [])
    def test_lost_files_are_a_failure(self):
        self.b.all = [x for x in self.b.all if x[0] != "p/report/one"]
        for a in (("try", self.first), ("now", self.first)): code, said = self.run_(*a); self.assertEqual(code, 4, said); self.assertIn("1 files are lost", said); self.is_as_it_was()
        self.assertEqual(self.run_("try", self.first, "anyway")[0], 2); code, said = self.run_("now", self.first, "anyway"); self.assertEqual(code, 0, said); self.assertEqual(self.people(), ["Anna"])
    def test_files_that_could_not_all_be_fetched(self):
        self.file("report/two", "Anna"); day = self.dump(2); self.without("report/one", "report/two"); self.b.on = lambda what, key: what == "copy" and key == "p/report/two"; code, said = self.run_("now", day); self.assertEqual(code, 3, said)
        self.assertEqual(self.q("select key from musagetes.file where drop_at is null order by 1"), ["report/one", "report/two"]); self.b.put("p/backup/musagetes-6.dump", b"broken"); bad = [l.split()[1] for l in self.run_("list")[1].splitlines() if l.startswith("dump")][0]
        for a in (("start",), ("now", bad), ("now", "20200101_000000")): code, said = self.run_(*a); self.assertEqual(code, 3, said); self.assertFalse(self.comes_in()); self.assertIn("MAY NOT LOG IN", self.run_("list")[1])
        kept = list(self.b.all); self.b.all = [x for x in kept if not x[0].endswith("/report/two")]; self.b.on = lambda *a: False; code, said = self.run_("start"); self.assertEqual(code, 3, said); self.assertIn("1 files are lost", said); self.assertFalse(self.comes_in())          # its last version went
        self.b.all = kept; code, said = self.run_("start"); self.assertEqual(code, 0, said); self.assertEqual(self.b.now("p/report/two"), b"1"); self.assertTrue(self.comes_in())
        self.b.all = [x for x in kept if not x[0].endswith("/report/two")]; self.assertEqual(self.run_("start")[0], 3); self.assertFalse(self.comes_in()); self.assertEqual(self.run_("start", "anyway")[0], 0); self.assertTrue(self.comes_in())          # it could log in before that
    # ---------- the way back brings its files with it ----------
    def test_the_way_back_is_whole_whatever_the_program_does_to_the_files(self):
        """What both use, what only the one before uses, what lies only in an older version, and what was lost already: the program cleans up as usual, and a week goes by."""
        for k in ("both", "used", "old"): self.file("report/" + k, "Anna", k.encode())
        self.q("update musagetes.file set drop_at = clock_timestamp() + interval '1 day' where key = 'report/used'"); day = self.dump(2); self.q("update musagetes.file set drop_at = null where key = 'report/used'"); self.file("report/only", "Clara", b"only"); self.file("report/lost", "Clara"); self.b.all = [x for x in self.b.all if x[0] != "p/report/lost"]; self.without("report/old")
        code, said = self.run_("now", day); self.assertEqual(code, 0, said); self.assertIn("5 files saved with what was in use, 1 were lost before", said); before = self.times()[0]; keys = {x[0] for x in self.saved()}; folder = next(k for k in keys if k.endswith(".dump"))[:-5]; self.assertEqual(keys, {folder + ".dump", folder + ".whole", *(f"{folder}/report/{k}" for k in ("one", "both", "used", "old", "only"))})
        self.assertEqual(self.q("select key from musagetes.file where drop_at <= clock_timestamp() order by 1"), ["report/lost", "report/only", "report/used"])          # `used` was not taken yet when the dump was made
        self.q("update musagetes.file set drop_at = clock_timestamp()"); self.app("store.sweep_files()"); self.assertEqual(self.q("select key from musagetes.file"), []); self.a_week_later(); self.assertEqual([x[0] for x in self.b.all if not x[0].startswith("p/backup/")], []); self.assertEqual({x[0] for x in self.saved()}, keys)
        code, said = self.run_("now", before); self.assertEqual(code, 4, said); self.assertIn("1 files are lost", said); code, said = self.run_("now", before, "anyway"); self.assertEqual(code, 0, said); self.assertEqual(self.people(), ALL); self.assertEqual([self.b.now("p/report/" + k) for k in ("one", "both", "used", "old", "only")], [b"1", b"both", b"used", b"old", b"only"])
    def test_only_what_was_saved_to_its_end_is_named(self):
        self.b.on = lambda what, key: what == "put" and key.endswith(".whole"); code, said = self.run_("now", self.first); self.assertEqual(code, 4, said); self.is_as_it_was(); self.assertEqual([x[0][-4:] for x in self.saved()], ["dump", "/one"]); self.assertEqual(self.times(), [])
        when = time.strftime("%Y%m%d_%H%M%S", time.gmtime(self.saved()[0][3])); self.assertIn("no dump of", self.run_("now", when)[1]); self.b.on = lambda *a: False; self.assertEqual(self.run_("now", self.first)[0], 0); self.assertEqual(len(self.times()), 1); self.assertEqual([x[0].rpartition(".")[2] if "report" not in x[0] else "file" for x in self.saved()][2:], ["dump", "file", "whole"])          # and in this order
    def test_a_file_that_cannot_be_saved_stops_it(self):
        self.file("report/two", "Clara")
        def cut_short(what, key):
            if what == "list" and "/before/" in key: self.b.all = [(*x[:2], b"", x[3]) if x[0].endswith("/report/two") and "/before/" in x[0] else x for x in self.b.all]
        for on in (lambda what, key: what == "copy" and key.endswith("/report/two"), cut_short): self.b.on = on; code, said = self.run_("now", self.first); self.assertEqual(code, 4, said); self.assertIn("saving its files", said); self.is_as_it_was()
    def test_a_call_that_comes_again_after_a_restore(self):
        """The same report under the same request, and this time it cannot be written: the program takes back what it knows of it."""
        send = "store.put(who, 'claude:one', 'r1', 'report', 'T', html='<b>H</b>')"; self.app(send); key = self.q("select file from musagetes.todo")[0]; code, said = self.run_("now", self.first); self.assertEqual(code, 0, said); before = self.times()[0]
        self.b.on = lambda what, k: what == "put"; self.app(f"store.measure()\ntry: {send}\nexcept store.Down: print('down')\nstore.sweep_files()"); self.b.on = lambda *a: False; self.a_week_later(); self.assertIsNone(self.b.now("p/" + key))
        self.assertEqual(self.run_("try", before)[0], 0); self.assertEqual(self.run_("now", before)[0], 0); self.assertEqual(self.b.now("p/" + key), b"<b>H</b>")
    def test_another_dump_after_one_that_was_cut_off(self):
        self.file("report/two", "Anna"); day = self.dump(2); self.without("report/two"); self.b.on = lambda what, key: what == "copy" and key == "p/report/two"; self.assertEqual(self.run_("now", day)[0], 3); self.b.on = lambda *a: False
        self.assertEqual(self.run_("now", self.first)[0], 0); before = self.times()[0]; self.app("store.sweep_files()"); self.a_week_later(); self.assertEqual(self.run_("try", before)[0], 0); self.assertEqual(self.run_("now", before)[0], 0); self.assertEqual(self.b.now("p/report/two"), b"1")
    def test_the_same_key_with_other_contents(self):
        """An address for an upload is good for ten minutes, and when its first file was cleared away it takes another one, as long as the first."""
        got = self.app("import accounts\nx = mcp.upload(who); t = x['url'].rpartition('/')[2]; mcp.uploaded(t, lambda: b'<b>A</b>'); store.put(who, 'claude:one', 'r1', 'report', 'T', page=x['page']); print(x['page'], t)"); key, ticket = got; day = self.dump(2); self.assertEqual(self.run_("now", self.first)[0], 0)
        self.app(f"store.sweep_files(); mcp.uploaded({ticket!r}, lambda: b'<b>B</b>')"); self.assertEqual(self.b.now("p/" + key), b"<b>B</b>"); code, said = self.run_("now", day); self.assertEqual(code, 0, said); self.assertIn("1 to be fetched", said); self.assertEqual(self.b.now("p/" + key), b"<b>A</b>")
        self.b.all = [x for x in self.b.all if x[2] != b"<b>A</b>"]; self.assertEqual(self.run_("try", day)[0], 4)
    def rows(self, s):
        with self.sql("box") as c: return c.execute(s).fetchall()
    def test_a_file_that_is_lost_while_others_are_fetched(self):
        self.file("report/two", "Anna"); day = self.dump(2); self.without("report/two")
        def on(what, key):
            if what == "copy" and key == "p/report/two": self.b.all = [x for x in self.b.all if not x[0].endswith("/report/one")]
        self.b.on = on; code, said = self.run_("now", day); self.assertEqual(code, 3, said); self.assertIn("1 files are lost", said); self.assertFalse(self.comes_in()); self.assertEqual(self.run_("start")[0], 3); self.assertFalse(self.comes_in())
        self.assertEqual(self.run_("start", "anyway")[0], 0); self.assertTrue(self.comes_in())
    def test_a_file_that_is_not_as_long_as_it_was(self):
        self.file("report/two", "Anna", b"12345"); self.q("update musagetes.file set bytes = 5 where key = 'report/two'"); day = self.dump(2); self.b.put("p/report/two", b""); self.b.put("p/report/two", b"1234567"); code, said = self.run_("now", day); self.assertEqual(code, 0, said); self.assertIn("1 to be fetched", said); self.assertEqual(self.b.now("p/report/two"), b"12345")
        self.b.all = [x for x in self.b.all if not x[0].endswith("/two") or x[2] != b"12345"]; code, said = self.run_("try", day); self.assertEqual(code, 4, said); self.assertIn("1 files are lost", said); self.assertEqual(self.run_("start")[0], 3); self.assertFalse(self.comes_in())
    def test_an_upload_that_nobody_had_taken_has_to_come_again(self):
        """Otherwise what came later under its key would be sent with the length of the first."""
        key, ticket = self.app("x = mcp.upload(who); t = x['url'].rpartition('/')[2]; mcp.uploaded(t, lambda: b'<b>A</b>'); print(x['page'], t)"); self.assertEqual(self.run_("now", self.first)[0], 0); before = self.times()[0]
        self.app(f"store.sweep_files(); mcp.uploaded({ticket!r}, lambda: b'<b>BB</b>')"); self.assertEqual(self.run_("now", before)[0], 0); take = lambda k, r: f"store.put(who, 'claude:one', {r!r}, 'report', 'T', page={k!r})"
        self.assertEqual(self.app(f"store.measure()\ntry: {take(key, 'r1')}\nexcept KeyError: print('refused')"), ["refused"]); new = self.app("x = mcp.upload(who); mcp.uploaded(x['url'].rpartition('/')[2], lambda: b'<b>CCC</b>'); print(x['page'])")[0]; self.app(take(new, "r2"))
        self.assertEqual(self.run_("now", self.first)[0], 0); before = self.times()[0]; self.assertEqual(self.run_("try", before)[0], 0); self.app("store.sweep_files()"); self.a_week_later(); self.assertEqual(self.run_("now", before)[0], 0); self.assertEqual(self.app(f"print(store.files.get({new!r}).decode())"), ["<b>CCC</b>"])
    def test_who_has_lost_the_lock_ends_at_once(self):
        """Its copy could otherwise arrive when another restore has let the service in long ago."""
        got = self.app("import accounts\nx = mcp.upload(who); t = x['url'].rpartition('/')[2]; mcp.uploaded(t, lambda: b'<b>A</b>'); store.put(who, 'claude:one', 'r1', 'report', 'T', page=x['page']); print(x['page'], t)"); key, ticket = got; a = self.dump(2); self.assertEqual(self.run_("now", self.first)[0], 0)
        self.app(f"store.sweep_files(); mcp.uploaded({ticket!r}, lambda: b'<b>B</b>'); store.put(who, 'claude:one', 'r2', 'report', 'T', page={key!r})"); b = self.dump(3); self.a_week_later()
        go, began = threading.Event(), threading.Event(); self.addCleanup(go.set); self.b.on = lambda what, k: what == "copy" and k == "p/" + key and (began.set() or go.wait(60)); p = self.start("now", a); self.assertTrue(began.wait(30)); self.assertFalse(self.comes_in())
        self.q("select pg_terminate_backend(pid) from pg_locks where locktype = 'advisory' and granted"); said = p.communicate(timeout=6)[0]; self.assertEqual(p.returncode, 3, said); self.assertIn("57P01", said); self.assertFalse(self.comes_in())          # and nobody has answered it yet
        self.b.on = lambda *a: False; self.assertEqual(self.run_("now", b)[0], 0); go.set(); self.assertEqual(self.app(f"import hashlib\nwith store.tx(who) as c: d = store.one(c, 'select sha256 from todo where file = %s', {key!r})['sha256']\nprint(hashlib.sha256(store.files.get({key!r})).hexdigest() == d)"), ["True"])
    def test_a_report_without_a_byte(self):
        self.file("report/two", "Anna", b"12345"); self.q("update musagetes.file set bytes = 0 where key = 'report/two'"); day = self.dump(2); self.b.put("p/report/two", b""); code, said = self.run_("now", day); self.assertEqual(code, 0, said); self.assertEqual(self.b.now("p/report/two"), b"12345")
        self.b.all = [x for x in self.b.all if not x[0].endswith("/two")]; self.b.put("p/report/two", b""); code, said = self.run_("try", day); self.assertEqual(code, 4, said); self.assertIn("1 files are lost", said)
    def test_a_dump_that_the_service_cannot_use(self):
        self.q("alter function musagetes.begin_as rename to x"); lacks = self.dump(2); self.q("alter function musagetes.x rename to begin_as"); self.q("revoke usage on schema musagetes from musagetes_app"); shut = self.dump(3); self.q("grant usage on schema musagetes to musagetes_app"); none = self.b.put("p/backup/musagetes-4.dump", self.dumped("--no-privileges"))
        for bad in (lacks, shut, none):
            for a in ("try", "now"):
                with self.subTest(a): code, said = self.run_(a, bad); self.assertEqual(code, 4, said); self.assertIn("whether the service can use it: UndefinedFunction 42883", said); self.is_as_it_was()
        self.q("alter function musagetes.begin_as rename to x"); self.assertEqual(self.run_("start")[0], 3); self.assertFalse(self.comes_in())
    def test_interrupted_just_when_a_transaction_has_ended(self):
        """Whether it was carried out is not certain then: only what surely is as it was lets the service in again."""
        by = """import runpy, signal, sys, psycopg
n = [int(sys.argv[1])]; sys.argv = sys.argv[2:]; end = psycopg.Transaction.__exit__
signal.signal(signal.SIGINT, signal.default_int_handler)                        # what a shell starts in the background does not hear it
def ended(t, *a):
    r = end(t, *a)
    if not t.connection.info.transaction_status:
        n[0] -= 1
        if not n[0]: signal.raise_signal(signal.SIGINT)
    return r
psycopg.Transaction.__exit__ = ended; runpy.run_path(sys.argv[0], run_name="__main__")"""
        self.file("report/two", "Anna"); day = self.dump(2); self.add("Dora")
        for n in (1, 2, 3, 4):                                                  # the new data; the newer steps; the look; the login
            with self.subTest(n):
                self.without("report/two"); code, said = self.run_("now", day, by=("-c", by, str(n))); self.assertEqual(code, 3, said); self.assertEqual(self.people(), ALL); self.assertEqual(self.comes_in(), n == 4); self.assertEqual(self.b.now("p/report/two"), b"1" if n == 4 else None)
                self.assertEqual(self.run_("start")[0], 0); self.assertTrue(self.comes_in()); self.assertEqual(self.b.now("p/report/two"), b"1"); self.assertEqual(self.run_("now", self.times()[0])[0], 0); self.assertEqual(self.people(), [*ALL, "Dora"])
    def test_no_word_of_anybody_in_the_log(self):
        self.q("create function musagetes.odd(text) returns int language sql immutable as 'select 1'"); self.q("create index on musagetes.person (musagetes.odd(name))"); self.q("create or replace function musagetes.odd(text) returns int language sql immutable as 'select $1::int'"); self.q("alter function musagetes.odd owner to host"); bad = self.dump(2)
        for a in ("now", "try"): code, said = self.run_(a, bad); self.assertEqual(code, 4, said); self.assertIn("STOPPED at filling the tables: InvalidTextRepresentation 22P02", said)          # run_ looks for the name
        self.q("drop function musagetes.odd cascade"); self.is_as_it_was()
    def test_a_version_from_before_leaves_a_newer_database_alone(self):
        self.q("comment on schema musagetes is '999-later'"); r = subprocess.run([HERE / "musagetes", "setup"], env=self.env, capture_output=True, text=True); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual((self.q("select obj_description('musagetes'::regnamespace)"), self.people()), (["999-later"], ["Anna", "Berta", "Clara"]))

class ByHand(unittest.TestCase):
    """The two ways back that a person types, with stand-ins for the commands: whatever fails, the service never runs over a copy from which nothing was deleted again."""
    def go(self, script, *a, shell="/bin/bash"): return subprocess.run([shell, "-c", script, "x", *a], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"}, timeout=30)
    def test_the_mac_counts_first_and_swaps_only_when_the_service_is_gone(self):
        s = (HERE / "monitor/restore.sh").read_text(); flow = s[s.index("if on -d musagetes -o /dev/null"):s.index("done_=swapped;")]
        stubs = """set -Eeuo pipefail; G=g L=l T=t new=n word=$1 stops=$2 writes=$3 n_=$4 asked=0
            on() { case "$*" in *"rename to"*) echo SWAPPED ;; *pg_stat_activity*) echo $writes ;; esac; }
            again() { echo "{\\"rows\\": $n_} $1"; [ $1 = rollback ] || echo COMMITTED; }
            launchctl() { [ $1 = bootout ] && { echo BOOTOUT; return 0; }; [ $stops = no ]; }
            sleep() { :; }\n"""
        for word, stops, writes, n, ends in (("", "yes", 0, 1, 1), ("", "yes", 0, 0, 1), ("anyway", "yes", 0, 0, 1), ("yes", "no", 0, 1, 1), ("yes", "yes", 1, 1, 1), ("yes", "yes", 0, 1, 0), ("yes", "yes", 0, 0, 0)):
            with self.subTest(word=word, stops=stops, writes=writes, n=n):
                r = self.go(stubs + flow, word, stops, str(writes), str(n)); self.assertEqual(r.returncode, ends, r.stdout + r.stderr); self.assertIn(f'"rows": {n}', r.stdout); self.assertEqual("BOOTOUT" in r.stdout, word == "yes"); self.assertEqual(("COMMITTED" in r.stdout, "SWAPPED" in r.stdout), (not ends, not ends))
    def test_the_commands_of_self_hosting_end_at_the_first_that_fails(self):
        md = (HERE / "docs/self-hosting.md").read_text(); doc = md[md.index("    ( set -e", md.index("## Back from a backup")):md.index("\n\nPaste all of it")]; self.assertEqual(doc.count("docker compose"), 4)
        for shell in ("/bin/bash", "/bin/zsh", "/bin/sh"):
            if not Path(shell).exists(): continue
            for bad, starts in (("nothing", True), ("stop musagetes", False), ("run --rm setup", False), ("alter database", False)):
                with self.subTest(shell=shell, bad=bad): r = self.go('docker() { case "$*" in *"' + bad + '"*) return 1 ;; *"up -d") echo STARTED ;; esac; }\n' + doc, shell=shell); self.assertEqual((r.returncode == 0, "STARTED" in r.stdout), (starts, starts), r.stderr)

WATCH = (HERE / "cloud/watch.yaml").read_text(); PARTS = dict(re.findall(r"^  (\w+):.*\n((?:(?:    .*)?\n)+)", WATCH.partition("\nResources:\n")[2].partition("\nOutputs:\n")[0], re.M))
class Template(unittest.TestCase):
    def test_who_may_do_what(self):
        roles = {n: p for n, p in PARTS.items() if "Type: AWS::IAM::Role" in p}; self.assertEqual(set(roles), {"Watch", "RestoreStart", "RestoreRun", "Restore"})
        for n, p in roles.items(): self.assertIn("policy/musagetes-limit", p); self.assertRegex(p, r"RoleName: musagetes-(watch|restore)"); self.assertEqual("ssm:GetParameters" in p, n == "RestoreStart"); self.assertNotRegex(p, r"Delete|\"\w+:\*\"")
        self.assertNotIn("s3", roles["Watch"]); self.assertNotIn("Bucket", roles["Watch"]); may = lambda n: set(re.findall(r"\b(s3:\w+)", roles[n])); self.assertEqual({n: {a for a in may(n) if "Put" in a} for n in roles}, {"Watch": set(), "RestoreStart": set(), "RestoreRun": {"s3:PutObject"}, "Restore": set()}); self.assertEqual(may("Restore"), set()); self.assertEqual(re.findall(r"\$\{Bucket\}/([\w/*]+)", roles["RestoreRun"].partition("Action: s3:PutObject")[2]), ["report/*", "sound/*", "backup/before/*"]); self.assertIn("Prefix: backup/before/, ExpirationInDays: 7", test_cloud.STACK); self.assertNotIn("logs:FilterLogEvents", roles["Restore"])
    def test_what_is_deleted_is_gone_within_fourteen_days(self):
        kept = re.findall(r"Id: ([\w-]+), .*?NoncurrentDays: (\d+)", test_cloud.STACK); self.assertEqual(kept, [("old-versions", "7"), ("old-dumps", "5")]); self.assertIn("Prefix: backup/", test_cloud.STACK); self.assertLessEqual(7 + 5 + 1, 14)          # a week until it is written over, the rule, and S3 counts from the next midnight
    def test_the_image_holds_the_restore(self):
        left = [l for l in (HERE / ".dockerignore").read_text().splitlines() if "cloud" in l]; self.assertEqual(left, ["cloud/*", "!cloud/restore.py"]); image = (HERE / "Dockerfile").read_text(); self.assertIn("COPY . /app\n", image); self.assertIn("/app/.venv", image); self.assertIn("postgresql-client-17", image)
        self.assertEqual(re.search(r"EntryPoint: \[(.*)\]", PARTS["RestoreTask"])[1], "/app/.venv/bin/python, /app/cloud/restore.py")
    def test_the_restore_finds_its_keys(self):
        keys = lambda p: dict(re.findall(r"Name: (\w+), ValueFrom: .*parameter/musagetes/([\w/-]+)", p)); setup = keys(test_cloud.PARTS["SetupTask"]); self.assertEqual({k: v for k, v in keys(PARTS["RestoreTask"]).items() if k != "MUSAGETES_SETTINGS"}, {k: v for k, v in setup.items() if k != "MUSAGETES_SETTINGS"}); self.assertEqual(keys(PARTS["RestoreTask"])["MUSAGETES_SETTINGS"], "settings")

class Scripts(test_cloud.Scripts):
    """What a script hands over in a file is written down with the call."""
    def setUp(self): super().setUp(); was = 'o.get("--cli-input-json")'; self.assertEqual(test_cloud.PLAY.count(was), 1); (self.d / "bin/aws").write_text(test_cloud.PLAY.replace(was, was + ' or o.get("--overrides") or o.get("--parameters")') % sys.executable); (self.d / "bin/sleep").write_text("#!/bin/sh\n"); (self.d / "bin/sleep").chmod(0o755)
    ME = "arn:task/musagetes/77"
    def restore(self, *a, **more):
        task = lambda i: {"taskDefinition": {"taskDefinitionArn": "arn:restore:1", "revision": 1, "family": "musagetes-restore", "containerDefinitions": [{"name": "restore", "image": i}]}}
        return self.go("restore.sh", *a, **{"ecs__describe_services": {"services": [{"desiredCount": more.pop("runs", 1), "taskDefinition": "arn:musagetes:7", "networkConfiguration": {"n": 1}}]}, "ecs__describe_task_definition": [task("1/musagetes:new"), task("1/musagetes:old")], "ecs__register_task_definition": {"taskDefinition": {"taskDefinitionArn": "arn:restore:2"}},
            "ecs__run_task": {"tasks": [{"taskArn": self.ME}], "failures": []}, "ecs__list_tasks": [{"taskArns": []}, {"taskArns": []}, {"taskArns": [self.ME]}], **self.ended(0), "logs__get_log_events": {"events": [{"message": "DONE"}]}, **more})
    def numbers(self): return [x[x.index("--desired-count") + 1] for x in self.log if x[2] == "update-service"]
    def test_a_rehearsal_leaves_the_service_alone(self):
        r = self.restore("try", "20260101_000000"); self.assertEqual((r.returncode, r.stderr), (0, "")); self.assertIn("DONE", r.stdout); self.assertEqual(self.numbers(), []); ran = next(x for x in self.log if x[2] == "run-task"); self.assertIn("arn:restore:2", ran); self.assertEqual(ran[-1], {"containerOverrides": [{"name": "restore", "command": ["try", "20260101_000000"]}]})
        self.assertEqual(next(x for x in self.log if x[2] == "register-task-definition")[-1]["containerDefinitions"][0]["image"], "1/musagetes:new")          # the image that runs
        for a in ((), ("now",), ("back",), ("try", "a", "b"), ("drop",), ("start", "now"), ("now", "a", "b"), ("back", "a")): self.assertEqual(self.go("restore.sh", *a).returncode, 2); self.assertEqual(self.log, [])
    def ended(self, code): return {"ecs__describe_tasks": {"tasks": [{"taskArn": self.ME, "lastStatus": "STOPPED", "stoppedReason": "it ended", "containers": [{"exitCode": code}]}]}}
    def test_the_service_starts_only_when_all_is_surely_whole(self):
        for code, numbers in ((0, ["0", "1"]), (4, ["0", "1"]), (1, ["0"]), (3, ["0"]), (5, ["0"]), (137, ["0"]), (None, ["0"])):
            with self.subTest(code): r = self.restore("now", "20260101_000000", **self.ended(code)); self.assertEqual((r.returncode, self.numbers()), (1 if code != 0 else 0, numbers), r.stderr); self.assertEqual("STANDS STILL" in r.stderr, numbers == ["0"])
        for more in ({"ecs__run_task": {"tasks": [], "failures": [{"reason": "RESOURCE:ENI"}]}}, {"ecs__run_task": {"error": "the line broke"}}, {"ecs__describe_tasks": {"error": "the line broke"}}, {"ecs__wait__tasks_stopped": {"error": "timed out"}}, {"ecs__wait__services_stable": {"error": "timed out"}}):
            with self.subTest(more): r = self.restore("now", "20260101_000000", **more); self.assertEqual((r.returncode, self.numbers()), (1, ["0"])); self.assertIn("STANDS STILL", r.stderr); self.assertEqual("arn:task/musagetes/77" in r.stderr, "tasks" in str(more) and "run" not in str(more))
        r = self.restore("now", "20260101_000000", ecs__update_service=[{}, {"error": "refused"}]); self.assertEqual(r.returncode, 1); self.assertIn("DOES NOT RUN", r.stderr)
    def test_one_restore_at_a_time(self):
        me, it = self.ME, "arn:task/musagetes/66"; tasks = lambda *s: {"tasks": [{"taskArn": a, "lastStatus": l, "stoppedReason": "it ended", "containers": [{"exitCode": 0}]} for a, l in s]}; none = {"taskArns": []}
        for l in ("PENDING", "RUNNING", "STOPPING", "DEPROVISIONING"):
            for a in (("now", "20260101_000000"), ("start",)):
                lists = [none, {"taskArns": [it]}] if l in ("STOPPING", "DEPROVISIONING") else [{"taskArns": [it]}, none]; r = self.restore(*a, ecs__list_tasks=lists, ecs__describe_tasks=tasks((it, l))); self.assertEqual((r.returncode, self.numbers()), (1, []), a); self.assertIn(f"tasks-stopped --cluster musagetes --tasks {it}", r.stderr); self.assertNotIn("run-task", [x[2] for x in self.log]); self.assertNotIn("STANDS STILL", r.stderr)
        r = self.restore("now", "20260101_000000", ecs__list_tasks=[none, {"taskArns": [it]}, {"taskArns": [me]}, {"taskArns": [it]}], ecs__describe_tasks=[tasks((it, "STOPPED")), tasks((it, "STOPPED"), (me, "PENDING"))]); self.assertEqual((r.returncode, self.numbers()), (0, ["0", "1"]), r.stderr)          # one that has ended, and itself
        r = self.restore("now", "20260101_000000", ecs__list_tasks=[none, none, {"taskArns": [me, it]}, none], ecs__describe_tasks=tasks((it, "PENDING"), (me, "PENDING"))); self.assertEqual((r.returncode, self.numbers()), (1, ["0"])); self.assertIn(it, r.stderr); stopped = [x for x in self.log if x[2] == "stop-task"]; self.assertEqual([x[x.index("--task") + 1] for x in stopped], [me])          # both began at the same moment
        r = self.restore("now", "20260101_000000", ecs__list_tasks={"error": "the line broke"}); self.assertEqual((r.returncode, self.log[-1][2]), (1, "list-tasks")); self.assertEqual(self.numbers(), [])
        r = self.restore("now", "20260101_000000", ecs__list_tasks=[none, none, {"error": "the line broke"}]); self.assertEqual((r.returncode, self.numbers()), (1, ["0"])); self.assertIn("stop-task", [x[2] for x in self.log])
        r = self.restore("now", "20260101_000000", ecs__list_tasks=[none] * 6 + [{"taskArns": [me, it]}, none], ecs__describe_tasks=tasks((it, "PENDING"), (me, "PENDING"))); self.assertEqual((r.returncode, self.numbers()), (1, ["0"])); self.assertIn("stop-task", [x[2] for x in self.log])          # not even itself is listed at first: that says nothing about others
        gone = {"failures": [{"arn": it, "reason": "MISSING"}]}
        for bare in ({"tasks": [], **gone}, {"tasks": [], "failures": []}, {"tasks": [{"taskArn": it}], "failures": []}):          # it does not say what became of the other one
            for a in (("now", "20260101_000000"), ("start",)):
                r = self.restore(*a, ecs__list_tasks={"taskArns": [it]}, ecs__describe_tasks=bare); self.assertEqual((r.returncode, self.numbers()), (1, [])); self.assertNotIn("run-task", [x[2] for x in self.log]); self.assertIn("does not say", r.stderr); self.assertEqual(len([x for x in self.log if x[2] == "list-tasks"]), 15 * 2)
                r = self.restore(*a, ecs__list_tasks=[none, none, {"taskArns": [me, it]}], ecs__describe_tasks={**bare, "tasks": [*bare["tasks"], *tasks((me, "PENDING"))["tasks"]]}); self.assertEqual((r.returncode, self.numbers()), (1, ["0"])); self.assertEqual([x[x.index("--task") + 1] for x in self.log if x[2] == "stop-task"], [me]); self.assertEqual(len([x for x in self.log if x[2] == "list-tasks"]), 2 + 15 * 2)
        r = self.restore("now", "20260101_000000", ecs__list_tasks=[none, none, {"taskArns": [me, it]}], ecs__describe_tasks=[{**tasks((me, "PENDING")), **gone}, tasks((me, "PENDING"), (it, "STOPPED"))]); self.assertEqual((r.returncode, self.numbers()), (0, ["0", "1"]), r.stderr)          # it says so the next time
        r = self.restore("now", "20260101_000000", ecs__list_tasks=[{"taskArns": [it]}, none, {"taskArns": [it]}, none, {"taskArns": [me, it]}], ecs__describe_tasks=[{"tasks": [], **gone}, tasks((it, "STOPPED")), tasks((me, "PENDING"), (it, "STOPPED"))]); self.assertEqual((r.returncode, self.numbers()), (0, ["0", "1"]), r.stderr)          # also before it began
        r = self.restore("now", "20260101_000000", ecs__list_tasks=none); self.assertEqual((r.returncode, self.numbers()), (1, ["0"])); self.assertIn("stop-task", [x[2] for x in self.log]); self.assertIn("STANDS STILL", r.stderr)          # and never later
        self.assertIn('Action: "ecs:StopTask"', PARTS["Restore"]); self.assertIn('"aws:ResourceTag/Name": musagetes-restore', PARTS["Restore"]); self.assertIn("key=Name,value=musagetes-restore", (HERE / "cloud/restore.sh").read_text())
        for a in (("try",), ("list",)): self.assertEqual(self.restore(*a, ecs__list_tasks={"taskArns": [it]}, ecs__describe_tasks=tasks((it, "RUNNING"))).returncode, 0)
    def test_a_service_that_stood_still_is_started_only_by_start(self):
        for a in (("now", "20260101_000000"), ("try", "20260101_000000"), ("list",)):
            for code in (0, 4, 5, 137): r = self.restore(*a, runs=0, **self.ended(code)); self.assertEqual((r.returncode, self.numbers()), (int(code != 0), []), a)
        for code, numbers in ((0, ["1"]), (3, []), (5, []), (137, [])): r = self.restore("start", runs=0, **self.ended(code)); self.assertEqual((r.returncode, self.numbers()), (int(code != 0), numbers)); self.assertEqual(next(x for x in self.log if x[2] == "run-task")[-1]["containerOverrides"][0]["command"], ["start"])
        r = self.restore("start", "anyway", runs=0); self.assertEqual((r.returncode, self.numbers()), (0, ["1"])); self.assertEqual(next(x for x in self.log if x[2] == "run-task")[-1]["containerOverrides"][0]["command"], ["start", "anyway"])
        for code, numbers in ((0, ["0", "1"]), (3, ["0"])): r = self.restore("start", **self.ended(code)); self.assertEqual((r.returncode, self.numbers()), (int(code != 0), numbers))          # one that runs is stopped first
    def watch(self, said="", **more):
        out = {"Cluster": "musagetes", "Service": "musagetes", "BalancerFullName": "app/musagetes/1", "TargetsFullName": "targetgroup/musagetes/1", "LogGroup": "/musagetes", "Bucket": "musagetes-x"}; first = {"Stacks": [{"Parameters": [{"ParameterKey": "Domain", "ParameterValue": "example.org"}], "Outputs": [{"OutputKey": k, "OutputValue": v} for k, v in out.items()]}]}
        at = [x if "error" in x else {"Stacks": [x]} for x in more.pop("at")]
        return self.go("watch.sh", said=said, **{"cloudformation__describe_stacks": [first, *at], "acm__list_certificates": {"CertificateSummaryList": [{"DomainName": "api.example.org", "CertificateArn": "arn:c"}]}, "ecs__describe_task_definition": {"taskDefinition": {"containerDefinitions": [{"image": "1/musagetes:a"}]}}, "sts__get_caller_identity": {"Account": "1"},
            "ce__list_cost_allocation_tags": {"CostAllocationTags": [{"Status": "Inactive"}]}, "ce__update_cost_allocation_tags_status": {"Errors": []}, **more})
    def test_the_watch_is_made_once_and_keeps_the_address(self):
        none = {"error": "Stack with id musagetes-watch does not exist"}; r = self.watch("a@example.org\n", at=[none, {"StackStatus": "CREATE_IN_PROGRESS"}, {"StackStatus": "CREATE_COMPLETE"}]); self.assertEqual((r.returncode, r.stderr), (0, "")); made = next(x for x in self.log if x[2] == "create-stack")
        asked = set(re.findall(r"^  (\w+): \{Type", WATCH.partition("Parameters:")[2].partition("Resources:")[0], re.M)); self.assertEqual({p["ParameterKey"]: p.get("ParameterValue") for p in made[-1]}.keys(), asked - {"Budget"}); self.assertNotIn("a@example.org", json.dumps([x[:-1] if x is made else x for x in self.log]) + r.stdout); self.assertIn("ce update-cost-allocation-tags-status", self.did)
        r = self.watch(at=[{"StackStatus": "CREATE_COMPLETE"}, {"StackStatus": "UPDATE_COMPLETE"}]); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn({"ParameterKey": "Mail", "UsePreviousValue": True}, next(x for x in self.log if x[2] == "update-stack")[-1])
        for said in ("", "no address"): r = self.watch(said, at=[none]); self.assertEqual(r.returncode, 1); self.assertFalse([d for d in self.did if d.endswith("te-stack")])
        r = self.watch(at=[{"StackStatus": "CREATE_COMPLETE"}, {"StackStatus": "UPDATE_COMPLETE"}], ce__list_cost_allocation_tags={"CostAllocationTags": []}); self.assertEqual(r.returncode, 3); self.assertIn("STILL COUNTS NOTHING", r.stdout)
for mine, its in ((Restore, test_box.Box), (Scripts, test_cloud.Scripts)):
    for n in vars(its):
        if n.startswith("test_"): setattr(mine, n, None)                        # these are run where they stand
del mine, its, n
if __name__ == "__main__": unittest.main()
