"""What only somebody who hosts this for others needs lies in hosted/, which not every copy has: who pays, and what they have for it.
This is all that the program asks of it while it runs. Without that folder these answers hold, and nobody pays."""
import sys
from config import REPO, config
def shown(who): return False                   # whether they have a page of their own about what they may use and what it costs
def standing(who): return None                 # what the app says of that, beside the work
def away(p): return False                      # an address that nobody can use at this moment
def came(h, p): return False                   # a request without anybody signed in. Whether it was one of the layer's, and is answered
def asked(h, who, p, post): raise KeyError("no such path")          # one of somebody who is signed in
def account(h, who, code, status, **more): raise KeyError           # their page
def pressed(h, who, q, stranger, draw): return False                # a button on it. Whether it was one of the layer's
def leaves(h, who, late): raise KeyError       # the page before an account goes
def missing():                                 # why the service does not start. An image that lacks the folder would serve on, and nobody would look after those who pay
    try: return "`payment` is in the configuration, and hosted/, which does what it takes, is not in this copy" if config().get("payment") else None
    except RuntimeError: return None           # no configuration at all: a copy to try things out
def overdue(o): return o                       # what /health says is late
def minute(): pass                             # the work of every minute
def night(tonight): pass                       # and that of the night. tonight: whether it is after four, and that has not been done since
def said(): return ""                          # the end of the line that the log gets every hour
def late(what): return None                    # the words of a notice on a phone that something of the layer is late
if (REPO / "hosted/host.py").is_file():
    sys.path.append(str(REPO / "hosted"))
    from host import *
