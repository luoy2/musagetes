"""`musagetes review`: one account with examples in it, for the people who look at the plugin before a directory lists it. They come in with a name and a password at the bottom of the sign-in page.
  on --name NAME   opens it. The password itself never comes here: 32 letters from a generator, and here their SHA-256 in hex, on stdin or as MUSAGETES_REVIEW_HASH, where no list of processes and no log shows it.
                   Again: another name or password, and the old one is over
  off              closes it
  reset            puts another one in its place, with the examples as they were. What was used stays counted
  (nothing)        says how it is
Each of the three ends whatever is signed in there, for good: opened again, it is empty of them. As `musagetes setup` it needs the login that owns the tables; which account it is, and that nobody comes into another, the database decides (step 023)."""
import json, os, re, secrets, sys, time
import psycopg
from psycopg.rows import dict_row
import accounts, postgres, store
from config import REPO, database

NAMES = ("speech_minutes", "reports", "storage_mb")
def new(wait):
    """An account that nobody can come into yet, with the examples: put there as an agent puts them, answered as a person answers. wait: so many seconds until an answer has left and was collected."""
    p = store.joined("review", "new " + secrets.token_hex(16), "Example Coffee", True); me = store.Who(p); agent = store.an_agent(p, "Example agent"); of = "mcp:" + secrets.token_hex(16); left = 0
    try:                                                                        # whatever goes wrong here, nothing of it stays
        for x in json.loads((REPO / "server/review.json").read_text()):
            i = store.put(agent, of, secrets.token_hex(16), "report" if "html" in x else "questions", x["title"], html=x.get("html"), questions=x.get("questions"), approve=x.get("approve"))["id"]
            for q, a in x.get("answers", {}).items(): store.keep_answer(me, i, q, {"choice": a})
            if x.get("approved"): store.tap(me, i, "approve", {})
            left += bool(x.get("answers") or x.get("approved"))
        end = time.monotonic() + wait
        while left > 0 and time.monotonic() < end:
            if ls := store.read(agent, of, "due"): store.got(agent, of, [l["id"] for l in ls]); left -= len(ls)
            else: time.sleep(1)
        if wait and left > 0: sys.exit("musagetes: the examples were not answered in time. Nothing was changed: once more in a few minutes")          # an answer that nobody has collected yet would look different from what the reviewers are told
    except BaseException: store.forget(me); raise
    return p
def run(what=None, name=None, wait=100):
    hash_ = (os.environ.get("MUSAGETES_REVIEW_HASH") or sys.stdin.readline()).strip() if what == "on" else None
    try:
        with postgres.connect(postgres.owner(database())) as c:
            c.row_factory = dict_row; do = lambda fn, **kw: store.do(c, "musagetes." + fn, **kw); s = do("review_state")
            if what in ("on", "reset") and accounts.settings()["with"] == "tailscale": sys.exit("musagetes: this service has one person and no page to sign in: name `address` and `sign_in` first")
            if what in ("on", "reset") and (no := [x for x in NAMES if not isinstance((store.limit("review") or {}).get(x), (int, float))]): sys.exit("musagetes: name in the configuration file first how much the reviewers may use, as `limits.review`: " + ", ".join(no))
            if what == "on":
                if not name or not re.fullmatch(r"[0-9a-f]{64}", hash_ or ""): sys.exit("musagetes: review on --name NAME, and on stdin the SHA-256 of the password, 64 letters 0-9a-f")
            if what and s.get("person") and not s["made"]: sys.exit("musagetes: what stands there is not the account for reviewers. Nothing was changed")
            if what in ("on", "off") and s.get("person") or what == "reset":
                if not s.get("person"): sys.exit("musagetes: there is no account for reviewers yet: review on")
            elif what == "off": sys.exit("musagetes: there is no account for reviewers")
            key = {"called": name, "password_hash": bytes.fromhex(hash_), "opened": True} if what == "on" else {}
            if what == "reset" or what == "on" and not s.get("person"):
                if not store.do(c, "pg_try_advisory_lock", 23): sys.exit("musagetes: somebody else is making one right now")
                for old in do("review_state")["left"]: store.forget(store.Who(old))
                do("review_put", fresh=new(wait), **key)                         # all of it, or the one before stays as it is
                for old in do("review_state")["left"]: store.forget(store.Who(old))
            elif what: do("review_put", **(key or {"opened": False}))
            s = do("review_state")
    except (store.Down, RuntimeError, OSError, psycopg.Error) as e: sys.exit(f"musagetes: {e}")
    if not s.get("person"): return print("There is no account for reviewers.")
    most = store.limit("review") or {}; used = zip(("min of speech in 30 days", "reports and questions in 30 days", "MB"), (s["sound"] / 480_000, s["sent"], s["bytes"] / 1_000_000), NAMES)
    print(f"The account for reviewers is {'open' if s['open'] else 'closed'}, name {s['name']}. Signed in: {s['logins']}. Used: " + ", ".join(f"{n:.0f} of {most.get(k, 0)} {u}" for u, n, k in used) + ".")
