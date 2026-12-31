"""`musagetes setup`: the database of this computer. Postgres 17 as a service of this user, on a unix socket in the state folder and nowhere else.
It can be run again at any time, also after an update of the program: it only adds what is missing. A Postgres that the configuration names already is left where it is and gets the tables."""
import json, os, plistlib, subprocess, sys, time
from pathlib import Path
import psycopg, psycopg.sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
import config as C
from config import CONFIG, REPO, ROOT, config, database

DIR = ROOT / "pg"; MINE = make_conninfo(host=str(DIR), dbname="musagetes", user="musagetes_app")
CONF = """
listen_addresses = ''                  # no network: whoever may enter this folder may come in
unix_socket_directories = '%s'
log_checkpoints = off
"""
def run(*cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(f"{Path(cmd[0]).name}: {(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout
def owner(d):
    """The same database as the system user who owns the cluster: the program's own login may neither make tables nor see everybody's rows.
    Over the network MUSAGETES_ADMIN and MUSAGETES_ADMIN_PASSWORD say who that is. They say who, never where: a trial that finds them set still opens its own database."""
    c = conninfo_to_dict(d); c.pop("user", None)
    if who := os.environ.get("MUSAGETES_ADMIN"): c.pop("password", None); c |= {"user": who, "password": os.environ.get("MUSAGETES_ADMIN_PASSWORD") or None}
    return make_conninfo(**c)
def connect(d, wait=0):
    end = time.time() + wait
    while True:
        try: return psycopg.connect(d, autocommit=True, connect_timeout=5)
        except psycopg.OperationalError:
            if time.time() > end: raise
            time.sleep(.2)

# ---------- the service ----------
# After a power cut the lock of the last run is still there. If another process has that number by now, Postgres would never start again: a lock from before this start of the machine goes.
START = """b=$(sysctl -n kern.boottime | sed 's/^{ sec = \\([0-9]*\\).*/\\1/'); f="$1/postmaster.pid"; [ -e "$f" ] && [ "$(stat -f %m "$f")" -lt "$b" ] && rm -f "$f" "$1/.s.PGSQL.5432.lock"; exec "$0" -D "$1\""""
def answers():
    try: connect(f"host={DIR} dbname=postgres").close(); return True
    except psycopg.OperationalError: return False
def service():
    if sys.platform != "darwin": raise RuntimeError("on this system start a Postgres 17 yourself and name it as `database` in the configuration file; then run this again")
    if len(os.fsencode(DIR)) > 85: raise RuntimeError(f"{DIR} is too long a path for a socket")
    if " 17." not in run("postgres", "--version"): raise RuntimeError("Postgres 17 is needed: brew install postgresql@17")
    if not (DIR / "PG_VERSION").exists():
        new = DIR.with_name(f"pg.{os.getpid()}"); run("initdb", "-D", new, "--auth-local=trust", "--auth-host=reject", "-E", "UTF8", "--locale=C")
        with open(new / "postgresql.conf", "a") as f: f.write(CONF % DIR)
        os.rename(new, DIR)
    opt = next((p for p in (Path("/opt/homebrew/opt/postgresql@17/bin"), Path("/usr/local/opt/postgresql@17/bin")) if p.is_dir()), Path(run("pg_config", "--bindir").strip()))        # this path outlives an update
    LABEL = C.service() + ".postgres"; p = Path.home() / f"Library/LaunchAgents/{LABEL}.plist"; gui = f"gui/{os.getuid()}"
    if subprocess.run(["launchctl", "print", f"{gui}/{LABEL}"], capture_output=True).returncode and answers(): raise RuntimeError(f"a Postgres runs in {DIR} already, and not as {LABEL}: name its service, without .postgres, as `service` in {CONFIG}")
    b = plistlib.dumps({"Label": LABEL, "ProgramArguments": ["/bin/sh", "-c", START, str(opt / "postgres"), str(DIR)], "EnvironmentVariables": {"LC_ALL": "C"}, "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 5, "StandardErrorPath": str(ROOT / "postgres.log")})
    if not p.exists() or p.read_bytes() != b: p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b); subprocess.run(["launchctl", "bootout", f"{gui}/{LABEL}"], capture_output=True)
    for _ in range(40):                                                         # one that was just ended needs a moment to go
        if subprocess.run(["launchctl", "print", f"{gui}/{LABEL}"], capture_output=True).returncode == 0 or subprocess.run(["launchctl", "bootstrap", gui, str(p)], capture_output=True).returncode == 0: break
        time.sleep(.5)
    connect(f"host={DIR} dbname=postgres", 30).close()

# ---------- the tables ----------
FOLDERS = [REPO / "database/migrations", REPO / "hosted/steps"]          # the second is not in every copy. Its steps stand among the others: the name alone decides, also between two of one number
def steps(): return sorted((f for d in FOLDERS for f in d.glob("[0-9]*.sql")), key=lambda f: f.stem)
def version(c):
    """The last step that was done, or None without any tables. It stands as a comment on the schema."""
    r = c.execute("select coalesce(obj_description(oid, 'pg_namespace'), '') from pg_namespace where nspname = 'musagetes'").fetchone(); return r and r[0]
def load(d):
    """schema.sql into an empty database, then each step that is not done yet, in the order of their names: `database/migrations/001-what.sql`. A step only adds, so the program before it still runs. All of a step is done, or nothing."""
    try: c = connect(d)
    except psycopg.OperationalError:
        with connect(make_conninfo(d, dbname="postgres")) as p: p.execute(psycopg.sql.SQL("create database {}").format(psycopg.sql.Identifier(conninfo_to_dict(d)["dbname"])))
        c = connect(d)
    with c:
        if version(c) is None: c.execute((REPO / "database/schema.sql").read_text())
        for f in steps():
            if f.stem > version(c): c.execute(f"begin; set local search_path = musagetes, pg_temp;\n{f.read_text()}\n; comment on schema musagetes is '{f.stem}'; commit")
def login(d):
    """The program's own login, with the password that the database is named with. Only where there is none yet: logins belong to the whole server, and a trial would shut out the program in use."""
    c = conninfo_to_dict(d)
    if not (os.environ.get("MUSAGETES_ADMIN") and c.get("user", "").split(".")[0] == "musagetes_app" and c.get("password")): return      # Supabase's pooler wants the name of the project behind the user's
    with connect(make_conninfo(owner(d), dbname="postgres")) as p:
        if not p.execute("select 1 from pg_roles where rolname = 'musagetes_app'").fetchone(): p.execute(psycopg.sql.SQL("create role musagetes_app login password {}").format(p.pgconn.encrypt_password(c["password"].encode(), b"musagetes_app", b"scram-sha-256").decode()))      # the server and its log see no password
def reader(d):
    """Where the service may not know the administrator, its nightly dump is made by a login that only reads. Its password comes as MUSAGETES_BACKUP_PASSWORD, also a new one."""
    if not (pw := os.environ.get("MUSAGETES_BACKUP_PASSWORD")): return
    with connect(d) as c:
        there = c.execute("select 1 from pg_roles where rolname = 'musagetes_backup'").fetchone(); pw = c.pgconn.encrypt_password(pw.encode(), b"musagetes_backup", b"scram-sha-256").decode()
        c.execute(psycopg.sql.SQL("alter role musagetes_backup password {}" if there else "create role musagetes_backup login bypassrls password {}").format(pw))
        c.execute("grant usage on schema musagetes to musagetes_backup; grant select on all tables in schema musagetes to musagetes_backup; grant select on all sequences in schema musagetes to musagetes_backup")      # again after every step: it may have brought a table
def behind(d):
    with connect(d, 20) as c: v = version(c); return v is None or any(f.stem > v for f in steps())

def setup():
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700); c = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    try:
        d = database() or MINE
        if d == MINE: service()
        login(d); load(owner(d)); reader(owner(d))
        if os.environ.get("MUSAGETES_ADMIN"): connect(d).close()                   # a login from before may have another password
    except (RuntimeError, OSError, psycopg.Error) as e: sys.exit(f"musagetes setup: {e}")
    if not os.environ.get("MUSAGETES_DATABASE") and not c.get("database"):
        CONFIG.parent.mkdir(parents=True, exist_ok=True, mode=0o700); t = CONFIG.with_name(CONFIG.name + ".tmp"); t.touch(0o600); t.write_text(json.dumps({**c, "database": MINE}, ensure_ascii=False, indent=2) + "\n"); os.replace(t, CONFIG)
    print("the database is ready:", make_conninfo(**{k: v for k, v in conninfo_to_dict(d).items() if k != "password"}))
    if not (c.get("backup") or {}).get("to"): print(f"no backup yet: name a folder on another disk or machine as `backup.to` in {CONFIG}")
