"""Doubao streaming speech to text, as a filter. It runs where the speech key is, here or on the far side of an ssh.

stdin: one line of JSON {app_id, access_key: commands that print them, or key for the one key of newer accounts, resource, words, url?, pace?, most?}, then raw 16 kHz mono s16 sound.
stdout: one JSON line {"utterances":[{start,end,text,definite,words?}], "last": bool} per change, {"fed": true} when all the sound was sent, or {"error": "..."}.
words: [[start, end, text], ...], when each word was spoken. Given while a sentence grows and once when it is finished: after an hour all of them would be too much to repeat.
"""
import io, json, struct, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
import websocket

URL = "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_async"
STEP = 6400                                   # 200 ms of sound
LINE = threading.Lock()
def say(v):
    with LINE: sys.stdout.write(json.dumps(v, ensure_ascii=False) + "\n"); sys.stdout.flush()
def out(c): return subprocess.run(["bash", "-c", c], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()
def packet(kind, flags, form, body): return bytes([0x11, kind << 4 | flags, form << 4, 0]) + struct.pack(">I", len(body)) + body
def talk(ws, src, pace, most):
    held = b""; at = time.time()
    while b := src.read1(STEP):
        held += b
        while len(held) > STEP:
            ws.send_binary(packet(2, 0, 0, held[:STEP])); held = held[STEP:]
            if pace: at += .2 / pace                                                       # a finished recording: faster than it was spoken, but not all at once
            elif most: at = max(at, time.time()) + .2 / most                                # one that goes on: no faster either, when much of it has piled up
            time.sleep(max(0, at - time.time()))
    say({"fed": True}); ws.send_binary(packet(2, 2, 0, held or bytes(3200)))               # once: a second end is an error to the service
def main():
    src = sys.stdin.buffer; c = json.loads(src.readline())
    if c.get("pace"): src = io.BytesIO(src.read())                # all of it first: the service hangs up when sound comes in slower than it is read
    who = {"X-Api-Key": c["key"]} if c.get("key") else {"X-Api-App-Key": c["app_id"], "X-Api-Access-Key": c["access_key"]}
    with ThreadPoolExecutor(2) as x: who = [f"{k}: {v}" for k, v in zip(who, x.map(out, who.values()))]
    ws = websocket.create_connection(c.get("url") or URL, timeout=30, header=[*who, f"X-Api-Resource-Id: {c.get('resource') or 'volc.seedasr.sauc.duration'}", f"X-Api-Connect-Id: {uuid.uuid4()}"])
    ws.settimeout(None)
    ws.send_binary(packet(1, 0, 1, json.dumps({"user": {"uid": "musagetes"}, "audio": {"format": "pcm", "codec": "raw", "rate": 16000, "bits": 16, "channel": 1},
        "request": {"model_name": "bigmodel", "enable_itn": True, "enable_punc": True, "enable_nonstream": True, "show_utterances": True, "result_type": "full", "end_window_size": 800,
                    "corpus": {"context": json.dumps({"hotwords": [{"word": w} for w in c.get("words", [])]}, ensure_ascii=False)}}}).encode()))
    threading.Thread(target=talk, args=(ws, src, c.get("pace"), c.get("most")), daemon=True).start(); before = None; told = {}
    while True:
        m = ws.recv()
        if not m: return say({"error": "closed early"})
        kind, flags, at = m[1] >> 4, m[1] & 15, (m[0] & 15) * 4
        if kind == 15: return say({"error": f"豆包 {struct.unpack('>I', m[at:at + 4])[0]} {m[at + 8:].decode(errors='replace')[:200]}"})
        if flags & 1: at += 4
        j = json.loads(m[at + 4:] or b"{}"); last = flags & 2 == 2
        now = [{"start": (a := max(0, u.get("start_time") or 0)) / 1000, "end": max(a, u.get("end_time") or 0) / 1000, "text": u["text"], "definite": bool(u.get("definite"))} for u in (j.get("result") or {}).get("utterances") or [] if u.get("text")]
        if now == before and not last: continue
        before = now; us = [u for u in (j.get("result") or {}).get("utterances") or [] if u.get("text")]; given = []
        for n, (u, x) in enumerate(zip(now, us)):
            if told.get(n) == u: given.append(u); continue
            try: w = [[w["start_time"] / 1000, w["end_time"] / 1000, w["text"]] for w in x.get("words") or [] if w.get("text")]
            except (KeyError, TypeError): w = []                                               # without them the text is still good
            given.append({**u, "words": w} if w else u)
            if u["definite"]: told[n] = u
        say({"utterances": given, "last": last})
        if last: return
if __name__ == "__main__":
    try: main()
    except websocket.WebSocketBadStatusException as e: say({"error": f"豆包 HTTP {e.status_code}"})
    except Exception as e: say({"error": type(e).__name__ + " " + str(e)[:200]})
    sys.stdout.flush(); __import__("os")._exit(0)                                          # the reading thread may still wait for sound
