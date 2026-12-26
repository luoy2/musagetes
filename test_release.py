"""./release on a small repository of its own, with an origin; the checks and the live service are played. Run with .venv/bin/python -m unittest test_release"""
import contextlib, importlib.machinery, importlib.util, io, os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock
HERE = Path(__file__).resolve().parent
class Release(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.t = Path(t.name).resolve(); self.m, self.w = self.t / "main", self.t / "work"
        l = importlib.machinery.SourceFileLoader("release_", str(HERE / "release")); s = importlib.util.spec_from_loader("release_", l); self.r = r = importlib.util.module_from_spec(s); l.exec_module(r)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.t / "origin"], check=True); subprocess.run(["git", "init", "-q", "-b", "main", self.m], check=True)
        for k, v in (("user.name", "t"), ("user.email", "t@example.com")): self.git("config", k, v)
        self.put(self.m, "web.py", "1"); self.put(self.m, "README.md", "1"); (self.m / "hooks").mkdir(); shutil.copy2(HERE / "hooks/pre-push", self.m / "hooks"); shutil.copy2(HERE / "release", self.m); e = mock.patch.dict(os.environ, {"MUSAGETES_RELEASE": str(self.t / "kept")}); e.start(); self.addCleanup(e.stop); self.git("add", "."); self.git("commit", "-qm", "one")
        self.git("remote", "add", "origin", str(self.t / "origin")); self.git("push", "-q", "origin", "main"); self.git("config", "core.hooksPath", "hooks"); self.git("worktree", "add", "-qb", "work", str(self.w)); self.began = []; self.asked = {"/health": 200, "/api/nothing-here": 404}; self.count = [0, 5, 5, 5, 5]; self.checks = []
        def run(what, **kw):
            if what[0] == "git": return REAL(what, **kw)
            self.checks.append(what); return mock.Mock(returncode=self.bad)
        self.bad = 0
        home = self.t / "home"; (home / ".local/state/musagetes").mkdir(parents=True); (home / ".local/state/musagetes/serve.log").write_text("before\n"); self.log = home / ".local/state/musagetes/serve.log"
        for a in ((r, "HERE", self.m), (r, "KEPT", self.t / "kept"), (r, "SEEN", self.t / "kept/checked"), (r, "POST", self.t / "kept/post.json"), (r, "counts", lambda: list(self.count)), (r, "ask", lambda p: self.asked[p]), (r, "known", lambda: self.there_is), (r, "begin", lambda: self.began.append(self.git("rev-parse", "main")) or self.up), (r.subprocess, "run", run), (r.time, "sleep", lambda s: None), (r.Path, "home", lambda: home)): p = mock.patch.object(*a); p.start(); self.addCleanup(p.stop)
        self.up = self.there_is = True
    def git(self, *a, at=None, ok=True): x = REAL(["git", *a], cwd=at or self.m, capture_output=True, text=True); self.assertTrue(not ok or not x.returncode, x.stderr); return x.stdout.strip() if ok else x
    def put(self, at, f, text): (at / f).write_text(text)
    def work(self, f="web.py", text="2"): self.put(self.w, f, text); self.git("commit", "-qam", f + text, "-m", "Capability: ask, live", "-m", "Co-Authored-By: Somebody <s@example.org>", at=self.w)
    def go(self, *a):
        """What it says, and whether it stopped."""
        o = io.StringIO()
        try:
            with contextlib.redirect_stdout(o): self.r.main(list(a))
        except SystemExit as e: return o.getvalue() + str(e.code), True
        return o.getvalue(), False
    def heavy(self): return [c for c in self.checks if "history" not in c]
    def there(self): return REAL(["git", "rev-parse", "main"], cwd=self.t / "origin", capture_output=True, text=True).stdout.strip()
    def test_a_service_launchd_does_not_know_is_found_before_anything_is_merged(self):
        self.work(); self.there_is = False; was = self.git("rev-parse", "main"); said, stopped = self.go("work", "two"); self.assertTrue(stopped); self.assertIn("service", said); self.assertEqual((self.git("rev-parse", "main"), self.began, self.checks), (was, [], []))
    def test_the_service_has_the_name_of_the_configuration(self):
        f = self.t / "config.json"; f.write_text('{"service": "org.example.mine"}')
        with mock.patch.dict(sys.modules), mock.patch.dict(os.environ, {"MUSAGETES_CONFIG": str(f)}), mock.patch.object(sys, "path", [str(HERE), *sys.path]):
            os.environ.pop("MUSAGETES_LABEL", None); sys.modules.pop("config", None); self.assertEqual(self.r.service(), f"gui/{os.getuid()}/org.example.mine")
    def test_what_passed_goes_live_and_is_pushed(self):
        self.work(); said, stopped = self.go("work", "two"); self.assertFalse(stopped, said); self.assertEqual((self.there(), (self.m / "web.py").read_text(), len(self.began)), (self.git("rev-parse", "main"), "2", 1)); self.assertIn("ask、live", said); self.assertEqual(len(self.checks), 5)
        self.assertIn("Merge work: two", self.git("log", "-1", "--format=%s"))
    def test_other_words_after_the_check_are_read_and_nothing_else_is_done_again(self):
        """The files are the same ones then, and they are what `checked` knows."""
        shutil.copy2(HERE / "capabilities.py", self.m); self.put(self.m, "capabilities.toml", '[ask]\nname = "问"\nstate = "live"\n\n[live]\nname = "听"\nstate = "live"\n'); self.git("add", "."); self.git("commit", "-qm", "the table"); self.git("push", "-q", "--no-verify", "origin", "main"); self.git("merge", "-q", "main", at=self.w); self.work()
        real, words = self.r.subprocess.run, lambda *a: self.git("commit", "-q", "--amend", *(x for p in a for x in ("-m", p)), at=self.w)
        with mock.patch.object(self.r.subprocess, "run", lambda what, **kw: REAL(what, capture_output=True, **kw) if "history" in what else real(what, **kw)), mock.patch.object(self.r, "HERE", self.w):
            self.assertIn("全部通过", self.go("check")[0]); n, files = len(self.checks), self.git("rev-parse", "HEAD^{tree}", at=self.w); was = self.there(); self.assertEqual(n, 4)
            for w in (("web",), ("web", "Capability: nonsense")): words(*w); said, stopped = self.go("check"); self.assertTrue(stopped, w); self.assertIn("history", said); self.assertTrue(self.go("work", "x")[1], w)
            self.assertEqual((self.there(), self.began, self.git("rev-parse", "HEAD^{tree}", at=self.w)), (was, [], files)); words("web", "Capability: ask"); said, stopped = self.go("check"); self.assertFalse(stopped, said); self.assertIn("查过了", said); self.assertEqual(len(self.checks), n)
    def test_a_branch_that_moves_while_we_wait_stays_out(self):
        """The person is busy, and meanwhile somebody commits: that commit was never checked. Other words alone count too."""
        for n, how in enumerate((("--amend", "-m", "other words"), ("-a", "-m", "one more"))):                 # both name an ability: only the number of the commit is what is wrong
            with self.subTest(how[0]):
                self.work(text=f"checked {n}"); was, began, asked = (self.there(), self.git("rev-parse", "main")), len(self.began), []
                def busy():
                    asked.append(1)
                    if len(asked) == 2: how[0] == "-a" and self.put(self.w, "web.py", "not checked"); self.git("commit", "-q", *how, "-m", "Capability: ask", at=self.w)
                    return [int(len(asked) == 1), 5, 5, 5, 5]
                with mock.patch.object(self.r, "counts", busy): said, stopped = self.go("work", "x")
                self.assertTrue(stopped, said); self.assertIn("work 在这期间变了", said); self.assertEqual(((self.there(), self.git("rev-parse", "main")), len(self.began)), (was, began))
                self.assertFalse(self.go("work", "again")[1]); self.assertEqual(self.there(), self.git("rev-parse", "main")); self.git("merge", "-q", "main", at=self.w)
    def test_packages_nobody_checked_are_not_put_in(self):
        """They are read from the folder of the branch: changed while we wait, nothing is put in; changed while they are put in, the earlier ones come back."""
        self.put(self.w, "requirements.lock", "b==1"); self.git("add", "requirements.lock", at=self.w); self.work(); was, went = (self.there(), self.git("rev-parse", "main")), []; asked = []
        def busy():
            asked.append(1)
            if len(asked) == 2: self.put(self.w, "requirements.lock", "b==2")
            return [int(len(asked) == 1), 5, 5, 5, 5]
        def packages(m, at): went.append(at); at == self.w and self.git("commit", "-q", "--amend", "-m", "other words", "-m", "Capability: ask", at=self.w); return True
        with mock.patch.object(self.r, "packages", packages):
            with mock.patch.object(self.r, "counts", busy): self.assertIn("work 在这期间变了", self.go("work", "x")[0])
            self.assertEqual(went, []); self.git("checkout", "-q", "--", "requirements.lock", at=self.w); self.assertIn("work 在这期间变了", self.go("work", "x")[0])
        self.assertEqual((went, (self.there(), self.git("rev-parse", "main")), self.began), ([self.w, self.m], was, []))
    def test_a_branch_that_is_gone_has_moved_too(self):
        """Another name, or no folder any more, while the packages are put in. The earlier ones come back, and if they do not, it says so."""
        self.put(self.w, "requirements.lock", "b==1"); self.git("add", "requirements.lock", at=self.w); self.work(); was, away = (self.there(), self.git("rev-parse", "main")), self.t / "away"
        for what, go, home in (("name", lambda: self.git("branch", "-m", "work", "else"), lambda: self.git("branch", "-m", "else", "work")), ("folder", lambda: self.w.rename(away), lambda: away.rename(self.w))):
            for fine in (True, False):
                with self.subTest(what, fine=fine):
                    went = []
                    def packages(m, at): went.append(at); at == self.w and go(); return at == self.w or fine
                    with mock.patch.object(self.r, "packages", packages): said, stopped = self.go("work", "x")
                    home(); self.assertTrue(stopped); self.assertIn("work 在这期间变了", said); self.assertEqual("没装回去" in said, not fine); self.assertEqual((went, (self.there(), self.git("rev-parse", "main")), self.began), ([self.w, self.m], was, []))
    def test_what_did_not_pass_stays_where_it_is(self):
        self.work(); self.bad = 1; was = self.there(); said, stopped = self.go("work", "two"); self.assertTrue(stopped); self.assertEqual((self.there(), self.git("rev-parse", "main"), self.began), (was, was, []))
        self.git("merge", "-q", "--no-ff", "-m", "by hand", "work"); r = self.git("push", "origin", "main", ok=False); self.assertNotEqual(r.returncode, 0); self.assertIn("没查过", r.stderr); self.assertEqual(self.there(), was); self.assertEqual(self.git("push", "origin", "work", ok=False).returncode, 0)                           # another branch is nobody's business
    def private(self):
        """From now on this is the copy that has private/, with a branch from before it."""
        self.git("branch", "before"); (self.m / "private").mkdir(); self.put(self.m, "private/repository", "somebody/theirs\n"); self.git("add", "private"); self.git("commit", "-qm", "private"); self.git("branch", "after")
    def test_what_is_private_goes_to_one_repository_only(self):
        self.private(); there = lambda: REAL(["git", "for-each-ref", "--format=%(refname:short)"], cwd=self.t / "origin", capture_output=True, text=True).stdout.split()
        self.git("tag", "-am", "x", "v1", "before"); self.git("rm", "-rq", "private"); self.git("commit", "-qm", "gone"); self.git("branch", "gone"); self.git("checkout", "-q", "after"); self.git("remote", "add", "other", str(self.t / "origin")); self.git("config", f"url.{self.t}/.insteadOf", "https://github.com/somebody/theirs/")
        for to in ("origin", "other", str(self.t / "origin"), "https://github.com/somebody/theirs/origin"):
            for what in ("after", "before", "gone", "v1", "after~1:refs/heads/x", "HEAD:refs/heads/x"):
                with self.subTest(to=to, what=what): r = self.git("push", to, what, ok=False); self.assertNotEqual(r.returncode, 0); self.assertIn("private/", r.stderr); self.assertIn("somebody/theirs", r.stderr)
        for at in ("gone", "before"):                                           # they stand on a branch that does not have the file, or never had
            with self.subTest(at): self.git("checkout", "-q", at); r = self.git("push", "origin", at, ok=False); self.assertNotEqual(r.returncode, 0); self.assertIn("没有这个文件", r.stderr)
        self.assertEqual(there(), ["main"])
    def test_what_is_private_can_go_home(self):
        self.private(); sha = self.git("rev-parse", "after"); G = "github.com"
        def push(url):
            with mock.patch.object(sys, "stdin", io.StringIO(f"refs/heads/after {sha} refs/heads/after {'0' * 40}\n")): return self.go("push", "origin", url)
        for url in ("https://github.com/somebody/theirs.git", "https://github.com/Somebody/Theirs/", f"https://x:secret@{G}/somebody/theirs", f"git@{G}:somebody/theirs.git", f"ssh://git@{G}/somebody/theirs.git", f"ssh://git@ssh.{G}:443/somebody/theirs.git"):
            with self.subTest(url): self.assertEqual(push(url), ("", False))
        for url in ("https://github.com/somebody/their", "https://github.com/somebody/theirs-open.git", "https://github.com/else/theirs.git", "https://github.com.example.org/somebody/theirs.git", "https://example.org/github.com/somebody/theirs", "http://github.com/somebody/theirs", f"https://x:secret@{G}/somebody/open.git", ""):
            with self.subTest(url): said, stopped = push(url); self.assertTrue(stopped); self.assertIn("没有推", said); self.assertNotIn("secret", said)
    def test_a_branch_can_be_deleted_there(self):
        self.git("push", "-q", "origin", "main:old"); self.private(); self.git("push", "-q", "origin", ":old"); self.assertNotIn("old", self.git("ls-remote", "origin"))
    def test_the_public_copy_goes_where_it_likes(self):
        (self.w / "private").mkdir(); self.put(self.w, "private/notes.md", "their own"); self.git("add", "private", at=self.w); self.work(); self.git("push", "-q", "origin", "work", at=self.w); self.assertIn("refs/heads/work", self.git("ls-remote", "origin"))
    def test_a_version_that_does_not_stand_is_taken_back(self):
        for wrong in ("up", "log", "way", "less"):
            with self.subTest(wrong):
                self.work(text=wrong); was = self.there(); n = len(self.began); self.up, self.asked["/api/nothing-here"] = wrong != "up", 200 if wrong == "way" else 404; counts = iter([[0, 5, 5, 5, 5], [0, 5, 4, 5, 5]])
                with mock.patch.object(self.r, "counts", lambda: next(counts) if wrong == "less" else [0, 5, 5, 5, 5]), mock.patch.object(self.r, "begin", lambda b=self.r.begin: (b(), wrong == "log" and self.log.open("a").write("Traceback (most recent call last)\n"))[0]): said, stopped = self.go("work", "x")
                self.assertTrue(stopped); self.assertIn("已退回上一版", said); self.assertEqual("上一版的服务也没有起来" in said, wrong == "up"); self.assertEqual((self.there(), self.git("rev-parse", "main"), len(self.began)), (was, was, n + 2))
        self.up = True; self.asked["/api/nothing-here"] = 404
        with mock.patch.object(self.r, "begin", lambda b=self.r.begin: (b(), self.log.open("a").write("2026-12-25T11:40:11-0500 HEAD / 501\n"))[0]): self.assertFalse(self.go("work", "at last")[1])          # somebody knocked in a way the service does not know
    def test_what_it_is_built_on_is_there_before_it_starts(self):
        """And the earlier version gets its own back."""
        self.put(self.w, "requirements.lock", "b==1"); self.git("add", "requirements.lock", at=self.w); self.work(); installed = lambda: [str(c[-1]) for c in self.checks if "pip" in c]; was = self.git("rev-parse", "main")
        with mock.patch.object(self.r, "packages", lambda m, at: False): self.assertIn("没装上", self.go("work", "x")[0])
        self.assertEqual((self.git("rev-parse", "main"), self.began), (was, [])); self.up = False; self.assertIn("已退回", self.go("work", "x")[0]); self.assertEqual(installed(), [str(self.w / "requirements.lock"), str(self.m / "requirements.lock")])
        self.up = True; self.assertFalse(self.go("work", "x")[1]); self.assertEqual(len(installed()), 3); self.git("merge", "-q", "main", at=self.w); self.work(text="3"); self.go("work", "y"); self.assertEqual(len(installed()), 3)
    def test_without_its_own_packages_the_earlier_version_is_not_started(self):
        self.put(self.w, "requirements.lock", "b==1"); self.git("add", "requirements.lock", at=self.w); self.work(); was, self.up = self.there(), False; real = self.r.subprocess.run
        def broken(what, **kw):
            if "pip" in what and what[-1].parent == self.m: raise FileNotFoundError("uv")
            return real(what, **kw)
        with mock.patch.object(self.r.subprocess, "run", broken): said, stopped = self.go("work", "x")
        self.assertTrue(stopped); self.assertIn("没装回去", said); self.assertIn("没有再重启", said); self.assertEqual((self.there(), self.git("rev-parse", "main"), len(self.began)), (was, was, 1))
    def test_what_somebody_else_commits_meanwhile_is_kept(self):
        self.put(self.w, "requirements.lock", "b==1"); self.git("add", "requirements.lock", at=self.w); self.work(); went = []
        def other(text): self.put(self.m, "web.py", text); self.git("commit", "-qam", text); return self.git("rev-parse", "main")
        def packages(m, at): went.append(at); at == self.w and other("theirs"); return True
        with mock.patch.object(self.r, "packages", packages): self.assertIn("什么都没动", self.go("work", "x")[0])
        self.assertEqual((went, self.began, (self.m / "web.py").read_text(), self.git("status", "--porcelain", "-uno")), ([self.w, self.m], [], "theirs", ""))
        self.git("merge", "-q", "-X", "ours", "main", at=self.w); there = []
        with mock.patch.object(self.r, "packages", lambda m, at: True), mock.patch.object(self.r, "begin", lambda: bool(there.append(other("later")))): said = self.go("work", "x")[0]
        self.assertIn("没有自动退回", said); self.assertEqual((len(there), self.git("rev-parse", "main")), (1, there[0]))
        self.git("merge", "-q", "-X", "ours", "main", at=self.w); self.work(text="4"); (self.m / "hooks/commit-msg").write_text("#!/bin/sh\nexit 1\n"); (self.m / "hooks/commit-msg").chmod(0o755); (self.m / ".git/info/exclude").write_text("hooks/commit-msg\n"); was = self.git("rev-parse", "main"); went.clear()
        with mock.patch.object(self.r, "packages", lambda m, at: went.append(at) or True): self.assertIn("合并没成", self.go("work", "x")[0])
        self.assertEqual((self.git("rev-parse", "main"), self.git("status", "--porcelain")), (was, ""))
    def test_a_codex_that_hangs_holds_nothing_up(self):
        (self.w / "plugin").mkdir(); self.put(self.w, "plugin/SKILL.md", "1"); self.git("add", "plugin/SKILL.md", at=self.w); self.work(); run = self.r.subprocess.run
        def hangs(what, **kw):
            if what[0] != "codex": return run(what, **kw)
            self.assertEqual(self.there(), self.git("rev-parse", "main")); raise subprocess.TimeoutExpired(what, kw["timeout"])          # it is all done by then
        with mock.patch.object(self.r.subprocess, "run", hangs): said, stopped = self.go("work", "x")
        self.assertFalse(stopped); self.assertIn("手动跑", said)
    def test_a_plugin_that_changed_has_a_higher_number(self):
        def plugin(at, d, n, text, *kinds):
            for k in kinds: (at / d / f".{k}-plugin").mkdir(parents=True, exist_ok=True); (at / d / f".{k}-plugin/plugin.json").write_text(f'{{"version": "{n}"}}')
            (at / d / "SKILL.md").write_text(text); self.git("add", d, at=at); self.git("commit", "-qm", f"{d} {n} {text}", at=at)
        both = ("claude", "codex"); plugin(self.m, "plugin", "0.9.0", "1", *both); plugin(self.m, "connect", "0.1.0", "1", "claude"); self.git("push", "-q", "--no-verify", "origin", "main"); self.git("merge", "-q", "main", at=self.w)
        self.work(); self.assertFalse(self.go("work", "nothing of the plugins")[1]); self.git("merge", "-q", "main", at=self.w); n, was = len(self.checks), self.git("rev-parse", "main")
        for number, kinds, named in (("0.9.0", both, both), ("0.8.9", both, both), ("0.10.0", ("claude",), ("codex",))):
            with self.subTest(number):
                plugin(self.w, "plugin", number, "2" + number, *kinds); said, stopped = self.go("work", "x"); self.assertTrue(stopped); self.assertIn("main 现在是 0.9.0", said); self.assertEqual([k for k in both if f"plugin/.{k}-plugin" in said], list(named)); self.assertNotIn("connect/", said)
        self.assertEqual((len(self.checks), self.git("rev-parse", "main")), (n, was)); plugin(self.w, "plugin", "0.10.0", "3", *both); self.assertFalse(self.go("work", "x")[1])
        self.git("merge", "-q", "main", at=self.w); plugin(self.w, "connect", "0.1.0", "2", "claude"); self.assertIn("connect/.claude-plugin", self.go("work", "x")[0]); plugin(self.w, "connect", "0.1.1", "2", "claude"); self.assertFalse(self.go("work", "x")[1])
        # the part for Codex counts by itself: Codex asks its person again after every change in it, so it does not get a new number because of the other
        plugin(self.m, "connect/codex", "0.1.0", "1", "codex"); self.git("push", "-q", "--no-verify", "origin", "main"); self.git("merge", "-q", "main", at=self.w); plugin(self.w, "connect", "0.1.2", "3", "claude"); self.assertFalse(self.go("work", "x")[1])
        self.git("merge", "-q", "main", at=self.w); plugin(self.w, "connect/codex", "0.1.0", "2", "codex"); said = self.go("work", "x")[0]; self.assertIn("connect/codex/.codex-plugin", said); self.assertNotIn("connect/.claude-plugin", said)
    def test_it_waits_while_the_person_is_at_it(self):
        self.work(); self.count[0] = 1; said, stopped = self.go("work", "two"); self.assertTrue(stopped); self.assertEqual(self.began, []); self.count[0] = 0; n = len(self.heavy()); self.assertFalse(self.go("work", "two")[1]); self.assertEqual(len(self.heavy()), n)          # what was checked is not checked again
    def test_only_what_was_checked_goes_live(self):
        self.work(); self.put(self.m, "web.py", "other"); self.assertIn("没提交", self.go("work", "x")[0]); self.git("commit", "-qam", "other"); self.assertIn("没有最新的 main", self.go("work", "x")[0]); self.assertEqual((self.checks, self.began), ([], []))
    def test_words_alone_need_no_new_check(self):
        self.work(); self.go("work", "two"); n = len(self.heavy()); self.git("merge", "-q", "main", at=self.w); self.work("README.md"); self.assertFalse(self.go("work", "words")[1]); self.assertEqual((len(self.heavy()), self.there()), (n, self.git("rev-parse", "main")))
        self.git("merge", "-q", "main", at=self.w); self.work("web.py", "3"); self.go("work", "three"); self.assertGreater(len(self.heavy()), n)
    def test_the_test_afterwards_can_be_off_and_comes_back(self):
        self.work(); self.go("post", "off", "8h"); self.assertIn("自己恢复", self.go("work", "two")[0]); self.git("merge", "-q", "main", at=self.w); self.work(text="3"); self.assertIn("攒着", self.go("work", "three")[0]); now = time.time()
        with mock.patch.object(self.r.time, "time", lambda: now + 9 * 3600): said = self.go("post")[0]; self.assertIn("work: two", said); self.assertIn("work: three", said); self.assertIn("动过的能力：ask、live\n", said)
        (self.t / "report.html").write_text("x"); self.assertIn("没有还没看过", self.go("post", "done", str(self.t / "report.html"))[0]); self.assertTrue(self.go("post", "off", "30d")[1]); self.git("merge", "-q", "main", at=self.w); self.work(text="4"); self.go("post", "off", "1h"); self.go("work", "four"); self.git("merge", "-q", "main", at=self.w); self.work(text="5"); self.go("work", "five")
        with mock.patch.object(self.r.time, "time", lambda: now + 9 * 3600): said = self.go("post")[0]; self.assertIn("four", said); self.assertIn("five", said); self.assertNotIn("three", said)
REAL = subprocess.run
