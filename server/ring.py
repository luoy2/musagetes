"""An agent that nothing wakes gives an address where a request begins a new turn of it (`rings` in clients/clients.toml says which addresses may be given). When an answer lies there and nobody waits for it, the service rings there: once a minute it looks.
What goes out says that an answer is there, and nothing else. It is signed with a secret that we make and that the agent puts, unseen, where its ring is checked."""
import hashlib, hmac, json, re, secrets, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
import accounts, clients, store
from config import fault, now

HEADER = "X-Musagetes-Signature"; WORDS = "[Musagetes] An answer of the person is there. Call the tool list_sent of Musagetes, and wait_for_answer for what you asked and is answered and not collected."
OVER = 400, 401, 403, 404, 410                 # it is switched off, taken away, or checks another secret: to ring on helps nobody
def address(url):
    """Only what stands in the table, and behind it nothing but an id: this service cannot be made to call anybody else."""
    if not (at := clients.ANY.get("rings")) or not isinstance(url, str) or not re.fullmatch(re.escape(at) + r"[A-Za-z0-9_-]{8,80}", url): raise ValueError(f"url: the address of your own routine, as it was given to you. It begins with {at}")
    return url
def put(who, url):
    """Keeps it. Gives what stands for the secret in the address where it is fetched, once."""
    b = store.seal({"url": address(url), "secret": secrets.token_urlsafe(32)}); store.put_ring(who, b); return hashlib.sha256(b).hexdigest()
def take(who, mark): return store.unseal(store.take_ring(who, bytes.fromhex(mark)))["secret"]
def signature(secret, t, body): return f"t={t},v1=" + hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
def ring(to):
    """heard, over or later. What they answer is neither read nor written down."""
    try:
        v = store.unseal(bytes(to)); body = json.dumps({"text": WORDS}).encode(); q = urllib.request.Request(address(v["url"]), body, {"Content-Type": "application/json", "User-Agent": "Musagetes", HEADER: signature(v["secret"], int(time.time()), body)})
        with urllib.request.build_opener(accounts.Stay).open(q, timeout=5) as r: return "heard" if r.status == 200 else "later"
    except urllib.error.HTTPError as e: e.close(); return "over" if e.code in OVER else "later"
    except Exception as e: print(now(), "ring:", fault(e), file=sys.stderr, flush=True); return "later"
def minute():
    due = store.due_rings()
    if not due: return
    with ThreadPoolExecutor(8) as p:
        for d, how in zip(due, p.map(lambda d: ring(d["closed"]), due)): store.rang(d, how)
