"""Where things are on this computer: the state folder, the port, and the file that names the services and the commands that fetch their keys."""
import json, os, re, time, traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent; REPO = HERE.parent          # the programs, and the folder with everything of ours
USUAL = Path.home() / ".local/state/musagetes"
ROOT = Path(os.environ.get("MUSAGETES_STATE") or USUAL)
PORT = int(os.environ.get("MUSAGETES_PORT") or 58470)
CONFIG = Path(os.environ.get("MUSAGETES_CONFIG") or Path.home() / ".config/musagetes/config.json")
COMPUTER = ROOT / "computer.json"              # where the commands on this computer find the service, and the token that says which computer they run on
os.environ["PATH"] = "/opt/homebrew/opt/postgresql@17/bin:/usr/local/opt/postgresql@17/bin:/opt/homebrew/bin:" + os.environ.get("PATH", "")      # Homebrew leaves Postgres 17 out of its bin when another version is there
def config():
    """What deploy/config.example.json shows. Locations only, never a key. A container whose disk is thrown away gets it as MUSAGETES_SETTINGS, the same JSON."""
    if own := os.environ.get("MUSAGETES_SETTINGS"): return json.loads(own)
    try: return json.loads(CONFIG.read_text())
    except FileNotFoundError: raise RuntimeError(f"no {CONFIG}: `musagetes setup` makes it")
def database():
    """The database that is named, or None. One that the usual configuration file names is in use: with a state folder of its own a trial has to name its own. Otherwise it would take over the token of this computer."""
    d = json.loads(CONFIG.read_text()).get("database") if CONFIG.exists() else None
    if own := os.environ.get("MUSAGETES_DATABASE"):
        if d and own != d and ROOT == USUAL: raise RuntimeError(f"MUSAGETES_DATABASE is one of its own, but {ROOT} is the folder in use: name one of your own as MUSAGETES_STATE too, before the program is loaded")      # or the reports of a trial would lie among those of the person
        return own
    if d and os.environ.get("MUSAGETES_STATE") and not os.environ.get("MUSAGETES_CONFIG") and str(ROOT / "pg") not in d: raise RuntimeError(f"MUSAGETES_STATE is {ROOT}, but the database in {CONFIG} is another one, and in use: name one of your own as MUSAGETES_DATABASE")
    return d
def moved():
    """Where the service of this computer went, as `moved` in the configuration names it, or None. It is written there and never guessed: a service that is down has not moved. A trial with a state folder of its own has not moved with it."""
    if os.environ.get("MUSAGETES_STATE") and ROOT != USUAL and not os.environ.get("MUSAGETES_CONFIG"): return None
    try: to = json.loads(CONFIG.read_text()).get("moved")
    except (OSError, ValueError, AttributeError): return None                    # whoever needs that file says so
    if to is not None and not (isinstance(to, str) and re.fullmatch(r"https?://[A-Za-z0-9.:/_-]+", to)): raise RuntimeError(f"`moved` in {CONFIG} has to be the address where the service is now, https://…")
    return to and to.rstrip("/")
def service():
    """The name launchd knows the service of this computer by. Another than the usual one stands in the configuration file as `service`."""
    return os.environ.get("MUSAGETES_LABEL") or CONFIG.exists() and json.loads(CONFIG.read_text()).get("service") or "app.musagetes"
def now(): return time.strftime("%Y-%m-%dT%H:%M:%S%z")
class Why(str): """A reason that we wrote ourselves: the only words of a fault that go into the log."""
def fault(e):
    """What went wrong, for the log: the kind of it and the place in our program. Never its words: they can repeat an upload address, a sign-in code, or what somebody said. What we raise with a Why of our own shows that."""
    at = [f for f in traceback.extract_tb(e.__traceback__) if Path(f.filename).parent in (HERE, REPO / "hosted")]; c = getattr(e.__cause__ or e, "sqlstate", None)
    return " ".join([type(e).__name__, *([f"from {type(e.__cause__).__name__}"] if e.__cause__ else []), *([c] if c else []), *([f"at {Path(at[-1].filename).name}:{at[-1].lineno}"] if at else []), *([f"({e.why})"] if isinstance(getattr(e, "why", None), Why) else [])])
