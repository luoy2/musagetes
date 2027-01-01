"""What is different from one agent client to the next: clients/clients.toml, read once, when the service starts."""
import tomllib
from config import REPO

ALL = tomllib.loads((REPO / "clients/clients.toml").read_text()); ANY = ALL.pop("any")
def of(agent):
    """What stands there for the program with this User-Agent."""
    return next((c for c in ALL.values() if "known_by" in c and (agent or "").startswith(c["known_by"])), ANY)
def at(hosts):
    """The same for the program that signed in from one of these hosts."""
    return next((c for c in ALL.values() if "home" in c and c["home"] in hosts), ANY)
