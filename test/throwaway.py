"""The folder of a test, and what clears up behind a test that was killed. macOS has room for 32 databases on the whole computer, the one in use among them, so one that nobody stops is missed.
A folder holds the file `begun`: which process made it, and when that one began. Run by itself, as check.sh does once it is its turn, this stops the database and deletes the folder where that process is gone.
What has no such file, or one that cannot be read, is left alone, and so is all that is not certain: a folder that stays costs little."""
import contextlib, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
PG_CTL = next((p for p in ("/opt/homebrew/opt/postgresql@17/bin/pg_ctl", "/usr/lib/postgresql/17/bin/pg_ctl") if Path(p).exists()), "pg_ctl")
KINDS = ("mgt.", "mgb.", "mgw.")
class Unclear(Exception): """What runs there cannot be told, or is something else."""
def ask(*cmd):
    try: return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=30, env={**os.environ, "LC_ALL": "C", "TZ": "UTC"})
    except (OSError, subprocess.SubprocessError) as e: raise Unclear(cmd[0]) from e
def ps(what, pid):
    r = ask("ps", "-ww", "-o", f"{what}=", "-p", pid)
    if r.returncode or not r.stdout.strip(): raise Unclear("ps")
    return r.stdout.strip()
def since(pid): return begun(ps("lstart", pid))
def begun(s):
    try: time.strptime(s, "%a %b %d %H:%M:%S %Y"); return s
    except (TypeError, ValueError) as e: raise Unclear("no time") from e
def number(n):
    if type(n) is not int or n < 1: raise Unclear("no process")
    return n
def gone(pid):
    try: os.kill(pid, 0); return False
    except ProcessLookupError: return True
    except (OSError, OverflowError) as e: raise Unclear("not ours") from e
def folder(prefix):
    d = Path(tempfile.mkdtemp(prefix=prefix, dir="/tmp")).resolve(); (d / "begun").write_text(json.dumps({"pid": os.getpid(), "since": since(os.getpid())})); return d
def left(d):
    """The mark of a folder whose maker is gone, or None. A number that another process has by now is told by when it began."""
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError, Unclear):
        if d.is_symlink() or not d.is_dir() or d.stat().st_uid != os.getuid() or (d / "begun").is_symlink(): return None
        m = json.loads((d / "begun").read_text()); pid, at = number(m["pid"]), begun(m["since"]); return m if gone(pid) or since(pid) != at else None
def running(pg):
    """The process of the database in this folder, or None where there is none. That it is this one stands in its file and in its own command."""
    f = pg / "postmaster.pid"
    if pg.resolve() != pg or f.is_symlink(): raise Unclear("it lies elsewhere")
    try: ls = f.read_text().split("\n"); pid = number(int(ls[0])); at = Path(ls[1])
    except FileNotFoundError: return None
    except (OSError, ValueError, IndexError) as e: raise Unclear("half a file") from e
    if not at.is_absolute() or at.resolve() != pg: raise Unclear("another database")
    if gone(pid): return None
    a = ps("args", pid).split(" ")
    if Path(ps("comm", pid)).name != "postgres" or "-D" not in a[:-1] or Path(a[a.index("-D") + 1]).resolve() != pg: raise Unclear("another process")
    return pid
def clear(d):
    """True: the folder is gone. The guard of the test may be at it too, so nothing here minds what is no longer there."""
    try:
        pg = d / "pg"
        if running(pg): ask(PG_CTL, "-D", pg, "-m", "immediate", "-w", "-t", "20", "stop")
        if running(pg): return False
        shutil.rmtree(d, ignore_errors=True); return not d.exists()
    except (Unclear, OSError): return False
def sweep(where="/tmp"):
    for d in sorted(Path(where).resolve().iterdir()):
        if not d.name.startswith(KINDS) or not (m := left(d)): continue
        if d.name.startswith("mgw."): print(f"left by a test that was killed: {d}. launchd runs its database, so it is left to you: launchctl bootout gui/{os.getuid()}/app.musagetes.test{m['pid']}.postgres")
        else: print("left by a test that was killed:", d.name, "is gone" if clear(d) else "could not be cleared up, and stays")
if __name__ == "__main__": sweep(*sys.argv[1:])
