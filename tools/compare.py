"""Two things that have to agree are compared.
  compare.py shapes FILE    what the stand-in of the page tests gives, and what the real service gave on the way through the chains
  compare.py rules REV      the sentences and places of an earlier version and of this one, on what was really said here. Counts only. Where the service was closed: on its last backup
  compare.py pages REV      the page of an earlier version with this service: it stays open while the service is replaced
  compare.py service REV    this page with the service of an earlier version: the pages go out first, and stay when the service goes back
  compare.py tools REV      what an agent could call in an earlier version, it can call in this one: its session and its card stay as they are"""
import importlib.util, io, json, os, re, shutil, subprocess, sys, tarfile, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(REPO / "server"))
# Notes every value the page is given, by its place and its kind: `gives load.docs[].title string`.
GIVEN = """const given = (to, b = backend) => {
  const walk = (x, at) => { if (x === null || x === undefined) return; if (Array.isArray(x)) return x.forEach(y => walk(y, at + '[]')); if (typeof x !== 'object') return to(at + ' ' + typeof x); for (const [k, v] of Object.entries(x)) walk(v, at + '.' + k) }
  for (const f of ['load', 'past', 'questions', 'draft']) { const was = b[f]; if (was) b[f] = async (...a) => { const r = await was.apply(b, a); walk(r, f === 'past' ? 'load.done' : f); return r } }
  const was = b.record; if (was) b.record = (id, level, rows, ...more) => was.call(b, id, level, r => { walk(r, 'record'); return rows(r) }, ...more)
}"""
# What a service before 2026-12-25 wrote into its page. A page that is open has it already, and the service of now would not know these names.
FILLED = {"OPEN": r"(location.pathname.match(/^\/t\/([\w-]+)$/)?.[1]??null)", "KEY": "(()=>{const r=new XMLHttpRequest;r.open('GET','/api/key',false);r.send();return JSON.parse(r.response).key})()"}
def shapes(file):
    real, played = ({l.split(" ", 1)[1] for l in Path(file).read_text().splitlines() if l.startswith(w + " ")} for w in ("gives", "played"))
    if not real or not played: return ["没有记录：两边的测试都要跑过。"]
    return [f"页面测试的替身给了「{x}」，真的服务从来没有给过。" for x in sorted(played - real)]
def tree(rev, to):
    """An earlier version of the program in a folder of its own. Before 2026-12-27 all of it lay in the root: there each of our folders leads."""
    tarfile.open(fileobj=io.BytesIO(subprocess.run(["git", "archive", rev], cwd=REPO, check=True, capture_output=True).stdout)).extractall(to, filter="data"); d = Path(to)
    if (d / "backend").exists(): (d / "backend").rename(d / "database"); (d / "backend").symlink_to("database"); [(d / x).symlink_to(".") for x in ("server", "web", "test", "tools")]
    return d
def put(x, d):
    """That folder as it is now, in place of the earlier one."""
    if (d / x).is_symlink(): (d / x).unlink(); [(d / f.name).unlink(missing_ok=True) for f in (REPO / x).glob("*.py")]
    shutil.rmtree(d / x, ignore_errors=True); shutil.copytree(REPO / x, d / x, ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
def ours(d): return [*(d / "hosted").glob("test_*.py"), *(d / "hosted").glob("*_played.py")]
def pages_by(d, front, *names):
    """The pages in that folder are made as the version they belong to makes them, whatever the service beside them would do: that is what lies where the pages lie while one of the two is ahead. front: that version's front.py."""
    (d / "server/front_page.py").write_text(front)
    with (d / "server/front.py").open("a") as f: f.write(f"\nimport front_page\n{', '.join(names)} = {', '.join('front_page.' + n for n in names)}\n")
def none_before(rev):
    """A fresh copy of the repository has nothing that ran before. That is said, and never counted as looked at."""
    sha = lambda r: subprocess.run(["git", "rev-parse", "-q", "--verify", r + "^{commit}"], cwd=REPO, capture_output=True, text=True).stdout.strip(); had, now = sha(rev), sha("HEAD")
    return not now or had == now or not had and not sha("HEAD^")
def load(folder):
    s = importlib.util.spec_from_file_location("rules_before", Path(folder) / "server/rules.py"); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
BACK = {"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}
def in_dump(file):
    """(heard, looks) of every recording in a dump, read out of it as text: no database is made for it, and nothing of it is written down."""
    import config                                                               # with it Postgres 17 is found where Homebrew puts it
    r = subprocess.run(["pg_restore", "--data-only", "-n", "musagetes", "-t", "recording", "-f", "-", file], capture_output=True, text=True)
    if r.returncode or not (m := re.search(r"^COPY musagetes\.recording \((.+)\) FROM stdin;\n(.*?)^\\\.$", r.stdout, re.M | re.S)): raise RuntimeError(f"{file} 读不出录音")
    at = [m[1].split(", ").index(x) for x in ("heard", "looks")]; plain = lambda v: None if v == r"\N" else json.loads(re.sub(r"\\(.)", lambda x: BACK.get(x[1], x[1]), v))
    return [x for l in m[2].split("\n")[:-1] if (x := tuple(plain(l.split("\t")[i]) for i in at))[0]]
def recordings():
    """What was said on this computer: from the database that is in use, or, where the service has been closed here, from the newest dump in the folder that `closed` in the configuration names. (recordings, where from); None: there never were any here."""
    import psycopg
    from psycopg.rows import tuple_row
    from config import CONFIG
    at = Path.home() / ".local/state/musagetes/pg"; closed = json.loads(CONFIG.read_text()).get("closed") if CONFIG.exists() else None; no = None
    if at.exists():
        try:
            with psycopg.connect(f"host={at} dbname=musagetes", options="-c default_transaction_read_only=on", row_factory=tuple_row) as c: return c.execute("select heard, looks from musagetes.recording where jsonb_array_length(heard) > 0").fetchall(), "库"
        except psycopg.OperationalError: no = "这台电脑上有库，但连不上。服务已经停在这里的话，把最后那份备份所在的文件夹写进配置文件的 closed。"          # it may as well be broken: that is not the same as none
    if closed:
        if not (all_ := sorted(x for x in Path(closed).expanduser().glob("*/musagetes.dump") if re.fullmatch(r"\d{8}T\d{6}Z", x.parent.name))): raise RuntimeError(f"closed 写的 {closed} 里没有备份")
        return in_dump(all_[-1]), "最后那份备份"
    if no: raise RuntimeError(no)
def rules_(rev):
    """On the recordings of this computer, read only. A difference is no fault: whoever changed a rule has to have expected this many."""
    import rules
    try: found = recordings()
    except RuntimeError as e: return [f"断句规则没有比成：{e}"]
    if not found: print("对照：这台电脑上没有录音，断句规则这一步没有查。"); return []
    all_, where = found
    with tempfile.TemporaryDirectory() as t: old = load(tree(rev, t))
    n = [0] * 5; lost = 0; chinese = lambda t: bool(re.search("[\u3400-\u9fff]", t)); plain = lambda us: [{k: v for k, v in u.items() if k != "exact"} for u in us]                       # whether its seconds are certain is no other cut
    for heard, looks in all_:
        a, b = ([(r["quote"], r["target"]) for r in m.said_rows(heard, looks or {})] for m in (old, rules)); n[1] += len(b); other = set(a) ^ set(b); n[2] += len(other); n[4] += sum(chinese(q) for q, _ in other); lost += "".join("".join(q for q, _ in b).split()) != "".join("".join(q for q, _ in a).split())
        for u in heard: other = plain(old.sentences({k: u[k] for k in ("start", "end", "text")})) != plain(rules.sentences({k: u[k] for k in ("start", "end", "text")})); n[0] += other; n[3] += other and chinese(u["text"])
    print(f"对照：{where}里 {len(all_)} 段录音 {n[1]} 行。断句不同 {n[0]} 句，其中有汉字的 {n[3]} 句；归到别处或分法不同 {n[2]} 行，其中有汉字的 {n[4]} 行。"); return [f"{lost} 段录音里的话变了：旧规则和新规则给出的字不一样。"] if lost else []
# Everybody who listens hears a sentence, and it is with somebody only once one of them has taken it. As a chain asked it before, and as it does since
TAKEN = (('self.see("构建", ".queue .mine"); i = self.sql("select id from musagetes.sentence")[0][0]; self.assertIn(i, text)',
          'i = json.JSONDecoder().raw_decode(text.partition("\\n")[2])[0]["id"]; self.assertIn("yours", g.words("take", id=i)); p.reload(); self.see("构建", ".queue .mine .under")'),
         ('wait = lambda a, about: a.tool("wait_for_answer", id="anything", about=about)["taskId"]; build = wait(g, "构建"); site = wait(h, "网站")',
          'wait = lambda a, about, **kw: a.tool("wait_for_answer", id="anything", about=about, **kw)["taskId"]; build = wait(g, "构建"); site = wait(h, "网站")'),
         ('m = self.until(lambda: heard(h, site)); self.assertEqual((m["text"], [o["about"] for o in m["others"]]), ("构建为什么这么慢", ["构建"])); self.see("网站", ".queue .mine")',
          'm, n = self.until(lambda: heard(h, site)), self.until(lambda: heard(g, build)); self.assertEqual([x["text"] for x in (m, n)], ["构建为什么这么慢"] * 2); build = wait(g, "构建", after=n["id"]); self.assertIn("yours", h.words("take", id=m["id"])); p.reload(); self.see("网站", ".queue .mine .under")'),
         ('to=m["others"][0]["to"], why="构建归它")); n = self.until(lambda: heard(g, build)); self.assertEqual((n["id"], n["given_on"]), (m["id"], {"times": 1, "because": "构建归它"}))',
          'to=build.partition(".")[2], why="构建归它")); n = self.until(lambda: heard(g, build)); self.assertEqual(n["given_on"], {"times": 1, "because": "构建归它"})'),
         ('self.until(lambda: g.say("tasks/get", taskId=t)["status"] == "completed"); self.see("构建", ".queue .mine")',
          'r = self.until(lambda: (x := g.say("tasks/get", taskId=t))["status"] == "completed" and x); self.assertIn("yours", g.words("take", id=json.JSONDecoder().raw_decode(r["result"]["content"][0]["text"].partition("\\n")[2])[0]["id"])); p.reload(); self.see("构建", ".queue .mine")'))
MEANT = (*TAKEN, ('self.only(1, a["quote"]); self.only(5, b["quote"]); self.assertNotIn("quote", c)', 'self.assertNotIn("quote", a); self.only(5, b["quote"]); self.assertNotIn("quote", c)'),
         ('self.see(f"让 {name} 往你的 Musagetes 里放东西？", "main"); self.press("同意")', 'self.see(f"允许 {name} 连接？", "main"); self.press("允许")'),
         ('self.tap("take:skill"); self.assertIn(self.site.at + "/skill.md", self.copied()[0]); self.tap("take:mcp")', 'self.tap("take:mcp")'),
         ('p.goto(self.api_at + "/connections"); self.press("添加手机或浏览器"); code = p.locator(".code").inner_text(); two = other()', 'two = other()'),
         ('self.see("连上你的第一个 agent"); self.tap("take:mcp"); g = self.connect(self.copied()[0]); now = g.words("guide", card=mcp.CARD)',
          'self.see("连上你的第一个 agent"); self.tap("take:mcp"); g = self.connect(self.copied()[0]); g.tool("ask_person", title="上线", questions=[{"text": "哪天上线？", "options": [{"label": "今天"}]}]); now = g.words("guide", card=mcp.CARD)'),
         ('self.assertIn(self.site.at + "/", now); self.assertNotIn("{{", now)', 'self.assertNotIn("{{", now)'),                          # 2026-12-26: the guide sends no agent to a page any more, the tools give what stood there
         ('self.assertIn(self.site.at + "/skill.md again", old)', 'self.assertIn("card on this computer is old", old)'),
         ('two.get_by_label("登录码").fill(code.lower()); self.press("进入", two)', 'self.press("用 Google 登录或注册", two); two.wait_for_url(self.google.at + "/go**"); self.press("anna", two)'),
         ('{t["name"] for t in mcp.TOOLS}); self.until(lambda: re.search(r"agent (\\w{6}): signed in\\n(?s:.*)agent \\1: tools/list 200\\n", (self.home / "log").read_text()))',
          '{t["name"] for t in mcp.TOOLS} - {"wake_me"}); self.until(lambda: [n for log in [(self.home / "log").read_text()] for n in re.findall(r"agent (\\w{6}): signed in\\n", log) if f"agent {n}: tools/list 200\\n" in log])'),          # 2027-01-01: who knows tasks is not told of `wake_me`, and either of the two lines may come first
         ('g = self.connect(re.search(r"(http\\S+/mcp)\\b", r.stderr)[1]); ', 'g = self.connect(self.api_at + "/mcp"); '))             # what an earlier version asked of a letter, or of a page of the service, and what neither has any more, on purpose. 2026-12-25: a corrected row goes without the words it was made from. 2026-12-26: the consent page has other words, a second phone signs in with Google, and the first agent takes the address alone. 2026-12-27: whoever hears that the service has moved is given no address to connect to
def pages(rev):
    """The chains as that version had them, with its page and tools, on the program as it is now. Only what stands in MEANT is not asked of it."""
    with tempfile.TemporaryDirectory() as t:
        d = tree(rev, t)
        if not (d / "test/test_chains.py").exists(): print(f"对照：{rev} 还没有业务链测试，旧页面配新服务这次比不了。"); return []
        made = (d / "server/front.py").read_text()
        old = {f.name: f.read_bytes() for f in ours(d)}
        for x in ("server", "clients", "hosted", "database", "plugin", "skills"): (REPO / x).is_dir() and put(x, d)          # not every copy has hosted/
        for f in ours(d): f.unlink()
        for name, b in old.items(): (d / "hosted" / name).write_bytes(b)          # those chains are that version's too
        pages_by(d, made, "app", "write", "version")
        for x in ("musagetes", "test/throwaway.py", "web/words.js", "site/guide.md", "site/ranges.js"): shutil.copy2(REPO / x, d / x)          # the service says its own words by words.js, gives out the guide, and front.py packs ranges.js, as they are now
        f = d / "web/app.html"; f.write_text(re.sub("__(KEY|OPEN)__", lambda m: FILLED[m[1]], f.read_text()))
        f = d / "test/test_chains.py"; was = f.read_text()
        for a, b in MEANT: was = was.replace(a, b)
        f.write_text(was)
        n, bad = walk(d)
    print(f"对照：{rev} 的页面配现在的服务，{n - len(bad)} 条链走通，{len(bad)} 条没有。"); return [f"旧页面配新服务走不通：{x}" for x in bad]
def chains(d):
    """Class and name of each, and the file it stands in. hosted/ may have some as well."""
    found = {}
    for f in (d / "test/test_chains.py", d / "hosted/test_pays.py"):
        c = ""; found |= {f"{c}.{n}": f.stem for k, n in re.findall(r"^class (\w+)|^    def (test_\w+)", f.read_text() if f.is_file() else "", re.M) if (c := k or c) and n}
    return found
def walk(d, some=None):
    """Goes the chains of that folder. How many there were, and the names of those that did not get through."""
    # Older snapshots still start the Dock app and use Playwright's mock keychain.
    # Adapt only the browser launch in the throwaway copy, never assertions or service behaviour.
    shutil.copy2(REPO / "server/chrome_launch.py", d / "server/chrome_launch.py")
    tests = d / "test/test_chains.py"
    old = '{"args": ["--disable-features=IsolateSandboxedIframes", "--autoplay-policy=no-user-gesture-required"]}'
    code = tests.read_text()
    if old in code:
        code = code.replace(old, '__import__("chrome_launch").chromium_options()')
        tests.write_text(code.replace("sync_playwright().start()", '__import__("chrome_launch").test_driver(sync_playwright)'))
    # A snapshot's Installed fixture rebuilds its environment from scratch.
    flow = d / "test/test_flow.py"
    code = flow.read_text()
    if sys.platform == "darwin" and '"MUSAGETES_TEST_HEADLESS"' not in code:
        home = '"HOME": str(c.home),'
        if code.count(home) != 1: raise RuntimeError("Cannot isolate the snapshot's test browser")
        flow.write_text(code.replace(home, home + ' "MUSAGETES_TEST_HEADLESS": "1",'))
    client = d / "server/client.py"
    code = client.read_text()
    if sys.platform == "darwin" and 'env={**os.environ, "MAC_CHROMIUM_TMPDIR": t}' in code:
        code = code.replace('env={**os.environ, "MAC_CHROMIUM_TMPDIR": t}', 'env=__import__("chrome_launch").environment(t)')
        client.write_text(code.replace("next((c for c in CHROMES if shutil.which(c)), None)", '__import__("chrome_launch").headless_shell(required=True)'))
    (d / ".venv").symlink_to((REPO / ".venv").resolve()); all_ = [f"{f}.{n}" for n, f in chains(d).items() if some is None or n in some]
    one = lambda n: (n, subprocess.run([d / ".venv/bin/python", "-W", "ignore", "-m", "unittest", n], cwd=d / "test", env={**os.environ, "MUSAGETES_BROWSER": "chromium", "PYTHONPATH": f"{d / 'test'}:{d / 'server'}:{d / 'hosted'}"}, capture_output=True, text=True))
    with ThreadPoolExecutor(6) as p: bad = [(n, r.stderr) for n, r in p.map(one, all_) if r.returncode]
    for n, e in bad: print(e[-3000:], file=sys.stderr)
    return len(all_), [n for n, _ in bad]
# Pairs as in MEANT: what a chain asks since then that only the service of now can do. Written here only after a look at what the page shows instead.
UNDER = (('p[3] == "board"', tuple((b, a) for a, b in TAKEN) + (('"/api/talk/" not in r.url and self.wrong', '"/api/talk/" not in r.url and not re.search(r"404 .*/api/said/\\w+/board", f"{r.status} {r.url}") and self.wrong'),)),          # asked for lines, an older service says 404: the sentence stands there without any
         ('log(f"agent {n}: ', ((r''' self.until(lambda: [n for log in [(self.home / "log").read_text()] for n in re.findall(r"agent (\w{6}): signed in\n", log) if f"agent {n}: tools/list 200\n" in log]);''', ""),
          (''' beside = lambda: [x["text"] for x in g.tool("guide")["content"][1:]]; self.assertEqual(beside(), []); self.sql("update musagetes.message set at = at - interval '11 min', told_at = told_at - interval '11 min' where todo_id = '%s'" % t); self.assertIn(t, beside()[0]);''', ""), (' self.until(lambda: not beside())', ""))),          # an older service does not write how far an agent has come, nor say beside a tool that an answer lies there which nobody has fetched
         ('what == "throw"', (('p.wait_for_timeout(750); self.tap("drop"); p.wait_for_selector("[data-act=approve]:visible"); self.later();', 'self.tap("drop"); p.wait_for_timeout(1500); self.tap("drop"); p.wait_for_timeout(1500); self.assertEqual(self.sql("select count(*) from musagetes.act where kind = \'drop\'")[0][0], 0); return; self.later();'),)),
         ("tools({} if tasks else c)", (('for t in mcp.TOOLS} - {"wake_me"});', "for t in mcp.TOOLS});"),)),          # 2027-01-01: it tells everybody of `wake_me`
         ("def meant(", (("self.assertEqual(r.value.status, 412)", "self.assertEqual(r.value.status, 404)"),)),
         ("anew|unseen)", (("        # one that had drawn everything\n", """        two = x.new_page(); two.goto(self.url); self.until(lambda: p.wait_for_timeout(50) or p.evaluate(self.NOTES).count("home") == 2); self.dies(two, "home"); p.wait_for_timeout(3200); p.reload(); home(p); p.wait_for_timeout(500)
        self.assertEqual((p.evaluate(self.NOTES), self.told()), (["home", "home"], [])); self.refused(); return
"""), ("    def says(self):\n", """    def refused(self): self.assertTrue(self.wrong and all(re.fullmatch(r"400 \\S+/died", w) for w in self.wrong), self.wrong); self.wrong.clear()
    def says(self):
"""), ("        # the one that is opened next tells, in fixed words\n", """        p.reload(); self.until(lambda: p.wait_for_timeout(50) or self.wrong); p.wait_for_timeout(500); self.assertEqual((p.evaluate(self.NOTES), len(self.told())), (["asked", "home", "read"], before)); self.refused(); return
"""), ("""        p.wait_for_timeout(200); p.reload(); self.until(lambda: p.wait_for_timeout(50) or [b for *_, b in self.told()[before:] if "woken, anew" in b])
""", "        self.wrong.clear()\n"), ("        [(at, ago, by)] = self.until(lambda: two.wait_for_timeout(50) or self.told()[before:], 15);", """        self.until(lambda: two.wait_for_timeout(50) or "POST /died 400" in (self.home / "log").read_text(), 15); two.wait_for_timeout(500); self.assertIn("asked", two.evaluate(self.NOTES)); self.assertEqual(len(self.told()), before); return
        [(at, ago, by)] = self.until(lambda: two.wait_for_timeout(50) or self.told()[before:], 15);"""))))          # (a word of web.py or mcp.py, what is asked of a service that does not have it yet). 2026-12-27: whom a page is for was a 404 to somebody else and is a 412, and the page goes by whose answer it is; a note with more words is refused, and is kept for the service that comes; it does not name what can be thrown away, and the button waits for the service that does
def later(d):
    """What a service that is older does otherwise, seen and meant so (UNDER). What only the older site has: its link to the app is called Sign in, and the way for Linux has more steps. Where both versions are the same nothing changes."""
    site = (d / "site/index.html").read_text(); own = d / "site/self-host.html"; way = re.search(r'id="linux".*?</ol>', own.read_text(), re.S) if own.exists() else None; n = len(re.findall("<li><h3>", way[0])) if way else 6
    web = (d / "server/web.py").read_text() + (d / "server/mcp.py").read_text()
    return tuple(x for word, all_ in UNDER if word not in web for x in all_) + ((('"linux", 6', f'"linux", {n}'),) if n != 6 else ()) + ((('self.press("Open")', 'self.press("Sign in")'),) if 'href="{{APP}}/">Sign in</a>' in site and 'href="{{APP}}/">Open</a>' not in site else ()) + ((("        self.with_a_key(b, g)\n", ""),) if '"key"' not in (d / "server/client.py").read_text() else ())          # the command came on 2026-12-27
def service(rev):
    """The chains that both versions have, as they are now, with the page of now, on the program as it was."""
    with tempfile.TemporaryDirectory() as t:
        d = tree(rev, t)
        if not (d / "test/test_chains.py").exists(): print(f"对照：{rev} 还没有业务链测试，新页面配旧服务这次比不了。"); return []
        import front; had = chains(d); lost = [x for x in had if x not in chains(REPO)]
        # the page knows its own number and the service says its own, as it is while one of the two is ahead
        old = subprocess.run([sys.executable, "-B", "-c", "import front; print(front.version())"], cwd=d / "server", capture_output=True, text=True).stdout.strip(); f = d / "server/web.py"; was = f.read_text()
        if not old or was.count("front.version()") != 1: return [f"{rev} 的服务报自己版本号的那一处找不到了：先改 compare.py。"]
        f.write_text(was.replace("front.version()", repr(old)))
        put("test", d); (d / "hosted").mkdir(exist_ok=True); [shutil.copy2(f, d / "hosted") for f in ours(REPO)]; pages_by(d, (REPO / "server/front.py").read_text(), "app", "write")
        for x in (*(f"web/{x}" for x in {"app.html", *front.KINDS, *front.IN}), "tools/compare.py"): shutil.copy2(REPO / x, d / x)
        put("posthog", d)                                                       # what hides the words of a recording goes out in one piece with the page, and no browser keeps either (front.ALWAYS)
        f = d / "test/test_chains.py"; now = f.read_text()
        for a, b in later(d): now = now.replace(a, b)
        f.write_text(now); n, bad = walk(d, had)
    print(f"对照：现在的页面配 {rev} 的服务，{n - len(bad)} 条链走通，{len(bad)} 条没有。" + (f"改名或去掉了、这次没走的：{'、'.join(lost)}。" if lost else "")); return [f"新页面配旧服务走不通：{x}" for x in bad] if n else ["没有一条链是两版都有的：什么都没比。"]
KNOWN = {"type", "required", "enum", "maxItems", "maxLength", "minItems", "minLength", "properties", "items", "description", "title", "default"}          # what is weighed below, and what refuses nothing
SEEN = ()                                                                       # `tool.place keyword`: changed, looked at, and it refuses nothing that was right
def narrower(was, now, at):
    """What a call that was right would be refused for now."""
    out = [f"{at} 没有了"] if now is None else []
    if out or not isinstance(was, dict): return out
    if was.get("type") != now.get("type"): out.append(f"{at} 从 {was.get('type')} 变成 {now.get('type')}")
    out += [f"{at}.{x} 变成必填" for x in now.get("required", []) if x not in was.get("required", [])]
    if now.get("enum") and (gone := set(was.get("enum") or ["随便写"]) - set(now["enum"])): out.append(f"{at} 不再收 {'、'.join(map(str, sorted(gone)))}")
    out += [f"{at} 的 {k} 变紧了" for k, worse in (("maxItems", lambda a, b: a is None or b < a), ("maxLength", lambda a, b: a is None or b < a), ("minItems", lambda a, b: b > (a or 0)), ("minLength", lambda a, b: b > (a or 0))) if k in now and worse(was.get(k), now[k])]
    out += [f"{at} 的 {k} 变了，会不会拒绝以前对的调用要人看：看过没事就写进 SEEN" for k in now if k not in KNOWN and now[k] != was.get(k) and f"{at} {k}" not in SEEN]
    for k, v in was.get("properties", {}).items(): out += narrower(v, now.get("properties", {}).get(k), f"{at}.{k}")
    return out + (narrower(was["items"], now.get("items"), at + "[]") if "items" in was else [])
def tools(rev):
    """One that has to go stays for thirty days beside what takes its place."""
    import mcp
    with tempfile.TemporaryDirectory() as t:
        r = subprocess.run([sys.executable, "-B", "-c", "import json, mcp; print(json.dumps([mcp.TOOLS, [mcp.NEW, *mcp.OLD]]))"], cwd=tree(rev, t) / "server", capture_output=True, text=True)
    if r.returncode: return [f"{rev} 的工具读不出来：{r.stderr.strip()[-300:]}"]
    now = {x["name"]: x["inputSchema"] for x in mcp.TOOLS}; was, spoken = json.loads(r.stdout); gone = [f"协议 {v} 不再认了" for v in spoken if v not in (mcp.NEW, *mcp.OLD)]
    no = [y for x in was for y in narrower(x["inputSchema"], now.get(x["name"]), x["name"])]
    print(f"对照：{rev} 的 {len(was)} 个工具，照旧能用的 {len(was) - len({y.split('.')[0].split(' ')[0].split('[')[0] for y in no})} 个。"); return [f"旧的会话会调不通：{y}" for y in gone + no]
WHAT = {"shapes": shapes, "rules": rules_, "pages": pages, "service": service, "tools": tools}
def main(a):
    if len(a) == 2 and a[0] in WHAT and a[0] != "shapes" and none_before(a[1]): print(f"对照：没有比这一版更早的 {a[1]}，{ {'rules': '断句规则', 'pages': '旧页面配新服务', 'service': '新页面配旧服务', 'tools': '工具只增不减'}[a[0]] }这一步没有查。"); return
    if len(a) == 2 and a[0] in WHAT: no = WHAT[a[0]](a[1])
    else: sys.exit(__doc__)
    for x in no: print("对照：" + x, file=sys.stderr)
    if no: sys.exit(1)
if __name__ == "__main__": main(sys.argv[1:])
