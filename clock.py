"""What has to happen by itself. The database says what is due; nothing here remembers anything."""
import os, subprocess, sys, time
from psycopg.conninfo import conninfo_to_dict, make_conninfo
import capabilities, files, postgres, store, web
from config import ROOT, config, now

def safely(what, *a):
    try: what(*a)
    except Exception as e: print(now(), "clock:", getattr(what, "__name__", "?"), type(e).__name__, str(e)[:200], file=sys.stderr, flush=True); return False
    return True
def one(d):
    capabilities.went(f"timer {d['what']}")
    if d["what"] == "leave": store.touch(d["person"])                           # the first statement of any transaction lets the letter go
    elif d["what"] == "work": store.wake(d["person"], d["id"])
    else: store.begin(store.Who(d["person"]), d["id"], None, "page closed")
def second():
    for d in store.due(): safely(one, d)
def seconds():
    while True: time.sleep(1 if safely(second) else 5)
def minute(): capabilities.went("timer minute"); store.ticked(); web.tell()
def minutes():
    while True: safely(minute); time.sleep(60)
def nights():
    """Once an hour what is spent goes; after four in the morning the backup is made, and tried again until it works."""
    while True:
        time.sleep(60)
        safely(tidy); safely(backup)
        time.sleep(3540)
def settings():
    try: return config()
    except RuntimeError: return {}
def tidy(): capabilities.went("timer tidy"); store.purge(settings().get("keep_sound")); store.sweep_files()
def backup(again=False):
    """The database first, then the files, so that every row finds its file. Seven dumps, one for each day of the week."""
    b = settings().get("backup") or {}; t = time.localtime()
    if not b.get("to") or not again and (t.tm_hour < 4 or store.last_backup().timestamp() >= time.mktime((*t[:3], 4, 0, 0, 0, 0, -1))): return
    capabilities.went("timer backup"); f = ROOT / f"musagetes-{t.tm_wday}.dump"; (ROOT / "files").mkdir(exist_ok=True)          # the first report makes it, and there may be none yet
    d = conninfo_to_dict(b.get("database") or postgres.owner(store.dsn())); key = d.pop("password", None) or b.get("password_command") and subprocess.run(["bash", "-c", b["password_command"]], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL).stdout.strip()      # not as musagetes_app: that one sees no person's rows without their name
    far = b["to"] == "bucket"                                                   # the reports lie there already, and it keeps what is written over. A rented database holds more than ours
    try:
        r = subprocess.run(["pg_dump", "-Fc", *(["-n", "musagetes"] if far else []), "-f", str(f), "-d", make_conninfo(**d)], capture_output=True, text=True, umask=0o077, env={**os.environ, **({"PGPASSWORD": key} if key else {})})      # the list of processes shows no password
        for cmd in ([str(f)], [str(ROOT / "files")]) if not r.returncode and not far else ():
            r = subprocess.run(["rsync", "-a", *cmd, b["to"].rstrip("/") + "/"], capture_output=True, text=True)
            if r.returncode: break
        if r.returncode: raise RuntimeError(r.stderr.strip()[-200:])
        if far:
            with open(f, "rb") as d: files.put("backup/" + f.name, d)
    finally: f.unlink(missing_ok=True)
    store.backed_up()
