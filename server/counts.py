"""What PostHog is told of how Musagetes is used, and where. Without `posthog` in the configuration nothing of it exists: no script in any page, no address in their rules, not a word in the privacy page.
  "posthog": { "key_command": "echo phc_…", "at": "https://us.i.posthog.com", "steps": true, "notice": "<id of an announcement>" }
The key is no secret: it stands in the page, and with it something can be written there and nothing read.
With neither `steps` nor `notice` it is the home page alone. `steps`: the first steps of an account are counted, by the service. `notice` names what `musagetes announce` told everybody of it: from then on the app is recorded too, for who came two hours after it or has opened it."""
import collections, json, queue, re, subprocess, sys, threading, time, urllib.request
from config import config, fault, now
class Wrong(RuntimeError): """The section is there, and cannot be used as it is."""
Project = collections.namedtuple("Project", "key at notice steps")
def section():
    """What stands there, or nothing. Anything but an object is no section: only the home page says so (project), for no sign-in and no request may fail by it."""
    try: c = config().get("posthog")
    except RuntimeError: return {}
    return c if isinstance(c, dict) else {}
def steps():
    """Are the first steps of an account counted? Where the app is recorded they are."""
    return section().get("steps") is True or bool(section().get("notice"))
def project():
    """The key of the project, the address that takes what is sent, the announcement, and whether steps are counted; or None."""
    try: c = config().get("posthog")
    except RuntimeError: return None
    if not c: return None
    if not isinstance(c, dict): raise Wrong("posthog: put an object there, { \"key_command\": …, \"at\": … }")
    at = str(c.get("at") or "").rstrip("/"); r = subprocess.run(["bash", "-c", str(c.get("key_command") or "false")], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL); key = r.stdout.strip()
    if not re.fullmatch(r"https://[\w.-]+|http://localhost:\d+", at): raise Wrong("posthog: name `at`, the address that takes what is sent, https://us.i.posthog.com for example")
    if r.returncode or not re.fullmatch(r"phc_\w+", key): raise Wrong("posthog: `key_command` gives no key of a project, phc_…")
    return Project(key, at, str(c.get("notice") or ""), steps())

# ---------- the first steps of an account ----------
STEPS = "signed up", "connected an agent", "received something", "answered it", "spoke over a report"
WAITING = queue.Queue(1000); SEEN = set(); _one = threading.Lock(); _thread = None
def step(person, what):
    """Said wherever it may have been the first time. It costs the request nothing and never fails: a thread of its own looks whether it was, and tells. When a thousand wait, the next ones are lost."""
    global _thread
    try:
        if (person, what) in SEEN or not steps(): return
        WAITING.put_nowait((str(person), what)); len(SEEN) > 50_000 and SEEN.clear(); SEEN.add((person, what))
        with _one:
            if not _thread or not _thread.is_alive(): _thread = threading.Thread(target=run, daemon=True); _thread.start()
    except Exception: pass
def run():
    while True:
        person, what = WAITING.get()
        try: (to := project()) and steps() and tell(to, person, what)          # it can have been taken out since they waited, and while the key was fetched
        except Exception as e: print(now(), "not counted:", fault(e), file=sys.stderr, flush=True)          # neither whom nor what
        finally: WAITING.task_done()
def tell(to, person, what):
    """Written down before it is sent: what does not arrive is lost, and nothing is told twice."""
    import store
    if n := store.first_time(store.Who(person), what): post(to.at + "/i/v0/e/", event(to.key, n, what))
def event(key, number, what):
    """All that leaves here of an account. $process_person_profile: PostHog makes no person of it."""
    assert what in STEPS; return {"api_key": key, "event": what, "distinct_id": str(number), "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "properties": {"$process_person_profile": False, "$geoip_disable": True}}
def post(url, body):
    with urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", "User-Agent": "Musagetes"}), timeout=5) as r: r.read(1000)
# Below the button to sign in. It is not in words.js, because every page carries that, also where nothing is recorded.
SAID = {"zh": "我们会录下应用怎么用，所有的字都遮住。", "en": "We record how the app is used, with all text hidden."}
def filmed(who):
    """May this browser record how the app is used?"""
    import store
    return bool(i := section().get("notice")) and store.filmed(who, str(i))
