#!/usr/bin/env python3
"""What the product can do, and whether every way into it is entered in capabilities.toml. Python 3.9+ and git 2.35+, nothing else.

  capabilities.py             the files as they lie here
  capabilities.py commit      what is about to be committed (hook pre-commit)
  capabilities.py message F   the message of a commit (hook commit-msg)
  capabilities.py history A   every commit since A, as the hooks would have judged it
  capabilities.py ran FILE    after the chains: did they go through every entry
"""
import fnmatch
import re
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import tomllib
except ImportError:                 # Python 3.9 and 3.10
    tomllib = None

TABLE = "capabilities.toml"
HERE = Path.cwd()


# ---- reading the table: (project, chains, engineering, abilities)


def small_toml(text):
    """The part of TOML that the table uses: [a], [a.b], quoted or bare keys, strings, true/false, lists of strings."""
    token = re.compile(r'\s*(?:(#[^\n]*)|("(?:[^"\\\n]|\\.)*"|\'[^\'\n]*\')|([\[\]=,.])|([\w-]+))')
    out, at = {}, 0

    def take():
        nonlocal at
        while True:
            m = token.match(text, at)
            if not m:
                if text[at:].strip():
                    raise ValueError(f"line {text.count(chr(10), 0, at) + 1}")
                return "", ""
            at = m.end()
            if m.group(2):
                raw = m.group(2)
                return "str", raw[1:-1] if raw[0] == "'" else re.sub(r'\\(["\\])', r"\1", raw[1:-1])
            if m.group(3):
                return m.group(3), m.group(3)
            if m.group(4):
                return "bare", m.group(4)

    def must(ok):
        if not ok:
            raise ValueError(f"line {text.count(chr(10), 0, at) + 1}")

    here = out
    while True:
        kind, word = take()
        if not kind:
            return out
        if kind == "[":
            here = out
            while True:
                kind, word = take()
                must(kind in ("str", "bare"))
                here = here.setdefault(word, {})
                kind, _ = take()
                must(kind in ("]", "."))
                if kind == "]":
                    break
            continue
        must(kind in ("str", "bare"))
        must(take()[0] == "=" and word not in here)
        kind, value = take()
        if kind == "[":
            value = []
            while True:
                kind, x = take()
                if kind == "]":
                    break
                must(kind == "str")
                value.append(x)
                kind, _ = take()
                must(kind in (",", "]"))
                if kind == "]":
                    break
        else:
            must(kind == "str" or value in ("true", "false"))
            value = value if kind == "str" else value == "true"
        here[word] = value


def git(*args, ok=True):
    done = subprocess.run(["git", *args], cwd=HERE, capture_output=True, text=True, encoding="utf-8")
    if done.returncode and ok:
        sys.exit(f"git {' '.join(args)}: {done.stderr.strip()}")
    return "" if done.returncode else done.stdout


def table(rev=None):
    """rev: a commit, "" for what is about to be committed, None for the files here."""
    if rev is not None:
        text = git("show", f"{rev}:{TABLE}", ok=False)
    else:
        text = (HERE / TABLE).read_text(encoding="utf-8") if (HERE / TABLE).is_file() else ""
    try:
        t = tomllib.loads(text) if tomllib else small_toml(text)
    except ValueError as e:
        sys.exit(f"{TABLE} cannot be read: {e}")
    return t.pop("project", {}), t.pop("chains", {}), t.pop("engineering", {}), t


def ways(t):
    """Every entry, and whether it is still only planned."""
    every = [*t[2].values(), *t[3].values()]
    return {**{e: False for c in every for e in c.get("entries", ())}, **{e: True for c in every for e in c.get("planned", ())}}


def scan(project, at):
    if not project.get("scan"):
        sys.exit(f"{TABLE}: [project] has no scan.")
    done = subprocess.run(project["scan"], shell=True, cwd=at, capture_output=True, text=True, encoding="utf-8")
    if done.returncode or not done.stdout.strip():
        sys.exit(f"The scan failed, nothing was checked: {done.stderr.strip()[-500:] or 'it printed nothing'}")
    return {line.strip() for line in done.stdout.splitlines() if line.strip()}


# ---- the rules


def faults(t, code):
    _, chains, eng, caps = t
    no, known = [], ways(t)
    for i, c in (*eng.items(), *caps.items()):
        if not c.get("name"):
            no.append(f"[{i}] has no name.")
        no += [f'[{i}] "{e}": write "kind name", such as "button pay".' for e in (*c.get("entries", ()), *c.get("planned", ())) if len(e.split()) < 2]
    for i, c in caps.items():
        if c.get("state") not in ("live", "planned"):
            no.append(f"[{i}] state is live or planned.")
        if c.get("state") == "live" and not any(i in steps for steps in chains.values()):
            no.append(f"[{i}] is live, and no chain uses it.")
        if c.get("state") == "live" and not c.get("entries"):
            no.append(f"[{i}] is live, and has no entry.")
    no += [f'The chain "{n}" has the step {i}, which is not in the table.' for n, steps in chains.items() for i in steps if i not in caps]
    no += [f'The code has "{e}", the table does not. Commit {TABLE} by itself first: put it under "planned" of its ability, or add the ability with state = "planned".'
           for e in sorted(code - set(known))]
    no += [f'[{i}] lists "{e}", which is not in the code. Remove it, or move it to "planned".'
           for i, c in (*eng.items(), *caps.items()) if c.get("state") != "planned" for e in c.get("entries", ()) if e not in code]
    return no


def hit(name, globs):
    """** also stands for no folder at all."""
    return any(fnmatch.fnmatch(name, g) or fnmatch.fnmatch(name, g.replace("**/", "")) for g in globs)


def product(t, files):
    return [f for f in files if hit(f, t[0].get("product", ["*"])) and not hit(f, t[0].get("except", [])) and f != TABLE]


def order(olds, new, files):
    """A new ability is entered first, in a commit of its own. Of a merge: what neither side had."""
    olds = [o for o in olds if o[3] or o[2]]
    if not olds:
        return []                   # before there was a table
    before, now = {e for o in olds for e in ways(o)}, ways(new)
    had = {i for o in olds for i in o[3]}
    ids, more, no = [i for i in new[3] if i not in had], sorted(set(now) - before), []
    code = product(new, files)
    if (ids or more) and code:
        no.append(f"Table and code are in one commit (table: {', '.join([*ids, *more][:6])}; code: {', '.join(code[:4])}). Commit {TABLE} alone first, then the code.")
    no += [f'[{i}] is a new ability. Enter it with state = "planned" first.' for i in ids if new[3][i].get("state") != "planned"]
    no += [f'"{e}" is a new entry. Put it under "planned" first.' for e in more if not now[e] and not any(e in new[3][i].get("entries", ()) for i in ids)]
    return no


def said(text, t, files):
    if not product(t, files):
        return []
    ids = [x.strip() for m in re.findall(r"^Capability: *(.+)$", text, re.M) for x in m.split(",") if x.strip()]
    if not ids:
        return ['Product code changed. The message needs a line "Capability: <id>[, <id>]", or "Capability: none" when no ability changes.']
    return [f'"Capability: {i}" is not in {TABLE}.' for i in ids if i not in t[3] and i != "none"]


# ---- what git knows


def changed(commit):
    """Of a merge only what a person did in it."""
    return [x for x in git("show", "--remerge-diff", "--format=", "--name-only", commit).splitlines() if x]


def staged():
    if not git("rev-parse", "-q", "--verify", "MERGE_HEAD", ok=False):
        return [table("HEAD")], [x for x in git("diff", "--cached", "--name-only").splitlines() if x]
    merge = git("commit-tree", git("write-tree").strip(), "-p", "HEAD", "-p", "MERGE_HEAD", "-m", "x").strip()
    return [table("HEAD"), table("MERGE_HEAD")], changed(merge)


def history(since):
    no = []
    for c in git("rev-list", "--reverse", f"{since}..HEAD").split():
        olds = [t for t in map(table, git("log", "-1", "--format=%P", c).split()) if any(t[2:])]
        if olds:
            new, files = table(c), changed(c)
            no += [f"{c[:7]} {x}" for x in (*order(olds, new, files), *said(git("log", "-1", "--format=%B", c), new, files))]
    return no


def main(a):
    global HERE
    if (a and a[0] not in ("commit", "message", "history", "ran")) or (a and (a[0] == "commit") != (len(a) == 1)):
        sys.exit(__doc__)
    HERE = Path(git("rev-parse", "--show-toplevel").strip())
    no, t = [], None
    if not a:
        t = table()
        no = faults(t, scan(t[0], HERE))
    elif a[0] == "commit":
        t = table("")
        if not any(t[2:]):
            return                  # no table yet
        olds, files = staged()
        with tempfile.TemporaryDirectory() as d:        # what is staged, not what lies here
            git("checkout-index", "-a", f"--prefix={d}/")
            no = faults(t, scan(t[0], d)) + order(olds, t, files)
    elif a[0] == "message":
        t = table("")
        if any(t[2:]):
            no = said(Path(a[1]).read_text(encoding="utf-8"), t, staged()[1])
    elif a[0] == "history":
        no = history(a[1])
    else:
        t = table()
        went = {x.strip() for x in Path(a[1]).read_text(encoding="utf-8").splitlines()}
        no = [f'[{i}] no chain really went through "{e}".' for i, c in (*t[2].items(), *t[3].items())
              if c.get("state") != "planned" for e in c.get("entries", ()) if e not in went and e not in c.get("by_hand", ())]
    for x in no:
        print("capabilities: " + x, file=sys.stderr)
    if no:
        sys.exit(1)
    if not a:
        live = sum(c["state"] == "live" for c in t[3].values())
        print(f"capabilities: {live} live, {len(t[3]) - live} planned, {len(t[2])} engineering, {len(ways(t))} entries.")


if __name__ == "__main__":
    main(sys.argv[1:])
