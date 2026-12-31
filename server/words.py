"""What we say to a person, in the language their browser asks for: Chinese, and English for everybody else. The table is the one of the pages, words.js."""
import json, re, threading
from config import REPO
_text = (REPO / "web/words.js").read_text(); _at = _text.index("const english = ") + 16
ENGLISH = json.loads(_text[_at:_text.index("\n}\n", _at) + 2]); _own = REPO / "hosted/words.json"; ENGLISH |= json.loads(_own.read_text()) if _own.is_file() else {}; _now = threading.local()
def asked(header): _now.tongue = "zh" if re.match(r"\s*zh\b", header or "", re.I) else "en"
def tongue(): return getattr(_now, "tongue", "zh")
def say(text, *values, to=None):
    """to: the language of somebody else than the one who asks now."""
    return re.sub(r"\{(\d)\}", lambda m: str(values[int(m[1])]), text if (to or tongue()) == "zh" else ENGLISH[text])
