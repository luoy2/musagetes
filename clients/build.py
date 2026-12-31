"""Puts the files together of which every client has a part, each whole and to be read as one.
  python3 clients/build.py          writes them
  python3 clients/build.py check    are they still so? If not, it ends with 1
In common/ lies each file with {{CLIENTS}} where the parts belong; the parts lie in the folder of the client, in the order of clients.toml. A client without a part is left out.
A line {{NAME.sh}} in a part stands for that file beside it, whole: what the script puts on a computer can be read in the script."""
import re, sys, tomllib
from pathlib import Path
HERE = Path(__file__).resolve().parent; SITE = HERE.parent / "site"
WHOLE = {"connect.sh": ("connect.sh", "\n"), "skill.md": ("setup.md", "\n")}          # the file in common/ and in site/: what the part is called, and what stands between two of them
def built(name):
    part, between = WHOLE[name]; order = [n for n in tomllib.loads((HERE / "clients.toml").read_text()) if n != "any"]
    parts = [re.sub(r"(?m)^\{\{(\w+\.sh)\}\}\n", lambda m: (f.parent / m[1]).read_text(), f.read_text()) for n in order if (f := HERE / n / part).is_file()]
    whole = (HERE / "common" / name).read_text(); assert whole.count("{{CLIENTS}}\n") == 1, name; return whole.replace("{{CLIENTS}}\n", between.join(parts))
if __name__ == "__main__":
    old = [n for n in WHOLE if (SITE / n).read_text() != built(n)]
    if sys.argv[1:] == ["check"]: sys.exit(f"site/{' and site/'.join(old)}: written by hand, or older than clients/. Change it in clients/, then run: python3 clients/build.py" if old else 0)
    for n in old: (SITE / n).write_text(built(n)); print("site/" + n)
