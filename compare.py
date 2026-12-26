"""Two things that have to agree are compared.
  compare.py shapes FILE    what the stand-in of the page tests gives, and what the real service gave on the way through the chains
  compare.py rules REV      the sentences and places of an earlier version and of this one, on what was really said here. Counts only
  compare.py pages REV      the page of an earlier version with this service: it stays open while the service is replaced"""
import importlib.util, io, os, re, shutil, subprocess, sys, tarfile, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE = Path(__file__).resolve().parent
# Notes every value the page is given, by its place and its kind: `gives load.docs[].title string`.
GIVEN = """const given = (to, b = backend) => {
  const walk = (x, at) => { if (x === null || x === undefined) return; if (Array.isArray(x)) return x.forEach(y => walk(y, at + '[]')); if (typeof x !== 'object') return to(at + ' ' + typeof x); for (const [k, v] of Object.entries(x)) walk(v, at + '.' + k) }
  for (const f of ['load', 'past', 'questions', 'draft']) { const was = b[f]; if (was) b[f] = async (...a) => { const r = await was.apply(b, a); walk(r, f === 'past' ? 'load.done' : f); return r } }
  const was = b.record; if (was) b.record = (id, level, rows, deaf) => was.call(b, id, level, r => { walk(r, 'record'); return rows(r) }, deaf)
}"""
# What a service before 2026-12-25 wrote into its page. A page that is open has it already, and the service of now would not know these names.
FILLED = {"OPEN": r"(location.pathname.match(/^\/t\/([\w-]+)$/)?.[1]??null)", "KEY": "(()=>{const r=new XMLHttpRequest;r.open('GET','/api/key',false);r.send();return JSON.parse(r.response).key})()"}
def shapes(file):
    real, played = ({l.split(" ", 1)[1] for l in Path(file).read_text().splitlines() if l.startswith(w + " ")} for w in ("gives", "played"))
    if not real or not played: return ["没有记录：两边的测试都要跑过。"]
    return [f"页面测试的替身给了「{x}」，真的服务从来没有给过。" for x in sorted(played - real)]
def tree(rev, to):
    """An earlier version of the program in a folder of its own."""
    tarfile.open(fileobj=io.BytesIO(subprocess.run(["git", "archive", rev], cwd=HERE, check=True, capture_output=True).stdout)).extractall(to, filter="data"); return Path(to)
def none_before(rev):
    """A fresh copy of the repository has nothing that ran before. That is said, and never counted as looked at."""
    sha = lambda r: subprocess.run(["git", "rev-parse", "-q", "--verify", r + "^{commit}"], cwd=HERE, capture_output=True, text=True).stdout.strip(); had, now = sha(rev), sha("HEAD")
    return not now or had == now or not had and not sha("HEAD^")
def load(folder):
    s = importlib.util.spec_from_file_location("rules_before", Path(folder) / "rules.py"); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
def rules_(rev):
    """On the recordings of this computer, read only. A difference is no fault: whoever changed a rule has to have expected this many."""
    import psycopg, rules
    if not (Path.home() / ".local/state/musagetes/pg").exists(): print("对照：这台电脑上没有录音，断句规则这一步没有查。"); return []
    from psycopg.rows import tuple_row
    with tempfile.TemporaryDirectory() as t, psycopg.connect(f"host={Path.home()}/.local/state/musagetes/pg dbname=musagetes", options="-c default_transaction_read_only=on", row_factory=tuple_row) as c:
        old = load(tree(rev, t)); all_ = c.execute("select heard, looks from musagetes.recording where jsonb_array_length(heard) > 0").fetchall()
    n = [0] * 5; lost = 0; chinese = lambda t: bool(re.search("[\u3400-\u9fff]", t)); plain = lambda us: [{k: v for k, v in u.items() if k != "exact"} for u in us]                       # whether its seconds are certain is no other cut
    for heard, looks in all_:
        a, b = ([(r["quote"], r["target"]) for r in m.said_rows(heard, looks or {})] for m in (old, rules)); n[1] += len(b); other = set(a) ^ set(b); n[2] += len(other); n[4] += sum(chinese(q) for q, _ in other); lost += "".join("".join(q for q, _ in b).split()) != "".join("".join(q for q, _ in a).split())
        for u in heard: other = plain(old.sentences({k: u[k] for k in ("start", "end", "text")})) != plain(rules.sentences({k: u[k] for k in ("start", "end", "text")})); n[0] += other; n[3] += other and chinese(u["text"])
    print(f"对照：{len(all_)} 段录音 {n[1]} 行。断句不同 {n[0]} 句，其中有汉字的 {n[3]} 句；归到别处或分法不同 {n[2]} 行，其中有汉字的 {n[4]} 行。"); return [f"{lost} 段录音里的话变了：旧规则和新规则给出的字不一样。"] if lost else []
MEANT = (('self.only(1, a["quote"]); self.only(5, b["quote"]); self.assertNotIn("quote", c)', 'self.assertNotIn("quote", a); self.only(5, b["quote"]); self.assertNotIn("quote", c)'),
         ('self.see(f"让 {name} 往你的 Musagetes 里放东西？", "main"); self.press("同意")', 'self.see(f"允许 {name} 连接？", "main"); self.press("允许")'),
         ('self.tap("take:skill"); self.assertIn(self.site.at + "/skill.md", self.copied()[0]); self.tap("take:mcp")', 'self.tap("take:mcp")'),
         ('p.goto(self.api_at + "/connections"); self.press("添加手机或浏览器"); code = p.locator(".code").inner_text(); two = other()', 'two = other()'),
         ('two.get_by_label("登录码").fill(code.lower()); self.press("进入", two)', 'self.press("用 Google 登录或注册", two); two.wait_for_url(self.google.at + "/go**"); self.press("anna", two)'))             # what an earlier version asked of a letter, or of a page of the service, and what neither has any more, on purpose. 2026-12-25: a corrected row goes without the words it was made from. 2026-12-26: the consent page has other words, a second phone signs in with Google, and the first agent takes the address alone
def pages(rev):
    """The chains as that version had them, with its page and tools, on the program as it is now. Only what stands in MEANT is not asked of it."""
    with tempfile.TemporaryDirectory() as t:
        d = tree(rev, t)
        if not (d / "test_chains.py").exists(): print(f"对照：{rev} 还没有业务链测试，旧页面配新服务这次比不了。"); return []
        for x in ("backend", "plugin"): shutil.rmtree(d / x); shutil.copytree(HERE / x, d / x, ignore=shutil.ignore_patterns("node_modules"))
        for x in [*HERE.glob("*.py"), HERE / "musagetes", HERE / "capabilities.toml", HERE / "words.js"]:            # words.js: the service says its own words by it
            if not x.name.startswith(("test_", "compare")): shutil.copy2(x, d / x.name)
        f = d / "app.html"; f.write_text(re.sub("__(KEY|OPEN)__", lambda m: FILLED[m[1]], f.read_text()))
        f = d / "test_chains.py"; was = f.read_text()
        for a, b in MEANT: was = was.replace(a, b)
        f.write_text(was)
        (d / ".venv").symlink_to((HERE / ".venv").resolve()); names = re.findall(r"^class (\w+)|^    def (test_\w+)", (d / "test_chains.py").read_text(), re.M); c, all_ = "", []
        for k, n in names: c = k or c; all_ += [f"test_chains.{c}.{n}"] if n else []
        one = lambda n: (n, subprocess.run([d / ".venv/bin/python", "-W", "ignore", "-m", "unittest", n], cwd=d, env={**os.environ, "MUSAGETES_BROWSER": "chromium"}, capture_output=True, text=True))
        with ThreadPoolExecutor(6) as p: bad = [(n, r.stderr) for n, r in p.map(one, all_) if r.returncode]
    for n, e in bad: print(e[-3000:], file=sys.stderr)
    print(f"对照：{rev} 的页面配现在的服务，{len(all_) - len(bad)} 条链走通，{len(bad)} 条没有。"); return [f"旧页面配新服务走不通：{n}" for n, _ in bad]
def main(a):
    if len(a) == 2 and a[0] in ("rules", "pages") and none_before(a[1]): print(f"对照：没有比这一版更早的 {a[1]}，{'断句规则' if a[0] == 'rules' else '旧页面配新服务'}这一步没有查。"); return
    if len(a) == 2 and a[0] in ("shapes", "rules", "pages"): no = {"shapes": shapes, "rules": rules_, "pages": pages}[a[0]](a[1])
    else: sys.exit(__doc__)
    for x in no: print("对照：" + x, file=sys.stderr)
    if no: sys.exit(1)
if __name__ == "__main__": main(sys.argv[1:])
