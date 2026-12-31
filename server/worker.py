"""One recording: listens while the person talks, passes the words on, makes the rows when they stop, puts the sound into one file. Everything it needs is in the store, so another one can go on where this one broke off."""
import sys, threading, time
import listen, rules, store
from config import now
from listen import why

STOP = threading.Event(); BUSY = set()         # serve ends: hand over, after the last finished sentence
class Over(Exception): pass                    # thrown away, or somebody else has it
def log(*a): print(now(), *a, file=sys.stderr, flush=True)
def within(m, x): return any(a <= x < b for a, b in m)
def behind(have, read):
    """Pieces that are here now and were not when later ones were listened to."""
    top = max((b for _, b in read), default=0); return [n for a, b in have for n in range(a, min(b, top)) if not within(read, n)]
def middle(w): return (w["start"] + w["end"]) / 2

class Job:
    def __init__(self, person, d):
        self.who, self.d, self.rid, self.run, self.todo = store.Who(person), d, d["id"], d["run"], d["todo_id"]; self.start = self.tail = 0
        about = self.todo or (d["device"] or {}).get("about")
        try: self.names = rules.names_in(store.about(self.who, about)) if about else list(rules.VERDICTS)
        except KeyError: self.names = list(rules.VERDICTS)
        t = store.todo(self.who, self.todo) if self.todo else {}; self.title = t.get("title", ""); self.ours = t.get("type") == "feedback"         # ours: about Musagetes itself. Nobody has to know it before it is sent, and no model reads it
    def keep(self, more=(), tail=()):
        if not store.keep(self.who, self.rid, self.run, more, tail): raise Over
    def calmly(self, work, *a):
        """Something that takes its time. Meanwhile the recording stays ours."""
        out = []; t = threading.Thread(target=lambda: out.append(attempt(work, *a)), daemon=True); t.start()
        while t.is_alive(): t.join(4); t.is_alive() and self.keep()
        if isinstance(out[0], Exception): raise out[0]
        return out[0]
    def hear(self):
        """Until the person has stopped and all of it is words. They are in the store, sentence by sentence. Gives the pieces they came from and the sound."""
        s = store.state(self.who, self.rid); ws = s["heard"]
        if ws and s["status"] in ("recording", "stopped") and self.unheard_in_file(s): store.let_go(self.who, self.rid, self.run, None, 0); raise Over               # what was heard then says nothing about it: from the start
        self.start = ws[-1]["end"] if ws else 0; ear, n, read, sound, kept, tail, closed, cuts = None, 0, [], [], 0, [], 0, {}
        beat = told = time.time(); upto = store.tell_live(self.who, self.rid, self.run, []) if self.todo else 0
        try:
            while True:
                if STOP.is_set(): store.let_go(self.who, self.rid, self.run); raise Over
                s = store.state(self.who, self.rid, False)
                if s["status"] not in ("recording", "stopped"): raise Over
                while not closed and (r := next((r for r in s["have"] if r[1] > n and (r[0] <= n or s["complete"])), None)):      # a hole is skipped only when nobody waits for it any more
                    if (at := max(n, r[0])) > n and not (free := store.over_hole(self.who, self.rid, self.run, n, at)):
                        if free is None: raise Over
                        break                                                   # it has just come: look again
                    n, b = store.sound(self.who, self.rid, at)
                    if n == at: raise ValueError("a piece is missing")          # thrown away meanwhile
                    ear = ear or listen.Ear(self.names, self.start); ear.add(b); read.append([at, n]); sound.append(b)
                if s["complete"] and not closed:
                    if not ear: return read, b""                                # not one piece came
                    ear.close(); closed = time.time()
                ended = ear and ear.ended.is_set()
                if ear and ear.error: raise RuntimeError("speech stream: " + ear.error)
                if closed and not ended and time.time() > (ear.fed + 12 if ear.fed else closed + 60 + sum(map(len, sound)) / 4000 / ear.pace): raise RuntimeError("speech stream: too slow")
                us = ear.utts if ear else []; more = []
                while kept < len(us) and (ended or us[kept]["definite"]): more += [{**x, "end": max(x["end"], x["start"] + .01)} for x in rules.sentences(us[kept])]; kept += 1
                rest = [p for n, u in enumerate(us[kept:], kept) for p in rules.pieces(u, cuts.setdefault(n, {}))]      # the unfinished sentence: only the person sees it
                if more or rest != tail or time.time() - beat > 4: self.keep(more, rest); beat = time.time(); tail = rest
                if ended: return read, b"".join(sound)
                if self.todo and not self.ours and kept and not closed and time.time() - told > 3: told = time.time(); upto = self.tell(upto)
                time.sleep(.15)
        finally: ear and ear.stop()
    def tell(self, upto, last=False):
        """The words on their way to the agent while the person still talks. The database lets one message through in 15 s."""
        s = store.state(self.who, self.rid); ws = [w for w in s["heard"] if w["start"] >= upto]
        rows = rules.said_rows(ws if last else rules.sure(ws, s["looks"]), s["looks"])
        if not last and rows != rules.said_rows(rules.sure(ws, s["looks"]), s["looks"], True, told=True): return upto                # they have just tapped something else, and it may be about what they say next. What is told cannot be put right
        return store.tell_live(self.who, self.rid, self.run, [{"start": r["start"], "end": r["end"], **rules.mark(r)} for r in rows]) if rows else upto
    def unheard_in_file(self, s):
        """A program before 007 put away what nobody had understood as well. Which seconds of the file those pieces are, nobody can tell any more."""
        return any(not within(s["used"], n) for n in range(self.d["filed"]))
    def late(self, s):
        """The seconds of pieces that came after later ones had been listened to."""
        if self.unheard_in_file(s): return [[0, round(listen.seconds(store.all_sound(self.who, self.rid)[1]) + .1, 2)]]
        if not (new := behind(s["have"], s["used"])): return None
        def upto(n):
            at, parts = 0, []
            for a, b in s["have"]:
                at = a
                while at < min(b, n):
                    to, x = store.sound(self.who, self.rid, at, n)
                    if to == at: raise ValueError("a piece is missing")         # thrown away meanwhile
                    at = to; parts.append(x)
            return listen.seconds(b"".join(parts))
        runs = [n for n in new if n - 1 not in new]; ends = [n + 1 for n in new if n + 1 not in new]
        return [[max(0, round(upto(a) - .1, 2)), round(upto(b) + .1, 2)] for a, b in zip(runs, ends)]
    def rows(self, s, ws, missed, filled):
        """One row for each stretch about the same place. Seconds that were made into rows before are not made into rows again, except where late sound changed what is heard, or where nothing was understood the first time."""
        runs = [[]]
        for w in ws:
            if within(s["covered"], middle(w)) and not (filled and any(a < w["end"] and w["start"] < b for a, b in filled) and not store.said_before(self.who, self.rid, w)): runs.append([])
            else: runs[-1].append(w)
        items = [rules.item("", **r, summary=r["quote"], place=r["target"]) for u in runs for r in rules.said_rows(u, s["looks"])]
        if not items: return []                                                 # silence, or noise: nobody said anything
        return items + [rules.item("", start=x, end=y, exact=True, ask=f"{int(x) // 60}:{int(x) % 60:02d} 那句没听清，说的是什么？") for x, y in missed if y - x >= 1.2 and not within(s["covered"], (x + y) / 2)]
    def finish(self, read, sound):
        """The words are complete: rows to check, by rule. A model sums up only when the agent cannot be reached."""
        s = store.state(self.who, self.rid)
        if not self.todo: return store.said_all(self.who, self.rid, self.run, read, [])
        if behind(s["have"], read): store.let_go(self.who, self.rid, self.run, None, 0); raise Over                # it came at the last moment: from the start again
        ws, missed = s["heard"], []
        if sound:
            more, missed = self.calmly(listen.again, sound, ws, s["looks"], s["covered"], self.d["tries"] == 0)
            if more: self.keep(more); ws = sorted(ws + more, key=lambda w: w["start"])
        filled = self.calmly(self.late, s); asked = store.asked(self.who, self.rid); filled = [*(filled or []), *asked] if filled or asked else None; items = self.rows(s, ws, missed, filled)
        if not self.ours: self.tell(store.tell_live(self.who, self.rid, self.run, []), True)
        if items and not self.ours and not store.reachable(self.who, self.todo):
            try: self.calmly(listen.recap, items, self.title)
            except Over: raise
            except Exception as e: log("recap:", why(e))        # their own words are shown instead
        if items: self.calmly(store.in_turn, self.who, self.rid)
        return store.said_all(self.who, self.rid, self.run, read, items, filled)
    def put_away(self):
        """The sound in one file, once nobody waits for the words any more."""
        if self.d["hush"] is not None: return self.hush()
        s = store.state(self.who, self.rid); n = self.d["filed"]
        while within(s["have"], n) and within(s["used"], n): n += 1             # what came while the rows were made has been listened to by nobody
        if self.todo and n > self.d["filed"]: self.calmly(store.file_sound, self.who, self.rid, self.run, n)
    def hush(self):
        """Nothing is left of what they deleted: only the seconds of the rows that stay are still to be heard."""
        n, b = self.calmly(store.all_sound, self.who, self.rid)
        try: b = self.calmly(listen.silenced, b, store.spans(self.d["hush"]))
        except listen.Unusable:
            if store.hush_failed(self.who, self.rid, self.run): log("worker:", self.rid, "could not be made silent three times: all its sound is deleted")
            return
        self.calmly(store.hushed, self.who, self.rid, self.run, b, n)

def attempt(work, *a):
    try: return work(*a)
    except Exception as e: return e
def work(person, rid):
    who = store.Who(person); d = store.claim(who, rid)
    if not d: return
    job = None
    try:
        job = Job(person, d)
        while d["status"] in ("recording", "stopped"):
            read, sound = job.hear()
            try: job.finish(read, sound); break
            except store.MoreSound: job.keep()                                  # listen on, from the last sentence
        job.put_away()
        # More sound may have come and been stopped meanwhile. Nobody else takes it while this one has the recording: it is given back, and taken again at once.
        if store.state(who, rid, False)["status"] == "stopped" and store.let_go(who, rid, d["run"]): work(person, rid)
    except (Over, rules.Changed, KeyError): pass                                # thrown away, or another one has it
    except store.Down as e: log("worker:", rid, why(e))                         # the lease ends by itself
    except Exception as e: log("worker:", rid, why(e)); attempt(store.let_go, who, rid, d["run"], str(e)[:400] or type(e).__name__, job.start if job else None)
def start(person, rid, after=lambda person: None):
    """after: tells the phones what is ready, if none of them has shown it by then."""
    def go():
        try: work(person, rid)
        except Exception as e: log("worker:", rid, why(e))
        finally: BUSY.discard(t)
        time.sleep(4.3); attempt(after, person)
    t = threading.Thread(target=go, daemon=True); BUSY.add(t); t.start()
