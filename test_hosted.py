"""People who sign in, and agents that come by the MCP address: real requests over HTTP on a throwaway database. Two people who are strangers to each other. Run with .venv/bin/python -m unittest test_hosted"""
import base64, contextlib, hashlib, http.client, io, json, os, re, secrets, socket, tempfile, threading, time, unittest, urllib.parse, uuid
from pathlib import Path
from unittest import mock
import test_flow as T
from test_flow import sql
import accounts, config, mcp, store, web, worker
A = "https://inbox.example"; HERE = "http://localhost:4711/callback"; V = mcp.NEW; TASKS = {mcp.META + "clientCapabilities": {"extensions": {mcp.TASKS: {}}}}
LOG = web.H.log_message                                                                       # test_flow puts a silent one in its place
def setUpModule(): T.setUpModule(); (T.TMP / "config.json").write_text(json.dumps({"address": A, "sign_in": {"with": "code"}}))
def tearDownModule(): T.tearDownModule()
def ask(method, path, body=None, **h):
    c = http.client.HTTPConnection("127.0.0.1", T.SERVER.server_port, timeout=60); c.request(method, path, body, {"Accept-Language": "zh-CN", **{k.replace("_", "-"): v for k, v in h.items()}}); r = c.getresponse(); b = r.read(); c.close(); return r, b
class Person:
    """A browser that has signed in with an invitation."""
    def __init__(self, name):
        self.name = name; link = accounts.invite(name); code = link.partition("code=")[2]; r, b = self.form("/enter", {"code": code, "next": "/"}, cookie=""); assert r.status == 303, b
        self.cookie = re.search(r"musagetes=([\w-]+)", r.getheader("Set-Cookie"))[1]; self.who = store.sign_in(self.cookie.encode())[0]
    def form(self, path, q, cookie=None, **h): return ask("POST", path, urllib.parse.urlencode(q), **{"Content_Type": "application/x-www-form-urlencoded", "Origin": A, "Cookie": "musagetes=" + (self.cookie if cookie is None else cookie), **h})
    def get(self, path): return ask("GET", path, Cookie="musagetes=" + self.cookie)
    def api(self, path, body=None, code=200):
        r, b = ask("GET" if body is None else "POST", "/api/" + path, None if body is None else json.dumps(body), Cookie="musagetes=" + self.cookie, X_Talk="1"); assert r.status == code, (path, r.status, b[:200]); return json.loads(b)
class Agent:
    """An agent's program, from the first refusal to its keys, as the rules for MCP say."""
    def __init__(self, person, name="Claude Code", redirect=HERE, renews=None, scope=None):
        self.person, self.n = person, 0; r, _ = ask("POST", "/mcp", "{}"); assert r.status == 401; meta = re.search(r'resource_metadata="([^"]+)"', r.getheader("WWW-Authenticate"))[1]; assert meta.startswith(A)
        d = json.loads(ask("GET", meta[len(A):])[1]); s = json.loads(ask("GET", "/.well-known/oauth-authorization-server")[1]); assert d["authorization_servers"] == [s["issuer"]] and "S256" in s["code_challenge_methods_supported"]; self.resource = d["resource"]
        r, b = ask("POST", "/register", json.dumps({"client_name": name, "redirect_uris": ["http://localhost/callback", "https://agent.example/back"]})); assert r.status == 201, b; self.id = json.loads(b)["client_id"]; self.verifier = secrets.token_urlsafe(48)
        self.q = {"response_type": "code", "client_id": self.id, "redirect_uri": redirect, "code_challenge": accounts.b64(hashlib.sha256(self.verifier.encode()).digest()), "code_challenge_method": "S256", "state": "s1", "resource": self.resource}
        self.code = self.agree(renews=renews); r, self.keys = self.token(); assert r == 200, self.keys
    def fields(self, q=None):
        r, b = self.person.get("/connect?" + urllib.parse.urlencode(q or self.q)); assert r.status == 200, (r.status, r.getheader("Location"), b[-300:]); return {k: web.accounts.html.unescape(v) for k, v in re.findall(r'type="hidden" name="([^"]+)" value="([^"]*)"', b.decode())}
    def agree(self, renews=None, **more):
        r, b = self.person.form("/connect", {**self.fields(), "name": "我的电脑", "do": "yes", **({"renews": renews} if renews else {}), **more}); assert r.status == 303, b; self.back = r.getheader("Location"); q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.back).query)); assert (q["state"], q["iss"]) == ("s1", A); return q.get("code")
    def token(self, **kw):
        r, b = ask("POST", "/token", urllib.parse.urlencode({"grant_type": "authorization_code", "code": self.code, "client_id": self.id, "redirect_uri": self.q["redirect_uri"], "code_verifier": self.verifier, "resource": self.resource, **kw})); return r.status, json.loads(b)
    def refresh(self, old=None): return self.token(grant_type="refresh_token", refresh_token=old or self.keys["refresh_token"])
    def say(self, method, params=None, new=True, status=200, **h):
        self.n += 1; p = dict(params or {})
        if new: p["_meta"] = {mcp.META + "protocolVersion": V, **TASKS, **p.get("_meta", {})}; h = {"MCP_Protocol_Version": V, "Mcp_Method": method, **({"Mcp_Name": p["name"]} if "name" in p else {}), **h}
        r, b = ask("POST", "/mcp", json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": p}), Authorization="Bearer " + self.keys["access_token"], **h); assert r.status == status, (method, r.status, b[:300]); self.head = r
        if r.getheader("Content-Type", "").startswith("text/event-stream"): self.events = [json.loads(l[6:]) for l in b.decode().splitlines() if l.startswith("data: ")]; return self.events[-1]
        return json.loads(b) if b else None
    def tool(self, name, new=True, **a): r = self.say("tools/call", {"name": name, "arguments": a}, new); return r["result"]
    def ask(self, new=True, **kw): return self.tool("ask_person", new, title="选一天", questions=[{"id": "a", "text": "哪天？", "options": [{"label": "今天"}, {"label": "明天"}]}], **kw)
    def task(self, i): return self.say("tasks/get", {"taskId": i})["result"]
def words(r): return r["content"][0]["text"]
def letter(r): return json.loads(words(r).partition("\n")[2])
def due(): sql("update todo set leaves_at = clock_timestamp() where leaves_at is not null"); sql("update message set told_at = clock_timestamp() where told_at > clock_timestamp()")

class Tailnet(unittest.TestCase):
    """One person's own service: nobody signs in, `tailscale serve` says who is there. With an address, agents on other computers come by the link too."""
    def get(self, path): return ask("GET", path, Tailscale_User_Login="o")
    def form(self, path, q, **h): return ask("POST", path, urllib.parse.urlencode(q), Content_Type="application/x-www-form-urlencoded", Origin=A, Tailscale_User_Login="o")
    def test_an_agent_on_another_computer_comes_by_the_link(self):
        f = T.TMP / "config.json"; self.addCleanup(f.write_text, f.read_text()); f.write_text("{}"); self.assertEqual(ask("POST", "/mcp", "{}")[0].status, 403)
        f.write_text(json.dumps({"address": A})); self.assertEqual((ask("GET", "/connect?x=1")[0].status, ask("POST", "/mcp", "{}")[0].status), (403, 401)); i = Agent(self).ask()["taskId"]; self.assertIn(i, self.get("/api/home")[1].decode())

class Hosted(unittest.TestCase):
    def setUp(self):
        for o in (accounts.tries, accounts.calls, accounts.often): o.at.clear()
        self.a, self.b = Person("anna-" + uuid.uuid4().hex[:6]), Person("ben-" + uuid.uuid4().hex[:6])
    # an agent and its person
    def test_a_question_is_a_task_until_the_person_has_answered(self):
        g = Agent(self.a); t = g.ask(); self.assertEqual((t["resultType"], t["status"]), ("task", "working")); i = t["taskId"]; self.assertEqual(g.task(i)["status"], "working")
        self.a.api(f"save/{i}/a", {"choice": "明天"}); self.assertEqual(g.task(i)["status"], "working"); due(); d = g.task(i); self.assertEqual(d["status"], "completed"); l = letter(d["result"]); self.assertEqual((l["kind"], l["from"]), ("answers", "机主")); self.assertIn("明天", json.dumps(l, ensure_ascii=False))
        self.assertEqual(g.task(i)["result"], d["result"]); self.assertEqual(sql("select count(*) from message where todo_id = %s and read_at is not null", i)[0][0], 1)              # it ended, and says the same for ever
        w = g.tool("wait_for_answer", id=i, after=l["id"]); self.assertEqual(w["status"], "working"); self.a.api(f"save/{i}/a", {"choice": "今天"}); due(); n = letter(g.task(w["taskId"])["result"]); self.assertIn("今天", json.dumps(n, ensure_ascii=False)); self.assertNotEqual(n["id"], l["id"])
    def test_an_agent_by_link_has_no_folder_and_is_told_by_the_name_of_its_connection(self):
        i = Agent(self.a).ask()["taskId"]; self.a.api(f"save/{i}/a", {"choice": "明天"}); due(); self.assertEqual(next(l["asker"] for l in self.a.api("home")["letters"] if l["todo"] == i), {"folder": None, "program": "我的电脑"})
    def test_the_way_of_speaking_before_with_a_call_that_is_held(self):
        g = Agent(self.a); r = g.say("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "x"}}, False)["result"]; self.assertEqual(r["protocolVersion"], "2025-06-18"); self.assertTrue(g.head.getheader("Mcp-Session-Id")); self.assertLess(len(r["instructions"]), 4096)
        self.assertEqual(len(g.say("tools/list", {}, False)["result"]["tools"]), 5); i = re.search(r"id ([0-9a-f]{32})", words(g.ask(False)))[1]
        threading.Timer(1, lambda: (self.a.api(f"save/{i}/a", {"choice": "明天"}), due())).start(); t = time.time(); r = g.tool("wait_for_answer", False, id=i); self.assertLess(time.time() - t, 8); self.assertIn("明天", words(r))
        with mock.patch.object(mcp, "HOLD", 1): i = re.search(r"id ([0-9a-f]{32})", words(g.ask(False)))[1]; self.assertIn("No answer yet", words(g.tool("wait_for_answer", False, id=i)))
    def test_a_report_from_a_file_and_one_in_words(self):
        g = Agent(self.a); u = json.loads(words(g.tool("upload_page"))); p = u["url"][len(A):]; html = "<h1>报告</h1>" + "x" * 300000; r, b = ask("POST", p, html.encode()); self.assertEqual((r.status, json.loads(b)), (200, {"page": u["page"]}))
        self.assertNotEqual(ask("POST", p, b"other")[0].status, 200); t = g.tool("send_report", title="一份报告", page=u["page"], approve="上线"); i = t["taskId"]; self.assertIn("x" * 300000, self.a.get("/report/" + i)[1].decode())
        self.a.api("verdict/" + i, {"verdict": "approve", "log": {}}); due(); self.assertIn('"approve"', words(g.task(i)["result"])); self.assertIn("not uploaded", words(g.tool("send_report", title="x", page="report/" + "0" * 32)))
        f = g.tool("send_report", title="成品", html="<p>好了</p>", final=True); self.assertEqual(f["resultType"], "complete"); self.assertIn("finished things", words(f)); self.assertTrue(g.tool("send_report", title="x")["isError"]); self.assertTrue(g.tool("ask_person", title="x", questions=[])["isError"])
        k = {"title": "同一份", "html": "<p>y</p>", "request_id": "r1"}; self.assertEqual(g.tool("send_report", **k)["taskId"], g.tool("send_report", **k)["taskId"])
        self.assertEqual({x["title"]: x["answered"] for x in json.loads(words(g.tool("list_sent")))}, {"一份报告": True, "同一份": False})
    def test_headers_and_versions(self):
        g = Agent(self.a); e = lambda *a, **kw: g.say(*a, **kw)["error"]["code"]
        self.assertEqual(g.say("server/discover")["result"]["supportedVersions"], [V]); self.assertEqual(e("tools/list", status=400, Mcp_Method="tools/call"), -32020); self.assertEqual(e("tools/list", {"_meta": {mcp.META + "protocolVersion": "2031-01-01"}}, status=400), -32022)
        self.assertEqual(e("nothing/here", status=404), -32601); self.assertEqual(e("nothing/here", new=False), -32601); self.assertEqual(ask("GET", "/mcp", Authorization="Bearer " + g.keys["access_token"])[0].status, 405); self.assertEqual(ask("POST", "/mcp", "{}", Origin="https://evil.example")[0].status, 403)
        for b in ("x", "[]", '{"id":1}', '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":[]}'): self.assertEqual(ask("POST", "/mcp", b, Authorization="Bearer " + g.keys["access_token"])[0].status, 400, b)
    # nobody else's
    def test_strangers_see_nothing_of_each_other(self):
        a, b = Agent(self.a), Agent(self.b); i = a.ask()["taskId"]; self.a.api(f"save/{i}/a", {"choice": "明天"}); due(); l = letter(a.task(i)["result"])["id"]; rep = a.tool("send_report", title="私事", html="<p>私事</p>")["taskId"]; page = json.loads(words(a.tool("upload_page"))); ask("POST", page["url"][len(A):], b"<p>mine</p>")
        for t in (i, rep, i + "." + l): self.assertEqual(b.say("tasks/get", {"taskId": t})["error"], b.say("tasks/get", {"taskId": "0" * 32})["error"])
        nothing = words(b.tool("wait_for_answer", id="0" * 32)); self.assertEqual(words(b.tool("wait_for_answer", id=i)), nothing); self.assertEqual(json.loads(words(b.tool("list_sent"))), []); self.assertIn("not uploaded", words(b.tool("send_report", title="x", page=page["page"])))
        for path in (f"/report/{rep}", f"/api/file/{rep}", f"/api/draft/{rep}", f"/t/{rep}"): r, x = self.b.get(path); self.assertEqual((r.status, x), (404, self.b.get(path.replace(rep, "0" * 32))[1]), path)
        for path in (f"save/{i}/a", f"verdict/{rep}", f"send/{rep}", f"undo/{i}", f"correct/{i}"): self.b.api(path, {"verdict": "none"} if "verdict" in path else {}, 404)
        self.b.api("start", {"report": rep}, 404); self.assertNotIn("私事", json.dumps(self.b.api("home"), ensure_ascii=False)); self.assertIn("私事", json.dumps(self.a.api("home"), ensure_ascii=False))
        self.b.form("/connections", {"end": self.a.who.device}); self.b.form("/connections", {"end": a_device(a)}); self.assertEqual(self.a.get("/api/home")[0].status, 200); a.tool("list_sent"); self.assertNotIn("我的电脑", self.b.get("/connections")[1].decode().replace("我的电脑", "", 1))
        self.assertEqual(b.say("tasks/get", {"taskId": i}, Tailscale_User_Login="o", X_Person=self.a.who.person)["error"]["code"], -32602)
    def test_another_connection_of_the_same_person_does_not_take_the_answer(self):
        one, two = Agent(self.a), Agent(self.a); i = one.ask()["taskId"]; self.assertIn("error", two.say("tasks/get", {"taskId": i})); again = Agent(self.a, renews=a_device(one)); self.assertEqual(again.task(i)["status"], "working"); self.assertEqual(ask("POST", "/mcp", "{}", Authorization="Bearer " + one.keys["access_token"])[0].status, 401)      # the same computer signed in again
    def test_many_at_once_each_get_their_own(self):
        gs = [Agent(p) for p in (self.a, self.b) for _ in range(2)]; bad = []
        def go(g, n):
            t = f"{g.person.name}-{id(g)}-{n}"; g.tool("send_report", title=t, html=f"<p>{t}</p>"); ts = [x["title"] for x in json.loads(words(g.tool("list_sent")))]; bad.extend(x for x in ts if not x.startswith(f"{g.person.name}-{id(g)}-"))
        for n in range(6): ts = [threading.Thread(target=go, args=(g, n)) for g in gs]; [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(bad, []); self.assertEqual([len(json.loads(words(g.tool("list_sent")))) for g in gs], [6] * 4)
    # the way in
    def test_without_a_sign_in_there_is_nothing(self):
        for h in ({}, {"Tailscale_User_Login": "o"}, {"Cookie": "musagetes=" + "x" * 43}, {"Authorization": "Bearer " + "x" * 43}):
            for path in ("/api/home", "/report/x", "/api/file/x"): self.assertEqual(ask("GET", path, **h)[0].status, 401, (path, h))
            self.assertEqual(ask("GET", "/t/x", **h)[0].getheader("Location"), "/sign-in?next=%2Ft%2Fx"); self.assertEqual(ask("POST", "/mcp", "{}", **h)[0].status, 401); self.assertEqual(ask("POST", "/agent/read", "{}", **h)[0].status, 401)
        g = Agent(self.a); self.assertEqual(ask("GET", "/api/home", Cookie="musagetes=" + g.keys["access_token"])[0].status, 401); self.assertEqual(ask("POST", "/mcp", "{}", Authorization="Bearer " + self.a.cookie)[0].status, 401)            # the one key does not open the other door
    def test_a_code_signs_in_once(self):
        code = accounts.invite("c").partition("code=")[2]; f = lambda c, **h: self.a.form("/enter", {"code": c, "next": "//evil.example"}, cookie="", **h)[0]; self.assertEqual(f(code, Origin="https://evil.example").status, 403); r = f(code.lower()[:4] + "-" + code[4:]); self.assertEqual((r.status, r.getheader("Location")), (303, "/")); self.assertIn("Lax", r.getheader("Set-Cookie")); self.assertEqual(f(code).status, 403)
        code = accounts.invite("c").partition("code=")[2]; sql("update credential set expires_at = now() where kind = 'link' and revoked_at is null"); self.assertEqual(f(code).status, 403); self.assertEqual([f("A" * 12).status for _ in range(12)][-1], 429)
        accounts.tries.at.clear(); b = self.a.form("/connections", {"do": "code"})[1].decode(); c = re.search(r'class="code">([\w-]+)<', b)[1]; r, _ = self.a.form("/enter", {"code": c}, cookie=""); self.assertEqual(store.sign_in(re.search(r"musagetes=([\w-]+)", r.getheader("Set-Cookie"))[1].encode())[0].person, self.a.who.person)
        same = Person(self.a.name); self.assertEqual(same.who.person, self.a.who.person); self.assertNotEqual(self.b.who.person, self.a.who.person)
    def test_nobody_is_sent_where_the_program_did_not_say(self):
        g = Agent(self.a)
        for u in ("https://evil.example/back", "https://agent.example/back/", "https://agent.example/back?x=1", "http://localhost/other", "http://localhost.evil.example/callback", "http://user@localhost/callback", "javascript:alert(1)", "http://127.0.0.1.evil.example/callback", "http://agent.example/back", "https://agent.example/back#x", ""):
            r, b = self.a.get("/connect?" + urllib.parse.urlencode({**g.q, "redirect_uri": u})); self.assertEqual((r.status, r.getheader("Location")), (400, None), u)
        self.assertEqual(self.a.get("/connect?" + urllib.parse.urlencode({**g.q, "client_id": g.id[:-2] + "xx"}))[0].status, 400)
        for k, v, e in (("code_challenge_method", "plain", "invalid_request"), ("code_challenge", "", "invalid_request"), ("response_type", "token", "unsupported_response_type"), ("resource", "https://other.example/mcp", "invalid_target")):
            r, _ = self.a.get("/connect?" + urllib.parse.urlencode({**g.q, k: v})); self.assertEqual(r.status, 303); self.assertIn("error=" + e, r.getheader("Location"))
        for bad in (["javascript:x"], ["http://evil.example/x"], [], "x", [1]): self.assertEqual(ask("POST", "/register", json.dumps({"redirect_uris": bad}))[0].status, 400, bad)
    def test_a_yes_belongs_to_the_page_that_was_shown(self):
        g = Agent(self.a); f = g.fields(); post = lambda who=self.a, **kw: who.form("/connect", {**f, "do": "yes", "name": "x", **kw})[0]
        self.assertEqual(self.a.form("/connect", {**f, "do": "yes"}, Origin="https://evil.example")[0].status, 403); self.assertEqual(post(redirect_uri="https://agent.example/back").status, 400); self.assertEqual(post(who=self.b).status, 400); self.assertEqual(post(proof="").status, 400); self.assertIn("access_denied", post(do="no").getheader("Location"))
        self.assertEqual(post(renews=self.a.who.device).status, 400); self.assertEqual(post(renews=self.b.who.device).status, 400); r, b = self.a.get("/connect?" + urllib.parse.urlencode(g.q)); self.assertIn("frame-ancestors 'none'", r.getheader("Content-Security-Policy")); self.assertNotIn(b"<script", b); [self.assertIn(x, b.decode()) for x in ("连接？</h1>", self.a.name, "给你发问卷和报告", "只看得到你对这些的答复", "允许后回到")]
        self.assertEqual(ask("GET", "/connect?" + urllib.parse.urlencode(g.q))[0].getheader("Location").split("?")[0], "/sign-in")
    def test_a_code_and_a_key_that_come_twice(self):
        g = Agent(self.a); works = lambda k: ask("POST", "/mcp", "{}", Authorization="Bearer " + k["access_token"])[0].status != 401
        g.code = g.agree(); self.assertEqual(g.token(code_verifier="x" * 43)[0], 400); self.assertEqual(g.token(redirect_uri="http://localhost:1/callback")[0], 400); self.assertEqual(g.token(client_id="x")[0], 400); self.assertEqual(g.token(resource="https://other.example")[0], 400); s, k = g.token(); self.assertEqual(s, 200); self.assertTrue(works(k)); self.assertEqual(g.token()[0], 400); self.assertFalse(works(k)); self.assertTrue(works(g.keys))
        s, n = g.refresh(); self.assertEqual(s, 200); self.assertTrue(works(n)); self.assertEqual(g.refresh()[0], 200)                                # a lost reply
        sql("update ticket set used_at = used_at - interval '6 min' where used_at is not null"); self.assertEqual(g.refresh()[0], 400); self.assertFalse(works(n)); self.assertEqual(g.refresh(n["refresh_token"])[0], 400)      # somebody has an old one
        g = Agent(self.a); sql("update ticket set expires_at = now() where kind = 'access'"); self.assertFalse(works(g.keys)); s, n = g.refresh(); self.assertTrue(works(n)); self.assertEqual(n["expires_in"], 3600)
    def test_a_connection_that_was_ended_is_over_at_once(self):
        g = Agent(self.a); i = g.ask(False); self.assertIn("我的电脑", self.a.get("/connections")[1].decode()); i = re.search(r"id ([0-9a-f]{32})", words(i))[1]; self.assertEqual(self.a.form("/connections", {"end": a_device(g)}, Origin="https://evil.example")[0].status, 403); self.a.form("/connections", {"end": a_device(g)})
        self.assertEqual(ask("POST", "/mcp", "{}", Authorization="Bearer " + g.keys["access_token"])[0].status, 401); self.assertEqual(g.refresh()[0], 400); self.assertEqual(len(self.a.api("home")["surveys"]), 1)                    # the question is still theirs
        self.a.form("/connections", {"end": self.a.who.device}); self.assertEqual(self.a.get("/api/home")[0].status, 401)
    def test_an_account_goes_with_all_that_is_in_it(self):
        g, h = Agent(self.a), Agent(self.b); i = g.ask()["taskId"]; r = g.tool("send_report", title="私事", html="<p>私事</p>")["taskId"]; h.ask(); up = json.loads(words(g.tool("upload_page"))); ask("POST", up["url"][len(A):], b"<p>never sent</p>"); me = self.a.who.person; s = store.start(self.a.who, r, None, None); self.a.api(f"save/{i}/a", {"choice": "明天"}); keys = [x for x, in sql("select key from file where person_id = %s", me)]; self.assertTrue(all(store.files.path(k).exists() for k in keys) and keys)
        sql("insert into used (person_id, sound) values (%s, 700) on conflict (person_id, day) do update set sound = 700", me); sql("insert into used (person_id, day, sound) values (%s, current_date - 1, 900)", me); paid = lambda: sql("select sound_today() as n")[0][0]; before = paid(); tables = [x for x, in sql("select table_name from information_schema.columns where table_schema = 'musagetes' and column_name = 'person_id'")]
        self.assertIn("/connections", self.a.api("home")["account"]); self.assertEqual(self.a.form("/connections", {"do": "forget"}, Origin="https://evil.example")[0].status, 403); b = self.a.form("/connections", {"do": "delete"})[1].decode(); self.assertIn("找不回来", b); self.assertIn(self.a.name, b); yes = {"do": "forget", "proof": re.search(r'name="proof" value="([^"]+)"', b)[1]}; self.assertEqual(self.a.get("/api/home")[0].status, 200)                      # asked, and nothing done yet
        w, b = self.a.form("/connections", yes); self.assertEqual(w.status, 200); self.assertIn("账号已删除", b.decode()); self.assertIn("Max-Age=0", w.getheader("Set-Cookie")); self.assertEqual(self.a.get("/api/home")[0].status, 401); self.assertEqual(ask("POST", "/mcp", "{}", Authorization="Bearer " + g.keys["access_token"])[0].status, 401); self.assertEqual(g.refresh()[0], 400)
        self.assertEqual({t: n for t in tables if (n := sql(f"select count(*) as n from {t} where person_id = %s", me)[0][0])}, {"file": len(keys)}); store.sweep_files(); self.assertEqual(sql("select key from file where person_id = %s", me), [(up["page"],)]); self.assertTrue(store.files.path(up["page"]).exists())
        sql("update file set drop_at = drop_at - interval '11 min' where person_id = %s", me); store.sweep_files(); self.assertEqual(sql("select count(*) as n from file where person_id = %s", me)[0][0], 0); self.assertFalse([k for k in keys if store.files.path(k).exists()])
        self.assertEqual(paid(), before); self.assertEqual(len(self.b.api("home")["surveys"]), 1); self.assertEqual(self.a.form("/connections", yes)[0].status, 401)                                 # what was paid for counts on, the other one keeps all, and a second tap finds nobody
    def test_a_tap_on_a_page_of_somebody_else_deletes_nobody(self):
        page = lambda p: re.search(r'name="proof" value="([^"]+)"', p.form("/connections", {"do": "delete"})[1].decode())[1]; mine = page(self.a); there = lambda: sql("select count(*) from person where id = any(%s)", [self.a.who.person, self.b.who.person])[0][0]; again = Person(self.a.name)
        for who, q in ((self.b, {"proof": mine}), (again, {"proof": mine}), (self.a, {}), (self.a, {"proof": mine[:-2] + "xx"}), (self.a, {"proof": accounts.signed("agree", [self.a.who.person, self.a.who.device], 300)}), (self.a, {"proof": accounts.signed("forget", [self.a.who.person, self.a.who.device], -1)})):
            with self.subTest(q): r, b = who.form("/connections", {"do": "forget", **q}); self.assertEqual((r.status, there()), (409, 2)); self.assertIn("请再确认一次", b.decode()); self.assertIn(who.name, b.decode())         # the other tab signed in somebody else, or the same person anew
        self.assertEqual(self.b.form("/connections", {"do": "forget", "proof": page(self.b)})[0].status, 200); self.assertEqual(there(), 1); self.assertEqual(self.a.get("/api/home")[0].status, 200)
    def test_where_one_person_is_at_home_there_is_no_account_to_delete(self):
        was = (T.TMP / "config.json").read_text(); self.addCleanup(lambda: (T.TMP / "config.json").write_text(was)); (T.TMP / "config.json").write_text("{}")
        with self.assertRaises(PermissionError): web.H.connect(mock.Mock(form=lambda: {"do": "forget"}), True, self.a.who, "connections")
        self.assertNotIn("删除账号", accounts.connections_page([])); (T.TMP / "config.json").write_text(was); self.assertIn("删除账号", accounts.connections_page([]))
    def test_the_page_by_which_a_client_says_who_it_is(self):
        url = "https://agent.example/client.json"; d = {"client_id": url, "client_name": "Agent <b>", "redirect_uris": [HERE.replace(":4711", "")]}; ps = lambda **kw: "/connect?" + urllib.parse.urlencode({**self.q(), "client_id": url, **kw})
        with mock.patch.object(accounts, "document", lambda u: d): accounts.KNOWN.clear(); r, b = self.a.get(ps()); self.assertEqual(r.status, 200); self.assertIn("agent.example", b.decode()); self.assertNotIn("<b>", b.decode())
        with mock.patch.object(accounts, "document", lambda u: {**d, "client_id": url + "x"}): accounts.KNOWN.clear(); self.assertEqual(self.a.get(ps())[0].status, 400)
        with mock.patch.object(accounts.socket, "create_connection", side_effect=AssertionError("it called")):
            for host in ("127.0.0.1", "10.0.0.8", "169.254.169.254", "100.100.1.1", "::1", "::ffff:10.0.0.1", "fd00::1", "192.168.1.1"):
                accounts.KNOWN.clear(); accounts.fetches.at.clear()
                with mock.patch.object(accounts.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (host, 443))]): self.assertIsNone(accounts.client("https://inside.example/x"), host)
            for u in ("http://agent.example/x", "https://agent.example", "https://agent.example:8443/x", "https://u@agent.example/x", "file:///etc/passwd", "https://agent.example/a/../b"): self.assertIsNone(accounts.client(u), u)
    def q(self): return {"response_type": "code", "redirect_uri": HERE, "code_challenge": "a" * 43, "code_challenge_method": "S256", "state": "s1", "resource": A + "/mcp"}
    def test_too_many_calls(self):
        g, h = Agent(self.a), Agent(self.b)
        with mock.patch.object(accounts, "often", accounts.Often(5, 60)): self.assertEqual([ask("POST", "/mcp", "{}", Authorization="Bearer " + g.keys["access_token"])[0].status for _ in range(7)][-1], 429); h.tool("list_sent")
    def test_a_repeated_call_costs_nothing_and_leaves_nothing(self):
        """A lost reply: the same id again, also at the limit, also with an uploaded page. A refused one leaves no page behind."""
        g = Agent(self.a); before = (T.TMP / "config.json").read_text(); self.addCleanup(lambda: (T.TMP / "config.json").write_text(before)); (T.TMP / "config.json").write_text(json.dumps({**json.loads(before), "limits": {"reports": 3, "storage_mb": 1}}))
        files = lambda: sql("select count(*), coalesce(sum(bytes), 0) from file where person_id = %s and (drop_at is null or drop_at > clock_timestamp())", self.a.who.person)[0]
        k = {"title": "同一份", "html": "x" * 600_000, "request_id": "r1"}; self.assertEqual(len({g.tool("send_report", **k)["taskId"] for _ in range(4)}), 1); self.assertEqual(files(), (1, 600_000)); self.assertTrue(g.tool("send_report", **{**k, "html": "other"})["isError"]); self.assertEqual(files(), (1, 600_000)); self.assertEqual(sum(store.files.path(x).exists() for x, in sql("select key from file where person_id = %s", self.a.who.person)), 1)
        ts = []; go = [threading.Thread(target=lambda: ts.append(g.tool("send_report", title="同时", html="y", request_id="r2")["taskId"])) for _ in range(6)]; [t.start() for t in go]; [t.join() for t in go]; self.assertEqual((len(ts), len(set(ts)), files()), (6, 1, (2, 600_001)))
        u = json.loads(words(g.tool("upload_page"))); ask("POST", u["url"][len(A):], b"<p>z</p>"); p = {"title": "上传的", "page": u["page"], "request_id": "r3"}; self.assertEqual(g.tool("send_report", **p)["taskId"], g.tool("send_report", **p)["taskId"]); self.assertIn("nothing more", words(g.ask()))
        self.assertEqual(sql("select sent from used where person_id = %s", self.a.who.person)[0][0], 3)
    def test_one_call_repeated_by_twenty_at_once_is_one_report(self):
        """Also where there is room for only one: whoever comes second is not refused for what the first one took."""
        g = Agent(self.a); before = (T.TMP / "config.json").read_text(); self.addCleanup(lambda: (T.TMP / "config.json").write_text(before))
        for n, limits in enumerate(({"storage_mb": 1}, {"reports": 1})):
            for t in ("todo", "file", "used"): sql(f"delete from musagetes.{t} where person_id = %s", self.a.who.person)
            (T.TMP / "config.json").write_text(json.dumps({**json.loads(before), "limits": limits})); got = []; k = {"title": "same", "html": "x" * 600_000, "request_id": f"race{n}"}
            go = [threading.Thread(target=lambda: got.append(g.tool("send_report", **k))) for _ in range(20)]; [x.start() for x in go]; [x.join() for x in go]
            self.assertEqual((len(got), len({x.get("taskId") for x in got})), (20, 1), limits); self.assertNotIn(None, [x.get("taskId") for x in got]); self.assertEqual(sql("select count(*), sum(bytes) from file where person_id = %s", self.a.who.person)[0], (1, 600_000)); self.assertEqual(self.a.get("/report/" + got[0]["taskId"])[1].count(b"x" * 600_000), 1)
    def test_many_at_once_do_not_pass_a_limit_together(self):
        gs = [Agent(self.a), Agent(self.a)]; before = (T.TMP / "config.json").read_text(); self.addCleanup(lambda: (T.TMP / "config.json").write_text(before))
        for limits, html, most in (({"reports": 2}, "x", 2), ({"storage_mb": 1}, "x" * 400_000, 3)):
            sql("delete from musagetes.todo where person_id = %s", self.a.who.person); sql("delete from musagetes.file where person_id = %s", self.a.who.person); sql("delete from musagetes.used where person_id = %s", self.a.who.person); (T.TMP / "config.json").write_text(json.dumps({**json.loads(before), "limits": limits}))
            got = []; go = [threading.Thread(target=lambda n=n: got.append(g.say("tools/call", {"name": "send_report", "arguments": {"title": str(n), "html": html}}, status=200)["result"].get("status")) if (g := gs[n % 2]) else 0) for n in range(12)]; [x.start() for x in go]; [x.join() for x in go]
            self.assertEqual((len(got), got.count("working"), sql("select count(*) from todo where person_id = %s", self.a.who.person)[0][0]), (12, most, most), limits)
    def test_a_full_disk_leaves_nothing_and_the_same_call_works_later(self):
        g = Agent(self.a); who = self.a.who.person; rows = lambda: sql("select count(*) from file where person_id = %s", who)[0][0]; n = rows(); k = {"title": "满", "html": "<p>满</p>", "request_id": "full"}; u = json.loads(words(g.tool("upload_page"))); up = lambda: ask("POST", u["url"][len(A):], b"<p>u</p>")[0].status
        lie = lambda: sum(1 for p in (config.ROOT / "files").rglob("*") if p.is_file()); m = lie(); real = os.replace
        with mock.patch.object(store.files.os, "replace", mock.Mock(side_effect=OSError(28, "No space left on device"))): self.assertEqual(g.say("tools/call", {"name": "send_report", "arguments": k}, status=503)["error"]["message"], "try again"); self.assertEqual((up(), rows(), lie()), (503, n, m))
        self.assertEqual(g.tool("send_report", **k)["status"], "working"); self.assertEqual((up(), rows(), lie()), (200, n + 2, m + 2)); self.assertEqual(g.tool("send_report", title="u", page=u["page"])["status"], "working")
    def test_a_bucket_that_is_away_for_a_moment_costs_only_that_moment(self):
        """Nothing can be written and nothing taken away: the same upload and the same call work once it is back, and nothing half there gets into the inbox."""
        g = Agent(self.a); who = self.a.who.person; u = json.loads(words(g.tool("upload_page"))); up = lambda b=b"<p>u</p>": ask("POST", u["url"][len(A):], b)[0].status; k = {"title": "weg", "html": "<p>weg</p>", "request_id": "away"}
        away = store.Down("away"); off = lambda: mock.patch.multiple(store.files, put=mock.Mock(side_effect=away), delete=mock.Mock(side_effect=away))
        with off(): self.assertEqual((up(), up()), (503, 503)); g.say("tools/call", {"name": "send_report", "arguments": k}, status=503)
        self.assertIn("no such page", words(g.tool("send_report", title="leer", page=u["page"]))); store.sweep_files()
        self.assertEqual(up(), 200); i = g.tool("send_report", **k)["taskId"]; self.assertEqual(g.tool("send_report", **k)["taskId"], i); store.sweep_files(); self.assertEqual(sql("select count(*) from file where person_id = %s and coalesce(bytes, 0) = 0", who)[0][0], 0)
        self.assertNotEqual(up(b"<p>other</p>"), 200); self.assertEqual(store.files.get(u["page"]), b"<p>u</p>"); self.assertIn("taskId", g.tool("send_report", title="da", page=u["page"]))
    def test_what_lies_there_from_before_counts(self):
        g = Agent(self.a); before = (T.TMP / "config.json").read_text(); self.addCleanup(lambda: (T.TMP / "config.json").write_text(before)); (T.TMP / "config.json").write_text(json.dumps({**json.loads(before), "limits": {"storage_mb": 1}})); who = self.a.who.person
        for n in range(1101): sql("insert into file (key, person_id, drop_at) values (%s, %s, null)", f"report/old-{who}-{n}", who)
        store.files.put(f"report/old-{who}-7", b"x" * 600_000); store.measure(); store.measure()                # the others are gone from the disk: they weigh nothing, and are not asked for again
        self.assertEqual(sql("select count(*), count(bytes), sum(bytes) from file where person_id = %s", who)[0], (1101, 1101, 600_000)); self.assertEqual(sql("select count(*) from file where bytes is null")[0][0], 0)
        self.assertEqual(g.tool("send_report", title="1", html="x" * 600_000)["status"], "working"); self.assertIn("nothing more", words(g.tool("send_report", title="2", html="x" * 600_000)))
    def test_one_person_cannot_use_up_what_all_share(self):
        """What has begun goes on; the next one is refused in words, and the other person notices nothing."""
        g, h = Agent(self.a), Agent(self.b); before = (T.TMP / "config.json").read_text(); c = json.loads(before)
        def limits(**kw): (T.TMP / "config.json").write_text(json.dumps({**c, "limits": kw})); config.config.cache_clear() if hasattr(config.config, "cache_clear") else None
        self.addCleanup(lambda: ((T.TMP / "config.json").write_text(before), config.config.cache_clear() if hasattr(config.config, "cache_clear") else None))
        limits(reports=2, speech_minutes=1, storage_mb=1); i = g.tool("send_report", title="1", html="<p>1</p>")["taskId"]; g.ask(); self.assertIn("nothing more", words(g.ask())); self.assertEqual(h.ask()["status"], "working")
        chunk = lambda s, n, size: ask("POST", f"/api/chunk/{s}/audio/{n}", b"x" * size, Cookie="musagetes=" + self.a.cookie, X_Talk="1")[0].status
        s = self.a.api("start", {"report": i})["session"]; self.assertEqual([chunk(s, n, 200_000) for n in (0, 0, 1, 1, 0)], [200] * 5); self.assertEqual(sql("select sound from used where person_id = %s", self.a.who.person)[0][0], 400_000); self.a.api("start", {"report": i}); self.assertEqual(chunk(s, 2, 200_000), 200); self.assertEqual(self.a.api("start", {"report": i}, 429)["error"], "这个月的语音用完了，可以打字"); self.a.api("talk/start", {}, 429)
        j = h.tool("send_report", title="1", html="<p>1</p>")["taskId"]; self.b.api("start", {"report": j}); sql("update used set day = day - 31"); s = self.a.api("start", {"report": i})["session"]; self.assertTrue(s)
        self.assertIn("status", g.tool("send_report", title="big", html="x" * 1_100_000)); self.assertIn("nothing more", words(g.tool("send_report", title="2", html="<p>2</p>"))); u = json.loads(words(g.tool("upload_page"))); self.assertEqual(ask("POST", u["url"][len(A):], b"<p>x</p>")[0].status, 429)
class Joining(unittest.TestCase):
    """People who come by themselves, with an account they have elsewhere. The provider is a stand-in, the way there and back is ours."""
    I = "https://accounts.example"; CAPS = {"speech_minutes": 60, "speech_minutes_a_day_for_all": 100, "reports": 10, "storage_mb": 10}
    def setUp(self):
        before = (T.TMP / "config.json").read_text(); self.addCleanup(lambda: (T.TMP / "config.json").write_text(before)); self.set("anyone"); self.claims = {}
        for n, v in {"provider": lambda i, h: {"issuer": self.I, "authorization_endpoint": self.I + "/go", "token_endpoint": self.I + "/token"}, "fetch": self.token, "newcomers": accounts.Often(5, 3600), "crowd": accounts.Often(200, 86400)}.items(): p = mock.patch.object(accounts, n, v); p.start(); self.addCleanup(p.stop)
    def set(self, join, **kw): (T.TMP / "config.json").write_text(json.dumps({"address": A, "sign_in": {"with": "openid", "name": "Google", "issuer": self.I, "client_id": "me", "client_secret_command": "echo s", "join": join}, "limits": self.CAPS, **kw}))
    def token(self, url, form): self.assertEqual((url, form["client_secret"], form["code"]), (self.I + "/token", "s", "c")); return {"id_token": "x." + accounts.b64(json.dumps({"iss": self.I, "aud": "me", "exp": time.time() + 60, "nonce": self.q["nonce"], "email_verified": True, **self.claims}).encode()) + ".x"}
    def come(self, sub, ip="10.0.0.1", next="/", spoil=None, **claims):
        r, _ = ask("GET", "/leave?" + urllib.parse.urlencode({"next": next})); self.q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.getheader("Location")).query)); c = re.search("musagetes_away=[^;]+", r.getheader("Set-Cookie"))[0]; self.assertEqual((self.q["code_challenge_method"], self.q["redirect_uri"]), ("S256", A + "/signed-in"))
        self.claims = {"sub": sub, "email": sub + "@mail.example", "name": sub, **claims}; r, b = ask("GET", "/signed-in?" + urllib.parse.urlencode({"code": "c", "state": spoil or self.q["state"]}), Cookie=c, X_Forwarded_For="1.2.3.4, " + ip); k = re.search(r"musagetes=([\w-]+)", r.getheader("Set-Cookie") or ""); return r.status, r.getheader("Location"), k and store.sign_in(k[1].encode())[0].person, b.decode()
    def test_who_registers_has_an_inbox_and_the_same_account_is_the_same_person(self):
        n = uuid.uuid4().hex; self.assertIn("用 Google 登录或注册", ask("GET", "/sign-in")[1].decode()); s, to, p, _ = self.come(n, next="/connections"); self.assertEqual((s, to), (303, "/connections")); self.assertTrue(p); self.assertEqual(self.come(n, email="new@mail.example")[2], p); self.assertNotEqual(self.come(n + "x", email=n + "@mail.example")[2], p)      # the address is not who somebody is
        page = ask("GET", "/sign-in")[1].decode(); self.assertIn('aria-label="用 Google 登录或注册"><svg', page); self.assertNotIn("<form", page); self.assertIn('name="code"', ask("GET", "/sign-in?code=AB")[1].decode()); self.assertIn('name="code"', self.a_wrong_code())      # one way in, unless a link brought a code
        for bad in ({"nonce": "other"}, {"aud": "another"}, {"iss": "https://evil.example"}, {"exp": 1}): self.assertEqual(self.come(n, **bad)[::2], (403, None), bad)
        self.assertEqual(self.come(n, spoil="x")[::2], (403, None)); self.assertEqual(self.come(n, next="//evil.example")[1], "/")
    def a_wrong_code(self): accounts.tries.at.clear(); return ask("POST", "/enter", urllib.parse.urlencode({"code": "x", "next": "/"}), Content_Type="application/x-www-form-urlencoded", Origin=A)[1].decode()
    def test_the_mail_address_is_kept_nowhere(self):
        n = uuid.uuid4().hex; p = self.come(n, name=None)[2]; self.assertEqual(store.called(store.Who(p)), "?")
        for t in [x[0] for x in sql("select table_name from information_schema.tables where table_schema = 'musagetes' and table_type = 'BASE TABLE'")]: self.assertEqual(sql(f"select 1 from musagetes.{t} x where x::text like %s", f"%{n}@mail%"), [], t)
    def test_the_pages_speak_the_language_of_the_browser(self):
        """All of our own pages for somebody who reads English: not a word of Chinese, but for names that were given."""
        en = {"Accept_Language": "en-US,en;q=0.9"}; n = uuid.uuid4().hex; p = Person("Ada"); got = [ask("GET", "/sign-in", **en), ask("POST", "/enter", urllib.parse.urlencode({"code": "x", "next": "/"}), Content_Type="application/x-www-form-urlencoded", Origin=A, **en), ask("GET", "/connections", Cookie="musagetes=" + p.cookie, **en), ask("GET", "/connect?client_id=x", Cookie="musagetes=" + p.cookie, **en)]
        got += [p.form("/connections", {"do": x}, **en) for x in ("code", "delete", "forget")]; g = Agent(p); got.append(ask("GET", "/connect?" + urllib.parse.urlencode(g.q), Cookie="musagetes=" + p.cookie, **en))
        for r, b in got: b = b.decode(); self.assertIn('<html lang="en">', b); self.assertIsNone(re.search(r"[\u3400-\u9fff]", b), re.findall(r"[^<>]*[\u3400-\u9fff][^<>]*", b))
        self.assertIn("Sign in or register with Google", got[0][1].decode()); self.assertIn("This code is wrong or has expired.", got[1][1].decode()); self.assertIn("Delete this account?", got[5][1].decode()); self.assertIn("Please confirm once more.", got[6][1].decode()); self.assertIn("See your answers to those, and nothing else", got[7][1].decode())
        r, b = ask("POST", "/api/save/none/a", "{}", Cookie="musagetes=" + p.cookie, Origin=A, X_Talk="1", **en); accounts.tries.at.clear(); self.assertIsNone(re.search(r"[\u3400-\u9fff]", b.decode()))
    def test_who_signs_in_can_read_first_what_is_kept(self):
        self.assertNotIn("/privacy", ask("GET", "/sign-in")[1].decode()); self.set("anyone", site="https://example/"); self.assertIn('href="https://example/privacy">隐私说明</a>', ask("GET", "/sign-in")[1].decode())
    def test_the_push_services_are_told_who_answers_for_the_service(self):
        for more, who in (({}, "noreply@example.com"), ({"contact": "help@example"}, "help@example")):
            self.set("anyone", **more)
            with mock.patch.object(store, "phones", lambda p: [(1, {})]), mock.patch.object(store, "waiting", lambda w: 0), mock.patch("pywebpush.webpush") as sent: self.assertEqual(web.push(uuid.uuid4(), "a", "b", "c"), 1); self.assertEqual(sent.call_args[1]["vapid_claims"], {"sub": "mailto:" + who})
    def test_the_log_does_not_say_what_somebody_looks_for(self):
        def line(path):
            with contextlib.redirect_stdout(io.StringIO()) as out: LOG(mock.Mock(path=path, command="GET"), "", "x", "200")
            return out.getvalue()
        a, b, c = line("/api/archive?words=salary+cut"), line("/api/home?list&390x844"), line("/upload/secret")
        self.assertRegex(a, r"GET /api/archive 200\n$"); self.assertIn("/api/home?list&390x844 200", b); self.assertNotIn("secret", c)
    def test_the_cookie_for_the_way_back_is_secure_where_there_is_https(self):
        for a, secure in ((A, True), ("http://localhost:58500", False)): self.set("anyone", address=a); c = ask("GET", "/leave")[0].getheader("Set-Cookie"); self.assertEqual(("; Secure" in c, "; HttpOnly" in c), (secure, True), a)      # Chromium and WebKit of today bring a Secure one back to localhost too, but no rule says that a browser must
    def test_a_body_that_does_not_say_its_length(self):
        c = http.client.HTTPConnection("127.0.0.1", T.SERVER.server_port, timeout=10); self.addCleanup(c.close); good = json.dumps({"client_name": "x", "redirect_uris": [HERE]}).encode()
        def go(parts, path="/register", **h):
            with contextlib.suppress(BrokenPipeError): c.request("POST", path, iter(parts), {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in h.items()}}, encode_chunked=True)            # what is too long is refused before all of it is there
            r = c.getresponse(); r.read(); return r.status
        self.assertEqual([go([good[:9], good[9:]]), go([good])], [201, 201]); line = c.sock; self.assertEqual(go([good]), 201); self.assertIs(c.sock, line); self.assertEqual(go([b"x" * 30000]), 400)             # one line for all of them, and nothing left on it
    def test_nothing_is_smuggled_behind_a_request(self):
        two, end = b"GET /sign-in HTTP/1.1\r\nHost: x\r\n\r\n", b"0\r\n\r\n"; good = json.dumps({"client_name": "x", "redirect_uris": [HERE]}).encode(); cl = lambda n: b"Content-Length: %s\r\n" % str(n).encode(); te = lambda x: b"Transfer-Encoding: %s\r\n" % x
        def go(line, head, body):
            with socket.create_connection(("127.0.0.1", T.SERVER.server_port), 10) as s: s.sendall(line + b" HTTP/1.1\r\nHost: x\r\n" + head + b"\r\n" + body + two); s.settimeout(3); got = b"".join(iter(lambda: s.recv(65536), b"")); return re.findall(rb"HTTP/1.1 (\d+)", got)       # the line has to end: else this waits, and fails
        for line in (b"POST /register", b"POST /mcp", b"GET /sign-in", b"OPTIONS /register", b"DELETE /mcp"):
            for name, head, body in (("two encodings", te(b"chunked") + te(b"gzip"), end), ("the same twice", te(b"chunked") * 2, end), ("two in one", te(b"gzip, chunked"), end), ("another", te(b"identity"), b""), ("two lengths", cl(1) + cl(9), b"x"), ("one length twice", cl(1) * 2, b"x"),
                    ("both", te(b"chunked") + cl(5), end), ("both, the other way round", cl(5) + te(b"chunked"), end), ("not a number", cl("+1"), b"x"), ("nor this", cl("1_0"), b"x" * 10), ("nor nothing", cl(""), b""), ("a name with a space", b"Transfer-Encoding : chunked\r\n", end), ("a line that is none", b"nonsense\r\n" + te(b"chunked"), end)):
                with self.subTest(line=line, name=name): self.assertEqual(go(line, head, body), [b"400"])
        for name, line, head, body, code in (("a length below nothing", b"POST /register", te(b"chunked"), b"-5\r\n\r\n", b"400"), ("a piece longer than it says", b"POST /register", te(b"chunked"), b"1\r\nxyz\r\n" + end, b"400"), ("a body where none is read", b"GET /sign-in", cl(1), b"x", b"200"),
                ("and in pieces", b"GET /sign-in", te(b"chunked"), b"1\r\nx\r\n" + end, b"200"), ("a page that is not there", b"POST /nowhere", cl(1), b"x", b"404")):
            with self.subTest(name): self.assertEqual(go(line, head, body), [code])
        for head, body in ((cl(len(good)), good), (te(b"Chunked"), b"%x\r\n%s\r\n" % (len(good), good) + end)):                                     # what is right goes on: both are answered, and the line stays
            with socket.create_connection(("127.0.0.1", T.SERVER.server_port), 10) as s:
                s.sendall(b"POST /register HTTP/1.1\r\nHost: x\r\n" + head + b"\r\n" + body + two); s.settimeout(3); got = b""
                while got.count(b"HTTP/1.1 ") < 2: got += s.recv(65536)
                self.assertEqual(re.findall(rb"HTTP/1.1 (\d+)", got), [b"201", b"200"])
    def test_nobody_makes_accounts_by_the_dozen(self):
        n = uuid.uuid4().hex; s = self.come(n, email_verified=False); self.assertEqual(s[0], 403); self.assertIn("邮箱还没有验证", s[3]); got = [self.come(f"{n}{i}")[0] for i in range(7)]; self.assertEqual(got, [303] * 5 + [403] * 2)
        self.assertIn("太多", self.come(n + "9")[3]); self.assertEqual(self.come(n + "0")[0], 303); self.assertEqual(self.come(n + "9", ip="10.0.0.2")[0], 303)              # who is here already comes in, and so does somebody from elsewhere
        with mock.patch.object(accounts, "crowd", accounts.Often(1, 86400)): self.assertEqual([self.come(f"{n}far{i}", ip=f"10.0.1.{i}")[0] for i in range(2)], [303, 403])
    def test_only_who_is_named_where_not_everybody_may(self):
        n = uuid.uuid4().hex; self.set([f"{n}@mail.example", "@firm.example"]); self.assertNotIn("注册", ask("GET", "/sign-in")[1].decode()); self.assertEqual([self.come(n)[0], self.come(n + "b", email="x@firm.example")[0], self.come(n + "c", email="x@firm.example.evil")[0], self.come(n + "d", email="x@firm.example", email_verified=False)[0]], [303, 303, 403, 403])
    def test_all_limits_have_to_be_there_before_anybody_may_come(self):
        self.assertEqual(accounts.uncapped(), []); self.set("anyone", limits={"speech_minutes": 5, "reports": 1}); self.assertEqual(accounts.uncapped(), ["speech_minutes_a_day_for_all", "storage_mb"]); self.set(["a@b.example"], limits={}); self.assertEqual(accounts.uncapped(), [])
    def test_all_together_have_one_limit_a_day_for_what_they_say(self):
        ps = [store.Who(self.come(uuid.uuid4().hex, ip=f"10.0.2.{i}")[2], "d") for i in range(2)]; sql("delete from used"); self.addCleanup(sql, "delete from used"); self.set("anyone", limits={**self.CAPS, "speech_minutes_a_day_for_all": 2}); say = lambda p: store.start(p, None, None, None)
        for p in ps: sql("insert into used (person_id, sound) values (%s, 480000)", p.person)
        with self.assertRaises(store.Spent) as e: say(ps[0])
        self.assertEqual(str(e.exception), "today"); sql("update used set day = day - 1"); self.assertTrue(say(ps[0]))

class Split(unittest.TestCase):
    """The pages lie elsewhere: app.example speaks to api.example, both of one domain."""
    F = "https://app.example"
    def setUp(self):
        before = (T.TMP / "config.json").read_text(); self.addCleanup(lambda: (T.TMP / "config.json").write_text(before)); self.p = Person("前" + uuid.uuid4().hex[:6]); self.g = Agent(self.p); (T.TMP / "config.json").write_text(json.dumps({**json.loads(before), "front": self.F + "/"}))
    def far(self, method, path, body=None, origin=F, **h): return ask(method, path, body, **{"Origin": origin, "Cookie": "musagetes=" + self.p.cookie, "Sec_Fetch_Site": "same-site", **h})
    def test_only_our_pages_may_call_with_the_sign_in(self):
        i = self.g.ask()["taskId"]; allow = lambda r: (r.getheader("Access-Control-Allow-Origin"), r.getheader("Access-Control-Allow-Credentials")); yes = (self.F, "true")
        r, b = self.far("GET", "/api/home?list"); self.assertEqual((r.status, allow(r), r.getheader("Access-Control-Expose-Headers"), r.getheader("Vary")), (200, yes, "X-Version", "Origin")); self.assertIn(i.encode(), b)
        r, _ = self.far("OPTIONS", f"/api/save/{i}/a", Access_Control_Request_Method="POST", Access_Control_Request_Headers="x-talk", Cookie=""); self.assertEqual((r.status, allow(r)), (204, yes)); self.assertIn("X-Talk", r.getheader("Access-Control-Allow-Headers"))
        for w in ("oauth-protected-resource", "oauth-protected-resource/mcp", "oauth-authorization-server"):                       # said once: a browser takes no answer that says it twice
            for origin, to in ((self.F, self.F), ("https://other.example", "*")): self.assertEqual(self.far("GET", "/.well-known/" + w, origin=origin)[0].getheader("Access-Control-Allow-Origin"), to)
        r, _ = self.far("POST", f"/api/save/{i}/a", '{"choice": "今天"}'.encode(), X_Talk="1"); self.assertEqual((r.status, allow(r)), (200, yes))
        r, _ = self.far("GET", "/api/home", Cookie=""); self.assertEqual((r.status, allow(r)), (401, yes))                    # the page has to learn that it is signed out
        r, _ = self.far("GET", "/report/none"); self.assertEqual((r.status, allow(r)), (404, yes))
        for o in ("https://evil.example", "https://app.example.evil", "https://x.app.example", "http://app.example", "null", ""):
            r, _ = self.far("GET", "/api/home", origin=o); self.assertEqual(allow(r), (None, None), o); r, _ = self.far("OPTIONS", f"/api/save/{i}/a", origin=o); self.assertEqual((r.status, allow(r)), (403, (None, None)), o)
        self.assertEqual(self.far("POST", f"/api/save/{i}/a", "{}")[0].status, 403); self.assertEqual(self.far("POST", "/enter", "code=x")[0].status, 403); self.assertEqual(self.far("POST", "/connections", "do=code")[0].status, 403)       # the forms are of the service's own pages
    def test_a_report_shows_itself_only_in_our_pages(self):
        i = self.g.tool("send_report", title="r", html="<p>r</p>")["taskId"]; r, _ = self.p.get("/report/" + i); rules = r.getheader("Content-Security-Policy"); self.assertIn("sandbox allow-scripts;", rules); self.assertTrue(rules.endswith("frame-ancestors " + self.F), rules)
    def test_who_signs_in_comes_to_the_app(self):
        p = mock.patch.object(accounts, "tries", accounts.Often(50, 60)); p.start(); self.addCleanup(p.stop)
        for path in ("/", "/t/abc"): self.assertEqual(ask("GET", path)[0].getheader("Location"), self.F + path)
        self.assertEqual(ask("GET", "/t/a%0d%0aX:1")[0].getheader("X"), None); link = accounts.invite("新"); self.assertTrue(link.startswith(A + "/sign-in?code=")); self.assertNotIn(b"manifest", ask("GET", "/sign-in")[1])
        for to, there in (("/t/abc", self.F + "/t/abc"), ("/connections", A + "/connections"), ("/connect?client_id=x", A + "/connect?client_id=x"), ("//evil.example", self.F + "/"), ("https://evil.example", self.F + "/"), ("/connectors", self.F + "/connectors")):
            r, _ = self.p.form("/enter", {"code": accounts.invite("新").partition("code=")[2], "next": to}, cookie=""); self.assertEqual((r.status, r.getheader("Location")), (303, there)); self.assertIn("HttpOnly; SameSite=Lax", r.getheader("Set-Cookie")); self.assertNotIn("Domain", r.getheader("Set-Cookie"))
        r, b = self.p.form("/connections", {"do": "code"}); self.assertIn(self.F.encode(), b); self.assertIn(f'href="{self.F}/"'.encode(), b)
    def test_the_folder_of_pages(self):
        with tempfile.TemporaryDirectory() as t:
            web.front.write(t + "/out"); web.front.write(t + "/out"); o = Path(t) / "out"; page = (o / "index.html").read_text(); v = json.loads((o / "vercel.json").read_text()); rules = {h["key"]: h["value"] for h in v["headers"][0]["headers"]}
            self.assertEqual(sorted(x.name for x in o.iterdir()), sorted([*web.front.KINDS, "index.html", "vercel.json"])); self.assertIn(f'SERVICE="{A}"', page); self.assertIn(json.dumps(web.front.version()), page); self.assertNotIn("__", re.search(r"<script>const VERSION.*", page)[0])
            self.assertIn(f"connect-src {A}; frame-src {A}; frame-ancestors 'none'", rules["Content-Security-Policy"]); self.assertEqual(v["rewrites"][0]["source"], "/t/:id"); (Path(t) / "mine").write_text("x"); self.assertRaises(SystemExit, web.front.write, t)
    def test_who_is_new_is_shown_what_to_give_their_agent(self):
        new = Person("neu"); see = lambda p: json.loads(p.get("api/home?list")[1]).get("connect"); self.assertEqual(see(new), {"mcp": A + "/mcp"})
        c = json.loads((T.TMP / "config.json").read_text()); (T.TMP / "config.json").write_text(json.dumps({**c, "site": "https://example/"})); self.assertEqual(see(new), {"mcp": A + "/mcp"}); Agent(new); self.assertIsNone(see(new))
    def test_an_agent_with_the_address_alone_hears_of_the_others_on_its_computer(self):
        """Before it has signed in, and once it is connected, in both ways of speaking. A service without a site names no address, and no empty one."""
        g = Agent(self.p); f = T.TMP / "config.json"; was = f.read_text(); self.addCleanup(f.write_text, was); old = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "x"}}
        def heard(site): f.write_text(json.dumps({**{k: v for k, v in json.loads(was).items() if k != "site"}, **site})); r, b = ask("POST", "/mcp", "{}"); self.assertEqual(r.status, 401); return json.loads(b)["error"]["message"], g.say("server/discover")["result"]["instructions"], g.say("initialize", old, False)["result"]["instructions"]
        for site in ({"site": "https://site.example"}, {"site": "https://site.example/"}):
            no, new, before = heard(site); self.assertEqual(new, before); self.assertLess(len(new), 4096); self.assertTrue(new.startswith(mcp.SAYS)); self.assertLess(no.index('"Set up" in https://site.example/skill.md'), no.index("claude mcp add"))
            for x in ("https://site.example/skill.md", "https://site.example/connect.sh", "Ask the person once", "In any other session do not bring it up"): self.assertIn(x, new)
        for site in ({}, {"site": ""}, {"site": None}):
            no, new, before = heard(site); self.assertEqual((new, before), (mcp.SAYS, mcp.SAYS))
            for x in ("skill.md", "connect.sh", "Set up", "None"): self.assertNotIn(x, no)
            self.assertIn("This is an MCP server. To connect only this client", no)
            at = [no.index(x) for x in ("look first (get)", "Only if it says there is none, add", "If it has this address, only login", "If it has another address, or you cannot tell, change nothing and tell the person", "Claude Code:", "Codex:")]; self.assertEqual(at, sorted(at))
            self.assertIn("claude mcp login musagetes, which refuses to run in an agent's shell: the person restarts Claude Code the way it was started", no[at[4]:at[5]]); self.assertIn("get and login need the same CLAUDE_CONFIG_DIR", no); self.assertIn("only after a restart", no)
            for part, c, get, add in ((no[at[4]:at[5]], "claude", "claude mcp get musagetes;", f"claude mcp add --transport http --scope user musagetes {A}/mcp;"), (no[at[5]:], "codex", "codex mcp get musagetes --json;", f"codex mcp add musagetes --url {A}/mcp,")):              # a second `add` of Codex takes the place of what was set by hand, and says nothing; whoever signs in without a look may sign in somewhere else
                have = [part.index(x) for x in (get, add, f"{c} mcp login musagetes")]; self.assertEqual(have, sorted(have)); self.assertEqual(no.count(f"{c} mcp add"), 1)
    def test_the_page_that_says_what_this_is(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertRaises(SystemExit, web.front.site, t + "/none"); c = json.loads((T.TMP / "config.json").read_text()); (T.TMP / "config.json").write_text(json.dumps({**c, "site": "https://example/"})); self.assertRaisesRegex(SystemExit, "contact", web.front.site, t + "/s"); (T.TMP / "config.json").write_text(json.dumps({**c, "site": "https://example/", "contact": "privacy@example.com"})); self.assertRaisesRegex(SystemExit, "operator", web.front.site, t + "/s"); self.assertFalse((Path(t) / "s").exists())      # who answers for the data has to be named, or nothing is written
            (T.TMP / "config.json").write_text(json.dumps({**c, "site": "https://example/", "contact": "privacy@example.com", "operator": "Example & Sons"})); web.front.site(t + "/s"); s = Path(t) / "s"; v = json.loads((s / "vercel.json").read_text()); at = {r["source"][1:]: r["destination"][1:] for r in v["rewrites"]}; private = (s / "privacy.html").read_text(); page, skill = (s / "index.html").read_text(), (s / "skill.md").read_text()
            for x in s.iterdir(): x.suffix in (".png", ".webp", ".woff2") or self.assertNotIn("{{", x.read_text())
            self.assertEqual({x for x in re.findall(r'(?:src|srcset|href)="/([^"]+)"|url\(/([^)]+)\)', page + private) for x in x if x and not (s / at.get(x, x)).is_file()}, set()); self.assertNotRegex(page, r"\b(Claude|Codex|Grok|Cursor|Gemini)\b")                  # everything it shows lies beside it, and it names nobody's product
            self.assertIn('<a href="/privacy">Privacy</a>', page); self.assertIn('href="mailto:privacy@example.com"', private); self.assertNotIn("<script", private)
            for x in (page, skill): self.assertIn(A + "/mcp", x); self.assertIn("https://example/skill.md", x); self.assertIn(self.F, x)
            self.assertIn("with the same `CLAUDE_CONFIG_DIR` if one is set", skill)
            self.assertEqual({n["name"] for n in mcp.TOOLS} - set(re.findall(r"\w+_\w+", skill)), set())
            self.assertTrue(skill.startswith("---\nname: musagetes\n")); self.assertEqual({"/skill.md", "/connect.sh", "/llms.txt"}, {h["source"] for h in v["headers"]} - {"/(.*)"})
    def test_together_nothing_is_allowed_to_anybody_else(self):
        (T.TMP / "config.json").write_text(json.dumps({"address": A, "sign_in": {"with": "code"}})); r, b = self.far("GET", "/api/home", origin=A); self.assertEqual((r.status, r.getheader("Access-Control-Allow-Origin")), (200, None)); self.assertEqual(self.far("OPTIONS", "/api/home")[0].status, 403)
        r, b = self.p.get("/"); self.assertIn(b'SERVICE=""', b); self.assertIn("connect-src 'self'; frame-src 'self'", r.getheader("Content-Security-Policy")); self.assertRaises(SystemExit, web.front.write, "/nowhere"); r, b = self.p.get("/api/key"); self.assertEqual((r.status, json.loads(b)), (200, {"key": web.vapid()[1]}))
def a_device(g): return store.sign_in(g.keys["access_token"].encode())[0].device
