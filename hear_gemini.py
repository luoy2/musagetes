"""Gemini streaming speech to text, as a filter: what hear.py is for Doubao. It runs where the speech key is, here or on the far side of an ssh.

stdin: one line of JSON {key: a command that prints it, words, url?, model?}, then raw 16 kHz mono s16 sound.
stdout: the lines of hear.py, without words: the service gives no seconds of a word.
Left to itself it makes one text of three sentences with .7 s between them, and cuts in the middle of one when somebody talks on. So the turns are made here: a pause ends
one, and its seconds are ours. The service is told where each begins and ends. It takes no notice of a beginning while the turn before is not finished, and all that is said
then is lost: the next one waits for that, a tenth of a second as a rule. The sound of a turn is kept until its text is there, and a connection that ends gives the whole turn to the next one.
Now and then it finishes a turn without a word, a noise always and a short sentence sometimes, and hears that sound once more as the beginning of the next turn. So such a connection is given up, and another one is asked about that turn, once and at the speed of speech, while the next turns go on.
"""
import array, base64, json, operator, os, re, socket, subprocess, sys, threading, time
from collections import deque
import websocket

URL = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"; MODEL = "gemini-transcribe-live-1"
RATE, STEP = 32000, 3200                       # bytes of a second, and of the tenth of a second that is sent at once
FRAME, TICK = 640, .02                         # bytes and seconds of what is judged at once: a voice, or none
LOW, HIGH = 100, 1000                          # -50 and -30 dB: the bar for a voice lies between them, above the noise of the last ten seconds
PAUSES = ((10, .5), (20, .2), (28, .06), (float("inf"), 0))      # up to so many seconds of a turn, a pause of so many ends it: the seconds inside a turn are only shared out by length
FAST = 4                                       # times the speed of speech at most, also for a finished recording. At 8 the service falls behind. With the answers waited for it is less: listen.py reckons with 2
LATE = 1.5                                     # seconds behind the voice, from which on its guesses are not shown
LONGEST, IDLE = 9 * 60, 90                     # a connection lives for 10 minutes, and for 2 without sound; a turn that begins later than this gets a new one
LAST = 2                                       # seconds that the second answer about a turn has for its words: in 200 turns they came .7 s after our end of it at most, together with the signs. What was said behind it is not finished until then
WAIT, TRIES, BACK = 6, 4, .25                  # seconds for an answer; attempts in a row that may bring no turn to its end; each time twice the pause before the next
BUSY = r"rate.?limit|too many requests|per (minute|second)|quota"          # said first of all: such a text may also speak of keys and credits
REFUSED = r"api.?key|unauthori|authenticat|permission|forbidden"; CREDIT = r"payment required|credits?\b.{0,40}(deplet|exhaust|used up|run out)|(insufficient|not enough|no|out of|used all) (\w+ )?credits?\b"
CAP = "the monthly spending cap is reached"          # the monitor looks for this and the next: nobody is heard until somebody does something
EMPTY = "no credit is left. Buy some at aistudio.google.com/billing, for the project of this key"
BESIDE = threading.Semaphore(4)                # so many turns are asked about once more at the same time
MORE = threading.Condition(threading.RLock()); TURNS = []; SECRET = []; TOP = [0, False]; shown = []          # TOP: the bytes that came in, and whether that was all
class Broken(Exception): pass
def over(t):
    """Why asking again is of no use, or nothing."""
    if re.search(r"(exceed|reach)[^.]*spending cap\b|spending cap\b[^.]*(exceed|reach)", t, re.I): return CAP
    if not re.search(BUSY, t, re.I) and re.search(CREDIT, t, re.I): return EMPTY
def say(v):
    with MORE: sys.stdout.write(json.dumps(v, ensure_ascii=False) + "\n"); sys.stdout.flush()
def fail(t):
    """The last line. A service may repeat a wrong key, or part of it."""
    MORE.acquire()
    for k in SECRET: t = t.replace(k, "…")
    say({"error": "Gemini " + re.sub(r"\bAIza\S+", "AIza…", t)[:200]}); os._exit(0)
def out(c): return subprocess.run(["bash", "-c", c], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()
def tidy(t):
    """It puts spaces between Chinese signs and before a comma. Nothing but spaces is changed."""
    t = re.sub(r"\s+(?=[，。？！、；：…]|[,.;:?!](?!\S))|(?<=[，。？！、；：…])\s+", "", t); return re.sub(r"(?<=[\u3000-\u9fff])\s+(?=[\u3000-\u9fff])", "", t).strip()
def show(last=False):
    """A turn is finished only after all before it."""
    global shown
    us = []; ready = True
    for t in TURNS:
        ready = ready and t["done"]          # also one without words holds up those behind it, as long as it is being asked about
        if t["text"]: us.append({"start": round(t["start"], 2), "end": round(t["end"], 2), "text": t["text"], "definite": ready})
    if us != shown or last: say({"utterances": us, "last": last}); shown = us
class Line:
    """One connection. It hears one turn after the other."""
    def __init__(self, c, key, terms):
        self.since = self.used = time.time(); self.why, self.leaving, self.heard, self.behind = "", False, 0, 0; self.begin(None)
        self.ws = websocket.create_connection(c.get("url") or URL, timeout=WAIT, header=["x-goog-api-key: " + key])
        self.ws.send_close = lambda *_: None          # the library answers a goodbye before it hands over the reason, and the reason is lost when nobody is there any more
        try:
            self.ws.send(json.dumps({"setup": {"model": "models/" + (c.get("model") or MODEL), "generationConfig": {"responseModalities": ["TEXT"]}, "realtimeInputConfig": {"automaticActivityDetection": {"disabled": True}}, "inputAudioTranscription": {"mode": "VERBATIM", **({"customVocabulary": terms} if terms else {})}}}))
            while "setupComplete" not in self.next():
                if time.time() - self.since > 2 * WAIT: raise Broken("did not answer")
        except BaseException: self.close(); raise
        threading.Thread(target=self.listen, daemon=True).start()
    def begin(self, turn): self.turn, self.said, self.begun, self.signs = turn, [], False, {}
    def next(self):
        kind, b = self.ws.recv_data()
        if kind == 8: raise Broken(f"closed early {int.from_bytes(b[:2], 'big') or ''} {b[2:].decode(errors='replace')}".strip())
        j = json.loads(b)
        if e := j.get("error"): raise Broken(str(e.get("message") or e.get("status") or "error") if isinstance(e, dict) else str(e))
        return j
    def listen(self):
        why = "closed early"
        try:
            while True:
                try: j = self.next()
                except websocket.WebSocketTimeoutException: continue                                # nobody speaks
                with MORE: self.take(j); MORE.notify_all()
        except Broken as e: why = str(e)
        except (websocket.WebSocketException, OSError): pass
        except Exception as e: why = f"{type(e).__name__} {e}"
        with MORE: self.why = why; MORE.notify_all()
    def take(self, j):
        c = j.get("serverContent") or {}; t = self.turn
        if "goAway" in j: self.leaving = True
        what = (j.get("voiceActivity") or {}).get("type")
        if what == "ACTIVITY_START": self.begun = True
        if not t or self.heard and not self.begun: return                                                  # words for the turn before, which came late
        if (x := (c.get("inputTranscription") or {}).get("text") or "").strip(): self.said.append(x); self.signs["text"] = time.time()
        elif (x := (c.get("interimInputTranscription") or {}).get("text") or "").strip() and not x.startswith("  "):          # behind more than one space stands what the model makes up, as after a noise: 28 of 576 guesses, and none that was said
            if time.time() - self.behind > 1 and not self.said: t["text"] = tidy(x); show()          # as it is, also when it begins with the end of the turn before: perhaps they did say it twice
        if c.get("generationComplete"): self.signs["final"] = time.time()
        if what == "ACTIVITY_END": self.signs["end"] = time.time()
    def send(self, **v):
        try: self.ws.send(json.dumps({"realtimeInput": v})); self.used = time.time()
        except (websocket.WebSocketException, OSError):
            with MORE: MORE.wait_for(lambda: self.why, .5); raise Broken(self.why or "closed early")                    # who listens may be about to say why
    def old(self): return self.why or self.leaving or time.time() - self.since > LONGEST or time.time() - self.used > IDLE
    def close(self):
        with MORE: self.turn = None                                                          # what it still says does not count any more
        try: self.ws.sock.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError): pass
    def hear(self, t, fast):
        """The turn from its beginning, while it is still being said, until its text is there."""
        with MORE: self.begin(t)
        self.send(activityStart={}); at, clock = 0, time.time()
        while True:
            with MORE:
                MORE.wait_for(lambda: self.why or t["over"] or len(t["sound"]) - at >= STEP)
                if self.why: raise Broken(self.why)
                b = bytes(t["sound"][at:at + STEP]); left = len(t["sound"]) - at - len(b); over = t["over"] and not left
                if TOP[0] - t["at"] - at > LATE * RATE: self.behind = time.time()
            if b: self.send(audio={"data": base64.b64encode(b).decode(), "mimeType": "audio/pcm;rate=16000"})
            at += len(b); clock = max(clock, time.time()) + len(b) / RATE / fast; time.sleep(max(0, clock - time.time()))        # no faster than this, however much has piled up
            if over: break
        self.send(activityEnd={}); end = time.time() + WAIT
        with MORE:
            while len(self.signs) < 3:                                                             # the text, and two that say that it is over. The order is not promised, and noise brings only the last
                now = time.time()
                if self.signs and now > max(self.signs.values()) + (LAST if t["tries"] and not self.said else .5): self.leaving = True; break          # what is missing may still come, and would be taken for the next turn
                if self.why: raise Broken(self.why)
                if now > end: raise Broken("did not answer")
                MORE.wait(.1)
            t["tries"] += 1; self.heard += 1; self.turn = None; x = tidy(" ".join(self.said))
            if not x:
                self.leaving = True
                if t["tries"] < 2: return
            n = TURNS.index(t); joined = n and t["start"] - TURNS[n - 1]["end"] < .5          # a comma at the beginning belongs to one sentence that was cut
            t.update(text=x if joined else re.sub(r"^[，。、；：]+(?=.)", "", x), done=True, sound=b""); show(); MORE.notify_all()
def frames(src):
    held = b""
    while b := src.read1(4800):
        held += b
        while len(held) >= FRAME: yield held[:FRAME]; held = held[FRAME:]
def read(src):
    """Cuts what comes in into turns. Silence is in none of them, because sound is paid for by its length."""
    turn = None; cut = -9; near = deque(maxlen=23); levels = deque(maxlen=500); bar = LOW
    for n, f in enumerate(frames(src)):
        a = array.array("h", f); level = (sum(map(operator.mul, a, a)) / len(a)) ** .5; levels.append(level); at = n * TICK
        if n % 10 == 0 and n >= 50: bar = min(HIGH, max(LOW, 2.5 * sorted(levels)[len(levels) // 10]))
        with MORE:
            TOP[0] = (n + 1) * FRAME
            if turn is None:
                near.append((f, level > bar, at)); voice = [x[2] for x in list(near)[-8:] if x[1]]
                if len(voice) < (1 if at - cut < PAUSES[0][1] else 4): continue            # a click is no voice, but right behind a cut it is the end of a word
                turn = {"start": voice[0], "end": at + TICK, "at": TOP[0] - len(near) * FRAME, "sound": bytearray(b"".join(x[0] for x in near)), "over": False, "text": "", "done": False, "tries": 0}; TURNS.append(turn); near.clear()       # with the third of a second before it
            else:
                turn["sound"] += f; near.append((f, False, at))                              # the silence behind it also stands before the next one, or that would begin with its first word
                if level > bar: turn["end"] = at + TICK; near.clear()
            if at + TICK - turn["end"] >= next(p for s, p in PAUSES if at - turn["start"] < s) - TICK / 2: turn["over"] = True; cut = turn["end"]; turn = None
            MORE.notify_all()
    with MORE:
        if turn: turn["sound"] += bytes(RATE // 5); turn["over"] = True                     # the last word is not cut off at its end
        TOP[1] = True; MORE.notify_all()
def work(c, key, terms, again=None):
    """Hears all turns, one after the other, or this one once more."""
    n = tries = 0; line = None
    while True:
        pause = 0
        try:
            if line and line.old(): line.close(); line = None
            with MORE:
                if n and not line: MORE.wait_for(lambda: len(TURNS) > n or TOP[1])          # only the first connection is made before anybody speaks
                if TOP[1] and len(TURNS) == n: return                                       # nothing is left that could fail
            line = line or Line(c, key, terms)
            with MORE:
                MORE.wait_for(lambda: again or len(TURNS) > n or TOP[1]); t = again or next(iter(TURNS[n:]), None)
                if not t: return
            if line.old():
                if not line.heard and time.time() - line.since < WAIT: raise Broken(line.why or "went away at once")
                continue
            line.hear(t, 1 if again else FAST); n += 1; tries = 0
            if again: return line.close()
            if not t["done"]: threading.Thread(target=safely, args=(once_more, c, key, terms, t), daemon=True).start()          # beside the others, which go on
            continue
        except websocket.WebSocketBadStatusException as e:
            code = e.status_code; body = (e.resp_body or b"").decode(errors="replace"); why = f"HTTP {code}"          # its own text would hold the whole answer
            if x := over(body) or code == 402 and EMPTY: fail(f"{why}, {x}")
            why += next((x for r, x in ((BUSY + "|exhausted", ", the quota is used up"), (REFUSED, ", the key is refused")) if re.search(r, body, re.I)), "")
            if 400 <= code < 500 and code not in (408, 429): fail(why)
            try: pause = min(20, float((e.resp_headers or {}).get("retry-after") or 0))
            except ValueError: pass
        except websocket.WebSocketTimeoutException: why = "did not answer"
        except websocket.WebSocketConnectionClosedException: why = "closed early"
        except Broken as e:
            why = str(e)
            if x := over(why): fail(x)
            if re.search(REFUSED, why, re.I) and not re.search(BUSY, why, re.I): fail(why)
        except (websocket.WebSocketException, OSError, ValueError) as e: why = f"{type(e).__name__} {e}"
        line and line.close(); line = None; tries += 1
        if tries == TRIES: fail(why)
        time.sleep(max(pause, BACK * 2 ** (tries - 1)))
def once_more(*a):
    with BESIDE: work(*a)
def safely(f, *a):
    try: f(*a)
    except Exception as e: fail(f"{type(e).__name__} {e}")
def main():
    src = sys.stdin.buffer; c = json.loads(src.readline()); key = out(c["key"])
    if not key: fail("the command for the key printed nothing")
    SECRET.append(key); terms = list(dict.fromkeys(w for x in c.get("words") or [] if (w := " ".join(x.split()))))[:100]
    threading.Thread(target=safely, args=(read, src), daemon=True).start(); work(c, key, terms)
    with MORE: MORE.wait_for(lambda: all(t["done"] for t in TURNS)); say({"fed": True}); show(True); os._exit(0)          # not before: until then something may have to go out once more
if __name__ == "__main__": safely(main)
