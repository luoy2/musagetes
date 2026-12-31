"""What always has to be true, tried on many made-up cases: what is said, where, and what the person does in any order. Run in test/ with ../.venv/bin/python -m unittest test_random
A case that fails is made as small as it can be and kept in EXAMPLES, and tried first the next time, on every branch."""
import copy, itertools, json, os, time, unittest, uuid
from pathlib import Path
from unittest import mock
from hypothesis import HealthCheck, given, settings, strategies as st
from hypothesis.database import DirectoryBasedExampleDatabase
import test_flow, rules
from test_flow import setUpModule, tearDownModule                                 # a database and a service of its own

EXAMPLES = Path(os.environ.get("MUSAGETES_EXAMPLES") or Path.home() / ".local/state/musagetes-tests/examples")
def tries(n): return settings(max_examples=n * int(os.environ.get("MUSAGETES_TRIES", "1")), deadline=None, database=DirectoryBasedExampleDatabase(EXAMPLES), suppress_health_check=list(HealthCheck), print_blob=False)

# What the speech service gives: words with their seconds, signs or none, pauses short and long
WORDS = st.sampled_from(["费用", "这里", "OK", "3.5", "a.b", "改", "嗯", "我觉得", "v2", "批准", "人手太少"]); SIGNS = st.sampled_from(["", "", "", "，", "。", "？", "、", " ", "……", "!", "."])
@st.composite
def talk(d, most=6):
    out, t = [], 0
    for _ in range(d(st.integers(1, most))):
        ws, text = [], ""; t += d(st.floats(0, 4)); signs = d(st.booleans())
        for w, sign, rest, long in d(st.lists(st.tuples(WORDS, SIGNS, st.floats(0, 1.5), st.floats(.05, .6)), min_size=1, max_size=12)): t += rest; ws.append([round(t, 2), round(t + long, 2), w]); t += long; text += w + (sign if signs else "")
        out.append({"start": ws[0][0], "end": ws[-1][1], "text": text, "words": ws if d(st.integers(0, 5)) else [], "definite": True}); t = ws[-1][1]
    return out
ENGLISH = st.sampled_from(["Cut", "it", "OK", "3.5", "a.b", "the title", "v2", "Mr.", "now"]); STOPS = st.sampled_from([" ", " ", " ", ". ", "! ", "? ", ", ", "... ", '." '])
@st.composite
def english(d, most=4):
    out, t = [], 0
    for _ in range(d(st.integers(1, most))):
        ws, text = [], ""; t += d(st.floats(0, 4))
        for w, sign, rest, long in d(st.lists(st.tuples(ENGLISH, STOPS, st.floats(0, 1.5), st.floats(.05, .6)), min_size=1, max_size=10)): t += rest; ws.append([round(t, 2), round(t + long, 2), w]); t += long; text += w + sign
        out.append({"start": ws[0][0], "end": ws[-1][1], "text": text.strip(), "words": ws if d(st.integers(0, 5)) else [], "definite": True}); t = ws[-1][1]
    return out
BLOCKS = {b: b * 3 for b in "abcd"}
@st.composite
def eyes(d, to=60000, more=("drop",)):
    """What the page notes meanwhile: where they look, where the frame stands, what they tap and when they let go of it."""
    ev = [{"t": d(st.integers(0, to)), "type": k, "id": d(st.sampled_from("abcd"))} if k not in ("free", "drop") else {"t": d(st.integers(0, to)), "type": k} for k in d(st.lists(st.sampled_from(["look", "look", "hold", "free", "tap", *more]), max_size=25))]
    return {"events": sorted(ev, key=lambda e: e["t"]), "blocks": BLOCKS, "duration": to}
def bare(t): return "".join(t.split())
def cut(us): return [s for u in us for s in rules.sentences(u)]
class Said(unittest.TestCase):
    @tries(600)
    @given(talk(), eyes())
    def test_every_word_is_in_the_rows_once_and_in_its_order(self, us, log):
        said = cut(us); self.assertEqual(bare("".join(s["text"] for s in said)), bare("".join(u["text"] for u in us))); rows = rules.said_rows(said, log)
        self.assertEqual(bare("".join(r["quote"] for r in rows)), bare("".join(u["text"] for u in us))); self.assertTrue(all(a["start"] <= b["start"] for a, b in zip(rows, rows[1:])))
        self.assertEqual([r for r in rows if r.get("kind", "note") != "note"], [])                                              # "批准" is a word like any other
    @tries(400)
    @given(english(), eyes())
    def test_english_loses_no_word_and_no_two_stick_together(self, us, log):
        said = cut(us); rows = rules.said_rows(said, log); self.assertEqual(" ".join(r["quote"] for r in rows).split(), " ".join(u["text"] for u in us).split()); self.assertTrue(all(a["start"] <= b["start"] for a, b in zip(said, said[1:])))
        self.assertTrue(all(len(rules.sentences(u)) == 1 for u in us if not u["words"]))
    @tries(400)
    @given(talk(), eyes())
    def test_with_chinese_in_it_nothing_of_the_rules_for_english_counts(self, us, log):
        us = [{**u, "text": "改" + u["text"], "words": [[u["start"], u["start"], "改"], *u["words"]] if u["words"] else []} for u in us]; said = cut(us); rows = rules.said_rows(said, log)
        with mock.patch.object(rules, "english_stops", lambda t: [t]), mock.patch.object(rules, "together", lambda xs: "".join(x["text"] for x in xs)): self.assertEqual((cut(us), [r for r in rows if rules.HAN.search(r["quote"])]), (said, [r for r in rules.said_rows(said, log) if rules.HAN.search(r["quote"])]))
    @tries(400)
    @given(talk(3), st.data())
    def test_half_a_sentence_has_all_its_words_too(self, us, data):
        cuts = {}
        for n in range(1, len(us[0]["words"]) + 1):
            ws = us[0]["words"][:n]; u = {**us[0], "words": ws, "end": ws[-1][1], "text": us[0]["text"][:data.draw(st.integers(0, 3)) + sum(len(w[2]) for w in ws)]}; ps = rules.pieces(u, cuts); self.assertEqual("".join(p for *_, p in ps), u["text"]); self.assertTrue(all(a <= b for a, b, _ in ps))
    @tries(600)
    @given(talk(1), eyes(more=()), eyes(more=()))                                # after they let go it counts for a second when they are heard
    def test_words_belong_to_where_they_began_and_stay_there(self, us, log, after):
        for s in cut(us):
            a = round(s["start"] * 1000); at = rules.place(log, s["start"], s["end"])
            if not at or not any(e["t"] < a + 500 for e in log["events"] if e["type"] in ("look", "hold")): continue
            early = [e for e in log["events"] if e["t"] <= a + 500]; later = {**log, "events": early + [{**e, "t": e["t"] + a + 501} for e in after["events"]]}
            if any(e["type"] == "look" and e["t"] <= a - 500 for e in early): self.assertEqual(rules.place(later, s["start"], s["end"]), at)         # wherever they look afterwards
    @tries(400)
    @given(talk(1), eyes(), eyes(1000), st.sampled_from("abcd"), st.booleans())
    def test_what_was_heard_before_a_pause_stays_whatever_comes_after_it(self, us, log, after, block, talking):
        for s in cut(us):
            a, b = round(s["start"] * 1000), round(s["end"] * 1000) + 600; early = [e for e in log["events"] if e["t"] <= a] + [{"t": a, "type": "hold", "id": block}, {"t": b, "type": "free"}]
            self.assertEqual(*(rules.said_rows([s], {**log, "events": early + more}, talking) for more in ([], [{**e, "t": e["t"] + b + 1} for e in after["events"]])))
    @tries(400)
    @given(talk(), eyes())
    def test_a_row_seen_while_talking_is_the_row_of_the_letter(self, us, log):
        """While they talk the rows are made again and again, from what has come so far. Only the last one can still change, or go back to the one above it."""
        said = cut(us); log = {**log, "duration": max(log["duration"], said[-1]["end"] * 1000 + 1000)}; whole = rules.said_rows(said, log)               # what they looked at is known to the end
        for n in range(1, len(said)):
            to = said[n - 1]["end"] * 1000 + 1000; now = rules.said_rows(said[:n], {**log, "events": [e for e in log["events"] if e["t"] <= to], "duration": to}, True); had = [(r["quote"], r["target"]) for r in now[:-1]]; then = [(r["quote"], r["target"]) for r in whole[:len(had)]]
            if had and then[-1] != had[-1] and then[-1][0].startswith(had[-1][0]): then[-1] = (had[-1][0], then[-1][1])                           # a last row that goes back to the one above it: that one grows and stays where it is
            self.assertEqual(had, then)

# What the person does, in any order. `Person` keeps what should be true in the simplest way there is: what they last said about each point.
POINT = st.sampled_from("ab"); TEXT = st.sampled_from(["改主意了", "批准", "先别"]); CHOICE = st.sampled_from(["今天", "明天"])
ACT = st.one_of(st.tuples(st.just("answer"), POINT, CHOICE), st.tuples(st.just("answer"), POINT, st.none()), st.tuples(st.just("tap"), st.sampled_from(["approve", "none"])), st.tuples(st.just("untap")), st.tuples(st.just("speak"), st.lists(st.sampled_from(["keep", "delete", "write"]), min_size=1, max_size=3)),
    st.tuples(st.just("change"), st.integers(0, 9), st.one_of(st.none(), TEXT)), st.tuples(st.just("add"), st.booleans(), TEXT), st.tuples(st.just("undo"), st.integers(0, 3)), st.tuples(st.just("wait")), st.tuples(st.just("wait")), st.tuples(st.just("colleague")))
class Person:
    def __init__(self, test):
        self.t, self.n = test, itertools.count(1); test.me = "claude:" + str(uuid.uuid4()); test.agent("wait", process="p", take=True); self.q, self.r = test.ask("ab"), test.report(approve="上线")
        self.now, self.sent = {self.q: {}, self.r: {}}, {self.q: {}, self.r: {}}; self.done, self.last, self.never, self.over = [], {}, set(), False; self.known = self.begun = False               # sent: what the agent was told
        self.me, self.them = (f"studio/x{uuid.uuid4().hex[:8]}" for _ in range(2)); test.agent("name", name=self.me)
        self.view, self.held = {self.q: {}, self.r: {}}, {}                                                                                 # what an agent knows that goes by its letters alone
    def post(self, path, body, code=200):
        """Everything comes twice, as when the answer to it was lost on the way."""
        i = uuid.uuid4().hex
        for _ in range(2): self.t.post(path, body, code, **{"X-Request": i})
        return i
    def set(self, t, k, new, i=None):
        self.now[t].pop(k, None); self.last[t, k] = i
        if new: self.now[t][k] = new
        self.begun = self.begun or t == self.r                                   # also when all of it is taken back again: they write on
    def answer(self, q, choice):
        """Only a question that is open, or whose answer still waits for its minute, is answered so. See `change`."""
        if self.sent[self.q].get(q) or not choice and not self.now[self.q].get(q): return
        self.post(f"save/{self.q}/{q}", choice and {"choice": choice}); self.set(self.q, q, choice and ("answer", choice))
    def tap(self, what):
        """Also by a second device on which the report is still open: a verdict counts, or it is refused; it is never dropped without a word."""
        new = what, "批准：上线" if what == "approve" else ""; over = self.over; self.t.post("verdict/" + self.r, {"verdict": what, "log": test_flow.LOOKS}, 409 if over and self.now[self.r].get("tap") != new else 200)
        if not over: self.set(self.r, "tap", new)
    def untap(self):
        if self.now[self.r].get("tap", ("",))[0] in ("approve", "none") and not self.over: self.post("undo/" + self.r, {}); self.set(self.r, "tap", None)
    def speak(self, do):
        self.over = self.over or bool(self.now[self.r])                                                                                  # what waited for its minute goes into its letter when they begin
        self.done = [d for d in self.done if d[1] != self.r]                                                                                # and the page no longer offers to take a change back
        said = [f"第{next(self.n)}处{x}。" for x in do]; self.t.tid = self.r; self.t.said = [{"start": 10 * k + 1, "end": 10 * k + 3, "text": x} for k, x in enumerate(said)]; items = self.t.heard(); self.t.assertEqual([i["quote"] for i in items], said); ids = [i["id"] for i in items]
        for i, x in zip(items, do):
            if x != "keep": self.post("edit/" + self.r, {i["id"]: {"gone": True} if x == "delete" else {"summary": i["quote"] + "改过"}})
        self.never |= {i["quote"] for i, x in zip(items, do) if x == "delete"}; left = [i for i, x in zip(ids, do) if x != "delete"]
        if not left: self.t.post("drop/" + self.r); return
        self.over = True; self.t.post("send/" + self.r, {"shown": left[1:]}, 409); self.post("send/" + self.r, {"shown": left})                          # first by a page that has not shown them all
        for i, x in zip(items, do):
            if x != "delete": self.set(self.r, i["id"], ("note", i["quote"] + ("改过" if x == "write" else "")))
    def change(self, n, text):
        have = [(t, k) for t in (self.q, self.r) for k, v in self.now[t].items() if v[0] != "none"]
        if have: t, k = have[n % len(have)]; self.correct(t, k, text and ("answer" if t == self.q and k in "ab" else "note", text))
    def add(self, q, text):
        t = self.q if q else self.r
        if not q and self.begun or any(v[0] != "none" for v in self.now[t].values()): self.correct(t, f"note-{next(self.n)}", ("note", text))
    def correct(self, t, k, new):
        was = self.now[t].get(k); i = self.post("correct/" + t, {k: new and ({"text": new[1]} if new[0] == "answer" else new[1])}); self.set(t, k, new, i); self.done.append((i, t, k, was))
    def undo(self, n):
        """One change is taken back, as long as nothing newer was done to the same point. Taking back is something newer too: the page offers only the last one."""
        if not self.done: return
        i, t, k, was = self.done.pop(-1 - n % len(self.done)); stands = self.last.get((t, k)) == i; self.t.post("undo/" + t, {"of": i}, 200 if stands else 409, **{"X-Request": uuid.uuid4().hex})
        if stands: self.set(t, k, was)
    def colleague(self):
        you = "claude:" + str(uuid.uuid5(uuid.NAMESPACE_DNS, self.them)); self.t.agent("wait", session=you, process="p", take=True); self.t.agent("name", session=you, name=self.them); self.t.agent("tell", session=you, to=self.me, text="机主批准了上线", request_id=uuid.uuid4().hex)
    def wait(self):
        """The minute is over. The agent reads what it is told of, and then has to know exactly what the person last said, and nothing twice."""
        t = self.t; t.later(61); ls = [l for n in t.agent("wait", process="p")["notices"] for l in t.agent("read", id=n["id"])["letters"]]; t.agent("got", ids=[l["id"] for l in ls]); words = json.dumps(ls, ensure_ascii=False)
        for x in self.never: t.assertNotIn(x, words)
        mine = [l for l in ls if l["from"] == "机主"]; t.assertEqual([(l["kind"], l["from"][:8]) for l in ls if l["from"] != "机主"], [("word", "studio/x")] * (len(ls) - len(mine)))
        for l in mine:
            d = next(x for x in (self.q, self.r) if l["title"] == ("问" if x == self.q else "测试")); v = self.view[d]; gone = {}
            for x in [*l.get("replaces_too", []), *([l["replaces"]] if "replaces" in l else [])]: gone.update({k: v.pop(k) for k in self.held.pop(x) if k in v})
            rows = {x["id"]: ("answer", x["choice"] or x["text"]) for x in l.get("answers", [])}; rows.update({x["id"]: (x["kind"], x.get("summary") or x["quote"]) for x in l.get("items", [])}); rows.update({f"remark {l['id']} {n}": ("note", x) for n, x in enumerate(l.get("remarks", []))})
            if l.get("no_comment"): rows["tap"] = ("none", "")
            v.update(rows); self.held[l["id"]] = list(rows)
            for w in l.get("withdrawn", []):
                t.assertNotIn(w["id"], rows); same = lambda d: next((k for k, x in d.items() if k.startswith("remark") and w["id"].startswith("note-") and x[1] == w["was"]), None)
                if w["id"].startswith("note-"): t.assertNotIn(w["was"], l.get("remarks", []))                                          # it has no id here: the same words cannot stand and be taken back
                if gone.pop(same(gone), None) is None: v.pop(w["id"] if w["id"] in v else same(v), None)                              # it went with the letter this one replaces, or it stands in another
        plain = lambda d: sorted(("note", v[1]) if k.startswith(("note-", "remark")) else (k, *v) for k, v in d.items() if v[0] != "none" or len(d) == 1)           # "no comment" beside a comment is none
        for d in (self.q, self.r): t.assertEqual(plain(self.view[d]), plain(self.now[d]))
        same = [d for d in (self.q, self.r) if self.sent[d] == self.now[d]]; t.assertEqual([l["title"] for l in mine if (self.q if l["title"] == "问" else self.r) in same], [])                      # done and taken back is as if not done
        self.sent = copy.deepcopy(self.now); self.known = self.known or bool(self.now[self.r]); self.over = self.known                                          # was the agent never told anything of it, the report waits again
class Done(test_flow.Base):
    @tries(60)
    @given(st.lists(ACT, max_size=14))
    def test_whatever_they_do_the_agent_knows_what_they_last_said(self, acts):
        p = Person(self)
        for a, *with_ in [*acts, ("wait",)]: getattr(p, a)(*with_)
    def test_the_same_remark_twice_and_one_taken_back(self):
        """Found by reading: in two letters, and in one."""
        for acts in ([("add", True, "先别"), ("wait",), ("add", True, "先别"), ("wait",), ("undo", 1)], [("add", True, "先别"), ("add", True, "先别"), ("wait",), ("undo", 1)], [("add", True, "先别"), ("wait",), ("undo", 0), ("add", True, "先别")]):
            p = Person(self)
            for a, *with_ in [("answer", "a", "今天"), ("wait",), *acts, ("wait",)]: getattr(p, a)(*with_)
class Sound(test_flow.Sound):
    @tries(12)
    @given(st.data())
    def test_a_recording_is_whole_or_the_letter_says_what_is_missing(self, data):
        """The pieces come in any order, some twice, some never."""
        ps = self.ps = getattr(self, "ps", None) or test_flow.tones(8); n = len(ps); lost = data.draw(st.sets(st.integers(1, n - 1), max_size=2)); order = data.draw(st.permutations([k for k in range(n) if k not in lost])); again = data.draw(st.lists(st.sampled_from(order), max_size=3))
        self.tid = self.report(); self.begin(); self.pieces(ps, [*order, *again]); self.assertEqual(self.post("finish/" + self.s, {"pieces": n})["missing"], sorted(lost))
        if lost: test_flow.sql("update recording set sound_by = now() where id = %s", self.s)
        self.wait(); m = self.send(); self.assertEqual((m.get("sound_missing", 0), "".join(test_flow.words(m))), (len(lost), "".join(f"{k}。" for k in range(8) if k // 2 not in lost)))
    @tries(40)
    @given(st.data())
    def test_every_piece_is_listened_to_whatever_happens_to_the_worker(self, data):
        """The pieces come in any order and at any step of the worker. The database is away before or after a step, another worker takes over, the worker dies, ffmpeg is stopped. In the end every piece was listened to, and every word stands on the check page or in the letter."""
        store, worker, listen, sql = test_flow.store, test_flow.worker, test_flow.listen, test_flow.sql; ps = self.ps = getattr(self, "ps", None) or test_flow.tones(8); n = len(ps)
        left = [0, *data.draw(st.permutations(range(1, n)))] if data.draw(st.integers(0, 4)) else list(data.draw(st.permutations(range(n)))); first = data.draw(st.integers(1, n));       # without the beginning nothing can be read
        send = data.draw(st.booleans()); step = itertools.count()
        plan = data.draw(st.dictionaries(st.integers(0, 40), st.sampled_from(["piece", "piece", "piece", "before", "after", "taken", "dead", "ffmpeg"]), min_size=1, max_size=6)); broken = []; steps = {"claim", "state", "sound", "over_hole", "keep", "tell_live", "asked", "said_all", "file_sound", "let_go"}; over = listen.over
        def give():
            if left: self.pieces(ps, [left.pop(0)])
        class Store:
            def __getattr__(_, name):
                real = getattr(store, name)
                if name not in steps: return real
                def do(*a, **kw):
                    what = plan.pop(next(step), None)
                    if what == "piece": give()
                    if what == "ffmpeg": broken.append(1)
                    if what == "dead": raise worker.Over
                    if what == "taken": sql("update recording set run = gen_random_uuid(), work_at = now() where id = %s and run is not null", self.s)
                    if what == "before": raise store.Down("away")
                    got = real(*a, **kw)
                    if what == "after": raise store.Down("away")
                    return got
                return do
        def ended(code, *a, **kw):
            if broken: broken.pop(); code = -9
            return over(code, *a, **kw)
        def settle():
            """Until nothing is left to do. A worker that is gone is followed by the next one at once."""
            for _ in range(600):
                time.sleep(.05)
                sql("update recording set sound_by = now() where id = %s and status = 'stopped' and sound_by > now()", self.s)
                if worker.BUSY: continue
                st_, at = sql("select status, work_at is not null from recording where id = %s", self.s)[0]
                if not at and st_ != "stopped": return st_
                sql("update recording set work_at = now() where id = %s", self.s); test_flow.clock.second(); store.wake(test_flow.web.PERSON, self.s)
            self.fail(("never", sql("select status, tries, used from recording where id = %s", self.s)))
        def finish(): self.post("finish/" + self.s, {"pieces": n}); return settle()
        self.tid = self.report(); self.begin(); told = ""
        with mock.patch.object(worker, "store", Store()), mock.patch.object(listen, "over", ended):
            for _ in range(first): give()
            now = finish()
            if send and now == "heard" and self.draft()["items"]: told = json.dumps(self.send()["items"], ensure_ascii=False)
            while left: give()
            now = finish()
            for _ in range(4):
                if now != "failed": break
                self.post("retry/" + self.tid); now = settle()
        self.assertEqual(sql("select used @> int4range(0, %s), filed from recording where id = %s", n, self.s), [(True, n)]); told += "".join(i["quote"] for i in self.draft()["items"])
        self.assertEqual([k for k in range(8) if f"{k}。" not in told], [])
for x in [x for x in dir(test_flow.Sound) if x.startswith("test_")]: setattr(Sound, x, None)                                          # only its tools
