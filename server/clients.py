"""What is different from one agent client to the next: clients/clients.toml, read once, when the service starts."""
import tomllib
from config import REPO

ALL = tomllib.loads((REPO / "clients/clients.toml").read_text()); ANY = ALL.pop("any")
def of(agent):
    """What stands there for the program with this User-Agent."""
    return next((c for c in ALL.values() if (agent or "").startswith(c["known_by"])), ANY)
