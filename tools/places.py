#!/usr/bin/env python3
"""Does every file lie where it belongs? "Where things go" in AGENTS.md names the folders, and the files that stay in the root."""
import re, subprocess, sys
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent
def misplaced(files, text):
    part = text.split("\n## Where things go\n")[1].split("\n## ")[0]; root = set(re.findall(r"`([\w.-]+)`", re.search(r"^- The root .*?(?=^- |\Z)", part, re.M | re.S)[0])); folders = set(re.findall(r"`(\.?[\w-]+)/`", part))
    out = [f"{f} lies in the root" for f in files if "/" not in f and f not in root] + [f"{d}/ is a folder that the table does not name" for d in sorted({f.split("/")[0] for f in files if "/" in f} - folders)]
    return out and [*out, "Where it goes, by AGENTS.md:", *re.findall(r"^\| (`.*) \|$", part, re.M)]
if __name__ == "__main__":
    if no := misplaced(subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True, text=True, check=True).stdout.split("\0")[:-1], (REPO / "AGENTS.md").read_text()): sys.exit("\n".join(no))
