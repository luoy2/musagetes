#!/usr/bin/env python3
"""What the product can do, and whether every way into it is entered in capabilities.toml.

  python3 server/capabilities.py             the files as they lie here; --release: also nothing may be half done
  python3 server/capabilities.py commit      what is about to be committed (hooks/pre-commit)
  python3 server/capabilities.py message F   the message of a commit (hooks/commit-msg)
  python3 server/capabilities.py history A   every commit since A, as the hooks would have judged it
  python3 server/capabilities.py ran FILE    after the tests of the chains: did they go through every way in

A way in is what a person, an agent or the clock can start: `command ask`, `POST /api/undo/*`, `button undo`, `on app input`, `timer leave`,
`frame marks` (the app tells the report), `report look` (the report tells the app), `tool ask_person` (of the MCP server) and `site skill` (a button of the home page or of the one that shows how to run it oneself)."""
import ast, os, re, subprocess, sys, tomllib
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent; TABLE, MORE = "server/capabilities.toml", "hosted/capabilities.toml"; KINDS = ("command", "tool", "GET", "POST", "button", "site", "on", "timer", "frame", "report")
def here(f): p = REPO / f; return p.read_text() if p.is_file() else ""
def git(*a, ok=True):
    r = subprocess.run(["git", *a], cwd=REPO, capture_output=True, text=True)
    if r.returncode and ok: sys.exit(f"git {' '.join(a)}: {r.stderr.strip()}")
    return r.stdout if not r.returncode else ""
def at(rev): return lambda f: git("show", f"{rev}:{f}", ok=False) or git("show", f"{rev}:" + (f.replace("database/", "backend/") if f.startswith("database/") else Path(f).name), ok=False)          # where it lay until 2026-12-27

# ---------- the table ----------
def table(read=here):
    """The chains, the engineering and the abilities. What only a host has stands in a table of its own, and is added where it is there."""
    t, more = tomllib.loads(read(TABLE)), tomllib.loads(read(MORE)); return {**t.pop("chains", {}), **more.pop("chains", {})}, t.pop("engineering", {}), {**t, **more}
def ways(read=here):
    """Every way in, and whether it is still only planned."""
    _, eng, caps = table(read); return {e: False for c in (*eng.values(), *caps.values()) for e in (*c.get("entries", ()), *c.get("elsewhere", ()))} | {e: True for c in (*eng.values(), *caps.values()) for e in c.get("planned", ())}
ROUTES = None
HANDS = "click|dblclick|input|change|keydown|keyup|submit|contextmenu|paste|drop|wheel|(?:pointer|mouse)(?:down|up)|touch(?:start|end)"        # what hands do
def route(method, path):
    """The entry that a request belongs to. What is not entered does not exist: the service answers 404."""
    global ROUTES
    if ROUTES is None: ROUTES = [(e, e.split()[0], e.split()[1].strip("/").split("/")) for e in ways() if e.split()[0] in ("GET", "POST")]
    p = path.strip("/").split("/"); hit = [(sum(x == "*" for x in q), e) for e, m, q in ROUTES if m == method and len(q) == len(p) and all(x == y or x == "*" and y for x, y in zip(q, p))]
    return min(hit)[1] if hit else None
def went(entry):
    """While the chains are tested, what was really gone through is written down."""
    if f := os.environ.get("MUSAGETES_WENT"):
        with open(f, "a") as o: o.write(entry + "\n")

# ---------- what the program has ----------
def found(read=here):
    """The ways in that can be read off the program. Of the requests only the words that their paths are made of."""
    page, back, web, out = read("web/app.html"), read("web/backend.js"), read("server/web.py"), set(re.findall(r'went\("(timer \w+)"\)', read("hosted/host.py")))
    for n in ast.walk(t := ast.parse(read("server/client.py"))):
        if isinstance(n, ast.For) and isinstance(n.iter, ast.Tuple) and any(isinstance(x, ast.Attribute) and x.attr == "add_parser" for x in ast.walk(n)): out |= {f"command {x.value}" for x in n.iter.elts}
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "add_parser" and isinstance(n.args[0], ast.Constant): out.add(f"command {n.args[0].value}")
    taps = page[page.index("app.onclick="):]; out |= {f"button {x}" for x in re.findall(r"\bcase '([\w-]+)'", taps) + re.findall(r"\bact==='([\w-]+)'", taps)}
    out |= {f"on {a or b} {e}" for a, b, e in re.findall(rf"(?:^[ \t]*|=)(?:\$\('([^']+)'\)|([\w$]+))\.on({HANDS})=(?!=)", page, re.M) + re.findall(rf"(?:\$\('([^']+)'\)|\b([\w$]+))\.addEventListener\('({HANDS})'", page)} - {"on app click"}      # that one is told apart by its buttons
    out |= {f"timer {x}" for x in re.findall(r"^ .*?safely\((\w+)\)(?:; safely\((\w+)\))?", read("server/clock.py"), re.M) for x in x if x not in ("", "second")} | {f"timer {x}" for x in re.findall(r"select (?:distinct on \(\w+\) )?'(\w+)', person_id, id from", read("database/schema.sql"))}
    out |= {f"frame {x}" for x in re.findall(r"\btalk: ?'(\w+)'", page + back)} | {f"report {x}" for x in re.findall(r"\btype: ?'(\w+)'", read("web/probe.js") + read("web/clip.js"))}
    out |= {f"tool {x}" for x in re.findall(r'^ +\{"name": "(\w+)", "title"', read("server/mcp.py"), re.M)} | {f"site {x}" for x in re.findall(r'<button[^>]* data-copy="([\w-]+)"', read("site/index.html") + read("site/self-host.html"))}
    asked = next((n for n in ast.walk(ast.parse(web)) if isinstance(n, ast.ClassDef) and n.name == "H"), None); words = set()
    for f in asked.body if asked else ():
        if isinstance(f, ast.FunctionDef):
            for n in ast.walk(f):
                if isinstance(n, ast.Compare) and re.match(r"(p|what)\b", ast.unparse(n.left)): words |= {c.value for x in n.comparators for c in ast.walk(x) if isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value}
    return out, words

# ---------- the rules ----------
def faults(read=here, release=False):
    chains, eng, caps = table(read); known = ways(read); (code, words), web = found(read), read("server/web.py") + read("server/front.py") + read("server/accounts.py") + read("hosted/host.py") + read("hosted/pay.py"); no = []
    for i, c in (*eng.items(), *caps.items()):
        if not c.get("name"): no.append(f"[{i}] 没有 name。")
        for e in (*c.get("entries", ()), *c.get("planned", ())):
            if e.split()[0] not in KINDS or len(e.split()) < 2: no.append(f"[{i}] 「{e}」不是一种入口。写法见 python3 server/capabilities.py --help。")
    for i, c in caps.items():
        if c.get("state") not in ("live", "planned"): no.append(f"[{i}] state 只能是 live 或 planned。")
        if c.get("state") == "live" and not any(i in s for s in chains.values()): no.append(f"[{i}] 已上线，却没有一条业务链用到它。把它写进 [chains] 里的一条，并在 test_chains.py 里真的走一遍。")
    for n, s in chains.items(): no += [f"业务链「{n}」里的 {i} 不在表里。" for i in s if i not in caps]
    no += [f"代码里有「{e}」，表里没有。先单独提交一次 {TABLE}：写进它所属能力的 planned；新能力就新加一行，state = \"planned\"。" for e in sorted(code - set(known))]
    paths = {x for e in known if e.split()[0] in ("GET", "POST") for x in e.split()[1].split("/")}
    no += [f"web.py 认得路径里的「{w}」，表里没有哪个接口用到它。先单独提交一次 {TABLE}。不登记的接口，服务一律回 404。" for w in sorted(words - paths)]
    for i, c in (*eng.items(), *caps.items()):
        for e in c.get("entries", ()) if c.get("state") != "planned" else ():
            if e.split()[0] in ("GET", "POST"): gone = [x for x in e.split()[1].split("/") if x and x != "*" and x not in words and f'"{x}"' not in web and f'"{e.split()[1][1:]}"' not in web]
            else: gone = e not in code
            if gone: no.append(f"[{i}] 写着「{e}」，代码里已经没有了。从表里删掉；还没做的写进 planned。")
        if release and c.get("planned") and (p := [e for e in c["planned"] if e in code]): no.append(f"[{i}] {'、'.join(p)} 已经做了，表里还是计划中。移到 entries。")
        if release and c.get("state") == "planned" and (p := [e for e in c.get("entries", ()) if e in code]): no.append(f"[{i}] 还是计划中，代码里却已经有 {'、'.join(p)}。做完就把 state 改成 live。")
    return no
def product(f): return bool(re.search(r"\.(py|js|html|sql|webmanifest)$|^musagetes$|^plugin/", f)) and not re.search(r"(^|/)(test_\w+\.py|check_scenes\.js|capabilities\.py)$|^(backend|database)/proof/|^docs/", f)
def order(olds, new, files):
    """A new ability is entered first, in a commit of its own. In a merge new is what neither side had."""
    if not all(old(TABLE) for old in olds): return []
    a, b = {e for old in olds for e in ways(old)}, ways(new); ca, cb = {i for old in olds for i in table(old)[2]}, table(new)[2]; more = sorted(set(b) - a); ids = [i for i in cb if i not in ca]; no = []
    if (more or ids) and (p := [f for f in files if product(f)]): no.append(f"登记和代码写在了同一个提交里（登记：{'、'.join(ids + more)}；代码：{'、'.join(p)}）。先只提交 {TABLE}，再提交代码。")
    no += [f"[{i}] 是新能力，要先以 state = \"planned\" 登记。" for i in ids if cb[i].get("state") != "planned"]
    return no + [f"「{e}」是新入口，要先写进 planned。" for e in more if not b[e] and not any(e in cb[i].get("entries", ()) for i in ids)]
def said(text, files, caps):
    """A name that is written has to be right, also where no file of the product is seen: for `git commit --amend` with new words alone nothing is staged."""
    ids = [x.strip() for m in re.findall(r"^Capability: *(.+)$", text, re.M) for x in m.split(",")]
    if not ids: return [] if not any(product(f) for f in files) else ["改了产品代码，提交说明里要有一行「Capability: 能力的 id」，几项用逗号隔开；没有改变任何能力就写「Capability: none」。上线后的测试靠它决定重点走哪里。"]
    return [f"「Capability: {i}」不在 {TABLE} 里。" for i in ids if i not in caps and i != "none"]
def changed(c):
    """The files a commit changed itself. Of a merge only what a person did in it: what is not as git puts the two sides together."""
    return git("show", "--remerge-diff", "--format=", "--name-only", c).split()
def staged():
    """What is about to be committed: what was there before, and the files."""
    if not merging(): return [at("HEAD")], git("diff", "--cached", "--name-only").split()
    return [at("HEAD"), at("MERGE_HEAD")], changed(git("commit-tree", git("write-tree").strip(), "-p", "HEAD", "-p", "MERGE_HEAD", "-m", "x").strip())
def history(a):
    no = []; new = git("rev-list", "--reverse", f"{a}..HEAD", ok=bool(git("rev-parse", "-q", "--verify", "HEAD^", ok=False))).split()
    if not new: print(f"能力表：{a} 之后没有新的提交，历史这一步没有可查的。")
    for c in new:
        if not at(c + "^")(TABLE): continue                                      # from before there was a table
        files = changed(c); olds = [at(p) for p in git("log", "-1", "--format=%P", c).split()]; no += [f"{c[:7]} {x}" for x in order(olds, at(c), files) + said(git("log", "-1", "--format=%B", c), files, table(at(c))[2])]
    return no
def ran(file):
    """The chains went through every way in of every ability that is live, and of the engineering."""
    went = set(Path(file).read_text().splitlines()); _, eng, caps = table()
    return [f"[{i}] 没有一条测试真的走过「{e}」。" for i, c in (*eng.items(), *caps.items()) if c.get("state") != "planned" for e in c.get("entries", ()) if e not in went and not (c.get("by_hand") and e in c["by_hand"])]

def main(a):
    if a[:1] == ["commit"]: olds, files = staged(); no = faults(at("")) + order(olds, at(""), files)
    elif a[:1] == ["message"]: no = said(Path(a[1]).read_text(), staged()[1], table(at(""))[2])
    elif a[:1] == ["history"]: no = history(a[1])
    elif a[:1] == ["ran"]: no = ran(a[1])
    elif not a or a == ["--release"]: no = faults(release=bool(a))
    else: sys.exit(__doc__)
    for x in no: print("能力表：" + x, file=sys.stderr)
    if no: sys.exit(1)
    if not a or a == ["--release"]: _, eng, caps = table(); print(f"能力表：{sum(c['state'] == 'live' for c in caps.values())} 项已上线，{sum(c['state'] == 'planned' for c in caps.values())} 项计划中，{len(eng)} 项工程，{len(ways())} 个入口。")
def merging(): return bool(git("rev-parse", "-q", "--verify", "MERGE_HEAD", ok=False))
if __name__ == "__main__": main(sys.argv[1:])
