"""python3 -m unittest discover -s monitor -p 'test_*.py'. Needs no network and touches no live data."""
import json
import subprocess
import sys
import tempfile
import time
import unittest
from collections import namedtuple
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import monitor

LIMITS = json.loads((Path(monitor.__file__).parent / "config.json").read_text())
Usage = namedtuple("Usage", "free")
T0 = datetime.now().astimezone()
OLD = {"/health": (403, b"{}"), "/api/home": (200, b"{}")}
NEW = {"/health": (200, b'{"ok": true}'), "/manifest.webmanifest": (200, b"{}"), monitor.NOBODY: (400, b"{}")}


def ago(minutes):
    return (T0 - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S%z")


class Round(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.data, self.state = Path(t.name) / "data", Path(t.name) / "state"
        self.data.mkdir()
        self.state.mkdir()
        self.host = {"local": "L", "public": "P", "data": str(self.data), "message": {"to": ["x"]}}
        self.answers, self.free, self.sent, self.refuse, self.n = dict(OLD), 50, [], "", 0
        self.asked = []
        self.taken, self.looked = (2, 32), 0
        self.real = monitor.segments
        p = mock.patch.object(monitor, "segments", lambda: self.taken or self.fail("ipcs"))
        p.start()
        self.addCleanup(p.stop)
        self.put("computer.json", {"token": "t"})

    def put(self, path, value):
        f = self.data / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(value))
        return f

    def get(self, url, _, token=None):
        if token:
            self.asked.append((url[1:], token))
        return self.answers.get(url[1:], (None, "refused"))

    def send(self, message, _):
        if not self.refuse:
            self.sent.append(message)
        return self.refuse

    def usage(self, _):
        self.looked += 1
        if self.free is None:
            raise PermissionError("no")
        return Usage(self.free * 2**30)

    def go(self, times=1):
        for _ in range(times):
            row = monitor.round_(self.host, LIMITS, self.state, self.send, self.get, self.usage,
                                 lambda _: None, T0 + timedelta(minutes=5 * self.n))
            self.n += 1
        return row

    def test_silent_when_well(self):
        self.put("mail/claude-a/1.json", {"id": "1", "to": "claude:abc", "state": "read", "at": ago(500)})
        self.put("mail/claude-a/2.json", {"id": "2", "to": "claude:abc", "state": "told", "at": ago(1)})
        self.put("sessions/s/state.json", {"status": "sent", "started": ago(500)})
        self.assertEqual(self.go(3)["bad"], {})
        self.assertEqual(self.sent, [])

    def test_down_is_told_once_after_two_rounds_and_then_that_it_is_back(self):
        self.answers = {}
        self.go()
        self.assertEqual(self.sent, [])
        self.go(3)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("连不上", self.sent[0]["body"])
        self.answers = dict(OLD)
        self.go(2)
        self.assertEqual(len(self.sent), 2)
        self.assertIn("已恢复", self.sent[1]["body"])

    def test_one_bad_round_says_nothing(self):
        self.answers = {}
        self.go()
        self.answers = dict(OLD)
        self.go(2)
        self.assertEqual(self.sent, [])

    def test_an_outage_is_repeated_after_six_hours(self):
        self.answers = {}
        self.go(2 + 6 * 12)
        self.assertEqual(len(self.sent), 2)
        self.assertIn("仍未恢复", self.sent[1]["body"])

    def test_only_the_way_in_is_broken(self):
        self.answers["/api/home"] = (502, b"")
        self.assertEqual(list(self.go()["bad"]), ["entry"])

    def test_a_broken_way_in_is_not_called_over_when_the_service_goes_down_too(self):
        self.answers["/api/home"] = (502, b"")
        self.go(2)
        self.answers = {}
        self.go(3)
        self.assertNotIn("恢复：", "".join(m["body"] for m in self.sent))
        self.answers = dict(OLD)
        self.go()
        self.assertEqual(self.sent[-1]["body"].count("已恢复："), 2)

    def test_unread_letter_is_named_once(self):
        f = self.put("mail/claude-a/1.json", {"id": "1", "to": "claude:abc", "state": "told", "at": ago(40), "told": ago(40), "title": "secret"})
        self.go(100)
        self.assertEqual(len(self.sent), 1)
        self.assertNotIn("secret", self.sent[0]["body"])
        f.write_text(json.dumps({"id": "1", "to": "claude:abc", "state": "read", "at": ago(40)}))
        self.go()
        self.assertIn("已恢复", self.sent[1]["body"])

    def test_a_second_letter_is_told_too(self):
        self.put("mail/claude-a/1.json", {"id": "1", "to": "claude:abc", "state": "told", "at": ago(40)})
        self.go(3)
        self.put("mail/claude-a/2.json", {"id": "2", "to": "claude:abc", "state": "told", "at": ago(40)})
        self.go(3)
        self.assertEqual(len(self.sent), 2)

    def test_a_tap_that_does_not_leave(self):
        self.put("todos/t/due.json", {"at": time.time() - 600, "answers": ["a"]})
        self.put("todos/u/due.json", {"at": time.time() + 8, "answers": ["a"]})
        self.assertEqual(list(self.go()["bad"]), ["held:t"])

    def test_recordings(self):
        import os
        for name, s in {"quiet": {"status": "recording", "started": ago(20)}, "live": {"status": "recording", "started": ago(20)},
                        "slow": {"status": "analysing", "started": ago(30), "ended": ago(20)}, "busy": {"status": "analysing", "started": ago(30), "ended": ago(2)},
                        "broken": {"status": "failed", "started": ago(30), "ended": ago(20), "error": "x"}, "gone": {"status": "discarded", "started": ago(90)}}.items():
            self.put(f"sessions/{name}/state.json", s)
        for p in (self.data / "sessions/quiet/state.json", self.data / "sessions/quiet"):
            os.utime(p, (time.time() - 900,) * 2)
        self.assertEqual(set(self.go()["bad"]), {"recording:quiet", "recording:slow", "recording:broken"})

    def test_disk(self):
        self.free = 5
        self.assertIn("5.0 GiB", self.go()["bad"]["disk"])

    def test_shared_memory(self):
        for self.taken, told in (((25, 32), False), ((26, 32), True), ((32, 32), True)):
            with self.subTest(self.taken):
                self.assertEqual("memory" in self.go()["bad"], told)
        self.assertIn("32 份用了 32 份", self.sent[0]["body"])

    def test_what_cannot_be_read_is_neither_a_fault_nor_over(self):
        low, silent = (26, 32), None
        for self.taken in (low, low, silent, low, low, silent, silent):
            row = self.go()
        self.assertEqual((len(self.sent), row["unread"]), (1, ("memory",)))
        self.taken = 25, 32
        self.go(2)
        self.assertEqual(len(self.sent), 2)
        self.assertIn("已恢复：共享内存", self.sent[1]["body"])
        for self.taken, told in ((low, 2), (silent, 2), (low, 3)):  # two that were read, with silence between them
            self.go()
            self.assertEqual(len(self.sent), told)

    def test_every_way_not_to_read_the_shared_memory(self):
        def done(out):
            return mock.Mock(stdout=out)
        for answers in (FileNotFoundError(), PermissionError(), subprocess.CalledProcessError(1, "x"), subprocess.TimeoutExpired("x", 10), [done("Shared Memory:\nm 1\n"), done("many")], [done("Shared Memory:\n"), done("")], [done(""), done("32\n")]):
            with self.subTest(repr(answers)), mock.patch.object(monitor.subprocess, "run", side_effect=answers):
                with self.assertRaises((OSError, ValueError, subprocess.SubprocessError)):
                    self.real()
        with mock.patch.object(monitor.subprocess, "run", side_effect=[done("Shared Memory:\nm 1\nm 2\n"), done("32\n")]):
            self.assertEqual(self.real(), (2, 32))

    def test_a_disk_that_cannot_be_read_does_not_end_the_round(self):
        self.free = 5
        self.go(2)
        self.free = None
        row = self.go(3)
        self.assertEqual((len(self.sent), row["unread"], row["free_gib"]), (1, ("disk",), None))
        self.free = 5
        self.go(2)
        self.assertEqual(len(self.sent), 1)

    def test_a_broken_file_of_this_computer_hides_nothing_else(self):
        self.answers, self.free = dict(NEW), 5
        self.go(2)
        self.free = 50
        for n, broken in enumerate(("{", "[]", "null", "\"x\"")):
            with self.subTest(broken):
                (self.data / "computer.json").write_text(broken)
                self.looked = 0
                row = self.go()
                self.assertEqual((row["bad"], row["unread"], self.looked), ({}, ("token",), 1))
        self.assertEqual(len(self.sent), 2)                                     # the disk, and that it has room again

    def test_everything_that_is_over_is_said(self):
        events = [("recover", str(n), f"number {n}.", T0.isoformat()) for n in range(20)]
        self.assertTrue(all(f"number {n}." in monitor.compose(events) for n in range(20)))

    def test_copies_that_cannot_be_read(self):
        folder = self.data / "copies"
        self.host["backup"] = str(folder)
        self.assertEqual(set(self.go()["bad"]), {"copies"})                     # there is no folder: no copy
        folder.mkdir()
        self.put("copies/notes", {})
        self.put("copies/9Z", {})
        self.put("copies/99999999T999999Z", {})
        self.assertEqual(set(self.go()["bad"]), {"copies"})
        self.put(f"copies/{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}", {})
        self.assertEqual(self.go()["bad"], {})
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o700)
        self.assertEqual(self.go()["unread"], ("copies",))

    def test_a_nightly_backup_that_would_lose_much(self):
        self.assertEqual(self.go()["bad"], {})
        (self.data / "backup.stopped").write_text("51 101\n")
        bad = self.go()["bad"]
        self.assertEqual(set(bad), {"nightly"})
        self.assertIn("101 个文件有 51 个该删", bad["nightly"])
        (self.data / "backup.stopped").write_text("")
        self.assertEqual(self.go()["unread"], ("nightly",))
        (self.data / "backup.stopped").unlink()
        self.assertEqual(self.go()["bad"], {})

    def test_an_answer_that_is_none_ends_nothing(self):
        self.answers = {**NEW, "/health": (503, b'{"overdue": ["backup"]}')}
        self.go(2)
        for self.answers["/health"] in ((503, b'{"overdue": null}'), (200, b"<html>"), (503, b"{}"), (503, b'{"overdue": [null]}')):
            self.go()
        self.assertFalse(any("已恢复：超过" in m["body"] for m in self.sent))
        self.answers = dict(NEW)
        self.go()
        self.assertIn("已恢复：超过 26 小时没有成功备份", self.sent[-1]["body"])

    def test_a_token_that_was_refused_is_not_over_when_the_service_says_something_else(self):
        self.answers = {**NEW, monitor.NOBODY: (401, b"{}")}
        self.go()
        for self.answers[monitor.NOBODY] in ((500, b"{}"), (None, "refused"), (404, b"{}")):
            self.go()
        self.assertEqual(len(self.sent), 1)
        self.answers = dict(NEW)
        self.go()
        self.assertEqual(len(self.sent), 2)

    def test_a_file_it_cannot_read_does_not_hide_the_rest(self):
        self.put("mail/claude-a/1.json", {"id": "1", "state": "told", "at": "yesterday"})
        self.put("sessions/slow/state.json", {"status": "analysing", "started": ago(30)})
        self.assertEqual(set(self.go()["bad"]), {"unreadable:mail/claude-a/1.json", "recording:slow"})

    def test_after_the_switch_the_old_folder_is_ignored_also_while_the_service_is_down(self):
        self.put("mail/claude-a/1.json", {"id": "1", "to": "claude:abc", "state": "told", "at": ago(40)})
        self.go(2)
        self.assertEqual(len(self.sent), 1)
        self.answers = dict(NEW)
        self.assertEqual(self.go()["bad"], {})
        self.assertEqual(len(self.sent), 1)              # nobody read that letter, so nothing "recovered"
        self.answers = {}
        self.assertEqual(list(self.go(2)["bad"]), ["service"])

    def test_the_new_program_says_what_is_overdue(self):
        self.answers = {**NEW, "/health": (503, b'{"overdue": ["backup"]}')}
        self.go(2)
        self.assertIn("26 小时", self.sent[0]["body"])

    def test_a_refused_token_is_told_at_once_and_then_that_it_is_back(self):
        self.put("computer.json", {"url": "L", "token": "secret"})
        self.answers = {**NEW, monitor.NOBODY: (401, b"{}")}
        self.go()
        self.assertIn("令牌", self.sent[0]["body"])
        self.assertNotIn("secret", self.sent[0]["body"] + (self.state / "state.json").read_text())
        self.assertEqual(set(self.asked), {(monitor.NOBODY, "secret")})
        self.go()
        self.assertEqual(len(self.sent), 1)
        self.answers = {}                                # down: nothing was learned about the token
        self.go()
        self.assertEqual(len(self.sent), 1)
        self.answers = {**NEW, monitor.NOBODY: (400, b"{}")}
        self.go()
        self.assertIn("已恢复", self.sent[1]["body"])

    def test_the_service_looks_at_the_token_there(self):
        sys.path.insert(0, str(Path(monitor.__file__).parent.parent))
        import capabilities
        self.assertEqual(capabilities.route("GET", monitor.NOBODY.partition("?")[0]), "GET /agent/file/*/*")

    def test_one_refused_look_is_looked_at_again(self):
        seen = iter([(401, b""), (404, b"")])
        self.answers = dict(NEW)
        plain = self.get
        self.get = lambda url, t, token=None: next(seen) if token else plain(url, t)
        self.go()
        self.assertEqual(self.sent, [])

    def test_no_token_at_all(self):
        self.answers = dict(NEW)
        (self.data / "computer.json").unlink()
        self.go()
        self.assertIn("computer.json", self.sent[0]["body"])

    def test_the_old_program_is_not_asked(self):
        self.go(2)
        self.assertEqual((self.asked, self.sent), ([], []))

    def at(self, day, hour, minute=0):
        return monitor.round_(self.host, LIMITS, self.state, self.send, self.get, self.usage, lambda _: None,
                              datetime(2026, 12, day, hour, minute).astimezone())

    def test_the_reminder_goes_out_once_on_monday_from_nine_on(self):
        self.host["weekly"] = {"to": ["inbox:one"], "body": "read the paper"}
        for day, hour, minute in ((25, 12, 0), (27, 23, 55), (28, 8, 55)):
            self.at(day, hour, minute)
        self.assertEqual(self.sent, [])
        self.assertTrue(self.at(28, 9)["weekly"])
        self.assertEqual([(m["to"], m["body"]) for m in self.sent], [(["inbox:one"], "read the paper")])
        for day, hour in ((28, 9), (28, 23), (29, 9)):
            self.assertNotIn("weekly", self.at(day, hour))
        self.assertEqual(len(self.sent), 1)

    def test_the_reminder_is_late_when_the_mac_was_off_and_left_out_after_monday(self):
        self.host["weekly"] = {"to": ["inbox:one"], "body": "read the paper"}
        self.at(29, 9)
        self.assertEqual(self.sent, [])
        monitor.round_(self.host, LIMITS, self.state, self.send, self.get, self.usage, lambda _: None,
                       datetime(2027, 1, 4, 17, 0).astimezone())
        self.assertEqual(len(self.sent), 1)

    def test_a_reminder_that_could_not_be_sent_goes_out_later_under_the_same_id(self):
        self.host["weekly"] = {"to": ["inbox:one"], "body": "read the paper"}
        self.refuse = "offline"
        self.at(28, 9)
        self.assertEqual([m["requestId"] for m in json.loads((self.state / "state.json").read_text())["outbox"]], ["musagetes-weekly-2026-12-28"])
        self.refuse = ""
        self.at(28, 9, 5)
        self.at(28, 9, 10)
        self.assertEqual([m["requestId"] for m in self.sent], ["musagetes-weekly-2026-12-28"])

    def test_no_reminder_without_one_in_the_host_file(self):
        self.at(28, 9)
        self.assertEqual(self.sent, [])

    def test_a_message_that_could_not_be_sent_goes_out_later_under_the_same_id(self):
        self.answers, self.refuse = {}, "no mesh"
        self.assertEqual(self.go(2)["send_errors"], ["no mesh"])
        kept = json.loads((self.state / "state.json").read_text())["outbox"][0]["requestId"]
        self.refuse = ""
        self.go()
        self.assertEqual([m["requestId"] for m in self.sent], [kept])


if __name__ == "__main__":
    unittest.main()
