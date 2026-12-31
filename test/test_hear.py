"""The speech services: which one is started, and the filters of OpenAI, Grok and Gemini against stand-ins that speak the documented events. No service that costs money is called. Run in test/ with ../.venv/bin/python -m unittest test_hear"""
import array, base64, contextlib, hashlib, io, json, math, os, random, re, select, socket, struct, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from here import REPO
from unittest import mock
os.environ["MUSAGETES_PORT"] = "58510"
import test_flow                               # first: it names a state folder and a database of its own
from urllib.parse import parse_qs
import config, hear, listen, rules, worker
from test_flow import sql
with socket.create_server(("127.0.0.1", 0)) as free: PORT = free.getsockname()[1]          # one of its own: these tests may run in two folders at once, and one must not call the stand-in of the other
KEY = "sk-test-0123456789"; URL = f"ws://127.0.0.1:{PORT}/v1/realtime?intent=transcription"; TEXT = ["第一条可以。", "标题改短。", "删掉这张图。", "再说一遍。", "好。", "最后一句。"]
setUpModule, tearDownModule = test_flow.setUpModule, test_flow.tearDownModule
def tone(k, t, rate=24000): return array.array("h", (int(9000 * math.sin(2 * math.pi * (300 + 100 * k) * i / rate)) for i in range(int(t * rate))))
def sound(*parts, noise=0, rate=24000):
    """(seconds, None) is silence, (seconds, k) the voice that says TEXT[k]."""
    a = array.array("h"); r = random.Random(1)
    for t, k in parts: a += array.array("h", bytes(int(t * rate) * 2)) if k is None else tone(k, t, rate)
    return (array.array("h", (x + int(r.gauss(0, noise)) for x in a)) if noise else a).tobytes()
def said(b, rate=24000):
    """Which voices are in this sound."""
    a = array.array("h", b); out = []; w = rate // 20; q = w // 4
    for at in range(0, len(a) - w + 1, w):
        x = a[at:at + w]
        if max(map(abs, x)) > 6000 and min(sum(map(abs, x[j:j + q])) for j in range(0, w, q)) > 2000 * q: out.append(round((sum(p < 0 <= q for p, q in zip(x, x[1:])) * 20 - 300) / 100))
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

class Twin(Server):
    """What stands in for Gemini, with the ways of the real one as they were written down on 2026-12-26: a beginning before the end of the last turn was confirmed is overlooked, and all of that turn with it; a turn without a word, as noise is, is heard once more at the beginning of the next;
    a guess begins with a space; behind four spaces stands what nobody said. how(server, connection, turn, text) gives the final text. takes: seconds until a turn is confirmed.
    life: the seconds of sound after which the first connections are gone, [.., ..]; bye: how, a close frame or a message. guess: what it says first of a turn, False: nothing, as it listens from the beginning each time and is late with half a minute then. order(connection, turn): [(seconds, "text", "final" or "end"), ..], what it says of a turn that is over."""
    def __init__(self, how=None, status=None, takes=.05, life=(), bye=None, guess=None, mute=False, order=None): self.order = order or (lambda n, k: ((0, "text"), (0, "final"), (0, "end"))); self.how, self.status, self.takes, self.life, self.bye, self.guess, self.mute = how or (lambda s, n, k, t: t), status, takes, life, bye, (lambda n, k, t: " " + t) if guess is None else guess, mute; self.setups, self.turns, self.lost, self.early = [], [], [], {}; self.kept = {}; self.open()
    def refused(self, n): return self.status(n) if callable(self.status) else super().refused(n)
    def end(self, c, n, turn):
        k = turn["k"]; t = self.how(self, n, k, said(turn["sound"], 16000)); self.kept[n] = b"" if t else turn["sound"]
        if t is None: return c.shutdown(socket.SHUT_RDWR)
        for wait, what in self.order(n, k):
            time.sleep(wait)
            if what == "start": self.begun(c)
            elif what == "end": self.write(c, {"serverContent": {}, "voiceActivity": {"type": "ACTIVITY_END", "audioOffset": "1s"}}); turn["busy"] = False
            elif what == "blank": self.write(c, {"serverContent": {"inputTranscription": {"text": " "}}})
            elif t: self.write(c, {"serverContent": {"generationComplete": True} if what == "final" else {"inputTranscription": {"text": t, "languageCode": "zh"}}})
    def talk(self, c, n, frames):
        setup = json.loads(next(frames)[1])["setup"]; self.setups.append(setup); turn = None; heard = k = 0; life = self.life[n - 1] if n <= len(self.life) else None
        if self.mute: next(frames, None); return
        self.write(c, {"setupComplete": {}})
        if getattr(self, "hasty", False): self.write(c, self.bye)
        for _, b in frames:
            (what, v), = json.loads(b)["realtimeInput"].items()
            if what == "activityStart":
                if turn and turn["busy"]: self.lost.append(n); continue
                turn = {"k": k, "sound": self.kept.pop(n, b""), "busy": True, "open": True, "told": 0}; k += 1; self.turns.append((n, turn)); getattr(self, "late", False) or self.begun(c)
            elif not turn or not turn["open"]: continue
            elif what == "activityEnd": turn["open"] = False; threading.Timer(self.takes, self.safely, (c, n, turn)).start()
            else:
                assert v["mimeType"] == "audio/pcm;rate=16000"; b = base64.b64decode(v["data"]); turn["sound"] += b; heard += len(b) / 32000
                if self.guess and len(turn["sound"]) - turn["told"] >= 9600: turn["told"] = len(turn["sound"]); (t := self.guess(n, turn["k"], said(turn["sound"], 16000))).strip() and self.write(c, {"serverContent": {"interimInputTranscription": {"text": t}}})
            if life and heard >= life:
                if isinstance(self.bye, bytes): c.sendall(bytes([0x88, len(self.bye)]) + self.bye)
                elif self.bye: self.write(c, self.bye); life = None; continue
                return
    def begun(self, c): self.write(c, {"serverContent": {}, "voiceActivity": {"type": "ACTIVITY_START", "audioOffset": "0s"}})
    def safely(self, *a):
        try: self.end(*a)
        except OSError: pass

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
        f = self.far(lambda s, c, i, t: threading.Timer(.4, s.completed, (c, i, t)).start()); r = subprocess.run([sys.executable, "-c", "import hear_openai as h; h.LONGEST = .3; h.main()"], input=json.dumps({"key": f"echo {KEY}", "url": URL, "most": 3}).encode() + b"\n" + sound((.8, 0), (.7, None), (.8, 1), (.7, None), (.8, 2), (.7, None)), capture_output=True, cwd=REPO / "server", timeout=30)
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
        r = subprocess.run([sys.executable, "-c", f"import hear_grok as h; {code}; h.main()"], input=json.dumps({"key": f"echo {KEY}", "url": GROK, "words": list(hints), "pace": 50, **kw}).encode() + b"\n" + b, capture_output=True, cwd=REPO / "server", timeout=60); self.assertEqual(r.stderr, b""); return [json.loads(l) for l in r.stdout.splitlines()]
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
        f = self.far(life=4); b = self.sound((38, None), (1.2, 0), (9, None)); p = listen.hearing([], pace=100)
        for at in range(0, len(b), 8000): p.stdin.write(b[at:at + 8000]); p.stdin.flush(); time.sleep(.005)                      # as it comes from somebody who reads and says nothing
        self.check(f, json.loads(p.communicate()[0].splitlines()[-1])["utterances"], (0, 38)); self.assertGreater(len(f.heads), 5); self.assertLess(sum(map(len, f.got)) / 32000, 54)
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

GEMINI = f"ws://127.0.0.1:{PORT}/gemini"
class Gemini(Case):
    def setUp(self): super().setUp(); self.speech(vendor="gemini", key_command=f"echo {KEY}", url=GEMINI)
    def far(self, *a, **kw): f = Twin(*a, **kw); self.addCleanup(f.close); return f
    def sound(self, *parts, **kw): return sound(*parts, rate=16000, **kw)
    def tuned(self, b, code="pass", hints=(), **kw):
        """The filter in less time."""
        r = subprocess.run([sys.executable, "-c", f"import hear_gemini as h; h.FAST = 50; {code}; h.main()"], input=json.dumps({"key": f"echo {KEY}", "url": GEMINI, "words": list(hints), **kw}).encode() + b"\n" + b, capture_output=True, cwd=REPO / "server", timeout=60); self.assertEqual(r.stderr, b""); return [json.loads(l) for l in r.stdout.splitlines()]
    def check(self, l, *want):
        us = l["utterances"]; self.assertTrue(l["last"]); self.assertEqual([u["text"] for u in us], [t for t, _, _ in want]); self.assertTrue(all(u["definite"] for u in us))
        for u, (_, a, b) in zip(us, want): self.assertAlmostEqual(u["start"], a, delta=.06); self.assertAlmostEqual(u["end"], b, delta=.06)
    THREE = (1, None), (1, 0), (.6, None), (1, 1), (.7, None), (1, 1), (1, None)
    def test_a_pause_ends_a_turn_and_what_is_said_twice_stays_twice(self):
        f = self.far(takes=.2); ls = self.tuned(self.sound(*self.THREE), hints=["批准", "a\nb", " ", "批准", *(f"词{n}" for n in range(130))]); self.check(ls[-1], (TEXT[0], 1, 2), (TEXT[1], 2.6, 3.6), (TEXT[1], 4.3, 5.3)); self.assertEqual([l for l in ls if "fed" in l], [{"fed": True}])
        s = f.setups[0]; terms = s["inputAudioTranscription"].pop("customVocabulary"); self.assertEqual((len(terms), terms[:3]), (100, ["批准", "a b", "词0"])); self.assertEqual(s, {"model": "models/gemini-transcribe-live-1", "generationConfig": {"responseModalities": ["TEXT"]}, "realtimeInputConfig": {"automaticActivityDetection": {"disabled": True}}, "inputAudioTranscription": {"mode": "VERBATIM"}})          # and nothing about taking a session up again: Google keeps the sound for a day then
        self.assertIn(f"x-goog-api-key: {KEY}\r\n", f.heads[0]); self.assertNotIn(KEY, f.heads[0].splitlines()[0]); self.assertEqual((len(f.heads), f.lost), (1, [])); self.assertTrue(all(.25 < next(i for i, x in enumerate(array.array("h", t["sound"])) if x) / 16000 < .5 for _, t in f.turns))       # nothing begins before the one before is confirmed, and each has a little sound before its voice
    def test_silence_costs_nothing(self): f = self.far(); self.assertEqual(self.tuned(self.sound((5, None), noise=20)), [{"fed": True}, {"utterances": [], "last": True}]); self.assertEqual(f.turns, []); self.assertEqual(self.tuned(b"")[-1], {"utterances": [], "last": True})
    def test_a_voice_without_a_pause_is_cut_all_the_same(self): f = self.far(guess=False); ls = self.tuned(self.sound((33, 0))); self.assertEqual(len(f.turns), 2); self.assertAlmostEqual(ls[-1]["utterances"][1]["start"], 28, delta=.1)
    def test_noise_takes_no_place_and_what_was_made_up_is_not_shown(self):
        f = self.far(how=lambda s, n, k, t: "" if t == TEXT[0] else t, guess=lambda n, k, t: '    *   **Step 2: The "Aha!" Moment.**\n' if t in TEXT[:2] else " " + t); ls = self.tuned(self.sound((1, 0), (.7, None), (1, 1), (.7, None), (1, 2)), "h.LATE = 99"); self.check(ls[-1], (TEXT[1], 1.7, 2.7), (TEXT[2], 3.4, 4.4)); self.assertNotIn("Step", json.dumps(ls)); self.assertEqual((len(f.heads), len(f.turns)), (3, 4))          # the noise was asked about twice, and neither connection was used again
        self.assertTrue(any(u["text"] == TEXT[2] and not u["definite"] for l in ls for u in l.get("utterances", [])))
    def test_a_guess_stays_as_it_is(self):
        """What the turn before ended with may have been said again, and without it the rest would mean something else."""
        said_ = ["不要。", "不要批准。", "不要批准。"]; self.far(how=lambda s, n, k, t: said_[k], guess=lambda n, k, t: " " + said_[k][:-1]); ls = self.tuned(self.sound((1, 0), (.7, None), (1, 1), (.7, None), (1, 2)), "h.LATE = 99"); self.check(ls[-1], *zip(said_, (0, 1.7, 3.4), (1, 2.7, 4.4)))
        guesses = [(n, u["text"]) for l in ls for n, u in enumerate(l.get("utterances", [])) if not u["definite"]]; self.assertEqual(set(guesses), {(0, "不要"), (1, "不要批准"), (2, "不要批准")})
    def test_only_spaces_are_put_right(self):
        import hear_gemini as h
        for a, b in (("少了 tar xf ， Redis 也要写 清楚。", "少了 tar xf，Redis 也要写清楚。"), ("放进 .csv 文件 ，然后", "放进 .csv 文件，然后"), (" 标 题改 短 一点", "标题改短一点"), ("Move it , and stop .", "Move it, and stop."), ("版本 3.5 可以", "版本 3.5 可以")): self.assertEqual(h.tidy(a), b)
        texts = [".csv 文件别打开。", "等 .5 秒 。", "，.5 秒够了。"]; self.far(how=lambda s, n, k, t: texts[k]); self.check(self.tuned(self.sound((1, 0), (.7, None), (1, 1), (.7, None), (1, 2)))[-1], (texts[0], 0, 1), ("等 .5 秒。", 1.7, 2.7), (".5 秒够了。", 3.4, 4.4))
    def test_the_signs_of_an_end_in_any_order(self):
        T = "text", "final", "end"; both = self.sound((1, 0), (.7, None), (1, 1), (.7, None), (1, 1)); want = (TEXT[0], 0, 1), (TEXT[1], 1.7, 2.7), (TEXT[1], 3.4, 4.4)
        for order, heads in ((lambda n, k: ((0, "final"), (0, "end"), (.2, "text")), 1), (lambda n, k: ((0, "end"), (.1, "text"), (.1, "final")), 1),
                             (lambda n, k: ((0, "text"), (0, "end")), 3),                                                       # one is missing: right, but nobody can say what still comes
                             (lambda n, k: ((0, "end"), (.7, "text"), (0, "final")) if n == 1 else ((0, "text"), (0, "final"), (0, "end")), 3)):          # too late: asked about once more, and not taken for the next
            f = Twin(order=order)
            try: ls = self.tuned(both, "h.BACK = .01"); self.check(ls[-1], *want); self.assertEqual(f.lost, []); self.assertIn(len(f.heads), (heads, heads + 1) if heads > 1 else (1,))
            finally: f.close()
    def test_words_that_come_late_both_times(self):
        """And nothing behind them is finished before they are there."""
        for blank in ((), ((0, "blank"),)): self.late_both_times(blank)
    def late_both_times(self, blank):
        f = Twin(order=lambda n, k: (*blank, (0, "end"), (.7, "text"), (0, "final")) if self.first(f, n, k) else ((0, "text"), (0, "final"), (0, "end"))); ls = self.tuned(self.sound((1, 0), (.7, None), (1, 1), (.7, None), (1, 1))); self.check(ls[-1], (TEXT[0], 0, 1), (TEXT[1], 1.7, 2.7), (TEXT[1], 3.4, 4.4))
        for l in ls:
            if done := [u["text"] for u in l.get("utterances", []) if u["definite"]]: self.assertEqual(done[0], TEXT[0])
        self.assertEqual(f.lost, []); self.assertLessEqual(len(f.heads), 3); f.close()
    def test_many_without_words_at_once(self):
        """Six, and each finds its words only when it is asked about once more. Four are asked beside the others and answer in turned order, while the last two wait."""
        asked, now, most = [], set(), []; wait = dict(zip(TEXT, (4.4, 3.4, 2.6, 1.3, .3, .1)))
        def how(s, n, k, t):
            asked.append(t)
            if asked.count(t) == 1: return ""
            now.add(t); most.append(len(now)); time.sleep(wait[t]); now.discard(t); return t
        f = self.far(how=how); ls = self.tuned(self.sound(*(p for n in range(6) for p in ((1, n), (.7, None))))); self.check(ls[-1], *((TEXT[n], 1.7 * n, 1.7 * n + 1) for n in range(6))); self.assertEqual((sorted(asked), max(most)), (sorted(TEXT[:6] * 2), 4)); self.assertEqual([l for l in ls if "fed" in l], [{"fed": True}]); self.assertEqual(ls[-2], {"fed": True})
        for l in ls: done = [u["text"] for u in l.get("utterances", []) if u["definite"]]; self.assertEqual(done, TEXT[:len(done)])
    def test_what_a_closed_connection_still_says_changes_nothing(self):
        import hear_gemini as h; t = {"text": "标题"}; line = object.__new__(h.Line); line.heard = 0; line.behind = 0; line.ws = mock.Mock(); line.begin(t); line.close()
        with mock.patch.object(h, "TURNS", [t]), mock.patch.object(h, "say", self.fail): line.take({"serverContent": {"interimInputTranscription": {"text": " 别的"}}}); line.take({"serverContent": {"inputTranscription": {"text": "别的"}}})
        self.assertEqual((t["text"], line.said), ("标题", []))
    def first(self, f, n, k): return TEXT[0] in said(next(t["sound"] for m, t in f.turns if (m, t["k"]) == (n, k)), 16000)
    def test_words_before_the_sign_of_the_beginning(self):
        f = self.far(order=lambda n, k: ((0, "text"), (0, "start"), (0, "final"), (0, "end"))); f.late = True; self.check(self.tuned(self.sound((1, 0), (1, None)))[-1], (TEXT[0], 0, 1)); self.assertEqual(len(f.heads), 1)
    def test_only_a_space_is_no_word(self): f = self.far(how=lambda s, n, k, t: " " if n == 1 else t); self.check(self.tuned(self.sound((1, 0), (1, None)))[-1], (TEXT[0], 0, 1)); self.assertGreater(len(f.heads), 1)
    def test_the_end_of_a_word_behind_a_cut(self):
        loud = lambda b: [x for x in array.array("h", b) if abs(x) > 500]
        for tail in (.06, .02):                                                            # it is cut after 28.02 s
            f = self.far(guess=False); b = self.sound((28.02 + tail, 0), (1, None)); self.tuned(b); first, last = [loud(t["sound"]) for _, t in f.turns[:2]]; self.assertGreater(len(last), 200); self.assertEqual(first + last, loud(b)); f.close()
    def test_connections_that_are_gone_at_once_are_not_asked_for_ever(self):
        f = self.far(status=None, life=[1e-9] * 99, bye={"goAway": {"timeLeft": "0s"}}); f.hasty = True; self.assertEqual(self.tuned(self.sound((1, 0), (1, None)), "h.BACK = .01; o = h.Line.__init__; h.Line.__init__ = lambda s, *a: (o(s, *a), h.time.sleep(.2))[0]")[-1], {"error": "Gemini went away at once"}); self.assertEqual(len(f.heads), 4)
    def test_a_connection_that_ends_gives_the_whole_turn_to_the_next(self):
        """In the middle of the second one, of which it had understood something else. The words then go through the rules, and a tap in the pause belongs to what is said after it."""
        two = (1, None), (1, 0), (1, None), (1, 1), (1, None)
        for bye in (None, b"\x03\xe8time is over", {"goAway": {"timeLeft": "1s"}}):
            f = Twin(life=[2.6], bye=bye, guess=lambda n, k, t: " " + (t if n > 1 or not k else "标题改断"), how=lambda s, n, k, t: t)
            try: ls = self.tuned(self.sound(*two), "h.LATE = 99; h.BACK = .01"); self.assertEqual(f.lost, []); self.assertEqual(len(f.heads), 1 if isinstance(bye, dict) else 2)
            finally: f.close()
            self.check(ls[-1], (TEXT[0], 1, 2), (TEXT[1], 3, 4)); self.assertTrue(any("改断" in u["text"] for l in ls for u in l.get("utterances", []))); done = [[u for u in l["utterances"] if u["definite"]] for l in ls if "utterances" in l]; self.assertTrue(all(a == b[:len(a)] for a, b in zip(done, done[1:])))
            log = {"blocks": {"a": "一", "b": "二"}, "duration": 5000, "events": [{"t": 900, "type": "hold", "id": "a"}, {"t": 2100, "type": "free"}, {"t": 2500, "type": "tap", "id": "b", "text": "二"}, {"t": 3100, "type": "hold", "id": "b"}]}; self.assertEqual([(r["quote"], r["block_id"], r["tapped"]) for r in rules.said_rows([x for u in ls[-1]["utterances"] for x in rules.sentences(u)], log)], [(TEXT[0], "a", []), (TEXT[1], "b", ["二"])])
    def test_an_old_connection_gives_way_between_two_turns(self):
        for code in ("h.LONGEST = 0", "h.IDLE = 0"):
            f = Twin()
            try: self.check(self.tuned(self.sound(*self.THREE), code + "; h.Line.old = lambda s, o=h.Line.old: s.turns and o(s) if hasattr(s, 'turns') else setattr(s, 'turns', 1)")[-1], (TEXT[0], 1, 2), (TEXT[1], 2.6, 3.6), (TEXT[1], 4.3, 5.3)); self.assertGreater(len(f.heads), 1); self.assertEqual(f.lost, [])
            finally: f.close()
    def test_it_was_gone_while_nobody_spoke(self):
        f = self.far(life=[1.2], bye=b"\x03\xf0Session closed due to client inactivity."); self.check(self.tuned(self.sound((.1, None), (.6, 0), (1, None), (1, 1), (.7, None)), "h.BACK = .01")[-1], ("第一条可以。", .1, .7), (TEXT[1], 1.7, 2.7)); self.assertEqual(len(f.heads), 2)
    def test_words_that_did_not_stay_are_asked_for_once_more(self):
        f = self.far(how=lambda s, n, k, t: "" if (n, k) == (1, 1) else t); self.check(self.tuned(self.sound((1, 0), (.6, None), (1, 1), (.6, None), (1, 2), (1, None)), "h.BACK = .01")[-1], (TEXT[0], 0, 1), (TEXT[1], 1.6, 2.6), (TEXT[2], 3.2, 4.2)); self.assertEqual(len(f.heads), 3); f.how = lambda *a: ""; self.assertEqual(self.tuned(self.sound((1, 0), (1, None)), "h.BACK = .01")[-1], {"utterances": [], "last": True})
    def test_all_is_out_only_when_nothing_can_go_out_again(self):
        """The last turn finds no words, or its connection ends."""
        for kw in ({"how": lambda s, n, k, t: "" if n == 1 and k == 1 else t}, {"life": [5]}):
            f = Twin(**kw)
            try: ls = self.tuned(self.sound((1, 0), (1, None), (4, 1)), "h.BACK = .01"); self.assertEqual([l for l in ls if "fed" in l], [{"fed": True}]); self.assertEqual(ls[-2], {"fed": True}); self.check(ls[-1], (TEXT[0], 0, 1), (TEXT[1], 2, 6)); self.assertGreater(len(f.heads), 1)
            finally: f.close()
    def test_who_is_asked_about_once_more_keeps_nobody_waiting(self):
        """2 s without a word, and then somebody talks on: seen at the speed of speech."""
        f = self.far(how=lambda s, n, k, t: "" if t.startswith(TEXT[0]) and s.slow else t); f.slow = True; p = listen.hearing([]); ls = []; t = threading.Thread(target=lambda: [ls.append((time.time() - at, json.loads(l))) for l in p.stdout]); time.sleep(.5); at = time.time(); t.start(); b = self.sound((2, 0), (.6, None), (1.5, 1), (.6, None), (1, 2), (.8, None))
        for i in range(0, len(b), 3200): p.stdin.write(b[i:i + 3200]); p.stdin.flush(); time.sleep(max(0, at + i / 32000 - time.time()))
        p.stdin.close(); t.join(20); first = next(s for s, l in ls for u in l.get("utterances", []) if u["text"] == TEXT[1]); self.assertLess(first, 4.4); self.check(ls[-1][1], (TEXT[1], 2.6, 4.1), (TEXT[2], 4.7, 5.7)); self.assertEqual([l for _, l in ls][-2], {"fed": True})
        done = [[(u["start"], u["text"]) for u in l["utterances"] if u["definite"]] for _, l in ls if "utterances" in l]; self.assertTrue(all(b[:len(a)] == a for a, b in zip(done, done[1:])), done); self.assertIn([], done)
        for _, l in ls: us = [u["definite"] for u in l.get("utterances", [])]; self.assertEqual(us, sorted(us, reverse=True))
    def test_while_it_catches_up_nothing_is_guessed_and_then_again(self):
        """One connection: 8 s that had piled up, then at the speed of speech."""
        self.far(); p = listen.hearing([], most=4); ls = []; t = threading.Thread(target=lambda: [ls.append((time.time() - at, json.loads(l))) for l in p.stdout]); at = time.time(); t.start(); p.stdin.write(self.sound((1, 0), (.6, None), (4, 1), (.6, None), (2, 2), (.8, None))); p.stdin.flush(); time.sleep(4); b = self.sound((2, 5), (1, None)); begun = time.time() - at
        for i in range(0, len(b), 3200): p.stdin.write(b[i:i + 3200]); p.stdin.flush(); time.sleep(.1)
        p.stdin.close(); t.join(20); guesses = [(s, u["text"]) for s, l in ls for u in l.get("utterances", []) if not u["definite"]]; self.assertTrue(guesses); self.assertTrue(all(s > begun and x == TEXT[5] for s, x in guesses), guesses); self.check(ls[-1][1], (TEXT[0], 0, 1), (TEXT[1], 1.6, 5.6), (TEXT[2], 6.2, 8.2), (TEXT[5], 9, 11))
    def test_errors_name_the_service_and_never_the_key(self):
        from hear_gemini import CAP, EMPTY; self.assertEqual((CAP, EMPTY[:17]), ("the monthly spending cap is reached", "no credit is left")); cap = "Your project has exceeded its monthly spending cap. Check your quota and billing"; b = self.sound((1, 0), (1, None)); bad = b"\x03\xf0API key not valid: " + KEY.encode()
        for kw, text, n in (({"status": lambda n: (400, "", '{"error": {"message": "API key not valid. Please pass a valid API key."}}')}, "HTTP 400, the key is refused", 1), ({"status": lambda n: (403, "", "PERMISSION_DENIED")}, "HTTP 403, the key is refused", 1), ({"status": lambda n: (429, "", cap)}, "HTTP 429, " + CAP, 1), ({"life": [.1], "bye": b"\x03\xf3" + cap.encode()}, CAP, 1), ({"status": lambda n: (402, "", "")}, "HTTP 402, " + EMPTY, 1), ({"life": [.1], "bye": b"\x03\xf3Your prepayment credits are depleted"}, EMPTY, 1), ({"status": lambda n: (429, "", "RESOURCE_EXHAUSTED")}, "HTTP 429, the quota is used up", 4), ({"status": lambda n: (429, "", "You exceeded your current quota, please check your plan and billing details")}, "HTTP 429, the quota is used up", 4),
                            ({"life": [.1], "bye": bad}, "closed early 1008 API key not valid: …", 1), ({"life": [.1] * 9, "bye": b"\x03\xf3You exceeded your current quota, please check your plan and billing details"}, "closed early 1011 You exceeded your current quota, please check your plan and billing details", 4), ({"life": [.1] * 9, "bye": b"\x03\xf3Internal error"}, "closed early 1011 Internal error", 4), ({"mute": True}, "did not answer", 4)):
            f = Twin(**kw)
            try: self.assertEqual(self.tuned(b, "h.BACK, h.WAIT = .01, .3")[-1], {"error": "Gemini " + text}); self.assertEqual(len(f.heads), n, text)
            finally: f.close()
        self.speech(vendor="gemini", key_command="false", url=GEMINI); self.assertEqual(self.hear(b), [{"error": "Gemini the command for the key printed nothing"}]); self.speech(vendor="gemini", key_command=f"echo {KEY}", url=GEMINI); self.assertIn("Gemini ConnectionRefusedError", self.tuned(b, "h.BACK = .01")[-1]["error"])
    def test_other_words_about_credit_are_no_empty_account(self):
        for code, body in ((503, "Unable to prepare response"), (429, "Rate limit exceeded: credits per minute exhausted"), (429, "Rate limit exceeded. For help see spending caps"), (429, "Rate limit exceeded for this API key"), (None, "Rate limit exceeded for this API key"), (None, "Rate limit exceeded: credits per minute exhausted")):
            f = Twin(status=lambda n: (code, "", body) if code and n == 1 else None, life=[] if code else [.1], bye=b"\x03\xf3" + body.encode())
            try: self.check(self.tuned(self.sound((1, 0), (1, None)), "h.BACK = .01")[-1], (TEXT[0], 0, 1)); self.assertEqual(len(f.heads), 2)
            finally: f.close()
    def test_a_minute_that_was_too_full(self): f = self.far(status=lambda n: (429, "Retry-After: 1\r\n", "RESOURCE_EXHAUSTED") if n == 1 else None); at = time.time(); self.check(self.tuned(self.sound((1, 0), (1, None)))[-1], (TEXT[0], 0, 1)); self.assertGreater(time.time() - at, 1)
    def test_on_the_far_side_of_an_ssh(self): self.far(); self.assertEqual(self.over_ssh("gemini", GEMINI, self.sound((1, 0))), TEXT[:1])
    def test_a_finished_recording_has_the_time_it_needs(self):
        self.far(); w = test_flow.TMP / "m.wav"; subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "-", str(w)], input=self.sound((1, 0), (.8, None), (1, 1)), check=True); self.assertEqual([[x["text"] for x in y] for y in listen.asr([w, w], ["批准"])], [TEXT[:2]] * 2)
        def asked(vendor):
            """(how fast it is sent, how long it may take) for ten minutes, and how fast a live one may catch up"""
            self.speech(vendor=vendor, key_command="true"); p = mock.Mock(); p.communicate.return_value = b'{"utterances": [], "last": true}', None; rate = listen.speech()[3]
            with mock.patch.object(listen, "hearing", return_value=p) as h, mock.patch.object(listen, "sounds", return_value=mock.Mock(stdout=bytes(600 * rate * 2))): listen.asr(["x"], [])
            ear = test_flow.REAL_EAR([]); ear.stop(); return h.call_args[1]["pace"], p.communicate.call_args[1]["timeout"], ear.pace
        self.assertEqual({v: asked(v) for v in listen.VENDORS if v != "doubao"}, {"openai": (12, 160, 12), "grok": (12, 160, 12), "gemini": (2, 660, 2)})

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

class WholeGemini(Whole):
    """The same with Gemini's filter: no words, and a break is taken by itself."""
    def setUp(self): super().setUp(); self.speech(vendor="gemini", key_command=f"echo {KEY}", url=GEMINI)
    def far(self, *a, **kw): f = Twin(*a, **kw); self.addCleanup(f.close); return f
    def test_every_sentence_stands_at_the_block_where_it_began(self):
        f = self.far(life=[2.5]); s = self.record(sound((.8, None), (1.5, 0), (1.3, None), (1.9, 1), (1.5, None), (1, 2), (1, None)), self.LOOKS); self.post("finish/" + s, {"pieces": 4}); items = self.wait(); self.assertEqual([(i["quote"], i["block_id"]) for i in items], [(TEXT[0], "a"), (TEXT[1], "b"), (TEXT[2], "c")]); self.assertAlmostEqual(items[1]["start"], 3.6, delta=.15); self.assertEqual((len(f.heads), sql("select tries from recording where id = %s", s)[0][0]), (2, 0))
    test_what_was_not_understood_is_asked_a_second_time = test_a_stream_that_breaks_is_taken_up_after_the_last_finished_sentence = None

OWN = """
import array, json, os, sys
src = sys.stdin.buffer; c = json.loads(src.readline()); n = c["rate"] // 20; done, now, held, at, seen = [], None, b"", 0, globals().get("seen")
def say(**v): print(json.dumps(v), flush=True)
def us(**more): return [*done, *([{"start": now["start"], "end": now["end"], "text": TEXT[max(set(now["ks"]), key=now["ks"].count)], **more}] if now else [])]
def over(): global done, now; done = us(definite=True); now = None; say(utterances=done); seen and seen()
while b := src.read1(4096):
    held += b
    while len(held) >= 2 * n:
        x = array.array("h", held[:2 * n]); held = held[2 * n:]; at += 1; k = round((sum(p < 0 <= q for p, q in zip(x, x[1:])) * 20 - 300) / 100)
        if max(map(abs, x)) > 3000 and 0 <= k < len(TEXT):
            now = now or {"start": (at - 1) / 20, "ks": []}; now["ks"].append(k); now["end"] = at / 20
            if len(now["ks"]) % 4 == 0: say(utterances=us(definite=False))
        elif now and at / 20 - now["end"] > .3: over()
if now: over()
say(fed=True); say(utterances=done, last=True)
"""
class Own(Case):
    """A speech program of somebody's own, as docs/speech-command.md has it: one that keeps to it, and what becomes of every one that does not."""
    ONE = '{"utterances": [{"start": 0, "end": 1, "text": "老王。", "definite": true}]}'; END = '{"utterances": [{"start": 0, "end": 1, "text": "老王。", "definite": true}], "last": true}'
    BAD = {"no JSON": ("老王 loading…", "a line is no JSON object"), "no object": ('["老王"]', "a line is no JSON object"), "nothing": ("", "a line is no JSON object"), "half": ('{"utterances": [{"start": 0, "te', "a line is no JSON object"),
           **{f"no {k}": (json.dumps({"utterances": [{x: v for x, v in {"start": 2, "end": 3, "text": "老王", "definite": True}.items() if x != k}]}), f"a line has no right `{k}`") for k in ("start", "end", "text", "definite")},
           "no number": ('{"utterances": [{"start": NaN, "end": 3, "text": "老王", "definite": false}]}', "a line has no right `start`"), "endless": ('{"utterances": [{"start": 0, "end": Infinity, "text": "老王", "definite": false}]}', "a line has no right `end`"), "a huge number": ('{"utterances": [{"start": 1' + "0" * 400 + ', "end": 3, "text": "老王", "definite": false}]}', "a line has no right `start`"),
           "before the beginning": ('{"utterances": [{"start": -1, "end": 3, "text": "老王", "definite": false}]}', "a line has no right `start`"), "backwards": ('{"utterances": [{"start": 3, "end": 2, "text": "老王", "definite": false}]}', "a line has no right `end`"), "true is no number": ('{"utterances": [{"start": true, "end": 2, "text": "老王", "definite": false}]}', "a line has no right `start`"),
           "a text of numbers": ('{"utterances": [{"start": 1, "end": 2, "text": 5, "definite": false}]}', "a line has no right `text`"), "half a sign": ('{"utterances": [{"start": 1, "end": 2, "text": "\\ud83d", "definite": false}]}', "a line has no right `text`"), "a word for true": ('{"utterances": [{"start": 1, "end": 2, "text": "老王", "definite": "yes"}]}', "a line has no right `definite`"),
           "words": ('{"utterances": [{"start": 1, "end": 2, "text": "老王", "definite": false, "words": [[1, "老王"]]}]}', "a line has no right `words`"), "no list": ('{"utterances": {"text": "老王"}}', "a line has no right `utterances`"), "a last line without sentences": ('{"last": true}', "a line has no right `utterances`"), "last": ('{"utterances": [], "last": 1}', "a line has no right `last`"), "error": ('{"error": {"老王": 1}}', "a line has no right `error`"),
           "changed": (json.dumps({"utterances": [{"start": 0, "end": 1, "text": "老李。", "definite": True}]}), "a finished sentence was changed"), "moved": (json.dumps({"utterances": [{"start": 0, "end": 1.5, "text": "老王。", "definite": True}]}), "a finished sentence was changed"), "gone": ('{"utterances": []}', "a finished sentence was changed"), "not finished any more": (json.dumps({"utterances": [{"start": 0, "end": 1, "text": "老王。", "definite": False}]}), "a finished sentence was changed"),
           "another before it": (json.dumps({"utterances": [{"start": 0, "end": 0, "text": "先。", "definite": True}, {"start": 0, "end": 1, "text": "老王。", "definite": True}]}), "a finished sentence was changed")}
    def setUp(self): super().setUp(); self.d = Path(tempfile.mkdtemp(dir=test_flow.TMP)); self.n = 0
    def program(self, code, head="", **c):
        """This code is the speech program from now on. Its number goes into the file `pid`."""
        self.n += 1; f = self.d / f"{self.n}.py"; f.write_text(f"import os\nopen({str(self.d / 'pid')!r}, 'a').write(f'{{os.getpid()}}\\n')\nTEXT = {TEXT!r}\n{head}\n{code}"); self.speech(vendor="command", command=[sys.executable, "-u", str(f)], **c); return f
    def says(self, *lines, then="", **c): return self.program(f"import sys, time\nsys.stdin.buffer.readline()\nfor l in {lines!r}: print(l, flush=True)\n{then}", **c)
    def pids(self): return [int(x) for x in (self.d / "pid").read_text().split()]
    def gone(self, pid, s=1):
        """Ended, and cleared away as well."""
        end = time.time() + s
        while time.time() < end:
            try: os.kill(pid, 0)
            except ProcessLookupError: return
            time.sleep(.02)
        self.fail("still there")
    def sound(self, *parts): return subprocess.run(["ffmpeg", "-v", "error", "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "-", "-c:a", "aac", "-f", "adts", "pipe:1"], input=sound(*parts, rate=16000), capture_output=True, check=True).stdout
    def ear(self, b=None, start=0, open_=False, s=10):
        e = test_flow.REAL_EAR(["批准"], start); self.addCleanup(e.stop); e.add(self.sound((1, 0), (1, None)) if b is None else b); open_ or e.close(); self.assertTrue(e.ended.wait(s), "it never ended"); return e
    def wav(self, *parts): f = self.d / "a.wav"; subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "-", str(f)], input=sound(*parts, rate=16000), check=True); return f
    THREE = (.5, None), (1.2, 0), (.8, None), (1, 1), (.8, None), (1.2, 2)
    def test_not_a_sentence_is_lost(self):
        for rate in (8000, 16000, 48000):
            self.program(OWN, head=f"import sys\nclass In:\n    buffer = sys.stdin.buffer\nl = In.buffer.readline(); open({str(self.d / 'first')!r}, 'wb').write(l)\nimport io; sys.stdin = type('In', (), {{'buffer': type('B', (), {{'readline': lambda s: l, 'read1': lambda s, n: In.buffer.read1(n)}})()}})", rate=rate, pace=3)
            e = self.ear(self.sound(*self.THREE)); self.assertIsNone(e.error); self.assertEqual([u["text"] for u in e.utts], TEXT[:3]); self.assertEqual(json.loads((self.d / "first").read_bytes()), {"protocol": 1, "rate": rate, "words": ["批准"], "most": 3})
            for u, (a, b) in zip(e.utts, ((.5, 1.7), (2.5, 3.5), (4.3, 5.5))): self.assertAlmostEqual(u["start"], a, delta=.12); self.assertAlmostEqual(u["end"], b, delta=.12)
            w = self.wav(*self.THREE); self.assertEqual([[x["text"] for x in y] for y in listen.asr([w, w], ["批准"])], [TEXT[:3]] * 2); self.assertEqual(json.loads((self.d / "first").read_bytes()), {"protocol": 1, "rate": rate, "words": ["批准"], "pace": 3})
        e = self.ear(self.sound(*self.THREE), start=2); self.assertEqual([u["text"] for u in e.utts], TEXT[1:3]); self.assertAlmostEqual(e.utts[0]["start"], 2.5, delta=.12)
        self.program(OWN); self.assertEqual((listen.speech()[3:], test_flow.REAL_DEAF()), ((16000, 1), False)); [self.gone(p) for p in self.pids()]
    def test_a_line_that_is_not_as_it_should_be_ends_it_at_once(self):
        w = self.wav((1, 0))
        for name, (line, why) in self.BAD.items():
            with self.subTest(name):
                self.says(self.ONE, line, then="time.sleep(60)"); at = time.time(); e = self.ear(open_=True); self.assertEqual(e.error, "the speech command: " + why); self.assertLess(time.time() - at, 4); self.assertEqual([u["text"] for u in e.utts], ["老王。"]); self.gone(self.pids()[-1], 4)
                self.assertIn(why + ")", listen.why(RuntimeError("speech stream: " + e.error)))
                self.says(self.ONE, line)
                with self.assertRaisesRegex(listen.Unanswered, re.escape(why)): listen.asr([w], [])
    def test_a_second_try_that_breaks_costs_only_its_passage_and_says_nothing_of_theirs(self):
        b = self.sound((1, 0), (1, None), (1, 1)); one = [{"start": 0, "end": 1, "text": "老王。"}]
        for then, why in (("sys.stdin.buffer.read(); print('{\"error\": \"cannot decode after: 老王 token=s3cr3t\"}')", "the speech command gave an error"), ("os.kill(os.getpid(), 11)", "the speech command was stopped"), ("sys.exit(3)", "the speech command: 3")):
            with self.subTest(why), contextlib.redirect_stderr(io.StringIO()) as said:
                self.says(then=then); more, missed = test_flow.REAL_AGAIN(b, one, {}, strict=False); self.assertEqual((more, len(missed)), ([], 1)); self.assertIn(why, said.getvalue()); self.assertNotIn("老王", said.getvalue()); self.assertNotIn("s3cr3t", said.getvalue())
        f = self.d / "first"; self.says(then=f"f = {str(f)!r}\nif not os.path.exists(f): open(f, 'w').close(); os.kill(os.getpid(), 11)\nsys.stdin.buffer.read(); print({self.END!r})")
        with contextlib.redirect_stderr(io.StringIO()), mock.patch.object(listen, "ThreadPoolExecutor", lambda n, real=listen.ThreadPoolExecutor: real(1)): more, missed = test_flow.REAL_AGAIN(self.sound((1, 0), (1, None), (1, 1), (1, None), (1, 2)), one, {}, strict=False)
        self.assertEqual(([x["text"] for x in more], len(missed)), (["老王。"], 1))          # the one after it is understood
    def test_settings_of_the_wrong_kind_are_said(self):
        for bad in ("gemini", ["gemini"], {"vendor": ["gemini"]}, {"vendor": 3}):
            with self.subTest(bad), mock.patch.object(listen, "config", lambda b=bad: {"speech": b}), self.assertRaisesRegex(RuntimeError, "speech"): listen.speech()
    def test_nothing_of_a_recording_that_was_thrown_away_stays(self):
        self.says(self.ONE, then="time.sleep(60)"); was = threading.active_count()
        for _ in range(5): e = test_flow.REAL_EAR(["批准"], 0); e.add(self.sound((1, 0))); time.sleep(.3); e.stop()
        end = time.time() + 5
        while threading.active_count() > was and time.time() < end: time.sleep(.05)
        self.assertLessEqual(threading.active_count(), was)
    def test_when_the_service_ends_none_of_them_stays(self):
        self.addCleanup(listen.OVER.clear); w = self.wav((1, 0)); self.program("import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\ntime.sleep(60)")
        t = threading.Thread(target=self.quiet, args=(lambda: listen.asr([w], []),)); t.start(); end = time.time() + 5
        while not (self.d / "pid").exists() and time.time() < end: time.sleep(.02)
        time.sleep(.3); listen.quit(); self.gone(self.pids()[-1], 3); t.join(8); listen.RUNNING.add(p := mock.Mock(tell=mock.Mock(), end=None)); listen.quit(); self.assertEqual(p.tell.call_count, 2); listen.RUNNING.discard(p); self.assertFalse(listen.RUNNING)
        with self.assertRaisesRegex(listen.Unanswered, "the service ends"): listen.asr([w], [])                    # none is started after it
        listen.OVER.clear(); real, began, on = subprocess.Popen.__init__, threading.Event(), threading.Event()
        def slow(*a, **kw): real(*a, **kw); began.set(); on.wait(5)                                              # it is there, and nobody knows of it yet
        with mock.patch.object(subprocess.Popen, "__init__", slow):
            t = threading.Thread(target=self.quiet, args=(lambda: listen.Own(["sleep", "60"]),)); t.start(); self.assertTrue(began.wait(5)); q = threading.Thread(target=listen.quit); q.start(); time.sleep(.2); self.assertTrue(q.is_alive()); on.set()
        q.join(8); t.join(8); end = time.time() + 3
        while listen.RUNNING and time.time() < end: time.sleep(.02)
        self.assertFalse(listen.RUNNING)
    def quiet(self, f):
        with contextlib.suppress(Exception): f()
    def test_no_filter_of_ours_lets_a_sentence_end_before_it_begins(self):
        import hear_grok
        u = hear_grok.whole([{"start": -.2, "end": -.1, "text": "好。", "words": []}], True); self.assertEqual((u["start"], u["end"]), (0, 0)); listen.heard(json.dumps({"utterances": [u]}).encode(), [], "Grok")
    def test_a_line_without_an_end(self):
        with mock.patch.object(listen, "LINE", 1000):
            self.program("import sys, time\nsys.stdin.buffer.readline()\nsys.stdout.write('{\"utterances\": [' + ' ' * 5000); sys.stdout.flush(); time.sleep(60)"); self.assertEqual(self.ear(open_=True).error, "the speech command: a line is too long")
        n = 7 * 300 * 60; long = {"utterances": [{"start": k * 10 / 3, "end": k * 10 / 3 + 3, "text": "标题改短一点好" + "。", "definite": True, "words": [[k * 10 / 3 + i / 3, k * 10 / 3 + i / 3 + .3, c] for i, c in enumerate("标题改短一点好")]} for k in range(n // 7 // 2)]}; self.assertLess(len(json.dumps(long)) * 2, listen.LINE)          # seven hours of quick speech with the seconds of every sign: half of it here
    def test_it_holds_for_every_service(self):
        """The filters are ours, but a computer in between may say something of its own. That finished stays finished was asked only of somebody's own program: a recording at a service does not end over it."""
        f = self.d / "x.py"
        for vendor, (name, _, rate, pace) in listen.VENDORS.items():
            self.speech(vendor=vendor, key_command="true")
            with mock.patch.dict(listen.VENDORS, {vendor: (name, str(f), rate, pace)}):
                for line, why in (self.BAD["no JSON"], self.BAD["no start"], self.BAD["no number"]):
                    with self.subTest(vendor, why=why):
                        f.write_text(f"import sys, time\nsys.stdin.buffer.readline()\nfor l in {(self.ONE, line)!r}: print(l, flush=True)\ntime.sleep(60)"); self.assertEqual(self.ear(open_=True).error, f"{name}: {why}")
                f.write_text(f"import sys\nsys.stdin.buffer.read()\nfor l in {(self.ONE, self.BAD['changed'][0], self.END)!r}: print(l, flush=True)")
                with self.subTest(vendor, why="changed"): self.assertIsNone(self.ear().error)
    def test_how_it_ends(self):
        for then, why in (("", "the speech command: cut off"), ("sys.exit(3)", "the speech command: 3"), ("os.kill(os.getpid(), 9)", "the speech command was stopped (-9)"), (f"sys.stdin.buffer.read(); print({self.END!r}); sys.exit(3)", "the speech command: 3"), (f"print({self.END!r}, flush=True); time.sleep(60)", "the speech command: ended before the sound did")):
            with self.subTest(then):
                self.says(self.ONE, then=then); e = self.ear(open_="60" in then); self.assertEqual(e.error.strip(), why); self.assertEqual([u["text"] for u in e.utts], ["老王。"]); self.gone(self.pids()[-1], 4)
                if "60" not in then: self.assertRaises((listen.Unanswered, listen.Unusable, RuntimeError), listen.asr, [self.wav((1, 0))], [])
        self.speech(vendor="command", command=["/nobody/there"])
        with self.assertRaisesRegex(RuntimeError, "^the speech command cannot be started: No such file"): listen.hearing([])
    def test_one_that_does_not_want_to_end(self):
        """It takes no notice of the end of its sound, nor of being asked. Then also one that has said everything, whose words are good."""
        deaf = "import signal\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\n"; self.program(deaf + "import time\ntime.sleep(60)"); e = test_flow.REAL_EAR([]); time.sleep(.5); at = time.time(); e.stop(); self.assertLess(time.time() - at, 2.9); self.gone(self.pids()[-1], .5); self.assertTrue(e.ended.wait(2))
        with mock.patch.object(listen, "GRACE", .5): self.program(f"{deaf}import sys, time\nsys.stdin.buffer.read(); print({self.END!r}, flush=True); time.sleep(60)"); e = self.ear(); self.assertIsNone(e.error); self.assertEqual([u["text"] for u in e.utts], ["老王。"]); self.gone(self.pids()[-1], 4)
    def test_what_it_started_goes_with_it(self):
        """A child that still holds its output would let us wait for ever."""
        child = f"import subprocess\np = subprocess.Popen([sys.executable, '-c', 'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)']); open({str(self.d / 'pid')!r}, 'a').write(f'{{p.pid}}\\n'); time.sleep(.3)\n"
        for then, why in ((child, "the speech command: cut off"), (f"{child}sys.stdin.buffer.read(); print({self.END!r})", None)):
            with self.subTest(why): self.says(then=then); self.assertEqual(self.ear(s=5).error, why); [self.gone(p) for p in self.pids()]
        self.assertEqual([[x["text"] for x in y] for y in listen.asr([self.wav((1, 0))], [])], [["老王。"]]); self.says(then=child + "time.sleep(60)"); e = test_flow.REAL_EAR([]); time.sleep(1); e.stop(); [self.gone(p) for p in self.pids()]
    def test_what_it_sees_of_us(self):
        with mock.patch.dict(os.environ, {"MUSAGETES_ADMIN_PASSWORD": "s3", "SIGN_IN_SECRET": "s3", "SPEECH_TOKEN": "t", "LC_ALL": "C"}):
            self.program(f"import json, sys\njson.dump(dict(os.environ), open({str(self.d / 'env')!r}, 'w')); sys.stdin.buffer.read(); print({self.END!r})", env=["SPEECH_TOKEN", "NOT_SET"]); self.assertIsNone(self.ear().error); seen = json.loads((self.d / "env").read_text())
            self.assertEqual({k: seen[k] for k in ("SPEECH_TOKEN", "LC_ALL", "PATH", "HOME")}, {"SPEECH_TOKEN": "t", "LC_ALL": "C", "PATH": os.environ["PATH"], "HOME": os.environ["HOME"]}); self.assertLessEqual({k for k in seen if not k.startswith("__")}, {"PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SPEECH_TOKEN", "LC_CTYPE"}); self.assertNotIn(str(test_flow.TMP), json.dumps({k: v for k, v in seen.items() if k != "TMPDIR"}))
    def test_a_configuration_that_is_wrong_says_where(self):
        ok = {"vendor": "command", "command": ["/bin/cat"]}
        for c, text in (({"command": None}, "speech.command"), ({"command": []}, "speech.command"), ({"command": "/bin/cat -u"}, "speech.command"), ({"command": ["/bin/cat", 5]}, "speech.command"), ({"command": [""]}, "speech.command"), ({"command": ["a\0b"]}, "speech.command"),
                        *(({"rate": x}, "speech.rate") for x in (7999, 48001, 16000.5, "16000", True, None)), *(({"pace": x}, "speech.pace") for x in (0, -1, "2", True, float("nan"), float("inf"))),
                        *(({"env": x}, "speech.env") for x in ("SPEECH_TOKEN", [5], ["A=b"], [""], {"A": "b"})), ({"env": ["SPEECH_TOKEN", "MUSAGETES_DATABASE"]}, "speech.env names MUSAGETES_DATABASE"), *(({k: "x"}, f"speech.{k} has no meaning") for k in ("ssh", "url", "model", "stream", "resource"))):
            with self.subTest(c):
                self.speech(**{**ok, **c})
                for f in (listen.speech, test_flow.REAL_DEAF, lambda: listen.hearing([])):
                    with self.assertRaisesRegex(RuntimeError, "^" + text): f()
        self.speech(**ok, ssh="", key_command="k", env=["A_1"], rate=8000, pace=.5); self.assertEqual(listen.speech()[1:], ("the speech command", None, 8000, .5)); self.speech(vendor="other")
        with self.assertRaisesRegex(RuntimeError, "speech.vendor is other, not one of doubao, openai, grok, gemini, command"): listen.speech()

class WholeOwn(Whole):
    """From the phone's sound to the letter, with a program of somebody's own."""
    program, says, pids, setUp_ = Own.program, Own.says, Own.pids, Whole.setUp
    def setUp(self): self.setUp_(); self.d = Path(tempfile.mkdtemp(dir=test_flow.TMP)); self.n = 0; self.logged = []; self.patch(worker, "log", lambda *a: self.logged.append(" ".join(map(str, a)))); self.program(OWN, pace=4)
    def far(self): pass
    def test_a_stream_that_breaks_is_taken_up_after_the_last_finished_sentence(self):
        """Its own words about it stand with the recording and nowhere in the log."""
        once = self.d / "once"; self.program(OWN, pace=4, head=f"import json, time\ndef seen():\n    if not os.path.exists({str(once)!r}): open({str(once)!r}, 'w'); time.sleep(.5); print(json.dumps({{'error': 'PatientError 老王 said HTTP 500'}}), flush=True); os._exit(0)")
        s = self.record(sound((1, 0), (1, None), (1, 1), (1, None), (1, 2)), self.LOOKS); self.post("finish/" + s, {"pieces": 4}); self.assertEqual("".join(i["quote"] for i in self.wait()), "".join(TEXT[:3])); self.assertEqual(sql("select tries from recording where id = %s", s)[0][0], 1)
        self.assertEqual(len(self.logged), 1); self.assertIn("(speech stream: the speech command gave an error)", self.logged[0]); self.assertNotRegex(self.logged[0], "Patient|老王|500")
    def test_what_was_not_understood_is_asked_a_second_time(self):
        self.program(OWN.replace("done = us(definite=True)", "done = [u for u in us(definite=True) if 'pace' in c or u['text'] != TEXT[1]]"), pace=4)
        s = self.record(sound((3, 0), (1, None), (1.5, 1), (1, None), (3, 2)), self.LOOKS); self.post("finish/" + s, {"pieces": 4}); self.assertEqual("".join(i["quote"] for i in self.wait()), "".join(TEXT[:3])); self.assertEqual(self.logged, [])

class Checked(Case):
    """`musagetes speech-check`, as whoever writes such a program runs it."""
    program, says = Own.program, Own.says
    def setUp(self): super().setUp(); self.d = Path(tempfile.mkdtemp(dir=test_flow.TMP)); self.n = 0
    def check(self, *a, code=0): r = subprocess.run([sys.executable, str(REPO / "server/client.py"), "speech-check", *map(str, a)], capture_output=True, text=True, timeout=60); self.assertEqual(r.returncode, code, r.stdout + r.stderr); return r.stdout + r.stderr
    def test_one_that_keeps_to_it(self):
        self.program(OWN, pace=9); self.assertIn("It keeps to the protocol", self.check()); f = self.d / "a.wav"; subprocess.run(["ffmpeg", "-v", "error", "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "-", str(f)], input=sound((1, 0), (.8, None), (1, 1), rate=16000), check=True); said_ = self.check(f); [self.assertIn(t, said_) for t in TEXT[:2]]
        self.speech(**json.loads(config.CONFIG.read_text())["speech"]); c = json.loads(config.CONFIG.read_text()); config.CONFIG.write_text(json.dumps({**c, "moved": "https://inbox.example.org"})); self.check(); self.assertNotEqual(self.check(self.d / "none.wav", code=1), "")
        self.speech(vendor="openai", key_command="false"); self.assertIn("openai", self.check())
        self.speech(vendor="command", command=[]); self.assertIn("speech.command", self.check(code=1)); self.speech(vendor="command", command=["/nobody/there"]); self.assertIn("cannot be started", self.check(code=1))
    def test_the_program_of_the_documentation(self):
        self.program(re.search(r"```python\n(.*?)```", (REPO / "docs/speech-command.md").read_text(), re.S)[1]); self.assertIn("It keeps to the protocol.\n", self.check()); e = test_flow.REAL_EAR([]); self.addCleanup(e.stop); e.add(Own.sound(self, (.5, None), (1, 0), (1, None), (2, 1))); e.close(); self.assertTrue(e.ended.wait(10)); self.assertIsNone(e.error); self.assertEqual(len(e.utts), 2); self.assertAlmostEqual(e.utts[1]["start"], 2.5, delta=.15)
    def test_every_way_to_break_it(self):
        read = "sys.stdin.buffer.read()\n"; end = '{"utterances": [], "last": true}'; one = lambda **u: json.dumps({"utterances": [{"start": 0, "end": 1, "text": "老王。", "definite": True, **u}], "last": True})
        cases = {**{name: (f"{read}for l in {(Own.ONE, line, Own.END)!r}: print(l)", why) for name, (line, why) in Own.BAD.items()}, "no last line": (read, "without a last line"), "exit": (f"{read}print({end!r}); sys.exit(3)", "exit code 3"), "more": (f"{read}print({end!r}); print({end!r})", "after its last line"),
                 "early": (f"print({end!r})", "before the end of the sound"), "fed early": (f"print('{{\"fed\": true}}', flush=True)\n{read}print({end!r})", "`fed` before the end of the sound"), "too long": (f"{read}print({one(end=99)!r})", "ends at 99"), "order": (read + "print(" + repr(json.dumps({"utterances": [{"start": a, "end": a + 1, "text": "好。", "definite": True} for a in (2, 0)], "last": True})) + ")", "order"),
                 "words": (f"{read}print({one(words=[[0, 1, '老李']])!r})", "`words`"), "error": (f"{read}print('{{\"error\": \"no model\"}}')", "no model"), "stays": (f"{read}print({end!r}, flush=True); time.sleep(60)", "did not end"), "reads nothing": (f"signal = __import__('signal'); signal.signal(signal.SIGTERM, signal.SIG_IGN)\nprint({end!r}, flush=True); time.sleep(4)", "SIGTERM"), "will not stop": (f"import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN)\nif not sys.stdin.buffer.read(9): print({end!r}); sys.exit()\n{read}time.sleep(3); print({end!r})", "SIGTERM")}
        from concurrent.futures import ThreadPoolExecutor
        def go(case):
            name, (code, why) = case; f = self.d / f"{name}.py"; f.write_text(f"import os, sys, time\nsys.stdin.buffer.readline()\n{code}"); c = self.d / f"{name}.json"; c.write_text(json.dumps({"speech": {"vendor": "command", "command": [sys.executable, str(f)]}})); r = subprocess.run([sys.executable, str(REPO / "server/client.py"), "speech-check"], env={**os.environ, "MUSAGETES_CONFIG": str(c)}, capture_output=True, text=True, timeout=90); return name, why, r.returncode, r.stdout + r.stderr
        with ThreadPoolExecutor(4) as x:
            for name, why, code, said_ in x.map(go, cases.items()):
                with self.subTest(name): self.assertEqual(code, 1, said_); self.assertIn(why, said_)

class Choice(Case):
    def line(self, **c):
        """What the filter is started with."""
        self.speech(**c); p = mock.Mock()
        with mock.patch.object(listen.subprocess, "Popen", return_value=p) as run: listen.hearing(["批准"], most=12)
        return Path(run.call_args[0][0][-1]).name, {k: v for k, v in json.loads(p.stdin.write.call_args[0][0]).items() if v}
    def test_who_is_asked(self):
        old = {"app_id_command": "a", "access_key_command": "b", "stream": "r"}; rest = {"words": ["批准"], "most": 12}
        for c in (old, {**old, "vendor": "doubao"}, {**old, "key_command": "k"}): self.assertEqual(self.line(**c), ("hear.py", {"app_id": "a", "access_key": "b", "resource": "r", **rest}))
        self.assertEqual(self.line(key_command="k", url="wss://x"), ("hear.py", {"key": "k", "url": "wss://x", **rest})); self.assertEqual(self.line(vendor="openai", key_command="k", model="m"), ("hear_openai.py", {"key": "k", "model": "m", **rest})); self.assertEqual(self.line(vendor="grok", key_command="k"), ("hear_grok.py", {"key": "k", **rest})); self.assertEqual(self.line(vendor="gemini", key_command="k"), ("hear_gemini.py", {"key": "k", **rest}))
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
