"""The service in the cloud, looked at from this Mac: whether it answers, which alarms are on, and once a day what the month costs so far.
Only with `cloud` in the host file. It takes a role that may look and nothing else (cloud/watch.yaml)."""
import json
import subprocess
from datetime import datetime, timezone

SAID = {"tick": "每分钟的定时工作超过 10 分钟没跑", "backup": "超过 26 小时没有成功备份"}


def late(status, body):
    """{what is late: reason} of an answer to /health, or None when that is no answer of our service."""
    try:
        said = json.loads(body)
        if status == 200 and said["ok"] is True:
            return {}
        if status == 503 and isinstance(said["overdue"], list) and said["overdue"] and all(isinstance(w, str) for w in said["overdue"]):
            return {what: SAID.get(what, f"{what} 过期") for what in said["overdue"]}
    except (ValueError, KeyError, TypeError):
        pass
    return None


def ask(host, *what):
    """One question to `aws`, as JSON. Raises when there is no answer."""
    r = subprocess.run([*host["cloud"]["aws"], *what, "--output", "json"], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError((r.stderr.strip() or "no output").splitlines()[-1][:160])
    return json.loads(r.stdout or "null")


def month(host, limits, now, aws=ask):
    """What this month has cost so far, in US dollars: Amazon's own sum, the database, which is paid by the month, and the speech by its minutes. The last hour of a day may be missing."""
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    account = aws(host, "sts", "get-caller-identity")["Account"]
    spent = aws(host, "budgets", "describe-budget", "--account-id", account, "--budget-name", "musagetes")["Budget"]["CalculatedSpend"]["ActualSpend"]
    lines = aws(host, "logs", "filter-log-events", "--log-group-name", "/musagetes", "--start-time", str(int(start.timestamp() * 1000)),
                "--filter-pattern", '"speech today, minutes:"')["events"]
    days = {}
    for e in lines:
        day = datetime.fromtimestamp(e["timestamp"] / 1000, timezone.utc).date()
        days[day] = max(days.get(day, 0), int(e["message"].rsplit(":", 1)[1]))
    return {"amazon": round(float(spent["Amount"]), 2), "database": limits["cloud_database_usd"], "speech": round(sum(days.values()) / 60 * limits["speech_usd_an_hour"], 2)}


def cost(host, limits, state, now, aws=ask):
    """({key: reason}, words or None). Reads once a day; a sum that a month passes is told once in that month."""
    now = now.astimezone(timezone.utc)
    c = state.setdefault("cost", {})
    if c.get("month") != f"{now:%Y-%m}":
        c.clear()
        c.update(month=f"{now:%Y-%m}", told=[])
    if c.get("day") != f"{now:%F}":
        c.update(month(host, limits, now, aws), day=f"{now:%F}")
    all_ = c["amazon"] + c["database"] + c["speech"]
    passed = [n for n in limits["cloud_usd"] if all_ >= n and n not in c["told"]]
    c["told"] += passed
    # Something always runs there. A sum of nothing says that the mark `project` is not counted, and then the budget would never speak up either
    bad = {"cost": "亚马逊这个月的费用一直是 0，说明费用没有统计到，超支也不会提醒"} if now.day > limits["cloud_free_days"] and not c["amazon"] else {}
    if not passed:
        return bad, None
    return bad, (f"【Musagetes 云端费用】\n这个月到现在约 ${all_:.0f}，过了 ${passed[-1]}：亚马逊 ${c['amazon']:.0f}，数据库 ${c['database']:.0f}，语音 ${c['speech']:.0f}。\n"
                 "数据库按整月算；语音按分钟估，和账单会差一点。只是提醒，没有停任何东西。")


def look(host, limits, state, now, get, aws=ask):
    """({key: reason or None}, [messages]). One part that cannot be read does not hide the others; its reason is None (monitor.py)."""
    if not host.get("cloud"):
        return {}, []
    bad, words = {}, []
    status, body = get(host["cloud"]["api"] + "/health", limits["timeout_s"])
    if (said := late(status, body)) is not None:
        bad |= {f"cloud-late-{what}": f"云端：{reason}" for what, reason in said.items()}
    else:                                                                       # the balancer says 503 too, when nothing stands behind it
        bad |= {"cloud-late-": None, "cloud": f"云端服务连不上（{body}）" if status is None else "云端服务没有在跑（HTTP 503）" if status == 503 else f"云端 /health 返回 HTTP {status}，不是服务的回答"}
    unread = []                                                               # only the kind of an error is said: the words of `aws` may name the account
    try:
        alarms = aws(host, "cloudwatch", "describe-alarms", "--alarm-name-prefix", "musagetes-")["MetricAlarms"]
        bad |= {k: None for k in state.get("findings", {}) if k.startswith("alarm-")}          # one that was on is over when it says OK, and not when it is missing
        for a in alarms:
            key = "alarm-" + a["AlarmName"]
            bad.pop(key, None)
            if a["StateValue"] != "OK":
                bad[key] = (a.get("AlarmDescription") or a["AlarmName"]) if a["StateValue"] == "ALARM" else None
        if not alarms:
            bad["cloud-alarms"] = "云端一个警报都没有，出了错不会有人知道（cloud/watch.sh）"
    except Exception as exc:
        bad |= {"alarm-": None, "cloud-alarms": None}
        unread.append(f"警报（{type(exc).__name__}）")
    try:
        more, said = cost(host, limits, state, now, aws)
        bad |= more
        words += [said] if said else []
    except Exception as exc:
        bad["cost"] = None
        unread.append(f"费用（{type(exc).__name__}）")
    if unread:
        bad["cloud-read"] = "读不到云端的" + "、".join(unread)
    return bad, words
