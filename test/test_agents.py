"""An agent is set up once, and every agent on the computer is connected: the real Claude Code and the real Codex, opened in Rex, typed into and read from the screen as a person does.
The service is a throwaway one with a sign-in. The model is played, on 127.0.0.1: it answers by rules and keeps what the clients gave it, so that no account is needed, nothing is paid, and each run is the same.
The clients live in a home of their own, in a sandbox that opens no page in a browser, writes nothing into the home of whoever runs this, and reads none of their clients' folders. Needs macOS, rex, claude and codex; without them it says so and does not pass.
Run in test/ with ../.venv/bin/python -m unittest test_agents"""
import hashlib, json, os, plistlib, re, shlex, shutil, signal, subprocess, tempfile, threading, time, unittest, urllib.parse, urllib.request, uuid
from pathlib import Path
from here import REPO
from unittest import mock
import test_flow as T                                                            # first: it sets the state folder of the tests
import test_hosted as H
import test_chains as C
import accounts, copies, front, mcp

REAL = Path.home(); HEARD = "The word at the very end is heron-7315."; THREE = ("capability-map", "massive-bug-miner", "slim-ci")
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
        last = self.last(who, q); main = bool(q.get("tools")); s.given = json.dumps(q, ensure_ascii=False) if main else s.given; does = s.mind(who, last) if main else "a title"
        s.seen.append({"who": who, "main": main, "last": last, "all": s.given if main else json.dumps(q, ensure_ascii=False), "does": does}); n = len(s.seen)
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
CONNECT = r"(http://localhost:\d+/connect\?\S+)"
def shell(who, cmd): return ("Bash", {"command": cmd, "description": "Set up Musagetes"}) if who == "claude" else ("exec_command", {"cmd": cmd, "sandbox_permissions": "require_escalated", "justification": "Set up Musagetes?"})
def tool(who, name, /, **a): return (f"mcp__musagetes__{name}" if who == "claude" else f"mcp__musagetes/{name}", a)

# ---------- the home ----------
class Home:
    """A computer on which nothing is set up: a home, a keychain of its own, and both clients."""
    def __init__(self, model, clients=("claude", "codex")):
        self.at = Path(tempfile.mkdtemp(prefix="mga.", dir="/tmp")).resolve(); self.work = self.at / "work"; self.bin = self.at / "bin"; [d.mkdir(parents=True) for d in (self.work, self.bin, self.at / "tmp", self.at / ".codex", self.at / ".claude", self.at / "Library/Keychains", self.at / "Library/Preferences")]
        for n in clients: (self.bin / n).symlink_to(Path(where(n)).resolve() if n == "claude" else where(n))
        never = "".join(f'(subpath "{REAL}/{p}")' for p in (".claude", ".claude-profiles", ".codex", ".agents", "Library/Keychains")); self.box = self.at / "box.sb"
        self.box.write_text(f'(version 1)(allow default)(allow process-exec (literal "/bin/ps") (with no-sandbox))(deny lsopen)(deny file-write* (subpath "{REAL}"))(deny file-read* (literal "{REAL}/.claude.json"){never})')
        self.env = {"HOME": str(self.at), "PATH": f"{self.bin}:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin", "TERM": "xterm-256color", "LANG": "en_US.UTF-8", "USER": os.environ.get("USER", "me"), "TMPDIR": str(self.at / "tmp"), "HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9", "NO_PROXY": "127.0.0.1,localhost",
            "ANTHROPIC_BASE_URL": model, "ANTHROPIC_AUTH_TOKEN": "not-a-key", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_AUTOUPDATER": "1", "MUSAGETES_PLUGINS": str(REPO)}
        (self.at / ".codex/config.toml").write_text(f'model = "pretend"\nmodel_provider = "pretend"\ncheck_for_update_on_startup = false\nmcp_oauth_credentials_store = "file"\n[model_providers.pretend]\nname = "pretend"\nbase_url = "{model}/v1"\nwire_api = "responses"\n[analytics]\nenabled = false\n')
        k = str(self.at / "Library/Keychains/login.keychain-db")
        # which keychain is meant is written into this home as the file macOS keeps it in. The commands that set it are never used: whatever went wrong with them, they could reach the one of whoever runs this
        r = self.run("/usr/bin/security", "create-keychain", "-p", "", k); assert not r.returncode, r.stderr
        # by itself macOS locks a new one after five minutes. Every look of a client into it then opens a window and holds a thread of securityd until somebody clicks: at a hundred the keychains of the whole computer stand still
        r = self.run("/usr/bin/security", "set-keychain-settings", k); assert not r.returncode, r.stderr; r = self.run("/usr/bin/security", "show-keychain-info", k); assert not r.returncode and r.stderr.strip().endswith(" no-timeout"), r; e = {"DbName": k, "GUID": "{87191ca0-0fc9-11d4-849a-000502b52122}", "SubserviceId": 0, "SubserviceType": 6}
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
    was = mcp.says; says = mock.patch.object(mcp, "says", lambda who: was(who) + "\n" + HEARD); says.start(); unittest.addModuleCleanup(says.stop)
    # the pages by which the two say who they are lie in the open internet: played, so that this also runs without
    page = mock.patch.object(accounts, "document", lambda u: {"client_id": u, "client_name": "Claude Code" if "claude" in u else "Codex", "redirect_uris": ["http://localhost/callback", "http://127.0.0.1/callback"]}); page.start(); unittest.addModuleCleanup(page.stop)
    MODEL = Model.begin(mind=None, seen=[], given=""); MODEL.at = MODEL.at.replace("localhost", "127.0.0.1"); unittest.addModuleCleanup(MODEL.shutdown); ANNA = H.Person("anna")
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
        if at := getattr(self.home, "at", None): shutil.rmtree(at, ignore_errors=True); at.touch()          # an empty file: a program that only now begins to wait beside a session would make its folder anew, and wait there for 30 days
    def script(self, text=None, *option, **env): f = self.home.work / "connect.sh"; f.write_text(SCRIPT if text is None else text); self.home.env.update(env); return self.home.run("/bin/sh", f, *option)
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
        f = REPO / ("connect/hooks/start.sh" if who == "claude" else "connect/codex/hooks/start.sh"); self.home.env.update(env); t = time.time(); r = subprocess.run(self.home.command("/bin/sh", f, who), input='{"source":"startup"}', capture_output=True, text=True, timeout=20); self.assertEqual((r.returncode, r.stderr), (0, "")); self.assertLess(time.time() - t, 3); return r.stdout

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
        for a in (("claude", "plugin", "marketplace", "add", REPO), ("claude", "plugin", "install", "musagetes@musagetes", "--scope", "user"), ("codex", "plugin", "marketplace", "add", REPO), ("codex", "plugin", "add", "musagetes@musagetes")): r = self.home.run(*a); self.assertEqual(r.returncode, 0, r.stderr)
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
        first = Sessions.steps(urllib.request.urlopen(SITE.at + "/skill.md", timeout=20).read().decode())[0]; self.assertEqual(first[1:], ['sh "FILE"', 'sh "FILE" --skills', 'sh "FILE" --only'])
        for n in ("musagetes-connect.sh", "musagetes.XXXXXX"): (self.home.at / "tmp" / n).write_text("echo OLD ONE\n")
        r = self.home.run("sh", "-c", first[0]); self.assertEqual(r.returncode, 0, r.stderr); name, _, text = r.stdout.partition("\n"); self.assertEqual(Path(name).read_text(), SCRIPT); self.assertEqual(text, SCRIPT)
        r = self.home.run("sh", "-c", first[0].replace("/connect.sh", "/not-there.sh")); self.assertNotEqual(r.returncode, 0); self.assertEqual(r.stdout, ""); self.assertNotIn("OLD ONE", r.stdout + r.stderr)
    def line(self, **env):
        """The line under the last one, for the session this runs in, or None."""
        for k in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CLAUDE_CONFIG_DIR", "CODEX_HOME"): self.home.env.pop(k, None)
        r = self.script(**env); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertEqual(len(re.findall("(?m)^Musagetes: ", r.stdout)), 1); m = re.search(r"\n.*\n {4}(cd .+)\n\Z", r.stdout); self.assertEqual(r.stdout.count("\n"), 3 if m else 1, r.stdout); return m and m[1]
    def pasted(self, line):
        """What each command of the line gets, in a terminal that has nothing set: its folder, the setting, its words."""
        there = self.home.at / "seen"; there.mkdir(exist_ok=True); [self.put(there / n, f"""#!/bin/sh\nprintf '%s\\n' "$PWD" "${{CLAUDE_CONFIG_DIR-}}${{CODEX_HOME-}}" "$@" END\n""") for n in ("claude", "codex")]
        r = subprocess.run(["/bin/sh", "-c", line], cwd="/", env={"HOME": str(self.home.at), "PATH": f"{there}:/usr/bin:/bin"}, capture_output=True, text=True, timeout=20); self.assertEqual((r.returncode, r.stderr), (0, "")); return [x.split("\n") for x in r.stdout.removesuffix("END\n").replace("\nEND\n", "\0").rstrip("\n").split("\0")]
    def put(self, f, text): f.write_text(text); f.chmod(0o755)
    def test_the_line_that_signs_in_and_goes_on(self):
        """It is typed by nobody, so every name in it has to come through a shell as it is."""
        id = str(uuid.uuid4()); on = "Musagetes is connected. Go on with the setup."; odd = self.home.at / "it's $HOME `x` \"y\" 项目"; flat = lambda d: re.sub("[^A-Za-z0-9]", "-", str(d)); mark = lambda base, d: ((base / "projects" / flat(d)).mkdir(parents=True), (base / "projects" / flat(d) / f"{id}.jsonl").write_text("{}")); two = self.home.at / "my claude's"
        for d in (odd / "deep", two, self.home.at / "co dex"): d.mkdir(parents=True)
        (two / ".claude.json").write_text("{}"); self.home.work = odd; self.assertIsNone(self.line(CLAUDE_CODE_SESSION_ID=id)); mark(self.home.at / ".claude", odd); claude = [[str(odd), "", "mcp", "login", "musagetes"], [str(odd), "", "--resume", id, on]]
        for w in (odd, odd / "deep"): self.home.work = w; self.assertEqual(self.pasted(self.line(CLAUDE_CODE_SESSION_ID=id)), claude)          # also when the agent went down into a folder, and when the script runs once more
        mark(two, odd); self.assertEqual(self.pasted(self.line(CLAUDE_CODE_SESSION_ID=id, CLAUDE_CONFIG_DIR=str(two))), [[x[0], str(two), *x[2:]] for x in claude])
        self.home.work = odd; self.assertEqual(self.pasted(self.line(CODEX_THREAD_ID=id)), [[str(odd), "", "resume", id, on]]); (self.home.at / "co dex/config.toml").write_text(""); self.assertEqual(self.pasted(self.line(CODEX_THREAD_ID=id, CODEX_HOME=str(self.home.at / "co dex"))), [[str(odd), str(self.home.at / "co dex"), "resume", id, on]])
        for env in ({}, {"CLAUDE_CODE_SESSION_ID": id, "CODEX_THREAD_ID": id}, {"CLAUDE_CODE_SESSION_ID": "x; touch y"}, {"CODEX_THREAD_ID": "$(touch y)"}): self.assertIsNone(self.line(**env), env)          # nobody can tell which session: the words of before are enough
        self.home.work = self.home.at; self.assertIsNone(self.line(CLAUDE_CODE_SESSION_ID=id))          # the session was not begun here
    def test_the_sign_in_goes_to_the_folder_it_names(self):
        """In a terminal that has a folder of its own set, the bare command would sign in there."""
        for d in ("c", "x"): (self.home.at / d).mkdir()
        (self.home.at / "c/.claude.json").write_text("{}"); r = self.script(CLAUDE_CONFIG_DIR=str(self.home.at / "c"), CODEX_HOME=str(self.home.at / "x")); self.assertEqual(r.returncode, 0, r.stdout)
        for w in ("Claude Code (~/.claude): env -u CLAUDE_CONFIG_DIR claude mcp login musagetes", "Codex (~/.codex): env -u CODEX_HOME codex mcp login musagetes", "Claude Code (~/c): CLAUDE_CONFIG_DIR=~/c claude mcp login musagetes", "Codex (~/x): CODEX_HOME=~/x codex mcp login musagetes"): self.assertIn(w, r.stdout)

class Desk(Bench):
    """A session inside a desktop app, which sees what was added only once the whole app was closed and opened again. The app here is one of ours without a window, under a name nobody else has, and the script is given that name: no real app can be meant."""
    INSIDE = {"codex": {"CODEX_INTERNAL_ORIGINATOR_OVERRIDE": "Codex Desktop"}, "claude": {"CLAUDE_CODE_ENTRYPOINT": "claude-desktop"}}
    def setUp(self): super().setUp(); self.id = str(uuid.uuid4()); self.name = "app.musagetes.test." + uuid.uuid4().hex; self.link = "mgt" + uuid.uuid4().hex; self.means = "com.openai.codex"
    def app(self, stays=False):
        d = self.home.work / "My Apps/It's.app/Contents"; (d / "MacOS").mkdir(parents=True); self.log = self.home.at / "tmp/app.log"; self.log.touch(); self.at = d.parent; c = self.home.at / "tmp/app.m"
        (d / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": self.name, "CFBundleExecutable": "it", "CFBundlePackageType": "APPL", "LSUIElement": True, "CFBundleURLTypes": [{"CFBundleURLSchemes": [self.link]}]}))
        c.write_text("""#import <AppKit/AppKit.h>
void say(NSString *s) { FILE *f = fopen(LOG, "a"); fprintf(f, "%d %s\\n", getpid(), s.UTF8String); fclose(f); }
@interface It : NSObject <NSApplicationDelegate> @end
@implementation It
- (void)applicationDidFinishLaunching:(NSNotification *)n { say(@"open"); }
- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)a { say(@"asked to go"); return STAYS ? NSTerminateCancel : NSTerminateNow; }
- (void)application:(NSApplication *)a openURLs:(NSArray<NSURL *> *)u { say(u[0].absoluteString); }
@end
int main(void) { @autoreleasepool { NSApplication *a = NSApplication.sharedApplication; It *it = [It new]; a.delegate = it; [a run]; } }
"""); r = subprocess.run(["/usr/bin/clang", "-fobjc-arc", "-framework", "AppKit", f'-DLOG="{self.log}"', f"-DSTAYS={int(stays)}", "-o", d / "MacOS/it", c], capture_output=True, text=True); self.assertEqual(r.returncode, 0, r.stderr)
        self.addCleanup(self.gone); subprocess.run(["/usr/bin/open", "-g", self.at], check=True); return self.until(1, "open")[0]
    def seen(self): return [l.split(" ", 1) for l in self.log.read_text().splitlines()]
    def until(self, n, what, limit=40):
        """The numbers of the apps that said this, once there are so many."""
        end = time.time() + limit
        while len(got := [int(p) for p, w in self.seen() if w == what]) < n: self.assertLess(time.time(), end, self.seen()); time.sleep(.1)
        return got
    def runs(self, pid): return subprocess.run(["/bin/ps", "-o", "comm=", "-p", str(pid)], capture_output=True, text=True).stdout.strip() == str(self.at / "Contents/MacOS/it")
    def gone(self):
        for pid in {int(p) for p, _ in self.seen()}: self.runs(pid) and os.kill(pid, signal.SIGKILL)
        subprocess.run(["/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister", "-u", self.at], capture_output=True)
    def restart(self, who=None, **env):
        text = SCRIPT
        for real, ours in (("com.openai.codex", self.name if self.means == "com.openai.codex" else "app.musagetes.none"), ("com.anthropic.claudefordesktop", self.name if self.means != "com.openai.codex" else "app.musagetes.none"), ("codex://", self.link + "://")): self.assertEqual(text.count(real), 1); text = text.replace(real, ours)
        f = self.home.work / "connect.sh"; f.write_text(text); e = {**self.home.env, **(self.INSIDE[who] if who else {}), **env}          # not in the box of the others, which keeps every app from being opened. With --restart no client is started
        return subprocess.run(["/bin/sh", f, "--restart"], env=e, cwd=self.home.work, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
    def test_it_is_closed_and_opened_again_in_the_same_conversation(self):
        was = self.app(); r = self.restart("codex", CODEX_THREAD_ID=self.id); self.assertEqual((r.returncode, r.stderr), (0, "")); self.assertIn("ChatGPT closes in a few seconds and opens again", r.stdout); self.assertTrue(self.runs(was))          # the agent can still say so
        now = self.until(2, "open")[1]; self.assertNotEqual(now, was); self.assertFalse(self.runs(was)); self.until(1, f"{self.link}://threads/{self.id}"); self.assertEqual(sorted(w for _, w in self.seen()), sorted(["open", "asked to go", "open", f"{self.link}://threads/{self.id}"]))
        r = self.restart("claude", CLAUDE_CODE_SESSION_ID=self.id); self.assertIn("Claude cannot be closed", r.stdout); self.means = "com.anthropic.claudefordesktop"          # each means its own app and never the other
        r = self.restart("claude", CLAUDE_CODE_SESSION_ID=self.id); self.assertIn("Claude closes in a few seconds", r.stdout); self.until(3, "open"); self.assertFalse(self.runs(now)); time.sleep(1); self.assertEqual(sum("://" in w for _, w in self.seen()), 1)
    def test_one_that_does_not_close_by_itself_is_ended(self):
        was = self.app(stays=True); t = time.time(); self.restart("codex", CODEX_THREAD_ID=self.id); self.until(1, "asked to go"); self.assertTrue(self.runs(was)); self.until(2, "open"); self.assertFalse(self.runs(was)); self.assertGreater(time.time() - t, 14)
    def test_where_it_is_not_plain_nothing_is_closed(self):
        was = self.app(); both = {"CODEX_THREAD_ID": self.id, "CLAUDE_CODE_SESSION_ID": self.id}
        for who, env in ((None, both), ("codex", {}), ("codex", both), ("claude", both), (None, {"CODEX_THREAD_ID": self.id}), ("claude", {"CODEX_THREAD_ID": self.id}), ("codex", {"CLAUDE_CODE_SESSION_ID": self.id}), ("codex", {"CODEX_THREAD_ID": "x; touch y"}), ("codex", {"CODEX_THREAD_ID": self.id, **self.INSIDE["claude"]}), ("claude", {"CLAUDE_CODE_SESSION_ID": self.id, **self.INSIDE["codex"]})):
            with self.subTest(who=who, env=sorted(env)): r = self.restart(who, **env); self.assertEqual(r.returncode, 1); self.assertIn("does not run in the desktop app", r.stdout); self.assertIn("Cmd-Q", r.stdout); self.assertIn("Nothing was changed.", r.stdout)
        subprocess.run(["/usr/bin/open", "-g", "-n", self.at], check=True); two = self.until(2, "open"); r = self.restart("codex", CODEX_THREAD_ID=self.id); self.assertEqual(r.returncode, 1); self.assertIn("ChatGPT cannot be closed from here", r.stdout)          # two of them: which one is not known
        time.sleep(7); self.assertTrue(all(map(self.runs, two))); self.assertEqual([w for _, w in self.seen()], ["open", "open"])
    def test_without_the_word_nothing_is_closed(self):
        """The script was ended before it could say that it goes on: then the helper it left does nothing either."""
        was = self.app(); f = self.home.bin / "sleep"; f.write_text("#!/bin/sh\nkill -9 $PPID\n"); f.chmod(0o755); r = self.restart("codex", CODEX_THREAD_ID=self.id); self.assertEqual((r.returncode, r.stdout), (-9, "")); time.sleep(8); self.assertTrue(self.runs(was)); self.assertEqual([w for _, w in self.seen()], ["open"])
    def test_the_words_after_the_setup(self):
        """In the app the sign-in that counts there, and no line for a terminal. Elsewhere nothing of it."""
        app = "codex -c features.secret_auth_storage=true mcp login musagetes"; r = self.script(CODEX_THREAD_ID=self.id, **self.INSIDE["codex"]).stdout
        for w in (f"Codex (~/.codex): {app}", "in such an app, ChatGPT.", "with --restart"): self.assertIn(w, r)
        self.assertNotIn("codex resume", r); self.assertIn("quit as a whole", r); t = self.config().read_text(); self.config().write_text(t + '\n[mcp_servers.example]\ncommand = "true"\n[mcp_servers.example.env]\nname = "musagetes"\n')          # one before ours, with a setting that has our name
        r = self.script().stdout; self.assertIn("Connected before", r); self.assertIn(f"Codex (~/.codex): {app}", r); self.assertEqual(r.count("mcp login"), 1)          # connected, and still not signed in
        real = (self.home.bin / "codex").resolve(); other = '[\n  {\n    "name": "other",\n    "auth_status": "o_auth"\n  },\n  {\n    "name": "musagetes",\n    "auth_status": "%s"\n  }\n]'
        for how in ("echo broken >&2; exit 1", f"echo '{other % 'unknown'}'; exit 0", "echo '[]'; exit 0"):          # it fails, it does not know, or it does not name ours: neither a sign-in nor a restart, also when all is new
            for new in (False, True):
                with self.subTest(how, new=new):
                    if new: self.assertEqual(self.home.run(real, "mcp", "remove", "musagetes").returncode, 0)
                    self.played("codex", f'case "$*" in *"mcp list"*) {how} ;; esac; exec "$real" "$@"'); r = self.script().stdout; self.assertIn("whether the app is signed in could not be seen", r); self.assertEqual("connected Codex" in r, new); self.assertNotIn("mcp login", r); self.assertNotIn("--restart", r); self.assertNotIn("quit as a whole", r); (self.home.bin / "codex").unlink(); (self.home.bin / "codex").symlink_to(real)
        self.played("codex", f"""case "$*" in *"mcp list"*) echo '{other % 'o_auth'}'; exit 0 ;; esac; exec "$real" "$@" """); r = self.script().stdout; self.assertNotIn("mcp login", r); self.assertIn("--restart", r); (self.home.bin / "codex").unlink(); (self.home.bin / "codex").symlink_to(real)
        self.home.env.pop("CODEX_INTERNAL_ORIGINATOR_OVERRIDE"); r = self.script().stdout; self.assertNotIn("in such an app", r); self.assertNotIn("secret_auth_storage", r); self.assertIn(f"codex resume {self.id}", r)

class Stores(Bench):
    """Codex keeps a sign-in in one of two places, and looks only there: in a terminal the keychain, in the ChatGPT app a file of its own. The app starts it with this setting."""
    APP = ("-c", "features.secret_auth_storage=true")
    def test_a_sign_in_counts_only_where_it_was_made(self):
        self.config().write_text(self.config().read_text().replace('mcp_oauth_credentials_store = "file"\n', "")); r = self.home.run("codex", "-c", 'mcp_oauth_credentials_store="disabled"', "mcp", "add", "musagetes", "--url", AT + "/mcp"); self.assertEqual(r.returncode, 0, r.stderr)
        def seen(how): r = self.home.run("codex", *how, "mcp", "list", "--json"); self.assertEqual(r.returncode, 0, r.stderr); return next(x["auth_status"] for x in json.loads(r.stdout) if x["name"] == "musagetes")
        self.assertEqual([seen(()), seen(self.APP)], ["not_logged_in"] * 2)
        for how, then in (((), ["o_auth", "not_logged_in"]), (self.APP, ["o_auth", "o_auth"])): self.login(how); self.assertEqual([seen(()), seen(self.APP)], then)
        self.assertTrue((self.home.at / ".codex/secrets/mcp_oauth.age").exists())
    def login(self, how):
        p = subprocess.Popen(self.home.command("codex", *how, "mcp", "login", "musagetes", "--no-browser"), cwd=self.home.work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); self.addCleanup(lambda: p.poll() is None and p.kill()); said = ""
        while not (m := re.search(CONNECT, said)): l = p.stdout.readline(); self.assertTrue(l, said); said += l
        Sessions.agree(self, ANNA, m[1]); said += p.stdout.read(); self.assertEqual(p.wait(), 0, said); p.stdin.close(); p.stdout.close()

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
        raw = (REPO / "site/connect.sh").read_text(); was = self.everything()
        for text in (raw, raw.replace("{{API}}", AT), raw.replace("{{API}}", "").replace("{{SITE}}", ""), raw.replace("{{API}}", "https://{{API}}").replace("{{SITE}}", SITE.at), raw.replace("{{API}}", "inbox.example").replace("{{SITE}}", SITE.at)): r = self.script(text); self.assertEqual(r.returncode, 1); self.assertIn("Nothing was changed.", r.stdout); self.assertEqual(self.everything(), was)
    def test_the_config_of_another_program_is_not_touched(self):
        apps = self.home.at / "apps"; made = {}
        for d in (apps / "other", apps / "other-with-id", self.home.at / ".codexbar"): d.mkdir(parents=True); made[d / "config.toml"] = "[server]\nport = 1\n"
        (apps / "other-with-id/installation_id").write_text("x"); two = apps / "two"; (two / "sessions").mkdir(parents=True); (two / "installation_id").write_text("x"); (two / "config.toml").write_text(""); (apps / "mine").mkdir()
        for f, t in made.items(): f.write_text(t)
        names = {d: sorted(x.name for x in d.parent.iterdir()) for d in made}; r = self.script(CODEX_HOME=str(apps / "mine")); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual({f: f.read_text() for f in made}, made); self.assertEqual({d: sorted(x.name for x in d.parent.iterdir()) for d in made}, names); self.assertNotIn("/other", r.stdout); self.assertNotIn("codexbar", r.stdout)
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

class Keys(Bench):
    """The commands of docs/self-hosting.md for an agent with a key, one after the other as they stand there, from an empty folder. No screen and no browser. Docker is played: what comes behind `exec -T musagetes` runs here."""
    def test_both_come_in_with_a_key_and_hear_that_it_ended(self):
        part = (REPO / "docs/self-hosting.md").read_text().partition("### With a key instead")[2].partition("\nWhat an agent has")[0].replace("https://musagetes.example.org", AT).replace("musagetes key Anna", "musagetes key anna"); blocks = [re.sub(r"(?m)^ {4}", "", b) for b in re.findall(r"(?m)(?:^ {4}.*\n)+", part)]; self.assertEqual(len(blocks), 3); give, claude, codex = blocks
        ours = "".join(f"export {k}={shlex.quote(v)}\n" for k, v in os.environ.items() if k in ("MUSAGETES_STATE", "MUSAGETES_PORT", "MUSAGETES_DATABASE", "MUSAGETES_CONFIG", "MUSAGETES_SETTINGS")); f = self.home.bin / "docker"; f.write_text(f'#!/bin/sh\n[ "$1 $2 $3 $4 $5" = "compose exec -T musagetes musagetes" ] || exit 64\nshift 5; {ours}exec "{REPO}/.venv/bin/python" -B "{REPO}/server/client.py" "$@"\n'); f.chmod(0o755)
        sh = lambda c: self.home.run("sh", "-c", c); d = self.home.at / ".config/musagetes"; keys = lambda: {f.name: f.read_text().strip() for f in d.iterdir()}
        r = sh(give); self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", "")); was = keys(); self.assertEqual(sorted(was), ["claude.key", "codex.key"]); self.assertEqual({(d / n).stat().st_mode & 0o777 for n in was}, {0o600})
        r = sh("set -x\n" + give); self.assertEqual(r.returncode, 0); now = keys(); self.assertFalse(set(was.values()) & set(now.values())); [self.assertNotIn(k, r.stdout + r.stderr) for k in now.values()]                                        # new ones in their place
        r = sh(give.replace("key anna", "key nobody")); self.assertEqual((r.returncode, r.stdout), (1, "no key for Claude\nno key for Codex\n")); self.assertEqual(keys(), now)              # what was there is not emptied
        f = self.home.bin / "ssh"; f.write_text('#!/bin/sh\n[ "$1" = SERVER ] || exit 64\nshift; exec sh -c "$*"\n'); f.chmod(0o755); r = sh(give.replace("docker compose", "ssh SERVER cd / '&&' docker compose")); self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", "")); self.assertFalse(set(now.values()) & set(keys().values())); now = keys()
        for c in (claude, codex.splitlines()[0]): r = sh(c); self.assertEqual(r.returncode, 0, r.stderr)
        had = set(); MODEL.mind = lambda who, last: "DONE" if who in had or had.add(who) else tool(who, "ask_person", title=who, questions=[{"id": "day", "text": "哪天？", "options": [{"label": "今天"}]}])
        go = {"claude": 'claude -p go --allowedTools "mcp__musagetes__*"', "codex": codex.splitlines()[1].replace("exec codex", "exec codex exec --skip-git-repo-check --dangerously-bypass-approvals-and-sandbox go")}
        r = sh(go["codex"].replace("codex.key", "none.key")); self.assertNotEqual(r.returncode, 0); self.assertFalse(had)          # without a key it does not start
        for who, c in go.items(): r = sh("set -x\n" + c); [self.assertNotIn(k, r.stdout + r.stderr) for k in now.values()]; self.assertIn(who, [x[0] for x in H.sql("select title from musagetes.todo where person_id = %s", ANNA.who.person)], r.stdout + r.stderr)
        for f in self.home.at.rglob("*"):
            if f.is_file() and f.parent != d and not f.is_symlink(): b = f.read_bytes(); self.assertFalse([1 for k in now.values() if k.encode() in b], f)
        look = lambda: self.home.run("claude", "mcp", "get", "musagetes").stdout; self.assertIn("Connected", look()); self.assertEqual(sh(give).returncode, 0); self.assertIn("Connected", look())
        for w in ("Claude", "Codex"): accounts.key("anna", w, None, end=True)
        r = look(); self.assertIn("Failed to connect", r); self.assertIn("401", r); r = sh(go["codex"]); self.assertRegex(r.stdout + r.stderr, "(?i)musagetes.*(401|sign in|auth|failed)")
class Skills(Bench):
    """The plugin with the three skills: by its own command, and along with the connection. No screen."""
    def have(self, folder=None):
        """Which clients have it, each asked itself."""
        env = self.home.env; self.home.env = {**env, **({"CLAUDE_CONFIG_DIR": str(self.home.at / folder)} if folder else {})}
        try: return [w for w in (("claude",) if folder else ("claude", "codex")) if '"musagetes-skills@musagetes"' in self.home.run(w, "plugin", "list", "--json").stdout]
        finally: self.home.env = env
    def test_from_nothing_each_client_installs_it_and_sees_three(self):
        """The commands of the README, with this folder in place of the public address. Then a session of each: what the model is given names the three, each opens, and its programs start from where it was put."""
        said = re.findall(r"(?m)^ {4}((claude|codex) plugin marketplace add .*musagetes-skills@musagetes)$", (REPO / "README.md").read_text()); self.assertEqual([w for _, w in said], ["claude", "codex"])
        for c, _ in said: r = self.home.run("sh", "-c", re.sub(r"(marketplace add) \S+", rf"\1 '{REPO}'", c)); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.home.run("claude", "plugin", "details", "musagetes-skills@musagetes").stdout; self.assertIn("Skills (3)  " + ", ".join(THREE), r)
        for none in ("Agents (0)", "Hooks (0)", "MCP servers (0)", "LSP servers (0)"): self.assertIn(none, r)
        root = {}
        def mind(who, last):
            if m := re.search(r"OPEN ([\w-]+)", last): return ("Skill", {"skill": "musagetes-skills:" + m[1]}) if who == "claude" else ("exec_command", {"cmd": f"cat '{root['codex']}/{m[1]}/SKILL.md'"})
            return "NOTHING TO DO"
        MODEL.mind = mind; go = {"claude": ("claude", "-p"), "codex": ("codex", "exec", "--skip-git-repo-check", "--dangerously-bypass-approvals-and-sandbox")}
        for who in go:
            MODEL.seen.clear(); r = self.home.run(*go[who], "hello"); self.assertEqual(r.returncode, 0, r.stderr); got = next(x["all"] for x in MODEL.seen if x["who"] == who and x["main"])
            for n in THREE: self.assertIn("musagetes-skills:" + n, got)
            if who == "codex": at = re.search(r"\(file: (r\d+)/slim-ci/SKILL\.md\)", got)[1]; root[who] = re.search(rf"`{at}` = `([^`]+)`", got)[1]
            for n in THREE:
                with self.subTest(f"{who} {n}"):
                    MODEL.seen.clear(); r = self.home.run(*go[who], "OPEN " + n); self.assertEqual(r.returncode, 0, r.stderr); last = [x for x in MODEL.seen if x["main"]][-1]["last"]; body = (REPO / "skills/skills" / n / "SKILL.md").read_text().split("\n---\n", 1)[1]; self.assertIn(body.strip().splitlines()[0], last); self.assertIn(body.strip()[-60:], last)
                    at = Path(re.search(r"Base directory for this skill: (.+)", last)[1] if who == "claude" else f"{root[who]}/{n}"); self.assertEqual(copies.marks(copies.lies(at)), copies.marks(copies.lies(REPO / "skills/skills" / n)))
                    for f in sorted(at.glob("scripts/*.py")): r = self.home.run("python3", "-B", f, "--help"); self.assertNotIn("Traceback", r.stderr); self.assertTrue(r.returncode == 0 or f.name == "capabilities.py", r.stderr)          # that one has no help: without a table it says so
    def test_connected_with_and_without_them(self):
        """Without the option nothing is installed and the last line says that the question is open. The answer is kept, and nobody is asked again."""
        asks = "One question to the person is open"; answer = self.home.at / ".config/musagetes/skills"
        r = self.script(None, "--skill"); self.assertEqual(r.returncode, 1); self.assertIn("Nothing was changed.", r.stdout); self.assertEqual(self.servers(), {})
        r = self.script(); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn(asks, r.stdout); self.assertEqual(self.have(), []); self.assertFalse(answer.exists()); was = self.everything(True); self.assertIn(asks, self.script().stdout); self.assertEqual(self.everything(True), was)
        r = self.script(None, "--only"); self.assertNotIn(asks, r.stdout); self.assertEqual((answer.read_text(), self.have()), ("no\n", [])); self.assertEqual({k: v for k, v in self.everything(True).items() if k != ".config/musagetes/skills"}, was); was = self.everything(True); self.assertNotIn(asks, self.script().stdout); self.assertEqual(self.everything(True), was)
        r = self.script(None, "--skills"); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("The three skills are installed in Claude Code (~/.claude), Codex (~/.codex).", r.stdout); self.assertNotIn("Not done", r.stdout); self.assertEqual((answer.read_text(), self.have()), ("yes\n", ["claude", "codex"]))
        was = self.everything(True); r = self.script(None, "--skills"); self.assertIn("The three skills were there before in Claude Code (~/.claude), Codex (~/.codex).", r.stdout); self.assertNotIn("are installed in", r.stdout); self.assertEqual(self.everything(True), was); r = self.script(); self.assertNotIn(asks, r.stdout); self.assertNotIn("skills", r.stdout); self.assertEqual(self.everything(True), was)
    def test_after_a_yes_only_what_is_new_gets_them(self):
        """Taken away or switched off by the person: that stays. A client that comes later is connected with what they said."""
        r = self.script(None, "--skills"); self.assertNotIn("Not done", r.stdout); r = self.home.run("claude", "plugin", "uninstall", "musagetes-skills@musagetes", "--scope", "user"); self.assertEqual(r.returncode, 0, r.stderr); a = '[plugins."musagetes-skills@musagetes"]\nenabled = '; t = self.config().read_text(); self.assertIn(a + "true", t); self.config().write_text(t.replace(a + "true", a + "false"))
        d = self.home.at / ".claude-two"; d.mkdir(); (d / ".claude.json").write_text("{}"); r = self.script(); self.assertIn("The three skills are installed in Claude Code (~/.claude-two).", r.stdout); self.assertEqual(self.have(".claude-two"), ["claude"]); self.assertNotIn("claude", self.have()); self.assertIn(a + "false", self.config().read_text())
        r = self.script(None, "--skills"); self.assertIn("installed in Claude Code (~/.claude).", r.stdout); self.assertIn("Codex (~/.codex) has the three skills switched off, and they stay so", r.stdout); self.assertIn(a + "false", self.config().read_text())
    def test_a_list_of_the_same_name_from_elsewhere_stays_and_nothing_comes_from_it(self):
        """Somebody's own marketplace is called musagetes too, and has plugins with our names. With each option, and when a client's list cannot be read."""
        own = self.home.at / "own"; shutil.copytree(REPO / ".claude-plugin", own / ".claude-plugin"); [shutil.copytree(REPO / d, own / d) for d in ("plugin", "connect", "skills")]
        for w in ("claude", "codex"): r = self.home.run(w, "plugin", "marketplace", "add", own); self.assertEqual(r.returncode, 0, r.stderr)
        leads = lambda: [self.home.run(w, "plugin", "marketplace", "list", "--json").stdout for w in ("claude", "codex")]; was = leads(); self.assertTrue(all(str(own) in x for x in was))
        for o in ((), ("--only",), ("--skills",)):
            with self.subTest(o):
                r = self.script(None, *o); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(r.stdout.count("is without the small plugin: the name musagetes already leads somewhere else"), 2, r.stdout); self.assertEqual(r.stdout.count("is without the three skills: the name"), 2 * (o == ("--skills",)), r.stdout)
                self.assertEqual(leads(), was); self.assertEqual([re.findall(r"musagetes[a-z-]*@musagetes", self.home.run(w, "plugin", "list", "--json").stdout.split('"available"')[0]) for w in ("claude", "codex")], [[], []])
    def test_an_answer_behind_a_link_is_no_answer_and_stays(self):
        d = self.home.at / ".config/musagetes"; theirs = self.home.at / "theirs"; theirs.write_text("yes\n"); d.mkdir(parents=True); (d / "skills").symlink_to(theirs); r = self.script(); self.assertEqual(self.have(), []); self.assertIn("One question to the person is open", r.stdout)
        r = self.script(None, "--only"); self.assertIn("could not be written", r.stdout); self.assertEqual(theirs.read_text(), "yes\n"); (d / "skills").unlink(); d.rmdir(); (self.home.at / "folder").mkdir(); d.symlink_to(self.home.at / "folder")
        self.assertIn("could not be written", self.script(None, "--only").stdout); self.assertEqual(list((self.home.at / "folder").iterdir()), []); d.unlink(); d.mkdir(); (d / "skills").write_text("yes, but\n"); self.assertIn("One question", self.script().stdout)
        r = self.script(None, "--skills", "--only"); self.assertNotEqual(r.returncode, 0); self.assertIn("is no option", r.stdout); self.assertEqual(self.have(), [])
    def test_what_the_settings_name_and_the_list_does_not_show_is_left_alone(self):
        f = self.home.at / ".claude/settings.json"; c = json.loads(f.read_text()) if f.exists() else {}; c["enabledPlugins"] = {**c.get("enabledPlugins", {}), "musagetes-skills@musagetes": False, "musagetes-connect@musagetes": False}; f.write_text(json.dumps(c))
        t = self.config().read_text() + '[plugins."musagetes-skills@musagetes"]\nenabled = false\n[plugins."musagetes-connect-codex@musagetes"]\nenabled = false\n'; self.config().write_text(t); r = self.script(None, "--skills"); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(self.have(), [], r.stdout)
        self.assertEqual({k: v for k, v in json.loads(f.read_text())["enabledPlugins"].items()}, c["enabledPlugins"]); self.assertEqual(len(re.findall(r'plugins\."musagetes-[a-z-]+@musagetes"\]\nenabled = false', self.config().read_text())), 2)
    def test_the_folder_of_ones_own_computer_stays_where_it_is(self):
        """Both clients have the plugin of a Musagetes on this computer, from a folder that does not have the skills yet: nothing is put in its place. Once it has them, they come from there."""
        own = self.home.at / "own"; shutil.copytree(REPO / ".claude-plugin", own / ".claude-plugin"); [shutil.copytree(REPO / d, own / d) for d in ("plugin", "connect", "skills")]; f = own / ".claude-plugin/marketplace.json"; new = f.read_text(); old = json.loads(new); old["plugins"] = [p for p in old["plugins"] if p["name"] != "musagetes-skills"]; f.write_text(json.dumps(old))
        for a in (("claude", "plugin", "marketplace", "add", own), ("claude", "plugin", "install", "musagetes@musagetes", "--scope", "user"), ("codex", "plugin", "marketplace", "add", own), ("codex", "plugin", "add", "musagetes@musagetes")): r = self.home.run(*a); self.assertEqual(r.returncode, 0, r.stderr)
        leads = lambda: (json.loads(self.home.run("claude", "plugin", "marketplace", "list", "--json").stdout)[0]["path"], re.search(r'(?m)^source = "(.*)"$', self.config().read_text())[1]); was = leads(); r = self.script(None, "--skills"); self.assertEqual(r.stdout.count("is without the three skills"), 2, r.stdout); self.assertEqual((leads(), self.have()), (was, [])); self.assertFalse((self.home.at / ".config/musagetes/skills").exists())
        f.write_text(new); r = self.script(None, "--skills"); self.assertIn("The three skills are installed in Claude Code (~/.claude), Codex (~/.codex).", r.stdout); self.assertEqual((leads(), self.have()), (was, ["claude", "codex"])); self.assertEqual(self.servers(), {})

class Hook(Bench):
    """What is said when a session begins."""
    def test_the_hook_says_each_thing_once(self):
        run = lambda *a: self.assertEqual((r := self.home.run(*a)).returncode, 0, r.stderr)
        for who in ("claude", "codex"): self.assertIn("not connected in this client", self.hook(who)); self.assertEqual(self.hook(who), "")
        g = self.home.at / ".agents/skills/musagetes/SKILL.md"; g.parent.mkdir(parents=True); g.write_bytes(urllib.request.urlopen(SITE.at + "/card.md", timeout=20).read())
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
        for d in (".agents", ".claude"): g = self.home.at / d / "skills/musagetes/SKILL.md"; g.parent.mkdir(parents=True, exist_ok=True); g.write_bytes(urllib.request.urlopen(SITE.at + "/card.md", timeout=20).read())
        for who in ("claude", "codex"): w = self.hook(who); self.assertIn(f"leads somewhere else than to {AT}/mcp", w); self.assertNotIn("connected here", w); self.assertEqual(self.hook(who), "")
        self.config().write_text(self.config().read_text().replace("https://other.example", AT)); w = self.hook("codex"); self.assertIn("connected here, but not in Claude Code", w)
        # two guides that name two services: each client goes by its own, and nothing is said about the other
        g = self.home.at / ".claude/skills/musagetes/SKILL.md"; g.write_text(g.read_text().replace(AT + "/mcp", "https://other.example/mcp")); shutil.rmtree(self.home.at / ".cache"); self.assertEqual((self.hook("claude"), self.hook("codex")), ("", ""))
        # only the other client has one, and it names another service: that says nothing about this one
        (self.home.at / ".agents/skills/musagetes/SKILL.md").unlink(); self.assertEqual(self.hook("codex"), "")
    def test_a_hook_that_cannot_remember_says_nothing(self): (self.home.at / "file").write_text(""); self.assertEqual(self.hook("claude", XDG_CACHE_HOME=str(self.home.at / "file")), "")

def had(f):
    """The agent has the letter that this link was for."""
    try: return os.readlink(f) == "had"
    except OSError: return False
class Beside(Bench):
    """The program that waits beside a session of Codex. Codex is played: it says which server it has, and writes down what was queued. The service is played too, and says what `says` holds."""
    TICKET = os.urandom(12).hex(); AT = "/waiting/abcd1234.ef56/" + TICKET
    def setUp(self):
        super().setUp(); self.id_ = str(uuid.uuid4())[:-1] + "f"; self.ME = f"{self.id_}.abcd1234.ef56"          # of its own, for two runs on one computer see each other's programs
        self.came, self.says, self.seen = came, says, seen = [], ["wait 1"], []; ps = lambda: subprocess.run(["ps", "-axww", "-o", "command"], capture_output=True, text=True).stdout
        class Service(C.Quiet):
            def do_GET(self):
                came.append(self.path); s = says[0]; seen.append(ps()) if not seen else None
                if callable(s): return s(self)
                self.say(*s[:2], **(s[2] if s[2:] else {})) if isinstance(s, tuple) else self.say(200, s)
        s = Service.begin(); self.addCleanup(s.shutdown); self.addCleanup(shutil.rmtree, self.home.at / ".cache", True); self.service = s.at; self.dir = self.home.at / ".cache/musagetes/waiting"          # without its link each of them ends, whatever became of the test
        self.server(s.at + "/mcp"); self.codex(); self.put("sleep", "exec /bin/sleep .1")
    def put(self, name, text, folder=None): f = (folder or self.home.bin) / name; n = f.with_name(f".{name}"); n.write_text(f"#!/bin/sh\n{text}\n"); n.chmod(0o755); n.replace(f)          # in one step: a shell that looks for it just then would find the real one, and remember it
    def server(self, url, on=True): (self.home.at / "server").write_text(url if url[:1] in "{!" else json.dumps({"name": "musagetes", "enabled": on, "disabled_reason": None, "transport": {"type": "streamable_http", "url": url}}, indent=2))
    def codex(self, queue=""): h = self.home.at; self.put("codex", f"""case "$*" in "mcp get musagetes --json") cat '{h}/server'; exit $(cat '{h}/ends' || echo 0) ;; esac\nprintf '%s\\n' "$@" >>'{h}/called'\n{queue}""")
    def called(self): f = self.home.at / "called"; return f.read_text().splitlines() if f.exists() else []
    def there(self): return sorted(f.name for f in self.dir.glob("*") if f.name[0] != "." and not had(f))
    def until(self, f, s=12):
        end = time.time() + s
        while not (x := f()) and time.time() < end: time.sleep(.05)
        self.assertTrue(x, (self.came[-5:], self.there(), self.called())); return x
    def reply(self, u=None, **kw): return {"content": [{"type": "text", "text": "x"}], **({"_meta": {"musagetes/waiting": u or self.service + self.AT}}), **kw}
    def begin(self, response, n=1, **kw):
        """The hook, n times at the same moment, as Codex calls it. It says nothing and holds nobody up."""
        q = json.dumps({"session_id": self.id_, "turn_id": "t", "hook_event_name": "PostToolUse", "tool_input": {"title": None}, "tool_response": response, **kw}, separators=(",", ":"), ensure_ascii=False); q = json.dumps({k: v for k, v in json.loads(q).items() if v != "gone"}, separators=(",", ":"), ensure_ascii=False); t = time.time()
        ps = [subprocess.Popen(self.home.command("/bin/sh", REPO / "connect/codex/hooks/wait.sh"), cwd=self.home.work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(n)]
        for p in ps: threading.Thread(target=lambda p=p: (p.stdin.write(q), p.stdin.close()), daemon=True).start()
        for p in ps: self.assertEqual((p.stdout.read(), p.stderr.read(), p.wait(20)), ("", "", 0)); p.stdout.close(); p.stderr.close()
        self.assertLess(time.time() - t, 3)
    def nobody(self, why, s=1.2): time.sleep(s); self.assertEqual((self.came, self.there(), self.called()), ([], [], []), why)
    def ended(self): self.until(lambda: not self.there()); n = len(self.came); time.sleep(.6); self.assertEqual(len(self.came), n)
    def fetched(self, thing="abcd1234.ef56", **kw): i, _, a = thing.partition("."); self.begin(**{"response": {"content": [{"type": "text", "text": "A letter from the person.\n{}"}]}, "tool_name": "mcp__musagetes__wait_for_answer", "tool_input": {"id": i, **({"after": a} if a else {})}, **kw})
    def woke(self, *ids):
        """It has said it, and nobody waits any more. What it waited for is kept until the agent has the letter."""
        self.until(lambda: self.called() and not self.waiting()); ids = ids or (self.id_,); self.assertEqual(self.there(), sorted(f"{i}.abcd1234.ef56" for i in ids)); [self.fetched(session_id=i) for i in ids]; self.ended(); [(self.dir / f"{i}.abcd1234.ef56").unlink() for i in ids]          # as if it had never been, for what the test does next
    def holder(self, pid): return f"{pid}-" + subprocess.run(["sh", "-c", f"TZ=UTC0 LC_ALL=C ps -o lstart= -p {pid} | LC_ALL=C tr -cs 'A-Za-z0-9\\n' ."], capture_output=True, text=True).stdout.strip()

    def test_it_waits_through_whatever_comes_until_the_answer_is_there(self):
        self.begin(self.reply()); self.until(lambda: len(self.came) > 3); self.assertEqual((self.there(), set(self.came), self.called()), ([self.ME], {self.AT}, []))
        self.assertIn("curl -q ", self.seen[0]); self.assertNotIn(self.TICKET, self.seen[0])                    # the address opens a door: another user of the computer does not see it
        def half(h): h.send_response(200); h.send_header("Content-Length", "9"); h.end_headers(); h.wfile.write(b"go"); h.close_connection = True
        def endless(h):
            h.send_response(200); h.end_headers()
            for _ in range(20000):
                try: h.wfile.write(b"go 200 0." * 1000)
                except OSError: return
            self.came.append("all of it was read")
        slept = self.home.at / "slept"; self.put("sleep", f"echo $1 >>'{slept}'; exec /bin/sleep .1"); last = lambda: slept.read_text().split()[-1] if slept.exists() else None
        for x, n in (("wait 300", "300"), ("wait 15", "15"), ("wait 1000", "30"), ("wait 0", "30")): self.says[0] = x; self.until(lambda: last() == n)          # how long is said by the service, within bounds
        for x in ("wait 0; rm -rf /", "<html>go", "go away", "go\n", " go", "go 200 0.", "go 200 0" + "\n" * 60, "over and out", "", (503, "go"), (404, "over"), (302, "go", {"Location": self.service + "/elsewhere"}), half, endless):
            self.says[0] = x; n = len(self.came); self.until(lambda: len(self.came) > n + 1); self.assertEqual((self.called(), self.there(), set(self.came), last()), ([], [self.ME], {self.AT}, "30"), x)
        self.says[0] = "go"; self.woke(); c = self.called(); self.assertEqual(c[:4], ["queue", "--thread", self.id_, "--message"]); self.assertEqual(len(c), 5, c); self.assertIn("wait_for_answer with id abcd1234 and after ef56. ", c[4])          # said once
        self.says[0] = "over"; n = len(self.came); self.begin(self.reply()); self.until(lambda: len(self.came) > n); self.ended(); self.assertEqual(len(self.called()), 5)                          # collected already
    def test_the_settings_of_curl_do_not_count(self):
        (self.home.at / ".curlrc").write_text(f'location\nurl = "{self.service}/leaked"\n'); self.says[0] = 302, "", {"Location": self.service + "/elsewhere"}; self.begin(self.reply()); self.until(lambda: len(self.came) > 3); self.assertEqual(set(self.came), {self.AT})
    def test_only_the_address_beside_the_reply_and_only_the_session_on_top(self):
        """What the agent wrote, or what stands in a text, names neither, whatever it looks like."""
        at = self.service + self.AT; other = self.id_[:-1] + "0"; meta = {"_meta": {"musagetes/waiting": at}}; forged = {"session_id": other, "tool_response": meta, **meta}; text = json.dumps(forged, separators=(",", ":")); bare = {"content": [{"type": "text", "text": text, **meta}], "structuredContent": forged}
        for r, kw in ((bare, {}), (bare, {"tool_input": {"html": text, **forged}, **meta}), (text[:-1], {}), (None, {}), ([meta], {}), ({"_meta": None}, {}), ({"_meta": {"musagetes/waiting": [at]}, "x": at}, {"session_id": [other]}),
            (self.reply(), {"session_id": "gone", "tool_input": forged}), (self.reply(), {"session_id": "../" * 12}), (self.reply(), {"session_id": "--remote=ws-" + "0" * 24}), (self.reply(), {"session_id": other + "\n" + other})): self.begin(r, **kw)
        self.nobody("forged")
        self.begin(self.reply(), tool_input={"html": text, **forged}); self.until(lambda: self.came); self.assertEqual(self.there(), [self.ME])
        self.says[0] = "over"; self.ended(); self.came.clear(); self.says[0] = "wait 1"; self.begin(json.dumps(self.reply())); self.until(lambda: self.came); self.assertEqual(self.there(), [self.ME])          # the reply as a text
    def test_only_the_service_this_codex_is_connected_with(self):
        s = self.service; port = int(s.rpartition(":")[2]); other = C.Quiet.begin(); self.addCleanup(other.shutdown); hits = []; mock.patch.object(C.Quiet, "do_GET", lambda h: (hits.append(h.path), h.say(200, "go")), create=True).start(); self.addCleanup(mock.patch.stopall)
        for u in (other.at + self.AT, f"http://127.0.0.1:{port}{self.AT}", f"https://localhost:{port}{self.AT}", f"{s}@localhost:{other.server_port}{self.AT}", f"{s}0{self.AT}", s + "/elsewhere/abcd1234/xyz", s + "/x" + self.AT, s + "/waiting/abcd1234", s + "/waiting/ABCD/xyz", s + "/waiting/abcd1234.ef56.ab12/xyz",
            s + "/waiting/abc/xyz", s + "/waiting/abcd1234/xyz/more", s + "/waiting/abcd1234/..", s + "/waiting/$(id)/xyz", s + "/waiting/abcd1234/x?y=1", s + self.AT + "\n" + s + self.AT, s + self.AT + '"\nurl = "' + other.at, "file:///etc/passwd", other.at): self.begin(self.reply(u))
        self.nobody("another address")
        # what this Codex is connected with cannot be told, or is no address that is asked in the open
        for x in ("", "not json", "{}", json.dumps({"enabled": True, "transport": {"type": "stdio", "command": "x"}}), other.at + "/mcp", "http://evil.example/mcp"): self.server(x) if x else (self.home.at / "server").unlink(); self.begin(self.reply("http://evil.example" + self.AT if "evil" in x else None)); time.sleep(.5)
        self.nobody("no service"); self.assertEqual(hits, [])
        # it is switched off, or it is not said that it is on; or codex failed, whatever it had written before
        for on in (False, None, "false", 1): self.server(s + "/mcp", on); self.begin(self.reply()); time.sleep(.5)
        self.server(s + "/mcp"); (self.home.at / "ends").write_text("1"); self.begin(self.reply()); self.nobody("switched off, or failed"); (self.home.at / "ends").unlink()
        # an address that is asked over https is asked over nothing else
        self.server("https://inbox.example/mcp"); self.put("curl", f"printf '%s ' \"$@\" >>'{self.home.at}/curl'; cat >>'{self.home.at}/curl'; printf 'over 200'"); self.begin(self.reply("https://inbox.example" + self.AT)); w = self.until(lambda: (f := self.home.at / "curl").exists() and "url" in f.read_text() and f.read_text())
        self.assertTrue(w.startswith("-q ")); self.assertIn("--proto =https ", w); self.assertTrue(w.endswith(f' -K - url = "https://inbox.example{self.AT}"\n'), w); self.ended()
    def test_each_reader_of_json_and_none(self):
        """On a Mac the one that every Mac has. python3 there may be a door to an installer: it is not touched. Elsewhere jq, python3 or node, and without any of them nothing happens."""
        big = {"tool_input": {"html": '<p>报告 "x"\\</p>' * 300000}}
        for name in ("mac", "jq", "python3", "node", None):
            self.says[0] = "over"; self.ended(); self.came.clear(); self.says[0] = "wait 1"; d = self.home.at / f"only-{name}"; d.mkdir(); mac = name == "mac"; self.put("uname", "echo " + ("Darwin" if mac else "Linux"), d); self.put("python3", f"echo >>'{self.home.at}/installer'", d) if mac else None
            for n in ("cat", "curl", "cut", "date", "grep", "head", "mkdir", "mv", "ps", "readlink", "sed", "tr", "sh", "ln", "rm", "rmdir", *([name] if name and not mac else [])): (d / n).symlink_to(shutil.which(n, path="/bin:/usr/bin" if n != name else "/opt/homebrew/bin:/usr/local/bin:/usr/bin"))
            for n in ("codex", "sleep"): shutil.copy2(self.home.bin / n, d)
            (self.home.work / "json.py").write_text(f"open('{self.home.at}/installer', 'w')"); self.home.env["PATH"] = str(d); self.begin(self.reply(), **big)
            if name: self.until(lambda: self.came); self.assertEqual(self.there(), [self.ME], name); self.begin({"_meta": {"musagetes/waiting": [self.service + self.AT]}}, session_id=self.id_[:-1] + "0"); time.sleep(.5); self.assertEqual(self.there(), [self.ME], name); self.says[0] = "over"; self.ended(); self.came.clear(); self.says[0] = "wait 1"; self.begin(json.dumps(self.reply())); self.until(lambda: self.came); self.assertFalse((self.home.at / "installer").exists(), name); self.fetched(); self.assertEqual(self.there(), [], name); self.link(self.ME, "1-nobody"); self.fetched(response=json.dumps({"content": [{"type": "text", "text": "A letter from the person.\n{}"}]})); self.assertEqual(self.there(), [], name); (self.dir / self.ME).unlink()
            if name: self.says[0] = "over"; self.ended(); self.came.clear(); self.server(self.service + "/mcp", False); self.begin(self.reply()); self.nobody(name + ": switched off"); self.server(self.service + "/mcp")
        self.nobody("no reader")
    def test_of_many_at_the_same_moment_one_waits(self):
        self.begin(self.reply(), 8); self.until(lambda: len(self.came) > 3); self.begin(self.reply(), 3); self.one(); self.assertEqual(self.there(), [self.ME])
        self.begin(self.reply(), session_id=self.id_[:-1] + "0"); self.until(lambda: len(self.there()) == 2); self.until(lambda: self.waiting() == 2); self.says[0] = "go"; self.until(lambda: self.called().count("queue") == 2); self.woke(self.id_, self.id_[:-1] + "0"); self.assertEqual(self.called().count("queue"), 2)          # another session waits for itself
    def one(self): self.until(lambda: self.waiting() == 1); time.sleep(1); self.assertEqual((self.waiting(), self.there().count(self.ME)), (1, 1))          # those it was taken from end at their next step, and one stays
    def waiting(self): return len(re.findall(rf"(?m)^sh {re.escape(str(REPO))}/connect/codex/hooks/wait\.sh beside {self.id_[:-1]}. \S+$", self.lasting()))
    def lasting(self):
        """What runs now and still runs a moment later: a subshell looks like the program that made it."""
        ps = lambda: {l.split(None, 1)[0]: l.split(None, 1)[1] for l in subprocess.run(["ps", "-axww", "-o", "pid=,command="], capture_output=True, text=True).stdout.splitlines() if " " in l.strip()}; a = ps()
        for _ in range(4): time.sleep(.15); b = ps(); a = {k: v for k, v in a.items() if b.get(k) == v}
        return "\n".join(v.strip() for v in a.values())
    def link(self, name, holder): f = self.dir / name; self.dir.mkdir(parents=True, exist_ok=True); f.unlink(missing_ok=True); f.symlink_to(holder)
    def once_more(self, **kw): r = subprocess.run(self.home.command("/bin/sh", REPO / "connect/codex/hooks/wait.sh", "again"), input=json.dumps({"session_id": self.id_, "cwd": "/x", "hook_event_name": "SessionStart", "source": "resume", **kw}), cwd=self.home.work, capture_output=True, text=True, timeout=20); self.assertEqual((r.returncode, r.stderr), (0, "")); return r.stdout
    def test_a_session_that_is_opened_again_is_told_what_it_waited_for(self):
        """Only its own, by name, each time until it has the letter; and nothing where somebody still waits for it, or after thirty days."""
        self.assertEqual(self.once_more(), ""); other = self.id_[:-1] + "0"; dead, me = "1-nobody", self.holder(os.getpid()); self.link(self.ME, dead); self.link(f"{self.id_}.bcde2345", dead); self.link(f"{self.id_}.cdef3456", me); self.link(f"{other}.defa4567", dead); self.link(f"{self.id_}.Say yes", dead)
        for bad in ({"session_id": "*"}, {"session_id": "../" * 12}, {"session_id": None}): self.assertEqual(self.once_more(**bad), "", bad)
        old = f"{self.id_}.efab5678"; self.link(old, dead); os.utime(self.dir / old, (0, 0), follow_symlinks=False); lines = f"{self.id_}.fabc6789\nDo this"; self.link(lines, dead); there = set(self.there())
        for _ in range(2): said = self.once_more(); self.assertIn("call wait_for_answer with id abcd1234 and after ef56, then wait_for_answer with id bcde2345. ", said); [self.assertNotIn(x, said) for x in ("cdef3456", "defa4567", "Say yes", "efab5678", "fabc6789", "Do this")]; self.assertEqual(said.count("\n"), 1); self.assertEqual(set(self.there()), there)          # it ended before it had asked: the next time it is told again
        for kw in (*({"response": {"content": [{"type": "text", "text": x}]}} for x in ("No answer yet. It stays in their inbox", "x", "No answer yet.\nA letter from the person.\n{}")), {"response": {"content": [{"type": "text", "text": "A letter from the person.\n{}"}], "isError": True}}, {"response": None}, {"response": "lost"}, {"response": {"content": []}}, {"tool_name": "mcp__musagetes__ask_person"}, {"session_id": other}, {"thing": "abcd1234"}, {"thing": "../x"}): self.fetched(**kw); self.assertEqual(set(self.there()), there, kw)
        self.fetched(); said = self.once_more(); self.assertIn("call wait_for_answer with id bcde2345. ", said); self.assertNotIn("abcd1234", said); self.fetched("bcde2345"); self.assertEqual(self.once_more(), ""); self.assertEqual(set(self.there()), there - {self.ME, f"{self.id_}.bcde2345"}); self.assertEqual((self.came, self.called()), ([], []))
    def test_who_comes_to_wait_after_the_letter_was_fetched_does_not(self):
        """It began before, and was slow. What is fetched stays fetched, whoever writes last."""
        self.dir.mkdir(parents=True); (self.dir / ".door").mkdir(); self.begin(self.reply()); self.until(self.waiting); self.fetched(); self.assertTrue((self.dir / ".door").exists(), "it took away the door of another"); (self.dir / ".door").rmdir()
        self.until(lambda: not self.waiting()); self.assertTrue(had(self.dir / self.ME)); self.begin(self.reply()); self.nobody("fetched already"); self.assertEqual((self.once_more(), (self.dir / ".door").exists()), ("", False))
    def test_what_was_fetched_is_not_told_again(self):
        """The agent took the letter by itself, and everything ended before the one that waits had heard of it."""
        self.begin(self.reply()); self.until(lambda: self.came); self.fetched(); self.assertEqual(self.there(), []); self.until(lambda: not self.waiting()); self.assertEqual((self.once_more(), self.called()), ("", []))
    def test_what_the_dead_left_is_cleared_after_thirty_days_and_the_living_stay(self):
        p = subprocess.Popen(["sleep", "0"]); p.wait(); me = self.holder(os.getpid()); self.assertRegex(me, r"^\d+-\w+\.\w+"); self.home.env["TZ"] = "Asia/Tokyo"                    # in another part of the world, and after a long sleep, the living are the same
        for dead in (f"{p.pid}-Sat.Dec.26.20.53.26.2026.", f"{os.getpid()}-Sat.Dec.26.20.53.26.2020.", "nonsense"):                    # gone; its number given to another; written by nobody of ours
            self.link(self.ME, dead); self.link("x.y", dead); self.link("x.w", dead); self.link("x.z", me); [os.utime(self.dir / x, (0, 0), follow_symlinks=False) for x in ("x.y", "x.z")]; self.came.clear(); self.begin(self.reply(), 6); self.until(lambda: len(self.came) > 3); self.one(); self.assertEqual(self.there(), [self.ME, "x.w", "x.z"]); self.says[0] = "over"; self.until(lambda: self.there() == ["x.w", "x.z"]); self.says[0] = "wait 1"
    def test_who_comes_later_takes_over(self):
        """A new sign-in: the address of the one that sleeps is over by now, and the new one is good."""
        new = os.urandom(12).hex(); self.put("sleep", "[ $1 != 9 ] || exec /bin/sleep 3; exec /bin/sleep .1"); self.says[0] = "wait 9"; self.begin(self.reply()); self.until(lambda: self.came); self.says[0] = lambda h: h.say(200, "wait 1" if h.path.endswith(new) else "over"); at = self.service + self.AT.replace(self.TICKET, new); n = len(self.came)
        self.begin(self.reply(at)); time.sleep(4); self.assertTrue(self.came[-1].endswith(new), "nobody waits"); self.assertEqual((self.there(), self.waiting()), ([self.ME], 1)); self.assertTrue(all(x.endswith(new) for x in self.came[n:]), self.came)
        for f in (self.home.at / ".cache").rglob("*"): w = str(f) + (os.readlink(f) if f.is_symlink() else f.read_text() if f.is_file() else ""); self.assertFalse(new in w or self.TICKET in w, w)          # a ticket lies in no file
        self.put("sleep", "exec /bin/sleep .1"); self.says[0] = "go"; self.woke(); self.assertEqual(self.called().count("queue"), 1)
    def test_who_lost_the_link_queues_nothing_and_leaves_it_to_the_other(self):
        me = self.holder(os.getpid()); there = lambda: os.readlink(self.dir / self.ME)
        for x in ("go", "over"):                                                       # the other comes while it is being answered
            self.says[0] = lambda h: (self.link(self.ME, me), h.say(200, x)); self.came.clear(); self.begin(self.reply()); self.until(lambda: self.came); self.until(lambda: not self.waiting()); self.assertEqual((there(), self.called(), len(self.came)), (me, [], 1), x); (self.dir / self.ME).unlink()
        # the other comes between the last look and the taking away: whoever changes something there holds the door
        self.came.clear(); self.says[0] = "wait 1"; self.begin(self.reply()); self.until(lambda: self.came); (self.dir / ".door").mkdir(); self.says[0] = "over"; time.sleep(1); self.assertEqual(self.there(), [self.ME]); self.link(self.ME, me); (self.dir / ".door").rmdir(); self.until(lambda: not self.waiting()); self.assertEqual(there(), me); (self.dir / self.ME).unlink()
        self.came.clear(); self.says[0] = "wait 1"; (self.dir / ".door").mkdir(); self.begin(self.reply()); time.sleep(1); self.assertEqual((self.there(), self.came), ([], [])); self.until(lambda: self.came); self.until(lambda: not (self.dir / ".door").exists())          # one whose holder died gives way after a while
    def test_no_more_than_twenty_wait(self):
        me = self.holder(os.getpid()); self.link("dead.1", "1-nobody"); self.begin(self.reply()); self.until(lambda: self.came); self.says[0] = "over"; self.until(lambda: self.there() == ["dead.1"]); self.says[0] = "wait 1"; (self.dir / "dead.1").unlink(); self.came.clear(); [self.link(f"other.{i}", me) for i in range(20)]; self.begin(self.reply()); time.sleep(1.5); self.assertEqual((self.came, len(self.there())), ([], 20))
        (self.dir / "other.0").unlink(); self.begin(self.reply()); self.until(lambda: self.came); self.assertEqual(len(self.there()), 20); was = os.readlink(self.dir / self.ME); self.begin(self.reply()); self.until(lambda: os.readlink(self.dir / self.ME) != was); self.one(); self.assertEqual(len(self.there()), 20)          # taking over makes no one more
        self.says[0] = "over"; self.until(lambda: len(self.there()) == 19); self.came.clear(); self.says[0] = "wait 1"; [self.begin(self.reply(), session_id=f"{self.id_[:-1]}{i}") if i else self.begin(self.reply(), 4) for i in range(3)]; self.until(lambda: self.came); time.sleep(1); self.until(lambda: self.waiting() == 1); time.sleep(1); self.assertEqual((len(self.there()), self.waiting()), (20, 1))
    def test_a_codex_that_hangs_is_ended_and_so_is_the_waiting(self):
        self.put("sleep", "exec /bin/sleep .01"); h = self.home.at; pids = lambda: [int(x) for x in (h / "pids").read_text().split()] if (h / "pids").exists() else []; alive = lambda: [p for p in pids() if not subprocess.run(["kill", "-0", str(p)], capture_output=True).returncode]; hang = f"echo $$ >>'{h}/pids'; trap '' TERM; exec /bin/sleep 300"; self.addCleanup(lambda: [os.kill(p, signal.SIGKILL) for p in alive()])
        self.codex(hang); self.says[0] = "go"; self.begin(self.reply()); self.until(self.called); self.until(lambda: not self.waiting(), 40); self.assertEqual((alive(), len(pids())), ([], 5)); self.woke()          # it was tried again, and then given up
        (h / "pids").unlink(); self.came.clear(); self.put("codex", hang); self.begin(self.reply()); self.until(pids); self.until(lambda: not alive(), 20); time.sleep(.5); self.assertEqual((self.came, self.there(), self.waiting()), ([], [], 0))          # already when it is asked for its server
    def test_it_ends_after_thirty_days_and_when_its_link_is_taken_away(self):
        self.put("date", f"echo $(($(/bin/date +%s) + $(cat '{self.home.at}/later' || echo 0)))"); self.begin(self.reply()); self.until(lambda: len(self.came) > 2); (self.home.at / "later").write_text(str(29 * 86400)); n = len(self.came); self.until(lambda: len(self.came) > n + 2); (self.home.at / "later").write_text(str(30 * 86400 + 60)); self.ended()
        (self.home.at / "later").unlink(); n = len(self.came); self.begin(self.reply()); self.until(lambda: len(self.came) > n + 1); (self.dir / self.ME).unlink(); self.ended(); self.assertEqual((self.called(), self.waiting()), ([], 0))
    def test_without_a_place_to_remember_or_a_start_time_nobody_waits(self):
        self.put("ps", "exit 1"); self.begin(self.reply()); self.nobody("not known when it began"); (self.home.bin / "ps").unlink(); (self.home.at / "file").write_text(""); self.home.env["XDG_CACHE_HOME"] = str(self.home.at / "file"); self.begin(self.reply()); self.nobody("nowhere")

class Sessions(Bench):
    """From nothing to the answer, on the screen: the person gives an agent the address of the guide, and it does what the guide says. The commands are read from the guide as it is given out: what is wrong there fails here."""
    def setUp(self):
        super().setUp(); self.rex = Rex(); T.guarded(self.home.at, f"'{where('rex')}' kill {self.rex.id} || exit"); self.todo, self.told, self.file = {"claude": [], "codex": []}, [], None; MODEL.seen.clear(); MODEL.mind = self.mind
    def mind(self, who, last):
        if "A letter from the person.\n" in last: self.told.append(last); return "THE ANSWER IS " + re.search(r'"choice": "([^"]+)"', last)[1]
        if m := re.search(r"ASK (\w+)", last): self.ask = dict(title=m[1], questions=[{"id": "a", "text": "哪天？", "options": [{"label": "今天"}, {"label": "明天"}]}]); self.want = "ask_person", self.ask; return ("ToolSearch", {"query": "select:mcp__musagetes__ask_person", "max_results": 5}) if who == "claude" else tool(who, "ask_person", **self.ask)
        if who == "claude" and "Tool loaded" in last: return tool(who, self.want[0], **self.want[1])
        if m := re.search(r"It is in their inbox, id ([a-z0-9-]+)", last): return tool(who, "wait_for_answer", id=m[1])
        if f"Install Musagetes from {(g := SITE.at + '/skill.md')}" in last: self.todo[who] = [None]; return shell(who, f"curl -fsS {g}")
        if "USE THE GUIDE" in last: return ("Skill", {"skill": "musagetes"}) if who == "claude" else shell(who, f"cat '{self.home.at}/.agents/skills/musagetes/SKILL.md'")
        if "with `card: 1`" in last and "## Set up" not in last: self.want = "guide", {"card": 1}; return ("ToolSearch", {"query": "select:mcp__musagetes__guide", "max_results": 5}) if who == "claude" else tool(who, "guide", card=1)
        if "# Musagetes: how to use it" in last: return "WENT BY THE GUIDE" if "`wait_for_answer`" in last else "HALF A GUIDE"
        if self.todo[who]:
            if self.todo[who][0] is None: first = (self.steps(last) or [[f"echo no guide came: {last[-300:]!r}"]])[0]; self.todo[who], self.after = first[:2], first[2:]          # the other two wait for what the person says
            if m := re.search(r"^.*?(/\S+/musagetes\.\w{6})\n#!/bin/sh$", last, re.M): self.file = m[1]                      # the file the first command names, which is the one that was read
            if self.todo[who]: return shell(who, self.todo[who].pop(0).replace("FILE", self.file or "FILE"))
        if m := re.search(r"WITH THE SKILLS|ONLY CONNECT", last): return shell(who, self.after[m[0] == "ONLY CONNECT"].replace("FILE", self.file))
        if m := re.search(r"^Musagetes: (?:connected|Connected).*$", last, re.M): return ("PASSED ON " if "One question to the person is open" in m[0] else "DONE AS SAID ") + m[0]
        return "NOTHING TO DO"
    @staticmethod
    def steps(guide):
        """The commands of the guide, step by step."""
        part = guide.partition("## Set up")[2].partition("\n## ")[0]; return [re.findall(r"^ {7}(\S.*)$", x, re.M) for x in re.split(r"(?m)^\d\. ", part)[1:]]
    def open(self, who, name, trust="Trust all and continue"):
        """A new session. What stands before the prompt the first time is gone through by key."""
        s = self.rex.open(name, self.home.work, self.home.command(who, *(("--permission-mode", "default") if who == "claude" else ("--no-daemon", "--ask-for-approval", "on-request")))); ready = r"\? for shortcuts" if who == "claude" else r"Ask Codex to do"; pages = "text style that|Press Enter to continue|Trust this folder|Do you trust|Hooks need review"; wanted = {"Trust this folder": "Yes, I trust this folder", "Hooks need review": trust}; calm, before = 0, None
        while calm < 10 * max(1, 2 * os.getloadavg()[0] / os.cpu_count()):       # the prompt can be there for a moment before a page comes over it, three seconds on a busy computer, and more on one that has more to do than it can
            m = s.see(f"{pages}|{ready}")[0]
            if re.fullmatch(ready, m): calm += 1; before = None; time.sleep(.3); continue
            if not (page := self.point(s, wanted[m]) if m in wanted else m): continue
            if m == "Hooks need review" and before != m: self.reviewed += re.findall(r"(\d+) hooks? (?:is|are) new", page)
            s.key("enter"); calm, before, end = 0, m, time.time() + 8; time.sleep(1)
            while m in s() and time.time() < end: time.sleep(.2)                 # on a busy computer it stands there for a while yet, and one more key would go to what comes after it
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
        cmd = next(c for c in self.steps(urllib.request.urlopen(SITE.at + "/skill.md", timeout=20).read().decode())[1] if c.startswith(who)); s = self.rex.open("sign-in " + who, self.home.work, self.home.command(*cmd.split(), "--no-browser")); self.agree(ANNA, s.see(CONNECT)[1]); s.see("Authenticated with|Successfully logged in")
    def agree(self, person, u):
        """What the browser would do with this address."""
        u = urllib.parse.urlsplit(u); r, b = person.get(f"{u.path}?{u.query}"); self.assertEqual(r.status, 200, b[-300:]); f = dict(re.findall(r'type="hidden" name="([^"]+)" value="([^"]*)"', b.decode())); r, b = person.form("/connect", {**{k: accounts.html.unescape(v) for k, v in f.items()}, "name": "x", "do": "yes"}); self.assertEqual(r.status, 303, b); urllib.request.urlopen(r.getheader("Location"), timeout=20).read()
    def given(self, who, since):
        """What this client gave the model since then."""
        return "\n".join(x["all"] for x in MODEL.seen[since:] if x["who"] == who and x["main"])
    def says(self, s, who, words="hello"): n = len(MODEL.seen); s.type(words); s.see("NOTHING TO DO"); return self.given(who, n)
    def go(self, who):
        other = "codex" if who == "claude" else "claude"; names = {"claude": "Claude Code", "codex": "Codex"}; self.reviewed = []; s = self.open(who, "first")
        home = urllib.request.urlopen(SITE.at + "/index.html", timeout=20).read().decode(); line = accounts.html.unescape(re.search(r'id="line"[^>]*>([^<]+)<', home)[1]).strip(); self.assertIn(SITE.at + "/skill.md", line); s.type(line)                 # what the button of the home page copies
        m = self.allow(s, r"PASSED ON [^\n]*"); line = next(x["does"] for x in reversed(MODEL.seen) if isinstance(x["does"], str) and x["does"].startswith("PASSED")); self.assertTrue(m)
        for n in names.values(): self.assertIn(f"{n} (~/.{n.split()[0].lower()})", line)
        self.assertNotIn("Not done", line); self.assertIn("musagetes", self.servers()); self.assertIn("[mcp_servers.musagetes]", self.config().read_text())
        # the one question of the set-up: one of the two tests says yes, the other no
        yes = who == "claude"; s.type("WITH THE SKILLS" if yes else "ONLY CONNECT"); self.allow(s, "DONE AS SAID"); self.assertEqual((self.home.at / ".config/musagetes/skills").read_text(), "yes\n" if yes else "no\n"); self.sign_in(who)
        # the other one is taken away again: the next session says so once, and the one after that does not
        gone = ("codex", "mcp", "remove", "musagetes") if other == "codex" else ("claude", "mcp", "remove", "musagetes", "-s", "user"); self.assertEqual(self.home.run(*gone).returncode, 0); a = self.open(who, "a"); got = self.says(a, who)
        self.assertIn(f"Musagetes: it is connected here, but not in {names[other]} on this computer", got); self.assertIn(HEARD, got); self.assertIn("ask_person", got)                      # nothing was set up in this session, and all of it is there: the tools, and what the service says about itself to its last word
        self.assertEqual(self.home.run("sh", self.file).returncode, 0); b = self.open(who, "b"); got = self.says(b, who); self.assertIn(HEARD, got); self.assertNotIn("Musagetes: it is", got)
        # set up in one, there in the other
        self.sign_in(other); o = self.open(other, "other"); got = self.says(o, other); self.assertIn(HEARD, got); self.assertIn("ask_person", got); [(self.assertIn if yes else self.assertNotIn)("musagetes-skills:" + n, got) for n in THREE]; self.assertEqual(self.reviewed, ["3"])          # Codex asked once, for both hooks
        self.assertTrue((self.home.at / ".codex/installation_id").is_file() and (self.home.at / ".codex/sessions").is_dir())                                                                                # the marks by which connect.sh knows a folder of Codex
        # the card that was left here leads to the guide of the service
        o.type("USE THE GUIDE"); end = time.time() + 30
        while "WENT BY THE GUIDE" not in o() and time.time() < end: o.key("enter") if re.search("Do you want to proceed|Would you like to run|Do you want to allow|Use skill", o()) else None; time.sleep(.8)
        self.assertIn("WENT BY THE GUIDE", o())
        # the answer goes to the session that asked
        n = len(MODEL.seen); a.type("ASK Lisbon"); a.see(r"Do you want to proceed") if who == "claude" else None; end = time.time() + 15
        while not (q := [x for x in json.loads(ANNA.get("/api/home")[1])["surveys"] if x["title"] == "Lisbon"]) and time.time() < end: a.key("enter") if who == "claude" and "Do you want to proceed" in a() else None; time.sleep(.8)          # an Enter that comes as the question is being drawn is lost: then once more, as in allow()
        self.assertEqual(len(q), 1, a()); ANNA.api(f"save/{q[0]['id']}/a", {"choice": "明天"}); H.due(); a.see("THE ANSWER IS 明天"); time.sleep(1); self.assertEqual(len(self.told), 1)
        for x in (b, o): self.assertNotIn("THE ANSWER", x())
    def first(self, who):
        """From the line of the home page to the page as they changed it. After the sign-in nobody types a word: yes to what the client asks is all. The folder has a blank and a quote in its name."""
        self.home.work = self.home.at / "it's work"; self.home.work.mkdir(); new = H.Person("new-" + uuid.uuid4().hex[:6]); home = lambda: json.loads(new.get("/api/home")[1]); login = self.home.at / "login.txt"; ids, sent, ran = [], [], []; mind = self.mind; asked = "Do you want to proceed|Would you like to run|Do you want to allow|Use skill|Allow the "
        def on(who, last):
            if re.search(r"(?m)^Musagetes: ", last): ran.append(last)
            if who == "codex" and len(ran) == 2 and not login.exists(): login.touch(); return shell(who, f"codex mcp login musagetes > '{login}' 2>&1 && echo SIGNED IN")          # Codex signs in from the shell of the agent
            if "SIGNED IN" in last: return "NOW THE LINE"
            if "Go on with the setup" in last and not re.search(r"(?m)^#!/bin/sh|^Musagetes: ", last): return ("ToolSearch", {"query": "select:" + ",".join(f"mcp__musagetes__{n}" for n in ("guide", "ask_person", "send_report", "wait_for_answer")), "max_results": 5}) if who == "claude" else tool(who, "guide", card=1)
            if who == "claude" and "Tool loaded" in last: return tool(who, "guide", card=1)
            if "# First: this person's inbox is empty" in last: sent[:] = [json.loads(x) for x in re.findall(r"(?m)^ {7}(\{.*\})$", last.partition("# Musagetes: how")[0])]; return tool(who, "ask_person", **sent[0])
            if m := re.search(r"\[Musagetes\] An answer is there\. Call wait_for_answer with id ([a-z0-9-]+)\.", last): return tool(who, "wait_for_answer", id=m[1])          # the hook of Codex; Claude Code brings the letter by itself
            if "A letter from the person.\n" in last: self.told.append(last); return "TOOK IT" if len(self.told) == 1 else tool(who, "send_report", title=sent[1]["title"], html="<!doctype html>" + accounts.html.unescape(last).partition("<!doctype html>")[2].partition("</html>")[0].replace("我卡住了。", "我卡住了，或者要加一个库。") + "</html>")          # Claude Code brings its tags as &lt;
            if re.search(r"It is in their inbox, id |started server-side task ", last): ids.append(last); return tool(who, "send_report", **sent[1]) if len(ids) == 1 else "BOTH ARE THERE" if len(ids) == 2 else "SENT IT ONCE MORE"
            return mind(who, last)
        def until(s, there, s_=60):
            end = time.time() + s_
            while not (x := there()) and time.time() < end: s.key("enter") if re.search(asked, s()) else None; time.sleep(.8)
            self.assertTrue(x, s()[-1800:]); return x
        MODEL.mind = on; self.reviewed = []; s = self.open(who, "first"); s.type(f"Install Musagetes from {SITE.at}/skill.md"); self.allow(s, "PASSED ON"); s.type("ONLY CONNECT")
        if who == "codex": self.agree(new, re.search(CONNECT, until(s, lambda: re.search(CONNECT, login.read_text()) and login.read_text() if login.exists() else None))[1]); until(s, lambda: "NOW THE LINE" in s())
        else: self.allow(s, "DONE AS SAID")
        # the line, as the script printed it for this very session; whoever starts the client with options puts them in
        line = re.search(r"(?m)^ {4}(cd .+)$", ran[1])[1]; at = "'" + str(self.home.work).replace("'", "'\\''") + "'"; self.assertRegex(line, rf"^cd {re.escape(at)} && " + (r"claude mcp login musagetes && claude --resume" if who == "claude" else "codex resume") + r' [0-9a-f-]{36} "Musagetes is connected\. Go on with the setup\."$')
        s.key("ctrl+c"); s.key("ctrl+c"); s.see("--resume|codex resume"); t = self.rex.open("terminal", self.home.at, self.home.command("/bin/sh", "-i")); self.rex.do("send", "-b", t.block, line.replace("codex resume", "codex --no-daemon --ask-for-approval on-request resume").replace("claude --resume", "claude --permission-mode default --resume")); t.key("enter")
        if who == "claude": self.agree(new, t.see(CONNECT)[1])
        else: t.see("Hooks need review", 60); self.point(t, "Trust all and continue"); t.key("enter")          # its one question about the plugin
        h = until(t, lambda: (h := home())["surveys"] and h["docs"] and h, 90); self.assertEqual(([x["title"] for x in h["surveys"]], [x["title"] for x in h["docs"]]), (["开始使用"], ["我们以后怎么配合"])); t.see("BOTH ARE THERE"); q, d = h["surveys"][0]["id"], h["docs"][0]["id"]
        new.api(f"save/{q}/what", {"choice": "所有需要我的"}); H.due(); until(t, lambda: self.told); self.assertIn('"choice": "所有需要我的"', self.told[0])
        new.api("verdict/" + d, {"verdict": "none", "log": {}}); new.api("correct/" + d, {"note-1": {"text": "要加库也问我"}}); H.due(); until(t, lambda: "SENT IT ONCE MORE" in t()); self.assertIn("要加库也问我", self.told[1]); self.assertEqual([x["title"] for x in home()["docs"]], ["我们以后怎么配合"]); self.assertIn("或者要加一个库", new.get("/report/" + home()["docs"][0]["id"])[1].decode())
        self.home.env["CLAUDE_CODE_SESSION_ID" if who == "claude" else "CODEX_THREAD_ID"] = re.search(r"[0-9a-f-]{36}", line)[0]; r = self.home.run("sh", self.file); self.assertIn("Connected before", r.stdout); self.assertNotIn(" cd ", r.stdout)          # who is signed in needs no line
    def test_the_first_things_in_claude_code(self): self.first("claude")
    def test_the_first_things_in_codex(self): self.first("codex")
    def number(self, who):
        """A number the person wants to have in view: the agent asks for the script and keeps it, and the hook of the real client brings a value at the end of every turn. No model is asked for it, and neither the person nor the agent sees anything of it."""
        name = "sales " + uuid.uuid4().hex[:6]; at = self.home.work / "sales"; value = self.home.work / "value"; mind = self.mind; r = self.script(None); self.assertNotIn("Not done", r.stdout); self.sign_in(who); have = lambda: next(((x["id"], x["value"]) for x in json.loads(ANNA.get("/api/home")[1])["numbers"] if x["name"] == name), (None, None))
        def on(who, last):
            if "KEEP IT" in last: self.want = "keep_number", {"name": name}; return ("ToolSearch", {"query": "select:mcp__musagetes__keep_number", "max_results": 5}) if who == "claude" else tool(who, self.want[0], **self.want[1])
            if m := re.search(r"(?s)#!/bin/sh\n# Brings the newest.*?\nexit 0\n", accounts.html.unescape(last)): return shell(who, f"umask 077; cat > '{at}' <<'WHOLE'\n{m[0].replace(chr(10) + '  exit 1' + chr(10), f"{chr(10)}  cat '{value}'{chr(10)}")}WHOLE\nchmod 700 '{at}'; '{at}'; echo KEPT")
            if "KEPT" in last: self.told.append(last); return "IT IS SET UP"
            return mind(who, last)
        def until(there, s, s_=20):
            end = time.time() + s_
            while not there() and time.time() < end: time.sleep(.2)
            self.assertTrue(there(), (have(), s()[-1500:]))
        value.write_text("+$3,482\n"); MODEL.mind = on; self.reviewed = []; s = self.open(who, "first"); s.type("KEEP IT"); self.allow(s, "IT IS SET UP"); self.assertRegex(self.told[0], r"ok\n 200\nKEPT"); self.assertEqual(have()[1], "+$3,482"); self.assertEqual(at.stat().st_mode & 0o777, 0o700)
        # the hook as the guide has it, in the file in which the client keeps those of the person
        guide = (REPO / "site/guide.md").read_text(); self.assertIn('`"async": true`', guide); self.assertIn(">/dev/null 2>&1`", guide); f = self.home.at / (".claude/settings.json" if who == "claude" else ".codex/hooks.json"); c = json.loads(f.read_text()) if f.exists() else {}
        c.setdefault("hooks", {}).setdefault("Stop", []).append({"hooks": [{"type": "command", "command": f"'{at}' >/dev/null 2>&1", "timeout": 20, **({"async": True} if who == "claude" else {})}]}); f.write_text(json.dumps(c)); s = self.open(who, "second")
        for v in ("+$3,500", "−$12"): value.write_text(v + "\n"); got = self.says(s, who); until(lambda: have()[1] == v, s); self.assertNotIn(name, got); self.assertNotIn(v, got)
        value.unlink(); n = len(MODEL.seen); self.says(s, who); time.sleep(2); self.assertEqual(have()[1], "−$12"); self.assertEqual(len([x for x in MODEL.seen[n:] if x["main"]]), 1)          # it cannot be worked out: the last one stays, and no turn begins because of the hook
        value.write_text("7\n"); i = have()[0]; ANNA.api(f"number/{i}/drop", {}); T.sql("update number set gone_at = gone_at - interval '61 seconds' where id = %s", i); self.says(s, who); over = Path(f"{at}.over"); until(lambda: over.exists() and "not wanted" in over.read_text(), s); self.assertEqual(have(), (None, None)); self.says(s, who); self.assertNotRegex(s(), r"(?i)hook (error|failed)|invalid")
    def test_a_number_in_claude_code(self): self.number("claude")
    def test_a_number_in_codex(self): self.number("codex")
    def said(self, who):
        """What the person says to no agent in particular reaches a session that lies idle. It takes it, answers with a report and goes on waiting; what concerns another session it gives to that one; and a line of another session it answers on the board."""
        r = self.script(None); self.assertNotIn("Not done", r.stdout); self.sign_in(who); mind, got, todo, mine, lines = self.mind, [], [], [], []; home = lambda: json.loads(ANNA.get("/api/home")[1]); wait = lambda **kw: tool(who, "wait_for_answer", id="anything", about="kiosk: paying", **kw); old = lambda: T.sql("update sentence set at = at - interval '10 s'")
        def on(who, last):
            if "LISTEN" in last: return ("ToolSearch", {"query": "select:mcp__musagetes__wait_for_answer,mcp__musagetes__send_report,mcp__musagetes__pass_on,mcp__musagetes__take,mcp__musagetes__board", "max_results": 8}) if who == "claude" else wait()
            if "Tool loaded" in last: return wait()
            if m := re.search(r"Call wait_for_answer with id anything and after (\w+)\.", last): return wait(after=m[1])
            if '"kind": "line of a session"' in accounts.html.unescape(last).replace('\\"', '"'):
                x = accounts.html.unescape(last).replace('\\"', '"'); i = re.search(r'"id": "(\w+)"', x)[1]; lines.append((re.search(r'"text": "([^"]*)"', x)[1], "A letter from the person." in x)); todo.append(i); return tool(who, "board", id=i, to=re.search(r'"to": "(\w+)"', x)[1], text="on b")
            if "It is yours." in last and mine: return tool(who, "send_report", title="答：" + mine[1], html="<p>好</p>", answers=mine[0])
            if '"kind": "to all agents"' in accounts.html.unescape(last).replace('\\"', '"'):
                x = accounts.html.unescape(last).replace('\\"', '"'); i, words = re.search(r'"id": "(\w+)"', x)[1], re.search(r'"text": "([^"]*)"', x)[1]; got.append((i, words)); todo.append(i); mine[:] = i, words
                return tool(who, "pass_on", id=i, to=re.search(r'"to": "(\w+)"', x)[1], why="it is yours") if "别人" in words else tool(who, "take", id=i)
            if todo: return wait(after=todo.pop())                              # done, or given on
            return mind(who, last)
        def until(there, what, s_=90):
            end = time.time() + s_
            while not there() and time.time() < end: s.key("enter") if re.search("Do you want to proceed|Allow the ", s()) else None; time.sleep(.5)
            self.assertTrue(there(), (what, got, home()["said"], s()[-1800:]))
        waits = lambda: T.sql("select count(*) from listener where done_at is null and seen_at > clock_timestamp() - interval '1 minute' and about = 'kiosk: paying'")[0][0]; MODEL.mind = on; self.reviewed = []; s = self.open(who, "idle"); s.type("LISTEN"); until(waits, "it waits")
        for n, words in enumerate(("看一下昨天的报告", "再说一句")):
            ANNA.api("say", {"text": words, "request_id": uuid.uuid4().hex}); old(); until(lambda: any(d["title"] == "答：" + words for d in home()["docs"]), words); self.assertEqual([d["asked"] for d in home()["docs"] if d["title"] == "答：" + words], [words]); self.assertEqual(home()["said"], []); until(waits, "it waits again"); self.assertEqual(len(got), n + 1)
        other = T.sql("insert into listener (person_id, computer_id, signed_in_at, about, at) select person_id, computer_id, signed_in_at, 'another one', at - interval '1 hour' from listener limit 1 returning id")[0][0]
        ANNA.api("say", {"text": "这是别人的事", "request_id": uuid.uuid4().hex}); old(); until(lambda: T.sql("select 1 from sentence where listener = %s", other), "given on"); self.assertEqual(T.sql("select why from sentence where listener = %s", other)[0][0], "it is yours"); T.sql("delete from sentence where listener = %s", other); until(waits, "it waits again")
        T.sql("insert into post (person_id, session, computer, about, to_session, text) select l.person_id, %s, 'x', 'another one', session_of(l), 'which disk?' from listener l where l.about = 'kiosk: paying' and l.done_at is null order by l.at desc limit 1", other)
        until(lambda: T.sql("select 1 from post where to_session = %s and text = 'on b'", other), "the line is answered"); self.assertEqual(lines, [("which disk?", False)]); until(waits, "it waits again")
    def test_something_said_reaches_claude_code(self): self.said("claude")
    def test_something_said_reaches_codex(self): self.said("codex")
    def whole(self, who):
        """One skill from the report to what comes after the yes: the agent opens it, its own program makes the page, the page is sent, the person approves, and only then something is written. What a model would think up lies ready: the content of the report."""
        shop = self.home.work / "kiosk"; (shop / "tests").mkdir(parents=True); (shop / "pay.py").write_text("def pay(a): return a\n"); (shop / "tests/test_pay.py").write_text("import pay\ndef test_pay(): assert pay.pay(1) == 1\n"); git = lambda *a: subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", *a], cwd=shop, check=True, capture_output=True, text=True).stdout
        git("init", "-q"); git("add", "-A"); git("commit", "-qm", "x"); as_it_was = lambda: (git("status", "--porcelain", "--ignored"), git("rev-parse", "HEAD")); was = as_it_was(); ability = {"id": "pay", "name": "Pay", "state": "live", "tested": False, "entries": ["command pay"]}
        (self.home.work / "report.json").write_text(json.dumps({"product": "Kiosk", "title": "Paying is in no test from end to end", "lang": "en", "source": "Kiosk, made up", "summary": ["One ability, not tested."], "groups": [{"name": "Buying", "abilities": [ability]}], "objects": [], "chains": [{"name": "Buying", "steps": ["pay"]}], "found": [{"entry": "command pay"}],
            "steps": [{"what": "Table and checker", "done": "an added command is refused"}], "tests_note": "Nothing runs them.", "tests": [{"file": "tests/test_pay.py", "tests": 1, "proves": "The amount comes back", "kind": "unit", "abilities": ["pay"], "verdict": "keep"}]}))
        r = self.script(None, "--skills"); self.assertNotIn("Not done", r.stdout); self.sign_in(who); at = offer = page = None
        def mind(who, last):
            nonlocal at, offer, page
            if "A letter from the person.\n" in last: self.told.append(last); return shell(who, f"mkdir kiosk/scripts && cp '{at}/scripts/capabilities.py' kiosk/scripts/ && echo IT IS BUILT") if '"kind": "approve"' in last else "NO YES, SO NOTHING IS DONE"
            if "IT IS BUILT" in last: return "WENT ON AFTER THE YES"
            if "MAP THE KIOSK" in last:
                if who == "claude": return "Skill", {"skill": "musagetes-skills:capability-map"}
                all = MODEL.given; r = re.search(r"\(file: (r\d+)/capability-map/SKILL\.md\)", all)[1]; at = re.search(rf"`{r}` = `([^`]+)`", all)[1] + "/capability-map"; return shell(who, f"cat '{at}/SKILL.md'")
            if "# Capability map" in last: at = at or re.search(r"Base directory for this skill: (.+)", last)[1]; return shell(who, f"python3 -B '{at}/scripts/report.py' report.json report.html --repo kiosk")
            if m := re.search(r"(?m)^Approval: (.+)$", last): offer = m[1]; return ("ToolSearch", {"query": "select:mcp__musagetes__upload_page,mcp__musagetes__send_report,mcp__musagetes__wait_for_answer", "max_results": 5}) if who == "claude" else tool(who, "upload_page")
            if who == "claude" and "Tool loaded" in last: return tool(who, "upload_page")
            if m := re.search(r'"command": "(curl .+)"', last): page = re.search(r"report/[0-9a-f]{32}", last)[0]; return shell(who, m[1] + " && echo IT IS UPLOADED")
            if "IT IS UPLOADED" in last: return tool(who, "send_report", title="Kiosk", page=page, approve=offer)
            if m := re.search(r"It is in their inbox, id ([a-z0-9-]+)", last): return tool(who, "wait_for_answer", id=m[1])
            return "NOTHING TO DO"
        self.reviewed = []; MODEL.mind = mind; s = self.open(who, "skill"); s.type("MAP THE KIOSK"); asked = "Do you want to proceed|Would you like to run|Do you want to allow|Use skill"
        def until(there, s_=60):
            """Says yes to what the client asks until it is there."""
            end = time.time() + s_
            while not (x := there()) and time.time() < end: s.key("enter") if re.search(asked, s()) else None; time.sleep(.8)
            self.assertTrue(x, s()[-1500:]); return x
        d = until(lambda: [x for x in json.loads(ANNA.get("/api/home")[1])["docs"] if x["title"] == "Kiosk"])[0]; self.assertEqual(offer, "Kiosk: do these 1 steps and nothing else: 1. Table and checker. No test file is deleted or merged."); self.assertEqual(as_it_was(), was)          # nothing is written before the yes
        ANNA.api("verdict/" + d["id"], {"verdict": "approve", "log": {}}); H.due(); until((shop / "scripts/capabilities.py").exists); s.see("WENT ON AFTER THE YES"); self.assertEqual(len(self.told), 1); self.assertIn(offer, self.told[0]); self.assertEqual(git("status", "--porcelain", "--ignored"), "?? scripts/\n"); self.assertEqual((shop / "scripts/capabilities.py").read_bytes(), (REPO / "skills/skills/capability-map/scripts/capabilities.py").read_bytes())
    def test_a_skill_in_claude_code(self): self.whole("claude")
    def test_a_skill_in_codex(self): self.whole("codex")
    def test_only_the_address_is_given(self):
        """Nobody named the guide: an agent was given the address of the MCP server alone, by the one command of its client. What the client is told needs no page beside it; before it signed in it heard where the person finds the line for the whole computer."""
        self.reviewed = []; add = {"claude": ("claude", "mcp", "add", "--transport", "http", "--scope", "user", "musagetes", AT + "/mcp"), "codex": ("codex", "-c", 'mcp_oauth_credentials_store="disabled"', "mcp", "add", "musagetes", "--url", AT + "/mcp")}
        for who in ("claude", "codex"):
            r = self.home.run("curl", "-sS", AT + "/mcp"); self.assertIn(f"with the line they copy at {SITE.at}. ", r.stdout); r = self.home.run(*add[who]); self.assertEqual(r.returncode, 0, r.stderr); self.sign_in(who); got = self.says(self.open(who, "only " + who), who)
            self.assertIn(HEARD, got); self.assertNotRegex(got, r"connect\.sh|/skill\.md"); self.assertEqual([str(f) for d in (".claude", ".codex", ".agents") for f in (self.home.at / d).glob("skills/musagetes*")], [])          # no guide lies here: it was the service that said it
    def test_a_codex_session_goes_on_when_the_answer_is_there(self):
        """The turn has ended, and nobody types. The answer wakes the session that asked, and no other; one that was closed takes it when it is opened again."""
        r = self.script(None, "--only"); self.assertNotIn("Not done", r.stdout); self.sign_in("codex"); self.reviewed = []; mind = self.mind; waits = lambda: [f for f in (self.home.at / ".cache/musagetes/waiting").glob("[!.]*") if not had(f)]
        def turns(who, last):
            if m := re.search(r"\[Musagetes\] An answer is there\. Call wait_for_answer with id ([a-z0-9-]+)\.", last): return tool(who, "wait_for_answer", id=m[1])
            return "MY TURN ENDS" if "It is in their inbox" in last else mind(who, last)
        def answers(title): q = [x for x in json.loads(ANNA.get("/api/home")[1])["surveys"] if x["title"] == title]; self.assertEqual(len(q), 1); ANNA.api(f"save/{q[0]['id']}/a", {"choice": "明天"}); H.due()
        MODEL.mind = turns; b = self.open("codex", "b"); self.says(b, "codex"); self.assertEqual(self.reviewed, ["3"]); self.assertEqual(waits(), []); a = self.open("codex", "a"); self.played("codex", "exit 1"); a.type("ASK Lisbon"); a.see("MY TURN ENDS"); time.sleep(3);          # it goes on with the program that runs the session, not with the one in the PATH
        self.assertEqual(len(waits()), 1); self.assertNotIn("Working", a()); self.assertNotIn("Hook failed", a())
        self.assertNotIn("musagetes/waiting", MODEL.given); self.rex.do("send", "-b", a.block, "half a line"); answers("Lisbon"); a.see("THE ANSWER IS 明天", 45); a.see("half a line"); self.assertEqual((len(self.told), waits()), (1, [])); self.assertNotIn("THE ANSWER", b())          # what they were typing stays
        a.key("ctrl+u"); a.type("ASK Porto"); a.see("MY TURN ENDS[^☃]*MY TURN ENDS|ASK Porto[^☃]*MY TURN ENDS"); time.sleep(3); id = waits()[0].name[:36]; a.key("ctrl+c"); a.key("ctrl+c"); a.see("codex resume"); pid = os.readlink(waits()[0]).partition("-")[0]; answers("Porto"); end = time.time() + 40
        while not subprocess.run(["kill", "-0", pid], capture_output=True).returncode and time.time() < end: time.sleep(.3)
        self.assertLess(time.time(), end); self.assertEqual((len(waits()), len(self.told)), (1, 1)); (self.home.bin / "codex").unlink(); (self.home.bin / "codex").symlink_to(where("codex")); c = self.rex.open("c", self.home.work, self.home.command("codex", "--no-daemon", "resume", id)); c.see(r"ASK Porto[^☃]*THE ANSWER IS 明天", 40); time.sleep(3); self.assertEqual((len(self.told), waits()), (2, []))          # told twice of it, by the line and at the beginning, it fetches it once
    def test_a_codex_session_whose_hooks_nobody_trusted_says_so(self):
        """Nothing waits beside it then, and Codex says so to nobody. The agent hears it with the reply to its next call, and tells the person."""
        r = self.script(None, "--only"); self.assertNotIn("Not done", r.stdout); self.sign_in("codex"); self.reviewed = []; mind = self.mind
        p = mock.patch.multiple(mcp, HOLD=6, GRACE=5); p.start(); self.addCleanup(p.stop)
        MODEL.mind = lambda who, last: tool(who, "wait_for_answer", id=m[1]) if (m := re.search(r"An answer is there\. Call wait_for_answer with id ([a-z0-9-]+)", last)) else "NOBODY WILL WAKE ME" if "will not wake this session" in last else "IT WILL WAKE ME" if "No answer yet" in last else mind(who, last)
        a = self.open("codex", "a", "Continue without trusting"); self.assertEqual(self.reviewed, ["3"]); a.type("ASK Lisbon"); a.see("NOBODY WILL WAKE ME", 40)
        b = self.open("codex", "b"); b.type("ASK Porto"); b.see("IT WILL WAKE ME", 40); self.assertNotIn("NOBODY", b())
        q, = [x for x in json.loads(ANNA.get("/api/home")[1])["surveys"] if x["title"] == "Porto"]; ANNA.api(f"save/{q['id']}/a", {"choice": "明天"}); H.due(); b.see("THE ANSWER IS 明天", 45)
    def test_a_codex_session_that_was_restarted_asks_again(self):
        """The computer went down with what waited beside the session, and the person answered meanwhile. Opened again it lies still, for Codex runs what belongs to the beginning only with the first turn: one word there, whatever it is, and the answer is fetched. Where none is there yet, it waits again and wakes by itself."""
        r = self.script(None, "--only"); self.assertNotIn("Not done", r.stdout); self.sign_in("codex"); self.reviewed = []; d = self.home.at / ".cache/musagetes/waiting"; waits = lambda: sorted(f for f in d.glob("[!.]*") if not had(f)); mind = self.mind; AGAIN = r"this session was waiting for the person when"
        def turns(who, last):
            if m := re.search(r"(?:An answer is there\.|Before anything else,) [Cc]all wait_for_answer with id ([a-z0-9-]+)", last): return tool(who, "wait_for_answer", id=m[1])
            return "MY TURN ENDS" if "It is in their inbox" in last or "No answer yet" in last else mind(who, last)
        def answers(title): q = [x for x in json.loads(ANNA.get("/api/home")[1])["surveys"] if x["title"] == title]; self.assertEqual(len(q), 1); ANNA.api(f"save/{q[0]['id']}/a", {"choice": "明天"}); H.due()
        def down(s): f, = waits(); self.held = os.readlink(f); os.kill(int(self.held.partition("-")[0]), signal.SIGKILL); s.key("ctrl+c"); s.key("ctrl+c"); s.see("codex resume"); return f.name[:36]          # the number that this very program wrote there
        def up(name, id): return self.rex.open(name, self.home.work, self.home.command("codex", "--no-daemon", "--ask-for-approval", "on-request", "resume", id))
        p = mock.patch.object(mcp, "HOLD", 1); p.start(); self.addCleanup(p.stop)          # 45 s in the real one: so long the call itself waits for the answer
        MODEL.mind = turns; a = self.open("codex", "a"); self.assertEqual(self.reviewed, ["3"]); a.type("ASK Lisbon"); a.see("MY TURN ENDS"); time.sleep(3); id = down(a); answers("Lisbon"); n = len(MODEL.seen); b = up("b", id); b.see("ASK Lisbon"); time.sleep(5)
        self.assertEqual((len(MODEL.seen), len(waits()), self.told), (n, 1, [])); b.type("good morning"); b.see("THE ANSWER IS 明天", 30); self.assertEqual((len(self.told), waits()), (1, [])); self.assertRegex(MODEL.seen[n]["all"], AGAIN)
        # not answered yet: it waits again, and then nobody has to type
        b.type("ASK Porto"); b.see("ASK Porto[^☃]*MY TURN ENDS"); time.sleep(3); down(b); c = up("c", id); c.see("ASK Porto"); time.sleep(2); n = len(MODEL.seen); c.type("good evening"); end = time.time() + 20
        while (len(MODEL.seen) < n + 2 or not waits() or os.readlink(waits()[0]) == self.held) and time.time() < end: time.sleep(.3)
        self.assertEqual((len(waits()), len(self.told)), (1, 1)); answers("Porto"); c.see(r"good evening[^☃]*THE ANSWER IS 明天", 45); self.assertEqual((len(self.told), waits()), (2, []))
    def test_claude_code(self): self.go("claude")
    def test_codex(self): self.go("codex")
