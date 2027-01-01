"""Who may come in: a person in a browser, and an agent by the MCP address after its user has agreed (OAuth 2.1 with PKCE; the MCP authorization rules of 2026-07-28 and 2025-11-25).
Nothing here belongs to one vendor. `address` in the configuration file is where the service is reached; `sign_in` says who vouches for people:
nothing: the login that `tailscale serve` adds, one owner; "openid": any OpenID provider; "code": a one-time code from `musagetes invite` or from a browser that is signed in already."""
import base64, functools, hashlib, hmac, html, http.client, ipaddress, json, math, os, re, secrets, socket, ssl, subprocess, sys, tempfile, threading, time, urllib.parse, urllib.request
from pathlib import Path
import counts, front, store, words
from config import config, fault, now
from words import say

def settings():
    try: c = config()
    except RuntimeError: c = {}
    a = (c.get("address") or "").rstrip("/"); return {"address": a, "proxies": c.get("proxies", 1), "with": (c.get("sign_in") or {}).get("with") or "tailscale", **{k: v for k, v in (c.get("sign_in") or {}).items() if k != "with"}, "documents": c.get("client_documents", True)}
def address(): return settings()["address"]
def log(*a): print(now(), *a, file=sys.stderr, flush=True)
def onward(to):
    """Where somebody goes who has just signed in. `to` is a path of ours, never an address."""
    return front.places()[not re.match(r"/connect(ions)?(\?|$)", to)] + to if front.split() else to
def b64(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()
def raw(t): return base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))
def signed(what, v, seconds=None):
    """A value that comes back to us through somebody else's hands. what: what it is for, so that one cannot stand in for another."""
    b = b64(json.dumps([v, seconds and int(time.time()) + seconds], ensure_ascii=False, separators=(",", ":")).encode()); return b + "." + b64(hmac.digest(store.seal_key(), f"{what} {b}".encode(), "sha256"))
def opened(what, t):
    try:
        b, _, m = str(t).partition(".")
        if not hmac.compare_digest(raw(m), hmac.digest(store.seal_key(), f"{what} {b}".encode(), "sha256")): return None
        v, end = json.loads(raw(b)); return v if end is None or time.time() < end else None
    except (ValueError, TypeError): return None

# ---------- too many tries ----------
class Often:
    """So many in so many seconds for one key, in this process."""
    def __init__(self, n, seconds): self.n, self.s, self.at, self.lock = n, seconds, {}, threading.Lock()
    def __call__(self, key):
        with self.lock:
            t = time.monotonic()
            if len(self.at) > 10000: self.at = {k: v for k, v in self.at.items() if v[-1] > t - self.s}
            a = [x for x in self.at.get(key, ()) if x > t - self.s]; ok = len(a) < self.n; self.at[key] = [*a, t] if ok else a or [t]; return ok
tries, fetches, calls, often = Often(10, 600), Often(30, 60), Often(60, 60), Often(300, 60); newcomers, crowd = Often(5, 3600), Often(200, 86400); exports = Often(5, 86400)
HELD = {}
def hold(person, n, most=20, lock=threading.Lock()):
    """Calls of one person that are kept open. False: no more of them."""
    with lock:
        k = HELD.get(person, 0) + n
        if k > most: return False
        HELD[person] = k; k or HELD.pop(person); return True

# ---------- the agent's program: what it calls itself and where it may be answered ----------
LOCAL = ("localhost", "127.0.0.1", "[::1]")
def place(uri):
    """(its place without the port, whether it is on the user's own computer); None: nobody is answered there."""
    try: u = urllib.parse.urlsplit(uri); host = u.netloc.rpartition(":")[0] if u.port else u.netloc.rstrip(":")
    except (ValueError, TypeError, AttributeError): return None
    if len(uri) > 1000 or u.fragment or "@" in u.netloc or re.search(r"[\s\\\x00-\x1f\x7f]", uri): return None
    if u.scheme == "http" and host in LOCAL: return (u.path, u.query), True
    return (uri, False) if u.scheme == "https" and u.hostname else None
def may(uri, known):
    """Letter by letter as it was registered. Only the port of the user's own computer is free, for the agent takes any that is open."""
    p = place(uri); return bool(p) and (uri in known or p[1] and any((k := place(x)) and k[1] and k[0] == p[0] for x in known))
def hosts(i):
    """Where the program with this id is at home: the host of its page, or those it may be answered at. It fetches nothing."""
    v = opened("client", i); return {urllib.parse.urlsplit(u).hostname for u in (v[1] if v else [i or ""])}
def register(q):
    """RFC 7591 without a table: the id holds what was registered, signed by us."""
    uris = q.get("redirect_uris")
    if not isinstance(uris, list) or not 0 < len(uris) <= 10 or not all(isinstance(u, str) and place(u) for u in uris): raise ValueError("invalid_redirect_uri")
    name = store.rules.line(q.get("client_name") or "MCP", 60); return {"client_id": signed("client", [name, uris]), "client_name": name, "redirect_uris": uris, "token_endpoint_auth_method": "none", "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"], "client_id_issued_at": int(time.time())}
def public(host):
    """An address of this name that lies in the open internet. Nobody makes us call into our own network."""
    for *_, a in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(a[0]); ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip.is_global and not ip.is_multicast: return str(ip)
    raise ValueError("not a public address")
class Answered(OSError): """There is a site, and it gave something else than the page."""
def document(url):
    """The page by which a client says who it is: over https, from a public address, no redirect, small and quick."""
    u = urllib.parse.urlsplit(url); ip = public(u.hostname); c = http.client.HTTPSConnection(u.hostname, 443, timeout=5)
    c.sock = ssl.create_default_context().wrap_socket(socket.create_connection((ip, 443), 5), server_hostname=u.hostname)       # the address that was looked at is the one that is called
    try:
        c.request("GET", u.path + ("?" + u.query if u.query else ""), headers={"Accept": "application/json", "User-Agent": "Musagetes"}); r = c.getresponse()
        if r.status != 200: raise Answered(r.status)
        b = r.read(65537)
        if len(b) > 65536: raise ValueError("no client document")
        return json.loads(b)
    finally: c.close()
KNOWN = {}
def client(i):
    """(name, the addresses it may be answered at, the host that vouches for the name or None), or None."""
    if (v := opened("client", i)): return v[0], v[1], None
    try: u = urllib.parse.urlsplit(i); fine = len(i) < 500 and u.scheme == "https" and u.hostname and u.port in (None, 443) and "@" not in u.netloc and len(u.path) > 1 and not u.fragment and "/." not in u.path and not re.search(r"[\s\\]", i)
    except (ValueError, TypeError): return None
    if not fine: return None
    if not settings()["documents"]: raise Wrong(say("这里不去取程序的说明页。请在 agent 里重新连接。"))
    if (k := KNOWN.get(i)) and k[0] > time.time(): return k[1]
    if not fetches(""): raise Wrong(say("连不上，过一会再试"))
    try:
        d = document(i); uris = d["redirect_uris"]
        if d["client_id"] != i or not isinstance(uris, list) or not 0 < len(uris) <= 50 or not all(isinstance(x, str) for x in uris): raise ValueError
        got = store.rules.line(d.get("client_name") or u.hostname, 60), uris, u.hostname
    except (OSError, http.client.HTTPException) as e:
        host = re.sub(r"[^\w.:-]", "?", u.hostname); print(now(), "the page of a client could not be fetched:", host, fault(e), *([e.args[0]] if isinstance(e, Answered) else ["- a network that lets nothing out needs client_documents: false"]), file=sys.stderr, flush=True)
        raise Wrong(say("取不到 {0} 上的程序说明页：那边回答 {1}。", host, e.args[0]) if isinstance(e, Answered) else say("取不到 {0} 上的程序说明页，这个服务可能连不到外网。", host))
    except (ValueError, KeyError, TypeError, AttributeError): return None
    if len(KNOWN) > 500: KNOWN.clear()
    KNOWN[i] = time.time() + 3600, got; return got

# ---------- what the service says about itself ----------
def about(path):
    a = address()
    if path in (".well-known/oauth-protected-resource", ".well-known/oauth-protected-resource/mcp"): return {"resource": a + "/mcp", "authorization_servers": [a], "bearer_methods_supported": ["header"], "scopes_supported": ["inbox"], "resource_name": "Musagetes"}
    if path == ".well-known/oauth-authorization-server":
        return {"issuer": a, "authorization_endpoint": a + "/connect", "token_endpoint": a + "/token", "registration_endpoint": a + "/register", "revocation_endpoint": a + "/revoke", "revocation_endpoint_auth_methods_supported": ["none"], "response_types_supported": ["code"], "response_modes_supported": ["query"], "grant_types_supported": ["authorization_code", "refresh_token"],
                "code_challenge_methods_supported": ["S256"], "token_endpoint_auth_methods_supported": ["none"], "scopes_supported": ["inbox"], "client_id_metadata_document_supported": settings()["documents"], "authorization_response_iss_parameter_supported": True}
class Wrong(Exception):
    """Nobody may be sent back with this: who asks, or where the answer goes, is not known."""
class Changed(Exception):
    """What they chose is not what they were shown any more. With what was asked: they choose again."""
def back(q, **kw): u = q["redirect_uri"]; return u + ("&" if "?" in u else "?") + urllib.parse.urlencode({**kw, **({"state": q["state"]} if q.get("state") else {}), "iss": address()})
def wanted(q):
    """What the agent's program asks for. Gives (name, who vouches for it); an error that it may hear is the address to go to."""
    c = client(q.get("client_id"))
    if not c: raise Wrong(say("不认识这个程序。请在 agent 里重新连接。"))
    if not may(q.get("redirect_uri") or "", c[1]): raise Wrong(say("这个程序要的回信地址没有登记过，已停下。"))
    no = "unsupported_response_type" if q.get("response_type") != "code" else "invalid_request" if q.get("code_challenge_method") != "S256" or not re.fullmatch(r"[\w-]{43}", q.get("code_challenge") or "") else "invalid_target" if (q.get("resource") or address() + "/mcp").rstrip("/") not in (address(), address() + "/mcp") else None
    return c, no and back(q, error=no)
def agree(who, q, name, renews=None, then=None):
    c, no = wanted(q)
    if no: return no
    return back(q, code=store.give_code(who, {"client": q["client_id"], "redirect": q["redirect_uri"], "challenge": q["code_challenge"], "name": store.rules.line(name, 60) or c[0], "renews": renews, "then": then, "tongue": words.tongue()}))
def token(q):
    """(status, reply)"""
    if (q.get("resource") or address() + "/mcp").rstrip("/") not in (address(), address() + "/mcp"): return 400, {"error": "invalid_target"}
    if q.get("grant_type") == "authorization_code":
        v = q.get("code_verifier") or ""
        k = re.fullmatch(r"[\w.~-]{43,128}", v) and store.keys("trade_code", (q.get("code") or "").encode(), q.get("client_id") or "", q.get("redirect_uri") or "", b64(hashlib.sha256(v.encode()).digest()))
    elif q.get("grant_type") == "refresh_token": k = store.keys("renew_keys", (q.get("refresh_token") or "").encode(), q.get("client_id") or "")
    else: return 400, {"error": "unsupported_grant_type"}
    return (200, {"access_token": k[0], "token_type": "Bearer", "expires_in": 3600, "refresh_token": k[1], "scope": "inbox"}) if k else (400, {"error": "invalid_grant"})

def revoke(q):
    """It needs its keys no more. The answer is the same for a key that nobody knows (RFC 7009, 2.2)."""
    if not q.get("token"): return 400, {"error": "invalid_request"}
    store.sign_out(q["token"].encode(), q.get("client_id") or ""); return 200, {}

# ---------- an OpenID provider vouches for a person ----------
class Stay(urllib.request.HTTPRedirectHandler): redirect_request = lambda *a: None
def fetch(url, form=None):
    if not url.startswith("https://") and urllib.parse.urlsplit(url).hostname not in ("127.0.0.1", "localhost"): raise ValueError("the provider is not reached over https")
    with urllib.request.build_opener(Stay).open(urllib.request.Request(url, form and urllib.parse.urlencode(form).encode(), {"Accept": "application/json"}), timeout=10) as r: return json.loads(r.read(1 << 20))
@functools.lru_cache(4)
def provider(issuer, hour):
    d = fetch(issuer.rstrip("/") + "/.well-known/openid-configuration")
    if d["issuer"] != issuer: raise ValueError("the provider calls itself something else")
    return d
def aside(v): return b64(hashlib.sha256(b"aside " + v.encode()).digest())        # what the account service has to be shown: the provider only ever sees its hash
def seen(v): return hashlib.sha256(aside(v).encode()).hexdigest()
def leave_for(next_):
    """(where the person proves who they are, what the browser keeps meanwhile)"""
    s = settings(); d = provider(s["issuer"], int(time.time() // 3600)); state, v = secrets.token_urlsafe(32), secrets.token_urlsafe(32); nonce = seen(v)
    return d["authorization_endpoint"] + "?" + urllib.parse.urlencode({"response_type": "code", "client_id": s["client_id"], "redirect_uri": address() + "/signed-in", "scope": "openid email profile", "state": state, "nonce": nonce,
        "code_challenge": b64(hashlib.sha256(v.encode()).digest()), "code_challenge_method": "S256", "prompt": "select_account"}), signed("away", [state, nonce, v, next_], 600)
def come_back(q, kept, ip=""):
    """(person, where they wanted to go). The identity comes straight from the provider over https, which is what vouches for it (OpenID Connect Core 3.1.3.7, point 6)."""
    k = opened("away", kept); s = settings()
    if not k or not hmac.compare_digest(k[0].encode(), str(q.get("state")).encode()) or not q.get("code"): raise PermissionError(say("登录没有完成，请再试一次。"))
    d = provider(s["issuer"], int(time.time() // 3600)); secret = subprocess.run(["bash", "-c", s["client_secret_command"]], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL).stdout.strip()
    t = fetch(d["token_endpoint"], {"grant_type": "authorization_code", "code": q["code"], "redirect_uri": address() + "/signed-in", "client_id": s["client_id"], "client_secret": secret, "code_verifier": k[2]}); given, t = t, t["id_token"]; c = json.loads(raw(t.split(".")[1])); aud = c.get("aud")
    if c.get("iss") != d["issuer"] or s["client_id"] not in (aud if isinstance(aud, list) else [aud]) or isinstance(aud, list) and len(aud) > 1 and c.get("azp") != s["client_id"] or c.get("exp", 0) < time.time() - 60 or c.get("nonce") != k[1] or not c.get("sub"): raise PermissionError(say("登录没有完成，请再试一次。"))
    mail = str(c.get("email") or "").lower() if c.get("email_verified") in (True, "true") else ""; join = s.get("join") or []       # the mail address says who may join, never who somebody is: it can change hands
    who = c["iss"], str(c["sub"]), store.rules.line(c.get("name") or "?", 60)
    def known(p):                                                                # by our other tables too. Without a mail address that is verified that service would write to it; the nonce of a version before cannot be shown there
        if s.get("auth") and d["issuer"] == "https://accounts.google.com" and mail and k[1] == seen(k[2]): beside(shared, p, given, k)
        return p, k[3]
    if p := store.joined(*who, False): return known(p)
    if not mail: raise PermissionError(say("这个账号的邮箱还没有验证，验证后再来。"))
    if join == "anyone":
        if not newcomers(ip) or not crowd(""): raise PermissionError(say("刚才注册的人太多了，过一会再来。"))
    elif not any(j.lower() == mail or j.startswith("@") and mail.endswith(j.lower()) for j in join if isinstance(j, str)): raise PermissionError(say("这个账号还没有被邀请。"))
    return known(store.joined(*who, True))
def beside(what, *a):
    try: threading.Thread(target=what, args=a, daemon=True).start()
    except RuntimeError as e: log("no room for", what.__name__, fault(e))
def shared(person, given, k):
    """The number under which the account service of this product knows them, for the tables that our products have in common. It says nothing about who may come in: they are in already, nobody waits for this, and when it goes wrong the next sign-in asks again."""
    def ask(path, body, **more):
        with urllib.request.build_opener(Stay).open(urllib.request.Request(url + "/auth/v1/" + path, json.dumps(body).encode(), {"Content-Type": "application/json", "apikey": key, **more}), timeout=5) as r: return r.read(1 << 20)
    try:
        a = settings()["auth"]; url, key = a["url"].rstrip("/"), a["key"]
        if not url.startswith("https://") and urllib.parse.urlsplit(url).hostname not in ("127.0.0.1", "localhost"): raise ValueError("the account service is not reached over https")
        if not store.ask_auth(person): return
        d = json.loads(ask("token?grant_type=id_token", {"provider": "google", "id_token": given["id_token"], "nonce": aside(k[2]), **({"access_token": given["access_token"]} if given.get("access_token") else {})}))
        try: store.keep_auth_user(person, d["user"]["id"]) or log("the account service: that number is not theirs alone, or not the one they have")
        finally: ask("logout?scope=local", {}, Authorization="Bearer " + d["access_token"])          # we have a sign-in of our own
    except Exception as e: log("the account service:", getattr(e, "code", ""), fault(e))
def uncapped():
    """What has to be limited before anybody at all may come in: whoever runs the service pays for all of them. What belongs to who pays is looked at whoever may come in."""
    try: store.limit("paid")
    except AttributeError: return ["limits"]                                   # something else than names with numbers
    s = settings(); free = s["with"] == "openid" and s.get("join") == "anyone"; paid = store.limit("paid"); names = "speech_minutes", "speech_minutes_a_day_for_all", "storage_mb", "reports"
    def wrong(of, must, at=""): return [at + x for x in names if (x in must or of(x) is not None) and (isinstance(of(x), bool) or not isinstance(of(x), (int, float)) or not 0 <= of(x) < math.inf)]          # the others may be left out: then there is no limit
    return (wrong(store.limit, names[:3]) if free else []) + ([] if paid is None else wrong(paid.get, names[:1], "paid.") if isinstance(paid, dict) else ["paid"])

def invite(name):
    """For whoever runs the service, on its own computer."""
    if not address(): raise SystemExit("musagetes: name the `address` of the service in the configuration file first")
    p = store.joined("invited", name, store.rules.line(name, 60), True); return f"{address()}/sign-in?code={store.invite(store.Who(p), 1440)}"

def key(name, agent, to, days=None, end=False):
    """For whoever runs the service, on its own computer: a key by which one agent of somebody who was invited comes in, without a browser. to: the file it is written into, which only they can read, or - for a pipe."""
    def no(why): raise SystemExit("musagetes: " + why)
    p, line = store.joined("invited", name, "", False), store.rules.line(agent, 60)
    if not p: no(f"nobody came by `musagetes invite {name}`")
    if not line or line != agent: no("the agent needs a name" + (f" that can stand as it is, like: {line}" if line else ""))
    who = store.Who(p)
    if end: return store.end_key(who, agent) or no(f"{name} has no key called {agent}")
    if days is not None and not 0 < days < 3651: no("--days is a number from 1 to 3650")
    new = secrets.token_urlsafe(32)
    def give(hand):
        try: store.give_key(who, agent, new, days, hand)
        except store.rules.Changed: no(f"{name} has signed {agent} in with a browser. Take another name, or end it at {address()}/connections")
    if to == "-":
        if sys.stdout.isatty(): no("the key would stand on the screen: lead it into a file")
        return give(lambda: print(new, flush=True))
    f = Path(to).expanduser()
    if f.is_dir(): no(f"{f} is a folder")
    f.parent.mkdir(parents=True, exist_ok=True, mode=0o700); there = []
    def hand():                                                                 # nobody else can read it, and there is never half of one
        d, t = tempfile.mkstemp(dir=f.parent)
        try:
            with open(d, "wb") as o: o.write(new.encode() + b"\n")
            os.replace(t, f)
        except BaseException: os.unlink(t); raise
        there.append(1)
    try: give(hand)
    except Exception as e:                                                      # nothing is put back: by now another call may have laid its key there, and the database may have taken this one after all
        if there: no(f"the database did not confirm the key in {f}. Do the same once more ({fault(e)})")
        raise
    print(f)

# ---------- the few pages of its own ----------
PAGE = """<!doctype html><html lang="%lang"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="color-scheme" content="light dark"><title>Musagetes</title>
<link rel="icon" href="/icon.png"><link rel="apple-touch-icon" href="/icon.png"><link rel="manifest" href="/manifest.webmanifest">
<style>:root{--bg:#fff;--ink:#141414;--soft:#6b6b6b;--line:#dcdcdc;--fill:#f1f1f1;--g:#fff;--edge:#747775}@media(prefers-color-scheme:dark){:root{--bg:#141414;--ink:#f3f3f3;--soft:#a5a5a5;--line:#3a3a3a;--fill:#242424;--g:#131314;--edge:#8e918f}}
*{box-sizing:border-box}body{margin:0;min-height:100dvh;display:grid;place-items:center;padding:24px max(20px,env(safe-area-inset-left));background:var(--bg);color:var(--ink);font:17px/1.5 -apple-system,system-ui,sans-serif}
main{width:min(100%,380px);display:grid;gap:14px}h1{font-size:24px;line-height:1.3;margin:0 0 6px;letter-spacing:-.02em;overflow-wrap:anywhere}p{margin:0;color:var(--soft);overflow-wrap:anywhere}
input[type=text],input[type=password]{width:100%;height:50px;border:1px solid var(--line);border-radius:12px;padding:0 14px;font:inherit;color:inherit;background:transparent}input:focus-visible,button:focus-visible,a:focus-visible,summary:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
button,.button{display:grid;place-items:center;width:100%;min-height:50px;border:0;border-radius:25px;font:inherit;font-weight:600;line-height:1.2;color:var(--bg);background:var(--ink);text-decoration:none;cursor:pointer}.second{color:var(--ink);background:var(--fill)}
.to{text-align:center;font-size:14px}a.link,button.link,summary.link{display:grid;place-items:center;min-height:44px;color:var(--soft);background:none;font-weight:400}summary{list-style:none;cursor:pointer}summary::-webkit-details-marker{display:none}form{display:grid;gap:14px;margin:0}label{display:flex;gap:10px;align-items:center;min-height:44px}label input{width:20px;height:20px;accent-color:var(--ink);flex:none}.google{background:var(--g);border:1px solid var(--edge)}ul{margin:0;padding:0;list-style:none;border-block:1px solid var(--line)}li{padding:13px 0}li+li{border-top:1px solid var(--line)}.code{font:600 28px/1.4 ui-monospace,Menlo,monospace;letter-spacing:.08em;color:var(--ink)}</style><main>%s</main></html>"""
E = lambda t: html.escape(str(t), quote=True)
def fields(q): return "".join(f'<input type="hidden" name="{E(k)}" value="{E(v)}">' for k, v in q.items())
def page(body): return (PAGE.replace('<link rel="manifest" href="/manifest.webmanifest">', "") if front.split() else PAGE).replace("%lang", "zh-Hans" if words.tongue() == "zh" else "en").replace("%s", body)      # what is put on the Home Screen is the app, where it lies
def stop_page(text): return page(f'<h1>{E(text)}</h1><a class="button second" href="{E(onward("/"))}">{say("回到首页")}</a>')
GOOGLE = '<svg viewBox="0 0 48 48" width="24" height="24" aria-hidden="true"><path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/><path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/><path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/><path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/></svg>'
def anybody(): s = settings(); return s["with"] == "openid" and s.get("join") == "anyone"
def sign_in_page(next_, wrong="", code=None, reviewer=None):
    """reviewer: the name that was tried at the bottom of the page. Where anybody may come in with an account they have, that is all there is. code: from a link, or None; a link still opens such a service too."""
    s = settings(); at = str(config().get("site") or "").rstrip("/"); b = "<h1>Musagetes</h1>" + (f'<p role="alert">{E(wrong)}</p>' if wrong else "")
    if s["with"] == "openid":
        name = say("用 {0} 登录或注册" if anybody() else "用 {0} 登录", E(s.get("name") or urllib.parse.urlsplit(s["issuer"]).hostname)); google = s.get("name") == "Google"
        b += f'<a class="button{" google" if google else ""}" href="/leave?{E(urllib.parse.urlencode({"next": next_}))}"' + (f' aria-label="{name}">{GOOGLE}</a>' if google else f">{name}</a>")
    if code is not None or not anybody():
        b += f'<form method="post" action="/enter"><input type="hidden" name="next" value="{E(next_)}"><input type="text" name="code" aria-label="{say("登录码")}" placeholder="{say("登录码")}" value="{E(code or "")}" autocomplete="one-time-code" autocapitalize="characters" spellcheck="false" required><button{" class=second" if s["with"] == "openid" else ""}>{say("进入")}</button></form>'
    return page(b + (f'<a class="link" href="{E(at)}/privacy">{say("隐私说明")}</a>' if at else "") + for_reviewers(next_, reviewer) + (f'<p class="to">{counts.SAID[words.tongue()]}</p>' if counts.section().get("notice") else ""))
def for_reviewers(next_, name):
    """Almost the last line of the page, and only while that account is open. The directories of plugins refuse a sign-in that needs a code or an account elsewhere."""
    try:
        if not store.review_open(): return ""
    except store.Down: return ""
    field = lambda n, kind, of, more: f'<input type="{kind}" name="{n}" aria-label="{of}" placeholder="{of}" autocapitalize="none" spellcheck="false" required {more}>'
    return (f'<details{" open" if name is not None else ""}><summary class="link to">{say("审核员登录")}</summary><form method="post" action="/review"><input type="hidden" name="next" value="{E(next_)}">'
        + field("name", "text", say("用户名"), f'autocomplete="username" value="{E(name or "")}"') + field("password", "password", say("密码"), 'autocomplete="current-password"') + f'<button class="second">{say("登录")}</button></form></details>')
def taking(who): return signed("take", [who.person, who.device], 86400)          # the button is for whoever sees it: another tab may have signed in somebody else since
def connections_page(who, cs, code=None, wrong="", stays=False):
    """Who may come in. A code brings in one more phone or browser, also an app on the Home Screen, which does not share the browser's cookies. stays: this account is not theirs to delete."""
    mine = E(taking(who)) if any("board" in c for c in cs) else ""
    row = lambda c: f'<form method="post" class="row">{f"""<input type="hidden" name="proof" value="{mine}">""" if "board" in c else ""}<span>{E(c["name"])}<br><small>{say("这台") if c["this"] else c["since"][:10]}</small></span>{hears(c, True)}<button class="second" name="end" value="{E(c["id"])}">{say("退出" if c["this"] else "断开")}</button></form>'
    return page("<style>.row{display:flex;align-items:center;gap:10px}.row>span{flex:1;min-width:0;overflow-wrap:anywhere}.row button{width:auto;min-height:44px;padding:0 18px}.row .sw{display:flex;align-items:center;gap:8px;flex:none;padding:0 2px;background:none;color:var(--soft);font-weight:400;font-size:14px;white-space:nowrap}.sw i{width:38px;height:23px;border-radius:12px;background:var(--line);position:relative;transition:background-color .2s}.sw i::after{content:'';position:absolute;left:2px;top:2px;width:19px;height:19px;border-radius:50%;background:#fff;box-shadow:0 1px 3px #0003;transition:transform .2s}.sw[aria-checked=true] i{background:var(--ink)}.sw[aria-checked=true] i::after{transform:translateX(15px);background:var(--bg)}@media(prefers-reduced-motion:reduce){.sw *,.sw i::after{transition:none}}small{color:var(--soft)}</style><h1>" + say("连接") + "</h1>" + (f'<p role="alert">{E(wrong)}</p>' if wrong else "") + "".join(map(row, cs))
        + (f'<p>{say("在新设备上打开 {0}，十分钟内输入", E(front.places()[1]))}</p><p class="code">{E("-".join(code[i:i + 4] for i in range(0, len(code), 4)))}</p>' if code else "" if anybody() else f'<form method="post"><button name="do" value="code">{say("添加手机或浏览器")}</button></form>') + '<a class="button second" href="' + E(onward("/")) + f'">{say("完成")}</a>'
        + (f'<a class="link" href="{E(front.home())}/">{say("主页")}</a>' if front.home() else "")
        + f'<form method="post"><input type="hidden" name="proof" value="{E(taking(who))}"><button class="link" name="do" value="export">{say("下载全部内容")}</button></form>'
        + (f'<form method="post"><button class="link" name="do" value="delete">{say("删除账号")}</button></form>' if settings()["with"] != "tailscale" and not stays else ""))
def forget_page(who, person, late=False):
    """Asked once more. The proof ties the tap to this person and this sign-in: another tab may have signed in somebody else meanwhile."""
    return page(f'<h1>{say("删除账号？")}</h1><p>{E(person)}</p>{"<p role=alert>" + say("这一页过期了，请再确认一次。") + "</p>" if late else ""}<p>{say("问卷、报告、录音和答复全部删掉，找不回来。")}</p><form method="post" action="/connections"><input type="hidden" name="proof" value="{E(signed("forget", [who.person, who.device], 300))}"><button name="do" value="forget">{say("全部删除")}</button></form><form method="post" action="/connections"><input type="hidden" name="proof" value="{E(taking(who))}"><button class="second" name="do" value="export">{say("先下载全部内容")}</button></form><a class="button second" href="/connections">{say("取消")}</a>')
def hears(c, plain=False):
    """The switch of a computer: whether its sessions hear what is said to all, and write on the board."""
    if "board" not in c: return ""
    return f'<button{"" if plain else ' form="go" data-how="stay"'} class="sw" name="do" value="{"unboard" if c["board"] else "board"} {E(c["id"])}" role="switch" aria-checked="{"true" if c["board"] else "false"}" aria-label="{E(say("接任务"))}: {E(c["name"])}">{say("接任务")}<i aria-hidden="true"></i></button>'
ASKED = ("client_id", "redirect_uri", "response_type", "code_challenge", "code_challenge_method", "state", "resource", "scope")
def ago(m): return say("刚刚") if m < 1 else say("{0} 分钟前", m) if m < 60 else say("{0} 小时前", m // 60) if m < 1440 else say("{0} 天前", m // 1440)
def told_apart(old):
    """[(which, how it is with it)] for the agents it may be: none looks like another."""
    how = lambda x: " · ".join([say("已断开" if x["ended"] else "已连接"), *([say("最近：{0}，{1}", store.rules.line(x["title"], 60), ago(x["asked"]))] if x["title"] else []), say("{0}连上", ago(x["since"]))]); ls = [(x, how(x)) for x in old]; seen = [(x["name"], h) for x, h in ls]
    return [(x, h + (" · " + say("编号 {0}", x["id"][:8]) if seen.count((x["name"], h)) > 1 else "")) for x, h in ls]
def agree_page(who, q, person, changed=False):
    """The person sees who asks and where the key goes. The name is the program's own claim, so the place stands beside it."""
    c, no = wanted(q)
    if no: return None, no
    q = {k: q[k] for k in ASKED if q.get(k)}; host = urllib.parse.urlsplit(q["redirect_uri"]).hostname; old = sorted(store.may_renew(who), key=lambda x: x["name"].split(" · ")[0] != c[0])          # the same program first; none is left out
    pick = "".join(f'<label><input type="radio" name="renews" value="{E(x["id"])}"><span>{E(x["name"])}<br><small>{E(how)}</small></span></label>' for x, how in told_apart(old))
    return page(f'<style>small{{color:var(--soft)}}label span{{overflow-wrap:anywhere;min-width:0}}</style><h1>{say("允许 {0} 连接？", E(c[0]))}</h1>{"<p role=alert>" + say("连接刚刚变过，请再选一次。") + "</p>" if changed else ""}<p>{E(person)}</p><ul><li>{say("给你发问卷和报告")}</li><li>{say("只看得到你对这些的答复")}</li></ul><form method="post" action="/connect">{fields(q)}<input type="hidden" name="proof" value="{E(signed("agree", [who.person, who.device, q, {x["id"]: x["state"] for x in old}], 900))}">'
        + (f'<label><input type="radio" name="renews" value="" checked>{say("新的电脑")}</label>{pick}' if old else "") + f'<button name="do" value="yes">{say("允许")}</button><button name="do" value="no" class="second">{say("取消")}</button></form>'
        f'<p class="to">{say("允许后回到这台电脑") if place(q["redirect_uri"])[1] else say("允许后回到 {0}", E(host))}{" · " + E(c[2]) if c[2] and c[2] != host else ""}</p>'), None
def agreed(who, q):
    """Where the browser goes after the tap. The proof ties the tap to the page this browser was shown, letter by letter, and to the connections it listed as they were then."""
    asked = {k: q[k] for k in ASKED if q.get(k)}
    shown = opened("agree", q.get("proof"))
    if not isinstance(shown, list) or len(shown) != 4 or shown[:3] != [who.person, who.device, asked]: raise Wrong(say("这一页过期了。请在 agent 里重新连接。"))
    if q.get("do") != "yes": _, no = wanted(asked); return no or back(asked, error="access_denied")
    i = q.get("renews") or None; then = shown[3].get(i)
    if i and not then: raise Wrong(say("那个连接已经不在了。"))
    if i and then != {x["id"]: x["state"] for x in store.may_renew(who)}.get(i): raise Changed(asked)
    return agree(who, asked, q.get("name") or "", i, then)
