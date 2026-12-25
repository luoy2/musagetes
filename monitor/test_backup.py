"""Copies are made of a throwaway folder, also while something writes into it."""
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import backup
import monitor

LIMITS = {**json.loads((Path(monitor.__file__).parent / "config.json").read_text()), "copies": 3}


class Backup(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.data, self.to, self.state = (Path(t.name) / n for n in ("data", "to", "state"))
        self.state.mkdir()
        (self.data / "mail/claude-a").mkdir(parents=True)
        (self.data / "sessions/s/audio").mkdir(parents=True)
        self.letter = self.data / "mail/claude-a/1.json"
        self.letter.write_text('{"id": "1"}')
        (self.data / "serve.log").write_text("x")
        self.age()
        (self.state / "runs-202612.jsonl").write_text("{}\n")
        self.host, self.sent, self.health = {"local": "L", "public": "P", "data": str(self.data), "backup": str(self.to)}, [], (403, b"{}")

    def age(self):
        for p in self.data.rglob("*"):
            os.utime(p, (time.time() - 60,) * 2)

    def run_(self, **kw):
        return backup.run(self.host, LIMITS, self.state, lambda m, _: self.sent.append(m) or "", lambda url, _: self.health if url == "L/health" else (200, b"{}"),
                          **{"sleep": lambda _: None, **kw})

    def test_a_copy_is_whole_and_leaves_the_log_out(self):
        row = self.run_()
        made = self.to / row["copy"]
        self.assertEqual((made / "mail/claude-a/1.json").read_text(), '{"id": "1"}')
        self.assertTrue((made / "sessions/s/audio").is_dir())
        self.assertFalse((made / "serve.log").exists())
        self.assertEqual((row["files"], row["unreadable"], self.sent), (1, [], []))
        self.assertEqual(made.stat().st_mode & 0o777, 0o700)

    def test_a_copy_does_not_follow_later_changes(self):
        made = self.to / self.run_()["copy"]
        self.letter.write_text('{"id": "2"}')
        self.assertEqual((made / "mail/claude-a/1.json").read_text(), '{"id": "1"}')

    def test_a_change_during_the_copy_makes_it_start_again(self):
        times = []

        def put(source, target):
            backup.clone(source, target)
            times.append(1)
            if len(times) == 1:                          # a second letter arrives after the first was copied
                (self.data / "mail/claude-a/2.json").write_text('{"id": "2"}')
                self.age()
        made = self.to / self.run_(put=put)["copy"]
        self.assertEqual({p.name for p in made.glob("mail/claude-a/*")}, {"1.json", "2.json"})
        self.assertEqual(len(times), 3)

    def test_two_files_that_change_together_are_never_copied_apart(self):
        a, b, stop = self.data / "a.json", self.data / "b.json", threading.Event()

        def write():
            n = 0
            while not stop.is_set():
                n += 1
                monitor.save(a, n)
                time.sleep(.01)
                monitor.save(b, n)
                time.sleep(1.2)
        t = threading.Thread(target=write)
        t.start()
        try:
            for _ in range(4):
                made = backup.copy(self.data, self.to, sleep=lambda _: time.sleep(.05), tries=200)
                self.assertEqual((made / "a.json").read_text(), (made / "b.json").read_text())
                time.sleep(1)
        finally:
            stop.set()
            t.join()

    def test_a_folder_that_never_rests_gives_an_error_and_no_half_copy(self):
        def put(source, target):
            backup.clone(source, target)
            self.letter.write_text(str(time.time_ns()))
            self.age()
            os.utime(self.letter, ns=(0, time.time_ns() - 10**10))
        self.assertIn("never stood still", self.run_(put=put)["error"])
        self.assertEqual(list(self.to.iterdir()), [])

    def test_only_the_newest_are_kept_and_nothing_else_is_touched(self):
        self.to.mkdir()
        for n in range(5):
            (self.to / f"2026010{n + 1}T000000Z").mkdir()
        (self.to / "by-hand").mkdir()
        self.assertEqual(self.run_()["thinned"], 3)
        self.assertEqual(len(backup.copies(self.to)), 3)
        self.assertTrue((self.to / "by-hand").exists())

    def database(self, listed="TABLE DATA musagetes person", during=lambda: None):
        self.health = (200, b'{"ok": true}')
        (self.data / "files/r").mkdir(parents=True)
        (self.data / "files/r/1").write_text("one")
        (self.data / "seal.key").write_text("k")
        (self.data / "pg").mkdir()
        (self.data / "pg/PG_VERSION").write_text("17")

        def call(*cmd):
            if cmd[0] == "pg_dump":
                Path(cmd[3]).write_text("dump")
                during()
            return listed
        return call

    def test_the_database_its_files_and_the_keys_are_copied_beside_the_old_copies(self):
        old = self.run_()["copy"]
        row = self.run_(call=self.database())
        made = self.to / "hourly" / row["copy"]
        self.assertEqual({str(p.relative_to(made)) for p in made.rglob("*") if p.is_file()}, {"musagetes.dump", "files/r/1", "seal.key"})
        self.assertTrue((self.to / old / "mail/claude-a/1.json").exists())
        self.assertEqual(made.stat().st_mode & 0o777, 0o700)

    def test_a_file_that_comes_or_goes_during_the_dump_is_in_the_copy(self):
        def during():
            (self.data / "files/r/2").write_text("two")
            (self.data / "files/r/1").unlink()
        made = self.to / "hourly" / self.run_(call=self.database(during=during))["copy"]
        self.assertEqual({p.name for p in made.glob("files/r/*")}, {"1", "2"})

    def test_a_dump_that_fails_or_is_empty_leaves_no_copy(self):
        def broken(*_):
            raise RuntimeError("no server")
        call = self.database(listed="nothing")
        self.assertIn("lacks the tables", self.run_(call=call)["error"])
        self.assertIn("no server", self.run_(call=broken)["error"])
        self.assertEqual(list((self.to / "hourly").iterdir()), [])

    def test_the_database_is_never_copied_as_files_of_the_old_program(self):
        self.database()
        self.health = (403, b"{}")
        self.age()
        self.assertEqual({p.name for p in (self.to / self.run_()["copy"]).iterdir()}, {"mail", "sessions", "seal.key"})

    def test_a_silent_monitor_is_told_once_and_again_when_it_is_back(self):
        log = self.state / "runs-202612.jsonl"
        os.utime(log, (time.time() - 3600,) * 2)
        self.run_()
        self.run_()
        self.assertEqual(len(self.sent), 1)
        self.assertIn("监控已经", self.sent[0]["body"])
        os.utime(log)
        self.run_()
        self.assertIn("已恢复", self.sent[1]["body"])

    def test_a_monitor_that_wakes_up_a_moment_later_is_no_finding(self):
        log = self.state / "runs-202612.jsonl"
        os.utime(log, (time.time() - 3600,) * 2)
        self.run_(sleep=lambda _: os.utime(log))
        self.assertEqual(self.sent, [])

    def test_the_monitor_sees_that_copies_are_old_or_missing(self):
        now = datetime.now().astimezone()
        self.assertIn("没有", monitor.copies(self.host, LIMITS, now.timestamp())["copies"])
        self.run_()
        self.assertEqual(monitor.copies(self.host, LIMITS, now.timestamp()), {})
        self.assertIn("前的", monitor.copies(self.host, LIMITS, (now + timedelta(hours=3)).timestamp())["copies"])


if __name__ == "__main__":
    unittest.main()
