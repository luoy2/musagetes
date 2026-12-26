"""Where things are on this computer: the state folder, the port, and the file that names the services and the commands that fetch their keys."""
import json, os, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
USUAL = Path.home() / ".local/state/musagetes"
ROOT = Path(os.environ.get("MUSAGETES_STATE") or USUAL)
PORT = int(os.environ.get("MUSAGETES_PORT") or 58470)
CONFIG = Path(os.environ.get("MUSAGETES_CONFIG") or Path.home() / ".config/musagetes/config.json")
COMPUTER = ROOT / "computer.json"              # where the commands on this computer find the service, and the token that says which computer they run on
os.environ["PATH"] = "/opt/homebrew/opt/postgresql@17/bin:/usr/local/opt/postgresql@17/bin:/opt/homebrew/bin:" + os.environ.get("PATH", "")      # Homebrew leaves Postgres 17 out of its bin when another version is there
def config():
    """What config.example.json shows. Locations only, never a key. A container whose disk is thrown away gets it as MUSAGETES_SETTINGS, the same JSON."""
    if own := os.environ.get("MUSAGETES_SETTINGS"): return json.loads(own)
    try: return json.loads(CONFIG.read_text())
    except FileNotFoundError: raise RuntimeError(f"no {CONFIG}: `musagetes setup` makes it")
def database():
    """The database that is named, or None. One that the usual configuration file names is in use: with a state folder of its own a trial has to name its own.
    A trial that did not once took over this computer's token, and no session heard the owner any more."""
    d = json.loads(CONFIG.read_text()).get("database") if CONFIG.exists() else None
    if own := os.environ.get("MUSAGETES_DATABASE"):
        if d and own != d and ROOT == USUAL: raise RuntimeError(f"MUSAGETES_DATABASE is one of its own, but {ROOT} is the folder in use: name one of your own as MUSAGETES_STATE too, before the program is loaded")      # reports of a trial once came to lie among the owner's: both were named, one too late
        return own
    if d and os.environ.get("MUSAGETES_STATE") and not os.environ.get("MUSAGETES_CONFIG") and str(ROOT / "pg") not in d: raise RuntimeError(f"MUSAGETES_STATE is {ROOT}, but the database in {CONFIG} is another one, and in use: name one of your own as MUSAGETES_DATABASE")
    return d
def service():
    """The name launchd knows the service of this computer by. Another than the usual one stands in the configuration file as `service`."""
    return os.environ.get("MUSAGETES_LABEL") or CONFIG.exists() and json.loads(CONFIG.read_text()).get("service") or "app.musagetes"
def now(): return time.strftime("%Y-%m-%dT%H:%M:%S%z")
