"""What has to happen by itself. The database says what is due; nothing here remembers anything."""
import contextlib, fcntl, os, subprocess, sys, tempfile, time
from psycopg.conninfo import conninfo_to_dict, make_conninfo
import capabilities, files, layer, postgres, ring, store, web
from config import ROOT, Why, config, fault, now

class BackupError(RuntimeError):
    """why: in our own words, for the log (see fault). said: what the program that failed wrote, for whoever calls this by hand."""
    def __init__(self, why, said=""): super().__init__(f"{why} {said}".strip()); self.why = Why(why)
def safely(what, *a):
    try: what(*a)
    except Exception as e: print(now(), "clock:", getattr(what, "__name__", "?"), fault(e), file=sys.stderr, flush=True); return False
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
def minute(): capabilities.went("timer minute"); store.ticked(); safely(store.wipe); safely(store.drop_reports); safely(store.clear_numbers); safely(store.clear_listeners); safely(store.clear_auth); web.tell(); web.spread(); safely(layer.minute); safely(ring.minute)
def minutes():
    while True: safely(minute); time.sleep(60)
def nights():
    """Once an hour what is spent goes; after four in the morning the backup is made, and what the layer does by night, each tried again until it works."""
    while True:
        time.sleep(60)
        safely(tidy); safely(backup)
        safely(layer.night, tonight)
        time.sleep(3540)
def settings():
    try: return config()
    except RuntimeError: return {}
def tidy(): capabilities.went("timer tidy"); store.purge(settings().get("keep_sound")); store.sweep_files(); said()
def said():
    if store.limit("speech_minutes_a_day_for_all") is not None: print(now(), "speech today, minutes: {}, of them paid: {}, accounts: {}, new in the last hour: {}, stored, MB: {}".format(*store.spoken(), *store.how_many()) + f", answers nobody fetched for an hour: {store.lying()}" + layer.said(), flush=True)          # what is used, for whoever runs it; nothing about anybody
@contextlib.contextmanager
def alone(what):
    """From the copying to the clearing up nobody else touches the backup, whether by night or by hand. Every process it starts gets the lock too, and holds it when this one is killed."""
    with open(ROOT / "backup.lock", "a+") as f:
        try: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError: f.seek(0); raise BackupError(f"the backup is busy: {f.read().strip() or 'somebody'}")
        f.truncate(0); f.write(f"{what}, process {os.getpid()}, since {now()}"); f.flush(); yield (f.fileno(),)
def tonight(at):
    """Whether it is after four in the morning and that has not been done since. at: when it was done last."""
    t = time.localtime(); return t.tm_hour >= 4 and not (at and at.timestamp() >= time.mktime((*t[:3], 4, 0, 0, 0, 0, -1)))
def backup(again=False):
    """The database first, then the files, so that every row finds its file. Seven dumps, one for each day of the week. again: now, and it comes back only when there is a copy."""
    b = settings().get("backup") or {}
    if again and not b.get("to"): raise BackupError("the configuration names no place for a backup")
    if not again and not (b.get("to") and tonight(store.last("backup"))): return
    capabilities.went("timer backup")
    with contextlib.nullcontext(()) if b["to"] == "bucket" else alone("backup") as lock: copy(b, time.localtime(), lock)
def copy(b, t, lock):
    f = ROOT / f"musagetes-{t.tm_wday}.dump"; (ROOT / "files").mkdir(exist_ok=True)          # the first report makes it, and there may be none yet
    d = conninfo_to_dict(b.get("database") or postgres.owner(store.dsn())); key = d.pop("password", None) or b.get("password_command") and subprocess.run(["bash", "-c", b["password_command"]], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL).stdout.strip()      # not as musagetes_app: that one sees no person's rows without their name
    far = b["to"] == "bucket"                                                   # the reports lie there already, and it keeps what is written over. A rented database holds more than ours
    try:
        began = time.time(); r = subprocess.run(["pg_dump", "-Fc", *(["-n", "musagetes"] if far else []), "-f", str(f), "-d", make_conninfo(**d)], capture_output=True, text=True, pass_fds=lock, umask=0o077, env={**os.environ, **({"PGPASSWORD": key} if key else {})})      # the list of processes shows no password
        if not r.returncode: os.utime(f, (began, began))                         # what it holds is as old as that
        for cmd in ([str(f)], [str(ROOT / "files")]) if not r.returncode and not far else ():
            r = subprocess.run(["rsync", "-a", *cmd, b["to"].rstrip("/") + "/"], capture_output=True, text=True, pass_fds=lock)
            if r.returncode: break
        if r.returncode: raise BackupError(f"{r.args[0]}: {r.returncode}", r.stderr.strip()[-200:])
        if far:
            with open(f, "rb") as d: files.put("backup/" + f.name, d)
    finally: f.unlink(missing_ok=True)
    store.backed_up()
    if not far: clear(b, lock)
def forget(anyway=False):
    with alone("forget") as lock: clear(settings()["backup"], lock, anyway)
def clear(b, lock, anyway=False):
    """What the service has deleted goes from the backup as well, thirteen days later, and so do dumps of that age, but never the newest. Only what its table names, and only what is not at the source: a database that is empty or
    an old one names nothing, and an empty folder says nothing. Every dump that stays still finds its files. Much at once is left alone until a person has looked: then the file `backup.stopped` lies there, and forget(True) does it."""
    to = b["to"].rstrip("/"); stopped = ROOT / "backup.stopped"; until = time.time() - 13 * 86400
    def rsync(*a, **kw):
        r = subprocess.run(["rsync", *a], capture_output=True, text=True, pass_fds=lock, **kw)
        if r.returncode: raise BackupError(f"rsync: {r.returncode}", r.stderr.strip()[-200:])
        return r.stdout
    def there(where, *a): return {n: time.mktime(time.strptime(f"{day} {at}"[:19], "%Y/%m/%d %H:%M:%S")) for l in rsync("--list-only", *a, where + "/").splitlines() if l[0] == "-" for _, _, day, at, n in [l.split(None, 4)]}
    def dumps(): return {n: at for n, at in there(to).items() if n.startswith("musagetes-") and n.endswith(".dump")}
    def away(names, where):                                                     # against an empty folder, so that no file can be copied by it
        if names:
            with tempfile.TemporaryDirectory() as empty:
                for n in names: os.makedirs(os.path.join(empty, os.path.dirname(n)), exist_ok=True)          # else rsync takes the folder for one that vanished
                rsync("--delete-missing-args", "--files-from=-", empty + "/", where + "/", input="\n".join(sorted(names)) + "\n")
    d = dumps(); away({n for n, at in d.items() if at < until and at != max(d.values())}, to)          # each is written over after a week; these are from before a long stop
    until = min([until] + [at - 7200 for at in dumps().values()])               # an hour comes twice in autumn
    had = there(to + "/files", "-r"); here = {str(p.relative_to(ROOT / "files")) for p in (ROOT / "files").rglob("*") if p.is_file()}
    known = {k: at for k, at in store.dropped().items() if k in had and had[k] + 60 < at}          # written after that: it was used again, and an old database has come back since
    gone = {k for k, at in known.items() if at < until} - here
    if len(gone) > 50 and len(gone) * 2 > len(had) and not anyway: stopped.write_text(f"{len(gone)} {len(had)}\n"); return
    away(gone, to + "/files"); stopped.unlink(missing_ok=True); strays = len(had.keys() - here - known.keys())
    if gone or strays: print(now(), f"backup: {len(gone)} files deleted" + (f", {strays} that nobody knows are left alone" if strays else ""), flush=True)
