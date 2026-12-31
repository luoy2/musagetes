"""The program as it runs in a container: every setting from the environment, a Postgres that is reached over the network with passwords. Needs Postgres 17. Run in test/ with ../.venv/bin/python -m unittest test_box"""
import base64, contextlib, http.server, json, os, secrets, shutil, socket, subprocess, tempfile, threading, time, unittest, urllib.request
from pathlib import Path
from here import REPO
import psycopg
import postgres, throwaway
BIN = next((p for p in ("/opt/homebrew/opt/postgresql@17/bin/", "/usr/lib/postgresql/17/bin/") if Path(p).is_dir()), "")
quiet = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
def free():
    with contextlib.closing(socket.socket()) as s: s.bind(("127.0.0.1", 0)); return s.getsockname()[1]

class Box(unittest.TestCase):
    maxDiff = None
    @classmethod
    def setUpClass(c):
        c.home = throwaway.folder("mgb."); c.addClassCleanup(shutil.rmtree, c.home, ignore_errors=True); c.key, c.pw, c.at = secrets.token_hex(16), secrets.token_hex(16), free(); (c.home / "pw").write_text(c.key)
        subprocess.run([BIN + "initdb", "-D", c.home / "pg", "-U", "super", f"--pwfile={c.home / 'pw'}", "--auth=scram-sha-256", "-E", "UTF8", "--locale=C"], check=True, **quiet); c.addClassCleanup(subprocess.run, [BIN + "pg_ctl", "-D", c.home / "pg", "-m", "immediate", "stop"], **quiet)
        subprocess.run([BIN + "pg_ctl", "-D", c.home / "pg", "-w", "-l", c.home / "log", "-o", f"-c listen_addresses=127.0.0.1 -c port={c.at} -c unix_socket_directories='' -c log_statement=all", "start"], check=True, **quiet)
        with c.sql("postgres") as p: p.execute(f"create role host login createdb createrole bypassrls password '{c.key}'")            # like the administrator of a database that is rented: no superuser
        (c.home / "tailscale").write_text('#!/bin/sh\necho \'{"Self": {"UserID": 1}, "User": {"1": {"LoginName": "o"}}}\'\n'); (c.home / "tailscale").chmod(0o755)
        (c.home / "config.json").write_text(json.dumps({"backup": {"to": str(c.home / "backup")}})); (c.home / "backup").mkdir(); c.port = free()
        c.env = {"HOME": str(c.home), "PATH": f"{c.home}:{BIN}:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin", "MUSAGETES_STATE": str(c.home / "state"), "MUSAGETES_PORT": str(c.port), "MUSAGETES_CONFIG": str(c.home / "config.json"), "MUSAGETES_CODEX": "true",
                 "MUSAGETES_DATABASE": c.named("box", c.pw), "MUSAGETES_ADMIN": "host", "MUSAGETES_ADMIN_PASSWORD": c.key}
        r = c.go("setup"); assert not r.returncode, r.stderr; c.said = r.stdout + r.stderr
    @classmethod
    def named(c, db, pw): return f"host=127.0.0.1 port={c.at} dbname={db} user=musagetes_app password={pw}"
    @classmethod
    def sql(c, db): return psycopg.connect(f"host=127.0.0.1 port={c.at} dbname={db} user=super password={c.key}", autocommit=True)
    @classmethod
    def go(c, *a, **more): return subprocess.run([REPO / "musagetes", *a], env={**c.env, **more}, capture_output=True, text=True, timeout=60)
    def test_setup_makes_the_login_and_nobody_sees_its_password(self):
        r = self.go("setup"); self.assertEqual((r.returncode, r.stderr), (0, "")); said = self.said + r.stdout; log = (self.home / "log").read_text(); self.assertIn("create role musagetes_app", log)
        for p in (self.pw, self.key): self.assertNotIn(p, said)
        self.assertNotIn(self.pw, log)
        with psycopg.connect(self.named("box", self.pw)) as c: self.assertEqual(c.execute("select rolsuper or rolcreaterole or rolbypassrls from pg_roles where rolname = current_user").fetchone(), (False,))
    @unittest.skipUnless(BIN.startswith("/opt/homebrew"), "Homebrew on a Mac")
    def test_postgres_17_is_found_beside_another_version(self):
        """Homebrew links the first version somebody installs, and leaves 17 in its own folder when another is there."""
        r = subprocess.run([REPO / ".venv/bin/python", "-c", "import config, shutil; print(*(shutil.which(n) for n in ('postgres', 'initdb', 'pg_config', 'pg_dump')), sep='\\n')"], cwd=REPO / "server", env=self.env, capture_output=True, text=True); self.assertEqual({str(Path(p).parent) + "/" for p in r.stdout.split()}, {BIN}, r.stderr)
    def test_a_trial_on_the_same_server_leaves_login_and_database_alone(self):
        """The login belongs to the whole server. The administrator that is left in the environment must not lead a trial to the database in use."""
        r = self.go("setup", MUSAGETES_DATABASE=self.named("trial", "another")); self.assertEqual(r.returncode, 1); self.assertIn("password authentication failed", r.stderr); psycopg.connect(self.named("box", self.pw)).close()
        with self.sql("box") as c: c.execute("comment on schema musagetes is '000'")
        r = self.go("setup", MUSAGETES_DATABASE=self.named("trial", self.pw)); self.assertEqual(r.returncode, 0, r.stderr)
        with self.sql("box") as c: self.assertEqual(c.execute("select obj_description('musagetes'::regnamespace)").fetchone(), ("000",)); c.execute("comment on schema musagetes is '%s'" % postgres.steps()[-1].stem)
    def test_it_serves_ends_on_a_signal_and_goes_on(self):
        tokens = []
        for _ in range(2):
            with open(self.home / "serve.log", "a") as f: p = subprocess.Popen([REPO / "musagetes", "serve"], env=self.env, stdout=f, stderr=subprocess.STDOUT)
            self.addCleanup(p.kill); end = time.time() + 20; ok = None
            while not ok and time.time() < end:
                with contextlib.suppress(OSError): ok = urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=5).read()
                time.sleep(.05)
            self.assertEqual(ok, b'{"ok": true}', (self.home / "serve.log").read_text()[-500:]); tokens.append((self.home / "state/computer.json").read_text()); p.terminate(); self.assertEqual(p.wait(8), 0)
        self.assertEqual(*tokens)
        r = self.go("serve", MUSAGETES_ADDRESS="192.0.2.1"); self.assertEqual(r.returncode, 1); self.assertIn("assign requested address", r.stderr)            # an address of nobody: so the setting counts
    def test_the_backup_is_made_as_the_administrator(self):
        with self.sql("box") as c: c.execute("insert into musagetes.person (issuer, subject, name) values ('x', 'y', 'somebody')")
        r = subprocess.run([REPO / ".venv/bin/python", "-c", "import clock; clock.backup(True)"], cwd=REPO / "server", env=self.env, capture_output=True, text=True); self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertIn("somebody", subprocess.run([BIN + "pg_restore", "-a", "-t", "person", "-f", "-", next((self.home / "backup").glob("*.dump"))], capture_output=True, text=True, check=True).stdout)
    def night(self, call="clock.backup(True)", **more): r = subprocess.run([REPO / ".venv/bin/python", "-c", "import clock; " + call], cwd=REPO / "server", env={**self.env, **more}, capture_output=True, text=True, timeout=60); return r.returncode, r.stdout + r.stderr
    def nights(self, **files):
        """A backup with these files, each {name: (days since the service deleted it, or None; whether it is there still; whether it is listed again)}."""
        at, to = self.home / "state/files/report", self.home / "backup"; [shutil.rmtree(d, ignore_errors=True) for d in (at, to)]; at.mkdir(parents=True); (to / "files/report").mkdir(parents=True); (self.home / "state/backup.stopped").unlink(missing_ok=True); self.addCleanup(lambda: [p.unlink() for p in to.glob("*.dump")])
        with self.sql("box") as c:
            c.execute("truncate musagetes.dropped, musagetes.file cascade")
            for n, (days, there, listed) in files.items():
                (to / "files/report" / n).write_text(n); os.utime(to / "files/report" / n, (time.time() - ((days or 0) + 1) * 86400,) * 2); there and (at / n).write_text(n); k = "report/" + n
                if days is not None: c.execute("insert into musagetes.dropped values (%s, now() - make_interval(secs => %s))", (k, days * 86400))
                if listed: c.execute("insert into musagetes.file (key, person_id, drop_at) values (%s, gen_random_uuid(), null)", (k,))
    def kept(self): return sorted(p.name for p in (self.home / "backup/files/report").iterdir())
    def test_what_was_deleted_goes_from_the_backup_after_thirteen_days(self):
        self.nights(gone=(13.01, False, False), young=(12.9, False, False), again=(20, False, True), back=(20, True, False), used=(None, True, True), stray=(None, False, False)); code, said = self.night(); self.assertEqual(code, 0, said); self.assertEqual(self.kept(), ["again", "back", "stray", "used", "young"]); self.assertIn("1 files deleted, 2 that nobody knows are left alone", said)
        self.assertEqual(self.night()[0], 0); self.assertEqual(self.kept(), ["again", "back", "stray", "used", "young"]); self.assertEqual(sorted(p.name for p in (self.home / "state/files/report").iterdir()), ["back", "used"])
    def test_an_empty_database_or_folder_deletes_nothing_from_the_backup(self):
        names = {f"n{i}": (None, False, False) for i in range(5)}; self.nights(**names); self.assertEqual(self.night()[0], 0); self.assertEqual(self.kept(), sorted(names))
        shutil.rmtree(self.home / "state/files"); self.assertEqual(self.night()[0], 0); self.assertEqual(self.kept(), sorted(names))
    def test_much_at_once_waits_for_a_person(self):
        names = {f"n{i}": (20, False, False) for i in range(51)}; stopped = self.home / "state/backup.stopped"; self.nights(**names, **{f"u{i}": (None, True, True) for i in range(50)})
        for _ in range(2): self.assertEqual(self.night()[0], 0); self.assertEqual(len(self.kept()), 101); self.assertEqual(stopped.read_text().split(), ["51", "101"])
        self.assertEqual(self.night("clock.forget(True)")[0], 0); self.assertEqual(len(self.kept()), 50); self.assertFalse(stopped.exists())
        for more, left in ((51, 51), (0, 0)): self.nights(**dict(list(names.items())[:51 if more else 50]), **{f"u{i}": (None, True, True) for i in range(more)}); self.assertEqual(self.night()[0], 0); self.assertEqual(len(self.kept()), left); self.assertFalse(stopped.exists())          # only half of it; only fifty
    def test_old_dumps_go_but_never_the_newest(self):
        self.nights(); to = self.home / "backup"; old = lambda n, days: (to / n).exists() or (to / n).write_text(n); at = lambda n, days: (old(n, days), os.utime(to / n, (time.time() - days * 86400,) * 2)); at("musagetes-8.dump", 13.1); at("musagetes-9.dump", 12.9); at("other.txt", 90)
        self.assertEqual(self.night()[0], 0); self.assertEqual(sorted(p.name for p in to.glob("musagetes-*")), sorted(["musagetes-9.dump", f"musagetes-{time.localtime().tm_wday}.dump"])); self.assertTrue((to / "other.txt").exists())
        [p.unlink() for p in to.glob("musagetes-*")]; at("musagetes-7.dump", 40); at("musagetes-8.dump", 50); self.assertEqual(self.night("clock.forget()")[0], 0); self.assertEqual([p.name for p in to.glob("musagetes-*")], ["musagetes-7.dump"])
    def test_a_dump_that_is_kept_still_finds_its_files(self):
        """The newest one is old, and one could not be deleted: nothing goes that was there when it was made."""
        to = self.home / "backup"; at = lambda n, days: ((to / n).write_text(n), os.utime(to / n, (time.time() - days * 86400,) * 2))
        self.nights(before=(41, False, False), after=(39, False, False), just=(40.05, False, False)); at("musagetes-7.dump", 40); code, said = self.night("clock.forget(True)"); self.assertEqual(code, 0, said); self.assertEqual(self.kept(), ["after", "just"])
        real = shutil.which("rsync", path="/opt/homebrew/bin:/usr/bin"); fake = self.home / "fake"; fake.mkdir(exist_ok=True); slow = lambda call: "import os; os.environ['PATH'] = " + repr(f"{fake}:") + " + os.environ['PATH']; " + call
        for how, fails in (("echo broken >&2; exit 23", True), ("exit 0", False)):          # it says so, or it does not
            self.nights(gone=(20, False, False)); at("musagetes-8.dump", 30); at("musagetes-9.dump", 1); (fake / "rsync").write_text(f'#!/bin/sh\ncase "$*" in --delete-missing-args*/files/) ;; --delete-missing-args*) {how};; esac\nexec {real} "$@"\n'); (fake / "rsync").chmod(0o755)
            code, said = self.night(slow("clock.forget()")); self.assertEqual(bool(code), fails, said); self.assertEqual(self.kept(), ["gone"]); self.assertTrue((to / "musagetes-8.dump").exists())
            self.assertEqual(self.night("clock.forget()")[0], 0); self.assertEqual(self.kept(), []); self.assertFalse((to / "musagetes-8.dump").exists())
        # The newest is fourteen days old, and a file went after it. What was gone before it goes.
        self.nights(before=(15, False, False), after=(13.5, False, False)); at("musagetes-7.dump", 14); self.assertEqual(self.night("clock.forget(True)")[0], 0); self.assertEqual(self.kept(), ["after"])
    def test_a_file_that_was_used_again_stays_when_an_old_database_comes_back(self):
        """Its old record comes back with that database, while the dumps of the days between need the file."""
        self.nights(again=(20, False, False), gone=(20, False, False)); os.utime(self.home / "backup/files/report/again", (time.time() - 2 * 86400,) * 2); code, said = self.night(); self.assertEqual(code, 0, said); self.assertEqual(self.kept(), ["again"]); self.assertIn("1 files deleted, 1 that nobody knows are left alone", said)
    def test_a_dump_is_as_old_as_its_beginning(self):
        fake = self.home / "slow"; fake.mkdir(); (fake / "pg_dump").write_text(f'#!/bin/sh\n{BIN}pg_dump "$@" && sleep 3\n'); (fake / "pg_dump").chmod(0o755); self.nights(); began = time.time()
        code, said = self.night(PATH=f"{fake}:{self.env['PATH']}"); self.assertEqual(code, 0, said); self.assertLess(next((self.home / "backup").glob("*.dump")).stat().st_mtime, began + 2.9)
    def test_one_moment_for_dumps_and_files(self):
        """The thirteen days are over while it looks: a dump that is kept by then keeps its file."""
        to = self.home / "backup"; self.nights(gone=(13 - 1 / 86400, False, False)); (to / "musagetes-7.dump").write_text("x"); (to / "musagetes-8.dump").write_text("x"); os.utime(to / "musagetes-7.dump", (time.time() - 13 * 86400 + 5,) * 2)
        code, said = self.night("import time; was = clock.store.dropped; clock.store.dropped = lambda: time.sleep(3) or was(); clock.forget()"); self.assertEqual(code, 0, said); self.assertEqual(self.kept(), ["gone"]); self.assertTrue((to / "musagetes-7.dump").exists())
    def test_by_night_and_by_hand_at_once(self):
        """The one that comes second leaves, says who is there, and has touched nothing; what was left behind by a crash is not copied over a dump."""
        real = shutil.which("rsync", path="/opt/homebrew/bin:/usr/bin"); fake = self.home / "fake"; fake.mkdir(exist_ok=True); to = self.home / "backup"; go = self.home / "go"; here = self.home / "here"; path = "import os; os.environ['PATH'] = " + repr(f"{fake}:") + " + os.environ['PATH']; "; today = f"musagetes-{time.localtime().tm_wday}.dump"
        (fake / "rsync").write_text(f'#!/bin/sh\nif [ ! -f {here} ]; then touch {here}; while [ ! -f {go} ]; do sleep .05; done; fi\nexec {real} "$@"\n'); (fake / "rsync").chmod(0o755)
        for first, second in (("clock.forget(True)", "clock.backup(True)"), ("clock.backup(True)", "clock.forget(True)")):
            [p.unlink(missing_ok=True) for p in (go, here)]; self.nights(gone=(20, False, False)); (to / today).write_text("old"); os.utime(to / today, (time.time() - 14 * 86400,) * 2); (to / "musagetes-8.dump").write_text("x")
            p = subprocess.Popen([REPO / ".venv/bin/python", "-c", "import clock; " + path + first], cwd=REPO / "server", env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); end = time.time() + 30
            while not here.exists(): self.assertLess(time.time(), end); time.sleep(.05)
            code, said = self.night(second); self.assertEqual(code, 1); self.assertRegex(said, f"busy: {'forget' if 'forget' in first else 'backup'}, process {p.pid}, since "); self.assertEqual(((to / today).read_text(), self.kept()), ("old", ["gone"]))
            go.touch(); said = p.communicate(timeout=60)[0]; self.assertEqual(p.returncode, 0, said); self.assertEqual(self.kept(), []); self.assertEqual(self.night(second)[0], 0); self.assertEqual((to / today).read_bytes()[:5], b"PGDMP")
        left = self.home / "state/musagetes-9.dump"; left.write_text("half"); self.addCleanup(left.unlink, missing_ok=True); (to / "musagetes-9.dump").write_text("whole"); os.utime(to / "musagetes-9.dump", (time.time() - 20 * 86400,) * 2); (to / "musagetes-before-upgrade.dump").write_text("x"); os.utime(to / "musagetes-before-upgrade.dump", (time.time() - 21 * 86400,) * 2)
        self.assertEqual(self.night("clock.forget()")[0], 0); self.assertEqual(sorted(p.name for p in to.glob("*.dump")), sorted([today, "musagetes-8.dump"])); self.assertEqual(left.read_text(), "half")
    def test_the_lock_outlives_a_clearing_up_that_is_killed(self):
        """Its rsync still runs, and the same file is used again meanwhile: the backup by night has to wait for it."""
        real = shutil.which("rsync", path="/opt/homebrew/bin:/usr/bin"); fake = self.home / "last"; fake.mkdir(); go, here, done = (self.home / n for n in ("last.go", "last.here", "last.done")); f = self.home / "state/files/report/again"
        (fake / "rsync").write_text(f'#!/bin/sh\ncase "$*" in --delete-missing-args*/files/) touch {here}; while [ ! -f {go} ]; do sleep .05; done; {real} "$@"; touch {done};; *) exec {real} "$@";; esac\n'); (fake / "rsync").chmod(0o755); self.nights(again=(20, False, False), used=(None, True, True))
        p = subprocess.Popen([REPO / ".venv/bin/python", "-c", f"import os; os.environ['PATH'] = '{fake}:' + os.environ['PATH']; import clock; os.environ['PATH'] = '{fake}:' + os.environ['PATH']; clock.forget(True)"], cwd=REPO / "server", env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); self.addCleanup(go.touch); end = time.time() + 30
        while not here.exists(): self.assertLess(time.time(), end); time.sleep(.05)
        p.kill(); p.wait(); f.write_text("new")
        with self.sql("box") as c: c.execute("insert into musagetes.file (key, person_id, drop_at) values ('report/again', gen_random_uuid(), null)")
        code, said = self.night(); self.assertEqual(code, 1); self.assertIn("busy: forget, process " + str(p.pid), said); go.touch()
        while not done.exists(): self.assertLess(time.time(), end); time.sleep(.05)
        time.sleep(.3); code, said = self.night(); self.assertEqual(code, 0, said); self.assertEqual((self.home / "backup/files/report/again").read_text(), "new"); self.assertEqual(self.kept(), ["again", "used"])
    def test_a_backup_that_failed_forgets_nothing_and_the_next_one_does(self):
        """rsync breaks off: at the copying, and in the middle of the clearing up."""
        real = shutil.which("rsync", path="/opt/homebrew/bin:/usr/bin"); fake = self.home / "fake"; fake.mkdir(exist_ok=True)
        for when in ("-a *", "--delete-missing-args *"):
            self.nights(gone=(20, False, False), used=(None, True, True)); (fake / "rsync").write_text(f'#!/bin/sh\ncase "$*" in {when.replace(" ", chr(92) + " ")}) echo broken >&2; exit 12;; esac\nexec {real} "$@"\n'); (fake / "rsync").chmod(0o755)
            code, said = self.night("import os; os.environ['PATH'] = " + repr(f"{fake}:") + " + os.environ['PATH']; clock.backup(True)"); self.assertEqual(code, 1); self.assertIn("broken", said); self.assertEqual(self.kept(), ["gone", "used"]); self.assertEqual(self.night()[0], 0); self.assertEqual(self.kept(), ["used"])
    def test_nothing_of_a_container_has_to_last(self):
        """All settings and keys from the environment, files and the dump in a bucket: a second container with an empty disk goes on where the first one was."""
        b = Bucket(); self.addCleanup(b.end); key = base64.b64encode(os.urandom(32)).decode(); reader = secrets.token_hex(8)
        cfg = {"address": "http://localhost:1", "front": "http://localhost:2", "sign_in": {"with": "code"}, "keys": {"seal_command": "printenv SEAL", "push_command": "printenv PUSH"}, "files": {"bucket": "b", "prefix": "p/", "region": "us-east-1", "endpoint": b.url},
               "backup": {"to": "bucket", "database": self.named("far", "").replace("musagetes_app password=", "musagetes_backup"), "password_command": "printenv READER"}}
        env = {**self.env, "MUSAGETES_DATABASE": self.named("far", self.pw), "MUSAGETES_SETTINGS": json.dumps(cfg), "SEAL": key, "PUSH": base64.b64encode(os.urandom(32)).decode(), "READER": reader, "AWS_ACCESS_KEY_ID": "a", "AWS_SECRET_ACCESS_KEY": "s"}
        for k in (reader, reader + "2"): r = self.go("setup", **{**env, "MUSAGETES_BACKUP_PASSWORD": k}); self.assertEqual(r.returncode, 0, r.stderr); self.assertNotIn(k, r.stdout + r.stderr)
        env["READER"] += "2"; [env.pop(k) for k in ("MUSAGETES_ADMIN", "MUSAGETES_ADMIN_PASSWORD", "MUSAGETES_CONFIG")]; page = "<h1>一页</h1>"
        def there(code, n): (self.home / f"box{n}").mkdir(exist_ok=True); r = subprocess.run([REPO / ".venv/bin/python", "-c", "import accounts, clock, store, web; who = store.Who(store.joined('invited', 'x', 'x', True));" + code], cwd=REPO / "server", env={**env, "MUSAGETES_STATE": str(self.home / f"box{n}")}, capture_output=True, text=True); self.assertEqual((r.returncode, r.stderr[-900:]), (0, "")); return r.stdout.split()
        one = there(f"k = store.new_page(who, {page!r}.encode()); store.new_file(who, 'report/gone', b'1'); print(k, accounts.signed('x', 1), web.vapid()[1]); clock.backup(True)", 1)
        two = there(f"print(store.files.get({one[0]!r}).decode(), accounts.opened('x', {one[1]!r}), web.vapid()[1], store.files.size({one[0]!r}), store.files.size('nothing')); store.files.delete('report/gone')", 2)
        self.assertEqual(two, [page, "1", one[2], str(len(page.encode())), "0"]); self.assertEqual(sorted(b.has), sorted(["/b/p/" + one[0], next(k for k in b.has if "/backup/" in k)])); self.assertEqual([p.name for n in (1, 2) for p in (self.home / f"box{n}").rglob("*") if p.is_file()], [])
        (self.home / "d").write_bytes(next(v for k, v in b.has.items() if "/backup/" in k)); self.assertIn(one[0], subprocess.run([BIN + "pg_restore", "-a", "-t", "file", "-f", "-", self.home / "d"], capture_output=True, text=True, check=True).stdout)
        with psycopg.connect(self.named("far", "").replace("musagetes_app password=", f"musagetes_backup password={reader}2"), autocommit=True) as c: self.assertRaises(psycopg.errors.InsufficientPrivilege, c.execute, "delete from musagetes.file")
        b.down = True; self.assertEqual(there("""
try: store.files.get('x')
except store.Down: print('down')""", 2), ["down"])

class Bucket:
    """What S3 does, as far as we ask."""
    def __init__(self):
        me = self; self.has, self.down = {}, False
        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def log_message(self, *a): pass
            def do(self):
                k = self.path.partition("?")[0]; n = int(self.headers.get("x-amz-decoded-content-length") or self.headers.get("Content-Length") or 0); raw = self.chunked() if "chunked" in (self.headers.get("Transfer-Encoding") or "") + (self.headers.get("Content-Encoding") or "") else self.rfile.read(n); code, b = 200, b""
                if me.down: code = 503
                elif not self.headers.get("Authorization", "").startswith("AWS4-HMAC-SHA256"): code = 403
                elif self.command == "PUT": me.has[k] = raw
                elif self.command == "DELETE": me.has.pop(k, None); code = 204
                elif k in me.has: b = me.has[k]
                else: code, b = 404, b"<Error><Code>NoSuchKey</Code></Error>"
                self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.command == "HEAD" or self.wfile.write(b)
            def chunked(self):
                out = b""
                while n := int(self.rfile.readline().split(b";")[0], 16): out += self.rfile.read(n); self.rfile.readline()
                while self.rfile.readline().strip(): pass
                return out
            do_GET = do_PUT = do_DELETE = do_HEAD = do
        self.s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=self.s.serve_forever, daemon=True).start(); self.url = f"http://127.0.0.1:{self.s.server_port}"
    def end(self): self.s.shutdown(); self.s.server_close()

if __name__ == "__main__": unittest.main()
