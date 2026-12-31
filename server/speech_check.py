"""`musagetes speech-check`: does your own speech program keep to docs/speech-command.md? It runs on this computer alone, with the settings that stand here, and asks no service.
Each line is looked at by what the service itself looks with. What was understood it cannot judge: with a recording it prints the sentences."""
import array, contextlib, math, signal, sys, threading, time
import listen, rules
from listen import ASKED, COMMAND, GRACE, LINE, Unanswered

LATE = 12                                      # seconds that worker.py waits after `fed`
OVER = .5                                      # so many seconds a sentence may end after the sound: models reckon in steps
def made(rate):
    """Six seconds of our own: two that hum like a voice, with silence around them."""
    hum = lambda t: 9000 * abs(math.sin(4 * math.pi * t)) * (math.sin(2 * math.pi * 140 * t) + .5 * math.sin(2 * math.pi * 700 * t)) / 1.5
    return array.array("h", (int(hum(t)) if .5 < (t := n / rate) < 2 or 3 < t < 4.5 else 0 for n in range(6 * rate))).tobytes()
def once(c, rate, pace, how, parts):
    """One run, as the service would do it. parts: sound, and between two of them a second in which it goes on. Gives what is wrong and the sentences."""
    p = listen.begin(c, ["Musagetes"], None, **{how: pace}); length = sum(map(len, parts)) / 2 / rate; no, said, shut, state = [], [], [], {}; told = threading.Event()
    def wrong(t): t in no or no.append(t)
    def feed():
        try:
            for n, b in enumerate(parts): n and time.sleep(1); p.stdin.write(b); p.stdin.flush()
        except OSError: "last" in state or wrong("it stopped reading before the end of the sound")
        shut.append(time.time())
        with contextlib.suppress(OSError): p.stdin.close()
    def look(l, n):
        nonlocal said
        j = listen.heard(l, said, COMMAND); us = j.get("utterances", said); said = us; last = j.get("last", False); done = [u for u in us if u["definite"] or last]
        for k in ("fed", "last"):
            if j.get(k):
                state.setdefault(k, time.time())
                if not shut: wrong(f"line {n}: `{k}` before the end of the sound")
        if any(b["start"] < a["start"] for a, b in zip(done, done[1:])): wrong(f"line {n}: the sentences are not in the order in which they were spoken")
        for u in us:
            if u["end"] > length + OVER: wrong(f"line {n}: a sentence ends at {u['end']:g} s, and the sound at {length:g} s")
            if u.get("words") and rules.letters(u["text"]) and rules.spoken(u) is None: wrong(f"line {n}: the `words` of a sentence are not its text, or their seconds go back")
    def read():
        n = 0
        while l := p.stdout.readline(LINE + 1):
            n += 1; state["good"] = True
            if "last" in state: wrong(f"line {n}: something after its last line"); break
            try: look(l, n)
            except Unanswered as e:
                state["good"] = False                                           # it may have been the last one
                if (t := str(e).removeprefix(COMMAND)).startswith(" gave"): t = " it" + t; state["last"] = time.time()          # that one is the last, too
                wrong(f"line {n}: " + t.lstrip(": "))
            if "last" in state: told.set()
        told.set()
    try:
        for f in (feed, read): threading.Thread(target=f, daemon=True).start()
        limit = len(parts) + 60 + length / pace * (2 if how == "pace" else 1)
        if not told.wait(limit): wrong(f"no last line within {limit:.0f} seconds")
        elif "last" not in state: p.end.join(GRACE); p.poll() or not state.get("good", True) or wrong("it ended without a last line")
        p.end.join(GRACE)
        if how == "most" and "last" in state and time.time() - state.get("fed", time.time()) > LATE: wrong(f"more than {LATE} seconds between `fed` and its end")
        if told.is_set() and p.end.is_alive(): wrong(f"it did not end within {GRACE} seconds of its last line")
        elif p.returncode: wrong(f"it ended with exit code {p.returncode}" if p.returncode > 0 else f"it was stopped by signal {-p.returncode}")
    finally: p.kill()
    return no, said
def stopped(c, pace, sound):
    """In the middle, as when a recording is thrown away."""
    p = listen.begin(c, [], None, most=pace)
    def feed():                                                                 # beside the rest: one that takes its time leaves the pipe full
        with contextlib.suppress(OSError): p.stdin.write(sound); p.stdin.flush(); time.sleep(.5); p.stdin.close()
    try:
        for f in (feed, lambda: [None for _ in p.stdout]): threading.Thread(target=f, daemon=True).start()
        time.sleep(.6); p.tell(signal.SIGTERM); p.end.join(ASKED); return [f"it did not end within {ASKED} seconds of SIGTERM"] if p.end.is_alive() else []
    finally: p.kill()
def run(file=None):
    try:
        c, name, _, rate, pace = listen.speech()
        if name != COMMAND: return print(f"speech.vendor is {c.get('vendor') or 'doubao'}: that filter is part of Musagetes, and there is nothing to check.")
        sound = listen.sounds(["ffmpeg", "-v", "error", "-i", file, "-vn", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]).stdout if file else made(rate); half = len(sound) // 4 * 2; bad = 0; found = []
        for what, go in (("a finished recording", lambda: once(c, rate, pace, "pace", [sound])), ("sound while it is spoken", lambda: once(c, rate, pace, "most", [sound[:half], sound[half:]])), ("no sound at all", lambda: once(c, rate, pace, "most", [])), ("stopped in the middle", lambda: (stopped(c, pace, sound[:half]), []))):
            no, said = go(); found = found or said; bad += len(no); print(f"{what}: " + ("ok" if not no else "".join("\n  " + x for x in no)), flush=True)
    except (RuntimeError, listen.Unusable, OSError, ValueError) as e: sys.exit(f"musagetes: {e}")
    for u in found if file else []: print(f"{u['start']:8.2f} – {u['end']:.2f}  {u['text']}")
    if bad: sys.exit(1)
    print("It keeps to the protocol." + ("" if found else " No sentence came, so none was looked at" + ("." if file else ": the sound was a made-up hum. Name a recording of speech, `musagetes speech-check FILE`.")))
