"""Grok streaming speech to text, as a filter: what hear.py is for Doubao. It runs where the speech key is, here or on the far side of an ssh.

stdin: one line of JSON {key: a command that prints it, words, url?, model?, pace?, most?}, then raw 16 kHz mono s16 sound, the rate the model works in.
stdout: the lines of hear.py. With pace, for a recording that is read only at its end, the last line has all the words again.
The service counts the seconds of its connection. Here they become seconds of the sound that came in: when a connection ends, another one gets what
followed the last finished utterance once more, so only that much is kept. Every field is described in https://docs.grok.com/stt-streaming.ws.json
"""
import array, json, operator, os, re, socket, subprocess, sys, threading, time
from urllib.parse import urlencode
import websocket

URL = "wss://api.grok.com/v1/stt"
RATE, STEP = 32000, 3200                       # bytes of a second, and of the tenth of a second that is sent at once
LOW = 100                                      # -50 dB: no voice lies below
WAIT, TRIES, STEADY, BACK = 10, 4, 30, .25     # seconds for an answer; connections in a row that may get no further; one that lasted so many seconds was a good one all the same; each time twice the pause before the next
REFUSED = r"api.?key|unauthori|authenticat|permission|forbidden"; CREDIT = r"credit|balance|billing|spending|quota"       # an error is only a sentence, without a code
LOCK = threading.RLock(); SECRET = []; DONE = []; NOW = []; GUESS = []; told = 0; shown = []           # finished utterances; the parts of the next one that stay; what comes after them and may still change
class Broken(Exception): pass
def say(v):
    with LOCK: sys.stdout.write(json.dumps(v, ensure_ascii=False) + "\n"); sys.stdout.flush()
def fail(t):
    """The last line. A service may repeat a wrong key, or part of it."""
    LOCK.acquire()
    for k in SECRET: t = t.replace(k, "…")
    say({"error": "Grok " + re.sub(r"\bxai-\S+", "xai-…", t)[:200]}); os._exit(0)
def out(c): return subprocess.run(["bash", "-c", c], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()
def letters(t): return "".join(c for c in t if c.isalnum())
def join(ts):
    s = ""
    for t in ts: s += (" " if s and t and s[-1] < "\u2e80" and t[0] < "\u2e80" else "") + t          # Chinese stands without spaces
    return s
def before(p, at): return (p["start"] + p["end"]) / 2 < at
def going(): return [p for p in NOW if not GUESS or before(p, GUESS[0]["at"])] + GUESS
def whole(ps, done):
    """The parts of an utterance as one."""
    ws = [w for p in ps for w in p["words"]]
    a = max(0, round(ps[0]["start"], 2)); return {"start": a, "end": max(a, round(ps[-1]["end"], 2)), "text": join(p["text"] for p in ps), "definite": done, **({"words": ws} if all(p["words"] for p in ps) else {})}
def show(last=False, everything=False):
    global told, shown
    us = [{k: v for k, v in u.items() if k != "words"} for u in DONE] + ([whole(going(), False)] if NOW or GUESS else [])
    if us != shown or last: say({"utterances": DONE if everything else us[:told] + DONE[told:] + us[len(DONE):], "last": last}); shown = us; told = len(DONE)
class Sound:
    """What came in, from the byte on that may be needed once more."""
    def __init__(self, src): self.src, self.held, self.base, self.top, self.over, self.loud, self.more = src, bytearray(), 0, 0, False, [], threading.Condition()
    def read(self):
        at = 0
        while True:
            b = self.src.read1(65536)
            with self.more:
                self.held += b; self.over = not b
                while (n := min(STEP, len(self.held) + self.base - at) // 2 * 2) == STEP or self.over and n:
                    a = array.array("h", bytes(self.held[at - self.base:at - self.base + n]))
                    if sum(map(operator.mul, a, a)) / n * 2 > LOW * LOW: self.loud.append(at)
                    at += n
                self.top = at; self.more.notify_all()
            if not b: return
    def get(self, at, line=None):
        """The next tenth of a second, or what is left when all has come."""
        with self.more:
            while not self.over and self.top <= at and not (line and line.dead): self.more.wait()
            return bytes(self.held[at - self.base:min(at + STEP, self.top) - self.base])
    def settle(self, second, sent):
        """Nothing before this second is needed any more."""
        with self.more:
            n = min(int(second * RATE / 2) * 2, sent) - self.base
            if n > 0: del self.held[:n]; self.base += n; self.loud = [x for x in self.loud if x + STEP > self.base]
    def rest(self):
        """Where the next connection begins: silence is not sent twice, or an hour of reading would come again and again. None: nothing is left to be heard."""
        with self.more:
            if self.over and not self.loud and not NOW + GUESS: return None
            return max(self.base, min([self.top] + self.loud[:1] + [int(p["start"] * RATE / 2) * 2 for p in NOW + GUESS]) - RATE * 3 // 10)
class Line:
    """One connection. Its second 0 is byte `at` of the sound."""
    def __init__(self, c, key, terms, at):
        self.at = self.sent = at; self.dead = self.all = False; self.new = True; self.since = time.time(); url = c.get("url") or URL
        # No language: it is heard by itself, also when it changes. Filler words stay in, because none of their words are dropped here.
        ask = [("sample_rate", 16000), ("encoding", "pcm"), ("interim_results", "true"), ("endpointing", 500), ("filler_words", "true"), *([("model", c["model"])] if c.get("model") else []), *(("keyterm", t) for t in terms)]
        self.ws = websocket.create_connection(url + ("&" if "?" in url else "?") + urlencode(ask), timeout=WAIT, header=["Authorization: Bearer " + key])
        self.ws.send_close = lambda *_: None          # the library answers a goodbye before it hands over the reason, and the reason is lost when nobody is there any more
        try:
            while self.next().get("type") != "transcript.created":
                if time.time() - self.since > 2 * WAIT: raise Broken("did not answer")
        except BaseException: self.close(); raise
        threading.Thread(target=self.feed, args=(c.get("pace") or c.get("most"),), daemon=True).start()
    def next(self):
        kind, b = self.ws.recv_data()
        if kind == 8: raise Broken(f"closed early {int.from_bytes(b[:2], 'big') or ''} {b[2:].decode(errors='replace')}".strip())
        j = json.loads(b)
        if j.get("type") == "error": raise Broken(str(j.get("message") or "error"))
        return j
    def close(self):
        with SOUND.more: self.dead = True; SOUND.more.notify_all()
        try: self.ws.sock.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError): pass
    def feed(self, most):
        clock = time.time()
        try:
            while (b := SOUND.get(self.sent, self)) and not self.dead:
                self.ws.send_binary(b); self.sent += len(b)
                if most: clock = max(clock, time.time()) + len(b) / RATE / most; time.sleep(max(0, clock - time.time()))        # no faster than this, however much has piled up
            if not self.dead: self.all = True; say({"fed": True}); self.ws.send(json.dumps({"type": "audio.done"}))
        except (websocket.WebSocketException, OSError): time.sleep(.5); self.close()                       # who listens may be about to say why
    def run(self):
        """Until everything is heard."""
        while True:
            try: j = self.next()
            except websocket.WebSocketTimeoutException:
                if self.all: raise
                continue                                                                       # nobody speaks
            if j.get("type") == "transcript.partial": self.take(j)
            elif j.get("type") == "transcript.done":
                if not self.all: raise Broken("closed early")
                return self.end(j)
    def words(self, j):
        off = self.at / RATE
        try: return [[round(w["start"] + off, 3), round(w["end"] + off, 3), w["text"]] for w in j.get("words") or [] if w.get("text")]
        except (KeyError, TypeError, AttributeError): return []                                # without them the text is still good
    def take(self, j):
        """A chunk replaces what it covers. The last one of an utterance is documented as the whole utterance once more; if it is not, what was said before it stays."""
        t = (j.get("text") or "").strip(); at = self.at / RATE + (j.get("start") or 0); till = at + (j.get("duration") or 0); ws = self.words(j); a, b = (ws[0][0], ws[-1][1]) if ws else (at, till); final = bool(j.get("is_final"))
        if t and DONE and b <= DONE[-1]["end"]: return
        if t:
            self.new = False
            if letters(t) == letters("".join(w[2] for w in ws)): at = a
            GUESS[:] = [{"at": at, "start": a, "end": b, "text": t, "words": ws}]
            if final: NOW[:] = going(); GUESS.clear()
        elif self.new and NOW + GUESS: return                                                       # these are the words of the last connection, which this one is still to hear
        else: GUESS.clear()
        if final and not NOW: SOUND.settle(till - .3, self.sent)
        elif final and j.get("speech_final"): self.finish(till)
        show()
    def finish(self, till):
        DONE.append(whole(going(), True)); NOW.clear(); GUESS.clear(); end = DONE[-1]["end"]; SOUND.settle((end + max(end, till)) / 2, self.sent)       # the middle of the pause: a voice goes on a little after its last word is said to end
    def end(self, j):
        """The last text is empty in the documentation's example, and may be all of it: only what is new in it counts."""
        ws = self.words(j); t = (j.get("text") or "").strip(); old = [] if self.new else NOW[:]; edge = max([self.at / RATE] + [u["end"] for u in DONE[-1:] + old]); new = [w for w in ws if (w[0] + w[1]) / 2 > edge]
        if new: NOW[:] = old + [{"start": new[0][0], "end": new[-1][1], "text": t if new == ws and t else join(w[2].strip() for w in new), "words": new}]; GUESS.clear()
        elif t and not ws and self.new: NOW[:] = [{"start": self.at / RATE, "end": self.at / RATE + (j.get("duration") or 0), "text": t, "words": []}]; GUESS.clear()
        if NOW or GUESS: self.finish(0)
def main():
    global SOUND
    src = sys.stdin.buffer; c = json.loads(src.readline()); key = out(c["key"]); tries = 0; at = 0
    if not key: fail("the command for the key printed nothing")
    SECRET.append(key); terms = list(dict.fromkeys(w for x in c.get("words") or [] if (w := " ".join(x.split())[:50].strip())))[:100]       # more, or longer ones, are not allowed
    SOUND = Sound(src); threading.Thread(target=SOUND.read, daemon=True).start()
    if not SOUND.get(0): say({"fed": True}); at = None
    while at is not None:
        n, line, pause = len(DONE), None, 0
        try: line = Line(c, key, terms, at); line.run(); break
        except websocket.WebSocketBadStatusException as e:
            code = e.status_code; why = f"HTTP {code}" + (", no credit" if (poor := re.search(CREDIT, (e.resp_body or b"").decode(errors="replace"), re.I)) else "")          # its own text would hold the whole answer
            if code in (414, 431): terms = terms[:len(terms) // 2]                                # a hundred Chinese terms make an address of 8 kB
            elif poor or 400 <= code < 500 and code not in (408, 429): fail(why)
            try: pause = min(20, float((e.resp_headers or {}).get("retry-after") or 0))
            except ValueError: pass
        except websocket.WebSocketTimeoutException: why = "did not answer"
        except websocket.WebSocketConnectionClosedException: why = "closed early"
        except Broken as e:
            why = str(e)
            if re.search(f"{REFUSED}|{CREDIT}", why, re.I): fail(why)
        except (websocket.WebSocketException, OSError, ValueError) as e: why = f"{type(e).__name__} {e}"
        finally: line and line.close()
        begun, at = at, SOUND.rest(); tries = 0 if line and (at is None or at - begun >= RATE or len(DONE) > n or time.time() - line.since > STEADY) else tries + 1
        if tries == TRIES: fail(why)
        time.sleep(max(pause, tries and BACK * 2 ** tries))
    show(True, bool(c.get("pace"))); os._exit(0)
if __name__ == "__main__":
    try: main()
    except Exception as e: fail(f"{type(e).__name__} {e}")
