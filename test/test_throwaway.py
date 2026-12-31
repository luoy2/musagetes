"""What a killed test left behind goes, and nothing else does. With real databases, in a folder of its own. Run in test/ with ../.venv/bin/python -m unittest test_throwaway"""
import json, os, shutil, signal, subprocess, sys, tempfile, unittest
from pathlib import Path
from here import REPO
from unittest import mock
import throwaway
BIN = Path(shutil.which(throwaway.PG_CTL) or throwaway.PG_CTL).parent
MAKE = """import os, subprocess, sys, tempfile, throwaway
real = tempfile.mkdtemp; tempfile.mkdtemp = lambda prefix, dir: real(prefix=prefix, dir=sys.argv[1])
d = throwaway.folder(sys.argv[2]); print(d, flush=True)
if len(sys.argv) > 3:
    pg = d / sys.argv[3]; pg.parent.mkdir(parents=True, exist_ok=True); q = dict(check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run([sys.argv[4] + "/initdb", "-D", pg, "-U", "super", "--auth=trust", "--locale=C"], **q)
    subprocess.run([sys.argv[4] + "/pg_ctl", "-D", pg, "-w", "-l", d / "log", "-o", f"-c listen_addresses='' -k {d}", "start"], **q)
os.kill(os.getpid(), 9)"""

class Sweep(unittest.TestCase):
    def setUp(self): self.at = Path(tempfile.mkdtemp(prefix="mgs.", dir="/tmp")).resolve(); self.addCleanup(shutil.rmtree, self.at, ignore_errors=True)
    def killed(self, kind="mgt.", *db):
        """A test that was killed, with a database that runs on or with none."""
        r = subprocess.run([sys.executable, "-c", MAKE, self.at, kind, *db, *([str(BIN)] if db else [])], cwd=REPO / "test", capture_output=True, text=True); self.assertEqual(r.returncode, -signal.SIGKILL, r.stderr); d = Path(r.stdout.strip())
        if db: self.addCleanup(subprocess.run, [BIN / "pg_ctl", "-D", d / db[0], "-m", "immediate", "stop"], capture_output=True)
        return d
    def sweep(self):
        with mock.patch("builtins.print") as p: throwaway.sweep(self.at)
        return [" ".join(map(str, c.args)) for c in p.call_args_list]
    def test_the_database_of_a_killed_test_is_stopped_and_its_folder_goes(self):
        for kind in ("mgb.", "mgt."):
            with self.subTest(kind):
                d = self.killed(kind, "pg"); pid = throwaway.running(d / "pg"); self.assertTrue(pid); self.assertEqual(len(self.sweep()), 1); self.assertFalse(d.exists())
                with self.assertRaises(ProcessLookupError): os.kill(pid, 0)
        self.assertEqual(self.sweep(), [])
    def mark(self, d, **more): f = d / "begun"; f.write_text(json.dumps({**json.loads(f.read_text()), **more}))
    def stays(self, *ds): self.assertEqual(sorted(self.sweep()), sorted(f"left by a test that was killed: {d.name} could not be cleared up, and stays" for d in ds)); [self.assertTrue(d.exists(), d) for d in ds]
    def test_what_is_in_use_or_not_marked_stays(self):
        mine = self.at / "mgt.mine"; mine.mkdir(); at = throwaway.since(os.getpid()); (mine / "begun").write_text(json.dumps({"pid": os.getpid(), "since": at, "service": None}))
        bare = self.at / "mgt.bare"; (bare / "pg").mkdir(parents=True); torn = self.at / "mgt.torn"; torn.mkdir(); (torn / "begun").write_text('{"pid": 1'); other = self.killed("other."); gone = self.killed()
        away = self.at / "away"; away.mkdir(); shutil.copy(gone / "begun", away); link = self.at / "mgt.link"; link.symlink_to(away); odd = []
        for bad in ({"since": {}}, {"since": "yesterday"}, {"since": None}, {"pid": -1}, {"pid": 0}, {"pid": True}, {"pid": "1"}, {"pid": 10 ** 30}): odd.append(self.killed()); self.mark(odd[-1], **bad)
        self.assertEqual(self.sweep(), [f"left by a test that was killed: {gone.name} is gone"])
        for d in (mine, bare, torn, other, away, link, *odd): self.assertTrue(d.exists(), d)
        with mock.patch.object(throwaway, "ask", side_effect=throwaway.Unclear): self.assertIsNone(throwaway.left(mine))
    def test_a_number_that_another_process_has_by_now(self):
        d = self.killed(); self.mark(d, pid=os.getpid(), since="Thu Jan  1 00:00:00 2026"); self.sweep(); self.assertFalse(d.exists())
    def test_what_is_not_certain_stays(self):
        """A link, half a file, a number that somebody else has, a program that only looks like it: nothing is stopped, and nothing deleted."""
        far = self.killed("far.", "pg"); pid = throwaway.running(far / "pg"); a, b, c, e, f = (self.killed() for _ in range(5)); (a / "pg").symlink_to(far / "pg"); [(d / "pg").mkdir() for d in (b, c, e, f)]
        def says(d, text): (d / "pg/postmaster.pid").write_text(text)
        near = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "postgres", "-D", str(e / "pg")]); self.addCleanup(near.wait); self.addCleanup(near.kill)
        says(b, f"{pid}\n{b / 'pg'}\n"); says(c, f"{pid}\n{far / 'pg'}\n"); says(e, f"{near.pid}\n{e / 'pg'}\n"); says(f, "12"); self.stays(a, b, c, e, f); self.assertEqual(throwaway.running(far / "pg"), pid); self.assertIsNone(near.poll())
        says(f, f"{self.never()}\n{f / 'pg'}\n"); self.assertEqual(len(self.sweep()), 5); self.assertEqual([d.exists() for d in (a, b, c, e, f)], [True] * 4 + [False])          # its process is gone for certain
    def never(self): p = subprocess.Popen(["true"]); p.wait(); return p.pid
    def test_a_database_that_cannot_be_asked_about_or_does_not_stop_stays(self):
        d = self.killed("mgt.", "pg"); pid = throwaway.running(d / "pg")
        with mock.patch.object(throwaway, "ps", side_effect=throwaway.Unclear): self.assertFalse(throwaway.clear(d))
        with mock.patch.object(throwaway, "PG_CTL", "true"): self.assertFalse(throwaway.clear(d))
        self.assertEqual(throwaway.running(d / "pg"), pid); self.assertTrue(throwaway.clear(d))
    def test_what_launchd_runs_is_only_told(self):
        d = self.killed("mgw.", ".local/state/musagetes/pg"); pg = d / ".local/state/musagetes/pg"; pid = throwaway.running(pg); [x] = self.sweep(); self.assertIn(str(d), x); self.assertIn(".postgres", x); self.assertEqual(throwaway.running(pg), pid)
    def test_the_guard_was_faster(self):
        d = self.killed(); shutil.rmtree(d); self.assertTrue(throwaway.clear(d))
