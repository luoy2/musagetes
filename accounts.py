"""Who may come in: a person in a browser, and an agent by the MCP address after its user has agreed (OAuth 2.1 with PKCE; the MCP authorization rules of 2026-07-28 and 2025-11-25).
Nothing here belongs to one vendor. `address` in the configuration file is where the service is reached; `sign_in` says who vouches for people:
nothing: the login that `tailscale serve` adds, one owner; "openid": any OpenID provider; "code": a one-time code from `musagetes invite` or from a browser that is signed in already."""
import base64, functools, hashlib, hmac, html, http.client, ipaddress, json, re, secrets, socket, ssl, subprocess, threading, time, urllib.parse, urllib.request
import front, store
from config import config

def settings():
    try: c = config()
    except RuntimeError: c = {}
    a = (c.get("address") or "").rstrip("/"); return {"address": a, "with": (c.get("sign_in") or {}).get("with") or "tailscale", **{k: v for k, v in (c.get("sign_in") or {}).items() if k != "with"}}
def address(): return settings()["address"]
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
tries, fetches, calls, often = Often(10, 600), Often(30, 60), Often(60, 60), Often(300, 60); newcomers, crowd = Often(5, 3600), Often(200, 86400)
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
def document(url):
    """The page by which a client says who it is: over https, from a public address, no redirect, small and quick."""
    u = urllib.parse.urlsplit(url); ip = public(u.hostname); c = http.client.HTTPSConnection(u.hostname, 443, timeout=5)
    c.sock = ssl.create_default_context().wrap_socket(socket.create_connection((ip, 443), 5), server_hostname=u.hostname)       # the address that was looked at is the one that is called
    try:
        c.request("GET", u.path + ("?" + u.query if u.query else ""), headers={"Accept": "application/json", "User-Agent": "Musagetes"}); r = c.getresponse(); b = r.read(65537)
        if r.status != 200 or len(b) > 65536: raise ValueError("no client document")
        return json.loads(b)
    finally: c.close()
KNOWN = {}
def client(i):
    """(name, the addresses it may be answered at, the host that vouches for the name or None), or None."""
    if (v := opened("client", i)): return v[0], v[1], None
    try: u = urllib.parse.urlsplit(i); fine = len(i) < 500 and u.scheme == "https" and u.hostname and u.port in (None, 443) and "@" not in u.netloc and len(u.path) > 1 and not u.fragment and "/." not in u.path and not re.search(r"[\s\\]", i)
    except (ValueError, TypeError): return None
    if not fine: return None
    if (k := KNOWN.get(i)) and k[0] > time.time(): return k[1]
    if not fetches(""): return None
    try:
        d = document(i); uris = d["redirect_uris"]
        if d["client_id"] != i or not isinstance(uris, list) or not 0 < len(uris) <= 50 or not all(isinstance(x, str) for x in uris): raise ValueError
        got = store.rules.line(d.get("client_name") or u.hostname, 60), uris, u.hostname
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException): return None
    if len(KNOWN) > 500: KNOWN.clear()
    KNOWN[i] = time.time() + 3600, got; return got

# ---------- what the service says about itself ----------
def about(path):
    a = address()
    if path in (".well-known/oauth-protected-resource", ".well-known/oauth-protected-resource/mcp"): return {"resource": a + "/mcp", "authorization_servers": [a], "bearer_methods_supported": ["header"], "scopes_supported": ["inbox"], "resource_name": "Musagetes"}
    if path == ".well-known/oauth-authorization-server":
        return {"issuer": a, "authorization_endpoint": a + "/connect", "token_endpoint": a + "/token", "registration_endpoint": a + "/register", "response_types_supported": ["code"], "response_modes_supported": ["query"], "grant_types_supported": ["authorization_code", "refresh_token"],
                "code_challenge_methods_supported": ["S256"], "token_endpoint_auth_methods_supported": ["none"], "scopes_supported": ["inbox"], "client_id_metadata_document_supported": True, "authorization_response_iss_parameter_supported": True}
class Wrong(Exception):
    """Nobody may be sent back with this: who asks, or where the answer goes, is not known."""
def back(q, **kw): u = q["redirect_uri"]; return u + ("&" if "?" in u else "?") + urllib.parse.urlencode({**kw, **({"state": q["state"]} if q.get("state") else {}), "iss": address()})
def wanted(q):
    """What the agent's program asks for. Gives (name, who vouches for it); an error that it may hear is the address to go to."""
    c = client(q.get("client_id"))
    if not c: raise Wrong("不认识这个程序。请在 agent 里重新连接。")
    if not may(q.get("redirect_uri") or "", c[1]): raise Wrong("这个程序要的回信地址没有登记过，已停下。")
    no = "unsupported_response_type" if q.get("response_type") != "code" else "invalid_request" if q.get("code_challenge_method") != "S256" or not re.fullmatch(r"[\w-]{43}", q.get("code_challenge") or "") else "invalid_target" if (q.get("resource") or address() + "/mcp").rstrip("/") not in (address(), address() + "/mcp") else None
    return c, no and back(q, error=no)
def agree(who, q, name, renews=None):
    c, no = wanted(q)
    if no: return no
    if renews and renews not in [x["id"] for x in store.connections(who) if x["kind"] == "computer"]: raise Wrong("那个连接已经不在了。")
    return back(q, code=store.give_code(who, {"client": q["client_id"], "redirect": q["redirect_uri"], "challenge": q["code_challenge"], "name": store.rules.line(name, 60) or c[0], "renews": renews}))
def token(q):
    """(status, reply)"""
    if (q.get("resource") or address() + "/mcp").rstrip("/") not in (address(), address() + "/mcp"): return 400, {"error": "invalid_target"}
    if q.get("grant_type") == "authorization_code":
        v = q.get("code_verifier") or ""
        k = re.fullmatch(r"[\w.~-]{43,128}", v) and store.keys("trade_code", (q.get("code") or "").encode(), q.get("client_id") or "", q.get("redirect_uri") or "", b64(hashlib.sha256(v.encode()).digest()))
    elif q.get("grant_type") == "refresh_token": k = store.keys("renew_keys", (q.get("refresh_token") or "").encode(), q.get("client_id") or "")
    else: return 400, {"error": "unsupported_grant_type"}
    return (200, {"access_token": k[0], "token_type": "Bearer", "expires_in": 3600, "refresh_token": k[1], "scope": "inbox"}) if k else (400, {"error": "invalid_grant"})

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
def leave_for(next_):
    """(where the person proves who they are, what the browser keeps meanwhile)"""
    s = settings(); d = provider(s["issuer"], int(time.time() // 3600)); state, nonce, v = (secrets.token_urlsafe(32) for _ in "abc")
    return d["authorization_endpoint"] + "?" + urllib.parse.urlencode({"response_type": "code", "client_id": s["client_id"], "redirect_uri": address() + "/signed-in", "scope": "openid email profile", "state": state, "nonce": nonce,
        "code_challenge": b64(hashlib.sha256(v.encode()).digest()), "code_challenge_method": "S256", "prompt": "select_account"}), signed("away", [state, nonce, v, next_], 600)
def come_back(q, kept, ip=""):
    """(person, where they wanted to go). The identity comes straight from the provider over https, which is what vouches for it (OpenID Connect Core 3.1.3.7, point 6)."""
    k = opened("away", kept); s = settings()
    if not k or not hmac.compare_digest(k[0].encode(), str(q.get("state")).encode()) or not q.get("code"): raise PermissionError("登录没有完成，请再试一次。")
    d = provider(s["issuer"], int(time.time() // 3600)); secret = subprocess.run(["bash", "-c", s["client_secret_command"]], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL).stdout.strip()
    t = fetch(d["token_endpoint"], {"grant_type": "authorization_code", "code": q["code"], "redirect_uri": address() + "/signed-in", "client_id": s["client_id"], "client_secret": secret, "code_verifier": k[2]})["id_token"]; c = json.loads(raw(t.split(".")[1])); aud = c.get("aud")
    if c.get("iss") != d["issuer"] or s["client_id"] not in (aud if isinstance(aud, list) else [aud]) or isinstance(aud, list) and len(aud) > 1 and c.get("azp") != s["client_id"] or c.get("exp", 0) < time.time() - 60 or c.get("nonce") != k[1] or not c.get("sub"): raise PermissionError("登录没有完成，请再试一次。")
    mail = str(c.get("email") or "").lower() if c.get("email_verified") in (True, "true") else ""; join = s.get("join") or []       # the mail address says who may join, never who somebody is: it can change hands
    who = c["iss"], str(c["sub"]), store.rules.line(c.get("name") or mail or "?", 60)
    if p := store.joined(*who, False): return p, k[3]
    if not mail: raise PermissionError("这个账号的邮箱还没有验证，验证后再来。")
    if join == "anyone":
        if not newcomers(ip) or not crowd(""): raise PermissionError("刚才注册的人太多了，过一会再来。")
    elif not any(j.lower() == mail or j.startswith("@") and mail.endswith(j.lower()) for j in join if isinstance(j, str)): raise PermissionError("这个账号还没有被邀请。")
    return store.joined(*who, True), k[3]
def uncapped():
    """What has to be limited before anybody at all may come in: whoever runs the service pays for all of them."""
    s = settings(); return [x for x in ("speech_minutes", "speech_minutes_a_day_for_all", "reports", "storage_mb") if not isinstance(store.limit(x), (int, float))] if s["with"] == "openid" and s.get("join") == "anyone" else []

def invite(name):
    """For whoever runs the service, on its own computer."""
    if not address(): raise SystemExit("musagetes: name the `address` of the service in the configuration file first")
    p = store.joined("invited", name, store.rules.line(name, 60), True); return f"{address()}/sign-in?code={store.invite(store.Who(p), 1440)}"

# ---------- the few pages of its own ----------
PAGE = """<!doctype html><html lang="zh-Hans"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="color-scheme" content="light dark"><title>Musagetes</title>
<link rel="icon" href="/icon.png"><link rel="apple-touch-icon" href="/icon.png"><link rel="manifest" href="/manifest.webmanifest">
<style>:root{--bg:#fff;--ink:#141414;--soft:#6b6b6b;--line:#dcdcdc;--fill:#f1f1f1}@media(prefers-color-scheme:dark){:root{--bg:#141414;--ink:#f3f3f3;--soft:#a5a5a5;--line:#3a3a3a;--fill:#242424}}
*{box-sizing:border-box}body{margin:0;min-height:100dvh;display:grid;place-items:center;padding:24px max(20px,env(safe-area-inset-left));background:var(--bg);color:var(--ink);font:17px/1.5 -apple-system,system-ui,sans-serif}
main{width:min(100%,380px);display:grid;gap:14px}h1{font-size:24px;line-height:1.3;margin:0 0 6px;letter-spacing:-.02em;overflow-wrap:anywhere}p{margin:0;color:var(--soft);overflow-wrap:anywhere}
input[type=text]{width:100%;height:50px;border:1px solid var(--line);border-radius:12px;padding:0 14px;font:inherit;color:inherit;background:transparent}input:focus-visible,button:focus-visible,a:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
button,.button{display:grid;place-items:center;width:100%;min-height:50px;border:0;border-radius:25px;font:600 17px/1.2 inherit;font-family:inherit;color:var(--bg);background:var(--ink);text-decoration:none;cursor:pointer}.second{color:var(--ink);background:var(--fill)}
form{display:grid;gap:14px;margin:0}label{display:flex;gap:10px;align-items:center;min-height:44px}label input{width:20px;height:20px;accent-color:var(--ink);flex:none}.code{font:600 28px/1.4 ui-monospace,Menlo,monospace;letter-spacing:.08em;color:var(--ink)}</style><main>%s</main></html>"""
E = lambda t: html.escape(str(t), quote=True)
def fields(q): return "".join(f'<input type="hidden" name="{E(k)}" value="{E(v)}">' for k, v in q.items())
def page(body): return (PAGE.replace('<link rel="manifest" href="/manifest.webmanifest">', "") if front.split() else PAGE).replace("%s", body)      # what is put on the Home Screen is the app, where it lies
def stop_page(text): return page(f'<h1>{E(text)}</h1><a class="button second" href="{E(onward("/"))}">回到首页</a>')
def sign_in_page(next_, wrong="", code=""):
    s = settings(); b = "<h1>Musagetes</h1>" + (f'<p role="alert">{E(wrong)}</p>' if wrong else "")
    if s["with"] == "openid": b += f'<a class="button" href="/leave?{E(urllib.parse.urlencode({"next": next_}))}">用 {E(s.get("name") or urllib.parse.urlsplit(s["issuer"]).hostname)} 登录{"或注册" if s.get("join") == "anyone" else ""}</a>'
    return page(b + f'<form method="post" action="/enter"><input type="hidden" name="next" value="{E(next_)}"><input type="text" name="code" aria-label="登录码" placeholder="登录码" value="{E(code)}" autocomplete="one-time-code" autocapitalize="characters" spellcheck="false" required><button{" class=second" if s["with"] == "openid" else ""}>进入</button></form>')
def connections_page(cs, code=None):
    """Who may come in. A code brings in one more phone or browser, also an app on the Home Screen, which does not share the browser's cookies."""
    row = lambda c: f'<form method="post" class="row"><span>{E(c["name"])}<br><small>{"这台" if c["this"] else c["since"][:10]}</small></span><button class="second" name="end" value="{E(c["id"])}">{"退出" if c["this"] else "断开"}</button></form>'
    return page("<style>.row{grid-template-columns:1fr auto;align-items:center}.row button{width:auto;min-height:44px;padding:0 18px}small{color:var(--soft)}</style><h1>连接</h1>" + "".join(map(row, cs))
        + (f'<p>在新设备上打开 {E(front.places()[1])}，十分钟内输入</p><p class="code">{E("-".join(code[i:i + 4] for i in range(0, len(code), 4)))}</p>' if code else '<form method="post"><button name="do" value="code">添加手机或浏览器</button></form>') + '<a class="button second" href="' + E(onward("/")) + '">完成</a>')
ASKED = ("client_id", "redirect_uri", "response_type", "code_challenge", "code_challenge_method", "state", "resource", "scope")
def agree_page(who, q, person):
    """The person sees who asks and where the key goes. The name is the program's own claim, so the place stands beside it."""
    c, no = wanted(q)
    if no: return None, no
    q = {k: q[k] for k in ASKED if q.get(k)}; host = urllib.parse.urlsplit(q["redirect_uri"]).hostname; old = [x for x in store.connections(who) if x["kind"] == "computer" and x["name"].split(" · ")[0] == c[0]][:5]
    pick = "".join(f'<label><input type="radio" name="renews" value="{E(x["id"])}">{E(x["name"])}，{x["since"][:10]} 连上的那台</label>' for x in old)
    return page(f'<h1>让 {E(c[0])} 往你的 Musagetes 里放东西？</h1><p>{E(person)} · {"这台电脑" if place(q["redirect_uri"])[1] else E(host)}{" · " + E(c[2]) if c[2] else ""}</p><form method="post" action="/connect">{fields(q)}<input type="hidden" name="proof" value="{E(signed("agree", [who.person, who.device, q], 900))}">'
        f'<input type="text" name="name" aria-label="名称" value="{E(c[0])}" maxlength="60">' + (f'<label><input type="radio" name="renews" value="" checked>新的电脑</label>{pick}' if old else "") + '<button name="do" value="yes">同意</button><button name="do" value="no" class="second" formnovalidate>不同意</button></form>'), None
def agreed(who, q):
    """Where the browser goes after the tap. The proof ties the tap to the page this browser was shown, letter by letter."""
    asked = {k: q[k] for k in ASKED if q.get(k)}
    if opened("agree", q.get("proof")) != [who.person, who.device, asked]: raise Wrong("这一页过期了。请在 agent 里重新连接。")
    if q.get("do") != "yes": _, no = wanted(asked); return no or back(asked, error="access_denied")
    return agree(who, asked, q.get("name") or "", q.get("renews") or None)
