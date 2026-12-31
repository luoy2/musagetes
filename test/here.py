"""Where the tests find the program, said once. A test loads this before anything of ours."""
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent; sys.path[:0] = [str(REPO / d) for d in ("server", "hosted", "tools", "database") if (REPO / d).is_dir()]
