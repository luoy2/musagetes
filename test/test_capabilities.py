"""The table of what the product can do holds, and nothing gets past it. Run in test/ with ../.venv/bin/python -m unittest test_capabilities"""
import os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from here import REPO
import capabilities
class Table(unittest.TestCase):
    def test_the_program_is_what_the_table_says(self): self.assertEqual(capabilities.faults(), [])
    def test_only_what_is_entered_exists(self):
        for m, p, e in (("GET", "/", "GET /"), ("POST", "/api/talk/x/end", "POST /api/talk/*/end"), ("POST", "/api/talk/x/3", "POST /api/talk/*/*"), ("GET", "/api/undo/x", None), ("POST", "/api/new/x", None), ("GET", "/t/", None), ("GET", "/report/a/b", None)):
            with self.subTest(p): self.assertEqual(capabilities.route(m, p), e)
class Check(unittest.TestCase):
    def test_every_test_there_is_is_run_by_the_check(self):
        """check.sh looks for this itself, and then runs nothing at all. Here it is seen by whoever runs only what stands near their change."""
        s = (REPO / "tools/check.sh").read_text(); part = s[s.index("\nalone=$(awk"):s.index("\n# Twelve at a time")]
        for how in ("quick", ""): r = subprocess.run(["/bin/sh", "-c", part, "tools/check.sh", how], cwd=REPO, capture_output=True, text=True); self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""), how or "all of it")
class Hooks(unittest.TestCase):
    """In a copy of the repository, with the real hooks."""
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.d = Path(t.name)
        for f in subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=REPO, capture_output=True, text=True).stdout.split("\n") if (REPO / ".git").exists() else [str(p.relative_to(REPO)) for p in REPO.rglob("*") if not {".venv", "node_modules", "__pycache__"} & set(p.parts)]:
            if f and (REPO / f).is_file() and not f.startswith(("database/proof", "docs", "monitor")): (self.d / f).parent.mkdir(parents=True, exist_ok=True); shutil.copy(REPO / f, self.d / f)
        self.git("init", "-q"); self.git("config", "maintenance.auto", "false"); self.git("config", "user.email", "t@example.com"); self.git("config", "user.name", "t"); self.git("add", "-A"); self.git("commit", "-qm", "start"); self.start = self.git("rev-parse", "HEAD").stdout.strip(); self.git("config", "core.hooksPath", "hooks")
    def git(self, *a): return subprocess.run(["git", *a], cwd=self.d, capture_output=True, text=True, env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
    def put(self, f, old, new): p = self.d / f; s = p.read_text(); self.assertEqual(s.count(old), 1, (f, old)); p.write_text(s.replace(old, new)); self.git("add", f)
    def commit(self, text="Something\n\nCapability: ask", *more): r = self.git("commit", "-m", text, *more); return "" if not r.returncode else r.stderr
    def test_a_way_in_that_is_not_entered_is_refused(self):
        for f, old, new, way in (("web/app.html", " case 'exit':", " case 'fly':break\n case 'exit':", "button fly"), ("server/client.py", 's.add_parser("serve");', 's.add_parser("serve"); s.add_parser("fly");', "command fly"),
                ("web/app.html", "app.onclick=", "app.onpaste=e=>0\napp.onclick=", "on app paste"), ("server/clock.py", "        safely(tidy);", "        safely(fly); safely(tidy);", "timer fly"), ("web/probe.js", "  const say = ", "  const fly = { type: 'fly' }\n  const say = ", "report fly"),
                ("server/web.py", '        if p == ["api", "home"]:', '        if p == ["api", "fly"]: return self.send(200, {})\n        if p == ["api", "home"]:', "「fly」")):
            with self.subTest(way): self.put(f, old, new); self.assertIn(way, self.commit()); self.git("reset", "-q", "--hard")
    def test_first_the_table_then_the_code(self):
        row = '[fly]\nname = "飞"\nstate = "planned"\nplanned = ["button fly"]\n\n[send]\n'; code = ("web/app.html", " case 'exit':", " case 'fly':break\n case 'exit':")
        self.put("server/capabilities.toml", "[send]\n", row); self.put(*code); self.assertIn("同一个提交", self.commit()); self.git("reset", "-q", "--hard")
        self.put("server/capabilities.toml", "[send]\n", row.replace('"planned"\nplanned', '"live"\nentries')); self.assertIn("planned", self.commit()); self.git("reset", "-q", "--hard")
        self.put("server/capabilities.toml", "[send]\n", row); self.assertEqual(self.commit("A row"), ""); self.put(*code); self.assertEqual(self.commit("A button\n\nCapability: fly"), "")
        run = lambda *a: subprocess.run([sys.executable, "server/capabilities.py", *a], cwd=self.d, capture_output=True, text=True).stderr
        self.assertEqual(run("history", self.start), ""); self.assertIn("button fly 已经做了", run("--release"))
        self.put("server/capabilities.toml", 'state = "planned"\nplanned = ["button fly"]', 'state = "live"\nentries = ["button fly"]'); self.assertIn("没有一条业务链", self.commit("Live")); self.put("server/capabilities.toml", '["send", ', '["send", "fly", '); self.assertEqual(self.commit("Live"), ""); self.assertNotIn("fly", run("--release"))
    def test_a_message_says_which_ability_it_touches(self):
        self.put("web/app.html", "app.onclick=", "\napp.onclick="); self.assertIn("Capability:", self.commit("Tidy")); self.assertIn("fly", self.commit("Tidy\n\nCapability: ask, fly")); self.assertEqual(self.commit("Tidy\n\nCapability: none"), "")
        (self.d / "README.md").write_text("x"); self.git("add", "README.md"); self.assertEqual(self.commit("Words"), "")
    def test_new_words_for_a_commit_are_looked_at_too(self):
        """`--amend` with nothing staged: engineering.start once went through that way, and only the release found it."""
        self.put("web/app.html", "app.onclick=", "\napp.onclick="); self.assertEqual(self.commit("Tidy\n\nCapability: ask"), "")
        for name in ("engineering.start", "ask, fly"): self.assertIn(name.split(", ")[-1], self.commit(f"Tidy\n\nCapability: {name}", "--amend"))
        self.assertEqual(self.commit("Tidier\n\nCapability: ask, send", "--amend"), ""); self.assertIn("Capability: ask, send", self.git("log", "-1", "--format=%B").stdout)
    def test_what_went_round_the_hooks_is_found_later(self):
        self.put("web/app.html", "app.onclick=", "\napp.onclick="); self.assertEqual(self.commit("Tidy", "--no-verify"), "")
        self.assertIn("Capability", subprocess.run([sys.executable, "server/capabilities.py", "history", self.start], cwd=self.d, capture_output=True, text=True).stderr)
    def test_what_a_person_does_in_a_merge_counts_and_the_merge_itself_does_not(self):
        run = lambda *x: subprocess.run([sys.executable, "server/capabilities.py", *x], cwd=self.d, capture_output=True, text=True).stderr; main = self.git("branch", "--show-current").stdout.strip()
        def two(n, line):
            self.git("checkout", "-qb", f"a{n}"); self.put("server/capabilities.toml", "[send]\n", f'[fly{n}]\nname = "飞"\nstate = "planned"\nplanned = ["button fly{n}"]\n\n[send]\n'); self.assertEqual(self.commit("A row"), ""); self.put("web/app.html", " case 'exit':", f" case 'fly{n}':break\n case 'exit':")
            (self.d / "README.md").write_text(f"a{n}"); self.git("add", "README.md"); self.assertEqual(self.commit(f"A button\n\nCapability: fly{n}"), ""); self.git("checkout", "-q", main); self.put("web/app.html", *line); self.assertEqual(self.commit("A line\n\nCapability: none"), "")
        two(1, ("app.onclick=", "\napp.onclick=")); r = self.git("merge", "--no-ff", "-m", "Merge a1", "a1"); self.assertEqual((r.returncode, run("history", self.start)), (0, ""), r.stderr)          # both sides changed app.html, and git put them together
        two(2, ("app.onkeydown=", "\napp.onkeydown=")); (self.d / "README.md").write_text("b"); self.git("add", "README.md"); self.commit("Words"); self.assertTrue(self.git("merge", "a2").returncode); (self.d / "README.md").write_text("ab"); self.git("add", "README.md"); self.put("web/app.html", "app.onclick=", "\n\napp.onclick=")
        self.put("server/capabilities.toml", "[send]\n", '[fly3]\nname = "飞"\nstate = "planned"\nplanned = ["button fly3"]\n\n[send]\n'); e = self.commit("Merge a2\n\nCapability: fly3"); self.assertIn("登记：fly3、button fly3；", e); self.put("server/capabilities.toml", '[fly3]\nname = "飞"\nstate = "planned"\nplanned = ["button fly3"]\n\n', "")     # what the other side had entered is not new
        self.assertIn("Capability:", self.commit("Merge a2")); self.assertEqual(self.commit("Merge a2", "--no-verify"), ""); self.assertIn("Capability", run("history", self.start))
    def test_what_is_entered_but_gone_is_refused(self):
        self.put("web/app.html", " case 'exit':", " case 'exits':"); e = self.commit(); self.assertIn("button exits", e); self.assertIn("「button exit」，代码里已经没有了", e)
    def test_an_ability_whose_test_does_not_go_through_every_way_in_is_named(self):
        f = self.d / "went"; f.write_text("\n".join(x for x in capabilities.ways() if x != "button share")); r = subprocess.run([sys.executable, "server/capabilities.py", "ran", str(f)], cwd=self.d, capture_output=True, text=True)
        self.assertEqual(r.stderr, "能力表：[share] 没有一条测试真的走过「button share」。\n")
if __name__ == "__main__": unittest.main()
