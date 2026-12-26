"""The look at the cloud, with a played `aws`."""
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cloud
import monitor

LIMITS = json.loads((Path(cloud.__file__).parent / "config.json").read_text())
T0 = datetime(2027, 1, 10, 12, tzinfo=timezone.utc)


class Cloud(unittest.TestCase):
    def setUp(self):
        self.host = {"cloud": {"api": "C", "aws": ["never called"]}}
        self.health, self.amazon, self.alarms, self.spoken, self.refuse, self.asked, self.state = (200, b'{"ok": true}'), "12.5", [("musagetes-memory", "OK")], [], "", [], {}

    def aws(self, _, *a):
        self.asked.append(a[1])
        if a[1] == self.refuse:
            raise RuntimeError("arn:aws:iam::1234 may not")
        return {"get-caller-identity": {"Account": "1"}, "describe-alarms": {"MetricAlarms": [{"AlarmName": n, "StateValue": v, "AlarmDescription": n} for n, v in self.alarms]},
                "describe-budget": {"Budget": {"CalculatedSpend": {"ActualSpend": {"Amount": self.amazon, "Unit": "USD"}}}},
                "filter-log-events": {"events": [{"timestamp": int(t.timestamp() * 1000), "message": f"2027 speech today, minutes: {n}"} for t, n in self.spoken]}}[a[1]]

    def look(self, now=T0):
        return cloud.look(self.host, LIMITS, self.state, now, lambda url, _: self.health if url == "C/health" else self.fail(url), self.aws)

    def test_nothing_to_say(self):
        self.assertEqual(self.look(), ({}, []))
        self.host = {}
        self.asked.clear()
        self.assertEqual((self.look(), self.asked), (({}, []), []))

    def test_what_is_wrong_there(self):
        for self.health, key in (((None, "refused"), "cloud"), ((503, b"<html>"), "cloud"), ((502, b""), "cloud"), ((503, b'{"overdue": null}'), "cloud"), ((503, b'{"overdue": [null]}'), "cloud"), ((200, b"<html>"), "cloud"), ((503, b'{"overdue": ["backup"]}'), "cloud-late-backup")):
            with self.subTest(self.health):
                bad, unread = monitor.split(self.look()[0])
                self.assertEqual((set(bad), unread), ({key}, () if "late" in key else ("cloud-late-",)))
        self.health = 200, b'{"ok": true}'
        self.alarms = [("musagetes-memory", "ALARM"), ("musagetes-certificate", "INSUFFICIENT_DATA")]
        self.assertEqual(monitor.split(self.look()[0]), ({"alarm-musagetes-memory": "musagetes-memory"}, ("alarm-musagetes-certificate",)))
        self.alarms = []
        self.assertEqual(set(self.look()[0]), {"cloud-alarms"})

    def test_what_cannot_be_read_is_said_and_is_not_over(self):
        for self.refuse, unread, over in (("describe-alarms", ("alarm-", "cloud-alarms"), ["cost"]), ("describe-budget", ("cost",), ["alarm-x"])):
            with self.subTest(self.refuse):
                self.state.clear()
                bad, silent = monitor.split(self.look()[0])
                self.assertEqual((set(bad), silent), ({"cloud-read"}, unread))
                self.assertNotIn("1234", json.dumps(bad))
                entries = {k: {"since": T0.isoformat(), "runs": 2, "told": T0.isoformat(), "reason": k} for k in ("alarm-x", "cost")}
                self.assertEqual([k for e, k, *_ in monitor.step(entries, bad, T0, 2, 6, silent) if e == "recover"], over)

    def test_an_alarm_is_over_when_it_says_so(self):
        on, said = [("musagetes-memory", "ALARM"), ("musagetes-memory-two", "OK")], []
        unknown = [("musagetes-memory", "INSUFFICIENT_DATA"), ("musagetes-memory-two", "OK")], [("musagetes-memory-two", "OK")], []
        for self.alarms in (on, on, *unknown, [("musagetes-memory", "OK")]):
            bad, silent = monitor.split(self.look()[0])
            bad.pop("cloud-alarms", None)
            said.append([e for e, *_ in monitor.step(self.state.setdefault("findings", {}), bad, T0, 2, 6, silent)])
        self.assertEqual(said, [["alert"], [], [], [], [], ["recover"]])

    def test_the_month_is_added_up_from_the_highest_of_each_day(self):
        at = lambda day, hour: datetime(2027, 1, day, hour, tzinfo=timezone.utc)
        self.spoken = [(at(3, 1), 10), (at(3, 23), 600), (at(4, 0), 0), (at(4, 9), 300)]
        self.look()
        self.assertEqual({k: self.state["cost"][k] for k in ("amazon", "database", "speech")}, {"amazon": 12.5, "database": 25, "speech": 3.0})
        self.asked.clear()
        self.look(T0 + timedelta(hours=1))
        self.assertEqual(self.asked, ["describe-alarms"])                       # once a day

    def test_each_sum_is_told_once_a_month(self):
        said = []
        for day, amount in ((10, "54.9"), (11, "55"), (12, "60"), (13, "106"), (14, "200"), (32, "1"), (33, "56")):
            self.amazon = amount
            said.append("".join(self.look(datetime(2027, 1, 1, 12, tzinfo=timezone.utc) + timedelta(days=day - 1))[1]))
        self.assertEqual([bool(s) for s in said], [False, True, False, True, False, False, True])
        self.assertIn("过了 $80", said[1])
        self.assertIn("过了 $130", said[3])

    def test_two_sums_passed_at_once_are_one_message(self):
        self.amazon = "106"                                                     # with the database 131, after nothing
        said = self.look()[1]
        self.assertEqual(len(said), 1)
        self.assertIn("约 $131，过了 $130", said[0])
        self.assertEqual(self.look(T0 + timedelta(days=1))[1], [])

    def test_a_sum_of_nothing_is_a_fault_after_the_first_days(self):
        self.amazon = "0"
        self.assertEqual(self.look(T0.replace(day=4))[0], {})
        self.assertEqual(set(self.look(T0.replace(day=5))[0]), {"cost"})

    def test_a_whole_round_sends_it(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            host = {"local": "L", "public": "P", "data": t, "message": {"to": ["x"]}, **self.host}
            sent, real = [], cloud.look
            with mock.patch.object(cloud, "look", lambda *a: real(*a, self.aws)):
                self.amazon = "60"
                for n in range(3):
                    monitor.round_(host, LIMITS, Path(t), lambda m, _: sent.append(m["body"]) or "", lambda url, *_: (503, b"") if url[0] == "C" else (403, b"{}"), lambda _: mock.Mock(free=2**36), lambda _: None, T0 + timedelta(minutes=5 * n))
            self.assertEqual(sum("云端费用" in s for s in sent), 1)
            self.assertEqual(sum("云端服务没有在跑" in s for s in sent), 1)


if __name__ == "__main__":
    unittest.main()
