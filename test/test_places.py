"""Every file has its folder, and AGENTS.md names it. Run in test/ with ../.venv/bin/python -m unittest test_places"""
import re, unittest
from here import REPO
import places
class Places(unittest.TestCase):
    def test_what_has_no_place_is_named(self):
        text = (REPO / "AGENTS.md").read_text(); all = [f"{d}/x" for d in re.findall(r"`(\.?[\w-]+)/`", text.split("## Where things go")[1].split("\n## ")[0])]; self.assertEqual(places.misplaced(["README.md", "musagetes", *all], text), [])
        no = "\n".join(places.misplaced(["README.md", "pay.py", "extra/new.py", *all], text)); self.assertIn("pay.py lies in the root", no); self.assertIn("extra/ is a folder", no); self.assertIn("`server/` | ", no); self.assertNotIn("README.md lies", no)
        self.assertIn("web/ stands in the table and is not there", places.misplaced([f for f in all if f != "web/x"], text))
    def test_what_a_page_points_at_is_there(self):
        pages = {"docs/a.md": "[b](b.md) [c](../server/c.py#x) [out](https://x.y/z) `server/c.py` `tools/list` `~/.config/x.json` {{SITE}}", "docs/b.md": "[gone](c.py)\n`server/old.py`", "skills/s.md": "`server/old.py`"}
        self.assertEqual(places.lost([*pages, "server/c.py", "tools/d.py"], pages.get), ["docs/b.md:1 points at docs/c.py, which is not there", "docs/b.md:2 points at server/old.py, which is not there"])
