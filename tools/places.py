#!/usr/bin/env python3
"""Does every file lie where it belongs, and is there what our own pages point at? "Where things go" in AGENTS.md names the folders, and the files that stay in the root."""
import posixpath, re, subprocess, sys
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent
def misplaced(files, text):
    part = text.split("\n## Where things go\n")[1].split("\n## ")[0]; root = set(re.findall(r"`([\w.-]+)`", re.search(r"^- The root .*?(?=^- |\Z)", part, re.M | re.S)[0])); folders = set(re.findall(r"`(\.?[\w-]+)/`", part))
    out = [f"{f} lies in the root" for f in files if "/" not in f and f not in root] + [f"{d}/ is a folder that the table does not name" for d in sorted({f.split("/")[0] for f in files if "/" in f} - folders)] + [f"{d}/ stands in the table and is not there" for d in sorted(folders - {f.split("/")[0] for f in files if "/" in f})]
    return out and [*out, "Where it goes, by AGENTS.md:", *re.findall(r"^\| (`.*) \|$", part, re.M)]
def lost(files, read):
    """What a page of ours points at and is not there: its links, and the files it names between backticks with their folder. The skills speak of other people's repositories, and private/design.md of how it once was."""
    files = set(files); there = files | {f[:n] for f in files for n in (m.start() for m in re.finditer("/", f))}; tops = {f.split("/")[0] for f in files if "/" in f}; out = []
    for f in sorted(x for x in files if x.endswith(".md") and not x.startswith(("skills/", "posthog/")) and x != "private/design.md"):
        for n, l in enumerate(read(f).splitlines(), 1):
            at = [posixpath.normpath(posixpath.join(posixpath.dirname(f), x)) for x in re.findall(r"\]\((?![a-z]+:|[#/{])([^)#\s]+)", l)] + [x for x in re.findall(r"`([\w.-]+(?:/[\w.-]+)+\.\w+)`", l) if x.split("/")[0] in tops]
            out += [f"{f}:{n} points at {x}, which is not there" for x in at if x not in there]
    return out
if __name__ == "__main__":
    files = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True, text=True, check=True).stdout.split("\0")[:-1]
    if no := misplaced(files, (REPO / "AGENTS.md").read_text()) + lost(files, lambda f: (REPO / f).read_text()): sys.exit("\n".join(no))
