#!/usr/bin/env python3
"""One whole copy of the Musagetes folder every hour, on this computer, and a look at whether the monitor still runs.

  backup.py [--host FILE]

The service writes while this copies. So the folder is listed before and after, and a copy counts only when nothing
changed in between and for a second before; otherwise it is made again. On APFS a file is cloned, not read: a copy takes a
moment, and what did not change takes no room. The service's log is left out. A copy made here does not survive the disk.

Once the data is in Postgres a copy is a dump, the stored files and the keys, in the folder `hourly` beside the copies of before.
"""
import argparse
import ctypes
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import monitor

NAME = re.compile(r"\d{8}T\d{6}Z")
LEFT_OUT = re.compile(r".*\.(log|tmp|voice|lock)")  # the log, half-written files, and locks of running processes
NEW_PROGRAM = re.compile(r"(pg|files)(\..*)?|musagetes-\d\.dump")  # at the top of the folder: the database and what goes with it, never copied as files of the old program
TRIES = 60


def listing(root):
    """{path: what changes when the file does}, folders too."""
    out = {}
    for folder, folders, files in os.walk(root):
        if Path(folder) == Path(root):
            folders[:], files = ([n for n in names if not NEW_PROGRAM.fullmatch(n)] for names in (folders, files))
        for name in [*folders, *files]:
            path = Path(folder, name)
            if LEFT_OUT.fullmatch(name):
                continue
            try:
                s = path.lstat()
            except FileNotFoundError:  # gone while we looked; the second listing will differ
                continue
            is_dir = name in folders and not path.is_symlink()
            out[str(path.relative_to(root))] = (is_dir, s.st_ino, 0 if is_dir else s.st_size, 0 if is_dir else s.st_mtime_ns)
    return out


def clone(source, target):
    if sys.platform == "darwin":
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.clonefile(os.fsencode(source), os.fsencode(target), 1) == 0:  # 1: a link stays a link
            return
        if ctypes.get_errno() == 2:
            raise FileNotFoundError(source)
    shutil.copy2(source, target, follow_symlinks=False)


def copy(data, folder, tries=TRIES, sleep=time.sleep, put=clone):
    """The finished copy, under the time it was made. Raises when the folder did not stand still often enough."""
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    part = folder / "unfinished"
    for _ in range(tries):
        shutil.rmtree(part, ignore_errors=True)
        before = listing(data)
        if not before:
            raise RuntimeError(f"nothing in {data}")
        if time.time_ns() - max(v[3] for v in before.values()) >= 1e9:
            part.mkdir(mode=0o700)
            try:
                for name, (is_dir, *_) in before.items():
                    (part / name).mkdir(mode=0o700) if is_dir else put(data / name, part / name)
            except FileNotFoundError:
                pass
            if listing(data) == before and {k: (v[0], v[2]) for k, v in listing(part).items()} == {k: (v[0], v[2]) for k, v in before.items()}:
                done = folder / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                part.rename(done)
                return done
        sleep(1)
    shutil.rmtree(part, ignore_errors=True)
    raise RuntimeError(f"the folder never stood still in {tries} tries")


def shell(*cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(f"{cmd[0]}: {(r.stderr or r.stdout).strip()[-200:]}")
    return r.stdout


def stored(source, target, put):
    """What is in `source` and not yet the same in `target`. Files that went meanwhile stay: a row of the dump may name them."""
    for folder, folders, files in os.walk(source):
        here = target / Path(folder).relative_to(source)
        here.mkdir(mode=0o700, exist_ok=True)
        for name in files:
            if LEFT_OUT.fullmatch(name):
                continue
            try:
                s, old = Path(folder, name).stat(), here / name
                if old.exists():
                    if (old.stat().st_size, old.stat().st_mtime_ns) == (s.st_size, s.st_mtime_ns):
                        continue
                    old.unlink()
                put(Path(folder, name), old)
            except FileNotFoundError:
                pass


def dump(data, folder, database=None, put=clone, call=shell):
    """The database, its files and the keys. The files are taken before the dump and again after it, so every row finds its file."""
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    part = folder / "unfinished"
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir(mode=0o700)
    try:
        (data / "files").is_dir() and stored(data / "files", part / "files", put)
        call("pg_dump", "-Fc", "-f", part / "musagetes.dump", "-d", database or f"host={data}/pg dbname=musagetes")
        if "TABLE DATA musagetes person" not in call("pg_restore", "--list", part / "musagetes.dump"):
            raise RuntimeError("the dump lacks the tables of Musagetes")
        (data / "files").is_dir() and stored(data / "files", part / "files", put)
        for path in data.iterdir():                      # seal.key above all: without it no phone can be told anything
            if path.is_file() and not LEFT_OUT.fullmatch(path.name) and not NEW_PROGRAM.fullmatch(path.name):
                put(path, part / path.name)
        done = folder / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        part.rename(done)
        return done
    finally:
        shutil.rmtree(part, ignore_errors=True)


def copies(folder):
    return sorted(p for p in folder.glob("*Z") if NAME.fullmatch(p.name))


def thin(folder, keep):
    old = copies(folder)[:-keep]
    for path in old:
        shutil.rmtree(path)
    return len(old)


def unreadable(root):
    bad = []
    for path in root.rglob("*.json"):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            bad.append(str(path.relative_to(root)))
    return bad


def watch(folder, limits, now, sleep=time.sleep):
    """Whether the monitor still writes its lines. After a restart of the computer both start together, so it gets a moment."""
    def silent():
        logs = sorted(folder.glob("runs-*.jsonl"))
        return now().timestamp() - logs[-1].stat().st_mtime if logs else None
    quiet = silent()
    if quiet is None or quiet > limits["monitor_quiet_min"] * 60:
        sleep(60)
        quiet = silent()
    if quiet is None:
        return {"monitor": "监控没有任何运行记录"}
    return {"monitor": f"监控已经{monitor.minutes(quiet)}没有运行"} if quiet > limits["monitor_quiet_min"] * 60 else {}


def run(host, limits, folder, send=monitor.deliver, get=monitor.fetch, sleep=time.sleep, now=lambda: datetime.now().astimezone(), put=clone, call=shell):
    data, target = Path(host["data"]).expanduser(), Path(host["backup"]).expanduser()
    row, state = {"at": now().isoformat(timespec="seconds")}, monitor.load(folder / "backup.json", {})
    kind = monitor.service(host, limits, get)[1] or monitor.load(folder / "state.json", {}).get("kind")
    try:
        if kind == "database":                           # the folder is no longer the truth. The copies of before it stay as they are
            target = target / "hourly"
            made = dump(data, target, host.get("database"), put, call)
            row.update(database=True, copy=made.name, files=sum(p.is_file() for p in made.rglob("*")), bytes=(made / "musagetes.dump").stat().st_size)
        else:
            made = copy(data, target, sleep=sleep, put=put)
            row.update(copy=made.name, files=sum(p.is_file() for p in made.rglob("*")), unreadable=unreadable(made))
        row["thinned"] = thin(target, limits["copies"])
    except Exception as exc:  # the monitor sees that the copies grow old, and says so
        row["error"] = f"{type(exc).__name__}: {exc}"[:200]
    at = now()
    events = monitor.step(state.setdefault("findings", {}), watch(folder, limits, now, sleep), at, 1, limits["remind_hours"])
    row["send_errors"] = monitor.tell(state, folder / "backup.json", monitor.compose(events), host, send)
    with open(folder / f"backups-{at:%Y%m}.jsonl", "a", encoding="utf-8") as log:
        log.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", type=Path, default=monitor.HOST)
    args = parser.parse_args(argv)
    os.umask(0o077)
    host, limits = monitor.load(args.host), monitor.load(monitor.HERE / "config.json")
    folder = Path(host["state"]).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ".backup.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("the copy before is still being made")
            return 0
        row = run(host, limits, folder)
    print(json.dumps(row, ensure_ascii=False))
    return 1 if "error" in row else 0


if __name__ == "__main__":
    sys.exit(main())
