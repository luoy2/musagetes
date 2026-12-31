"""./start, which sets the service up in containers, against a played `docker`: what it asks, what it writes, what it leaves alone, and what it never says. Run in test/ with ../.venv/bin/python -m unittest test_start"""
import contextlib, html, json, os, pty, re, shutil, stat, subprocess, tempfile, threading, unittest
from pathlib import Path
from here import REPO
KEY = "sk-Abc_123-xyz"
STEP = r"""#!/bin/sh
set +ex                                          # what the shell above it was told holds for the real one no more than for this
n=$(($(cat "$PLAY/steps" 2>/dev/null || echo 0) + 1)); echo $n >"$PLAY/steps"
[ "$n" != "${DIE:-}" ] || kill -9 "$(cat "$PLAY/pid")"          # ./start ends here, as when the power goes: that one process, by its number
"""
PLAY = STEP + r"""
echo "$*" >>"$PLAY/log"
up() { cat config.json >"$PLAY/held"; }          # a container that starts takes the settings that are there; one that runs on keeps those it has
case "$*" in
  "compose config") echo "name: shop"; cat compose.override.yaml 2>/dev/null; true ;;
  "volume ls"*) cat "$PLAY/volumes" 2>/dev/null; true ;;
  "image inspect"*) [ -e "$PLAY/image" ] ;;
  "compose up -d") [ ! -e "$PLAY/broken" ] || exit 1; echo x >"$PLAY/volumes"; ! grep -q "^COMPOSE_PROFILES=https" .env || echo x >"$PLAY/https"; [ -e "$PLAY/held" ] || up ;;
  "compose up -d --no-deps --force-recreate musagetes") up ;;
  "compose --profile https ps"*) [ ! -e "$PLAY/lost" ] || exit 1; cat "$PLAY/https" 2>/dev/null; true ;;
  "compose --profile https stop https") [ ! -e "$PLAY/stuck" ] || exit 1; : >"$PLAY/https" ;;
  "compose ps"*) cat "$PLAY/runs" 2>/dev/null; true ;;
  "compose pull"*) shift 3; for x; do case $x in postgres | https) ;; *) echo "pull access denied for $x" >&2; exit 1 ;; esac; done; [ $# -gt 0 ] ;;      # the image of the service is made here, and nobody has it to give
  "compose build"*) [ ! -e "$PLAY/offline" ] && echo x >"$PLAY/image" ;;
  *psql*) if [ -e "$PLAY/known" ]; then echo t; else echo f; fi ;;
  *invite*) echo "http://localhost:58470/sign-in?code=ABC" ;;
  *config.docker.json) cat "$PLAY/held" ;;
  info) [ ! -e "$PLAY/asleep" ] ;;
  "compose exec"*) [ ! -e "$PLAY/silent" ] ;;
esac
"""
class Start(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.t = Path(t.name); self.d = self.t / "shop"; self.play = self.t / "play"; self.d.mkdir(); (self.play / "bin").mkdir(parents=True)
        (self.d / "deploy").mkdir()
        for f in ("start", "deploy/config.docker.json", "compose.yaml"): shutil.copy(REPO / f, self.d / f)
        for n, what in {"docker": PLAY, "mv": STEP + 'exec /bin/mv "$@"\n'}.items(): p = self.play / "bin" / n; p.write_text(what); p.chmod(0o755)
    def go(self, *a, code=0, typed=None, **env):
        """Also in a shell that prints what it does: no password is ever in what is said, nor in what a program is called with. typed: what somebody types at the questions."""
        env = {"PATH": f"{self.play / 'bin'}:/usr/bin:/bin", "HOME": str(self.t), "PLAY": str(self.play), "PATIENCE": "1", "SHELLOPTS": "xtrace", "HTTPS_PORTS": "1", **env}; keys = subprocess.DEVNULL
        if typed is not None:
            mine, keys = pty.openpty(); self.addCleanup(os.close, mine); os.write(mine, "".join(x + "\n" for x in typed).encode())
            def look():      # a screen that nobody looks at holds up the one who turns off its echo
                with contextlib.suppress(OSError):
                    while os.read(mine, 4096): pass
            threading.Thread(target=look, daemon=True).start()
        (self.play / "steps").write_text("0"); r = subprocess.run(["bash", "-c", 'echo $$ >"$PLAY/pid"; exec bash "$@"', "-", self.d / "start", *a], cwd="/", env=env, stdin=keys, capture_output=True, text=True, timeout=20)
        if typed is not None: os.close(keys)
        if code is not None: self.assertEqual(r.returncode, code, r.stderr)
        self.ended = r.returncode; said = r.stdout + r.stderr
        for p in re.findall(r"(?:_PASSWORD|KEY)=(.+)", self.read(".env") or ""): self.assertNotIn(p, said + self.did())
        return said
    def read(self, f): p = self.d / f; return p.read_text() if p.exists() else None
    def env(self): return dict(x.split("=", 1) for x in self.read(".env").splitlines())
    def did(self): p = self.play / "log"; return p.read_text() if p.exists() else ""
    def all(self): return {str(p.relative_to(self.d)): (p.read_bytes(), stat.S_IMODE(p.stat().st_mode)) for p in self.d.rglob("*") if p.is_file()}
    def test_the_first_time(self):
        said = self.go(); env = self.env(); one, two = env["POSTGRES_PASSWORD"], env["MUSAGETES_PASSWORD"]
        self.assertRegex(one, "^[0-9a-f]{48}$"); self.assertRegex(two, "^[0-9a-f]{48}$"); self.assertNotEqual(one, two); self.assertEqual(self.all()[".env"][1], 0o600); self.assertEqual(self.all()["config.json"][1], 0o644); self.assertNotIn("COMPOSE_PROFILES", env)
        self.assertEqual(json.loads(self.read("config.json")), {"address": "http://localhost:58470", "sign_in": {"with": "code"}, **json.loads(self.read("deploy/config.docker.json"))}); self.assertIn("./config.json:/app/config.docker.json:ro", self.read("compose.override.yaml"))
        for x in ("Musagetes runs: http://localhost:58470", "sign-in?code=ABC", "talking is off"): self.assertIn(x, said)
        self.assertEqual(sorted(p.name for p in self.d.iterdir()), [".env", "compose.override.yaml", "compose.yaml", "config.json", "deploy", "start"])              # nothing is left lying about
    def test_two_questions_and_enter_leaves_them_out(self):
        said = self.go(typed=["", ""]); self.assertIn("talking is off", said); self.assertEqual(json.loads(self.read("config.json"))["address"], "http://localhost:58470"); self.assertNotIn("SPEECH_KEY", self.env()); was = self.all(); self.assertNotIn("Speech key of", self.go(typed=[])); self.assertEqual(self.all(), was)
    def test_an_address_and_a_key_that_are_typed(self):
        for key, more, vendor in ((KEY, [], "openai"), ("xai-1", [], "grok"), ("AIzaSy", [], "gemini"), ("0f-9", ["what", "doubao"], "doubao")):
            with self.subTest(vendor):
                self.setUp(); said = self.go(typed=["http://a.example", "inbox.example.org", "two words", key, *more]); c = json.loads(self.read("config.json")); self.assertNotIn("talking is off", said); self.assertIn("without a path", said); self.assertIn("That is not a key", said)
                self.assertEqual((c["address"], c["backup"], c["speech"]["vendor"], c["speech"]["key_command"], self.env()["SPEECH_KEY"]), ("https://inbox.example.org", {"to": "/backup"}, vendor, "printenv SPEECH_KEY", key)); self.assertNotIn(key, self.read("config.json")); self.assertEqual("stream" in c["speech"], vendor == "doubao"); self.assertEqual(self.all()[".env"][1], 0o600)
    def test_https_of_its_own(self):
        said = self.go("inbox.example.org"); self.assertEqual((self.env()["COMPOSE_PROFILES"], self.env()["MUSAGETES_SITE"]), ("https", "inbox.example.org")); self.assertIn("The certificate then comes by itself", said); was = self.all(); self.go("https://inbox.example.org/"); self.assertEqual(self.all(), was)
        self.go("https://box.your-tailnet.ts.net"); self.assertNotIn("COMPOSE_PROFILES", self.env()); self.assertIn("--profile https stop https", self.did())                         # somebody else is in front now
    def test_https_is_left_to_the_one_who_does_it_already(self):
        import socket; s = socket.socket(); self.addCleanup(s.close); s.bind(("127.0.0.1", 0)); s.listen()
        for a, port in (("https://inbox.example.org", str(s.getsockname()[1])), ("https://box.your-tailnet.ts.net:8443", "1"), ("https://inbox.example.org:444", "1"), ("https://box.your-tailnet.ts.net", "1")):
            with self.subTest(a): self.setUp(); said = self.go(a, HTTPS_PORTS=port); self.assertNotIn("COMPOSE_PROFILES", self.env()); self.assertIn("HTTPS has to lead to http://127.0.0.1:58470", said); self.assertEqual("Another server has port" in said, port != "1")
    def test_again_nothing_changes(self):
        self.go(); (self.d / "compose.override.yaml").write_text(self.read("compose.override.yaml") + "volumes: { backup: }\n"); (self.d / ".env").write_text(self.read(".env") + "SPEECH_KEY=k1k1\n"); was = self.all(); (self.play / "log").unlink(); (self.play / "known").touch(); said = self.go()
        self.assertEqual(self.all(), was); self.assertNotIn("sign-in?code", said); self.assertNotIn("talking is off", said); self.assertNotRegex(self.did(), r"\b(down|rm|prune|restart|force-recreate|-v)\b"); self.assertLess(self.did().index("compose build --pull"), self.did().index("compose up -d")); self.assertIn("compose pull -q postgres\n", self.did()); self.assertNotIn("denied", said)
    def test_again_it_takes_the_new_version(self):
        g = lambda d, *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *a], cwd=d, check=True, capture_output=True); (self.d / ".gitignore").write_text((REPO / ".gitignore").read_text()); far = self.t / "far"
        g(self.d, "init", "-b", "main"); g(self.d, "add", "."); g(self.d, "commit", "-m", "1"); g(self.t, "clone", "shop", "far"); g(self.d, "remote", "add", "origin", str(far)); g(self.d, "fetch"); g(self.d, "branch", "-u", "origin/main"); self.go(); keep = self.all()[".env"], self.all()["config.json"]
        f = far / "start"; f.write_text(f.read_text() + "echo I am the new one\n"); g(far, "commit", "-am", "2"); self.assertIn("I am the new one\n", self.go("inbox.example.org:444")); self.assertEqual(keep[0], self.all()[".env"]); self.assertIn("inbox.example.org:444", self.read("config.json"))
        shutil.rmtree(far); self.assertIn("Git brought nothing new", self.go())
    def test_without_the_net_what_runs_goes_on(self):
        self.go(); (self.play / "offline").touch(); (self.play / "log").unlink(); self.assertIn("Starting what is there", self.go()); (self.play / "runs").write_text("x"); (self.play / "log").unlink(); self.assertIn("What ran goes on", self.go(code=1)); self.assertNotIn("up -d", self.did())
    def test_another_address_changes_only_the_address(self):
        self.go(); c = json.loads(self.read("config.json")); (self.d / "config.json").write_text(json.dumps({**c, "keep_sound": "30d"}, indent=2)); was = self.all(); said = self.go("https://inbox.example.org:444/")
        self.assertEqual(json.loads(self.read("config.json")), {**c, "keep_sound": "30d", "address": "https://inbox.example.org:444"}); self.assertEqual((self.play / "held").read_text(), self.read("config.json")); self.assertIn("runs: https://inbox.example.org:444\n", said)          # the container has it too
        self.assertEqual({k: v for k, v in self.all().items() if k != "config.json"}, {k: v for k, v in was.items() if k != "config.json"})
    def test_a_database_without_its_passwords_is_left_alone(self):
        self.go()
        for left in (None, "SPEECH_KEY=k1k1\n", "MUSAGETES_PASSWORD=abc\n", "POSTGRES_PASSWORD=\nMUSAGETES_PASSWORD=abc\n"):
            with self.subTest(left):
                (self.d / ".env").unlink(missing_ok=True); left and (self.d / ".env").write_text(left); was = self.all(); (self.play / "log").write_text(""); self.assertIn("Put the old .env back", self.go(code=1)); self.assertEqual(self.all(), was); self.assertNotIn("up -d", self.did())
    def test_what_stands_in_env_already_stays(self):
        (self.d / ".env").write_text("SPEECH_KEY=k1k1\nTZ=Asia/Tokyo\nSPEECH_VENDOR=grok"); said = self.go(); env = self.read(".env").splitlines(); self.assertEqual(env[:2], ["SPEECH_KEY=k1k1", "TZ=Asia/Tokyo"]); self.assertEqual(sum(x.startswith("TZ=") for x in env), 1); self.assertEqual(sum("_PASSWORD=" in x for x in env), 2); self.assertNotIn("talking is off", said); self.assertEqual(self.all()[".env"][1], 0o600)
    def test_what_stops_it_is_said_and_nothing_is_written(self):
        was = self.all()
        for a in ("inbox", "http://inbox.example.org", "https://a.example/path", 'https://a.example","x":"', "https://a.example|e", "-v", "http://localhost:1234"):
            with self.subTest(a): self.assertIn("the address has to be https://", self.go(a, code=1)); self.assertEqual(self.all(), was)
        self.assertIn("one address, or none", self.go("https://a.example", "b", code=1)); (self.play / "asleep").touch(); self.assertIn("Docker does not answer", self.go(code=1)); self.assertEqual(self.all(), was)
    def test_a_start_that_failed_goes_on_with_the_same_passwords(self):
        (self.play / "broken").touch(); self.assertIn("docker compose logs", self.go(code=1)); was = self.all(); (self.play / "broken").unlink(); (self.play / "silent").touch(); self.assertIn("the service does not answer", self.go(code=1)); (self.play / "silent").unlink(); self.assertEqual(self.all(), was); self.go(); self.assertEqual(self.read(".env") + "MUSAGETES_ASKED=http://localhost:58470\n", was[".env"][0].decode())
    def test_an_override_of_ones_own_that_leaves_the_settings_out(self):
        (self.d / "compose.override.yaml").write_text("services: {}\n"); self.assertIn("does not hand config.json over", self.go(code=1)); self.assertEqual(self.read("compose.override.yaml"), "services: {}\n"); self.assertNotIn("up -d", self.did())
    # ---------- what goes wrong halfway ----------
    def whole(self, address):
        """All of it is done: what stands in the files is what runs, and nothing is left to do."""
        env = self.env(); c = json.loads(self.read("config.json")); own = (self.play / "https").exists() and (self.play / "https").read_text() != ""; self.assertEqual(c["address"], address); self.assertEqual((self.play / "held").read_text(), self.read("config.json")); self.assertNotIn("MUSAGETES_ASKED", env)
        self.assertEqual((env.get("COMPOSE_PROFILES"), env.get("MUSAGETES_SITE"), own), ("https", address[8:], True) if address == "https://inbox.example.org" else (None, None, False)); self.assertEqual([p.name for p in self.d.iterdir() if p.name.endswith(".new")], []); return c
    def broken_off(self, begin, address, *a, **more):
        """It ends at its first step, then at its second, and so on. Run again with nothing said it gets to the same end, and a password that was made once stays."""
        n = 0
        while True:
            n += 1; self.setUp(); begin(); had = self.read(".env"); self.go(*a, code=None, DIE=str(n), **more)
            if self.ended == 0: break
            with self.subTest(step=n):
                self.assertEqual(self.ended, -9); half = dict(x.split("=", 1) for x in (self.read(".env") or had or "").splitlines()); said = self.go() if self.read(".env") != had else self.go(*a, **more); env = self.env()          # nothing was written yet: they say it again
                for k in ("POSTGRES_PASSWORD", "MUSAGETES_PASSWORD", "SPEECH_KEY"): self.assertEqual(env.get(k), half.get(k, env.get(k)))
                c = self.whole(address); self.assertIn("sign-in?code=ABC", said); self.assertEqual("speech" in c and c["speech"].get("vendor"), "openai" if "SPEECH_KEY" in env else None)
        self.assertGreater(n, 12); self.whole(address)
    def test_broken_off_anywhere_the_first_time(self): self.broken_off(lambda: None, "https://inbox.example.org", typed=["inbox.example.org", KEY])
    def test_broken_off_anywhere_on_the_way_to_the_internet_and_back(self):
        self.broken_off(self.go, "https://inbox.example.org", "inbox.example.org"); self.broken_off(lambda: self.go("inbox.example.org"), "http://localhost:58470", "http://localhost"); self.broken_off(lambda: self.go("inbox.example.org"), "https://box.your-tailnet.ts.net", "https://box.your-tailnet.ts.net")
    def test_what_cannot_be_read_or_written_stays_as_it_was(self):
        self.go(); was = self.all(); full = self.play / "bin/mv"; good = full.read_text(); full.write_text("#!/bin/sh\nexit 1\n"); self.assertIn(".env could not be written", self.go("inbox.example.org", code=1)); now = self.all(); now.pop(".env.new"); self.assertEqual(now, was)
        full.write_text(good.replace("exec /bin/mv", 'case $1 in config*) exit 1 ;; esac; exec /bin/mv')); self.assertIn("config.json could not be written", self.go("inbox.example.org", code=1)); self.assertEqual(self.all()["config.json"], was["config.json"]); full.write_text(good); self.go(); self.whole("https://inbox.example.org")
        for bad in ("cat", "grep", "sed"):          # a program that fails is no empty file
            self.setUp(); self.go(); was = self.all(); p = self.play / "bin" / bad; p.write_text(f'#!/bin/sh\ncase "$*" in *" "*.env* | .env* | *config.json) exit 2 ;; esac\nexec {shutil.which(bad)} "$@"\n'); p.chmod(0o755)
            with self.subTest(bad): self.go("https://inbox.example.org:444", code=None); self.assertNotIn(self.ended, (0, -9)); [self.assertIn(x, self.read(".env")) for x in was[".env"][0].decode().splitlines()]; self.assertEqual(self.all()["config.json"], was["config.json"])
    def test_the_https_of_before_is_stopped_or_it_says_that_it_is_not(self):
        self.go("inbox.example.org"); (self.play / "stuck").touch()
        for a in (("http://localhost",), (), ()): self.assertIn("still runs and could not be stopped", self.go(*a, code=1))
        (self.play / "stuck").unlink(); self.go(); self.whole("http://localhost:58470")
        self.go("inbox.example.org"); (self.play / "offline").touch(); (self.play / "runs").write_text("x"); self.assertIn("What ran goes on", self.go("http://localhost", code=1)); self.assertEqual((self.play / "https").read_text(), "x\n"); self.assertEqual(json.loads(self.read("config.json"))["address"], "https://inbox.example.org")          # no new version: nothing that runs is touched
        (self.play / "offline").unlink(); self.go(); self.whole("http://localhost:58470")
    def test_what_the_shell_has_of_its_own_does_not_count(self):
        """Docker takes what is set in the shell before what stands in .env: the database would be made with a password that nobody finds again."""
        was = self.all(); said = self.go(code=1, POSTGRES_PASSWORD="0f0f", SPEECH_KEY="k2k2"); self.assertIn("unset POSTGRES_PASSWORD SPEECH_KEY\n", said); self.assertNotIn("0f0f", said); self.assertNotIn("k2k2", said); self.assertEqual(self.all(), was); self.go(); pw = self.env()["POSTGRES_PASSWORD"]
        self.go(POSTGRES_PASSWORD=pw); self.assertIn("unset MUSAGETES_PASSWORD", self.go(code=1, POSTGRES_PASSWORD=pw, MUSAGETES_PASSWORD="")); (self.d / ".env").write_text(self.read(".env") + "SPEECH_KEY=k1k1\nSPEECH_VENDOR=grok\n"); self.go(SPEECH_KEY="k1k1")
    def test_until_somebody_has_signed_in_it_gives_a_link_each_time(self):
        for i in range(2): self.assertIn("sign-in?code=ABC", self.go())
        (self.play / "known").touch(); said = self.go(); self.assertNotIn("sign-in?code=ABC", said); self.assertIn("musagetes invite NAME", said)
    def test_without_an_image_it_says_so(self): (self.play / "offline").touch(); self.assertIn("the image could not be made", self.go(code=1)); self.assertNotIn("up -d", self.did()); (self.play / "offline").unlink(); self.go(); self.whole("http://localhost:58470")
    PW = "POSTGRES_PASSWORD=" + "a" * 48 + "\nMUSAGETES_PASSWORD=" + "b" * 48 + "\n"
    def test_a_file_that_docker_may_read_in_another_way_stops_it(self):
        """The line and the name are said, never what stands behind it."""
        for line, says in (("SPEECH_KEY='s3cret'", "line 3 has to be SPEECH_KEY=value, without quotes"), ("SPEECH_KEY=s3cret # mine", "line 3 has to be SPEECH_KEY=value"), ("SPEECH_KEY=s3cret\r", "SPEECH_KEY=value, without quotes, spaces or a note behind it, and end as on Linux"), ("OTHER=s3cret\r", "Windows"), ("\r", "Windows"), ("# s3cret\r", "Windows"),
                           ("POSTGRES_PASSWORD=", None), ('POSTGRES_PASSWORD="" # s3cret', "POSTGRES_PASSWORD=value"), ("MUSAGETES_PASSWORD=s3$cret", "MUSAGETES_PASSWORD=value"), ("COMPOSE_PROFILES=https # s3cret", "COMPOSE_PROFILES=https, and end"), ("COMPOSE_PROFILES=https,s3cret", "COMPOSE_PROFILES=https, and end"), ("COMPOSE_PROFILES=https\r", "Windows"),
                           ("SPEECH_VENDOR=s3cret", "SPEECH_VENDOR=openai, grok"), ("MUSAGETES_ASKED=s3cret", "MUSAGETES_ASKED is no address"), ("MUSAGETES_ASKED=https://a.example/s3cret", "is no address"), ("s3cret", "line 3 has to be NAME=value"), ("export OTHER=s3cret", "line 3 has to be NAME=value"), (" OTHER=s3cret", "NAME=value")):
            for more in ("", "X_Y=1 # what this does not use\n"):
                with self.subTest(line=line):
                    self.setUp(); (self.play / "volumes").write_text("x"); (self.d / ".env").write_text(self.PW + line + "\n" + more, newline=""); was = self.all(); said = self.go(code=1); self.assertEqual(self.all(), was); self.assertNotIn("s3cret", said); self.assertIn(says or "there is a database already", said); self.assertNotRegex(self.did(), "build|up -d|stop")
    def test_empty_lines_notes_and_what_it_does_not_know_stay_as_they_are(self):
        (self.d / ".env").write_text("\n# mine\n" + self.PW + "\nCOMPOSE_PROFILES=https\nMUSAGETES_SITE=inbox.example.org\nMINE='a b' # c\n\n\n"); self.go("https://box.your-tailnet.ts.net")
        for a in ((), ("inbox.example.org",), (), ("http://localhost",), ()): self.go(*a); self.assertTrue(self.read(".env").startswith("\n# mine\n" + self.PW + "\n")); self.assertIn("\nMINE='a b' # c\n", self.read(".env"))
        self.whole_("http://localhost:58470"); (self.d / ".env").write_text(self.read(".env").rstrip("\n")); self.go("inbox.example.org"); self.whole_("https://inbox.example.org")          # nor does it need the last line end
    def whole_(self, address): env = self.env; self.env = lambda: dict(x.split("=", 1) for x in self.read(".env").splitlines() if "=" in x); self.whole(address); self.env = env
    def test_an_old_file_of_passwords_and_only_this_computer_opens_nothing_to_the_internet(self):
        """Its settings are lost, Enter is pressed for the address, and it is broken off anywhere: HTTPS of before does not come back."""
        def begin(): (self.d / ".env").write_text(self.PW + "COMPOSE_PROFILES=https\nMUSAGETES_SITE=inbox.example.org\n")
        self.broken_off(begin, "http://localhost:58470", typed=["", ""])
    def test_what_runs_has_to_be_known_before_anything_is_changed(self):
        self.go("inbox.example.org"); (self.play / "lost").touch(); (self.play / "offline").touch(); was = self.all(); self.assertIn("does not say what runs", self.go("http://localhost", code=1)); now = self.all(); now.pop(".env"), was.pop(".env"); self.assertEqual(now, was); self.assertEqual((self.play / "https").read_text(), "x\n"); self.assertEqual(self.did().count("up -d"), 1)
    def test_a_key_without_a_name_is_asked_about_and_never_taken_for_doubao(self):
        (self.d / ".env").write_text(self.PW + "SPEECH_KEY=abc-1\n"); was = self.all(); said = self.go(code=1); self.assertIn("whose speech key is it?", said); self.assertEqual(self.all(), was)
        self.go(typed=["", "nobody", "grok"]); c = json.loads(self.read("config.json")); self.assertEqual(c["speech"]["vendor"], "grok"); self.assertEqual(self.env()["SPEECH_VENDOR"], "grok")
        self.setUp(); (self.d / ".env").write_text(self.PW + f"SPEECH_KEY={KEY}\n"); self.go(); self.assertEqual(json.loads(self.read("config.json"))["speech"]["vendor"], "openai")          # its beginning says whose it is
        self.setUp(); (self.d / ".env").write_text(self.PW + "SPEECH_VENDOR=openai\n"); self.go(typed=["", "xai-" + "made-up-1"]); self.assertEqual((json.loads(self.read("config.json"))["speech"]["vendor"], self.env()["SPEECH_VENDOR"]), ("grok", "grok"))          # a new key, and the name of the one before
    def test_a_key_that_comes_later_is_put_where_the_page_says(self):
        """Left out at first. Then the line of the page takes the place of the last thing in the settings, and it is the only one there."""
        self.go(); was = self.read("config.json"); way = (REPO / "site/self-host.html").read_text().split("<h3>With Docker</h3>")[1]; line = html.unescape(re.sub("<[^>]+>", "", re.search(r'<span>("speech".*?)</span>', way)[1]))
        now = was[:was.index('"speech"')] + line + "\n}\n"; seen = json.loads(now, object_pairs_hook=lambda p: (self.assertEqual(len(dict(p)), len(p)), dict(p))[1]); self.assertEqual(seen["speech"], {"vendor": "gemini", "key_command": "printenv SPEECH_KEY"}); self.assertEqual(seen["backup"], {"to": "/backup"})
