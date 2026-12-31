"""Every file has its folder, and AGENTS.md names it. Run in test/ with ../.venv/bin/python -m unittest test_places"""
import unittest
from here import REPO
import places
class Places(unittest.TestCase):
    def test_what_has_no_place_is_named(self):
        text = (REPO / "AGENTS.md").read_text(); self.assertEqual(places.misplaced(["README.md", "musagetes", "server/web.py", ".claude-plugin/marketplace.json"], text), [])
        no = "\n".join(places.misplaced(["README.md", "pay.py", "server/web.py", "extra/new.py"], text)); self.assertIn("pay.py lies in the root", no); self.assertIn("extra/ is a folder", no); self.assertIn("`server/` | ", no); self.assertNotIn("README.md lies", no)
