"""copies.py: a skill lies here as it was taken from its own repository, with its licence, and nothing in the plugin runs by itself.
Run in test/ with ../.venv/bin/python -m unittest test_copies"""
import contextlib, io, json, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from here import REPO
from unittest import mock
import copies

MIT = "MIT License\n\nCopyright (c) 2026 Somebody\n\n" + "\n".join(copies.FREE) + "\ncopies.\n"

class Copies(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); t = Path(t.name); self.there, self.here = t / "there", t / "here"; self.here.mkdir(); (self.there / "s/one/tests").mkdir(parents=True)
        for n, text in {"LICENSE": MIT, "s/one/SKILL.md": "---\nname: one\n---\n", "s/one/run.sh": "echo 1\n", "s/one/tests/t.py": "1\n"}.items(): (self.there / n).write_text(text)
        (self.there / "s/one/run.sh").chmod(0o755); self.git("init", "-q"); self.git("config", "maintenance.auto", "false"); self.first = self.commit(); (self.here / "sources.json").write_text(json.dumps([{"name": "one", "licence": "MIT", "files": {}}])); (self.here / "from.json").write_text(json.dumps([{"name": "one", "repository": str(self.there), "folder": "s/one", "commit": None, "without": ["tests"]}]))
        for k, v in {"SKILLS": self.here, "RECORD": self.here / "sources.json", "FROM": self.here / "from.json"}.items(): p = mock.patch.object(copies, k, v); p.start(); self.addCleanup(p.stop)
    def git(self, *a): return subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", *a], cwd=self.there, check=True, capture_output=True, text=True).stdout.strip()
    def commit(self): self.git("add", "-A"); self.git("commit", "-qm", "x"); return self.git("rev-parse", "HEAD")
    def go(self, *a):
        """What it says, and whether it refused."""
        o = io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o):
            try: copies.main(list(a)); return o.getvalue(), False
            except SystemExit as e: return o.getvalue() + str(e), True
    def test_it_is_taken_at_a_commit_with_its_licence(self):
        self.assertEqual(self.go("take", "one", str(self.there), self.first)[1], False); self.assertEqual(sorted(copies.lies(self.here / "one")), ["LICENSE", "SKILL.md", "run.sh"]); self.assertEqual((self.here / "one/LICENSE").read_text(), MIT); self.assertTrue((self.here / "one/run.sh").stat().st_mode & 0o100)
        c = json.loads((self.here / "sources.json").read_text())[0]; self.assertEqual(json.loads((self.here / "from.json").read_text())[0]["commit"], self.first); self.assertEqual(set(c), {"name", "licence", "files"}); self.assertEqual(c["files"]["SKILL.md"], ["100644", self.git("rev-parse", "HEAD:s/one/SKILL.md")]); self.assertEqual(self.go(), ("1 skills, each as it was taken\n", False)); self.assertIn("nothing has changed there since", self.go("compare")[0])
        # it moves on there, and a file goes away there: said, and taken only when asked
        (self.there / "s/one/run.sh").unlink(); (self.there / "s/one/SKILL.md").write_text("new"); new = self.commit(); said, no = self.go("compare"); self.assertFalse(no); self.assertIn("since then 2 files have changed there", said); self.assertFalse(self.go()[1]); self.go("take", "one", str(self.there), new); self.assertEqual(sorted(copies.lies(self.here / "one")), ["LICENSE", "SKILL.md"])
    def test_a_change_by_hand_is_found(self):
        self.go("take", "one", str(self.there), self.first); d = self.here / "one"; undo = lambda: self.go("take", "one", str(self.there), self.first)
        for what, says in ((lambda: (d / "SKILL.md").write_text("x"), "one/SKILL.md: is different"), (lambda: (d / "run.sh").chmod(0o644), "one/run.sh: is different"), (lambda: (d / "LICENSE").unlink(), "one/LICENSE: is missing"), (lambda: (d / "more.md").write_text("x"), "one/more.md: does not belong there")):
            with self.subTest(says): what(); self.assertIn(says, self.go()[0]); self.assertTrue(self.go()[1]); self.assertTrue(self.go("compare")[1]); undo(); self.assertFalse(self.go()[1])
        (self.here / "two").mkdir(); self.assertIn("two: sources.json does not know it", self.go()[0])
        # the record changed along with it: here nothing is seen, and beside the original it is
        (self.here / "two").rmdir(); (d / "SKILL.md").write_text("x"); r = json.loads((self.here / "sources.json").read_text()); r[0]["files"] = copies.marks(copies.lies(d)); (self.here / "sources.json").write_text(json.dumps(r)); self.assertFalse(self.go()[1]); self.assertIn("one/SKILL.md: is different", self.go("compare")[0])
    def test_what_may_not_be_passed_on_is_not_taken(self):
        (self.there / "LICENSE").write_text("All rights reserved"); said, no = self.go("take", "one", str(self.there), self.commit()); self.assertTrue(no); self.assertIn("not MIT", said); self.assertFalse((self.here / "one").exists())
        for a in (("take", "one", str(self.there), self.first[:7]), ("take", "other", str(self.there), self.first), ("take", "one")): self.assertTrue(self.go(*a)[1], a)
    def test_a_link_is_neither_read_nor_written_through(self):
        out = self.here.parent / "out"; out.mkdir(); (out / "SKILL.md").write_text("theirs"); d = self.here / "one"; d.symlink_to(out)          # where it would be written
        for commit in (self.first, "none"): said, no = self.go("take", "one", str(self.there), commit); self.assertTrue(no); self.assertIn("a link", said); self.assertEqual([f.name for f in out.iterdir()], ["SKILL.md"]); self.assertEqual((out / "SKILL.md").read_text(), "theirs")
        self.assertTrue(self.go()[1]); d.unlink(); self.go("take", "one", str(self.there), "none"); was = copies.lies(d); (d / "more").symlink_to(out); self.assertTrue(self.go()[1]); (d / "more").unlink()
        for at in ("s/one/SKILL.md", "s/one/tests", "LICENSE", "s/one", "s"):                # where it is read
            with self.subTest(at): f = self.there / at; f.rename(out / "kept"); f.symlink_to(out / "kept"); self.assertIn("a link", self.go("take", "one", str(self.there), "none")[0]); self.assertEqual(copies.lies(d), was); f.unlink(); (out / "kept").rename(f)
        with mock.patch.object(copies.shutil, "rmtree", side_effect=OSError("no")), self.assertRaises(OSError): copies.main(["take", "one", str(self.there), self.first])
        self.assertEqual(copies.lies(d), was)
    def test_a_name_that_leads_elsewhere_is_refused_before_anything_is_read(self):
        was = {f: json.loads((self.here / f).read_text()) for f in ("sources.json", "from.json")}
        for k, v in (("name", "../there"), ("name", "a/b"), ("folder", "../s/one"), ("folder", "/s")):
            f = "sources.json" if k == "name" else "from.json"; [(self.here / n).write_text(json.dumps(r)) for n, r in was.items()]; (self.here / f).write_text(json.dumps([{**was[f][0], k: v}]))
            for a in (((),) if k == "name" else ()) + (("take", "one", str(self.there), self.first), ("compare",)):
                with self.subTest(v, a=a), mock.patch.object(copies, "lies") as lies: self.assertIn("no plain name or folder", self.go(*a)[0]); lies.assert_not_called()
    def test_words_that_are_not_passed_on_are_cut_out_and_have_to_be_there_once(self):
        r = json.loads((self.here / "from.json").read_text()); (self.here / "from.json").write_text(json.dumps([{**r[0], "cut": {"SKILL.md": "name: one\n"}}])); self.assertFalse(self.go("take", "one", str(self.there), self.first)[1])
        self.assertEqual((self.here / "one/SKILL.md").read_text(), "---\n---\n"); self.assertFalse(self.go()[1]); self.assertFalse(self.go("compare")[1]); was = copies.lies(self.here / "one")
        for text in ("gone", "name: one\nname: one\n"): (self.there / "s/one/SKILL.md").write_text(text); said, no = self.go("take", "one", str(self.there), self.commit()); self.assertTrue(no); self.assertIn("are left out stand there", said); self.assertEqual(copies.lies(self.here / "one"), was)
    def test_without_the_private_half_a_copy_is_still_checked(self):
        self.go("take", "one", str(self.there), self.first); (self.here / "from.json").unlink(); self.assertEqual(self.go(), ("1 skills, each as it was taken\n", False))
        for a in (("take", "one", str(self.there), self.first), ("compare",)): said, no = self.go(*a); self.assertTrue(no); self.assertIn("not part of this copy", said)
        (self.here / "one/SKILL.md").write_text("x"); self.assertTrue(self.go()[1])
    def test_one_without_a_commit_says_so(self):
        self.go("take", "one", str(self.there), "none"); self.assertIn("one has no commit yet", self.go()[0]); self.assertIn("nothing to compare with", self.go("compare")[0])

class Parts(unittest.TestCase):
    def test_what_is_put_together_is_never_changed_by_hand_and_a_client_may_lack_a_part(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t); shutil.copytree(REPO / "clients", t / "clients"); (t / "site").mkdir(); go = lambda *a: subprocess.run([sys.executable, t / "clients/build.py", *a], capture_output=True, text=True)
            for n in ("connect.sh", "skill.md"): shutil.copy(REPO / "site" / n, t / "site" / n)
            self.assertEqual(go("check").returncode, 0); whole = (t / "site/connect.sh").read_text(); self.assertNotIn("{{CLIENTS}}", whole + (t / "site/skill.md").read_text())
            (t / "site/connect.sh").write_text(whole + "# by hand\n"); r = go("check"); self.assertEqual(r.returncode, 1); self.assertIn("site/connect.sh: written by hand", r.stderr); self.assertNotIn("skill.md", r.stderr)
            self.assertEqual(go().stdout, "site/connect.sh\n"); self.assertEqual((t / "site/connect.sh").read_text(), whole)
            table = t / "clients/clients.toml"; table.write_text(table.read_text() + "\n[another]\n"); self.assertEqual(go("check").returncode, 0); (t / "clients/another").mkdir(); (t / "clients/another/setup.md").write_text("Another one.\n"); go(); self.assertIn("Another one.\n", (t / "site/skill.md").read_text()); self.assertEqual((t / "site/connect.sh").read_text(), whole)

class Plugin(unittest.TestCase):
    def test_nothing_in_it_runs_by_itself(self):
        """Both clients start hooks, monitors and servers by the name of the file or by a key in plugin.json."""
        top = {f.name for f in (REPO / "skills").iterdir()} - {".DS_Store"}; self.assertEqual(top, {".claude-plugin", ".codex-plugin", "skills", "style", "sources.json"}); a, b = (json.loads((REPO / f"skills/.{k}-plugin/plugin.json").read_text()) for k in ("claude", "codex")); self.assertEqual({**a, "skills": "./skills/"}, b); self.assertEqual(set(a), {"name", "version", "description", "license"})
        self.assertIn(("musagetes-skills", "./skills", a["description"]), [(p["name"], p["source"], p["description"]) for p in json.loads((REPO / ".claude-plugin/marketplace.json").read_text())["plugins"]])
        for f in (REPO / "skills/skills").glob("*/SKILL.md"): head = f.read_text().split("---")[1]; self.assertEqual(re.search(r"(?m)^name: (.+)$", head)[1], f.parent.name); self.assertNotRegex(head, r"(?m)^(hooks|allowed-tools|mcp)")
    def test_the_form_loads_nothing_and_its_example_is_filled(self):
        for n in ("report.html", "example.html"): t = (REPO / "skills/style" / n).read_text(); self.assertNotRegex(t, r"<script|@import|<link|(?:src|href)=[\"'](?!data:|#)|url\((?!data:)"); self.assertEqual("{{" in t, n == "report.html")
        style = lambda n: re.search(r"<style>.*?</style>", (REPO / "skills/style" / n).read_text(), re.S)[0]; self.assertEqual(style("report.html"), style("example.html"))
