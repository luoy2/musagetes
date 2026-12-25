"""The program as it runs in a container: every setting from the environment, a Postgres that is reached over the network with passwords. Needs Postgres 17. Run with .venv/bin/python -m unittest test_box"""
import base64, contextlib, http.server, json, os, secrets, shutil, socket, subprocess, tempfile, threading, time, unittest, urllib.request
from pathlib import Path
import psycopg
HERE = Path(__file__).resolve().parent; BIN = next((p for p in ("/opt/homebrew/opt/postgresql@17/bin/", "/usr/lib/postgresql/17/bin/") if Path(p).is_dir()), "")
quiet = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
def free():
    with contextlib.closing(socket.socket()) as s: s.bind(("127.0.0.1", 0)); return s.getsockname()[1]

class Box(unittest.TestCase):
    maxDiff = None
    @classmethod
    def setUpClass(c):
        c.home = Path(tempfile.mkdtemp(prefix="mgb.", dir="/tmp")).resolve(); c.addClassCleanup(shutil.rmtree, c.home, ignore_errors=True); c.key, c.pw, c.at = secrets.token_hex(16), secrets.token_hex(16), free(); (c.home / "pw").write_text(c.key)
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
    def go(c, *a, **more): return subprocess.run([HERE / "musagetes", *a], env={**c.env, **more}, capture_output=True, text=True, timeout=60)
    def test_setup_makes_the_login_and_nobody_sees_its_password(self):
        r = self.go("setup"); self.assertEqual((r.returncode, r.stderr), (0, "")); said = self.said + r.stdout; log = (self.home / "log").read_text(); self.assertIn("create role musagetes_app", log)
        for p in (self.pw, self.key): self.assertNotIn(p, said)
        self.assertNotIn(self.pw, log)
        with psycopg.connect(self.named("box", self.pw)) as c: self.assertEqual(c.execute("select rolsuper or rolcreaterole or rolbypassrls from pg_roles where rolname = current_user").fetchone(), (False,))
    def test_a_trial_on_the_same_server_leaves_login_and_database_alone(self):
        """The login belongs to the whole server. The administrator that is left in the environment must not lead a trial to the database in use."""
        r = self.go("setup", MUSAGETES_DATABASE=self.named("trial", "another")); self.assertEqual(r.returncode, 1); self.assertIn("password authentication failed", r.stderr); psycopg.connect(self.named("box", self.pw)).close()
        with self.sql("box") as c: c.execute("comment on schema musagetes is '000'")
        r = self.go("setup", MUSAGETES_DATABASE=self.named("trial", self.pw)); self.assertEqual(r.returncode, 0, r.stderr)
        with self.sql("box") as c: self.assertEqual(c.execute("select obj_description('musagetes'::regnamespace)").fetchone(), ("000",)); c.execute("comment on schema musagetes is '%s'" % max(f.stem for f in (HERE / "backend/migrations").glob("[0-9]*.sql")))
    def test_it_serves_ends_on_a_signal_and_goes_on(self):
        tokens = []
        for _ in range(2):
            with open(self.home / "serve.log", "a") as f: p = subprocess.Popen([HERE / "musagetes", "serve"], env=self.env, stdout=f, stderr=subprocess.STDOUT)
            self.addCleanup(p.kill); end = time.time() + 20; ok = None
            while not ok and time.time() < end:
                with contextlib.suppress(OSError): ok = urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=5).read()
                time.sleep(.05)
            self.assertEqual(ok, b'{"ok": true}', (self.home / "serve.log").read_text()[-500:]); tokens.append((self.home / "state/computer.json").read_text()); p.terminate(); self.assertEqual(p.wait(8), 0)
        self.assertEqual(*tokens)
        r = self.go("serve", MUSAGETES_ADDRESS="192.0.2.1"); self.assertEqual(r.returncode, 1); self.assertIn("assign requested address", r.stderr)            # an address of nobody: so the setting counts
    def test_the_backup_is_made_as_the_administrator(self):
        with self.sql("box") as c: c.execute("insert into musagetes.person (issuer, subject, name) values ('x', 'y', 'somebody')")
        r = subprocess.run([HERE / ".venv/bin/python", "-c", "import clock; clock.backup(True)"], cwd=HERE, env=self.env, capture_output=True, text=True); self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertIn("somebody", subprocess.run([BIN + "pg_restore", "-a", "-t", "person", "-f", "-", next((self.home / "backup").glob("*.dump"))], capture_output=True, text=True, check=True).stdout)
    def test_nothing_of_a_container_has_to_last(self):
        """All settings and keys from the environment, files and the dump in a bucket: a second container with an empty disk goes on where the first one was."""
        b = Bucket(); self.addCleanup(b.end); key = base64.b64encode(os.urandom(32)).decode(); reader = secrets.token_hex(8)
        cfg = {"address": "http://localhost:1", "front": "http://localhost:2", "sign_in": {"with": "code"}, "keys": {"seal_command": "printenv SEAL", "push_command": "printenv PUSH"}, "files": {"bucket": "b", "prefix": "p/", "region": "us-east-1", "endpoint": b.url},
               "backup": {"to": "bucket", "database": self.named("far", "").replace("musagetes_app password=", "musagetes_backup"), "password_command": "printenv READER"}}
        env = {**self.env, "MUSAGETES_DATABASE": self.named("far", self.pw), "MUSAGETES_SETTINGS": json.dumps(cfg), "SEAL": key, "PUSH": base64.b64encode(os.urandom(32)).decode(), "READER": reader, "AWS_ACCESS_KEY_ID": "a", "AWS_SECRET_ACCESS_KEY": "s"}
        for k in (reader, reader + "2"): r = self.go("setup", **{**env, "MUSAGETES_BACKUP_PASSWORD": k}); self.assertEqual(r.returncode, 0, r.stderr); self.assertNotIn(k, r.stdout + r.stderr)
        env["READER"] += "2"; [env.pop(k) for k in ("MUSAGETES_ADMIN", "MUSAGETES_ADMIN_PASSWORD", "MUSAGETES_CONFIG")]; page = "<h1>一页</h1>"
        def there(code, n): (self.home / f"box{n}").mkdir(exist_ok=True); r = subprocess.run([HERE / ".venv/bin/python", "-c", "import accounts, clock, store, web; who = store.Who(store.joined('invited', 'x', 'x', True));" + code], cwd=HERE, env={**env, "MUSAGETES_STATE": str(self.home / f"box{n}")}, capture_output=True, text=True); self.assertEqual((r.returncode, r.stderr[-900:]), (0, "")); return r.stdout.split()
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
