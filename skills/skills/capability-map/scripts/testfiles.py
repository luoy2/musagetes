#!/usr/bin/env python3
"""Lists every test file of a git repository without running anything. Python 3.9+ and git, nothing else.

  testfiles.py REPO [--junit FILE ...]      one JSON row for each test file, to be filled in by the reader
  testfiles.py REPO --approved DELETE.json  may exactly these files be deleted? Prints them, or refuses
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

CODE = r"\.(py|js|jsx|mjs|cjs|ts|tsx|mts|cts|go|rs|java|kt|kts|scala|rb|php|cs|swift|c|cc|cpp|dart|ex|exs|sh|bats|vue|svelte)$"
# By name, or by lying in a folder of tests. What holds no test of its own is a helper.
NAMED = re.compile(r"(^|/)(test_[^/]*|[^/]*(_test|_spec|\.test|\.spec|\.e2e|\.cy|Tests?|Spec)|conftest)\.\w+$|\.(bats|feature)$")
FOLDER = re.compile(r"(^|/)(tests?|__tests__|specs?|e2e|cypress|playwright|integration[-_]tests?)/", re.I)
SKIP = re.compile(r"(^|/)(node_modules|vendor|third_party|dist|build|fixtures?|testdata|__snapshots__)/", re.I)
COUNT = {
    "py": r"^\s*(?:async\s+)?def\s+test\w*\s*\(",
    "go": r"^func\s+(?:\([^)]*\)\s*)?(?:Test|Fuzz|Example)\w*\s*\(",
    "rs": r"^\s*#\[(?:\w+::)*test\b",
    "java": r"^\s*@(?:Test|ParameterizedTest|Property)\b",
    "rb": r"^\s*(?:it|specify|test|scenario)\b|^\s*def\s+test_",
    "php": r"function\s+test\w*\s*\(|@test\b|#\[Test\]|^\s*(?:it|test)\s*\(",
    "cs": r"^\s*\[(?:Fact|Theory|Test|TestMethod|TestCase)\b",
    "swift": r"^\s*(?:@Test\b|func\s+test\w*\s*\()",
    "c": r"^\s*(?:TEST|TEST_F|TEST_P|TEST_CASE|SCENARIO)\s*\(",
    "dart": r"^\s*(?:test|testWidgets)\s*\(",
    "ex": r"^\s*(?:test|property)\s+\"",
    "bats": r"^\s*@test\b",
    "feature": r"^\s*Scenario(?: Outline)?:",
    "js": r"^\s*(?:it|test)(?:\.(?:only|skip|each|concurrent|failing|prop))*\s*[(`\[]",
    "scala": r"^\s*test\s*\(|\bin\s*\{",
    "sh": r"^\s*(?:function\s+)?test_\w+\s*(?:\(\))?\s*\{",
}
SAME = {"jsx": "js", "mjs": "js", "cjs": "js", "ts": "js", "tsx": "js", "mts": "js", "cts": "js", "vue": "js", "svelte": "js",
        "kt": "java", "kts": "java", "cc": "c", "cpp": "c", "exs": "ex"}


def git(repo, *args):
    done = subprocess.run(["git", "-c", "core.quotePath=false", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        sys.exit(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout


def tests_in(name, text):
    suffix = name.rsplit(".", 1)[-1].lower()
    return len(re.findall(COUNT.get(SAME.get(suffix, suffix), r"(?!)"), text, re.M))


def seconds(files, names):
    """What a run took, from JUnit XML, added up for each file. A file that the XML does not name stays without a time."""
    took = {}
    for xml in files:
        for case in ET.parse(xml).iter("testcase"):
            said = (case.get("file") or "").replace("\\", "/")
            dotted = (case.get("classname") or "").replace(".", "/")
            hit = [n for n in names if said and (n == said or n.endswith("/" + said) or said.endswith("/" + n))]
            hit = hit or [n for n in names if dotted and re.search(rf"(^|/){re.escape(n.rsplit('.', 1)[0])}(/|$)", dotted)]
            if len(hit) == 1:
                took[hit[0]] = took.get(hit[0], 0) + float((case.get("time") or "0").replace(",", ""))
    return {n: round(s, 2) for n, s in took.items()}


def listing(repo, junit=()):
    repo, rows, first = Path(repo), [], {}
    for name in git(repo, "ls-files").splitlines():
        path = repo / name
        if SKIP.search(name) or path.is_symlink() or not path.is_file():
            continue
        if not re.search(CODE, name) and not name.endswith(".feature") or not (NAMED.search(name) or FOLDER.search(name)):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        n = tests_in(name, text)
        row = {"file": name, "tests": n, "lines": len(text.splitlines()), "kind": "" if n else "helper", "proves": "",
               "abilities": [], "runs": "", "verdict": "", "why": ""}
        digest = hashlib.sha256(text.encode()).hexdigest()
        if text.strip() and digest in first:
            row["same_text_as"] = first[digest]
        first.setdefault(digest, name)
        rows.append(row)
    # Tests that live inside the source file, as in Rust.
    listed = {r["file"] for r in rows}
    for name in git(repo, "ls-files", "*.rs").splitlines():
        path = repo / name
        if name in listed or SKIP.search(name) or path.is_symlink() or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        n = tests_in(name, text)
        if n:
            rows.append({"file": name, "tests": n, "lines": len(text.splitlines()), "inside_source": True, "kind": "", "proves": "",
                         "abilities": [], "runs": "", "verdict": "", "why": ""})
    took = seconds(junit, [r["file"] for r in rows])
    for row in rows:
        if row["file"] in took:
            row["seconds"] = took[row["file"]]
    return sorted(rows, key=lambda r: r["file"])


def approved(repo, wish):
    """The approval was for these files as they stood at that commit. Anything else needs a new one."""
    commit, files = wish["commit"], [r["file"] for r in wish["files"]]
    git(repo, "cat-file", "-e", commit + "^{commit}")
    known = {r["file"]: r for r in listing(repo)}
    no = []
    for name in files:
        if name not in known:
            no.append(f"{name}: no test file of this name in the repository.")
        elif known[name].get("inside_source"):
            no.append(f"{name}: holds the program too. Take the tests out by hand, under an approval that says so.")
        elif not git(repo, "ls-tree", commit, "--", name).strip():
            no.append(f"{name}: was not there at {commit}.")
        elif git(repo, "diff", "--name-only", commit, "--", name).strip():
            no.append(f"{name}: has changed since {commit}.")
    if not files:
        no.append("The list is empty.")
    return files, no


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo")
    ap.add_argument("--junit", nargs="+", default=[], metavar="FILE")
    ap.add_argument("--approved", metavar="DELETE.json")
    a = ap.parse_args(argv)
    if a.approved:
        wish = json.loads(Path(a.approved).read_text(encoding="utf-8"))["delete"]
        files, no = approved(a.repo, wish)
        if no:
            sys.exit("Delete nothing. The approval does not cover this:\n" + "\n".join(no))
        print("\n".join(files))
        return
    rows = listing(a.repo, a.junit)
    print(json.dumps(rows, ensure_ascii=False, indent=1))
    timed = [r for r in rows if "seconds" in r]
    print(f"{len(rows)} files, {sum(r['tests'] for r in rows)} tests, times for {len(timed)} files. Nothing was run.", file=sys.stderr)


if __name__ == "__main__":
    main()
