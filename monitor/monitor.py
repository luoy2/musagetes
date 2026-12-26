#!/usr/bin/env python3
"""A read-only look at the running Musagetes, every five minutes. README.md in this folder says what it checks.

  monitor.py [--dry-run] [--host FILE]     --dry-run prints what it finds, sends nothing and keeps nothing

It cannot use Musagetes to report that Musagetes is broken, so it hands its messages to a command named in the host file.
It speaks when something was wrong in several rounds in a row, and once more when that is over. Otherwise it is silent, but for the reminder on Monday, if the host file has one.
"""
import argparse
import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cloud

HERE = Path(__file__).resolve().parent
HOST = Path.home() / ".config/musagetes/monitor.json"
NOBODY = "/agent/file/none/none?session=none"


def load(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:  # a letter or a draft may leave while we look
        return default


def stamp(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S%z").timestamp()


# ---------- the service ----------

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)


def fetch(url, timeout, token=None):
    """(status, body); status is None when nothing answered, and body then says why."""
    try:
        try:
            answer = OPENER.open(urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {}), timeout=timeout)
        except urllib.error.HTTPError as refused:
            answer = refused
        with answer:
            return answer.status, answer.read(4_000_000)
    except Exception as exc:  # whatever goes wrong here is the finding
        return None, f"{type(exc).__name__}: {getattr(exc, 'reason', exc)}"[:160]


def as_json(body):
    try:
        return json.loads(body)
    except (TypeError, ValueError):
        return None


def service(host, limits, get=fetch):
    """({key: reason}, kind). kind: "database" for the program that has /health, "files" for the one before it, None without an answer."""
    status, body = get(host["local"] + "/health", limits["timeout_s"])
    late, bad = cloud.late(status, body), {}
    if late is not None:
        kind = "database"
        bad |= {f"overdue:{what}": reason for what, reason in late.items()}
    elif status == 403:  # the older program refuses every stranger, which is an answer
        kind = "files"
    else:
        reason = f"连不上（{body}）" if status is None else f"/health 返回 HTTP {status}"
        return {"service": reason, "entry": None, "token": None, "overdue:": None}, None
    # The way the phone comes in. /api/home puts the whole first screen together, so one unreadable file shows here.
    path = "/manifest.webmanifest" if kind == "database" else "/api/home"
    status, body = get(host["public"] + path, limits["timeout_s"])
    if status != 200:
        bad["entry"] = f"手机入口连不上（{body}）" if status is None else f"手机入口 {path} 返回 HTTP {status}"
    elif not isinstance(as_json(body), dict):
        bad["entry"] = f"手机入口 {path} 返回的不是 JSON"
    return bad, kind


# ---------- the folder of the older program ----------
# One function for each kind of file: (key, reason) when something is wrong with it, otherwise None.

def letter(path, m, limits, now):
    if m.get("state") != "read" and now - stamp(m["at"]) > limits["unread_min"] * 60:
        told = "已通知会话" if m.get("told") else "还没能通知会话"
        return f"letter:{path.stem}", f"信 {path.stem}（给 {m['to'][:15]}）{minutes(now - stamp(m['at']))}没人读，{told}"


def held(path, d, limits, now):  # what was tapped leaves by itself after 8 to 40 seconds
    if now - d["at"] > limits["held_min"] * 60:
        return f"held:{path.parent.name}", f"机主点过的回答还没发出去（待办 {path.parent.name}，过点{minutes(now - d['at'])}）"


def recording(path, s, limits, now):
    status, sid = s.get("status"), path.parent.name
    if status == "recording":
        quiet = now - max(p.stat().st_mtime for p in [path.parent, *path.parent.iterdir()] if p.exists())
        if quiet > limits["recording_quiet_min"] * 60:  # the service itself closes one after 90 quiet seconds
            return f"recording:{sid}", f"录音 {sid}{minutes(quiet)}没有新声音，也没有收尾"
    elif status in ("queued", "analysing", "failed"):
        since = now - stamp(s.get("ended") or s["started"])
        if status == "failed" and since > limits["failed_min"] * 60:
            return f"recording:{sid}", f"录音 {sid} 没转成文字：{str(s.get('error'))[:120]}"
        if status != "failed" and since > limits["reading_min"] * 60:
            return f"recording:{sid}", f"录音 {sid} 转文字转了{minutes(since)}还没完"


KINDS = (("mail/*/*.json", letter), ("todos/*/due.json", held), ("sessions/*/state.json", recording))


def files(data, limits, now):
    for pattern, judge in KINDS:
        for path in data.glob(pattern):
            try:
                value = load(path)
                found = value and judge(path, value, limits, now)
            except Exception as exc:  # one odd file must not hide the others
                found = f"unreadable:{path.relative_to(data)}", f"监控读不懂 {path.relative_to(data)}（{type(exc).__name__}）"
            if found:
                yield found


def token(host, limits, get=fetch):
    """Whether the service still knows this computer: every session on it speaks with the one token in computer.json. There is no such
    session, so a known token gets 400 and a refused one 401, and nothing is written down about the question. The way has to be one of
    capabilities.toml: to any other the service says 404 before it looks at the token."""
    mine = load(Path(host["data"]).expanduser() / "computer.json", {}).get("token")
    if not mine:
        return {"token": "computer.json 不在或没有令牌，这台电脑的会话连不上服务"}
    status, _ = get(host["local"] + NOBODY, limits["timeout_s"], mine)
    return {"token": "服务不认这台电脑的令牌，机主的回答到不了任何会话"} if status == 401 else {} if status == 400 else {"token": None}


def minutes(seconds):
    m = int(seconds // 60)
    return f" {m} 分钟" if m < 120 else f" {m // 60} 小时"


def disk(data, limits, usage=shutil.disk_usage):
    free = usage(data).free / 2**30
    return ({"disk": f"磁盘只剩 {free:.1f} GiB"} if free < limits["disk_min_gib"] else {}), round(free, 1)


def segments():
    """(taken, how many there are) of the shared memory of this Mac. Every running Postgres takes one, and one that was cut off
    leaves it behind. When none is left, no Postgres can start, the one in use neither."""
    said = [subprocess.run(c, capture_output=True, text=True, timeout=10, check=True).stdout for c in (["/usr/bin/ipcs", "-m"], ["/usr/sbin/sysctl", "-n", "kern.sysv.shmmni"])]
    if "Shared Memory:" not in said[0]:
        raise ValueError("no list")
    return sum(line.startswith("m ") for line in said[0].splitlines()), int(said[1])


def memory(limits):
    taken, most = segments()
    return {"memory": f"共享内存 {most} 份用了 {taken} 份，占满后数据库重启会起不来"} if most - taken <= limits["segments_min_free"] else {}


def copies(host, limits, now):
    """backup.py makes them. The name of a copy is the time it was finished."""
    if not host.get("backup"):
        return {}
    names, folder = [], Path(host["backup"]).expanduser()
    for d in (folder, folder / "hourly"):                             # after the switch to the database they are in `hourly`
        try:
            names += os.listdir(d)
        except FileNotFoundError:
            pass
    times = []
    for n in names:
        try:
            times.append(datetime.strptime(n, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp())
        except ValueError:                                            # something else lies there too
            pass
    if not times:
        return {"copies": "一份备份也没有"}
    age = now - max(times)
    return {"copies": f"最近一份备份是{minutes(age)}前的"} if age > limits["copy_age_min"] * 60 else {}


def nightly(data):
    """clock.py leaves this file when the nightly backup would have lost much at once, and lost nothing."""
    try:
        gone, had = (data / "backup.stopped").read_text().split()
    except FileNotFoundError:
        return {}
    return {"nightly": f"夜间备份里 {had} 个文件有 {gone} 个该删，太多，一个都没删。看过没问题再放行，办法见 docs/self-hosting.md"}


# ---------- one round ----------

# Every look says for each of its keys: a reason, nothing, or None. None: it could not be read, so nothing is known about it; a key that ends in ":" or "-" stands for all that begin so.

def known(key, check, *a):
    """What cannot be read is unknown, whatever the cause, and hides nothing else."""
    try:
        return check(*a)
    except Exception:
        return {key: None}


def reach(host, limits, get=fetch):
    """({key: reason or None}, kind) of the service."""
    bad, kind = service(host, limits, get)
    return bad | (known("token", token, host, limits, get) if kind == "database" else {}), kind


def here(host, limits, kind, now, usage=shutil.disk_usage):
    """({key: reason or None}, free GiB) of this Mac."""
    data, free = Path(host["data"]).expanduser(), None

    def room():
        nonlocal free
        bad, free = disk(data, limits, usage)
        return bad
    bad = known("disk", room) | known("memory", memory, limits) | known("copies", copies, host, limits, now) | known("nightly", nightly, data)
    # after the switch the old folder stands still and would only raise old letters
    return bad | (dict(files(data, limits, now)) if kind != "database" else {}), free


def split(found):
    """What is wrong, and what could not be read: silence is neither a fault nor a recovery."""
    return {k: v for k, v in found.items() if v is not None}, tuple(sorted(k for k, v in found.items() if v is None))


def step(entries, bad, now, need, remind_hours, unread=()):
    """Moves every finding on by one round; what is unread stays as it was, and that round does not count. Returns [(event, key, reason, since)]; event is alert, remind or recover."""
    events, at = [], now.isoformat(timespec="seconds")
    for key, reason in bad.items():
        e = entries.setdefault(key, {"since": at, "runs": 0})
        e.update(runs=e["runs"] + 1, reason=reason)
        told = e.get("told")
        # Told at once: a refused token does not mend itself, and it was looked at twice in this round; an alarm in the cloud has counted for minutes before it is on.
        # A single letter or recording is named once; only what is broken as a whole is repeated.
        again = ":" not in key or key.startswith("overdue:")
        if not told and (e["runs"] >= need or key == "token" or key.startswith("alarm-")) or told and again and now - datetime.fromisoformat(told) >= timedelta(hours=remind_hours):
            e["told"] = at
            events.append(("remind" if told else "alert", key, reason, e["since"]))
    for key in [k for k in entries if k not in bad and not any(k == u or u[-1] in ":-" and k.startswith(u) for u in unread)]:
        e = entries.pop(key)
        if e.get("told"):
            events.append(("recover", key, e["reason"], e["since"]))
    return events


def clock(text):
    return datetime.fromisoformat(text).astimezone().strftime("%m-%d %H:%M")


def compose(events):
    if not events:
        return None
    broken = [e for e in events if e[0] != "recover"]
    fixed = [e for e in events if e[0] == "recover"]
    lines = ["【Musagetes 线上异常】" if broken else "【Musagetes 已恢复】"]
    lines += [f"• {reason}（{clock(since)} 起{'，仍未恢复' if event == 'remind' else ''}）" for event, _, reason, since in broken[:12]]
    if len(broken) > 12:
        lines.append(f"• 另有 {len(broken) - 12} 项，见 state.json")
    if broken and fixed:
        lines.append("同时恢复：")
    lines += [f"• 已恢复：{reason}（{clock(since)} 起）" for _, _, reason, since in fixed]          # all: nobody says it again
    return "\n".join(lines + ["只读监控自动发出，没有动过线上。"])


def deliver(message, host):
    """Empty when the message was handed over, otherwise why not."""
    try:
        done = subprocess.run([os.path.expanduser(a) for a in host["send"]], input=json.dumps({**host["message"], **message}),
                              capture_output=True, text=True, timeout=40)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return type(exc).__name__
    return "" if done.returncode == 0 else ((done.stderr.strip() or "no output").splitlines()[-1])[:160]


def save(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def weekly(state, host, limits, now):
    """Puts the reminder of the week in the outbox, on Monday from the hour on and once. A Monday that passed without a round is left out."""
    if not (w := host.get("weekly")) or now.weekday() or now.hour < limits["weekly_hour"] or state.get("weekly") == f"{now:%F}":
        return False
    state["weekly"] = f"{now:%F}"
    state.setdefault("outbox", []).append({"requestId": f"musagetes-weekly-{now:%F}", "to": w["to"], "body": w["body"]})
    return True


def tell(state, path, body, host, send):
    """Sends what is new and what could not be sent before. Returns what went wrong."""
    if body:
        state.setdefault("outbox", []).append({"requestId": f"musagetes-monitor-{uuid.uuid4()}", "body": body})
    save(path, state)  # before sending: a message cut off here goes out next time under the same id
    left, errors = [], []
    for message in state.get("outbox", []):
        error = send(message, host)
        if error:
            left.append(message)
            errors.append(error)
    state["outbox"] = left
    save(path, state)
    return errors


def round_(host, limits, folder, send=deliver, get=fetch, usage=shutil.disk_usage, sleep=time.sleep, now=None):
    now = now or datetime.now().astimezone()
    state = load(folder / "state.json", {})
    bad, kind = reach(host, limits, get)
    if {"service", "entry", "token"} & set(bad):  # one lost request is not an outage
        sleep(limits["retry_after_s"])
        bad, kind = reach(host, limits, get)
    kind = kind or state.get("kind")
    mac, free = here(host, limits, kind, now.timestamp(), usage)
    entries = state.setdefault("findings", {})
    if kind == "database" != state.get("kind"):  # what was known about the old folder says nothing about the database
        for key in [k for k in entries if k.startswith(("letter:", "held:", "recording:", "unreadable:", "copies"))]:
            del entries[key]
    state["kind"] = kind
    far, words = cloud.look(host, limits, state, now, get)
    bad, unread = split(bad | mac | far)
    body = compose(step(entries, bad, now, limits["fail_runs"], limits["remind_hours"], unread))
    for said in words:
        state.setdefault("outbox", []).append({"requestId": f"musagetes-cloud-{uuid.uuid4()}", "body": said})
    due = weekly(state, host, limits, now.astimezone())
    errors = tell(state, folder / "state.json", body, host, send)
    row = {"at": now.isoformat(timespec="seconds"), "kind": kind, "free_gib": free,
           "bad": bad, **({"unread": unread} if unread else {}), "told": bool(body), **({"weekly": True} if due else {}), **({"send_errors": errors} if errors else {})}
    with open(folder / f"runs-{now:%Y%m}.jsonl", "a", encoding="utf-8") as log:
        log.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--host", type=Path, default=HOST)
    args = parser.parse_args(argv)
    os.umask(0o077)
    host, limits = load(args.host), load(HERE / "config.json")
    if host is None:
        sys.exit(f"no {args.host}: copy host.example.json there and fill it in")
    folder = Path(host["state"]).expanduser()
    if args.dry_run:
        state = load(folder / "state.json", {})
        bad, kind = reach(host, limits)
        mac, free = here(host, limits, kind or state.get("kind"), time.time())
        far, words = cloud.look(host, limits, state, datetime.now().astimezone(), fetch)
        bad, unread = split(bad | mac | far)
        print(json.dumps({"kind": kind, "free_gib": free, "bad": bad, **({"unread": unread} if unread else {}), **({"cost": state["cost"]} if state.get("cost") else {}), **({"words": words} if words else {})}, ensure_ascii=False, indent=1))
        return 0
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ".lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("the round before is still running")
            return 0
        print(json.dumps(round_(host, limits, folder), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
