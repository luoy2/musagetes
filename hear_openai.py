"""OpenAI streaming speech to text, as a filter: what hear.py is for Doubao. It runs where the speech key is, here or on the far side of an ssh.

stdin: one line of JSON {key: a command that prints it, words, url?, model?, pace?, most?}, then raw 24 kHz mono s16 sound, the only rate the service takes.
stdout: the lines of hear.py, without words: the service gives no seconds at all, and its live model does not say where a sentence ends.
So both are made here: a pause ends a turn, and a turn is an utterance. Silence is not sent, because sound is paid for by its length.
"""
import array, base64, json, operator, os, re, subprocess, sys, threading, time
from collections import deque
import websocket

URL = "wss://api.openai.com/v1/realtime?intent=transcription"; MODEL = "gpt-live-transcribe"
FRAME, TICK = 960, .02                         # bytes and seconds of what is judged at once: a voice, or none
LOW, HIGH = 100, 1000                          # -50 and -30 dB: the bar for a voice lies between them, above the noise of the last ten seconds
PAUSES = ((10, .5), (20, .2), (28, .06), (float("inf"), 0))      # up to so many seconds of a turn, a pause of so many ends it: the seconds inside a turn are only shared out by length
LONGEST = 50 * 60                              # a connection lives for 60 minutes; a turn that begins later than this gets a new one
LOCK = threading.RLock(); TURNS = []; SECRET = []; shown = []
def say(v): sys.stdout.write(json.dumps(v, ensure_ascii=False) + "\n"); sys.stdout.flush()
def fail(t):
    """The last line. The service repeats part of a wrong key in its message."""
    LOCK.acquire()
    for k in SECRET: t = t.replace(k, "…")
    say({"error": "OpenAI " + re.sub(r"\bsk-\S+", "sk-…", t)[:200]}); os._exit(0)
def out(c): return subprocess.run(["bash", "-c", c], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()
def show(last=False):
    """A turn counts as finished once all before it are: completions come in any order, and who reads this goes on after the last finished one."""
    global shown
    us, done = [], True
    for t in TURNS:
        done = done and t["done"]
        if t["text"].strip(): us.append({"start": round(t["start"], 2), "end": round(t["end"], 2), "text": t["text"].strip(), "definite": done})
    if us != shown or last: say({"utterances": us, "last": last}); shown = us
class Line:
    """One connection. Every turn becomes an item there. Its text may come before the service says which item it is; until then it belongs to the first turn without one."""
    def __init__(self, c, key):
        self.since = time.time(); self.open, self.ids, self.text, self.final = [], {}, {}, set(); self.old = self.gone = False; self.ready = threading.Event(); model = c.get("model") or MODEL
        self.ws = websocket.create_connection(c.get("url") or URL, timeout=30, header=["Authorization: Bearer " + key]); self.ws.settimeout(None)
        hints = {} if re.search("whisper|4o", model) else {"languages": ["zh-cn", "en"], "keywords": list(dict.fromkeys(w for x in c.get("words") or [] if (w := re.sub(r"[<>\s]+", " ", x).strip())))}      # those take neither; one of these signs in a keyword and all is refused
        self.send(type="session.update", session={"type": "transcription", "audio": {"input": {"format": {"type": "audio/pcm", "rate": 24000}, "transcription": {"model": model, **{k: v for k, v in hints.items() if v}}, "turn_detection": None}}})
        threading.Thread(target=self.listen, daemon=True).start()
        if not self.ready.wait(30): fail("did not answer")
    def send(self, **v):
        try: self.ws.send(json.dumps(v))
        except (websocket.WebSocketException, OSError): time.sleep(.5); fail("closed early")       # who listens may be about to say why
    def quiet(self): return not self.open and self.final >= set(self.ids)
    def leave(self):
        """Another one takes the next turn. This one ends when its last words are there."""
        self.old = True
        try: self.quiet() and not self.gone and self.ws.send_close()
        except (websocket.WebSocketException, OSError): pass
    def recv(self):
        try: return self.ws.recv()
        except (websocket.WebSocketException, OSError): return ""
    def listen(self):
        try:
            while m := self.recv():
                with LOCK: self.take(json.loads(m))
            with LOCK:
                self.gone = True
                if not (self.ready.is_set() and self.quiet()): fail("closed early")               # with nothing under way it is no loss: the next turn gets a new one
        except Exception as e: fail(f"{type(e).__name__} {e}")
    def take(self, j):
        kind, i = j.get("type", "").removeprefix("conversation.item.input_audio_transcription."), j.get("item_id")
        if kind == "session.updated": return self.ready.set()
        if kind in ("error", "failed"): e = j.get("error") or {}; fail(f"{e.get('code') or e.get('type') or ''} {e.get('message') or ''}")
        if kind == "input_audio_buffer.committed" and self.open: self.ids[i] = self.open.pop(0)                 # turns are confirmed in the order they were sent
        elif kind == "delta" and i not in self.final: self.text[i] = self.text.get(i, "") + (j.get("delta") or "")
        elif kind == "completed": self.text[i] = j.get("transcript") or ""; self.final.add(i)
        else: return
        for t in self.open: t["text"] = ""
        for t, k in [*zip(self.open, [k for k in self.text if k not in self.ids]), *([(self.ids[i], i)] if i in self.ids else [])]: t.update(text=self.text.get(k, ""), done=k in self.final and k in self.ids)
        show()
        if self.old: self.leave()
def frames(src):
    held = b""
    while b := src.read1(4800):
        held += b
        while len(held) >= FRAME: yield held[:FRAME]; held = held[FRAME:]
def main():
    src = sys.stdin.buffer; c = json.loads(src.readline()); key = out(c["key"]); most = c.get("pace") or c.get("most"); clock = time.time()
    if not key: fail("the command for the key printed nothing")
    SECRET.append(key); line = Line(c, key); turn = None; near = deque(maxlen=23); levels = deque(maxlen=500); bar = LOW; held = b""
    def send(b):
        nonlocal clock
        line.send(type="input_audio_buffer.append", audio=base64.b64encode(b).decode())
        if most: clock = max(clock, time.time()) + len(b) / 48000 / most; time.sleep(max(0, clock - time.time()))                  # no faster than this, however much has piled up
    for n, f in enumerate(frames(src)):
        a = array.array("h", f); level = (sum(map(operator.mul, a, a)) / len(a)) ** .5; levels.append(level); at = n * TICK
        if n % 10 == 0 and n >= 50: bar = min(HIGH, max(LOW, 2.5 * sorted(levels)[len(levels) // 10]))
        if turn is None:
            near.append((f, level > bar, at)); voice = [x[2] for x in list(near)[-8:] if x[1]]
            if len(voice) < 4: continue                                                    # a click is no voice
            turn = {"start": voice[0], "end": at + TICK, "text": "", "done": False}
            while True:
                with LOCK:
                    if not line.gone and time.time() - line.since < LONGEST: TURNS.append(turn); line.open.append(turn); break
                    line.leave()
                line = Line(c, key)
            held = b"".join(x[0] for x in near); near.clear()                                # with the third of a second before it
        else:
            held += f
            if level > bar: turn["end"] = at + TICK
        over = at + TICK - turn["end"] >= next(p for s, p in PAUSES if at - turn["start"] < s) - TICK / 2
        if over or len(held) >= 4800: send(held); held = b""
        if over: line.send(type="input_audio_buffer.commit"); turn = None
    if turn: send(held + bytes(9600))                                                      # the last word is not cut off at its end
    with LOCK: say({"fed": True})
    if turn: line.send(type="input_audio_buffer.commit")
    while not all(t["done"] for t in TURNS): time.sleep(.02)
    with LOCK: show(True); os._exit(0)
if __name__ == "__main__":
    try: main()
    except websocket.WebSocketBadStatusException as e: fail(f"HTTP {e.status_code}")                 # its text would hold the whole answer
    except Exception as e: fail(f"{type(e).__name__} {e}")
