"""The speech services: which one is started, and the filters of OpenAI and Grok against stand-ins that speak the documented events. No service that costs money is called. Run with .venv/bin/python -m unittest test_hear"""
import array, base64, hashlib, json, math, os, random, re, select, socket, struct, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock
os.environ["MUSAGETES_PORT"] = "58510"
import test_flow                               # first: it names a state folder and a database of its own
from urllib.parse import parse_qs
import config, hear, listen, rules
from test_flow import sql
with socket.create_server(("127.0.0.1", 0)) as free: PORT = free.getsockname()[1]          # one of its own: these tests may run in two folders at once, and one must not call the stand-in of the other
HERE = Path(__file__).resolve().parent; KEY = "sk-test-0123456789"; URL = f"ws://127.0.0.1:{PORT}/v1/realtime?intent=transcription"; TEXT = ["第一条可以。", "标题改短。", "删掉这张图。", "再说一遍。", "好。", "最后一句。"]
setUpModule, tearDownModule = test_flow.setUpModule, test_flow.tearDownModule
def tone(k, t, rate=24000): return array.array("h", (int(9000 * math.sin(2 * math.pi * (300 + 100 * k) * i / rate)) for i in range(int(t * rate))))
def sound(*parts, noise=0, rate=24000):
    """(seconds, None) is silence, (seconds, k) the voice that says TEXT[k]."""
    a = array.array("h"); r = random.Random(1)
    for t, k in parts: a += array.array("h", bytes(int(t * rate) * 2)) if k is None else tone(k, t, rate)
    return (array.array("h", (x + int(r.gauss(0, noise)) for x in a)) if noise else a).tobytes()
def said(b):
    """Which voices are in this sound."""
    a = array.array("h", b); out = []
    for at in range(0, len(a) - 1199, 1200):
        x = a[at:at + 1200]
        if max(map(abs, x)) > 6000 and min(sum(map(abs, x[j:j + 300])) for j in range(0, 1200, 300)) > 600000: out.append(round((sum(p < 0 <= q for p, q in zip(x, x[1:])) * 20 - 300) / 100))
    return "".join(TEXT[k] for n, k in enumerate(out) if 0 <= k < len(TEXT) and k not in out[:n])

class Server:
    """A WebSocket server, and nothing about speech."""
    def open(self): self.heads, self.closed, self.lock = [], 0, threading.Lock(); self.s = socket.create_server(("127.0.0.1", PORT)); threading.Thread(target=self.serve, daemon=True).start()
    def close(self): self.s.close()
    def serve(self):
        while True:
            try: c = self.s.accept()[0]
            except OSError: return
            threading.Thread(target=self.meet, args=(c,), daemon=True).start()
    def write(self, c, v):
        b = json.dumps(v).encode()
        with self.lock: c.sendall(bytes([0x81]) + (bytes([len(b)]) if len(b) < 126 else b"\x7e" + struct.pack(">H", len(b))) + b)
    def refused(self, n): return self.status and (self.status, "", f"Incorrect API key provided: {KEY}")
    def meet(self, c):
        f = c.makefile("rb"); head = b""
        while not head.endswith(b"\r\n\r\n"): head += f.readline() or b"\r\n\r\n"
        self.heads.append(head.decode()); n = len(self.heads)
        if no := self.refused(n): c.sendall(b"HTTP/1.1 %d No\r\n%sContent-Length: %d\r\n\r\n%s" % (no[0], no[1].encode(), len(no[2]), no[2].encode())); return c.close()
        key = re.search(rb"Sec-WebSocket-Key: (\S+)", head)[1]; c.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest()) + b"\r\n\r\n")
        try: self.talk(c, n, self.frames(c, f))
        except OSError: pass
        try: c.shutdown(socket.SHUT_RDWR)
        except OSError: pass
        c.close()
    def frames(self, c, f):
        while h := f.read(2):
            size = h[1] & 127; size = struct.unpack(">H", f.read(2))[0] if size == 126 else struct.unpack(">Q", f.read(8))[0] if size == 127 else size; m = f.read(4); b = f.read(size); b = (int.from_bytes(b, "big") ^ int.from_bytes((m * (size // 4 + 1))[:size], "big")).to_bytes(size, "big")
            if h[0] & 15 == 8: self.closed += 1; c.sendall(b"\x88\x00"); return
            yield h[0] & 15, b

class Far(Server):
    """What stands in for OpenAI. how(server, connection, item, text) answers a turn; the default does it as documented."""
    def __init__(self, how=None, status=None, idle=None, refuse=None): self.how, self.status, self.idle, self.refuse = how or (lambda s, c, i, t: s.completed(c, i, t)), status, idle, refuse; self.sessions, self.turns, self.sent = [], [], 0; self.open()
    def say(self, c, kind, **v): self.write(c, {"type": kind, "event_id": "e", **v})
    def delta(self, c, i, t): self.say(c, "conversation.item.input_audio_transcription.delta", item_id=i, content_index=0, delta=t)
    def completed(self, c, i, t): self.say(c, "conversation.item.input_audio_transcription.completed", item_id=i, content_index=0, transcript=t, usage={"type": "duration", "seconds": 1})
    def talk(self, c, n, frames):
        self.say(c, "session.created", session={}); held = b""; k = 0; begun = False
        for _, b in frames:
            j = json.loads(b); item = f"item_{n}_{k}"
            if j["type"] == "session.update":
                self.sessions.append(j["session"])
                if self.refuse: self.say(c, "error", error=self.refuse)
                else: self.say(c, "session.updated", session=j["session"])
            elif j["type"] == "input_audio_buffer.append":
                b = base64.b64decode(j["audio"]); held += b; self.sent += len(b)
                if not begun and (t := said(held)): begun = True; self.delta(c, item, t[:2])                      # the words come while the turn goes on, before its item is confirmed
            elif j["type"] == "input_audio_buffer.commit":
                assert len(held) >= 4800, "buffer too small"
                self.say(c, "input_audio_buffer.committed", item_id=item, previous_item_id=None); self.turns.append(len(held) / 48000); self.how(self, c, item, said(held)); held = b""; k += 1; begun = False
                if self.idle: time.sleep(self.idle); break

class Talker(Server):
    """What stands in for Grok, by its stt-streaming.ws.json. A Chinese sign lasts .2 s and an English word .4 s from where its voice begins, so sound that is left out or sent twice shows in the words.
    life: the seconds of sound after which a connection is gone, for all or [for the first, ...]; bye: what it says then. chunks: the last chunk of an utterance is not the whole of it. bare: no punctuation. draft: what it takes a word for at first, a second too early. hollow: it says of silence too that it is finished. wordless: text and nothing else.
    last: what transcript.done holds, "" or "rest" or "all"."""
    LINES = [*TEXT, "Then send it.", "Make it short."]
    def __init__(self, status=None, life=None, bye=None, mute=False, chunks=False, bare=False, draft=None, last="", hollow=False, wordless=False): self.hollow, self.wordless = hollow, wordless; self.status, self.life, self.bye, self.mute, self.chunks, self.bare, self.draft, self.last = status, life, bye, mute, chunks, bare, draft, last; self.asked, self.got, self.early = [], [], False; self.open()
    def refused(self, n): return self.status(n, self.heads[-1]) if callable(self.status) else super().refused(n)
    def words(self, k, a, length=99):
        """Of a voice that began at a, as much as can be heard in so many seconds."""
        out = []; at = 0
        for w in re.findall(r"[A-Za-z]+\.?|[\u4e00-\u9fff][。？！，]?", self.LINES[k]):
            d = .4 if w[0] < "z" else .2
            if at + d / 2 < length: out.append({"text": w.strip("。.") if self.bare else w, "start": round(a + at, 3), "end": round(a + at + d, 3)})
            at += d
        return out
    def text(self, ws): return "".join((" " if n and w["text"][0] < "z" and ws[n - 1]["text"][0] < "z" else "") + w["text"] for n, w in enumerate(ws))
    def tell(self, c, runs, final, over, now):
        ws = [w for k, a, b in runs for w in self.words(k, a, b - a)]; a = runs[0][1] if runs else max(0, now - 3)
        if final: self.known += [] if over and not self.chunks and len(runs) > 1 else ws
        elif self.draft: ws = [{"text": self.draft, "start": round(w["start"] - 1, 3), "end": round(w["end"] - 1, 3)} for w in ws]
        self.write(c, {"type": "transcript.partial", "text": self.text(ws), "words": [] if self.wordless else ws, "is_final": final, "speech_final": over, "start": round(a, 3), "duration": round(now - a, 3)})
    def voice(self, b):
        x = array.array("h", b)
        return round((sum(p < 0 <= q for p, q in zip(x, x[1:])) * 20 - 300) / 100) if max(map(abs, x)) > 6000 and min(sum(map(abs, x[j:j + 200])) for j in range(0, 800, 200)) > 400000 else None
    def talk(self, c, n, frames):
        q = parse_qs(self.heads[n - 1].split()[1].partition("?")[2]); self.asked.append(q); got = bytearray(); self.got.append(got); self.known = []; runs = []; quiet = now = i = 0; life = self.life[n - 1] if isinstance(self.life, list) and n <= len(self.life) else None if isinstance(self.life, list) else self.life
        if self.mute: next(frames, None); return
        self.early = self.early or bool(select.select([c], [], [], .1)[0]); self.write(c, {"type": "transcript.created", "id": "x"})
        for kind, b in frames:
            if kind == 1:
                assert json.loads(b) == {"type": "audio.done"}, b
                if runs and self.last != "rest": self.tell(c, runs[-1:] if self.chunks else runs, True, True, now)
                ws = {"": [], "all": self.known, "rest": [w for k, a, b in runs for w in self.words(k, a, b - a)]}[self.last]; return self.write(c, {"type": "transcript.done", "text": self.text(ws), "words": [] if self.wordless else ws, "duration": now})
            got += b
            while len(got) >= (i + 1) * 1600:
                k = self.voice(got[i * 1600:(i + 1) * 1600]); i += 1; now = i / 20
                if k is not None:
                    quiet = 0
                    if runs and runs[-1][0] == k: runs[-1][2] = now
                    else: runs and self.tell(c, runs[-1:], True, False, now - .05); runs.append([k, now - .05, now])
                    if i % 4 == 0 and q.get("interim_results") == ["true"]: self.tell(c, runs[-1:], False, False, now)
                else:
                    quiet += 1
                    if self.hollow and not runs and (i == 2 or i % 10 == 0): self.tell(c, [], True, True, now)
                    if runs and quiet * 50 >= int(q.get("endpointing", ["400"])[0]): self.tell(c, runs[-1:] if self.chunks else runs, True, True, now); runs = []
                if life and now >= life:
                    if isinstance(self.bye, bytes): c.sendall(bytes([0x88, len(self.bye)]) + self.bye)
                    elif self.bye: self.write(c, {"type": "error", "message": self.bye})
                    return

class Case(test_flow.Base):
    def setUp(self):
        super().setUp(); self.addCleanup(lambda: config.CONFIG.unlink(missing_ok=True)); self.speech(vendor="openai", key_command=f"echo {KEY}", url=URL)
    def speech(self, **c): config.CONFIG.write_text(json.dumps({"speech": c}))
    def far(self, *a, **kw): f = Far(*a, **kw); self.addCleanup(f.close); return f
    def hear(self, b, hints=(), **kw):
        p = listen.hearing(list(hints), **{"pace": 50, **kw}); out = p.communicate(b, timeout=30)[0]; return [json.loads(l) for l in out.splitlines()]
    def texts(self, l): return [u["text"] for u in l["utterances"]]
    def over_ssh(self, vendor, url, b):
        """Only a python3 with websocket-client is there: the filter comes with the call, and the key goes neither way."""
        d = Path(tempfile.mkdtemp(dir=test_flow.TMP)); (d / "ssh").write_text(f'#!/bin/sh\necho "$@" > {d}/args\nshift 4; [ "$1" = far ] || exit 1; shift\nexec sh -c "$*"\n'); (d / "python3").write_text(f'#!/bin/sh\nexec {sys.executable} "$@"\n'); [(d / n).chmod(0o755) for n in ("ssh", "python3")]
        self.speech(vendor=vendor, key_command=f"echo {KEY}", url=url, ssh="far")
        with mock.patch.dict(os.environ, PATH=f"{d}:{os.environ['PATH']}"): ls = self.hear(b)
        self.assertNotIn(KEY, (d / "args").read_text()); return self.texts(ls[-1])

class OpenAI(Case):
    def test_a_pause_ends_a_turn_and_the_seconds_are_ours(self):
        f = self.far(); ls = self.hear(sound((3, None), (1.2, 0), (.3, None), (1, 1), (.8, None), (.9, 2), (4, None)), ["批准", "a<b>\nc", " ", "批准"]); us = ls[-1]["utterances"]; self.assertEqual((ls[-1]["last"], self.texts(ls[-1])), (True, [TEXT[0] + TEXT[1], TEXT[2]]))
        for u, (a, b) in zip(us, ((3, 5.5), (6.3, 7.2))): self.assertAlmostEqual(u["start"], a, delta=.05); self.assertAlmostEqual(u["end"], b, delta=.05); self.assertEqual((u["definite"], set(u)), (True, {"start", "end", "text", "definite"}))
        self.assertEqual(f.sessions, [{"type": "transcription", "audio": {"input": {"format": {"type": "audio/pcm", "rate": 24000}, "transcription": {"model": "gpt-live-transcribe", "languages": ["zh-cn", "en"], "keywords": ["批准", "a b c"]}, "turn_detection": None}}}])
        self.assertIn("GET /v1/realtime?intent=transcription ", f.heads[0]); self.assertIn(f"Authorization: Bearer {KEY}\r\n", f.heads[0]); self.assertLess(f.sent / 48000, 5.3)      # of 11.2 s, what lies between the turns costs nothing
        self.assertEqual([l for l in ls if l.get("fed")], [{"fed": True}]); early = [l["utterances"][-1] for l in ls if l.get("utterances") and not l["utterances"][-1]["definite"]]; self.assertTrue([u for u in early if u["text"] == "第一" and round(u["start"], 1) == 3 and u["end"] < 5], early)        # while it is still being said
    def test_completions_in_any_order(self):
        """The reader goes on after the last finished one, so nothing may slip in before it later."""
        late = []
        def how(s, c, i, t):
            late.append((i, t))
            if len(late) == 3: s.completed(c, *late[2]); time.sleep(.2); s.completed(c, *late[1]); time.sleep(.2); s.completed(c, *late[0])
        self.far(how); ls = [l for l in self.hear(sound((.5, None), (.8, 0), (.7, None), (.8, 1), (.7, None), (.8, 2), (1, None))) if "utterances" in l]; self.assertEqual(self.texts(ls[-1]), TEXT[:3]); self.assertIn([False] * 3, [[u["definite"] for u in l["utterances"]] for l in ls if TEXT[2] in self.texts(l)])
        kept = []
        for l in ls:
            for u in l["utterances"][len(kept):]:
                if not u["definite"]: break
                kept.append(u)
            self.assertEqual(l["utterances"][:len(kept)], kept)
        self.assertEqual([u["text"] for u in kept], TEXT[:3])
    def test_a_turn_without_words_takes_no_place(self): self.far(lambda s, c, i, t: s.completed(c, i, "" if t == TEXT[0] else t)); self.assertEqual(self.texts(self.hear(sound((.8, 0), (.7, None), (.8, 1)))[-1]), [TEXT[1]])
    def test_silence_costs_nothing(self): f = self.far(); self.assertEqual(self.hear(sound((5, None), noise=20)), [{"fed": True}, {"utterances": [], "last": True}]); self.assertEqual((f.sent, f.turns), (0, [])); self.assertEqual(self.hear(b"")[-1], {"utterances": [], "last": True})
    def test_noise_does_not_hide_the_pauses(self): f = self.far(); self.assertEqual(self.texts(self.hear(sound((2, None), (1, 0), (.8, None), (1, 1), (2, None), noise=250))[-1])[-2:], TEXT[:2])
    def test_a_voice_without_a_pause_is_cut_all_the_same(self): f = self.far(); ls = self.hear(sound((33, 0))); self.assertEqual(len(f.turns), 2); self.assertAlmostEqual(f.turns[0], 28, delta=.2); self.assertAlmostEqual(ls[-1]["utterances"][1]["start"], 28, delta=.1)
    def test_errors_name_the_service_and_never_the_key(self):
        b = sound((.8, 0), (.7, None), (.8, 1))
        for kw, text in (({"status": 401}, "OpenAI HTTP 401"), ({"refuse": {"type": "invalid_request_error", "code": "invalid_api_key", "message": f"Incorrect API key provided: {KEY}, sk-pro***89."}}, "OpenAI invalid_api_key Incorrect API key provided: …, sk-…"),
                         ({"how": lambda s, c, i, t: s.say(c, "error", error={"type": "server_error", "code": None, "message": "try again"})}, "OpenAI server_error try again"),
                         ({"how": lambda s, c, i, t: s.say(c, "conversation.item.input_audio_transcription.failed", item_id=i, content_index=0, error={"code": "x", "message": "y"})}, "OpenAI x y"),
                         ({"how": lambda s, c, i, t: c.shutdown(socket.SHUT_RDWR)}, "OpenAI closed early")):
            f = Far(**kw)
            try: self.assertEqual(self.hear(b)[-1], {"error": text})
            finally: f.close()
        self.speech(vendor="openai", key_command="false", url=URL); self.assertEqual(self.hear(b), [{"error": "OpenAI the command for the key printed nothing"}]); self.speech(vendor="openai", key_command=f"echo {KEY}", url=URL); self.assertIn("OpenAI ConnectionRefusedError", self.hear(b)[-1]["error"])
    def test_a_connection_that_ends_between_two_turns_is_no_loss(self):
        def how(s, c, i, t): s.completed(c, i, t)
        f = self.far(how, idle=.05); b = [sound((.8, 0), (.7, None)), sound((.8, 1), (.7, None))]; p = listen.hearing([], most=50); p.stdin.write(b[0]); p.stdin.flush(); time.sleep(1.2); self.assertEqual(self.texts(json.loads(p.communicate(b[1], timeout=20)[0].splitlines()[-1])), TEXT[:2]); self.assertEqual(len(f.heads), 2, (f.heads, f.turns, f.sessions))
    def test_an_old_connection_gives_way_and_still_says_its_last_words(self):
        f = self.far(lambda s, c, i, t: threading.Timer(.4, s.completed, (c, i, t)).start()); r = subprocess.run([sys.executable, "-c", "import hear_openai as h; h.LONGEST = .3; h.main()"], input=json.dumps({"key": f"echo {KEY}", "url": URL, "most": 3}).encode() + b"\n" + sound((.8, 0), (.7, None), (.8, 1), (.7, None), (.8, 2), (.7, None)), capture_output=True, cwd=HERE, timeout=30)
        l = json.loads(r.stdout.splitlines()[-1]); self.assertEqual((self.texts(l), l["last"]), (TEXT[:3], True)); self.assertGreater(len(f.heads), 1); self.assertEqual(sum(f.turns) > 2, True); self.assertGreater(f.closed, 0)
    def test_another_model_gets_only_the_hints_it_takes(self):
        f = self.far(); self.speech(vendor="openai", key_command=f"echo {KEY}", url=URL, model="gpt-realtime-whisper"); self.hear(sound((.8, 0)), ["批准"]); self.assertEqual(f.sessions[0]["audio"]["input"]["transcription"], {"model": "gpt-realtime-whisper"})
    def test_on_the_far_side_of_an_ssh(self): self.far(); self.assertEqual(self.over_ssh("openai", URL, sound((.8, 0))), TEXT[:1])
    def test_a_finished_recording(self):
        f = self.far(); w = test_flow.TMP / "a.wav"; subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", "-", str(w)], input=sound((1, 0), (.8, None), (1, 1)), check=True); r = listen.asr([w, w], ["批准"]); self.assertEqual([[x["text"] for x in y] for y in r], [TEXT[:2]] * 2)
        f.how = lambda s, c, i, t: c.shutdown(socket.SHUT_RDWR)
        with self.assertRaisesRegex(RuntimeError, "^OpenAI closed early$"): listen.asr([w], [])

GROK = f"ws://127.0.0.1:{PORT}/v1/stt"
class Grok(Case):
    def setUp(self): super().setUp(); self.speech(vendor="grok", key_command=f"echo {KEY}", url=GROK)
    def far(self, *a, **kw): f = Talker(*a, **kw); self.addCleanup(f.close); return f
    def sound(self, *parts, **kw): return sound(*parts, rate=16000, **kw)
    def tuned(self, b, code="", hints=(), **kw):
        """The filter with shorter times."""
        r = subprocess.run([sys.executable, "-c", f"import hear_grok as h; {code}; h.main()"], input=json.dumps({"key": f"echo {KEY}", "url": GROK, "words": list(hints), "pace": 50, **kw}).encode() + b"\n" + b, capture_output=True, cwd=HERE, timeout=60); self.assertEqual(r.stderr, b""); return [json.loads(l) for l in r.stdout.splitlines()]
    def check(self, f, us, *said):
        """These voices and no others, each word once and where it was in the recording."""
        ws = [w for u in us for w in u["words"]]; want = [w for k, at in said for w in f.words(k, at)]; self.assertEqual([w[2] for w in ws], [w["text"] for w in want])
        for w, x in zip(ws, want): self.assertAlmostEqual(w[0], x["start"], delta=.06, msg=(w, x)); self.assertAlmostEqual(w[1], x["end"], delta=.06, msg=(w, x))
        self.assertTrue(all(u["definite"] and rules.spoken(u) and abs(u["start"] - u["words"][0][0]) < .01 and abs(u["end"] - u["words"][-1][1]) < .01 for u in us), us)
    def test_words_have_their_seconds(self):
        f = self.far(); b = self.sound((3, None), (1.2, 0), (.2, None), (1, 1), (.8, None), (1.2, 2), (2, None)); ls = self.hear(b, ["批准", "a\nb", " ", "批准"]); us = ls[-1]["utterances"]
        self.assertEqual((ls[-1]["last"], self.texts(ls[-1])), (True, [TEXT[0] + TEXT[1], TEXT[2]])); self.check(f, us, (0, 3), (1, 4.4), (2, 6.2)); self.assertEqual([l for l in ls if "fed" in l], [{"fed": True}]); self.assertEqual((bytes(f.got[0]), len(f.heads), f.early), (b, 1, False))
        self.assertEqual(f.asked, [{"sample_rate": ["16000"], "encoding": ["pcm"], "interim_results": ["true"], "endpointing": ["500"], "filler_words": ["true"], "keyterm": ["批准", "a b"]}]); self.assertIn(f"Authorization: Bearer {KEY}\r\n", f.heads[0]); self.assertNotIn(KEY, f.heads[0].splitlines()[0])
        early = [l["utterances"][-1] for l in ls if l.get("utterances") and not l["utterances"][-1]["definite"]]; self.assertTrue([u for u in early if u["text"] == "第一条" and u["words"][0][0] == 3], early); self.assertTrue([u for u in early if u["text"].startswith(TEXT[0] + "标")], early)      # the second chunk stands behind the first
        ls = self.hear(b, pace=None, most=50); told = [u["text"] for l in ls for u in l.get("utterances", []) if u["definite"] and "words" in u]; self.assertEqual(told, [TEXT[0] + TEXT[1], TEXT[2]])         # live, a finished one gives its words once
    def test_a_connection_that_breaks_off_loses_nothing_and_repeats_nothing(self):
        """In the middle of a word. Also with a start of its own, as when another worker goes on."""
        f = self.far(life=[4.1]); b = self.sound((.5, None), (1.2, 0), (1.5, None), (1.2, 2), (.7, None), (1, 1), (1, None)); ls = self.hear(b); self.check(f, ls[-1]["utterances"], (0, .5), (2, 3.2), (1, 5.1)); self.assertEqual(len(f.heads), 2); self.assertEqual(bytes(f.got[1]), b[int(2.9 * 32000):])      # not before the last finished word, and without the silence behind it
        self.assertTrue(any("删" in t for l in ls if not l.get("last") for t in self.texts(l)[1:] if "utterances" in l))
        for life, hollow in ((3.25, False), (3.6, True), (5.45, True)):                                 # before anything was said about the voice; and the next one begins with an empty result
            f.hollow = hollow; f.life = [None] * len(f.heads) + [life]; self.check(f, self.hear(b)[-1]["utterances"], (0, .5), (2, 3.2), (1, 5.1))
        f.life = [None] * len(f.heads) + [2.3]; self.check(f, self.hear(self.sound((.5, None), (1.2, 0), (1, 1), (1, None)))[-1]["utterances"], (0, .5), (1, 1.7))              # in the second chunk of an utterance
        n = len(f.heads); f.hollow = False; f.life = [None] * n + [2.1]; m = subprocess.run(["ffmpeg", "-v", "error", "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "-", "-c:a", "aac", "-f", "adts", "pipe:1"], input=b, capture_output=True, check=True).stdout; ear = test_flow.REAL_EAR([], 2); self.addCleanup(ear.stop); ear.add(m); ear.close(); self.assertTrue(ear.ended.wait(20)); self.assertIsNone(ear.error); self.assertEqual(len(f.heads), n + 2)
        self.assertEqual([u["text"] for u in ear.utts], [TEXT[2], TEXT[1]])
        for u, a in zip(ear.utts, (3.2, 5.1)): self.assertAlmostEqual(u["words"][0][0], a, delta=.12); self.assertAlmostEqual(u["start"], a, delta=.12)
    def test_a_service_that_closes_every_few_seconds(self):
        said = [(k, 1 + 2.2 * n) for n, k in enumerate((0, 1, 2, 3, 5, 0, 2, 1))]; b = self.sound((1, None), *(p for k, _ in said for p in ((1.2, k), (1, None))))
        for bye in (None, b"\x03\xe8time is over", "stream timeout"):
            f = Talker(life=2.6, bye=bye)
            try: self.check(f, self.hear(b)[-1]["utterances"], *said); self.assertGreater(len(f.heads), 5)
            finally: f.close()
    def test_it_gives_up_when_it_gets_no_further(self):
        b = self.sound((1.2, 0), (1, None))
        for kw, text in (({}, "closed early"), ({"bye": b"\x03\xf3broken"}, "closed early 1011 broken"), ({"bye": "pipeline failure"}, "pipeline failure")):
            f = Talker(life=.4, **kw)
            try: self.assertIn(self.tuned(b, "h.BACK = .01")[-1]["error"], ["Grok " + text] + ([] if kw else ["Grok ConnectionResetError [Errno 54] Connection reset by peer"])); self.assertEqual(len(f.heads), 4)      # without a goodbye the system may name it first
            finally: f.close()
        self.assertIn("Grok ConnectionRefusedError", self.tuned(b, "h.BACK = .01")[-1]["error"])
    def test_the_reason_is_known_also_when_who_gave_it_is_gone_at_once(self):
        f = Talker(life=.4, bye=b"\x03\xf3broken")
        try: self.assertEqual(self.tuned(self.sound((1.2, 0)), "h.BACK = .01; h.websocket.WebSocket.send_close = lambda *a: open('/nobody/there')")[-1], {"error": "Grok closed early 1011 broken"})
        finally: f.close()
    def test_silence_is_not_sent_again_and_is_no_failure(self):
        f = self.far(life=4); b = self.sound((30, None), (1.2, 0), (9, None)); p = listen.hearing([], pace=100)
        for at in range(0, len(b), 8000): p.stdin.write(b[at:at + 8000]); p.stdin.flush(); time.sleep(.005)                      # as it comes from somebody who reads and says nothing
        self.check(f, json.loads(p.communicate()[0].splitlines()[-1])["utterances"], (0, 30)); self.assertGreater(len(f.heads), 5); self.assertLess(sum(map(len, f.got)) / 32000, 46)
        self.assertEqual(self.hear(self.sound((9, None)))[-1], {"utterances": [], "last": True}); n = len(f.heads); self.assertEqual(self.hear(b""), [{"fed": True}, {"utterances": [], "last": True}]); self.assertEqual(len(f.heads), n)
    def test_noise_that_was_found_empty_is_not_sent_again(self): f = self.far(life=4, hollow=True); self.assertEqual(self.hear(self.sound((20, None), noise=300))[-1], {"utterances": [], "last": True}); self.assertLess(sum(map(len, f.got)) / 32000, 25)
    def test_another_language_in_the_middle(self):
        """No language is asked for: with one, the service leans towards it."""
        f = self.far(); us = self.hear(self.sound((.5, None), (1.2, 0), (.1, None), (1.2, 6), (.1, None), (1, 1), (.8, None), (1.2, 6), (1, None)))[-1]["utterances"]; self.check(f, us, (0, .5), (6, 1.8), (1, 3.1), (6, 4.9)); self.assertEqual([u["text"] for u in us], ["第一条可以。Then send it.标题改短。", "Then send it."]); self.assertNotIn("language", f.asked[0])
        f.chunks = True; self.assertEqual(self.texts(self.hear(self.sound((1.2, 6), (.1, None), (1.2, 7), (.1, None), (1.2, 0), (1, None)))[-1]), ["Then send it. Make it short.第一条可以。"])
    def test_what_is_only_a_guess_gives_way(self):
        """Whether the last chunk of an utterance is all of it or only its end."""
        for chunks in (False, True):
            f = Talker(draft="嗯", chunks=chunks)
            try:
                ls = self.hear(self.sound((.5, None), (1.2, 0), (1, 1), (1.2, 2), (1, None))); self.check(f, ls[-1]["utterances"], (0, .5), (1, 1.7), (2, 2.7)); self.assertEqual(self.texts(ls[-1]), ["".join(TEXT[:3])])
                self.assertTrue(any("嗯" in t for l in ls if "utterances" in l for t in self.texts(l))); self.assertFalse(any("嗯" in u["text"] for l in ls if "utterances" in l for u in l["utterances"] if u["definite"])); self.assertTrue(any(t.startswith(TEXT[0] + "嗯") for l in ls if "utterances" in l for t in self.texts(l)))
            finally: f.close()
    def test_the_last_words_of_all(self):
        """They may come in transcript.done and nowhere else, and it may repeat what was finished before."""
        b = self.sound((.5, None), (1.2, 0), (.8, None), (1.2, 2))
        for last in ("", "rest", "all"):
            f = Talker(last=last)
            try: us = self.hear(b)[-1]["utterances"]; self.check(f, us, (0, .5), (2, 2.5)); self.assertEqual([u["text"] for u in us], [TEXT[0], TEXT[2]], last)
            finally: f.close()
    def test_text_without_words_is_still_good(self):
        f = self.far(wordless=True, chunks=True, last="rest"); us = self.hear(self.sound((.5, None), (1.2, 0), (1, 1), (.8, None), (1.2, 2), (1, None)))[-1]["utterances"]; self.assertEqual([u["text"] for u in us], [TEXT[0] + TEXT[1], TEXT[2]]); self.assertAlmostEqual(us[1]["start"], 3.5, delta=.06); self.assertNotIn("words", us[0])
        self.assertEqual(self.hear(self.sound((.15, 0)))[-1]["utterances"], [{"start": 0, "end": .15, "text": "第", "definite": True}])
    def test_a_voice_below_the_bar_is_sent_again(self): f = self.far(life=[1.3]); self.check(f, self.tuned(self.sound((.5, None), (1.2, 0), (1, None)), "h.LOW = 20000")[-1]["utterances"], (0, .5)); self.assertEqual(len(f.heads), 2)
    def test_no_more_hints_than_are_allowed(self):
        f = self.far(); long = "Understand " * 6; self.hear(self.sound((1.2, 0)), [long, *(f"词{n}" for n in range(130))]); terms = f.asked[0]["keyterm"]; self.assertEqual((len(terms), terms[0], terms[-1]), (100, long[:50].strip(), "词98"))
        f.status = lambda n, head: (414, "", "") if head.count("keyterm=") > 30 else None; self.assertEqual(self.texts(self.hear(self.sound((1.2, 0)), [f"词{n}" for n in range(130)])[-1]), TEXT[:1]); self.assertEqual(f.asked[-1]["keyterm"], [f"词{n}" for n in range(25)])
    def test_an_error_about_key_or_balance_ends_at_once(self):
        b = self.sound((1.2, 0), (1, None))
        for kw, text in (({"status": 401}, "HTTP 401"), ({"status": 400}, "HTTP 400"), ({"status": lambda n, h: (429, "", '{"error": "You have used all available credits"}')}, "HTTP 429, no credit"),
                         ({"life": .3, "bye": f"Incorrect API key provided: {KEY}, xai-ab***89"}, "Incorrect API key provided: …, xai-…"), ({"life": .3, "bye": b"\x03\xf0no credits left"}, "closed early 1008 no credits left")):
            f = Talker(**kw)
            try: self.assertEqual(self.hear(b)[-1], {"error": "Grok " + text}); self.assertEqual(len(f.heads), 1, text)
            finally: f.close()
        self.speech(vendor="grok", key_command="false", url=GROK); self.assertEqual(self.hear(b), [{"error": "Grok the command for the key printed nothing"}])
    def test_a_service_that_is_busy_is_asked_again_when_it_says(self):
        f = self.far(status=lambda n, h: (429, "Retry-After: 2\r\n", "slow_down") if n == 1 else None); at = time.time(); self.assertEqual(self.texts(self.hear(self.sound((1.2, 0), (1, None)))[-1]), TEXT[:1]); self.assertGreater(time.time() - at, 2); self.assertEqual(len(f.heads), 2)
    def test_a_service_that_never_says_it_is_ready(self): f = self.far(mute=True); self.assertEqual(self.tuned(self.sound((1.2, 0)), "h.WAIT, h.BACK = .3, .01"), [{"error": "Grok did not answer"}]); self.assertEqual((len(f.heads), f.got), (4, [b""] * 4))
    def test_without_punctuation_a_pause_ends_a_sentence(self):
        f = self.far(bare=True); us = self.hear(self.sound((.5, None), (1.2, 0), (.8, None), (1, 1), (.45, None), (1.2, 2), (1, None)))[-1]["utterances"]; self.assertEqual([u["text"] for u in us], ["第一条可以", "标题改短删掉这张图"]); self.assertEqual([(x["text"], x["start"]) for u in us for x in rules.sentences(u)], [("第一条可以", .5), ("标题改短", 2.5), ("删掉这张图", 3.95)])
        w = lambda *x: {"start": x[0][0], "end": x[-1][1], "text": "".join(t for *_, t in x), "words": [list(y) for y in x]}; cut = lambda *x: [y["text"] for y in rules.sentences(w(*x))]; long = [(n, n + 1, "长") for n in range(11)]
        self.assertEqual(cut((0, 1, "标题"), (1.3, 2, "改短")), ["标题改短"]); self.assertEqual(cut(*long, (11.3, 12, "改短"), (12.3, 13, "好")), ["长" * 11, "改短好"]); self.assertEqual(cut((0, 1, "标题，"), (2, 3, "3.5"), (4, 5, "改短")), ["标题，3.5改短"]); self.assertEqual(cut((0, 1, "标题"), (2, 3, "3.5"), (4, 5, "改短")), ["标题", "3.5", "改短"])
    def test_on_the_far_side_of_an_ssh(self): self.far(); self.assertEqual(self.over_ssh("grok", GROK, self.sound((1.2, 0))), TEXT[:1])
    def test_a_finished_recording(self):
        f = self.far(bare=True); w = test_flow.TMP / "g.wav"; subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "-", str(w)], input=self.sound((1.2, 0), (.45, None), (1, 1), (1, None), (1.2, 2)), check=True); r = listen.asr([w, w], ["批准"]); self.assertEqual([[(x["text"], x["start"]) for x in y] for y in r], [[("第一条可以", 0), ("标题改短", 1.65), ("删掉这张图", 3.65)]] * 2)
        f.life = .3
        with self.assertRaisesRegex(RuntimeError, "^Grok closed early$"): listen.asr([w], [])

class Whole(Case):
    """From the phone's sound to the letter, with real ffmpeg, the real worker and OpenAI's filter. Utterances have no words here."""
    def setUp(self): super().setUp(); self.patch(listen, "Ear", test_flow.REAL_EAR); self.patch(listen, "again", test_flow.REAL_AGAIN)
    def record(self, b, looks):
        s = self.post("start", {"report": self.tid})["session"]; m = subprocess.run(["ffmpeg", "-v", "error", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", "-", "-ar", "48000", "-c:a", "aac", "-f", "adts", "pipe:1"], input=b, capture_output=True, check=True).stdout; n = len(m) // 4 + 1; self.post("log/" + s, looks); [self.post(f"chunk/{s}/audio/{k}", m[k * n:(k + 1) * n]) for k in range(4)]; return s
    LOOKS = {"blocks": {"a": "标题", "b": "图", "c": "页脚"}, "duration": 12000, "events": [{"t": 0, "type": "look", "id": "a"}, {"t": 2900, "type": "look", "id": "b"}, {"t": 5000, "type": "look", "id": "c"}]}
    def test_every_sentence_stands_at_the_block_where_it_began(self):
        self.far(); s = self.record(sound((.8, None), (1.5, 0), (1.3, None), (1.9, 1), (1.5, None), (1, 2), (1, None)), self.LOOKS); self.post("finish/" + s, {"pieces": 4}); items = self.wait()
        self.assertEqual([(i["quote"], i["block_id"]) for i in items], [(TEXT[0], "a"), (TEXT[1], "b"), (TEXT[2], "c")]); self.assertAlmostEqual(items[1]["start"], 3.6, delta=.15); self.assertEqual(len(self.send()["items"]), 3)      # the second one ends where the third block was looked at
    def test_what_was_not_understood_is_asked_a_second_time(self):
        seen = []; self.far(lambda s, c, i, t: (seen.append(t), s.completed(c, i, "" if t == TEXT[1] and seen.count(t) == 1 else t))); s = self.record(sound((3, 0), (1, None), (1.5, 1), (1, None), (3, 2)), self.LOOKS); self.post("finish/" + s, {"pieces": 4}); self.assertEqual("".join(i["quote"] for i in self.wait()), "".join(TEXT[:3])); self.assertEqual(seen.count(TEXT[1]), 2)
    def test_a_stream_that_breaks_is_taken_up_after_the_last_finished_sentence(self):
        n = []
        def how(s, c, i, t): n.append(t); c.shutdown(socket.SHUT_RDWR) if len(n) == 2 else s.completed(c, i, t)
        f = self.far(how); s = self.record(sound((1, 0), (1, None), (1, 1), (1, None), (1, 2)), self.LOOKS); self.post("finish/" + s, {"pieces": 4}); self.assertEqual("".join(i["quote"] for i in self.wait()), "".join(TEXT[:3])); self.assertEqual(sql("select tries from recording where id = %s", s)[0][0], 1)

class WholeGrok(Whole):
    """The same with Grok's filter, which gives words and takes a break by itself."""
    def setUp(self): super().setUp(); self.speech(vendor="grok", key_command=f"echo {KEY}", url=GROK)
    def far(self, *a, **kw): f = Talker(*a, **kw); self.addCleanup(f.close); return f
    def test_every_sentence_stands_at_the_block_where_it_began(self):
        f = self.far(life=[4.2]); s = self.record(sound((.8, None), (1.2, 0), (1.6, None), (.8, 1), (2.6, None), (1.2, 2), (1, None)), self.LOOKS); self.post("finish/" + s, {"pieces": 4}); items = self.wait(); self.assertEqual([(i["quote"], i["block_id"]) for i in items], [(TEXT[0], "a"), (TEXT[1], "b"), (TEXT[2], "c")])
        for i, at in zip(items, (.8, 3.6, 7)): self.assertAlmostEqual(i["start"], at, delta=.15)
        self.assertEqual((len(f.heads), sql("select tries from recording where id = %s", s)[0][0]), (2, 0))
    test_what_was_not_understood_is_asked_a_second_time = test_a_stream_that_breaks_is_taken_up_after_the_last_finished_sentence = None

class Choice(Case):
    def line(self, **c):
        """What the filter is started with."""
        self.speech(**c); p = mock.Mock()
        with mock.patch.object(listen.subprocess, "Popen", return_value=p) as run: listen.hearing(["批准"], most=12)
        return Path(run.call_args[0][0][-1]).name, {k: v for k, v in json.loads(p.stdin.write.call_args[0][0]).items() if v}
    def test_who_is_asked(self):
        old = {"app_id_command": "a", "access_key_command": "b", "stream": "r"}; rest = {"words": ["批准"], "most": 12}
        for c in (old, {**old, "vendor": "doubao"}, {**old, "key_command": "k"}): self.assertEqual(self.line(**c), ("hear.py", {"app_id": "a", "access_key": "b", "resource": "r", **rest}))
        self.assertEqual(self.line(key_command="k", url="wss://x"), ("hear.py", {"key": "k", "url": "wss://x", **rest})); self.assertEqual(self.line(vendor="openai", key_command="k", model="m"), ("hear_openai.py", {"key": "k", "model": "m", **rest})); self.assertEqual(self.line(vendor="grok", key_command="k"), ("hear_grok.py", {"key": "k", **rest}))
        for c, text in (({"vendor": "other"}, "speech.vendor is other"), ({"vendor": "openai", "app_id_command": "a", "access_key_command": "b"}, "no speech service"), ({"app_id_command": "a"}, "no speech service")):
            with self.assertRaisesRegex(RuntimeError, text): self.line(**c)
        config.CONFIG.unlink()
        with self.assertRaisesRegex(RuntimeError, "no speech service"): listen.hearing([])
    def test_doubao_at_another_address(self):
        import io
        for own, url, heads in (({"app_id": "echo a", "access_key": "echo b"}, None, ["X-Api-App-Key: a", "X-Api-Access-Key: b"]), ({"key": "echo k"}, "wss://x", ["X-Api-Key: k"])):
            ws = mock.Mock(); ws.recv.return_value = b""; out = []
            with mock.patch.object(hear.websocket, "create_connection", return_value=ws) as go, mock.patch.object(hear, "talk", lambda *a: None), mock.patch.object(hear, "say", out.append), mock.patch.object(sys, "stdin", mock.Mock(buffer=io.BytesIO(json.dumps({**own, "url": url}).encode() + b"\n"))): hear.main()
            self.assertEqual((go.call_args[0][0], go.call_args[1]["header"][:-2]), (url or hear.URL, heads)); self.assertIn("X-Api-Resource-Id: volc.seedasr.sauc.duration", go.call_args[1]["header"])
    def test_sentences_without_words_share_the_seconds_of_their_turn(self):
        u = {"start": 10, "end": 16, "text": "标题改短。图删掉。 Then send", "words": []}; s = rules.sentences(u); self.assertEqual((s[0]["start"], s[-1]["end"], [x["text"] for x in s]), (10, 16, ["标题改短。", "图删掉。", "Then send"])); self.assertTrue(all(a["end"] == b["start"] for a, b in zip(s, s[1:])))
        cuts = {}; self.assertEqual("".join(p[2] for p in rules.pieces(u, cuts)), u["text"]); self.assertEqual(rules.pieces({**u, "text": "标题"}, cuts), [(10, 16, "标题")])
if __name__ == "__main__": unittest.main()
