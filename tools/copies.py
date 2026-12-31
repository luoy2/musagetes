#!/usr/bin/env python3
"""The skills in skills/skills have their originals in repositories of their own. Here lie copies: taken by this program, never changed by hand.

  python3 tools/copies.py                          is every copy as it was taken? It reads only what lies here
  python3 tools/copies.py take NAME FROM COMMIT    takes one again. FROM: the address of the repository, or a clone of it. COMMIT: all 40 characters, or `none` for a folder that has no commit yet
  python3 tools/copies.py compare [NAME=FROM ...]  is the original at that commit the same, and has it moved on since? FROM: look there instead of at the public address

skills/sources.json names every file as git does, and the licence: whoever has the original can compare the names. Where the originals lie, at which commit, and which words are left out of a copy
stands in private/sources.json. Without that file, as in the public copy, only the first of the three can be run.
To change a skill, change the original and take it again. Then give both plugin.json in skills/ a higher version: who installed it is given the new one only then."""
import hashlib, json, re, shutil, subprocess, sys, tempfile
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent; SKILLS = REPO / "skills/skills"; RECORD = REPO / "skills/sources.json"; FROM = REPO / "private/sources.json"
JUNK = re.compile(r"(^|/)(__pycache__|\.DS_Store|\.git|\.pytest_cache)(/|$)")
FREE = ("Permission is hereby granted, free of charge, to any person obtaining a copy", "The above copyright notice and this permission notice shall be included in all")          # MIT: it may be passed on, with these words beside it

def blob(b): return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()
def git(at, *a):
    r = subprocess.run(["git", "-C", str(at), *a], capture_output=True)
    if r.returncode: raise SystemExit(f"git {a[0]}: {r.stderr.decode().strip()}")
    return r.stdout
def plain(d, *more):
    """No link and nothing but files and folders: through a link, something from outside would be read, or written over."""
    for f in (*more, d, *(d.rglob("*") if d.is_dir() and not d.is_symlink() else ())):
        if f.is_symlink() or f.exists() and not (f.is_file() or f.is_dir()): raise SystemExit(f"{f}: a link, or no plain file. Nothing was read or written.")
def lies(d): plain(d); return {str(f.relative_to(d)): (f.read_bytes(), "100755" if f.stat().st_mode & 0o100 else "100644") for f in sorted(d.rglob("*")) if f.is_file() and not JUNK.search(str(f.relative_to(d)))}
def marks(files): return {n: [m, blob(b)] for n, (b, m) in sorted(files.items())}
def original(c, at, commit):
    """The files of a skill where it comes from, and the licence that stands there."""
    if Path(at).is_dir(): at = str(Path(at).resolve())          # git is asked from a folder of its own
    if commit is None: at = Path(at); plain(at / c["folder"], at / "LICENSE", *(at / x for x in Path(c["folder"]).parents if str(x) != ".")); files, terms = lies(at / c["folder"]), (at / "LICENSE").read_bytes()
    else:
        if not re.fullmatch(r"[0-9a-f]{40}", commit): raise SystemExit("COMMIT: all 40 characters")
        with tempfile.TemporaryDirectory() as t:
            git(t, "init", "-q", "--bare"); git(t, "fetch", "-q", "--depth", "1", at, commit); files = {}
            for l in git(t, "ls-tree", "-r", "-z", commit, "--", c["folder"] + "/").decode().split("\0")[:-1]:
                head, name = l.split("\t", 1); mode, _, sha = head.split()
                if mode not in ("100644", "100755") or not name.startswith(c["folder"] + "/") or not name.isprintable(): raise SystemExit(f"{name!r}: no plain file, or no plain name")
                name = name[len(c["folder"]) + 1:]
                if name.lower() in map(str.lower, files): raise SystemExit(f"{name}: there twice, for a disk that does not tell capitals apart")
                files[name] = (git(t, "cat-file", "blob", sha), mode)
            terms = git(t, "cat-file", "blob", f"{commit}:LICENSE")
    files = {n: f for n, f in files.items() if n.split("/")[0] not in c["without"]}
    for n, words in c.get("cut", {}).items():                                  # words that are not passed on. Gone there, or there twice: somebody has to look
        b, m = files.get(n, (b"", "")); w = words.encode()
        if b.count(w) != 1: raise SystemExit(f"{c['name']}/{n}: the words that are left out stand there {b.count(w)} times. Look at `cut` in {FROM.name}.")
        files[n] = b.replace(w, b""), m
    if "SKILL.md" not in files: raise SystemExit(f"{c['name']}: no SKILL.md in {c['folder']}")
    if not all(w in " ".join(terms.decode().split()) for w in FREE): raise SystemExit(f"{c['name']}: its licence is not MIT. Read it before anything is taken.")
    return {**files, "LICENSE": (terms, "100644")}
def differs(was, now): return [f"{n}: {'is missing' if n not in now else 'does not belong there' if n not in was else 'is different'}" for n in sorted({*was, *now}) if was.get(n) != now.get(n)]
def newest(at): return git(REPO, "ls-remote", at, "HEAD").decode().split()[0]

def check(record):
    no = [f"{d.name}: sources.json does not know it" for d in sorted(SKILLS.iterdir()) if d.is_dir() and d.name not in {c["name"] for c in record}]
    return no + [f"{c['name']}/{x}" for c in record for x in differs(c["files"], marks(lies(SKILLS / c["name"])))]
def origins(record):
    """What the public record says of each, with where it comes from."""
    if not FROM.is_file(): raise SystemExit(f"{FROM.name}: not here. Where the originals lie is not part of this copy.")
    plain(FROM); of = {c["name"]: c for c in json.loads(FROM.read_text())}
    for c in record:
        o = of.get(c["name"]) or sys.exit(f"{FROM.name} has no {c['name']}")
        if not re.fullmatch(r"[\w-][\w.-]*(/[\w-][\w.-]*)*", o["folder"]): raise SystemExit(f"{o['folder']!r}: no plain name or folder")
    return [{**c, **of[c["name"]]} for c in record]
def keep(record):
    for f, ks in ((RECORD, ("name", "licence", "files")), (FROM, ("name", "repository", "folder", "commit", "without", "cut"))): f.write_text(json.dumps([{k: c[k] for k in ks if k in c} for c in record], indent=1, ensure_ascii=False) + "\n")
def take(record, name, at, commit):
    c = next((c for c in record if c["name"] == name), None) or sys.exit(f"sources.json has no {name}"); commit = None if commit == "none" else commit; files = original(c, at, commit); d = SKILLS / name; plain(d, SKILLS.parent, SKILLS, RECORD)
    if d.exists(): shutil.rmtree(d)
    for n, (b, m) in files.items(): f = d / n; f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(b); f.chmod(int(m[3:], 8))
    c["commit"], c["files"] = commit, marks(files); keep(record); print(f"{name}: {len(files)} files, {commit or 'no commit yet'}")
def compare(record, elsewhere):
    no = []
    for c in record:
        at = elsewhere.get(c["name"], c["repository"])
        if not c["commit"]: print(f"{c['name']}: taken from a folder without a commit, so there is nothing to compare with"); continue
        no += (d := [f"{c['name']}/{x}" for x in differs(marks(original(c, at, c["commit"])), marks(lies(SKILLS / c["name"])))]); new = newest(at)
        moved = [] if new == c["commit"] else differs(c["files"], marks(original(c, at, new)))
        if not d: print(f"{c['name']}: as the original at {c['commit'][:7]}; " + (f"since then {len(moved)} files have changed there, at {new[:7]}" if moved else "nothing has changed there since"))
    return no
def main(a):
    plain(RECORD, SKILLS.parent, SKILLS); record = json.loads(RECORD.read_text())
    for c in record:
        if not re.fullmatch(r"[\w-]+", c["name"]): raise SystemExit(f"{c['name']!r}: no plain name or folder")
    if not a: no = check(record)
    elif a[0] == "take" and len(a) == 4: return take(origins(record), *a[1:])
    elif a[0] == "compare" and all("=" in x for x in a[1:]): no = compare(origins(record), dict(x.split("=", 1) for x in a[1:]))
    else: sys.exit(__doc__)
    for x in no: print(f"skills/skills/{x}", file=sys.stderr)
    if no: sys.exit("A copy is not as it was taken. Change the original, then: python3 tools/copies.py take NAME FROM COMMIT")
    if not a: print(f"{len(record)} skills, each as it was taken" + "".join(f"; {c['name']} has no commit yet" for c in (origins(record) if FROM.is_file() else ()) if not c["commit"]))
if __name__ == "__main__": main(sys.argv[1:])
