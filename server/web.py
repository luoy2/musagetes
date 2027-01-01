"""The service's HTTP: the phone's pages and routes, the agents' routes, the notices on the phones. serve() starts this, the clock and the workers in one process.
The phone comes in by the login that `tailscale serve` adds, an agent's computer by its token. What the replies hold is in database/contract.md."""
import base64, functools, hashlib, itertools, json, os, re, secrets, select, signal, socket, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import accounts, bell, capabilities, clients, counts, export, front, layer, listen, mcp, rules, store, words
from config import COMPUTER, PORT, REPO, ROOT, config, fault, now
from words import say

OWNER = PERSON = None                          # behind Tailscale: the login that may come in, and the person it belongs to. Else people sign in (accounts.py), and there are many
def log(*a): print(now(), *a, file=sys.stderr, flush=True)

# ---------- notices on the phones ----------
@functools.cache
def vapid():
    from py_vapid import Vapid
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    p = ROOT / "vapid.pem"
    if b := store.key_of("push"): v = Vapid.from_raw(base64.urlsafe_b64encode(b).rstrip(b"="))
    else:
        if not p.exists(): v = Vapid(); v.generate_keys(); v.save_key(str(p)); p.chmod(0o600)
        v = Vapid.from_file(str(p))
    return v, base64.urlsafe_b64encode(v.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)).rstrip(b"=").decode()
def dropped():
    try: store.drop_reports()
    except Exception as e: log("drop:", fault(e))                               # the work of the next minute does it
def push(person, title, body, tid):
    """Encrypted for the phone; the push service sees only that something was sent. body: words as they are, or ours with what stands in them, said in the language of each phone, or what it is in each language."""
    from pywebpush import webpush, WebPushException
    phones = store.phones(person); badge = store.waiting(store.Who(person)) if phones else 0; sent = 0
    for i, sub in phones:
        try:
            if not store.holds(person, i, sub): continue
            webpush(sub, json.dumps({"title": title[:80], "body": (body if isinstance(body, str) else body[sub.get("lang", "zh")] if isinstance(body, dict) else say(*body, to=sub.get("lang", "zh")))[:160], "id": tid, "badge": badge}, ensure_ascii=False), vapid_private_key=vapid()[0], vapid_claims={"sub": "mailto:" + (config().get("contact") or "noreply@example.com")}, ttl=86400, timeout=10); sent += 1
        except WebPushException as e:
            code = getattr(e.response, "status_code", None); log("push failed", code)
            if code in (404, 410): store.forget_phone(person, i, sub)
        except Exception as e: log("push failed", type(e).__name__)
    return sent
def worded(n):
    """Theirs as it is, or ours as push takes it."""
    who = store.Who(n["person"])
    if n["what"] == "new": return store.questions(who, n["id"])[0]["text"] if store.todo(who, n["id"])["type"] == "question" else ""
    if n["what"] == "ready": return "{0} 段话，等你发送", len(store.draft(who, n["id"], False)["items"])
    ours = {"failed": "没转成文字，点开重试", "silent": "没听清，点开再说一次", "stuck": "没寄出去，一小时后再试", "unread": "一天了，对方还没读", "old tick": "定时任务停了", "old backup": "备份过期了"}.get(n["what"]) or layer.late(n["what"]); return (ours,) if ours else ""
def tell(person=None, about=None):
    """Tells the phones what is due. Gives the number of phones that were told about this one."""
    got = 0
    for n in store.notices(person):
        try:
            if not (n["person"] or PERSON): log("due:", n["what"]); continue      # for whoever runs the service, who is none of the people here
            k = push(n["person"] or PERSON, n["title"] or "Musagetes", worded(n), n["id"] or ""); got += k if n["id"] == about else 0
            if k and n["person"]: store.noticed(n["person"], n["what"], n["id"])
        except Exception as e: log("not told:", n["what"], n["id"], type(e).__name__)
    return got
def spread():
    """An announcement, to twenty people at a time, once a minute, and for twenty seconds of it: everything else that phones are told comes first, and a thousand at once would be too much for a small container."""
    end = time.time() + 20
    for _ in range(20):
        if time.time() > end or not (n := store.tell_one()): return
        push(n["person"], "Musagetes", n["title"], n["id"])

# ---------- http ----------
def owner_login():
    j = json.loads(listen.run(["tailscale", "status", "--json"], timeout=10)); return j["User"][str(j["Self"]["UserID"])]["LoginName"]
def first(page, script):
    """Our script runs before anything of the page: right after its opening tags, which may be missing."""
    i = re.match(r"(\s|<!--.*?-->|<!doctype[^>]*>|<html(\s[^>]*)?>|<head(\s[^>]*)?>)*", page, re.I | re.S).end(); return page[:i] + script + page[i:]
def older(r):
    """For a page that knows no rows: it shows the words of the last one and marks the blocks."""
    x = r["rows"][-1] if r["rows"] else {"text": "", "id": None}
    return {**r, "text": x["text"], "id": x["id"], "live": bool(x["text"]) and x["text"][-1] not in "。？！?!", "said": list(dict.fromkeys(w["id"] for w in r["rows"]))}
class TooLarge(ValueError): pass
DIED, REPORTS = {}, accounts.Often(20, 60)                                      # the notes that were written down since this process began, and so many lines a minute for everybody together
CAME, _came = {}, threading.Lock()                                               # each connection since this process began: a number made up for the log, and the steps that were written down
def came(who, step, code=200):
    """How far an agent has come: signed in, then the first time that it says hello, asks what we offer and calls something, and the first time that each of them is refused (another status than 200; a tool that says no inside its answer is not told apart). The number is in no table and says nothing about anybody. What is asked for, which function it is and what stands in it are not written down."""
    try:
        with _came:
            if len(CAME) >= 5000: CAME.clear()
            n, had = CAME.setdefault((who.device, who.keyed), (secrets.token_hex(3), set()))
            if (step, code == 200) in had: return
            had.add((step, code == 200))
        log(f"agent {n}: {step}" + ("" if step == "signed in" else f" {code}"))
    except Exception: pass                                                       # the agent gets its answer all the same
OFTEN = "/agent/wait", "/mcp", "/waiting/…"                                    # every session asks every other second
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"; cookie = whose = None; unread = replied = False; key = ""
    def parse_request(self):
        """Where every request comes in. One whose end can be read in two ways is not answered further than that, and nothing behind it on the line is a request: what stands in front of us may have read it the other way."""
        if not super().parse_request(): return False
        store.HERE.agent = a = self.path.startswith(("/mcp", "/waiting/", "/agent/")); store.HERE.line = a and self.connection or None          # on one line the next request can be a page's
        h = self.headers; n, te = ([x.strip() for x in h.get_all(k) or []] for k in ("Content-Length", "Transfer-Encoding")); self.unread = bool(te or n and n != ["0"])
        if not (h.defects or h.get_payload() or any(re.search(r"\s", k) for k in h) or len(n + te) > 1 or te and te[0].lower() != "chunked" or n and not re.fullmatch("[0-9]{1,15}", n[0])): return True
        self.close_connection = True; self.send(400, {"error": "where does it end?"}); return False
    def place(self):
        """The address as it may be written down. What stands behind a ? or in the address of an upload, of a number, of a ring or of somebody who waits opens a door, or is what somebody looks for; only the size of a window stays."""
        if not self.command: return "…"                                          # no request that can be read: the path would be that of the one before
        path, _, q = self.path.partition("?"); path = re.sub(r"[^/]{50,}", "…", re.sub(r"(?i)((?:upload|waiting|number|ring)/).*", r"\1…", path)); return path + ("?" + q if path.startswith("/api/") and re.fullmatch(r"(list&)?\d{1,5}x\d{1,5}(-\d{1,4}(\.\d{1,9})?(,\d{1,4}(\.\d{1,9})?){0,3}-\d{1,5}x\d{1,5})?", q) else "")
    def log_message(self, f, *a):
        path = self.place(); opened = self.command == "GET" and path == "/" and a[1] == "200"
        if path not in OFTEN or a[1] != "200": print(f"{now()} {self.command} {path} {a[1] if len(a) > 1 else ''}{' ' + self.kind() if opened else ''}{self.key if path == "/mcp" and a[1] == "401" else ''}\n", end="", flush=True)       # in one piece, or two that are answered at once write into each other's line
    def kind(self):
        """Which browser opens the app, in words of ours alone, and `early` when it fetches the page before anybody asked for it."""
        said = self.headers.get("User-Agent", ""); name = next((n for k, n in (("Headless", "Headless"), ("Edg", "Edge"), ("CriOS", "Chrome"), ("Chrome", "Chrome"), ("FxiOS", "Firefox"), ("Firefox", "Firefox"), ("Safari", "Safari")) if k in said), "other")
        return f"{self.device()} {name}" + (" early" if any(self.headers.get(h) for h in ("Sec-Purpose", "Purpose", "X-Purpose", "X-Moz")) else "")
    def log_error(self, *a): pass                                                # it repeats the first line of the request; the answer has a line of its own
    def send_response(self, *a): self.replied = True; super().send_response(*a)
    def send(self, code, body, kind="application/json", csp=None, **more):
        if self.replied: self.close_connection = True; return                   # something went wrong after the reply: a second one would be read as the reply to the next request on this line, and that can be somebody else's
        b = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)).encode(errors="replace")
        whose, self.whose = self.whose, None                                    # of this request alone: the next one on the line can be somebody else's
        self.send_response(code); self.send_header("Content-Type", kind + "; charset=utf-8"); self.send_header("Content-Length", str(len(b)))
        for k, v in {**front.ALWAYS, "Referrer-Policy": more.pop("Referrer_Policy", "no-referrer"), "X-Version": front.version(), **({"X-Who": whose} if whose else {}), **{k.replace("_", "-"): v for k, v in more.items()}, **self.allowed()}.items(): self.send_header(k, v)          # each of them once: two that say who may read it, and a browser lets nobody
        if csp: self.send_header("Content-Security-Policy", csp)
        if self.unread or self.server.over: self.close_connection = True                             # an answer before all of it was read: the rest would be taken for the next request
        if self.close_connection: self.send_header("Connection", "close")       # else the next request on it finds nobody
        if self.cookie: self.send_header("Set-Cookie", f"musagetes={self.cookie}; HttpOnly; SameSite=Lax; Path=/; Max-Age=34560000" + ("; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""))
        self.end_headers()
        try: self.wfile.write(b)
        except ConnectionError:                                                 # the line above it was written before. What stands in front of us may have taken all of it and lost it on the way: then nobody here knows
            if self.place() not in OFTEN: log(self.command, self.place(), "broke off")
            raise
    def pieces(self, cap):
        """A body whose length nobody said: a balancer passes one on in pieces, each with its own length (RFC 9112, 7.1)."""
        after, self.close_connection, b = self.close_connection, True, b""                                     # whatever is wrong with it, nothing behind it is read as a request
        while True:
            if not (m := re.fullmatch(rb"([0-9a-fA-F]{1,8})[ \t]*(?:;[^\r\n]*)?\r\n", self.rfile.readline(1000))): raise ValueError("cut off")
            if not (n := int(m[1], 16)): break
            if len(b) + n > cap: raise TooLarge("too large")
            b += (x := self.rfile.read(n))
            if len(x) < n or self.rfile.read(2) != b"\r\n": raise ValueError("cut off")
        for _ in range(20):
            if self.rfile.readline(1000) == b"\r\n": self.close_connection, self.unread = after, False; break
        return b
    def body(self, cap):
        if "Transfer-Encoding" in self.headers: return self.pieces(cap)
        n = int(self.headers.get("Content-Length") or 0)
        if n > cap:
            self.close_connection = True
            while n > 0 and (b := self.rfile.read(min(n, 1 << 20))): n -= len(b)                                # whoever is still sending would not hear the answer
            raise TooLarge("too large")
        b = self.rfile.read(n)
        if len(b) < n: self.close_connection = True; raise ValueError("cut off")   # half a piece must not count as a piece
        self.unread = False; return b
    def allowed(self):
        """Our own pages may call from their own address, with the person's sign-in. Nobody else's: without these lines a browser keeps the answer from them, and does not even send what has our header."""
        return {"Access-Control-Allow-Origin": front.places()[1], "Access-Control-Allow-Credentials": "true", "Access-Control-Expose-Headers": "X-Version, X-Who", "Vary": "Origin"} if front.split() and self.headers.get("Origin") == front.places()[1] else {}
    def handle_one_request(self):
        """A line is busy from the first byte of a request until its answer is out, and from the door on (Server) until we have looked whether there is one."""
        try: self.connection.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT)
        except BlockingIOError: self.server.turn(self, False)
        self.rfile.peek(1); self.server.turn(self, True); self.replied = False; super().handle_one_request(); self.close_connection |= self.server.over
    def do_OPTIONS(self):
        self.close_connection = not (ok := self.allowed()); self.send(204 if ok else 403, b"", **({"Access_Control_Allow_Methods": "GET, POST", "Access_Control_Allow_Headers": "Content-Type, X-Talk, X-Request, X-Page", "Access_Control_Max_Age": "7200"} if ok else {}))
    def app(self): page, rules = front.app(); self.send(200, page, "text/html", rules)
    def do_GET(self): self.handle_one(False)
    def do_POST(self): self.handle_one(True)
    def do_DELETE(self): self.close_connection = True; self.send(405, b"", Allow="POST")                  # an agent that leaves says so; there is nothing to end
    def meant(self):
        """`as` at the end of an address: for whom a page of ours asks, by the mark that X-Who gave it. In the address and not in a header, because a header would cost one more request before every read of the app. It is taken off here, so that nobody behind this sees it, nor the log."""
        if not self.path.startswith(("/api/", "/report/")) or not (m := re.search(r"[?&]as=([^&]*)$", self.path)): return None
        self.path = self.path[:m.start()]; return m[1]
    def handle_one(self, post):
        meant = self.meant(); path, _, query = self.path.partition("?"); p = path.strip("/").split("/"); self.cookie = self.whose = None; words.asked(self.headers.get("Accept-Language")); mine = p[0] == "agent"          # mine: spoken to by an agent, who wants to know why
        no = lambda code, text, why: self.send(code, {"error": (str(why.args[0]) if why.args else text)[:1000] if mine else text})
        try:
            if not (way := capabilities.route(self.command, path)): self.close_connection = True; raise KeyError("no such path")          # what the table does not hold does not exist
            capabilities.went(way)
            if layer.away(p): self.close_connection = True; raise KeyError("no such path")
            if p == ["alive"] and not post: return self.send(200, {"ok": True})        # for whoever would start the service again: that a backup is late is no reason to
            if p == ["health"] and not post: o = layer.overdue(store.overdue()); return self.send(503 if o else 200, {"overdue": o} if o else {"ok": True})
            if p == ["died"] and post: return self.died()
            if mine: return self.agent(post, p[1:], query)
            if self.open_to_all(post, p): return
            if accounts.settings()["with"] != "tailscale":
                if not (who := self.browser()):
                    if post or p[0] in ("api", "report"): self.close_connection = True; return self.send(401, {"error": "sign in"})
                    return self.go("/sign-in" + ("?" + urllib.parse.urlencode({"next": self.path}) if self.path != "/" else ""))
            elif self.headers.get("Tailscale-User-Login") != OWNER: self.close_connection = True; return self.send(403, {"error": "only the owner's devices"})
            elif not post and (p == [""] or p[0] == "t" and len(p) == 2): who, self.cookie = store.phone(PERSON, self.secret(), self.device())
            else: who = w if (w := self.browser()) and w.person == PERSON else store.Who(PERSON)
            mark = hashlib.sha256(who.person.encode()).hexdigest()[:16]
            if p[0] == "api": self.whose = mark                                  # so that the page can tell whose recordings lie in this browser. Also with a refusal: it says who was refused
            if meant not in (None, mark): self.close_connection = True; return self.send(412, {"error": "somebody else"})          # another tab has signed somebody else in: what a page asks or says for one person never reaches the other. Nothing was read or written yet
            if p[0] in ("connect", "connections") and len(p) == 1 and accounts.address(): return self.connect(post, who, p[0])
            if p == ["export"] and not post: return self.export(who)
            if post and self.headers.get("X-Talk") != "1": self.close_connection = True; return self.send(403, {"error": "header"})
            self.post(who, p) if post else self.get(who, p)
        except accounts.Wrong as e: self.page(accounts.stop_page(e), 400)
        except (KeyError, FileNotFoundError) as e: no(404, "removed" if p[:2] == ["api", "start"] and isinstance(e, store.Removed) else "not found", e)
        except rules.Told as e: no(409, "told", e)
        except rules.Elsewhere as e: no(409, "elsewhere", e)
        except rules.Changed as e: no(409, "changed", e)
        except store.Late as e: no(410, "taken back" if p[:2] == ["api", "say"] else "This was fetched already. Call wake_me again for a new one." if p[0] == "ring" else say("这段录音早已收尾，这些声音来得太晚，没有收下"), e)
        except store.TooMuch as e: no(429, "too much", e)
        except store.Spent as e: self.close_connection = True; self.send(429, {"error": say({"sound": "这个月的语音用完了，可以打字", "today": "今天大家的语音用完了，可以打字，明天就有", "deaf": "这里没有设语音识别，可以打字"}.get(str(e), "放不下了，这里的额度用完了"))})
        except PermissionError as e: self.send(403, {"error": str(e)[:200]})
        except TooLarge as e: self.send(413 if mine else 400, {"error": str(e)})
        except (ValueError, TypeError, AttributeError) as e: isinstance(e, ValueError) or log(self.command, self.place(), fault(e)); self.send(400, {"error": str(e)[:300]})
        except store.Down as e: log("does not answer:", fault(e)); self.send(503, {"error": "try again"})
        except ConnectionError: self.close_connection = True                    # the other side has gone
        except Exception as e: log(self.command, self.place(), fault(e)); self.send(500, {"error": type(e).__name__})
    # ---------- signing in, and agents that come by the MCP address ----------
    def secret(self): return m[1] if (m := re.search(r"(?:^|;\s*)musagetes=([\w-]+)", self.headers.get("Cookie", ""))) else None
    def browser(self): c = self.secret(); r = c and store.sign_in(c.encode()); return r[0] if r and r[1] == "browser" else None          # whose it is, or None
    def page(self, b, code=200, run="", **more): self.send(code, b, "text/html", f"default-src 'none'; {run}style-src 'unsafe-inline'; img-src 'self'; manifest-src 'self'; base-uri 'none'; frame-ancestors 'none'", Referrer_Policy="same-origin", **more)
    def go(self, to): self.send(303, b"", Location=to)
    def died(self):
        """A page of ours that died, told by the one that was opened after it (app.html, `born`). Nobody has to be signed in, for it can die before that. So it takes nothing but words of ours and numbers, and it is a line in the log: how far it had got, which version, how many seconds since it last wrote that down, and the kind of browser; since step `left`, also how long they had looked at it, whether there was a network, how it was opened and how it ended; then the window, which screens of ours, and numbers. Not whose it was, and nothing of what stood there."""
        origin, site = self.headers.get("Origin"), self.headers.get("Sec-Fetch-Site")                                   # Safari leaves the first out of what it sends without waiting: it says null there. No page can write the second
        if not (site == "same-origin" or origin in front.places() or origin == "null" and site == "same-site"): self.close_connection = True; raise PermissionError("not from this page")
        if not (m := re.fullmatch(r"([a-z0-9]{10}) (read|scripts|drawn|asked|answered|home) ([0-9a-f]{12}) ([0-9]{1,7})(?: ([0-9]{1,4}) (online|offline) (app|tab) (new|again|back|woken) (died|left|anew|unseen)(?: ([0-9]{1,5}x[0-9]{1,5}) ([0-9]{1,7}) ([0-9]{1,4}) ([0-9]{1,7}) (SCREEN) (SCREEN) ([0-9]{1,3}) (new|again|back))?)?".replace("SCREEN", "home|doc|check|question|letter|install|loading|none"), self.body(200).decode("ascii", "replace"))): raise ValueError("not a note")
        told = DIED.get(m[1], ())
        if m[9] not in told and len(told) < 2:                                   # it is told until we have answered. One that was only thought dead can go on and die later: that is another end, and no page has more than two
            if not REPORTS(""): self.close_connection = True; return self.send(429, {"error": "too much"}, Retry_After="60")
            while len(DIED) >= 1000: DIED.pop(next(iter(DIED)), None)
            DIED[m[1]] = (*told, m[9]); more = f"window {m[10]}, open for {m[11]} s, put away {m[12]} times, back for {m[13]} s, screen {m[14]} after {m[15]}, {m[16]} reports, told by {m[17]}, " if m[10] else ""
            log(f"{"never seen" if m[9] == "unseen" else "page died"}: at {m[2]}, version {m[3]}, {m[4]} s ago, {f"looked at for {m[5]} s, {m[6]}, {m[7]}, {m[8]}, {m[9]}, " if m[5] else ""}{more}{self.kind()}")
        self.send(200, {"ok": True})
    def ours(self):
        """A form of our own page sent this, not another site."""
        if self.headers.get("Sec-Fetch-Site") != "same-origin" and self.headers.get("Origin") != accounts.address(): self.close_connection = True; raise PermissionError("not from this page")
    def form(self, most=20000): return dict(urllib.parse.parse_qsl(self.body(most).decode(), keep_blank_values=True))
    def query(self): return dict(urllib.parse.parse_qsl(self.path.partition("?")[2]))
    def ip(self):
        """Each proxy in front adds the address it was called from, at the end. `proxies` in the configuration says how many of them are ours: 1. What stands before those the caller may have made up."""
        at = [x.strip() for h in self.headers.get_all("X-Forwarded-For") or () for x in h.split(",")]; return at[-min(max(int(accounts.settings()["proxies"]), 1), len(at))] if at else self.client_address[0]
    def open_to_all(self, post, p):
        """What needs no sign-in, because it is how one signs in. False: none of these."""
        s = accounts.settings()
        if not s["address"]: return False
        if p[0] == ".well-known" and not post and (d := accounts.about("/".join(p))): self.send(200, d, Access_Control_Allow_Origin="*"); return True
        if p == ["mcp"]: self.mcp(post); return True
        if p in (["token"], ["register"], ["revoke"]) and post:
            if not accounts.calls(self.ip()): self.close_connection = True; self.send(429, {"error": "slow_down"}, Retry_After="60"); return True
            if p in (["token"], ["revoke"]):
                q = self.form(); code, b = getattr(accounts, p[0])(q); self.send(code, b)
                if p == ["token"] and code == 200 and q.get("grant_type") == "authorization_code": self.signed_in(b["access_token"])
                return True
            try: self.send(201, accounts.register(json.loads(self.body(20000))))
            except (ValueError, AttributeError) as e: self.send(400, {"error": "invalid_redirect_uri" if "redirect" in str(e) else "invalid_client_metadata"})
            return True
        if layer.came(self, p): return True
        if p[0] == "upload" and len(p) == 2 and post: self.send(200, mcp.uploaded(p[1], lambda: self.body(20_000_000))); return True
        if p[0] == "number" and len(p) == 2 and post: code, says = mcp.brought(p[1], self.body(400)); self.send(code, says + "\n", "text/plain; charset=utf-8"); return True
        if p[0] == "ring" and len(p) == 2 and post: self.body(0); self.send(200, mcp.rings(p[1]), "text/plain; charset=utf-8"); return True
        if p[0] == "waiting" and len(p) == 3 and not post: self.send(200, mcp.waits(p[1], p[2]), "text/plain; charset=utf-8"); return True
        if front.split() and not post and (p == [""] or p[0] == "t" and len(p) == 2 and re.fullmatch(r"[\w-]+", p[1])): self.go(front.places()[1] + "/" + "/".join(p)); return True      # the app is opened there, and it comes back here to sign in
        if s["with"] == "tailscale": return False
        if p[0] in front.KINDS and len(p) == 1 and p[0] not in ("words.js", "backend.js", "scenes.js", "clip.js", "own.js") and not post: self.send(200, (REPO / "web" / p[0]).read_bytes(), front.KINDS[p[0]]); return True
        local = lambda n: n if n and re.match(r"/(?![/\\])", n) and not re.search(r"[\x00-\x1f\\]", n) else "/"
        if p == ["sign-in"] and not post:
            q = self.query(); to = local(q.get("next"))
            if "code" not in q and self.browser(): self.go(accounts.onward("/" if to.startswith("/sign-in") else to)); return True          # an icon on the Home Screen may lead here. A link with a code may be meant for somebody else: that is theirs to say
            self.page(accounts.sign_in_page(to, code=q.get("code"))); return True
        if p == ["enter"] and post:
            self.ours(); q = self.form(); to = local(q.get("next")); code = re.sub(r"[\s-]", "", q.get("code", "")).upper()
            if not accounts.tries(self.ip()): self.page(accounts.sign_in_page(to, say("试得太多了，十分钟后再来。")), 429); return True
            self.cookie = store.enter(code, self.device()); self.go(accounts.onward(to)) if self.cookie else self.page(accounts.sign_in_page(to, say("这个登录码不对，或已经过期。"), ""), 403); return True
        if p == ["review"] and post:
            self.ours(); q = self.form(); to = local(q.get("next")); name = q.get("name", "")[:200]
            if not accounts.tries(self.ip()): self.page(accounts.sign_in_page(to, say("试得太多了，十分钟后再来。"), reviewer=name), 429); return True
            self.cookie = store.review_in(name, q.get("password", "")[:200], self.device()); self.go(accounts.onward(to)) if self.cookie else self.page(accounts.sign_in_page(to, say("用户名或密码不对。"), reviewer=name), 403); return True
        if s["with"] == "openid" and p in (["leave"], ["signed-in"]) and not post:
            try:
                if p == ["leave"]: to, kept = accounts.leave_for(local(self.query().get("next"))); self.send(303, b"", Location=to, Set_Cookie=f"musagetes_away={kept}; HttpOnly; SameSite=Lax; Path=/signed-in; Max-Age=600" + ("; Secure" if s["address"].startswith("https:") else ""))
                else: c = re.search(r"(?:^|;\s*)musagetes_away=([\w.-]+)", self.headers.get("Cookie", "")); person, to = accounts.come_back(self.query(), c and c[1], self.ip()); counts.step(person, "signed up"); _, self.cookie = store.phone(person, None, self.device()); self.go(accounts.onward(local(to)))
            except PermissionError as e: self.page(accounts.sign_in_page("/", str(e)), 403)
            except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e: log("sign-in:", type(e).__name__); self.page(accounts.sign_in_page("/", say("现在连不上登录服务，请稍后再试。")), 502)
            return True
        return False
    def device(self): return next((n for n in ("iPhone", "iPad", "Android", "Macintosh", "Windows") if n in self.headers.get("User-Agent", "")), "browser")
    def connect(self, post, who, what):
        if post: self.ours()
        if what == "connect":
            if post:
                try: return self.go(accounts.agreed(who, self.form(200000)))
                except accounts.Changed as e: b, to = accounts.agree_page(who, e.args[0], store.called(who), True); return self.go(to) if to else self.page(b, 409)
            b, to = accounts.agree_page(who, self.query(), store.called(who)); return self.go(to) if to else self.page(b)
        code = None; own = layer.shown(who)          # own: the page of the layer in the place of ours
        def draw(status=200, **kw):
            if own: return layer.account(self, who, code, status, **kw)
            self.page(accounts.connections_page(who, store.connections(who), code, stays=store.for_review(who), **kw), status)
        if post:
            q = self.form(); stranger = lambda: accounts.opened("take", q.get("proof")) != [who.person, who.device]
            if own and layer.pressed(self, who, q, stranger, draw): return
            what, _, i = (q.get("do") or "").partition(" "); hears = {"board": True, "unboard": False}.get(what)          # the switch of a computer
            if own and (does := {"drop": store.drop_report, "restore": store.keep_report}.get(what)):
                if stranger(): return draw(409, wrong=say("现在登录的是 {0}，请再点一次。", store.called(who)))
                try: does(who, i)
                except rules.Changed: return draw(409, wrong=say("来不及撤回了，已经删掉"))
                if what == "drop": t = threading.Timer(6.1, dropped); t.daemon = True; t.start()
                return self.go("/connections")
            if q.get("do") == "code": code = store.invite(who)
            elif hears is not None:
                if stranger(): return draw(409, wrong=say("现在登录的是 {0}，请再点一次。", store.called(who)))
                try: store.share_board(who, i, hears)
                except KeyError: pass                                           # signed out on another page meanwhile: the list says so
            elif q.get("end"): store.disconnect(who, q["end"])
            elif q.get("do") == "export" and stranger(): return draw(409, wrong=say("现在登录的是 {0}，请再点一次。", store.called(who)))
            elif q.get("do") == "export": return self.go("/export?" + urllib.parse.urlencode({"proof": accounts.signed("export", [who.person, who.device], 300)}))
            elif q.get("do") in ("delete", "forget"):
                if accounts.settings()["with"] == "tailscale": raise PermissionError("one person's own service")
                if store.for_review(who): raise PermissionError("this account stays")
                if (late := q["do"] == "forget" and accounts.opened("forget", q.get("proof")) != [who.person, who.device]) or q["do"] == "delete":
                    if own: return layer.leaves(self, who, late)
                    return self.page(accounts.forget_page(who, store.called(who), late), 409 if late else 200)
                store.forget(who); return self.page(accounts.stop_page(say("账号已删除")), Set_Cookie="musagetes=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0")
            if not code: return self.go("/connections" + ("?show=list" if own and (q.get("end") or hears is not None) else ""))
        q = self.query(); draw(**({"came": q.get("from"), "only": q.get("show")} if own else {}))
    def export(self, who):
        if accounts.opened("export", self.query().get("proof")) != [who.person, who.device]: return self.go("/connections")          # an old address, or one that somebody else put here
        if not export.TWO.acquire(blocking=False): return self.page(accounts.stop_page(say("现在下载的人多，过几分钟再来。")), 503)
        try:
            if not accounts.exports(who.person): return self.page(accounts.stop_page(say("今天下载的次数用完了，明天再来。")), 429)
            bs = export.pack(who); first = next(bs); self.close_connection = True; self.connection.settimeout(60)
            self.send_response(200); [self.send_header(k, v) for k, v in {**front.ALWAYS, "Content-Type": "application/zip", "Content-Disposition": f'attachment; filename="musagetes-{time.strftime("%Y-%m-%d")}.zip"', "Transfer-Encoding": "chunked", "Connection": "close"}.items()]; self.end_headers()
            try:
                for b in itertools.chain((first,), bs):
                    for n in range(0, len(b), 1 << 16): x = b[n:n + (1 << 16)]; self.wfile.write(b"%x\r\n%s\r\n" % (len(x), x))          # in small parts: each has a minute of its own on a slow line
                self.wfile.write(b"0\r\n\r\n")
            except Exception as e: log("export:", fault(e))                      # without the last line the browser knows that it is not whole
        finally: export.TWO.release()
    def signed_in(self, key):
        try: r = store.sign_in(key.encode())
        except store.Down: return
        if r: came(r[0], "signed in")
    def mcp(self, post):
        """One request of an agent. Its key says who it is; nothing in the body does."""
        a = accounts.address(); refuse = lambda code, e: (setattr(self, "close_connection", True), self.send(code, {"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": e}}, **({"WWW_Authenticate": f'Bearer resource_metadata="{a}/.well-known/oauth-protected-resource/mcp", scope="inbox"'} if code == 401 else {})))
        if self.headers.get("Origin") not in (None, a): return refuse(403, "origin")
        t = re.fullmatch(r"[Bb]earer (\S+)", self.headers.get("Authorization", "")); r = t and store.sign_in(t[1].encode())
        if not r or r[1] != "computer": self.key = " unknown key" if self.headers.get("Authorization") else " no key"; return refuse(401, "Sign in. This is an MCP server. " + (f"The person can connect every Claude Code and Codex on this computer at once, with the line they copy at {front.home()}. " if front.home() else "")
            + f"To connect only this client, look first (get). Only if it says there is none, add, and login if it did not sign in. If it has this address, only login. If it has another address, or you cannot tell, change nothing and tell the person. Claude Code: claude mcp get musagetes; claude mcp add --transport http --scope user musagetes {a}/mcp; claude mcp login musagetes, which refuses to run in an agent's shell: the person restarts Claude Code the way it was started, types /mcp, looks at the address and signs in there. Or they quit it and paste one line, which signs in and goes on with your session: claude mcp login musagetes && claude --resume ID \"Musagetes is connected. Call its tool guide.\", with your $CLAUDE_CODE_SESSION_ID as ID. In another terminal window get and login need the same CLAUDE_CONFIG_DIR, or they mean another folder. Codex: codex mcp get musagetes --json; codex mcp add musagetes --url {a}/mcp, which signs in as well; codex mcp login musagetes. An open session sees a new server only after a restart: codex resume ID \"Musagetes is connected. Call its tool guide.\", with your $CODEX_THREAD_ID as ID. A desktop app has to be quit as a whole for that; a closed window is not enough. How to use it comes with the connection.")
        if not post: return self.send(405, b"", Allow="POST")
        if not accounts.often(r[0].device): self.close_connection = True; return self.send(429, {"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": "too many calls"}}, Retry_After="30")
        counts.step(r[0].person, "connected an agent")
        try: q = json.loads(self.body(20_000_000))
        except (ValueError, RecursionError): return self.send(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}})
        if not isinstance(q, dict) or not isinstance(q.get("method"), str): return self.send(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "not a request"}})
        if "id" not in q: return self.send(202, b"")
        arrived, held = [], []; whole = lambda **kw: {"jsonrpc": "2.0", "id": q["id"], **kw}
        def say(b): self.wfile.write(b"data: " + json.dumps(b, ensure_ascii=False).encode(errors="replace") + b"\n\n"); self.wfile.flush()
        def hold(look):
            """Until it gives something, or the client's patience ends. How long that is for a client that shows progress stands in clients/clients.toml."""
            mark = ((q.get("params") or {}).get("_meta") or {}).get("progressToken"); end = time.time() + (mark is not None and clients.of(self.headers.get("User-Agent")).get("hold") or mcp.HOLD); n = 0
            if (got := look())[1]: return got
            if not accounts.hold(r[0].person, 1): return got
            try:
                self.server.turn(self, False); held.append(1); self.close_connection = True; self.send_response(200); [self.send_header(*h) for h in (("Content-Type", "text/event-stream"), ("Cache-Control", "no-store"), ("X-Accel-Buffering", "no"), ("Connection", "close"))]; self.end_headers()
                while time.time() < end and not got[1]:
                    if n % 10 == 0: say({"jsonrpc": "2.0", "method": "notifications/progress", "params": {"progressToken": mark, "progress": n // 10 + 1}}) if mark is not None else (self.wfile.write(b": waiting\n\n"), self.wfile.flush())
                    n += 1; time.sleep(2)
                    try: got = look()
                    except store.Down: pass
                return got
            finally: self.server.turn(self, True); accounts.hold(r[0].person, -1)
        code = 200
        try: b = whole(result=mcp.answer(r[0], q, self.headers, hold, arrived.append))
        except mcp.No as e: code, b = e.status, whole(error=e.error)
        except ConnectionError: raise
        except store.Down: code, b = 503, whole(error={"code": -32603, "message": "try again"})
        except Exception as e: log("mcp:", q["method"] if re.fullmatch("[a-z/]{1,30}", q["method"]) else "…", fault(e)); code, b = 500, whole(error={"code": -32603, "message": "it went wrong here"})
        if q["method"] in ("initialize", "tools/list", "tools/call"): came(r[0], q["method"], code)
        if held: say(b)
        else: self.send(code, b, **({"Mcp_Session_Id": secrets.token_hex(16)} if q["method"] == "initialize" else {}))
        for f in arrived:                                                       # it counts as read once the words have gone out. Nobody is told when that fails, so it is tried once more
            try: f()
            except store.Down: f()
    def get(self, who, p):
        if p == [""] or p[0] == "t" and len(p) == 2 and store.todo(who, p[1]): return self.app()
        if p[0] in front.KINDS and len(p) == 1: return self.send(200, (REPO / "web" / p[0]).read_bytes(), front.KINDS[p[0]])
        if p[0] == "report" and len(p) == 2: return self.send(200, first(store.report(who, p[1], True).decode(errors="replace"), "".join("<script>" + (REPO / "web" / f).read_text() + "</script>" for f in ("probe.js", "clip.js"))), "text/html", "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; frame-ancestors " + (front.places()[1] if front.split() else "'self'"))
        if p[:2] == ["api", "file"] and len(p) == 3: return self.send(200, store.report(who, p[2]), "text/plain")
        if p == ["api", "key"]: return self.send(200, {"key": vapid()[1]})
        if p == ["api", "home"]:
            h = store.home(who); es = h["done"]["entries"]
            if "list" not in urllib.parse.urlparse(self.path).query.split("&"): h |= {"letters": [x for x in es if x["kind"] != "product"], "artifacts": [x for x in es if x["kind"] == "product"]}      # a page that was open before 2026-12-25 reads these
            if not (h["surveys"] or h["numbers"] or h["said"] or any(not x.get("notice") for x in es + h["docs"])):
                if any(c["kind"] == "computer" for c in store.connections(who)): h |= {"first": True} if store.untouched(who) else {}          # somebody could, and never did
                elif w := front.welcome(): h["connect"] = w                         # nobody can send them anything yet
            if accounts.settings()["with"] != "tailscale": h["account"] = accounts.address() + "/connections"
            if layer.shown(who): h["plan"] = layer.standing(who)
            return self.send(200, h)
        if p == ["api", "film"]: return self.send(200, {"film": counts.filmed(who)})
        if p == ["api", "archive"]: q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query); one = lambda k: (q.get(k) or [None])[0]; return self.send(200, store.archive(who, (one("words") or "")[:200], one("tag"), one("before"), one("todo")))
        if len(p) == 4 and p[:2] == ["api", "said"] and p[3] == "board": return self.send(200, {"lines": store.board_shown(who, p[2])})
        if p[:2] == ["api", "questions"] and len(p) == 3: return self.send(200, store.questions(who, p[2]))
        if p[:2] == ["api", "draft"] and len(p) == 3: return self.send(200, store.draft(who, p[2]))
        if p[:2] == ["api", "pictures"] and len(p) == 3: return self.send(200, store.films(who, p[2]))
        if p[:2] == ["api", "talk"] and len(p) == 3: return self.send(200, {"text": store.words(who, p[2])["text"]})
        layer.asked(self, who, p, False)
    def post(self, who, p):
        rq = self.headers.get("X-Request") or None; pg = int(self.headers["X-Page"]) if self.headers.get("X-Page") else None; read = lambda cap: json.loads(self.body(cap)); ok = lambda *_: self.send(200, {"ok": True}); answered = lambda *_: (counts.step(who.person, "answered it"), ok())
        if p in (["api", "start"], ["api", "talk", "start"]) and listen.deaf(): raise store.Spent("deaf")          # said before they speak, not after
        if p == ["api", "start"]: b = read(20000); return self.send(200, {"session": (store.start_feedback if b.get("feedback") else store.start)(who, b["report"], b.get("device"), rq)})
        if p == ["api", "device"]:
            b = read(5000); u = urllib.parse.urlparse(b["endpoint"])
            if u.scheme != "https" or not re.fullmatch(r"([a-z0-9-]+\.)*push\.apple\.com|fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com", u.hostname or ""): raise ValueError("unknown push service")
            if store.device(who, b, words.tongue()): threading.Thread(target=push, args=(who.person, ("通知已打开",), "", ""), daemon=True).start()
            return ok()
        if len(p) == 4 and p[:2] == ["api", "save"]: return answered(store.keep_answer(who, p[2], urllib.parse.unquote(p[3]), read(20_000), rq, pg))
        if len(p) == 5 and p[:2] == ["api", "chunk"] and p[3] == "audio": return self.send(200, {"ok": store.put_piece(who, p[2], int(p[4]), self.body(5_000_000))})
        if len(p) == 4 and p[:2] == ["api", "talk"] and p[3] in ("end", "cancel"): self.body(1000); return self.spoken(who, p[2], p[3] == "end")
        if len(p) == 4 and p[:2] == ["api", "talk"]: return self.send(200, {"ok": store.put_piece(who, p[2], int(p[3]), self.body(5_000_000))})
        if p == ["api", "talk", "start"]: return self.send(200, {"id": store.start(who, None, None, rq, read(20_000).get("todo"))})
        if p == ["api", "say"]: b = read(20_000); return self.send(200, {"id": store.say_to_any(who, b.get("text"), b.get("request_id"))})
        if len(p) == 4 and p[:2] == ["api", "say"] and p[3] == "drop": self.body(1000); return self.send(200, {"heard": store.unsay(who, p[2])})
        if len(p) == 4 and p[:2] == ["api", "number"] and p[3] in ("drop", "undo"): self.body(1000); return ok({"drop": store.drop_number, "undo": store.undo_number}[p[3]](who, p[2]))
        if len(p) != 3 or p[0] != "api": raise KeyError
        _, what, i = p
        if what == "pictures": return ok(store.put_film(who, i, self.body(20_000_000)))
        if what == "verdict": b = read(20_000_000); return answered(store.tap(who, i, b["verdict"], b.get("log") or {}, rq, pg))
        if what == "heard": return self.send(200, older(store.hearing(who, i, read(200_000))))
        if what == "correct": left = store.change(who, i, read(200_000), rq, pg, "untold" in self.path.partition("?")[2].split("&")); counts.step(who.person, "answered it"); return self.send(200, {"ok": True, "left": left})          # what is only typed below a report comes this way too
        if what == "edit": return ok(store.edit(who, i, read(200_000), rq, pg))
        if what == "send": b = read(200_000); return answered(store.check_out(who, i, b.get("shown") or [], rq, b.get("page", pg)))          # in the body: a service from before takes the header for the very last change, their own included
        if what == "log": return self.send(200, older({"rows": store.looks(who, i, read(20_000_000))}))
        if what == "finish": b = json.loads(self.body(1000) or b"{}"); r = store.begin(who, i, b.get("pieces")); r["status"] == "discarded" or counts.step(who.person, "spoke over a report"); return self.send(200, r)
        if what == "drop": return ok(store.drop(who, i, bool(json.loads(self.body(1000) or b"{}").get("failed"))))
        if what == "throw": b = read(200_000); return ok(store.throw(who, i, b.get("recordings"), b.get("failed"), rq))          # an address of its own: at the one above a service of before would leave the names unread and take everything
        if what == "undo": return ok(store.undo(who, i, rq, json.loads(self.body(1000) or b"{}").get("of")))
        if what in ("retry", "discard"): self.body(1000); return ok(getattr(store, what)(who, i))
        layer.asked(self, who, p, True)
    def spoken(self, who, rid, wanted):
        """The words that go into the field, once all of the sound has become text."""
        if not wanted: store.discard(who, rid); return self.send(200, {"text": ""})
        end = time.time() + 80
        if store.begin(who, rid)["status"] == "discarded": return self.send(200, {"text": ""})                  # nothing was said
        while (w := store.words(who, rid))["status"] != "heard":
            if w["status"] == "failed" or time.time() > end or self.server.over: return self.send(503, {"error": say("没转成文字")})
            time.sleep(.1)
        self.send(200, {"text": w["text"]})
    def agent(self, post, p, query):
        b = self.body(40_000_000) if post else b""; t = re.fullmatch(r"Bearer (\S+)", self.headers.get("Authorization", "")); r = t and store.sign_in(t[1].encode())
        if not r or r[1] != "computer": self.close_connection = True; return self.send(401, {"error": "token"})
        who = r[0]; counts.step(who.person, "connected an agent")
        if not post:
            if len(p) != 3 or p[0] != "file": raise KeyError("no such path")
            return self.send(200, *store.letter_file(who, urllib.parse.parse_qs(query).get("session", [""])[0], p[1], p[2]))
        b = json.loads(b)
        if not isinstance(b, dict) or p not in (["put"], ["wait"], ["read"], ["got"], ["tell"], ["sessions"], ["name"], ["sent"]): raise KeyError("no such path")
        if p == ["put"]: r = store.put(who, **{k: b.get(k) for k in ("session", "request_id", "kind", "title", "source", "html", "questions", "approve", "final", "folder")}); counts.step(who.person, "received something"); return self.send(200, {"id": r["id"], "url": "/t/" + r["id"], "notified": tell(who.person, r["id"]), "listening": r["listening"]})
        if p == ["wait"]: return self.send(200, {"notices": store.wait(who, b.get("session"), b.get("process"), b.get("take"), b.get("told") or [], b.get("deaf") or []), "every": every()})
        if p == ["read"]: return self.send(200, {"letters": store.read(who, b.get("session"), b.get("id"), b.get("folder"))})
        if p == ["tell"]: return self.send(200, store.tell(who, b.get("session"), b.get("request_id"), b.get("text"), b.get("to"), b.get("reply_to")))
        if p == ["sessions"]: return self.send(200, {"sessions": store.sessions(who, b.get("session"), b.get("about"))})
        if p == ["name"]: return self.send(200, {"name": store.name(who, b.get("session"), b.get("name"), b.get("give_to"), bool(b.get("drop")))})
        if p == ["sent"]: return self.send(200, {"sent": store.sent(who, b.get("session"))})
        return self.send(200, {"read": store.got(who, b.get("session"), b.get("ids") or [])})
def every():
    try: return config().get("ask_every") or 2
    except RuntimeError: return 2

# ---------- all of it in one process ----------
def token():
    """By which the commands on this computer are known."""
    url = f"http://127.0.0.1:{PORT}"; old = json.loads(COMPUTER.read_text()) if COMPUTER.exists() else {}; c = {"url": url, "token": old.get("token") or secrets.token_urlsafe(32)}
    if c != old:
        t = COMPUTER.with_name("computer.json.tmp"); t.unlink(missing_ok=True); t.touch(0o600); t.write_text(json.dumps(c)); os.replace(t, COMPUTER)
    return c["token"]
def another():
    """A service that already answers for this state folder, at another port: two would hand each other's work out."""
    try: url = json.loads(COMPUTER.read_text())["url"]; url != f"http://127.0.0.1:{PORT}" and urllib.request.urlopen(url + "/health", timeout=2)
    except urllib.error.HTTPError: pass                                         # it answers, though it is not well
    except (OSError, ValueError, KeyError): return None
    return url if url != f"http://127.0.0.1:{PORT}" else None
def hostname(): return socket.gethostname().split(".")[0]
class Server(ThreadingHTTPServer):
    request_queue_size = 128; over = False
    def __init__(self, *a): self.busy = set(); super().__init__(*a); self.socket.settimeout(1)          # somebody who is gone before we open must not hold the door
    def process_request(self, line, at): self.busy.add(line); super().process_request(line, at)
    def shutdown_request(self, line): super().shutdown_request(line); self.busy.discard(line)
    def turn(self, h, busy): (self.busy.add if busy else self.busy.discard)(h.connection)
    def leave(self, until, more=()):
        """Nobody new comes in, and whoever is being answered gets the answer. What stands in front of us knocks again when nobody opens, but a line that breaks off after it has asked is an error to whoever asked. A line without a request is left as it is, and so is a call that is held: closing it would cut off what comes in just then."""
        self.over = True; self.shutdown()
        while time.monotonic() < until - 1 and select.select([self.socket], [], [], 0)[0]: self._handle_request_noblock()          # they are in the door already
        self.socket.close()
        while (self.busy or more) and time.monotonic() < until: time.sleep(.02)          # more: what else is waited for. Meanwhile a quiet line may ask again
    def handle_error(self, *a):
        if not isinstance(e := sys.exc_info()[1], ConnectionError): log("Traceback, without its words:", fault(e))          # a browser that goes away is no fault of ours, and tools/release takes a version back for one
def serve():
    global OWNER, PERSON
    import clock, postgres, psycopg, worker
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        if at := another(): sys.exit(f"musagetes: {at} already serves {ROOT}; a trial needs MUSAGETES_STATE and MUSAGETES_DATABASE of its own")
        if postgres.behind(store.dsn()): sys.exit("musagetes: the database is older than the program; run `musagetes setup`")
        store.measure()
        if (alone := accounts.settings()["with"] == "tailscale"):
            OWNER = owner_login(); PERSON = store.owner(OWNER, OWNER, not (ROOT / "todos").is_dir())
            if not PERSON: sys.exit(f"musagetes: {ROOT} holds the to-dos of the program before, and the database does not know them; this program cannot move them")
            if not store.this_computer(PERSON, token(), hostname()): log("this computer was signed out; its commands are refused")
        elif not re.match(r"https://|http://localhost(:|$)", accounts.address()): sys.exit("musagetes: people sign in here, so `address` in the configuration file has to be the https address they use")
    except (store.Down, RuntimeError, psycopg.Error) as e: sys.exit(f"musagetes: {e}")
    if type(accounts.settings()["documents"]) is not bool: sys.exit("musagetes: `client_documents` in the configuration is true or false")
    if no := accounts.uncapped(): sys.exit("musagetes: `limits` in the configuration has to name, each with a number, " + ", ".join(no))
    if no := layer.missing(): sys.exit("musagetes: " + no)
    try: listen.speech()
    except RuntimeError as e: log("nobody can talk here:", e)                   # the rest works without
    s = Server((os.environ.get("MUSAGETES_ADDRESS") or "127.0.0.1", PORT), H); store.seal_key(); vapid()
    store.start_worker = lambda person, rid: worker.start(person, rid, tell)
    for f in (clock.seconds, clock.minutes, clock.nights, *([helper] if alone else [])): threading.Thread(target=f, daemon=True).start()
    def end(*_):
        until = time.monotonic() + 3
        try:
            worker.STOP.set(); bell.close(); s.leave(until, worker.BUSY)
        finally:
            try: listen.quit()
            finally: os._exit(0)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=end).start())
    print("listening", PORT, flush=True); s.serve_forever(.1); threading.Event().wait()          # end() is still at it
def helper():
    import client; client.helper()             # wakes the Codex threads of this computer
