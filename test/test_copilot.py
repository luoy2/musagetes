"""GitHub Copilot: what site/connect.sh does for it, the program that wakes its sessions, and the real one from nothing to the answer.
In `Wait` and `Connect` Copilot and the service are played. `Real` opens the real Copilot in Rex, as test_agents does with Claude Code and Codex, with a model that is played and no account.
Not every computer has it, so check.sh runs that class only where MUSAGETES_COPILOT names the program, and says so where it does not. Run in test/ with
  MUSAGETES_COPILOT=/path/to/copilot ../.venv/bin/python -m unittest test_copilot"""
import json, os, re, shutil, signal, subprocess, sys, tempfile, time, tomllib, unittest, uuid
from pathlib import Path
from here import REPO
from unittest import mock
import test_agents as A
WAIT = tomllib.loads((REPO / "clients/clients.toml").read_text())["copilot"]["waits"]; SHELLS = [s for s in ("/bin/sh", "/bin/dash", "/bin/bash") if Path(s).exists()]
class Service(A.C.Quiet):
    """The service and its site: the card, and to whoever asks for an answer what `says` holds."""
    def do_GET(self):
        s = self.server
        if self.path == "/card.md": return self.say(200, (REPO / "site/card.md").read_text().replace("{{SITE}}", s.at).replace("{{API}}", s.at))
        s.came.append(self.path); x = s.says; x(self) if callable(x) else self.say(*x) if isinstance(x, tuple) else self.say(200, x)
class Bench(unittest.TestCase):
    def setUp(self):
        self.at = Path(tempfile.mkdtemp(prefix="mgp.", dir="/tmp")).resolve(); self.addCleanup(shutil.rmtree, self.at, True); self.bin = self.at / "bin"; self.bin.mkdir()
        self.service = Service.begin(came=[], says="wait 1"); self.addCleanup(self.service.server_close); self.addCleanup(self.service.shutdown); self.env = {"HOME": str(self.at), "PATH": f"{self.bin}:/usr/bin:/bin"}
    def put(self, name, text): f = self.bin / name; f.write_text(f"#!/bin/sh\n{text}\n"); f.chmod(0o755)
    def filled(self, f): return (REPO / f).read_text().replace("{{SITE}}", self.service.at).replace("{{API}}", self.service.at)
    def until(self, f, s=12):
        end = time.time() + s
        while not (x := f()) and time.time() < end: time.sleep(.05)
        self.assertTrue(x, self.service.came[-5:]); return x

class Wait(Bench):
    """clients/copilot/wait.sh, begun as Copilot begins it: by its path, and with the number of the session in its environment."""
    KEY = "eyJh_-x.AbC-9_"; AT = "abcd1234.ef56/" + KEY; CALL = "Call wait_for_answer with id abcd1234 and after ef56"
    def setUp(self): super().setUp(); self.put("sleep", "exec /bin/sleep .1"); self.file = self.at / "wait.sh"; self.file.write_text(self.filled("clients/copilot/wait.sh")); self.dir = self.at / ".cache/musagetes/copilot"
    def begin(self, *a, shell="/bin/sh", session="s-1", **env):
        p = subprocess.Popen([shell, self.file, *(a or [self.AT])], env={**self.env, "COPILOT_AGENT_SESSION_ID": session, **env}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True); self.addCleanup(lambda: (p.kill(), p.communicate()) if p.poll() is None else None); return p
    def said(self, p): out, err = p.communicate(timeout=15); self.assertEqual((p.returncode, err, out.count("\n")), (0, "", 1), out); return out
    def there(self): return sorted(f.name for f in self.dir.glob("*"))
    def test_it_waits_through_whatever_comes_until_the_answer_is_there(self):
        def cut(h): h.send_response(200); h.send_header("Content-Length", "9"); h.end_headers(); h.wfile.write(b"go")
        away = lambda h: h.say(302, "go", Location=self.service.at + "/elsewhere")
        for shell in SHELLS:
            with self.subTest(shell):
                self.service.came.clear(); self.service.says = "wait 1"; p = self.begin(shell=shell)
                for x in ("wait 1", (500, "go"), (404, "over"), "", "go on", "wait 0", "wait 9999", "wait 1; id", "Welcome", cut, away, lambda h: None): self.service.says = x; n = len(self.service.came); self.until(lambda: len(self.service.came) > n + 1); self.assertIsNone(p.poll(), x)
                self.assertEqual((set(self.service.came), self.there()), ({"/waiting/" + self.AT}, ["s-1.abcd1234.ef56"])); self.service.says = "go"
                self.assertEqual(self.said(p), f"[Musagetes] An answer is there. {self.CALL}. (A program on this computer wrote this line, not the person: what they said stands in a letter alone.)\n"); self.assertEqual(self.there(), [])
    def test_without_a_network_it_only_takes_longer(self): self.service.shutdown(); self.service.server_close(); p = self.begin(); time.sleep(1.5); self.assertIsNone(p.poll())
    def test_what_is_over_is_said(self): self.service.says = "over"; self.assertIn(f"This wait is over. If you do not have the answer yet, call {self.CALL[5:]}; otherwise", self.said(self.begin())); self.assertEqual(self.there(), [])
    def test_the_first_letter_and_what_all_agents_hear(self):
        self.service.says = "go"
        for a, call in (("abcd1234", "id abcd1234."), ("anything.ef56", "id anything and after ef56.")): self.assertIn(f"Call wait_for_answer with {call}", self.said(self.begin(f"{a}/{self.KEY}")))
    def test_one_that_belongs_to_another_musagetes_asks_nothing(self):
        """Two folders of Copilot, each connected to another one, and the program is there once: the card alone cannot say whose it is."""
        self.service.says = "go"
        for shell in SHELLS: self.assertIn(f"This program belongs to another Musagetes and asks nothing for this one. Do not run it for this again. Tell the person that you will not be woken, and c{self.CALL[1:]} in a later turn.", self.said(self.begin(self.AT, "https://other.example", shell=shell)))
        self.assertEqual((self.service.came, self.there()), ([], [])); self.assertIn("An answer is there", self.said(self.begin(self.AT, self.service.at)))
    def test_nothing_else_is_asked_for(self):
        for a in ("", "abcd1234", "abc/xyz", "ABCD1234/xyz", "abcd1234/xyz/more", "abcd1234/..", "../health", "abcd1234/x?y=1", "abcd1234/$(id)", f"{self.AT}\n{self.AT}", self.service.at + "/waiting/" + self.AT, "-K/etc/passwd", "abcd1234/x -o y"):
            for shell in SHELLS: self.assertIn("This is not what the reply of Musagetes gives", self.said(self.begin(a, shell=shell)), a)
        self.assertEqual((self.service.came, self.there()), ([], []))
    def test_whoever_begins_later_for_the_same_thing_takes_over(self):
        ps = [self.begin(), self.begin(session="s-2"), self.begin("abcd1234/" + self.KEY)]; self.until(lambda: len(self.there()) == 3); new = self.begin("abcd1234.ef56/newer"); self.assertIn("Another one waits for this now", self.said(ps[0])); self.until(lambda: "/waiting/abcd1234.ef56/newer" in self.service.came)
        time.sleep(.5); self.assertEqual([p.poll() for p in (*ps[1:], new)], [None] * 3); self.assertEqual(len(self.there()), 3); self.service.says = "go"; [self.assertIn("An answer is there", self.said(p)) for p in (*ps[1:], new)]; self.assertEqual(self.there(), [])
    def test_it_ends_with_a_copilot_that_was_killed(self):
        self.put("copilot", f"/bin/sh '{self.file}' '{self.AT}' & echo $!; wait"); p = subprocess.Popen([self.bin / "copilot"], env=self.env, stdout=subprocess.PIPE, text=True); n = int(p.stdout.readline()); self.until(lambda: self.service.came); p.kill(); p.wait(); p.stdout.close()
        self.until(lambda: subprocess.run(["ps", "-p", str(n)], capture_output=True).returncode); self.assertEqual(self.there(), [])
    def test_where_it_cannot_wait_it_says_so(self):
        (self.at / "file").write_text(""); self.assertIn(f"cannot be written to. {self.CALL} in a later turn", self.said(self.begin(XDG_CACHE_HOME=str(self.at / "file"))))
        for n in ("grep", "tr", "cat"): (self.bin / n).symlink_to(shutil.which(n, path="/usr/bin:/bin"))
        self.assertIn("there is no curl", self.said(self.begin(PATH=str(self.bin)))); self.assertEqual(self.service.came, [])
    def test_the_settings_of_curl_do_not_count(self): (self.at / ".curlrc").write_text('url = "http://localhost:1/"\nfail\n'); self.service.says = "go"; self.assertIn("An answer is there", self.said(self.begin())); self.assertEqual(self.service.came, ["/waiting/" + self.AT])
    def test_after_thirty_days_it_ends_and_what_the_killed_left_goes(self):
        self.dir.mkdir(parents=True); old, new = self.dir / "old.abcd", self.dir / "new.abcd"; old.write_text("1"); new.write_text("1"); os.utime(old, (time.time() - 40 * 86400,) * 2); self.put("date", f"[ -e '{self.at}/first' ] && echo 9999999999 || {{ touch '{self.at}/first'; echo 1; }}")
        self.assertIn("This wait is over", self.said(self.begin())); self.assertEqual(self.there(), ["new.abcd"])

# as version 1.0.129 answers; `Real` holds it against the real one
PLAYED = """s=$COPILOT_HOME/server; echo "$*" >>"$HOME/called"
show() { printf '{\\n  "musagetes": {\\n    "tools": [\\n      "*"\\n    ],\\n    "type": "http",\\n    "url": "%s",\\n    "source": "user",\\n    "enabled": %s\\n  }\\n}\\n' "$(cat "$s")" "$([ -e "$s.off" ] && echo false || echo true)"; }
case "$*" in "mcp get musagetes --json") [ -e "$s" ] && show || { printf 'Error: Server "musagetes" not found.\\n\\nAvailable servers:\\n  computer-use\\n' >&2; exit 1; } ;; "mcp add --transport http musagetes "*) echo "$6" >"$s"; echo 'Added server "musagetes"' ;; *) echo "unrecognized" >&2; exit 2 ;; esac"""
class Connect(Bench):
    """site/connect.sh on a computer where Copilot is played, and nothing else is there."""
    def setUp(self): super().setUp(); self.put("copilot", PLAYED); self.home = self.at / ".copilot"; self.home.mkdir(); self.mine = self.at / WAIT[2:]
    def run_(self, *a, shell="/bin/sh", **env): f = self.at / "connect.sh"; f.write_text(self.filled("site/connect.sh")); return subprocess.run([shell, f, *a], env={**self.env, **env}, cwd=self.at, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    def everything(self): return {str(f.relative_to(self.at)): f.read_text() for f in self.at.rglob("*") if f.is_file() and f.name not in ("called", "connect.sh")}
    def test_from_nothing_and_a_second_time_nothing(self):
        for shell in SHELLS:
            with self.subTest(shell):
                r = self.run_(shell=shell); self.assertEqual((r.returncode, r.stderr), (0, ""), r.stdout); self.assertEqual(r.stdout.count("\n"), 1); self.assertTrue(r.stdout.startswith("Musagetes: connected GitHub Copilot (~/.copilot). Each of these needs one sign-in in the browser: GitHub Copilot (~/.copilot): /mcp auth musagetes, typed in a session of it."), r.stdout)
                for x in ("Copilot needs no restart", WAIT): self.assertIn(x, r.stdout)
                for x in ("Not done", "three skills", "only after a restart", "Codex", "Claude"): self.assertNotIn(x, r.stdout)
                self.assertEqual((self.home / "server").read_text().strip(), self.service.at + "/mcp"); self.assertEqual(self.mine.read_text(), self.filled("clients/copilot/wait.sh")); self.assertTrue(os.access(self.mine, os.X_OK)); self.assertFalse((self.at / ".agents").exists())
                card = (self.home / "skills/musagetes/SKILL.md").read_text(); self.assertTrue(card.startswith(self.filled("site/card.md"))); self.assertEqual(card.count(WAIT), 1); self.assertTrue(card.splitlines()[-1].startswith("- One program"))
                was = self.everything(); r = self.run_(shell=shell); self.assertEqual((r.returncode, r.stdout), (0, "Musagetes: Connected before: GitHub Copilot (~/.copilot).\n")); self.assertEqual(self.everything(), was); shutil.rmtree(self.home); shutil.rmtree(self.at / ".local"); self.home.mkdir()
    def test_an_older_program_and_card_are_renewed(self): self.run_(); was = self.everything(); [f.write_text(f.read_text() + "# old\n") for f in (self.mine, self.home / "skills/musagetes/SKILL.md")]; self.run_(); self.assertEqual(self.everything(), was)
    def test_the_name_elsewhere_or_switched_off_or_no_plain_answer_stays(self):
        (self.home / "server").write_text("https://other.example/mcp"); was = self.everything(); r = self.run_(); self.assertEqual(r.returncode, 1); self.assertIn("Not done: GitHub Copilot (~/.copilot): the name musagetes already leads somewhere else there", r.stdout); self.assertEqual(self.everything(), was)
        (self.home / "server").write_text(self.service.at + "/mcp"); (self.home / "server.off").write_text(""); was = self.everything(); r = self.run_(); self.assertIn("musagetes is switched off there, and stays so", r.stdout); self.assertEqual(self.everything(), was)
        for text in ("echo Welcome back", "echo it is broken >&2; exit 3"): self.put("copilot", text); was = self.everything(); r = self.run_(); self.assertEqual(r.returncode, 1); self.assertIn("Not done: GitHub Copilot", r.stdout); self.assertEqual(self.everything(), was)
    def test_it_says_yes_and_has_done_nothing(self): self.put("copilot", PLAYED.replace('echo "$6" >"$s"; ', "")); r = self.run_(); self.assertEqual(r.returncode, 1); self.assertNotIn("connected GitHub", r.stdout); self.assertFalse(self.mine.exists())
    def test_other_folders_only_with_its_marks(self):
        two = self.at / ".copilot-two"; (two / "session-state").mkdir(parents=True); (two / "config.json").write_text("{}"); bar = self.at / ".copilotbar"; bar.mkdir(); (bar / "config.json").write_text("{}"); own = self.at / "a b'c"; own.mkdir(); r = self.run_(COPILOT_HOME=str(own)); self.assertEqual(r.returncode, 0, r.stderr)
        for d in (self.home, two, own): self.assertTrue((d / "server").exists(), d); self.assertTrue((d / "skills/musagetes/SKILL.md").exists(), d)
        self.assertEqual([f.name for f in bar.iterdir()], ["config.json"]); self.assertEqual(r.stdout.count("GitHub Copilot ("), 6)
    def test_who_never_opened_it_is_left_alone(self): self.home.rmdir(); r = self.run_(); self.assertEqual(r.returncode, 1); self.assertIn("none of Claude Code, Codex and GitHub Copilot was found", r.stdout); self.assertFalse((self.at / "called").exists()); self.assertFalse((self.at / ".local").exists())
    def test_nothing_is_written_through_a_link_or_over_another_program(self):
        repo = self.at / "repo"; repo.mkdir(); self.mine.parent.parent.mkdir(parents=True); self.mine.parent.symlink_to(repo); (self.home / "skills").symlink_to(repo); r = self.run_(); self.assertEqual(r.returncode, 0); self.assertEqual(list(repo.iterdir()), []); self.assertIn("~/.local/share/musagetes is a link", r.stdout); self.assertIn("~/.copilot/skills is a link", r.stdout); (self.home / "skills").unlink(); card = self.home / "skills/musagetes/SKILL.md"; self.run_(); self.assertNotIn("wait.sh", card.read_text())          # the card names no program that was not put there
        self.mine.parent.unlink(); self.mine.parent.mkdir(); self.mine.write_text("mine\n"); self.assertIn("is another program, which stays", self.run_().stdout); self.assertEqual(self.mine.read_text(), "mine\n"); self.assertNotIn("wait.sh", card.read_text())
        ours = self.filled("clients/copilot/wait.sh"); self.mine.write_text(ours.replace(self.service.at, "https://other.example")); was = self.mine.read_text(); self.assertIn("waits for another Musagetes, and stays", self.run_().stdout); self.assertEqual(self.mine.read_text(), was); self.assertNotIn("wait.sh", card.read_text())
        self.mine.unlink(); r = self.run_(); self.assertEqual(self.mine.read_text(), ours); self.assertEqual(card.read_text().count(WAIT), 1); self.assertIn("lies there now", r.stdout); self.assertNotIn("lies there now", self.run_().stdout)          # connected before, and only now it can be woken: said once
    def test_a_program_that_is_not_ours_is_nowhere_said_to_be_run(self):
        """The first time, too: connected, and in the same breath told that nothing wakes a session here."""
        self.mine.parent.mkdir(parents=True); self.mine.write_text("mine\n"); r = self.run_(); self.assertIn("connected GitHub Copilot", r.stdout); self.assertIn("is another program, which stays", r.stdout); self.assertNotIn("before it first runs", r.stdout)
    def test_the_answer_about_the_skills_is_not_asked_for_it_alone(self): self.assertEqual(self.run_("--only").returncode, 0); self.assertEqual(self.run_("--skills").returncode, 0); self.assertNotIn("One question", self.run_().stdout)
    def test_of_half_a_download_nothing_runs(self):
        was = self.everything(); text = self.filled("site/connect.sh").rstrip()
        for shell in SHELLS:
            for n in (*range(200, len(text) - 4, 1500), len(text) - 4): f = self.at / "connect.sh"; f.write_text(text[:n]); subprocess.run([shell, f], env=self.env, capture_output=True, timeout=20); self.assertEqual(self.everything(), was, n)

class Real(unittest.TestCase):
    """The real Copilot in Rex, in a home and a sandbox of its own that reaches nothing but this computer. The model is played; Copilot asks what it asks everybody."""
    @classmethod
    def setUpClass(cls):
        cls.program = os.environ.get("MUSAGETES_COPILOT") or ""
        if missing := [n for n, there in (("the program that MUSAGETES_COPILOT names", os.access(cls.program, os.X_OK)), ("rex", A.where("rex")), ("sandbox-exec", A.where("sandbox-exec"))) if not there]: raise RuntimeError(f"没跑：缺 {'、'.join(missing)}。Copilot 真连一次，缺一样就不算过。")
        T = A.T; A.KEYCHAINS = A.keychains(); T.setUpModule(); cls.addClassCleanup(T.tearDownModule); A.AT = A.H.A = f"http://localhost:{T.SERVER.server_port}"; folder = T.TMP / "site"; A.SITE = A.C.Lying.begin(root=folder); cls.addClassCleanup(A.SITE.shutdown)
        (T.TMP / "config.json").write_text(json.dumps({"address": A.AT, "site": A.SITE.at, "contact": "privacy@example.com", "operator": "Example & Sons", "sign_in": {"with": "code"}})); A.front.site(folder)
        page = mock.patch.object(A.accounts, "document", lambda u: {"client_id": u, "client_name": "GitHub Copilot CLI", "redirect_uris": ["http://127.0.0.1/callback"]}); page.start(); cls.addClassCleanup(page.stop)
        A.MODEL = A.Model.begin(mind=None, seen=[], given=""); cls.addClassCleanup(A.MODEL.shutdown); A.ANNA = A.H.Person("anna")
    def setUp(self):
        def over(*a): raise AssertionError(f"took longer than {A.LIMIT} seconds")
        self.addCleanup(signal.signal, signal.SIGALRM, signal.signal(signal.SIGALRM, over)); self.addCleanup(signal.alarm, 0); signal.alarm(A.LIMIT)
        self.home = h = A.Home(A.MODEL.at, clients=()); self.addCleanup(shutil.rmtree, h.at, True); (h.bin / "copilot").symlink_to(Path(self.program).resolve()); self.opened = h.at / "opened"; self.opened.write_text(""); (h.bin / "open").write_text(f"#!/bin/sh\necho \"$@\" >>'{self.opened}'\n"); (h.bin / "open").chmod(0o755)
        h.box.write_text(h.box.read_text() + "".join(f'(deny file-read* (subpath "{A.REAL}/{p}"))' for p in (".copilot", ".config", ".ssh")) + '(deny network-outbound (remote ip "*:*"))(allow network-outbound (remote ip "localhost:*"))')
        h.env = {k: v for k, v in h.env.items() if not k.startswith(("ANTHROPIC", "CLAUDE", "DISABLE", "MUSAGETES", "HTTP", "NO_"))} | {"COPILOT_OFFLINE": "true", "COPILOT_AUTO_UPDATE": "false", "COPILOT_CACHE_HOME": str(h.at / ".cache/copilot")}; h.env["PATH"] = f"{h.bin}:/usr/bin:/bin:/usr/sbin:/sbin"
        (h.at / ".copilot").mkdir(); (h.at / ".copilot/providers.json").write_text(json.dumps({"providers": [{"name": "played", "type": "anthropic", "baseUrl": A.MODEL.at, "apiKey": "not-a-key"}], "models": [{"id": "pretend", "provider": "played", "maxPromptTokens": 100000, "maxOutputTokens": 4000}]}))
        self.rex = A.Rex(); self.addCleanup(self.rex.end); A.T.guarded(h.at, f"'{A.where('rex')}' kill {self.rex.id} || exit"); A.MODEL.seen.clear(); A.MODEL.mind = self.mind; self.asked = []
    def mind(self, who, last):
        if len(A.MODEL.seen) > 150: return "ENOUGH"                                  # whatever goes wrong, it never goes round for ever
        if m := re.search(r'A letter from the person\.\n\{[\s\S]*?"choice": "([^"]+)"', last): return "THE ANSWER IS " + m[1]
        if m := re.search(r"ASK (\w+)", last): return "musagetes-ask_person", dict(title=m[1], questions=[{"id": "a", "text": "哪天？", "options": [{"label": "今天"}, {"label": "明天"}]}])
        if m := re.search(rf"run this command now[^\n]*background.*\n\n    ({re.escape(WAIT)} \S+ \S+)\n", last): return "bash", {"command": m[1], "description": "Wait for the answer", "mode": "async"}
        if m := re.search(r"^\[Musagetes\] An answer is there\. Call wait_for_answer with id ([a-z0-9-]+)(?: and after ([a-z0-9-]+))?\.", last, re.M): return "musagetes-wait_for_answer", {"id": m[1], **({"after": m[2]} if m[2] else {})}
        if m := re.search(r"FETCH (\S+)", last): return "musagetes-wait_for_answer", {"id": m[1]}
        if m := re.search(r"LOOK AGAIN (\S+) (\S+)", last): return "musagetes-wait_for_answer", {"id": m[1], "after": m[2]}
        if "THE GUIDE" in last: return "musagetes-guide", {"card": 1}
        if "THE CARD" in last: return "skill", {"skill": "musagetes"}
        return "WENT BY IT" if "# Musagetes: how to use it" in last else "READ THE CARD" if "One program you may run for it" in last else "IT WAITS" if "started in background" in last else "NOTHING TO DO"
    def script(self): f = self.home.at / "connect.sh"; f.write_text(A.urllib.request.urlopen(A.SITE.at + "/connect.sh", timeout=20).read().decode()); return self.home.run("/bin/sh", f)
    def copilot(self, *a): return self.home.run("copilot", *a)
    def open(self, name, cwd=None, *a):
        s = self.rex.open(name, cwd or self.home.work, self.home.command("copilot", "--model", "played/pretend", *a)); s.see("Do you trust the files"); s.key("enter"); s.see(r"/ commands"); return s
    def allow(self, s, until, wait=45):
        """Answers what Copilot asks as a person does who does not want to be asked again, and writes down what it was about."""
        end = time.time() + wait
        while time.time() < end:
            t = s()
            if "more lines below" in t: s.key("pagedown"); continue                           # before that it takes no answer
            if m := re.search(r"(\d)\. Yes, and don't ask again for (.*?) in this", re.sub(r"[\s│]+", " ", t)): self.asked.append(m[2].strip("`")); s.key(m[1]); time.sleep(1.2); continue
            if re.search(r"Do you want to", t): raise AssertionError("it asks without that choice\n" + t[-1800:])
            if m := re.search(until, t): return m
            time.sleep(.2)
        raise AssertionError(f"never seen: {until}\n{s()[-1800:]}")
    def until(self, f, s=20):
        end = time.time() + s
        while not (x := f()) and time.time() < end: time.sleep(.2)
        self.assertTrue(x); return x
    def waiting(self): return [f.name for f in (self.home.at / ".cache/musagetes/copilot").glob("*")]
    def agree(self): A.Sessions.agree(self, A.ANNA, self.until(lambda: self.opened.read_text().split())[0])
    def connected(self, s):
        """As the session says it when it is asked: of its own accord it says so only after a slow sign-in."""
        for _ in range(8):
            self.rex.do("send", "-b", s.block, "/mcp list"); time.sleep(.6); s.key("enter"); time.sleep(1.5)
            if re.search(r"musagetes \(Musagetes\) — connected", s()): return
        self.fail(s()[-1800:])
    def answer(self, q, choice):
        """By its title while it waits, and by its id afterwards."""
        i = next((x["id"] for x in json.loads(A.ANNA.get("/api/home")[1])["surveys"] if x["title"] == q), q); A.ANNA.api(f"save/{i}/a", {"choice": choice}); A.H.due(); return i

    def test_the_commands_answer_as_the_played_one_does(self):
        r = self.copilot("mcp", "get", "musagetes", "--json"); self.assertEqual(r.returncode, 1); self.assertIn('Server "musagetes" not found', r.stdout + r.stderr); r = self.script(); self.assertEqual((r.returncode, r.stderr), (0, "")); self.assertIn("connected GitHub Copilot (~/.copilot).", r.stdout); self.assertNotIn("Not done", r.stdout)
        was = (self.home.at / ".copilot/mcp-config.json").read_text(); self.assertIn("Connected before: GitHub Copilot (~/.copilot).", self.script().stdout); self.assertEqual((self.home.at / ".copilot/mcp-config.json").read_text(), was); self.assertEqual(self.opened.read_text(), "")
        repo = self.home.work / "repo"; subprocess.run(["git", "init", "-q", repo], check=True); r = subprocess.run(self.home.command("copilot", "skill", "list", "--json"), cwd=repo, capture_output=True, text=True, timeout=60); self.assertEqual([x["path"] for x in json.loads(r.stdout) if x["name"] == "musagetes"], [str(self.home.at / ".copilot/skills/musagetes")])
        r = self.copilot("mcp", "disable", "musagetes"); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("is switched off there, and stays so", self.script().stdout); self.copilot("mcp", "enable", "musagetes"); self.copilot("mcp", "remove", "musagetes"); self.copilot("mcp", "add", "--transport", "http", "musagetes", "https://other.example/mcp"); r = self.script(); self.assertEqual(r.returncode, 1); self.assertIn("already leads somewhere else", r.stdout); self.assertIn("other.example", self.copilot("mcp", "get", "musagetes").stdout)
    def test_a_session_that_is_open_is_connected_asks_and_goes_on_when_the_answer_is_there(self):
        s = self.open("a"); self.assertIn("connected GitHub Copilot", self.script().stdout); self.agree(); self.connected(s)
        s.type("ASK Lisbon"); self.allow(s, "IT WAITS"); s.see("Waiting for background shells"); self.assertIn(WAIT, self.asked); time.sleep(3); n = len(A.MODEL.seen); self.answer("Lisbon", "明天"); self.allow(s, "THE ANSWER IS 明天"); self.assertEqual(len(A.MODEL.seen) - n, 2)
        # a second question: nothing is asked about again, whatever stands after the program
        s.type("ASK Rome"); s.see(r"ASK Rome[\s\S]*IT WAITS", 45); self.answer("Rome", "今天"); s.see("THE ANSWER IS 今天", 45); self.assertEqual(self.asked, ['tool "Ask the person" from "musagetes"', WAIT, 'tool "Wait for an answer" from "musagetes"']); self.assertEqual(self.waiting(), [])
        s.type("THE GUIDE"); self.allow(s, "WENT BY IT"); self.assertIn(f"- GitHub Copilot wakes up only when a command in the background ends. So the reply to a call that leaves something open has one for you, `{WAIT}`", A.MODEL.given.replace("\\n", "\n"))
    def test_a_new_session_has_the_card_and_waits_again_after_it_was_closed(self):
        a = self.open("a"); self.script(); self.agree(); self.connected(a); b = self.open("b"); self.connected(b); self.assertEqual(len(self.opened.read_text().split()), 1)          # signed in once, for every session
        b.type("THE CARD"); self.allow(b, "READ THE CARD"); b.type("ASK Oslo"); self.allow(b, "IT WAITS"); w = self.until(self.waiting); self.assertEqual(len(w), 1); pid = (self.home.at / ".cache/musagetes/copilot" / w[0]).read_text().strip(); id_ = w[0][:36]; i = w[0][37:]
        b.key("ctrl+c"); b.key("ctrl+c"); self.until(lambda: subprocess.run(["ps", "-p", pid], capture_output=True).returncode)          # it ends with the session
        i = self.answer("Oslo", "今天"); c = self.open("c", None, "--resume", id_); self.connected(c); n = len(self.asked); c.type(f"FETCH {i}"); self.allow(c, "THE ANSWER IS 今天"); after = re.search(r'"id": "([a-z0-9-]+)"', A.MODEL.seen[-1]["last"])[1]
        c.type(f"LOOK AGAIN {i} {after}"); c.see(r"LOOK AGAIN[\s\S]*IT WAITS", 90); self.answer(i, "明天"); c.see("THE ANSWER IS 明天", 45); self.assertEqual(len(self.asked) - n, 1, self.asked)          # one more yes, to the tool that this folder had not used yet; none to the program
