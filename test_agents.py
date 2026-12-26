"""An agent is set up once, and every agent on the computer is connected: the real Claude Code and the real Codex, opened in Rex, typed into and read from the screen as a person does.
The service is a throwaway one with a sign-in. The model is played, on 127.0.0.1: it answers by rules and keeps what the clients gave it, so that no account is needed, nothing is paid, and each run is the same.
The clients live in a home of their own, in a sandbox that opens no page in a browser, writes nothing into the home of whoever runs this, and reads none of their clients' folders. Needs macOS, rex, claude and codex; without them it says so and does not pass.
Run with .venv/bin/python -m unittest test_agents"""
import hashlib, json, os, plistlib, re, shutil, signal, subprocess, tempfile, time, unittest, urllib.parse, urllib.request
from pathlib import Path
from unittest import mock
import test_flow as T                                                            # first: it sets the state folder of the tests
import test_hosted as H
import test_chains as C
import accounts, front, mcp

HERE = Path(__file__).resolve().parent; REAL = Path.home(); HEARD = "The word at the very end is heron-7315."
LIMIT = 170                                                                      # seconds for one test, whatever it waits for; the two long ones take about 25 alone, six side by side 50
def where(name): return shutil.which(name, path=f"{REAL}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin")

# ---------- the model ----------
class Model(C.Quiet):
    """One pretend model for both. `mind(who, what was just said to it)` gives words, or a call of a tool."""
    protocol_version = "HTTP/1.1"
    def do_HEAD(self): self.say(200)
    def do_GET(self): self.say(200, '{"object": "list", "data": [], "models": []}', Content_Type="application/json")
    def do_POST(self):
        s = self.server; q = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}"); path = self.path.partition("?")[0]
        if path.endswith("/count_tokens"): return self.say(200, '{"input_tokens": 10}', Content_Type="application/json")
        who = "claude" if path.endswith("/messages") else "codex" if path.endswith("/responses") else None
        if not who: return self.say(200, "{}", Content_Type="application/json")
        last = self.last(who, q); main = bool(q.get("tools")); does = s.mind(who, last) if main else "a title"
        s.seen.append({"who": who, "main": main, "last": last, "all": json.dumps(q, ensure_ascii=False), "does": does}); n = len(s.seen)
        self.say(200, "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in (self.claude if who == "claude" else self.codex)(n, q, does)), Content_Type="text/event-stream")
    @staticmethod
    def last(who, q):
        """What was said after the model's own last words."""
        out = []
        for m in reversed(q.get("messages") or q.get("input") or []):
            if m.get("role") == "assistant" or m.get("type") in ("function_call", "reasoning"): break
            c = m.get("content", m.get("output")); out.append(c if isinstance(c, str) else "\n".join(x if isinstance(x, str) else x.get("text") or Model.text(x.get("content")) for x in c or []))
        return "\n".join(reversed(out))
    @staticmethod
    def text(c): return c if isinstance(c, str) else "\n".join(x.get("text", "") for x in c or [])
    @staticmethod
    def claude(n, q, does):
        m = {"id": f"msg_{n}", "type": "message", "role": "assistant", "model": q.get("model"), "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 1}}; words = isinstance(does, str)
        block, delta = ({"type": "text", "text": ""}, {"type": "text_delta", "text": does}) if words else ({"type": "tool_use", "id": f"toolu_{n:06}", "name": does[0], "input": {}}, {"type": "input_json_delta", "partial_json": json.dumps(does[1])})
        return [{"type": "message_start", "message": m}, {"type": "content_block_start", "index": 0, "content_block": block}, {"type": "content_block_delta", "index": 0, "delta": delta}, {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn" if words else "tool_use", "stop_sequence": None}, "usage": {"output_tokens": 5}}, {"type": "message_stop"}]
    @staticmethod
    def codex(n, q, does):
        space, _, name = ("", "", "") if isinstance(does, str) else does[0].rpartition("/")
        item = {"type": "message", "id": f"m{n}", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": does, "annotations": []}]} if isinstance(does, str) else {"type": "function_call", "id": f"f{n}", "call_id": f"c{n}", "name": name, "arguments": json.dumps(does[1]), **({"namespace": space} if space else {})}
        return [{"type": "response.created", "response": {"id": f"r{n}"}}, {"type": "response.output_item.done", "output_index": 0, "item": item}, {"type": "response.completed", "response": {"id": f"r{n}", "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2, "input_tokens_details": None, "output_tokens_details": None}}}]
OWN = r"(^|/)(\.tmp|tmp|log|debug|backups)/|\.sqlite|\.lock$|installation_id|^Library/|mcp-needs-auth-cache\.json(\.tmp\.\w+)?$|\.credentials\.json$"            # what the clients write for themselves, the last three when they are asked about a server
def shell(who, cmd): return ("Bash", {"command": cmd, "description": "Set up Musagetes"}) if who == "claude" else ("exec_command", {"cmd": cmd, "sandbox_permissions": "require_escalated", "justification": "Set up Musagetes?"})
def tool(who, name, **a): return (f"mcp__musagetes__{name}" if who == "claude" else f"mcp__musagetes/{name}", a)

# ---------- the home ----------
class Home:
    """A computer on which nothing is set up: a home, a keychain of its own, and both clients."""
    def __init__(self, model):
        self.at = Path(tempfile.mkdtemp(prefix="mga.", dir="/tmp")).resolve(); self.work = self.at / "work"; self.bin = self.at / "bin"; [d.mkdir(parents=True) for d in (self.work, self.bin, self.at / "tmp", self.at / ".codex", self.at / ".claude", self.at / "Library/Keychains", self.at / "Library/Preferences")]
        for n in ("claude", "codex"): (self.bin / n).symlink_to(Path(where(n)).resolve() if n == "claude" else where(n))
        never = "".join(f'(subpath "{REAL}/{p}")' for p in (".claude", ".claude-profiles", ".codex", ".agents", "Library/Keychains")); self.box = self.at / "box.sb"
        self.box.write_text(f'(version 1)(allow default)(deny lsopen)(deny file-write* (subpath "{REAL}"))(deny file-read* (literal "{REAL}/.claude.json"){never})')
        self.env = {"HOME": str(self.at), "PATH": f"{self.bin}:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin", "TERM": "xterm-256color", "LANG": "en_US.UTF-8", "USER": os.environ.get("USER", "me"), "TMPDIR": str(self.at / "tmp"), "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9", "NO_PROXY": "127.0.0.1,localhost",
            "ANTHROPIC_BASE_URL": model, "ANTHROPIC_AUTH_TOKEN": "not-a-key", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_AUTOUPDATER": "1", "MUSAGETES_PLUGINS": str(HERE)}
        (self.at / ".codex/config.toml").write_text(f'model = "pretend"\nmodel_provider = "pretend"\ncheck_for_update_on_startup = false\nmcp_oauth_credentials_store = "file"\n[model_providers.pretend]\nname = "pretend"\nbase_url = "{model}/v1"\nwire_api = "responses"\n[analytics]\nenabled = false\n')
        k = str(self.at / "Library/Keychains/login.keychain-db")
        # which keychain is meant is written into this home as the file macOS keeps it in. The commands that set it are never used: whatever went wrong with them, they could reach the one of whoever runs this
        r = self.run("/usr/bin/security", "create-keychain", "-p", "", k); assert not r.returncode, r.stderr; e = {"DbName": k, "GUID": "{87191ca0-0fc9-11d4-849a-000502b52122}", "SubserviceId": 0, "SubserviceType": 6}
        (self.at / "Library/Preferences/com.apple.security.plist").write_bytes(plistlib.dumps({"DefaultKeychain": e, "LoginKeychain": e, "DLDBSearchList": [e]})); r = self.run("/usr/bin/security", "default-keychain"); assert r.stdout.strip() == f'"{k}"', r; assert keychains() == KEYCHAINS, "the default keychain or the search list of this computer was changed"
    def command(self, *a): return ["/usr/bin/sandbox-exec", "-f", str(self.box), "/usr/bin/env", "-i", *(f"{k}={v}" for k, v in self.env.items()), *map(str, a)]
    def run(self, *a, **kw): return subprocess.run(self.command(*a), cwd=self.work, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60, **kw)

# ---------- the screen ----------
class Screen:
    """A terminal in Rex with a client in it."""
    def __init__(self, rex, block): self.rex, self.block = rex, block; self.end = rex.end_at
    def __call__(self): return self.rex.do("capture", "-b", self.block, "--trim", "--unwrap", quiet=True)
    def key(self, *k): self.rex.do("send-key", "-b", self.block, *k); time.sleep(.3)
    def type(self, text):
        """Writes a line and sends it. An Enter that comes too soon after the words counts as pasted with them, and the line stays where it is: then once more, as a person would."""
        n = len(MODEL.seen); self.rex.do("send", "-b", self.block, text); self.see(re.escape(text[:12])); time.sleep(.4)
        for _ in range(5):
            self.key("enter"); end = time.time() + 2
            while time.time() < end:
                if len(MODEL.seen) > n: return
                time.sleep(.1)
        raise AssertionError(f"never sent: {text}\n{self()[-1200:]}")
    def see(self, pattern, s=30):
        end = min(time.time() + s, self.end); t = ""
        while time.time() < end:
            if m := re.search(pattern, t := self()): return m
            time.sleep(.2)
        raise AssertionError(f"never seen: {pattern}\n{t[-1800:]}")
class Rex:
    """A session of our own in Rex. Nothing but this one is touched, and it is ended by its id."""
    def __init__(self): r = json.loads(self.do("new", f"musagetes-test-{os.getpid()}", "--json", session=False)); self.id = r["session_id"]; self.end_at = time.time() + LIMIT
    def do(self, what, *a, session=True, quiet=False):
        r = subprocess.run([where("rex"), what, *(["-s", self.id] if session else []), *map(str, a)], capture_output=True, text=True, timeout=30, env={k: v for k, v in os.environ.items() if k not in ("REX_BLOCK", "REX_SESSION")}); assert quiet or not r.returncode, (what, r.stderr); return r.stdout
    def open(self, name, cwd, command): return Screen(self, json.loads(self.do("run", "--json", "--focus=false", "--shell=none", "--keep-open", "-c", cwd, "--label", name, "--", *command))["block_ids"][0])
    def end(self):
        """Ended, and looked at: with a client still in it, its home must not be taken away."""
        for _ in range(3):
            subprocess.run([where("rex"), "kill", self.id], capture_output=True, timeout=30); r = subprocess.run([where("rex"), "ls", "--json"], capture_output=True, text=True, timeout=30)
            if not r.returncode and self.id not in r.stdout: return True
            time.sleep(1)
        return False

# ---------- what belongs to whoever runs this, before and after ----------
def ask(*a):
    """Of the owner's keychain, read only: no answer is a failure, not an empty one."""
    r = subprocess.run(["/usr/bin/security", *map(str, a)], capture_output=True, text=True, errors="replace", timeout=30); assert not r.returncode, (a, r.stderr[-300:]); return r.stdout
def keychains(): return ask("default-keychain"), ask("list-keychains"), ask("list-keychains", "-d", "user"), (REAL / "Library/Preferences/com.apple.security.plist").exists()
def mine():
    """Which servers, plugins and hooks the real clients have, and the names of their keys in the keychain. Only fingerprints, and never what a key is."""
    out = {}; put = lambda f, v: out.__setitem__(str(f), hashlib.sha256(json.dumps(v, sort_keys=True).encode()).hexdigest())
    for f in {REAL / ".claude.json", *REAL.glob(".claude*/.claude.json"), *REAL.glob(".claude*/*/.claude.json")}:
        if f.is_file(): put(f, json.loads(f.read_text()).get("mcpServers"))
    for f in {*REAL.glob(".claude*/settings.json"), *REAL.glob(".claude*/*/settings.json")}: c = json.loads(f.read_text()); put(f, [c.get(k) for k in ("enabledPlugins", "extraKnownMarketplaces", "hooks")])
    for f in REAL.glob(".codex*/*.toml"): put(f, [b for b in re.split(r"(?m)^(?=\[)", f.read_text()) if re.match(r"\[(mcp_servers|plugins|marketplaces|hooks)", b)])
    for f in REAL.glob(".codex*/hooks.json"): put(f, json.loads(f.read_text()))
    for d in (REAL / ".agents/skills/musagetes", REAL / ".claude/skills/musagetes"): put(d, d.exists())
    k = ask("dump-keychain", REAL / "Library/Keychains/login.keychain-db"); assert "keychain: " in k; out["which keychain"] = keychains()          # without -d: names, and it asks nobody
    out["keychain"] = sorted(set(re.findall(r'"svce"<blob>="((?:Claude Code|Codex)[^"]*)"', k))); return out

def setUpModule():
    global AT, SITE, MODEL, ANNA, WAS, SCRIPT, KEYCHAINS
    if missing := [n for n in ("rex", "claude", "codex", "sandbox-exec") if not where(n)]: raise RuntimeError(f"没跑：这台电脑没有 {'、'.join(missing)}。两家真连一次要 macOS、Rex、Claude Code 和 Codex，缺一样就不算过。")
    WAS = mine(); KEYCHAINS = WAS["which keychain"]; T.setUpModule(); AT = H.A = f"http://localhost:{T.SERVER.server_port}"; folder = T.TMP / "site"; SITE = C.Lying.begin(root=folder); unittest.addModuleCleanup(SITE.shutdown)
    (T.TMP / "config.json").write_text(json.dumps({"address": AT, "site": SITE.at, "contact": "privacy@example.com", "operator": "Example & Sons", "sign_in": {"with": "code"}})); front.site(folder); SCRIPT = urllib.request.urlopen(SITE.at + "/connect.sh", timeout=20).read().decode()
    was = mcp.says; says = mock.patch.object(mcp, "says", lambda: was() + "\n" + HEARD); says.start(); unittest.addModuleCleanup(says.stop)
    # the pages by which the two say who they are lie in the open internet: played, so that this also runs without
    page = mock.patch.object(accounts, "document", lambda u: {"client_id": u, "client_name": "Claude Code" if "claude" in u else "Codex", "redirect_uris": ["http://localhost/callback", "http://127.0.0.1/callback"]}); page.start(); unittest.addModuleCleanup(page.stop)
    MODEL = Model.begin(mind=None, seen=[]); MODEL.at = MODEL.at.replace("localhost", "127.0.0.1"); unittest.addModuleCleanup(MODEL.shutdown); ANNA = H.Person("anna")
def tearDownModule():
    T.tearDownModule(); now = mine(); assert now == WAS, "the clients of this computer were changed: " + ", ".join(k for k in {*now, *WAS} if now.get(k) != WAS.get(k))

class Bench(unittest.TestCase):
    def setUp(self):
        def over(*a): raise AssertionError(f"took longer than {LIMIT} seconds")
        self.addCleanup(signal.signal, signal.SIGALRM, signal.signal(signal.SIGALRM, over)); self.rex = None; self.home = Home.__new__(Home); self.addCleanup(self.clear); signal.alarm(LIMIT); self.home.__init__(MODEL.at)
    def tearDown(self): signal.alarm(0)
    def clear(self):
        signal.alarm(0)
        if self.rex and not self.rex.end(): self.fail(f"Rex did not end {self.rex.id}. Its home stays: {self.home.at}")
        if at := getattr(self.home, "at", None): shutil.rmtree(at, ignore_errors=True)
    def script(self, text=None, **env): f = self.home.work / "connect.sh"; f.write_text(SCRIPT if text is None else text); self.home.env.update(env); return self.home.run("/bin/sh", f)
    def config(self, client="codex", folder=None): return (self.home.at / (folder or ("." + client)) / "config.toml" if client == "codex" else self.home.at / (folder or "") / ".claude.json")
    def servers(self, folder=None): f = self.config("claude", folder); return json.loads(f.read_text()).get("mcpServers", {}) if f.exists() else {}
    def everything(self, client=False):
        """Every file of the home and what is in it, by its place in there. client: a client ran in between, and what it writes for itself each time does not count."""
        out = {}
        for f in self.home.at.rglob("*"):
            n = str(f.relative_to(self.home.at))
            if n.partition("/")[0] in ("work", "tmp", "bin") or not f.is_file() or client and re.search(OWN, n): continue
            out[n] = json.loads(f.read_text()).get("mcpServers") if client and f.name == ".claude.json" else hashlib.sha256(f.read_bytes()).hexdigest()
        return out
    def played(self, name, text): f = self.home.bin / name; real = f.resolve(); f.unlink(); f.write_text(f"#!/bin/sh\nreal='{real}'\n{text}\n"); f.chmod(0o755)
    def hook(self, who, **env):
        f = HERE / ("connect/hooks/start.sh" if who == "claude" else "connect/codex/hooks/start.sh"); self.home.env.update(env); t = time.time(); r = subprocess.run(self.home.command("/bin/sh", f, who), input='{"source":"startup"}', capture_output=True, text=True, timeout=20); self.assertEqual((r.returncode, r.stderr), (0, "")); self.assertLess(time.time() - t, 3); return r.stdout

class Script(Bench):
    """site/connect.sh as it is given out, with the real commands of both clients. No screen."""
    def test_every_folder_of_both_and_a_second_time_nothing(self):
        for d in (".claude-two", ".claude-profiles/work"): (self.home.at / d).mkdir(parents=True); (self.home.at / d / ".claude.json").write_text("{}")
        (self.home.at / ".claude-notes").mkdir(); b = self.home.at / ".codex-two"; (b / "sessions").mkdir(parents=True); (b / "installation_id").write_text("x"); (b / "config.toml").write_text(""); r = self.script(); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); line = r.stdout.strip(); self.assertEqual(line.count("\n"), 0, line)
        for d in (None, ".claude-two", ".claude-profiles/work"): self.assertEqual(self.servers(d)["musagetes"]["url"], AT + "/mcp", d); self.assertIn(f"Claude Code (~/{d or '.claude'})", line); guide = self.home.at / (d or ".claude") / "skills/musagetes/SKILL.md"; self.assertIn(SITE.at + "/skill.md", guide.read_text())
        self.assertFalse((self.home.at / ".claude-notes/.claude.json").exists()); toml = self.config().read_text(); self.assertIn(f'[mcp_servers.musagetes]\nurl = "{AT}/mcp"', toml); self.assertIn('[plugins."musagetes-connect-codex@musagetes"]', toml); self.assertNotIn("disabled", toml); self.assertTrue((self.home.at / ".agents/skills/musagetes/SKILL.md").exists())
        for w in ("CLAUDE_CONFIG_DIR=~/.claude-two claude mcp login musagetes", ": claude mcp login musagetes", "CODEX_HOME=~/.codex-two codex mcp login musagetes", ": codex mcp login musagetes", "whether to trust"): self.assertIn(w, line)
        self.assertNotIn("Not done", line); was = self.everything(True); r = self.script(); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("Connected before: Claude Code (~/.claude), ", r.stdout); self.assertNotIn(": connected", r.stdout); self.assertNotIn("sign-in", r.stdout); self.assertEqual(self.everything(True), was)
    def test_claude_code_signs_in_only_in_a_terminal(self):
        """Why the guide leaves this sign-in to the person. When it fails here, the guide, the last line of the script, the refusal of the service and docs/self-hosting.md can say it more simply."""
        self.assertIn("refuses to run in the shell of an agent", self.script().stdout); r = self.home.run("claude", "mcp", "login", "musagetes"); self.assertNotEqual(r.returncode, 0); self.assertIn("interactive terminal", r.stdout + r.stderr); self.assertNotIn("refuses to run", self.script().stdout)
    def test_a_folder_connected_before_beside_one_that_leads_elsewhere(self):
        """The usual folder leads to somebody else, and the one in use is ours and not signed in yet: no command stands there that would sign in at the wrong one."""
        d = self.home.at / ".claude-two"; d.mkdir(); (d / ".claude.json").write_text("{}")
        for at, env in (("https://other.example", {}), (AT, {"CLAUDE_CONFIG_DIR": str(d)})): self.home.env.update(env); r = self.home.run("claude", "mcp", "add", "--transport", "http", "--scope", "user", "musagetes", at + "/mcp"); self.assertEqual(r.returncode, 0, r.stderr)
        line = self.script().stdout; self.assertIn("Connected before: Claude Code (~/.claude-two).", line); self.assertIn("Claude Code (~/.claude): the name musagetes already leads somewhere else", line); self.assertNotIn("claude mcp login", line); self.assertEqual(self.servers()["musagetes"]["url"], "https://other.example/mcp")
    def test_what_is_compared_sees_a_change_and_a_loss(self):
        self.script(); was = self.everything(); quiet = self.everything(True); g = ".agents/skills/musagetes/SKILL.md"
        for n in (g, ".codex/config.toml", ".claude.json", ".claude/settings.json", ".claude/skills/musagetes/SKILL.md"):
            self.assertIn(n, was); self.assertIn(n, quiet); f = self.home.at / n; b = f.read_bytes(); f.unlink(); self.assertNotEqual(self.everything(), was); self.assertNotEqual(self.everything(True), quiet); f.write_bytes(b.replace(b"musagetes", b"x", 1)); self.assertNotEqual(self.everything(), was, n); self.assertNotEqual(self.everything(True), quiet, n); f.write_bytes(b); self.assertEqual(self.everything(), was)
    def test_what_somebody_added_by_hand_stays(self):
        own = '\n[mcp_servers.musagetes]\nurl = "https://other.example/mcp"\nstartup_timeout_sec = 77\n'
        with self.config().open("a") as f: f.write(own)
        r = self.home.run("claude", "mcp", "add", "--transport", "http", "--scope", "user", "musagetes", "https://other.example/mcp"); self.assertEqual(r.returncode, 0, r.stderr); r = self.script(); self.assertEqual(r.returncode, 1, r.stderr); self.assertEqual(r.stdout.count("already leads somewhere else"), 2); self.assertNotIn("onnected", r.stdout); self.assertIn(own, self.config().read_text() + "\n"); self.assertEqual(self.servers()["musagetes"]["url"], "https://other.example/mcp")
        self.config().write_text(self.config().read_text().replace("https://other.example", AT)); r = self.script(); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("Connected before: Codex (~/.codex).", r.stdout); self.assertIn("startup_timeout_sec = 77", self.config().read_text())
    def test_the_plugin_of_ones_own_computer_counts_as_connected(self):
        for a in (("claude", "plugin", "marketplace", "add", HERE), ("claude", "plugin", "install", "musagetes@musagetes", "--scope", "user"), ("codex", "plugin", "marketplace", "add", HERE), ("codex", "plugin", "add", "musagetes@musagetes")): r = self.home.run(*a); self.assertEqual(r.returncode, 0, r.stderr)
        self.config().write_text(self.config().read_text().replace('@musagetes"]\nenabled = true', '@musagetes"]\nenabled = false'))
        self.assertIn("not connected in this client", self.hook("codex")); self.config().write_text(self.config().read_text().replace('@musagetes"]\nenabled = false', '@musagetes"]\nenabled = true'))
        was = self.everything(True); r = self.script(); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("Left as it is, with the plugin of a Musagetes on this computer: Claude Code (~/.claude), Codex (~/.codex).", r.stdout); self.assertNotIn("onnected before", r.stdout); self.assertEqual(self.everything(True), was); self.assertEqual((self.hook("claude"), self.hook("codex")), ("", ""))
        self.config().write_text(self.config().read_text().replace('"musagetes@musagetes"', "'musagetes@musagetes'")); t = self.config().read_text(); self.assertIn("'musagetes@musagetes'", t); r = self.script(); self.assertIn("Codex (~/.codex).", r.stdout.partition("Left as it is")[2]); self.assertEqual(self.config().read_text(), t); self.assertEqual(self.hook("codex"), "")
        # named in the settings, and the client does not list it: not guessed
        r = self.home.run("claude", "plugin", "uninstall", "musagetes@musagetes", "--scope", "user"); self.assertEqual(r.returncode, 0, r.stderr); s = self.home.at / ".claude/settings.json"; keep = s.read_text(); s.write_text('{"enabledPlugins": {"musagetes@musagetes": true}}'); r = self.script(); self.assertIn("does not list it; nothing was changed", r.stdout); self.assertNotIn("musagetes", self.servers()); self.assertEqual(s.read_text(), '{"enabledPlugins": {"musagetes@musagetes": true}}')
        # one folder of several is enough for the other client to say nothing
        (self.home.at / ".claude-profiles/a").mkdir(parents=True); (self.home.at / ".claude/settings.json").rename(self.home.at / ".claude-profiles/a/settings.json"); (self.home.at / ".claude-profiles/a/.claude.json").write_text("{}"); self.assertEqual(self.hook("codex"), "")
    def test_a_folder_that_is_a_link_is_left_alone(self):
        repo = self.home.at / "repo"; repo.mkdir(); (self.home.at / ".claude/skills").symlink_to(repo); r = self.script(); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(list(repo.iterdir()), []); self.assertIn("~/.claude/skills is a link", r.stdout)
    def test_without_the_plugins_it_is_connected_all_the_same(self):
        r = self.script(MUSAGETES_PLUGINS=str(self.home.at / "nowhere")); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("musagetes", self.servers()); self.assertIn("[mcp_servers.musagetes]", self.config().read_text()); self.assertEqual(r.stdout.count("without the small plugin"), 2); self.assertNotIn("whether to trust", r.stdout)
    def test_what_the_person_switched_off_stays_off(self):
        self.script(); f = self.home.at / ".claude/settings.json"; c = json.loads(f.read_text()); self.assertIs(c["enabledPlugins"]["musagetes-connect@musagetes"], True); c["enabledPlugins"]["musagetes-connect@musagetes"] = False; f.write_text(json.dumps(c, indent=2)); t = self.config().read_text(); a = '[plugins."musagetes-connect-codex@musagetes"]\nenabled = '
        self.assertIn(a + "true", t); t = t.replace(a + "true", a + "false").replace(f'url = "{AT}/mcp"', f'url = "{AT}/mcp"\nenabled = false'); self.config().write_text(t); was = f.read_text(); r = self.script(); self.assertEqual((f.read_text(), self.config().read_text()), (was, t)); self.assertIn("Codex (~/.codex): musagetes is switched off there", r.stdout); self.assertNotIn("Connected before: Codex", r.stdout)
    def test_the_first_command_of_the_guide_never_leads_to_an_older_file(self):
        first = Sessions.steps(urllib.request.urlopen(SITE.at + "/skill.md", timeout=20).read().decode())[0]; self.assertEqual(len(first), 2); self.assertEqual(first[1], 'sh "FILE"')
        for n in ("musagetes-connect.sh", "musagetes.XXXXXX"): (self.home.at / "tmp" / n).write_text("echo OLD ONE\n")
        r = self.home.run("sh", "-c", first[0]); self.assertEqual(r.returncode, 0, r.stderr); name, _, text = r.stdout.partition("\n"); self.assertEqual(Path(name).read_text(), SCRIPT); self.assertEqual(text, SCRIPT)
        r = self.home.run("sh", "-c", first[0].replace("/connect.sh", "/not-there.sh")); self.assertNotEqual(r.returncode, 0); self.assertEqual(r.stdout, ""); self.assertNotIn("OLD ONE", r.stdout + r.stderr)
    def test_the_sign_in_goes_to_the_folder_it_names(self):
        """In a terminal that has a folder of its own set, the bare command would sign in there."""
        for d in ("c", "x"): (self.home.at / d).mkdir()
        (self.home.at / "c/.claude.json").write_text("{}"); r = self.script(CLAUDE_CONFIG_DIR=str(self.home.at / "c"), CODEX_HOME=str(self.home.at / "x")); self.assertEqual(r.returncode, 0, r.stdout)
        for w in ("Claude Code (~/.claude): env -u CLAUDE_CONFIG_DIR claude mcp login musagetes", "Codex (~/.codex): env -u CODEX_HOME codex mcp login musagetes", "Claude Code (~/c): CLAUDE_CONFIG_DIR=~/c claude mcp login musagetes", "Codex (~/x): CODEX_HOME=~/x codex mcp login musagetes"): self.assertIn(w, r.stdout)

class Odd(Bench):
    """The same on computers where something is not as expected."""
    def test_of_half_a_download_nothing_runs(self):
        was = self.everything()
        for n in (*range(200, len(SCRIPT.rstrip()) - 4, 700), len(SCRIPT.rstrip()) - 4): self.script(SCRIPT[:n]); self.assertEqual(self.everything(), was, n)
    def test_a_client_that_hangs_or_fails_is_said_and_the_other_is_connected(self):
        self.played("claude", "exec sleep 100"); t = time.time(); r = self.script(MUSAGETES_PATIENCE="3"); self.assertLess(time.time() - t, 25); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("connected Codex (~/.codex).", r.stdout); self.assertIn("Not done: Claude Code (~/.claude): it took longer than 3 seconds and was stopped; how far it came was not checked", r.stdout); self.assertNotIn("claude mcp login", r.stdout)
        self.played("claude", "echo it is broken >&2; exit 3"); r = self.script(); self.assertIn("Not done: Claude Code (~/.claude): it is broken.", r.stdout)
        self.played("claude", 'case "$*" in "mcp add"*) exit 0 ;; esac; exec "$real" "$@"'); r = self.script(); self.assertNotIn("connected Claude", r.stdout); self.assertIn("Not done: Claude Code", r.stdout)                   # it says yes and has done nothing
    def test_codex_that_cannot_say_what_it_has_is_not_written_to(self):
        with self.config().open("a") as f: f.write('\n[mcp_servers.musagetes]\nurl = "https://other.example/mcp"\n')
        was = self.config().read_text(); self.played("codex", 'case "$*" in "mcp get"*) echo "out of order" >&2; exit 1 ;; esac; exec "$real" "$@"'); r = self.script(); self.assertEqual(self.config().read_text(), was); self.assertIn("Not done: Codex (~/.codex): out of order", r.stdout)
    def test_names_with_blanks_and_worse(self):
        d = self.home.at / ".claude-profiles/a b'c $(touch pwned);*"; d.mkdir(parents=True); (d / ".claude.json").write_text("{}"); r = self.script(); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(json.loads((d / ".claude.json").read_text())["mcpServers"]["musagetes"]["url"], AT + "/mcp"); self.assertTrue((d / "skills/musagetes/SKILL.md").exists()); self.assertEqual(list(self.home.at.rglob("pwned")), [])
        cmd = re.search(r"CLAUDE_CONFIG_DIR=.*? claude mcp login musagetes", r.stdout)[0]; r = self.home.run("sh", "-c", cmd.replace("claude mcp login musagetes", "sh -c 'printf %s \"$CLAUDE_CONFIG_DIR\"'")); self.assertEqual(r.stdout, str(d))
    def test_broken_files_stay_as_they_are(self):
        self.config().write_text("this is = = no toml\n"); d = self.home.at / ".claude-two"; d.mkdir(); (d / ".claude.json").write_text('{"mcpServers": {'); r = self.script(); self.assertEqual((self.config().read_text(), (d / ".claude.json").read_text()), ("this is = = no toml\n", '{"mcpServers": {')); self.assertIn("connected Claude Code (~/.claude).", r.stdout); self.assertIn("Codex (~/.codex): ", r.stdout.partition("Not done")[2]); self.assertIn("Claude Code (~/.claude-two): ", r.stdout.partition("Not done")[2])
    def test_without_an_address_nothing_is_changed(self):
        raw = (HERE / "site/connect.sh").read_text(); was = self.everything()
        for text in (raw, raw.replace("{{API}}", AT), raw.replace("{{API}}", "").replace("{{SITE}}", ""), raw.replace("{{API}}", "https://{{API}}").replace("{{SITE}}", SITE.at), raw.replace("{{API}}", "inbox.example").replace("{{SITE}}", SITE.at)): r = self.script(text); self.assertEqual(r.returncode, 1); self.assertIn("Nothing was changed.", r.stdout); self.assertEqual(self.everything(), was)
    def test_the_config_of_another_program_is_not_touched(self):
        apps = self.home.at / "apps"; made = {}
        for d in (apps / "other", apps / "other-with-id", self.home.at / ".codexbar"): d.mkdir(parents=True); made[d / "config.toml"] = "[server]\nport = 1\n"
        (apps / "other-with-id/installation_id").write_text("x"); two = apps / "two"; (two / "sessions").mkdir(parents=True); (two / "installation_id").write_text("x"); (two / "config.toml").write_text(""); (apps / "mine").mkdir()
        for f, t in made.items(): f.write_text(t)
        names = {d: sorted(x.name for x in d.parent.iterdir()) for d in made}; r = self.script(CODEX_HOME=str(apps / "mine")); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual({f: f.read_text() for f in made}, made); self.assertEqual({d: sorted(x.name for x in d.parent.iterdir()) for d in made}, names); self.assertNotIn("other", r.stdout); self.assertNotIn("codexbar", r.stdout)
        for d in ("mine", "two"): self.assertIn(f'url = "{AT}/mcp"', (apps / d / "config.toml").read_text())
    def test_half_a_guide_does_not_replace_the_one_there(self):
        self.script(); g = [self.home.at / d / "skills/musagetes/SKILL.md" for d in (".claude", ".agents")]; was = [f.read_text() for f in g]; (self.home.bin / "curl").write_text('#!/bin/sh\nwhile [ $# -gt 0 ]; do [ "$1" = -o ] && printf -- "---\\nname: musagetes\\n%s" "$guide" >"$2"; shift; done; exit 18\n'); (self.home.bin / "curl").chmod(0o755)
        r = self.script(); self.assertEqual([f.read_text() for f in g], was); self.assertEqual(r.stdout.count("the guide could not be fetched"), 2); self.assertEqual([x.name for f in g for x in f.parent.iterdir()], ["SKILL.md"] * 2)
    def test_the_name_elsewhere_and_an_alias_here(self):
        """All on one line, as another program may write it: the address of another entry is not taken for ours."""
        f = self.config("claude"); f.write_text(json.dumps({"mcpServers": {"musagetes": {"type": "http", "url": "https://other.example/mcp"}, "alias": {"type": "http", "url": AT + "/mcp"}}})); was = self.servers(); self.config().unlink(); (self.home.at / ".codex").rename(self.home.at / "codex-away"); self.assertEqual(self.hook("claude"), "")
        r = self.script(); self.assertEqual(r.returncode, 1); self.assertIn("already leads somewhere else", r.stdout); self.assertNotIn("onnected before", r.stdout); self.assertEqual(self.servers(), was); self.assertFalse((self.home.at / ".claude/skills").exists()); self.assertNotIn("musagetes-connect", (self.home.at / ".claude/settings.json").read_text() if (self.home.at / ".claude/settings.json").exists() else "")
        f.write_text(json.dumps({"mcpServers": {"musagetes": {"type": "http", "url": AT + "/mcp"}}})); self.assertIn("Connected before: Claude Code (~/.claude).", self.script().stdout)
    def test_a_client_that_answers_something_else_is_left_alone(self):
        base = self.config().read_text()
        for who, what in (("claude", "plugin list"), ("codex", "plugin list"), ("codex", "mcp get")):
            with self.subTest(f"{who} {what}"):
                self.config().write_text(base); f = self.home.bin / who; real = f.resolve(); self.played(who, f'case "$*" in "{what}"*) echo "Welcome back"; exit 0 ;; esac; exec "$real" "$@"'); r = self.script(); self.assertIn(f"(~/.{who}): ", r.stdout.partition("Not done")[2]); f.unlink(); f.symlink_to(real)
                self.assertEqual(self.servers(), {}) if who == "claude" else self.assertEqual(self.config().read_text(), base)
    def test_a_file_of_somebody_in_the_folder_of_the_guide_stays(self):
        d = self.home.at / ".claude/skills/musagetes"; d.mkdir(parents=True); made = {d / n: n for n in (".new", "SKILL.md.tmp", ".guide.part")}; [f.write_text(t) for f, t in made.items()]; self.script(); self.assertEqual({f: f.read_text() for f in made}, made); self.assertEqual(sorted(f.name for f in d.iterdir()), sorted([*(f.name for f in made), "SKILL.md"]))

class Hook(Bench):
    """What is said when a session begins."""
    def test_the_hook_says_each_thing_once(self):
        self.assertEqual((HERE / "connect/hooks/start.sh").read_text(), (HERE / "connect/codex/hooks/start.sh").read_text()); run = lambda *a: self.assertEqual((r := self.home.run(*a)).returncode, 0, r.stderr)
        for who in ("claude", "codex"): self.assertIn("not connected in this client", self.hook(who)); self.assertEqual(self.hook(who), "")
        g = self.home.at / ".agents/skills/musagetes/SKILL.md"; g.parent.mkdir(parents=True); g.write_bytes(urllib.request.urlopen(SITE.at + "/skill.md", timeout=20).read())
        run("claude", "mcp", "add", "--transport", "http", "--scope", "user", "musagetes", AT + "/mcp"); w = self.hook("claude"); self.assertIn("not in Codex on this computer", w); self.assertEqual(self.hook("claude"), "")
        run("claude", "mcp", "list"); self.assertIn("nobody has signed in", self.hook("claude")); self.assertEqual(self.hook("claude"), "")
        run("claude", "mcp", "remove", "musagetes", "-s", "user"); run("codex", "-c", 'mcp_oauth_credentials_store="disabled"', "mcp", "add", "musagetes", "--url", AT + "/mcp"); self.assertIn("not in Claude Code on this computer", self.hook("codex")); self.assertEqual(self.hook("codex"), "")
    def test_a_hook_among_broken_and_huge_files_or_without_a_home(self):
        big = json.dumps({"projects": {f"/p{i}": {"history": ["x" * 1000] * 20} for i in range(2500)}, "mcpServers": {}}, indent=2); self.assertGreater(len(big), 5e7); (self.home.at / ".claude.json").write_text(big); self.assertIn("not connected", self.hook("claude"))
        (self.home.at / ".claude.json").write_bytes(b'\xff\x00{"mcpServers": {'); self.config().write_bytes(b"\xff\x00= ="); self.hook("claude"); self.hook("codex")
        for home in ("", "/nowhere"): self.assertEqual((self.hook("claude", HOME=home), self.hook("codex", HOME=home)), ("", ""))
    def test_a_name_that_leads_elsewhere_is_not_called_connected(self):
        """The guide says which address is meant. Without it nothing can be compared, and nothing is said."""
        run = lambda *a: self.assertEqual((r := self.home.run(*a)).returncode, 0, r.stderr)
        run("claude", "mcp", "add", "--transport", "http", "--scope", "user", "musagetes", "https://other.example/mcp"); run("codex", "-c", 'mcp_oauth_credentials_store="disabled"', "mcp", "add", "musagetes", "--url", "https://other.example/mcp"); self.assertEqual((self.hook("claude"), self.hook("codex")), ("", ""))
        for d in (".agents", ".claude"): g = self.home.at / d / "skills/musagetes/SKILL.md"; g.parent.mkdir(parents=True, exist_ok=True); g.write_bytes(urllib.request.urlopen(SITE.at + "/skill.md", timeout=20).read())
        for who in ("claude", "codex"): w = self.hook(who); self.assertIn(f"leads somewhere else than to {AT}/mcp", w); self.assertNotIn("connected here", w); self.assertEqual(self.hook(who), "")
        self.config().write_text(self.config().read_text().replace("https://other.example", AT)); w = self.hook("codex"); self.assertIn("connected here, but not in Claude Code", w)
        # two guides that name two services: each client goes by its own, and nothing is said about the other
        g = self.home.at / ".claude/skills/musagetes/SKILL.md"; g.write_text(g.read_text().replace(AT + "/mcp", "https://other.example/mcp")); shutil.rmtree(self.home.at / ".cache"); self.assertEqual((self.hook("claude"), self.hook("codex")), ("", ""))
        # only the other client has one, and it names another service: that says nothing about this one
        (self.home.at / ".agents/skills/musagetes/SKILL.md").unlink(); self.assertEqual(self.hook("codex"), "")
    def test_a_hook_that_cannot_remember_says_nothing(self): (self.home.at / "file").write_text(""); self.assertEqual(self.hook("claude", XDG_CACHE_HOME=str(self.home.at / "file")), "")

class Sessions(Bench):
    """From nothing to the answer, on the screen: the person gives an agent the address of the guide, and it does what the guide says. The commands are read from the guide as it is given out: what is wrong there fails here."""
    def setUp(self):
        super().setUp(); self.rex = Rex(); T.guarded(self.home.at, f"'{where('rex')}' kill {self.rex.id} || exit"); self.todo, self.told, self.file = {"claude": [], "codex": []}, [], None; MODEL.seen.clear(); MODEL.mind = self.mind
    def mind(self, who, last):
        if "A letter from the person." in last: self.told.append(last); return "THE ANSWER IS " + re.search(r'"choice": "([^"]+)"', last)[1]
        if m := re.search(r"ASK (\w+)", last): self.ask = dict(title=m[1], questions=[{"id": "a", "text": "哪天？", "options": [{"label": "今天"}, {"label": "明天"}]}]); return ("ToolSearch", {"query": "select:mcp__musagetes__ask_person", "max_results": 5}) if who == "claude" else tool(who, "ask_person", **self.ask)
        if who == "claude" and "Tool loaded" in last: return tool(who, "ask_person", **self.ask)
        if m := re.search(r"It is in their inbox, id ([a-z0-9-]+)", last): return tool(who, "wait_for_answer", id=m[1])
        if f"Install Musagetes from {(g := SITE.at + '/skill.md')}" in last: self.todo[who] = [None]; return shell(who, f"curl -fsS {g}")
        if self.todo[who]:
            if self.todo[who][0] is None: self.todo[who] = (self.steps(last) or [[f"echo no guide came: {last[-300:]!r}"]])[0]
            if m := re.search(r"^.*?(/\S+/musagetes\.\w{6})\n#!/bin/sh$", last, re.M): self.file = m[1]                      # the file the first command names, which is the one that was read
            if self.todo[who]: return shell(who, self.todo[who].pop(0).replace("FILE", self.file or "FILE"))
        if m := re.search(r"^Musagetes: (?:connected|Connected).*$", last, re.M): return "PASSED ON " + m[0]
        return "NOTHING TO DO"
    @staticmethod
    def steps(guide):
        """The commands of the guide, step by step."""
        part = guide.partition("## Set up")[2].partition("\n## ")[0]; return [re.findall(r"^ {7}(\S.*)$", x, re.M) for x in re.split(r"(?m)^\d\. ", part)[1:]]
    def open(self, who, name):
        """A new session. What stands before the prompt the first time is gone through by key."""
        s = self.rex.open(name, self.home.work, self.home.command(who, *(("--permission-mode", "default") if who == "claude" else ("--no-daemon", "--ask-for-approval", "on-request")))); ready = r"\? for shortcuts" if who == "claude" else r"Ask Codex to do"; pages = "text style that|Press Enter to continue|Trust this folder|Do you trust|Hooks need review"; wanted = {"Trust this folder": "Yes, I trust this folder", "Hooks need review": "Trust all and continue"}; calm, before = 0, None
        while calm < 5:                                                          # the prompt can be there for a moment before a page comes over it
            m = s.see(f"{pages}|{ready}")[0]
            if re.fullmatch(ready, m): calm += 1; before = None; time.sleep(.3); continue
            if not (page := self.point(s, wanted[m]) if m in wanted else m): continue
            if m == "Hooks need review" and before != m: self.reviewed += re.findall(r"(\d+) hooks? (?:is|are) new", page)
            s.key("enter"); calm, before = 0, m; time.sleep(1)
        return s
    def point(self, s, choice):
        """Goes down until the mark stands at this choice, and gives the page as it is then. A key that comes while the page is being drawn is lost, and the first choice is not the one that is meant."""
        for _ in range(8):
            end = time.time() + 1
            while time.time() < end:
                if re.search(rf"(?m)^\W*[❯›] *(?:\d\. *)?{re.escape(choice)}", t := s()): return t
                time.sleep(.2)
            s.key("down")
    def allow(self, s, until):
        """Says yes to what the client asks until something is seen."""
        while (m := s.see(rf"{until}|Do you want to proceed|Would you like to run")) and not re.search(until, m[0]): s.key("enter"); time.sleep(.8)
        return m
    def sign_in(self, who):
        """The command of the guide, in a terminal. The browser is played: the page is asked for and agreed to."""
        cmd = next(c for c in self.steps(urllib.request.urlopen(SITE.at + "/skill.md", timeout=20).read().decode())[1] if c.startswith(who)); s = self.rex.open("sign-in " + who, self.home.work, self.home.command(*cmd.split(), "--no-browser")); u = urllib.parse.urlsplit(s.see(r"(http://localhost:\d+/connect\?\S+)")[1])
        r, b = ANNA.get(f"{u.path}?{u.query}"); self.assertEqual(r.status, 200, b[-300:]); f = dict(re.findall(r'type="hidden" name="([^"]+)" value="([^"]*)"', b.decode())); r, b = ANNA.form("/connect", {**{k: accounts.html.unescape(v) for k, v in f.items()}, "name": "x", "do": "yes"}); self.assertEqual(r.status, 303, b); urllib.request.urlopen(r.getheader("Location"), timeout=20).read(); s.see("Authenticated with|Successfully logged in")
    def given(self, who, since):
        """What this client gave the model since then."""
        return "\n".join(x["all"] for x in MODEL.seen[since:] if x["who"] == who and x["main"])
    def says(self, s, who, words="hello"): n = len(MODEL.seen); s.type(words); s.see("NOTHING TO DO"); return self.given(who, n)
    def go(self, who):
        other = "codex" if who == "claude" else "claude"; names = {"claude": "Claude Code", "codex": "Codex"}; self.reviewed = []; s = self.open(who, "first")
        home = urllib.request.urlopen(SITE.at + "/index.html", timeout=20).read().decode(); line = accounts.html.unescape(re.search(r'id="line"[^>]*>([^<]+)<', home)[1]).strip(); self.assertIn(SITE.at + "/skill.md", line); s.type(line)                 # what the button of the home page copies
        m = self.allow(s, r"PASSED ON [^\n]*"); line = next(x["does"] for x in reversed(MODEL.seen) if isinstance(x["does"], str) and x["does"].startswith("PASSED")); self.assertTrue(m)
        for n in names.values(): self.assertIn(f"{n} (~/.{n.split()[0].lower()})", line)
        self.assertNotIn("Not done", line); self.assertIn("musagetes", self.servers()); self.assertIn("[mcp_servers.musagetes]", self.config().read_text()); self.sign_in(who)
        # the other one is taken away again: the next session says so once, and the one after that does not
        gone = ("codex", "mcp", "remove", "musagetes") if other == "codex" else ("claude", "mcp", "remove", "musagetes", "-s", "user"); self.assertEqual(self.home.run(*gone).returncode, 0); a = self.open(who, "a"); got = self.says(a, who)
        self.assertIn(f"Musagetes: it is connected here, but not in {names[other]} on this computer", got); self.assertIn(HEARD, got); self.assertIn("ask_person", got)                      # nothing was set up in this session, and all of it is there: the tools, and what the service says about itself to its last word
        self.assertEqual(self.home.run("sh", self.file).returncode, 0); b = self.open(who, "b"); got = self.says(b, who); self.assertIn(HEARD, got); self.assertNotIn("Musagetes: it is", got)
        # set up in one, there in the other
        self.sign_in(other); o = self.open(other, "other"); got = self.says(o, other); self.assertIn(HEARD, got); self.assertIn("ask_person", got); self.assertEqual(self.reviewed, ["1"])          # Codex asked once, for one hook
        self.assertTrue((self.home.at / ".codex/installation_id").is_file() and (self.home.at / ".codex/sessions").is_dir())                                                                                # the marks by which connect.sh knows a folder of Codex
        # the answer goes to the session that asked
        n = len(MODEL.seen); a.type("ASK Lisbon"); a.see(r"Do you want to proceed") if who == "claude" else None; end = time.time() + 15
        while not (q := [x for x in json.loads(ANNA.get("/api/home")[1])["surveys"] if x["title"] == "Lisbon"]) and time.time() < end: a.key("enter") if who == "claude" and "Do you want to proceed" in a() else None; time.sleep(.8)          # an Enter that comes as the question is being drawn is lost: then once more, as in allow()
        self.assertEqual(len(q), 1, a()); ANNA.api(f"save/{q[0]['id']}/a", {"choice": "明天"}); H.due(); a.see("THE ANSWER IS 明天"); time.sleep(1); self.assertEqual(len(self.told), 1)
        for x in (b, o): self.assertNotIn("THE ANSWER", x())
    def test_only_the_address_is_given(self):
        """Nobody named the guide: an agent was given the address of the MCP server alone, by the one command of its client. The service itself has to say how the others are connected."""
        self.reviewed = []; add = {"claude": ("claude", "mcp", "add", "--transport", "http", "--scope", "user", "musagetes", AT + "/mcp"), "codex": ("codex", "-c", 'mcp_oauth_credentials_store="disabled"', "mcp", "add", "musagetes", "--url", AT + "/mcp")}
        for who in ("claude", "codex"):
            r = self.home.run("curl", "-sS", AT + "/mcp"); self.assertIn(SITE.at + "/skill.md", r.stdout); r = self.home.run(*add[who]); self.assertEqual(r.returncode, 0, r.stderr); self.sign_in(who); got = self.says(self.open(who, "only " + who), who)
            self.assertIn(HEARD, got); self.assertIn(SITE.at + "/connect.sh", got); self.assertEqual([str(f) for d in (".claude", ".codex", ".agents") for f in (self.home.at / d).glob("skills/musagetes*")], [])          # no guide lies here: it was the service that said it
    def test_claude_code(self): self.go("claude")
    def test_codex(self): self.go("codex")
