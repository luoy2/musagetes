"""What the person deleted before it was sent is gone for good: every word, and its seconds in the sound. What they sent keeps every second. Run in test/ with ../.venv/bin/python -m unittest test_wipe"""
import array, contextlib, io, json, math, re, subprocess, tempfile, threading, time, unittest, zipfile
from pathlib import Path
from unittest import mock
import test_flow                                                                 # first: it names the place where the program may write
import clock, export, listen, postgres, psycopg, rules, store, web, worker
from test_flow import Base, sql, tones, words

from test_flow import setUpModule, tearDownModule                                 # a database and a service of its own
BLOCKS = {"a": "费用", "b": "人手", "c": "日期"}
def three(at=((0, 2), (2.6, 4.6), (5, 7))):
    """One sentence over each of three passages."""
    return [{"start": a, "end": b, "text": t} for (a, b), t in zip(at, ("费用太高了。", "千万别告诉老王。", "周五之前交。"))], {"blocks": BLOCKS, "duration": 9000, "events": [{"t": int((a + b) * 500), "type": "tap", "id": i} for (a, b), i in zip(at, "abc")]}
def everywhere(text):
    """Every column of every table, and every place where it still stands."""
    return [t for (t,) in sql("select tablename from pg_tables where schemaname = 'musagetes' order by 1") if sql(f"select count(*) from musagetes.{t} x where x::text like %s", f"%{text}%")[0][0]]
def loud(sound, a, b, rate=48000):
    """How loud these seconds are, and how high the tone."""
    with tempfile.TemporaryDirectory() as t: f = Path(t) / "s"; f.write_bytes(sound); s = array.array("h", b"".join(listen.pcm(f, rate)))[int(a * rate):int(b * rate)]
    return math.sqrt(sum(v * v for v in s) / len(s)), round(sum(x < 0 <= y for x, y in zip(s, s[1:])) / (b - a))

class Pool(list):
    """The connections that wait to be used again. A thread that is late, such as the one that tells the phones, gives its own back after the program went on with another database: the next request would look for its things in the wrong one."""
    def append(self, c): super().append(c) if f" dbname={c.info.dbname} " in store.dsn() else c.close()
store.IDLE = Pool(store.IDLE)

class Talking(Base):
    def setUp(self): self.until(lambda: not worker.BUSY); sql("delete from todo"); super().setUp(); self.said, self.looks = three(); self.logged = []; self.patch(worker, "log", lambda *a: self.logged.append(" ".join(map(str, a))))
    def talk(self, n=8, which=None, finish=True):
        ps = tones(n); s = self.post("start", {"report": self.tid})["session"]; [self.post(f"chunk/{s}/audio/{i}", ps[i]) for i in which or range(len(ps))]; self.post("log/" + s, self.looks)
        if finish: self.post("finish/" + s, {"pieces": len(ps)})
        return s
    def edit(self, k, code=200, **c): self.post("edit/" + self.tid, {k: c}, code)
    def pass_(self, minutes=11): self.later(minutes * 60); sql("update act set at = at - make_interval(mins => %s)", minutes); self.passed = getattr(self, "passed", 0) + minutes
    def open_(self): return len(store.to_wipe())
    def wipe(self, minutes=11): self.pass_(minutes); store.wipe()
    def rec(self, s, what): return sql(f"select {what} from recording where id = %s", s)[0][0]
    def put(self, s): self.until(lambda: self.rec(s, "work_at is null and run is null"))
    def until(self, what):
        end = time.time() + 30
        while not what(): self.assertLess(time.time(), end); time.sleep(.05)
    def sound(self, s): return store.files.get(self.rec(s, "file"))
    def silent(self, s): store.wake(web.PERSON, s); self.until(lambda: self.rec(s, "hush is null and run is null"))

class Wiped(Talking):
    def test_the_middle_one_of_three(self):
        s = self.talk(); a, b, c = self.wait(); self.put(s); old = self.rec(s, "file"); self.edit(b["id"], summary="别告诉小李"); self.edit(b["id"], gone=True); m = self.send(); before = sql("select body::text from message where todo_id = %s", self.tid); rows = sql("select id, said, stands, sent from item where id = any(%s) order by id", [a["id"], c["id"]])
        store.wipe(); self.assertEqual(self.open_(), 0); self.assertIn("item", everywhere("千万别告诉老王")); self.assertIn("act", everywhere("别告诉小李"))                         # not before ten minutes are over
        self.pass_(); self.assertEqual(self.open_(), 1); store.wipe(); self.assertEqual((self.open_(), everywhere("老王"), everywhere("小李")), (0, [], [])); self.assertEqual(everywhere("费用太高了"), ["act", "item", "message"])
        self.assertEqual((sql("select body::text from message where todo_id = %s", self.tid), sql("select id, said, stands, sent from item where id = any(%s) order by id", [a["id"], c["id"]]), words(self.last())), (before, rows, ["费用太高了。", "周五之前交。"])); self.assertEqual(self.rec(s, "heard::text || tail || tail_at::text"), "[][]")
        self.silent(s); n = self.sound(s); ps = b"".join(tones(8)); self.assertNotEqual(self.rec(s, "file"), old); store.sweep_files(); self.assertFalse(store.files.path(old).exists()); self.assertEqual(self.rec(s, "(select count(*) from piece where recording_id = recording.id)"), 0)
        self.assertEqual(loud(n, 2.6, 4.6)[0], 0)
        for x, y in ((0, 1), (1, 2), (5, 6), (6, 7)): (v, f), (w, g) = loud(ps, x + .05, y - .05), loud(n, x + .05, y - .05); self.assertAlmostEqual(v, w, delta=v * .05); self.assertEqual(f, g)
        self.assertEqual([k for k, _ in sql("select * from dropped_files()") if k == old], [old])
    def taken(self):
        with zipfile.ZipFile(io.BytesIO(b"".join(export.pack(store.Who(web.PERSON))))) as z: self.assertIsNone(z.testzip()); return {n: z.read(n) for n in z.namelist()}
    def sounds(self, fs): return [b for n, b in fs.items() if n.startswith("sound/")]
    def test_no_sound_goes_along_that_still_has_a_sentence_they_struck(self):
        """One sentence of a row, the rest stays: before it is sent, before it is silent, and after. The page says that a sound is not there."""
        s, i, f, was, m = self.struck("周五之前交。", take=True); self.assertEqual([self.sounds(x) for x in self.took], [[], []]); [self.assertIn("这段声音没有放进来", x["index.html"].decode()) for x in self.took]; [self.assertNotIn("老王", b"".join(x.values()).decode(errors="replace")) for x in self.took]
        with mock.patch.object(store, "start_worker", lambda *a: None): self.wipe(); self.assertTrue(self.rec(s, "hush is not null")); self.assertEqual(self.sounds(self.taken()), [])
        self.silent(s); x = self.taken(); self.assertEqual(self.sounds(x), [self.sound(s)]); self.assertEqual(loud(self.sounds(x)[0], 2.2, 3.7)[0], 0); self.assertNotIn("没有放进来", x["index.html"].decode())
    def test_a_sound_that_cannot_be_cut_never_goes_along(self):
        """Its seconds were only shared out: the words go, and nobody can say where they are in the sound. Words that were only put otherwise keep theirs."""
        two = lambda n: [[0, .8, "费用"], [.8, 1.6, n], [2, 2.4, "周五"], [2.7, 3.5, "再发"]]
        for text, left, gone, sound in (("费用3万。周五再发。", "周五再发。", "费用3万", False), ("费用3万。周五再发。", "费用3万。周五再说。", "再发", True), ("费用3万。周五再发。", "都不要了。", "费用3万", False)):
            with self.subTest(left=left):
                sql("delete from todo where id = %s", self.tid); self.said = [{"start": 0, "end": 8, "text": text, "words": two("三萬")}]; self.looks = {"blocks": BLOCKS, "duration": 9000, "events": [{"t": 0, "type": "hold", "id": "a"}]}; self.tid = self.report(); s = self.talk(8); i, = self.wait(); self.put(s); self.edit(i["id"], summary=left); self.assertEqual(self.sounds(self.taken()), []); self.send(); self.wipe()
                self.assertEqual((everywhere(gone), self.rec(s, "hush is null"), self.rec(s, "uncut"), self.sounds(self.taken())), ([], True, not sound, [self.sound(s)] if sound else []))
                sql("update recording set uncut = false where id = %s", s); step = next(f for f in postgres.steps() if f.name.endswith("-to-take-along.sql")).read_text(); sql(re.search(r"^update recording .*;$", step, re.M)[0]); self.assertTrue(self.rec(s, "uncut"))                      # cleared before the step: nobody knows, so it stays here
    def test_a_row_deleted_beside_seconds_that_are_not_certain(self):
        self.said = [{"start": 0, "end": 1.6, "text": "费用3万。"}, {"start": 2, "end": 8, "text": "好。改短。", "words": [[2, 2.5, "好"], [3, 3.5, "改"], [3.5, 6, "短些"]]}]; self.looks = {"blocks": BLOCKS, "duration": 9000, "events": [{"t": 0, "type": "hold", "id": "a"}, {"t": 1800, "type": "hold", "id": "b"}]}; self.tid = self.report(); s = self.talk(8); rows = self.wait(); self.put(s)
        self.edit(rows[0]["id"], gone=True); self.send(); self.wipe(); self.assertEqual((self.rec(s, "sound_gone"), self.rec(s, "hush is null"), self.rec(s, "uncut")), (False, True, True)); x = self.taken(); self.assertEqual(self.sounds(x), []); self.assertIn("这段声音没有放进来", x["index.html"].decode())
    def test_whether_a_sentence_may_be_gone(self):
        heard = lambda *ls: [{"start": n * 2, "end": n * 2 + 1.5, "text": t, "exact": True} for n, t in enumerate(ls)]
        for ls, texts, yes in ((["甲好。", "乙坏。"], ["甲好。乙差。"], False), (["甲好。", "乙坏。"], ["甲好。"], False), (["甲好。乙坏。"], ["甲好。"], True), (["甲好。", "乙坏。"], ["甲好，乙差。"], True), (["甲好。", "乙坏。"], ["甲好。", "甲好。乙坏。"], False), (["别说。"], ["周五交。"], True), (["别说出去。"], ["别说出来。"], False), (["别说。"], [], True),
                (["Move the launch. Lower the price.", "Ask the team on Friday."], ["Move the launch."], True), (["每晚送药。", "每晚送饭。"], ["每晚送饭。周五改。"], True), (["Move the launch.", "Lower the price.", "Ask the team on Friday."], ["Move the launch."], False)):
            with self.subTest(ls=ls, texts=texts): h = heard(*ls); self.assertEqual(rules.unsure({"quote": rules.together(h), "start": 0, "end": h[-1]["end"]}, h, texts), yes)
        self.assertFalse(rules.unsure({"quote": ""}, [], ["x"]))
    def test_which_words_make_it_the_same_sentence(self):
        """Counted in words that say something, not in letters. Half of them have to be there."""
        for was, now, same in (("My PIN is 1234.", "My pen is blue.", False), ("我的密码是1234。", "我的手机是蓝的。", False), ("千万别告诉老王。", "另说", False), ("周三交。", "周五交。", True), ("Lower it to $80.", "Lower it to $18.", True), ("报价八十七万。", "报价二十二万。", True),
                ("Please review the launhc plan.", "Please review the launch plan.", True), ("千万别告诉老王。", "千万别告诉小王。", True), ("已。", "乙。", False), ("87。", "22。", False), ("甲乙。丙丁。", "甲乙，丙丁。", False), ("Is it him?", "Is it her?", True)):
            with self.subTest(was=was, now=now): self.assertEqual(rules.taken_out(None, {"quote": was, "start": 0, "end": 2}, [{"start": 0, "end": 2, "text": was}], [now])[0], [] if same else None); self.assertEqual(rules.taken_out(was, {}, [], [now])[0], [] if same else None); self.assertEqual(rules.unsure({"quote": was, "start": 0, "end": 2}, [{"start": 0, "end": 2, "text": was}], [now]), not same)
    def test_what_they_take_along_has_nothing_that_was_deleted(self):
        """From the moment of the tap on, long before the words are gone here. The sound of it stays away until the seconds are silent."""
        taken, sounds = self.taken, self.sounds; has = lambda fs, w: sorted(n.split("/")[0] for n, b in fs.items() if w.encode() in b)
        s = self.talk(); a, b, c = self.wait(); self.put(s); f = taken(); self.assertEqual(has(f, "老王"), ["data.json", "index.html"]); self.assertEqual(sounds(f), [self.sound(s)]); other = store.belongings(store.Who(store.owner("q", "q"))); self.assertEqual((other["todos"], other["recordings"]), ([], []))
        self.edit("note-1", summary="老王的薪水"); self.edit("note-1", gone=True); self.edit(b["id"], gone=True); f = taken(); self.assertEqual((has(f, "老王"), sounds(f)), ([], [])); self.assertEqual(has(f, "费用太高了"), ["data.json", "index.html"])
        self.send(); f = taken(); self.assertEqual((has(f, "老王"), sounds(f)), ([], [])); d = json.loads(f["data.json"]); self.assertEqual([(x["todo"], [r["text"] for r in x["rows"]]) for x in d["answers"]], [(self.tid, ["费用太高了。", "周五之前交。"])]); self.last(); self.assertEqual(len(json.loads(taken()["data.json"])["letters"]), 1)
        with mock.patch.object(store, "start_worker", lambda *a: None): self.wipe(); self.assertTrue(self.rec(s, "hush is not null")); self.assertEqual(sounds(taken()), [])
        self.silent(s); f = taken(); self.assertEqual((sounds(f), has(f, "老王")), ([self.sound(s)], [])); self.assertEqual(loud(sounds(f)[0], 2.6, 4.6)[0], 0)
    def test_what_was_not_sent_yet_goes_along_with_the_place_it_is_about(self):
        """Also after the next recording could not be read, and while they talk on. One that was moved stands where it is now, one that was deleted nowhere."""
        s = self.talk(); a, b, c = self.wait(); self.put(s); checking = lambda: [(x["place"], x["text"]) for t in json.loads(self.taken()["data.json"])["todos"] if t["id"] == self.tid for x in t["checking"]]
        self.edit(a["id"], at={"block_id": "z", "path": "/z", "target": "换到的这一段"}); self.edit("note-1", summary="手写的一条"); self.edit(b["id"], gone=True); was = checking(); self.assertEqual(was, [("换到的这一段", "费用太高了。"), (c["target"], "周五之前交。"), ("", "手写的一条")]); self.assertTrue(c["target"]); self.assertIn("换到的这一段", self.taken()["index.html"].decode())
        self.broken, self.said = 9, []; t = self.talk(); self.wait("failed"); self.assertEqual(checking(), was); self.put(t)
        self.broken = 0; self.post("drop/" + self.tid, {"failed": True}); self.said = [{"start": 1, "end": 3, "text": "再说一句。"}]; u = self.talk(finish=False); self.assertEqual(checking()[:3], was); self.post("discard/" + u); self.assertEqual(checking(), was)
        self.send(); self.assertEqual(checking(), []); self.assertEqual([r["text"] for r in json.loads(self.taken()["data.json"])["answers"][0]["rows"]], [x for _, x in was])
    def test_a_letter_that_went_on_to_another_session_goes_along(self):
        """The first one had been given it. That the second has not said so yet changes nothing."""
        s = self.talk(); self.wait(); self.put(s); self.send(); n = lambda: len(json.loads(self.taken()["data.json"])["letters"]); self.last(); self.assertEqual(n(), 1)
        for given, there in (("to_session", 1), ("null", 0)): sql(f"update message set given_to = {given}, handed_at = null, read_at = null where todo_id = %s", self.tid); self.assertEqual(n(), there)
    def test_all_of_it_is_from_one_moment(self):
        """Somebody sends in the middle of it: nothing is missing and nothing is there twice. And when something falls due just then, it is looked at once more."""
        s = self.talk(); self.wait(); self.put(s); real, ran = store.done, []
        def done(c, *a, **kw):
            r = real(c, *a, **kw)
            if not ran: ran.append(1); threading.Thread(target=self.send).run()
            return r
        with mock.patch.object(store, "done", done): d = json.loads(self.taken()["data.json"])
        self.assertTrue(ran); [t] = [t for t in d["todos"] if t["id"] == self.tid]; self.assertEqual((len(t["checking"]), [x for x in d["answers"] if x["todo"] == self.tid]), (3, []))
        real, n = store.taken_along, []
        def clash(c):
            n.append(1)
            if len(n) == 1: c.execute("do $$ begin raise exception 'x' using errcode = '40001'; end $$")
            return real(c)
        with mock.patch.object(store, "taken_along", clash): self.assertTrue(self.taken()); self.assertEqual(len(n), 2)
    def test_the_list_is_from_one_moment(self):
        """They send just as the list is read: the report still waits in it or is done, and never both. And when something falls due just then, it is looked at once more."""
        s = self.talk(); self.wait(); self.put(s); real, ran = store.done, []
        def done(*a, **kw):
            if not ran: ran.append(1); t = threading.Thread(target=self.send); t.start(); t.join()
            return real(*a, **kw)
        there = lambda h: ([d["id"] for d in h["docs"]].count(self.tid), [e.get("todo") for e in h["done"]["entries"]].count(self.tid))
        with mock.patch.object(store, "done", done): self.assertEqual(there(self.home()), (1, 0))
        self.assertTrue(ran); self.assertEqual(there(self.home()), (0, 1)); n = []
        def clash(c, *a, **kw):
            n.append(1)
            if len(n) == 1: c.execute("do $$ begin raise exception 'x' using errcode = '40001'; end $$")
            return real(c, *a, **kw)
        with mock.patch.object(store, "done", clash): self.assertEqual(there(self.home()), (0, 1)); self.assertEqual(len(n), 2)
    def test_all_of_it_thrown_away(self):
        s = self.talk(); self.wait(); self.put(s); f = self.rec(s, "file"); self.post("drop/" + self.tid); self.wipe(); self.assertEqual([everywhere(w) for w in ("老王", "费用太高", "周五之前")], [[], [], []]); store.sweep_files()
        self.assertFalse(store.files.path(f).exists()); self.assertTrue(self.rec(s, "sound_gone and file is null and looks = '{}'")); self.assertFalse(sql("select 1 from file where key = %s", f))
    def test_thrown_away_while_they_talk(self):
        self.early = self.said[:1]; s = self.talk(finish=False); self.until(lambda: everywhere("费用太高")); self.post("discard/" + s); self.assertEqual((everywhere("费用太高"), self.rec(s, "tail_at::text")), ([], "[]"))
    def test_nothing_was_understood_and_it_was_thrown_away(self):
        t = self.talk(); self.wait(); self.said = []; s = self.talk(); self.wait(); self.assertEqual(self.rec(s, "status"), "silent"); self.put(s); self.put(t); self.post("drop/" + self.tid); self.wipe(); self.assertTrue(self.rec(s, "sound_gone")); self.assertTrue(self.rec(t, "sound_gone"))
    def test_what_could_not_be_read_is_thrown_away_and_what_was_sent_stays(self):
        s = self.talk(); self.wait(); self.put(s); self.send(); self.broken = 9; self.said = []; t = self.talk(); self.wait("failed"); self.put(t); self.post("drop/" + self.tid, {"failed": True}); self.wipe(); self.assertTrue(self.rec(t, "sound_gone")); self.assertFalse(self.rec(s, "sound_gone or shut")); self.assertEqual(words(self.last()), ["费用太高了。", "千万别告诉老王。", "周五之前交。"])
    def test_typed_and_deleted(self):
        s = self.talk(); self.wait(); self.put(s); self.edit("note-1", summary="老王的工资是三万"); self.edit("note-1", summary="老王的薪水"); self.edit("note-1", gone=True); self.edit("note-2", summary="这句留下"); self.send(); self.wipe(); self.assertEqual((everywhere("三万"), everywhere("薪水")), ([], [])); self.assertIn("这句留下", words(self.last())); self.assertFalse(self.rec(s, "shut"))
    def test_of_two_recordings_only_the_one_is_touched(self):
        s = self.talk(); self.wait(); self.said = [{"start": 1, "end": 3, "text": "第二段里的老王。"}]; t = self.talk(); self.until(lambda: len(self.wait()) == 4); self.put(s); self.put(t); f = self.rec(s, "file"); self.edit(self.wait()[-1]["id"], gone=True); self.send(); self.wipe()
        self.assertEqual(everywhere("第二段里"), []); self.assertEqual((self.rec(s, "file"), self.rec(s, "shut"), self.rec(t, "sound_gone")), (f, False, True)); self.assertEqual(everywhere("千万别告诉老王"), ["act", "item", "message", "recording"])
    def test_what_was_in_a_letter_stays_also_when_it_was_taken_back(self):
        """A letter holds what it took back as {id, was}: the agent may have read it."""
        s = self.talk(); a, b, c = self.wait(); self.send(); self.last(); self.pass_(); self.post("correct/" + self.tid, {b["id"]: None}); self.due(); self.last(); self.assertEqual([(w["id"], w["was"]["quote"]) for w in sql("select body->'withdrawn' from message where id = %s", self.letters()[-1])[0][0]], [(b["id"], "千万别告诉老王。")])
        self.assertEqual(sql("select sent from item where id = %s", b["id"]), [(None,)]); self.pass_(); self.assertEqual(self.open_(), 0); store.wipe(); self.assertIn("item", everywhere("千万别告诉老王")); self.assertFalse(self.rec(s, "shut"))
    def test_an_answer_that_was_never_given_is_no_deleted_row(self):
        t = self.ask(); self.post(f"save/{t}/a", {"choice": "今天"}); self.due(t); self.pass_(); store.wipe(); self.assertEqual({q["text"] for q, in sql("select said from item where todo_id = %s", t)}, {"a？", "b？", "c？"})
    def test_not_while_anything_is_open(self):
        s = self.talk(); a, b, c = self.wait(); self.put(s); self.edit(b["id"], gone=True); self.pass_(); self.assertEqual(self.open_(), 0); self.edit(b["id"], gone=False); self.assertEqual(len(self.send()["items"]), 3); self.pass_(); self.assertEqual(self.open_(), 0)                      # they check it, and take it back
        t = self.talk(); self.wait(); b = self.draft()["items"][1]; self.edit(b["id"], gone=True); self.send(); self.pass_(); sql("update recording set run = gen_random_uuid(), work_at = now() + interval '1 min' where id = %s", t); self.assertEqual(self.open_(), 0)
        sql("update recording set run = null, work_at = null where id = %s", t); self.assertEqual(self.open_(), 1); self.post("correct/" + self.tid, {"note-7": "还有"}); self.assertEqual(self.open_(), 0); self.due(); self.last(); self.assertEqual(self.open_(), 0); self.pass_(); self.assertEqual(self.open_(), 1)
    def test_nothing_brings_it_back(self):
        s = self.talk(); a, b, c = self.wait(); self.put(s); self.edit(b["id"], gone=True); self.edit("note-1", summary="老王的薪水"); self.edit("note-1", gone=True); self.send(); self.pass_(); self.phone("POST", "/api/correct/" + self.tid, {"note-2": "补一句老王"}, **{"X-Request": "add-1"}); self.phone("POST", "/api/correct/" + self.tid, {"note-2": None}, **{"X-Request": "del-1"}); self.wipe(); self.assertEqual(everywhere("老王"), [])
        self.post("undo/" + self.tid, {"of": "del-1"}, 409); self.post("correct/" + self.tid, {b["id"]: "回来"}, 409); self.post("correct/" + self.tid, {"note-1": "回来"}, 409); self.post("correct/" + self.tid, {"note-2": "回来"}, 409)
        self.said, self.looks = three(); self.talk(); self.assertEqual([i["quote"] for i in self.wait() if not i.get("gone")], ["费用太高了。", "千万别告诉老王。", "周五之前交。"]); self.edit(b["id"], 409, gone=False); self.edit(b["id"], 409, at={"block_id": "a", "path": "p"}); self.edit("note-1", 409, summary="回来")
        self.assertEqual(sql("select count(*) from item where wiped > 'epoch' and (stands is not null or sent is not null or edit is not null)")[0][0], 0); self.assertEqual(everywhere("回来"), [])
    def test_the_log_still_leads_to_the_same_state(self):
        c = test_flow.HOST; c.execute((test_flow.REPO / "database/proof/replay.sql").read_text()) if not sql("select 1 from pg_proc where proname = 'replay'") else sql("grant delete, update (wiped) on item to musagetes_app"); self.addCleanup(lambda: sql("revoke delete, update (wiped) on item from musagetes_app")); s = self.talk(); a, b, _ = self.wait(); self.edit(b["id"], summary="小李"); self.edit(b["id"], gone=True); self.edit("note-1", summary="薪水"); self.edit("note-1", gone=True); self.send()
        def same():
            with store.tx(store.Who(web.PERSON)) as c: c.execute("reset role"); return c.execute("select replay(%s) as x", (self.tid,)).fetchone()["x"]
        self.assertTrue(same()); self.put(s); self.wipe(); self.assertEqual(everywhere("薪水"), []); self.assertTrue(same())
        for body, in sql("select body from act where todo_id = %s and kind = 'set'", self.tid): self.assertEqual({k: type(v) for k, v in body.items() if k in ("rows", "said", "edits")}, {k: dict for k in ("rows", "said", "edits") if k in body})

    # the rest of the sound
    def test_a_piece_that_never_came_is_waited_for_a_week_and_nothing_moves(self):
        n = len(tones(8)); s = self.talk(which=[0, 1, 3]); sql("update recording set sound_by = now() where id = %s", s); a, b, c = self.wait(); self.edit(b["id"], gone=True); self.send(); self.put(s); self.pass_(60 * 24 * 6); sql("update recording set started_at = now() - interval '6 days' where id = %s", s); self.assertEqual(self.open_(), 0); self.assertIn("item", everywhere("老王"))
        sql("update recording set started_at = now() - interval '7 days 1 min' where id = %s", s); self.assertEqual(self.open_(), 1); store.wipe(); self.assertEqual(everywhere("老王"), []); self.silent(s); got = self.sound(s); ps = b"".join(tones(8)[i] for i in (0, 1, 3))
        self.assertEqual([loud(got, x + .1, x + .9) for x in (3, 5)], [(0, 0), (0, 0)]); self.assertEqual([loud(got, x + .1, x + .9)[1] for x in (0, 1, 6)], [300, 340, 540]); self.assertEqual([loud(ps, x + .1, x + .9)[1] for x in (4, 5, 6)], [0, 0, 540])                 # the third piece is missing, and the fourth is still where it was
        # and now it comes: nobody says it was taken
        r = self.post(f"chunk/{s}/audio/2", tones(8)[2], 410); self.assertIn("来得太晚", r["error"]); self.post("finish/" + s, {"pieces": n}, 410); self.assertEqual(sql("select count(*) from piece where recording_id = %s", s)[0][0], 0); self.assertEqual(self.draft()["stage"], None)
        self.post(f"chunk/{s}/audio/1", tones(8)[1]); self.assertEqual(sql("select count(*) from piece where recording_id = %s", s)[0][0], 0); self.assertEqual(self.post("finish/" + s, {"pieces": 2})["missing"], [])                                                    # a repetition is none
        sql("update recording set started_at = now() - interval '31 days' where id = %s", s); self.assertEqual((sql("select purge('30 days')")[0][0], self.rec(s, "sound_gone")), (1, True)); self.post(f"chunk/{s}/audio/2", tones(8)[2], 410)                             # the hole will never be filled, and what is left does not wait for it
    def test_what_came_late_and_was_taken_is_heard_first(self):
        """The missing piece is here and the phone has thrown it away, but nobody has listened to it yet. Also after a week."""
        for days in (0, 8):
            for told in (True, False):
                with self.subTest(days=days, told=told):
                    self.said = three()[0]; s = self.talk(which=[0, 1, 3]); sql("update recording set sound_by = now() where id = %s", s); a, b, c = self.wait(); self.edit(b["id"], gone=True); self.send(); self.put(s); self.pass_(); sql("update recording set started_at = now() - make_interval(days => %s) where id = %s", days, s) if days else None
                    self.post(f"chunk/{s}/audio/2", tones(8)[2]); store.wipe(); self.assertFalse(self.rec(s, "shut")); self.assertEqual(sql("select count(*) from piece where recording_id = %s and n = 2", s)[0][0], 1)
                    self.said = three()[0] + [{"start": 4.2, "end": 4.9, "text": "这句来得晚。"}]; self.post("finish/" + s, {"pieces": len(tones(8))}) if told else (sql("update recording set sound_by = now() where id = %s", s), test_flow.clock.second())
                    self.until(lambda: any("来得晚" in str(x) for x in self.wait())); self.put(s); self.assertGreater(loud(self.sound(s), 4.3, 4.8)[0], 100); self.assertIsNone(self.rec(s, "sound_by")); self.send(); self.wipe(); self.assertTrue(self.rec(s, "shut")); self.silent(s); self.assertGreater(loud(self.sound(s), 4.3, 4.8)[0], 100); self.assertEqual(everywhere("老王"), []); self.assertIsNone(self.rec(s, "sound_by"))
    def test_what_comes_while_the_sound_is_put_away_is_heard_first(self):
        """The rows are made, and the missing piece comes before the worker looks what there is to put away. One deleted row lies across the hole, and something new was said in it."""
        for told in (True, False):
            with self.subTest(told=told):
                self.tid = self.report(); self.said = [{"start": .2, "end": 1.8, "text": "费用太高了。"}, {"start": 2.6, "end": 3.95, "text": "千万别告诉老王，"}, {"start": 6.05, "end": 6.3, "text": "老王会急。"}]; self.looks = {"blocks": BLOCKS, "duration": 9000, "events": [{"t": 900, "type": "tap", "id": "a"}]}
                there, go = threading.Event(), threading.Event(); real = worker.Job.put_away
                def later(job): there.set(); go.wait(20); real(job)
                with mock.patch.object(worker.Job, "put_away", later):
                    s = self.talk(which=[0, 1, 3]); sql("update recording set sound_by = now() where id = %s", s); a, b = self.wait(); self.assertTrue(there.wait(20)); self.assertEqual((b["start"], b["end"]), (2.6, 6.3)); self.post(f"chunk/{s}/audio/2", tones(8)[2]); go.set(); self.put(s)
                self.assertEqual((self.rec(s, "filed"), sql("select n from piece where recording_id = %s order by n", s)), (2, [(2,), (3,)]))                               # let go, and what nobody has heard is still a piece
                self.edit(b["id"], gone=True); self.send(); self.wipe(); self.assertFalse(self.rec(s, "shut")); self.said = self.said[:2] + [{"start": 4.3, "end": 5.8, "text": "这句是新的。"}] + self.said[2:]
                self.post("finish/" + s, {"pieces": 4}) if told else (sql("update recording set sound_by = now() where id = %s", s), test_flow.clock.second())
                self.until(lambda: any("这句是新的" in i["quote"] for i in self.wait())); self.put(s); self.assertEqual((self.rec(s, "filed"), sql("select n from piece where recording_id = %s", s), self.rec(s, "used @> int4range(0, 4)")), (4, [], True))
                [self.edit(i["id"], gone=True) for i in self.draft()["items"] if "老王" in i["quote"] and not i.get("gone")]; was = loud(self.sound(s), 4.4, 5.7)[0]; self.assertGreater(was, 5000); self.send(); self.wipe(); self.assertTrue(self.rec(s, "shut")); self.silent(s); self.assertAlmostEqual(loud(self.sound(s), 4.4, 5.7)[0], was, delta=300); self.assertEqual(loud(self.sound(s), 2.8, 3.8)[0], 0); self.assertEqual(everywhere("老王"), [])
    def test_words_in_the_place_of_an_approval(self):
        """The words go, and what was asked to undo them. The verdict can be given again, and the letter says that and nothing else."""
        d = self.tid = self.report(approve="上线"); fix = lambda v, r: self.phone("POST", "/api/correct/" + d, {"tap": v}, **{"X-Request": r}); undo = lambda r, code=409: self.post("undo/" + d, {"of": r}, code); approve = lambda: self.post("verdict/" + d, {"verdict": "approve", "log": test_flow.LOOKS})
        for n, how in enumerate(("deleted", "undone first", "taken back")):
            with self.subTest(how):
                approve(); fix("收回的私话", f"w{n}"); undo(f"w{n}", 200) if n == 1 else None; self.post("undo/" + d, {}) if n == 2 else fix(None, f"d{n}"); self.assertIn("act", everywhere("收回的私话")); self.pass_(); self.assertEqual(self.open_(), 1); store.wipe(); self.assertEqual((self.open_(), everywhere("收回的私话"), self.letters()), (0, [], []))
                undo(f"w{n}", 200 if n == 1 else 409); None if n == 2 else undo(f"d{n}"); self.assertEqual(everywhere("收回的私话"), []); self.assertEqual(sql("select stands from item where todo_id = %s", d), [(None,)])
        approve(); self.due(); test_flow.clock.second(); self.assertEqual([(i["kind"], i["summary"]) for i in self.last()["items"]], [("approve", "批准：上线")]); self.pass_(); self.assertEqual(self.open_(), 0)
        d = self.tid = self.report(approve="上线"); approve(); fix(None, "x"); self.pass_(); self.assertEqual(self.open_(), 0)                       # nothing of theirs is in it
    def test_words_in_the_place_of_an_approval_that_is_given_again(self):
        """The verdict stands again, so the row says nothing of the words any more. They go from the log all the same, each by itself: not what a letter had, not what stands, not what was only corrected."""
        d = self.tid = self.report(approve="上线"); fix = lambda v, r: self.phone("POST", "/api/correct/" + d, {"tap": v}, **{"X-Request": r}); approve = lambda: self.post("verdict/" + d, {"verdict": "approve", "log": test_flow.LOOKS}); undo = lambda r, code: self.post("undo/" + d, {"of": r}, code)
        def same():
            with store.tx(store.Who(web.PERSON)) as c: c.execute("reset role"); return c.execute("select replay(%s) as x", (d,)).fetchone()["x"]
        test_flow.HOST.execute((test_flow.REPO / "database/proof/replay.sql").read_text()) if not sql("select 1 from pg_proc where proname = 'replay'") else sql("grant delete, update (wiped) on item to musagetes_app"); self.addCleanup(lambda: sql("revoke delete, update (wiped) on item from musagetes_app"))
        approve(); fix("私话甲", "a1"); fix("私话乙", "a2"); fix(None, "a3"); approve(); self.due(); test_flow.clock.second(); self.assertEqual([(i["kind"], i["summary"]) for i in self.last()["items"]], [("approve", "批准：上线")]); letter = self.last()["items"]
        self.assertEqual((everywhere("私话甲"), everywhere("私话乙")), (["act"], ["act", "item"])); self.wipe(); self.assertEqual((everywhere("私话"), self.last()["items"], same()), ([], letter, True)); [undo(x, 404) for x in ("a2", "a3")]; self.assertEqual(everywhere("私话"), [])
        fix("改成先别上", "b1"); self.due(); test_flow.clock.second(); self.last(); fix("先别上，等周五", "b2"); fix(None, "b3"); self.due(); test_flow.clock.second(); self.last(); self.wipe(); self.assertEqual((everywhere("等周五"), same()), ([], True)); self.assertIn("message", everywhere("改成先别上")); self.assertIn("act", everywhere("改成先别上"))          # one was in a letter, one never was
        d = self.tid = self.report(approve="上线"); approve(); fix("先这样写", "c1"); fix("再这样写", "c2"); self.due(); test_flow.clock.second(); self.last(); self.wipe(); self.assertEqual((everywhere("先这样写"), same()), ([], True)); self.assertIn("act", everywhere("再这样写")); undo("c2", 404)                                  # corrected before it left: only what was sent stays
    def test_long_words_in_the_place_of_an_approval(self):
        """The letter has all of them, and what is taken away goes as a whole; also from a program that kept the beginning of them in one place and all in the other."""
        d = self.tid = self.report(approve="上线"); fix = lambda v: self.phone("POST", "/api/correct/" + d, {"tap": v}); approve = lambda: self.post("verdict/" + d, {"verdict": "approve", "log": test_flow.LOOKS}); long = lambda x: "  " + x * 5000 + " "
        approve(); fix(long("密")); fix(None); approve(); self.assertIn("act", everywhere("密密")); self.due(); test_flow.clock.second(); self.wipe(); self.assertEqual(everywhere("密密"), [])
        d = self.tid = self.report(approve="上线"); approve(); fix(long("旧")); sql("update act set body = jsonb_set(body, '{edits,tap,summary}', to_jsonb(left(btrim(body->'edits'->'tap'->>'summary'), 4000))) where todo_id = %s and body->'edits' ? 'tap'", d); sql("update item set edit = jsonb_set(edit, '{summary}', to_jsonb(left(btrim(edit->>'summary'), 4000))) where todo_id = %s", d)
        fix(None); approve(); self.due(); test_flow.clock.second(); self.wipe(); self.assertEqual(everywhere("旧旧"), []); d = self.tid = self.report(approve="上线"); approve(); fix(long("信")); self.due(); test_flow.clock.second(); self.assertIn("信" * 5000, words(self.last())[0])
    def test_long_words_that_begin_alike(self):
        """What a letter had, or what stands, does not keep what was taken away because it begins the same; nor does that take the other one with it."""
        fix = lambda v: self.phone("POST", "/api/correct/" + self.tid, {"tap": v}); approve = lambda: self.post("verdict/" + self.tid, {"verdict": "approve", "log": test_flow.LOOKS}); gone = lambda: (self.due(), test_flow.clock.second()); P = "甲" * 4000
        short = lambda: (sql("update act set body = jsonb_set(body, '{edits,tap,summary}', to_jsonb(left(body->'edits'->'tap'->>'summary', 4000))) where todo_id = %s and body->'edits'->'tap' ? 'summary'", self.tid), sql("update item set edit = jsonb_set(edit, '{summary}', to_jsonb(left(edit->>'summary', 4000))) where todo_id = %s and edit ? 'summary'", self.tid))
        for old in (False, True):
            with self.subTest(old=old):
                self.tid = self.report(approve="上线"); approve(); fix(P + "乙"); gone(); self.last(); fix(P + "丙"); short() if old else None; fix(None); gone(); self.wipe(); self.assertEqual((everywhere("甲丙"), "act" in everywhere("甲乙"), self.open_()), ([], True, 0))
                self.tid = self.report(approve="上线"); approve(); fix(P + "丁"); short() if old else None; fix(None); approve(); fix(P + "戊"); gone(); self.wipe(); self.assertEqual((everywhere("甲丁"), words(self.last())), ([], [P + "戊"])); self.assertEqual(sql("select stands->>'summary', edit->>'summary' from item where todo_id = %s", self.tid), [(P + "戊",) * 2])
    def same(self):
        test_flow.HOST.execute((test_flow.REPO / "database/proof/replay.sql").read_text()) if not sql("select 1 from pg_proc where proname = 'replay'") else sql("grant delete, update (wiped) on item to musagetes_app"); self.addCleanup(lambda: sql("revoke delete, update (wiped) on item from musagetes_app"))
        with store.tx(store.Who(web.PERSON)) as c: c.execute("reset role"); return c.execute("select replay(%s) as x", (self.tid,)).fetchone()["x"]
    def left(self): self.due(); test_flow.clock.second(); return self.last()
    def test_what_was_taken_back_to_what_a_letter_had(self):
        """The row is what was sent, and the correction beside it still another one. It goes, and what was sent stays."""
        fix = lambda v, r="": self.phone("POST", "/api/correct/" + self.tid, {"tap": v}, **{"X-Request": r or "r" + str(time.time())})
        for how in ("undo", "false", "next", "one step", "one step, first"):
            with self.subTest(how):
                self.tid = self.report(approve="上线"); self.post("verdict/" + self.tid, {"verdict": "approve", "log": test_flow.LOOKS}); stay = ["留下的甲" + how]; fix(stay[0], "a" + how); None if how == "one step, first" else self.left(); fix("收回的乙" + how, "b" + how)
                fix(False) if how == "false" else self.post("undo/" + self.tid, {"of": "b" + how} if "step" in how else {}); self.left() if how == "one step, first" else None
                if how == "next": stay.append("要发送的丙"); fix(stay[1]); self.left()
                self.wipe(); self.assertEqual((everywhere("收回的乙"), self.open_(), self.same()), ([], 0, True)); [self.assertLessEqual({"act", "item"} if x == stay[-1] else {"act"}, set(everywhere(x))) for x in stay]
    def test_a_correction_that_came_back_beside_what_a_letter_had(self):
        """Sent, corrected, put back, corrected again, and that one undone: the row is what was sent, and the first correction stands beside it. It goes. A correction that is itself what is sent stays."""
        post = lambda v, r: self.phone("POST", "/api/correct/" + self.tid, {self.k: v}, **{"X-Request": r}); undo = lambda r: self.post("undo/" + self.tid, {"of": r})
        def tap(): self.tid = self.report(approve="上线"); self.k = "tap"; self.post("verdict/" + self.tid, {"verdict": "approve", "log": test_flow.LOOKS}); post("寄出的甲", "a" + self.tid)
        def spoken(): self.said = [{"start": 1, "end": 3, "text": "寄出的甲。"}]; self.looks = {"blocks": BLOCKS, "duration": 9000, "events": [{"t": 900, "type": "tap", "id": "a"}]}; self.tid = self.report(); s = self.talk(); self.k = self.wait()[0]["id"]; self.put(s); self.send()
        for begin in (tap, spoken):
            with self.subTest(begin.__name__):
                begin(); self.left(); post("收回的乙", "b" + self.tid); post(False, "f" + self.tid); post("收回的丙", "c" + self.tid); undo("c" + self.tid); self.left(); self.wipe()
                self.assertEqual((everywhere("收回的乙"), everywhere("收回的丙"), self.open_(), self.same()), ([], [], 0, True)); self.assertLessEqual({"act", "item"}, set(everywhere("寄出的甲")))
        with self.subTest("sent after the undo"):
            tap(); post("收回的乙", "b" + self.tid); undo("b" + self.tid); self.left(); self.wipe(); self.assertEqual((everywhere("收回的乙"), self.open_(), self.same()), ([], 0, True)); self.assertEqual(sql("select stands->>'summary', edit->>'summary' from item where todo_id = %s", self.tid), [("寄出的甲",) * 2])
    def test_a_row_beside_one_that_is_deleted_keeps_its_sound(self):
        """Two sentences of one utterance in two rows, and the first is deleted. Written otherwise, the words still say when each was spoken. Where they do not, the sound stays and the words go; and when nothing is left, all of it goes."""
        for n, one, all_ in (("3万", True, False), ("三万", True, False), ("三萬", False, False), ("三萬", False, True)):
            with self.subTest(words=n, everything=all_):
                sql("delete from todo where id = %s", self.tid); self.said = [{"start": 0, "end": 8, "text": "费用3万。周五再发。", "words": [[0, .8, "费用"], [.8, 1.6, n], [2, 2.4, "周五"], [2.7, 3.5, "再发"]]}]
                self.looks = {"blocks": BLOCKS, "duration": 9000, "events": [{"t": 0, "type": "hold", "id": "a"}, {"t": 1800 if one else 3900, "type": "hold", "id": "b"}]}; self.tid = self.report(); s = self.talk(); a, b = self.wait(); self.put(s); f = self.rec(s, "file"); was = [loud(self.sound(s), x, y)[0] for x, y in ((.2, 1.5), (2.05, 2.35), (2.9, 3.4))]; self.assertGreater(min(was), 5000)
                self.edit(a["id"], gone=True); self.edit(b["id"], gone=True) if all_ else None; self.post("drop/" + self.tid) if all_ else self.send(); self.wipe(); self.assertEqual((everywhere("费用3万"), self.open_(), self.same(), self.rec(s, "hush is null")), ([], 0, True, not one))
                if all_: self.assertEqual((self.rec(s, "sound_gone"), self.rec(s, "file")), (True, None)); continue
                if one: self.silent(s)
                else: self.assertEqual(self.rec(s, "file"), f)
                got = [loud(self.sound(s), x, y)[0] for x, y in ((.2, 1.5), (2.05, 2.35), (2.9, 3.4))]; self.assertAlmostEqual(got[1], was[1], delta=400); self.assertAlmostEqual(got[2], was[2], delta=400); self.assertLess(got[0], 20) if one else self.assertAlmostEqual(got[0], was[0], delta=400)
    def test_seconds_that_were_only_shared_out_silence_nothing(self):
        """One utterance of several sentences: where its words do not say when each was spoken, all of it keeps its sound. The words that were struck go all the same."""
        three = [[1, 1.5, "好"], [3, 3.5, "改"], [3.5, 6, "短删"], [6, 6.5, "掉"]]; two = lambda n: [[0, .8, "费用"], [.8, 1.6, n], [2, 2.4, "周五"], [2.7, 3.5, "再发"]]
        for text, end, ws, left, gone, spans in (("费用3万。周五再发。", 8, two("三萬"), "周五再发。", "费用3万", None), ("费用3万。周五再发。", 8, two("三万"), "周五再发。", "费用3万", [[2, 8]]), ("好。改短。删掉。", 12, three, "好。删掉。", "改短", None), ("费用3万。周五再发。", 8, two("3万"), "周五再发。", "费用3万", [[2, 8]])):
            with self.subTest(text=text, words=ws):
                sql("delete from todo where id = %s", self.tid); self.said = [{"start": 0, "end": end, "text": text, "words": ws}]; self.looks = {"blocks": BLOCKS, "duration": end * 1000 + 1000, "events": [{"t": 0, "type": "hold", "id": "a"}]}; self.tid = self.report(); s = self.talk(end); i, = self.wait(); self.put(s); self.edit(i["id"], summary=left); f = self.rec(s, "file"); self.send(); self.wipe()
                self.assertEqual((everywhere(gone), sql("select said->'spans' from item where id = %s", i["id"])[0][0], self.rec(s, "hush is null"), self.open_(), self.same()), ([], spans, spans is None, 0, True)); self.assertEqual(self.rec(s, "file"), f)
    def test_an_english_sentence_that_is_deleted_loses_its_sound(self):
        """As the service gave it on 2026-12-25 for a made-up recording, spaces and all. In a row of its own, and in one row with the others."""
        at = [(.25, .37, "Do"), (.37, .57, "not"), (.61, .81, "tell"), (.81, 1.05, "Mister"), (1.05, 1.37, "Smith"), (1.61, 1.77, "yet"), (2.05, 2.25, "Is"), (2.25, 2.65, "version"), (2.65, 3.1, "2.0"), (3.3, 3.77, "ready"), (3.93, 4.1, "Send"), (4.1, 4.2, "it"), (4.2, 4.4, "on"), (4.5, 5.4, "Friday")]
        for alone in (True, False):
            with self.subTest(alone=alone):
                sql("delete from todo where id = %s", self.tid); self.said = [{"start": .25, "end": 5.47, "text": " Do not tell Mister Smith yet. Is version 2.0 ready? Send it on Friday.", "words": [x for a, b, w in at for x in ([-.001, -.001, " "], [a, b, w])]}]
                self.looks = {"blocks": BLOCKS, "duration": 9000, "events": [{"t": 0, "type": "hold", "id": "a"}, *([{"t": 1900, "type": "hold", "id": "b"}] if alone else [])]}; self.tid = self.report(); s = self.talk(); rows = self.wait(); self.put(s); was = [loud(self.sound(s), x, y)[0] for x, y in ((.4, 1.6), (2.2, 3.6), (4.1, 5.2))]; self.assertGreater(min(was), 5000)
                rest = "Is version 2.0 ready? Send it on Friday."; self.assertEqual([r["quote"] for r in rows], ["Do not tell Mister Smith yet.", rest] if alone else ["Do not tell Mister Smith yet. " + rest])
                self.edit(rows[0]["id"], gone=True) if alone else self.edit(rows[0]["id"], summary=rest); self.send(); self.wipe(); self.assertEqual((everywhere("Mister Smith"), self.open_(), self.same()), ([], 0, True)); self.silent(s)
                got = [loud(self.sound(s), x, y)[0] for x, y in ((.4, 1.6), (2.2, 3.6), (4.1, 5.2))]; self.assertLess(got[0], 20); [self.assertAlmostEqual(g, w, delta=400) for g, w in zip(got[1:], was[1:])]
    def test_words_for_a_row_that_is_out_of_the_letter(self):
        """A page that still showed it, or the row of an earlier letter: what they write there was never in a letter, and goes."""
        s = self.talk(); k = self.wait()[0]["id"]; self.put(s); self.edit(k, gone=True); self.edit(k, summary="旧页留下的乙"); self.edit(k, gone=False); self.edit(k, summary="寄出的丙"); self.send(); self.wipe(); self.assertEqual((everywhere("旧页留下的乙"), self.open_(), self.same()), ([], 0, True)); self.assertLessEqual({"act", "item", "message"}, set(everywhere("寄出的丙")))
        self.tid = self.report(); s = self.talk(); k = self.wait()[1]["id"]; self.put(s); self.send(); self.last(); self.post("correct/" + self.tid, {k: None}); self.left(); self.said = [{"start": 1, "end": 3, "text": "再加一句新话。"}]; t = self.talk(); self.wait(); self.put(t)
        self.edit(k, summary="丢弃前写的乙"); self.post("drop/" + self.tid); self.wipe(); self.wipe(); self.assertEqual((everywhere("丢弃前写的乙"), self.open_(), self.same()), ([], 0, True))
    def test_which_sentences_were_struck(self):
        """Only what is certain: where the words left could be of either sentence, both keep their sound."""
        for heard, text, stay in ((("我同意。", "我同意，周五发。"), "我同意。周五发。", None), (("我同意。", "我同意，周五发。"), "同意，周五发。", None), (("我同意。", "我同意，周五发。"), "我同意，周五发。", [[2, 3]]), (("好。", "好。", "发吧。"), "好。发吧。", None),
                                  (("费用高了。", "别告诉他了。", "周五交。"), "费用高了。周五交。", [[0, 1], [4, 5]]), (("费用高了。", "别告诉他了。", "周五交。"), "费用太高了，周五交。", [[0, 1], [4, 5]]), (("费用高了。", "别告诉他了。"), "费用高了。别告诉她。", None)):
            with self.subTest(text=text, heard=heard): h = [{"start": 2 * n, "end": 2 * n + 1, "text": t, "exact": True} for n, t in enumerate(heard)]; row = {"quote": "".join(heard), "start": 0, "end": 2 * len(heard) - 1}; self.assertEqual(rules.unstruck(row, h, [text]), stay); del h[-1]["exact"]; self.assertIsNone(rules.unstruck(row, h, [text]))
    def test_an_english_sentence_that_was_struck(self):
        heard = [{"start": 0, "end": 1, "text": "Too expensive.", "exact": True}, {"start": 2, "end": 3, "text": "Do not tell Bob.", "exact": True, "gap": True}, {"start": 4, "end": 5, "text": "Send it Friday.", "exact": True}]; row = {"quote": rules.together(heard), "start": 0, "end": 5}
        self.assertEqual(rules.unstruck(row, heard, ["Too expensive. Send it Friday."]), [[0, 1], [4, 5]]); self.assertEqual(rules.unstruck(row, heard, ["Send it Friday."]), [[4, 5]]); self.assertIsNone(rules.unstruck(row, heard, [row["quote"]]))
    def struck(self, *left, rows=1, take=False):
        """Three sentences, the last two in one row. That row is corrected and sent, and the time passes."""
        self.said = [{"start": .2, "end": 1.8, "text": "费用太高了。"}, {"start": 2, "end": 3.9, "text": "千万别告诉老王。"}, {"start": 4, "end": 5.5, "text": "周五之前交。"}]; self.looks = {"blocks": BLOCKS, "duration": 9000, "events": [{"t": 100, "type": "tap", "id": "a"}]}
        s = self.talk(); a, b = self.wait(); self.assertEqual(b["quote"], "千万别告诉老王。周五之前交。"); self.put(s); [self.edit(b["id"], summary=x) for x in left]; f = self.rec(s, "file"); was = [loud(self.sound(s), x, y)[0] for x, y in ((.4, 1.7), (2.2, 3.7), (4.2, 5.3))]; self.assertGreater(min(was), 5000); self.took = [self.taken()] if take else []; m = self.send(); take and self.took.append(self.taken()); return s, b["id"], f, was, m
    def test_a_sentence_struck_out_of_a_row(self):
        """The person takes one sentence out of a row and sends the rest. Nobody has it any more, and its seconds are silent; the others sound as before."""
        s, i, f, was, m = self.struck("千万别告诉老王。周五交。", "周五之前交。"); self.assertNotIn("老王", str(m["items"])); self.assertIn("item", everywhere("老王")); self.assertEqual(self.open_(), 0); self.wipe(); self.silent(s)
        self.assertEqual((everywhere("老王"), everywhere("周五交"), self.open_(), self.rec(s, "shut"), self.same()), ([], [], 0, True, True)); self.assertEqual(self.last()["items"], m["items"]); got = [loud(self.sound(s), x, y)[0] for x, y in ((.4, 1.7), (2.2, 3.7), (4.2, 5.3))]
        self.assertEqual(got[1], 0); self.assertAlmostEqual(got[0], was[0], delta=400); self.assertAlmostEqual(got[2], was[2], delta=400); self.assertIn("message", everywhere("费用太高了"))
        self.post("correct/" + self.tid, {i: "周六之前交。"}); self.assertEqual(words(self.left())[-1], "周六之前交。"); self.wipe(); self.assertTrue(self.same()); self.assertIn("act", everywhere("周五之前交"))                       # and it can still be corrected
    def test_a_row_said_in_other_words(self):
        """Only a few words are others. What was spoken goes from the text, and the sound stays as it is."""
        s, i, f, was, m = self.struck("千万别告诉小李。周五之前交。"); self.wipe(); self.pass_(); self.assertEqual((everywhere("老王"), self.open_(), self.rec(s, "shut"), self.rec(s, "file"), self.rec(s, "hush is null"), self.same()), ([], 0, True, f, True, True)); self.assertIn("message", everywhere("小李"))
    def test_what_was_sent_as_it_was_spoken_stays(self):
        """Corrected only after the agent had it, corrected and put back, or only moved to another part of the report."""
        s, i, f, was, m = self.struck(); self.post("correct/" + self.tid, {i: "周五之前交。"}); self.left(); self.wipe(); self.assertLessEqual({"act", "item", "message"}, set(everywhere("老王"))); self.assertEqual((self.rec(s, "file"), self.rec(s, "shut")), (f, False))
        for change in ({"summary": "千万别告诉老王。周五之前交。"}, {"at": {"block_id": "b", "path": "p", "target": "第二段", "section": ""}}):
            with self.subTest(change=change):
                self.tid = self.report(); self.said, _ = three(); s = self.talk(); b = self.wait()[1]; self.put(s); change = {"summary": b["quote"]} if "summary" in change else change; self.edit(b["id"], summary="别的说法"); self.edit(b["id"], summary=b["quote"]); self.edit(b["id"], **change); f = self.rec(s, "file"); self.send(); self.wipe()
                self.assertEqual((everywhere("别的说法"), self.rec(s, "file"), self.same()), ([], f, True)); self.assertLessEqual({"act", "item", "message"}, set(everywhere("老王")))
    def test_a_typed_row_keeps_only_what_was_sent(self):
        s = self.talk(); self.wait(); self.put(s); self.edit("note-1", summary="第一稿"); self.edit("note-1", summary="第二稿"); self.edit("note-1", summary="第三稿"); self.send(); self.wipe(); self.assertEqual((everywhere("第一稿"), everywhere("第二稿"), self.same(), self.open_()), ([], [], True, 0)); self.assertLessEqual({"act", "item", "message"}, set(everywhere("第三稿"))); self.assertFalse(self.rec(s, "shut"))
    def test_whatever_they_do_only_what_was_sent_or_stands_is_left(self):
        """Corrections, deletions, one step back, all of it back, the verdict once more and letters in any order, over a verdict, a spoken row and a typed one. Every wording has a name of its own."""
        import random
        for seed in range(int(__import__("os").environ.get("ROUNDS", 6))):
            with self.subTest(seed=seed):
                r = random.Random(seed); told, n, asked = set(), 0, []; self.said = [{"start": 1, "end": 3, "text": f"原话{seed}零。"}]; self.looks = {"blocks": BLOCKS, "duration": 9000, "events": [{"t": 900, "type": "tap", "id": "a"}]}
                verdict = r.random() < .5
                if verdict: self.tid = self.report(approve="上线"); self.post("verdict/" + self.tid, {"verdict": "approve", "log": test_flow.LOOKS}); ids = ["tap"]
                else:
                    self.tid = self.report(); rec = self.talk(); i = self.wait()[0]["id"]; ids = [i, "note-1"]
                    for _ in range(r.randrange(7)): n += 1; self.edit(r.choice(ids), **r.choice(({"summary": f"第{seed}稿{n}号。"}, {"summary": f"第{seed}稿{n}号。"}, {"gone": True}, {"gone": False})))
                    self.send()
                def seen(): told.update(re.findall(r"第\d+稿\d+号|原话\d+零", str([b for b, in sql("select body from message where todo_id = %s and by = 'person'", self.tid)])))
                seen()
                plan = [r.choice(("words", "words", "words", "delete", "undo", "step", "false", "approve", "leave", "leave", "wipe")) for _ in range(r.randrange(3, 12))]; back = r.random() < .4 and r.choice(ids)
                if back: n_ = r.randrange(len(plan)); plan[n_:n_] = ["words"] * r.randrange(2) + ["leave", "words", "false", "words", "step"]
                for what in plan:
                    k = back or r.choice(ids); q = f"q{seed}.{len(asked)}"
                    path, body = {"words": ("correct/", {k: f"第{seed}稿{n + 1}号。"}), "delete": ("correct/", {k: None}), "undo": ("undo/", {}), "step": ("undo/", {"of": r.choice(asked) if asked and r.random() < .3 else asked[-1] if asked else "none"}), "false": ("correct/", {k: False}), "approve": ("verdict/", {"verdict": "approve", "log": test_flow.LOOKS})}.get(what, (None, None))
                    if what == "words": n += 1
                    if path:
                        if what == "approve" and not verdict: continue
                        h = {"Tailscale-User-Login": "o", "X-Talk": "1", "X-Request": q, **self.cookie}; got = test_flow.http_("POST", "/api/" + path + self.tid, body, **h)[0].status; self.assertIn(got, (200, 400, 404, 409)); got == 200 and asked.append(q)
                    elif what == "leave": self.due(); test_flow.clock.second()
                    else: self.wipe()
                    seen()
                self.due(); test_flow.clock.second(); seen(); self.put(rec) if not verdict else None; self.wipe(); self.wipe()
                stands = set(re.findall(r"第\d+稿\d+号|原话\d+零", str(sql("select stands, sent from item where todo_id = %s", self.tid)))); left = set(re.findall(r"第\d+稿\d+号|原话\d+零", str([sql(f"select x::text from {t} x where todo_id = %s", self.tid) for t in ("act", "item", "recording")])))
                self.assertEqual(left - told - stands, set()); self.assertLessEqual(stands | told, left); self.assertEqual((self.open_(), self.same()), (0, True))
    def test_the_thirty_days_and_a_piece_that_comes_late(self):
        """It comes just before they are over, or just after. It is listened to, or the phone is told that it was too late; never taken and thrown away without a word."""
        n = len(tones(8)); old = lambda s: sql("update recording set started_at = now() - interval '31 days' where id = %s", s); purge = lambda: sql("select purge('30 days')")[0][0]
        s = self.talk(which=[0, 1, 3]); sql("update recording set sound_by = now() where id = %s", s); self.wait(); self.put(s); self.send(); self.post(f"chunk/{s}/audio/2", tones(8)[2]); old(s); self.assertEqual((purge(), self.rec(s, "sound_gone")), (0, False))
        self.said = three()[0] + [{"start": 4.2, "end": 4.9, "text": "这句来得晚。"}]; self.post("finish/" + s, {"pieces": n}); self.until(lambda: any("来得晚" in str(x) for x in self.wait())); self.put(s); self.assertEqual((purge(), self.rec(s, "sound_gone")), (1, True))
        s = self.talk(which=[0, 1, 3]); sql("update recording set sound_by = now() where id = %s", s); self.wait(); self.put(s); self.send(); old(s); self.assertEqual(purge(), 1); self.assertIn("来得太晚", self.post(f"chunk/{s}/audio/2", tones(8)[2], 410)["error"]); self.post(f"chunk/{s}/audio/1", tones(8)[1]); self.post("finish/" + s, {"pieces": n}, 410)
        self.assertEqual((self.post("finish/" + s, {"pieces": 2})["missing"], sql("select count(*) from piece where recording_id = %s", s)[0][0]), ([], 0))
    def test_what_the_old_program_left_does_not_stop_it(self):
        """Its acts for a letter have no items, and those of an empty report have none in them. Two lines are due for one to-do, so each act is gone over twice."""
        s = self.talk(); a, b, c = self.wait(); self.put(s); old = ['{"mail": "x", "kind": "review"}', '{"stage": "open", "items": {}}', '{"items": {"%s": {"stands": {"summary": "老王在这里"}, "edit": null, "sent": null}}}' % b["id"]]
        for x in old: sql("insert into act (person_id, seq, at, kind, by, todo_id, body) select person_id, max(seq) + 1000, now(), 'imported', 'person', %s, %s::jsonb from act where person_id = %s group by 1", self.tid, x, web.PERSON)
        self.edit(b["id"], gone=True); self.edit("note-1", summary="老王的薪水"); self.edit("note-1", gone=True); self.send(); self.pass_(); self.assertEqual(self.open_(), 2); store.wipe(); self.assertEqual((self.open_(), everywhere("老王")), (0, []))
        self.assertEqual([x for x, in sql("select body from act where kind = 'imported' and todo_id = %s order by seq", self.tid)], [{"mail": "x", "kind": "review"}, {"stage": "open", "items": {}}, {"items": {b["id"]: {"sent": None}}}])
    def test_the_sound_grows_too_old_while_it_is_made_silent(self):
        """The file that was just put in place of the other goes too, and not only the one that was there when the clock began to look."""
        s = self.talk(); a, b, c = self.wait(); self.put(s); self.edit(b["id"], gone=True); self.send(); self.pass_(); who = store.Who(web.PERSON)
        with mock.patch.object(store, "wake", lambda *a: None): store.wipe()
        sql("update recording set started_at = now() - interval '31 days', work_at = now() - interval '1 s' where id = %s", s); d = store.claim(who, s); k = store.new_file(who, f"sound/{s}-new", b"x"); other = threading.Thread(target=store.purge, args=("30d",))
        with store.tx(who) as c: store.do(c, "hushed", s, d["run"], k, d["filed"]); other.start(); time.sleep(1); self.assertTrue(other.is_alive())
        other.join(20); self.assertTrue(self.rec(s, "sound_gone and file is null")); self.assertEqual(sql("select count(*) from file where key like %s and (drop_at is null or drop_at > now())", f"sound/{s}%")[0][0], 0)
    def test_the_sound_goes_while_it_is_read(self):
        with mock.patch.object(store, "state", lambda *a: {"have": [[0, 4]]}), mock.patch.object(store, "sound", lambda *a: (0, b"")), self.assertRaises(ValueError): store.all_sound(store.Who(web.PERSON), "x")
    def test_one_that_fails_holds_up_none_of_the_others(self):
        """Two recordings of one person and a typed line are due, and the first cannot be done. The rest goes, and the trouble is told; when it is over the first goes too, and one more round changes nothing."""
        s = self.talk(); a, b, c = self.wait(); self.put(s); self.said = [{"start": 0, "end": 2, "text": "小李的地址。"}]; t = self.talk(); d = self.wait()[-1]; self.put(t); [self.edit(x, gone=True) for x in (b["id"], d["id"])]; self.edit("note-1", summary="小张的电话"); self.edit("note-1", gone=True); self.send(); self.pass_(); self.assertEqual(self.open_(), 3)
        sql("create function broken() returns trigger language plpgsql as $$ begin raise 'broken'; end $$"); sql("create trigger broken before update on recording for each row when (old.id = '%s') execute function broken()" % s)
        try:
            with self.assertRaisesRegex(Exception, "broken"): store.wipe()
        finally: sql("drop trigger broken on recording"); sql("drop function broken()")
        self.assertEqual((self.open_(), everywhere("小李"), everywhere("小张")), (1, [], [])); self.assertIn("item", everywhere("老王")); store.wipe(); self.assertEqual((self.open_(), everywhere("老王")), (0, [])); self.silent(s); self.silent(t)
        rest = lambda: [sql(f"select x::text from {n} x order by 1") for n in ("item", "act", "recording", "message")]; was = rest(); store.wipe(); store.wipe(); self.assertEqual(rest(), was)
    def test_the_page_was_closed_and_comes_back_to_say_it_was_all(self):
        s = self.talk(finish=False); sql("update recording set sound_by = now() where id = %s", s); test_flow.clock.second(); a, b, c = self.wait(); self.put(s); self.edit(b["id"], gone=True); self.send(); self.pass_(); self.assertEqual(self.open_(), 0); self.post("finish/" + s, {"pieces": len(tones(8))}); self.pass_(); self.assertEqual(self.open_(), 1)
    def test_the_borders(self):
        """What stays comes first. Side by side: nothing more than 0.2 s. With a pause: nothing at all of what was deleted."""
        for at, stay in ((((0, 2), (2, 4), (4, 6)), [[0, 2], [4, 6.15]]), (((0, 2.3), (2, 4), (3.8, 6)), [[0, 2.3], [3.8, 6.15]]), (((0, 2), (2.1, 4), (5, 6)), [[0, 2.05], [4.85, 6.15]])):
            with self.subTest(at):
                self.tid = self.report(); s = self.talk(); a, b, c = self.wait(); self.put(s)
                for i, (x, y) in zip((a, b, c), at): sql("update item set said = said || jsonb_build_object('start', %s::numeric, 'end', %s::numeric) where id = %s", x, y, i["id"])
                sql("update recording set heard = '[]' where id = %s", s); self.edit(b["id"], gone=True); self.send()
                with mock.patch.object(store, "start_worker", lambda *a: None): self.wipe(); self.assertEqual(store.spans(self.rec(s, "hush")), stay)
                self.silent(s); got = self.sound(s); self.assertEqual(loud(got, stay[0][1] + .05, stay[1][0] - .05)[0], 0); [self.assertGreater(loud(got, x, y)[0], 6000) for (x, y) in (at[0], at[2])]
    def test_a_worker_that_dies_does_not_count_and_the_next_one_does_it(self):
        s = self.talk(); a, b, _ = self.wait(); self.put(s); self.edit(b["id"], gone=True); self.send(); self.wipe(); who = store.Who(web.PERSON)
        for _ in range(4): d = store.claim(who, s); self.assertIsNotNone(d); sql("update recording set work_at = now() where id = %s", s)
        old = d; self.assertEqual(self.rec(s, "hush_tries"), 0); self.silent(s); self.assertEqual(loud(self.sound(s), 2.6, 4.6)[0], 0); self.assertRaises(rules.Changed, store.hushed, who, s, old["run"], b"x", 1)          # the one that woke up again is shut out
    def test_what_cannot_be_made_silent_three_times_goes_and_the_words_stay(self):
        s = self.talk(); a, b, _ = self.wait(); self.put(s); self.edit(b["id"], gone=True); self.send(); self.wipe(); f = self.rec(s, "file"); store.files.path(f).write_bytes(b"no sound at all" * 99)
        for n in (1, 2, 3): sql("update recording set work_at = now() where id = %s", s); store.wake(web.PERSON, s); self.until(lambda: self.rec(s, "run is null") and self.rec(s, "hush_tries") == n); self.assertEqual(self.rec(s, "sound_gone"), n == 3); self.assertEqual(self.logged, [f"worker: {s} could not be made silent three times: all its sound is deleted"][:n // 3])
        self.assertEqual(words(self.last()), ["费用太高了。", "周五之前交。"]); store.sweep_files(); self.assertFalse(store.files.path(f).exists())
    def test_a_disk_that_does_not_answer_does_not_count(self):
        s = self.talk(); a, b, _ = self.wait(); self.put(s); self.edit(b["id"], gone=True); self.send(); self.wipe()
        with mock.patch.object(store.files, "get", side_effect=store.Down("away")): sql("update recording set work_at = now() where id = %s", s); store.wake(web.PERSON, s); time.sleep(1)
        self.assertEqual((self.rec(s, "hush_tries"), self.rec(s, "hush is not null and not sound_gone")), (0, True)); sql("update recording set work_at = now() where id = %s", s); self.silent(s); self.assertEqual(loud(self.sound(s), 2.6, 4.6)[0], 0)

    def test_ffmpeg_that_is_stopped_or_has_no_room_says_nothing_about_the_sound(self):
        """Three such failures would delete all of the sound. Only what ffmpeg itself could not read or write counts."""
        s = self.talk(); a, b, _ = self.wait(); self.put(s); self.edit(b["id"], gone=True); self.send(); self.wipe(); real = subprocess.Popen; which = []
        def broken(cmd, *a, **kw):
            if cmd[0] != "ffmpeg" or (cmd[-1] == "-") == (which[0] == "write"): return real(cmd, *a, **kw)
            if which[0] == "none": raise FileNotFoundError("ffmpeg")
            return real(["sh", "-c", "cat > /dev/null; echo 'x: No space left on device' >&2; exit 228" if which[1] == "full" else "kill -9 $$"], *a, **kw)
        for how in (("read", "killed"), ("write", "killed"), ("write", "full"), ("none", "")):
            with self.subTest(how):
                which[:] = how; before = len(self.logged)
                with mock.patch.object(listen.subprocess, "Popen", broken): sql("update recording set work_at = now() where id = %s", s); store.wake(web.PERSON, s); self.until(lambda: len(self.logged) > before and self.rec(s, "run is null"))
                self.assertEqual((self.rec(s, "hush_tries"), self.rec(s, "hush is not null and not sound_gone and work_at is not null")), (0, True), self.logged)
        sql("update recording set work_at = now() where id = %s", s); self.silent(s); self.assertEqual(loud(self.sound(s), 2.6, 4.6)[0], 0); self.assertGreater(loud(self.sound(s), 5.2, 6.8)[0], 6000)

    # whose, and by whom
    def test_nobody_elses_and_never_what_was_sent(self):
        s = self.talk(); a, b, _ = self.wait(); self.put(s); self.edit(b["id"], gone=True); self.send(); self.pass_(); other = store.owner("p", "p")
        with store.tx(store.Who(other)) as c: self.assertEqual(store.do(c, "wipe_deleted"), 0)
        self.assertIn("item", everywhere("老王"))
        for role, q in (("musagetes_agent", "select wipe_deleted()"), ("musagetes_agent", "select * from to_wipe()"), ("musagetes_agent", "select * from dropped_files()"), ("musagetes_app", "update item set said = '{}'"), ("musagetes_app", "update item set wiped = now()"), ("musagetes_app", "update act set body = '{}'"), ("musagetes_app", "select * from deleted_rows()"), ("musagetes_app", "select * from dropped")):
            with self.subTest(q), self.assertRaises(Exception) as e, store.tx(store.Who(web.PERSON)) as c: c.execute(f"set local role {role}"); c.execute(q)
            self.assertIn("permission denied", str(e.exception))
        with store.tx(store.Who(web.PERSON)) as c: self.assertEqual(store.do(c, "wipe_deleted"), 1)
        self.assertEqual(everywhere("费用太高了"), ["act", "item", "message"])
    def test_two_rounds_at_once_and_a_piece_on_its_way(self):
        s = self.talk(); a, b, _ = self.wait(); self.put(s); self.edit(b["id"], gone=True); self.send(); self.pass_(); bad = []
        def go(f, *a):
            try: f(*a)
            except Exception as e: bad.append(e)
        ts = [threading.Thread(target=go, args=x) for x in ((store.wipe,), (store.wipe,), (store.put_piece, store.Who(web.PERSON), s, 1, tones(8)[1]))]; [t.start() for t in ts]; [t.join() for t in ts]; self.assertEqual((bad, everywhere("老王")), ([], [])); self.silent(s); self.assertEqual(loud(self.sound(s), 2.6, 4.6)[0], 0)

class Late(Talking, test_flow.Sound):
    """The third piece of four comes late, and whatever goes wrong then: what was said in it stands on the check page before anything is made silent. Real sound, a real ffmpeg, and a stand-in that hears the pitch of every second."""
    def setUp(self):
        super().setUp(); self.ps = tones(8); self.wrong = 0; hearing = listen.hearing
        def broken(*a, **kw):
            if self.wrong: self.wrong -= 1; raise RuntimeError("no answer")
            return hearing(*a, **kw)
        self.patch(listen, "hearing", broken)
    def first(self, which=(0, 1, 3)):
        self.tid = self.report(); s = self.s = self.post("start", {"report": self.tid})["session"]; self.post("log/" + s, {"duration": 9000, "blocks": {**BLOCKS, "d": "别的"}, "events": [{"t": t, "type": "hold", "id": i} for t, i in ((0, "a"), (1900, "b"), (3900, "d"), (5900, "b"), (6900, "c"))]})
        [self.post(f"chunk/{s}/audio/{i}", self.ps[i]) for i in which]; self.post("finish/" + s, {"pieces": 4}); sql("update recording set sound_by = now() where id = %s", s); return s
    def third(self): self.post(f"chunk/{self.s}/audio/2", self.ps[2])
    def rows(self): return [i["quote"] for i in self.wait() if not i.get("gone")]
    def later_on(self): sql("update recording set work_at = now() where id = %s and work_at is not null", self.s); store.wake(web.PERSON, self.s)
    def told(self):
        """All of it stands there. What they said beside it is deleted, and the late seconds sound as before."""
        got = "".join(self.rows()); self.assertEqual([k for k in (4, 5) if f"{k}。" not in got], []); self.put(self.s); self.assertEqual(sql("select filed, used @> int4range(0, 4) from recording where id = %s", self.s), [(4, True)]); was = loud(self.sound(self.s), 4.1, 5.9)[0]; self.assertGreater(was, 5000)
        [self.edit(i["id"], gone=True) for i in self.draft()["items"] if {"2", "3", "6"} & set(i["quote"]) and not {"4", "5"} & set(i["quote"]) and not i.get("gone")]; self.send(); self.wipe(); self.assertTrue(self.rec(self.s, "shut")); self.silent(self.s)
        self.assertAlmostEqual(loud(self.sound(self.s), 4.1, 5.9)[0], was, delta=400); self.assertEqual(loud(self.sound(self.s), 2.2, 3.7)[0], 0)
    def sent(self):
        """The first letter is on its way without it, and something of it was deleted. Then the piece comes."""
        self.first(); self.assertEqual(self.rows(), ["0。1。", "2。3。6。", "7。"]); self.put(self.s); self.edit(self.wait()[1]["id"], gone=True); self.send(); self.third()
    def finish(self): self.post("finish/" + self.s, {"pieces": 4})
    def test_nothing_goes_wrong(self): self.sent(); self.finish(); self.told()
    def test_three_failures_and_tried_again(self):
        self.sent(); self.wrong = 3; self.finish(); self.wait("failed"); self.assertEqual(sql("select used @> 2, status from recording where id = %s", self.s), [(False, "failed")]); self.finish(); self.assertEqual(self.draft()["stage"], "failed")      # only the person tries it again
        self.pass_(); self.assertEqual(self.open_(), 0); sql("update recording set started_at = now() - interval '9 days' where id = %s", self.s); self.assertEqual(self.open_(), 0); store.wipe(); self.assertGreater(loud(self.sound(self.s), 0.1, 1.9)[0], 5000); self.assertEqual(sql("select count(*) from piece where recording_id = %s", self.s)[0][0], 2)
        self.post("retry/" + self.tid); self.told()
    def test_three_failures_and_thrown_away(self):
        self.sent(); self.wrong = 3; self.finish(); self.wait("failed"); self.post("drop/" + self.tid, {"failed": True}); self.pass_(); self.assertEqual(self.open_(), 1); store.wipe(); self.assertEqual(self.open_(), 0); self.silent(self.s); got = self.sound(self.s)
        self.assertEqual([loud(got, x, y)[0] for x, y in ((2.2, 5.8), (6.2, 6.7))], [0, 0]); self.assertGreater(loud(got, .1, 1.9)[0], 5000)
    def test_it_comes_before_the_rows_are_written(self):
        """The worker has read all there was. Whether the database refuses its rows, or cannot be reached and another worker comes: the words before the hole are no proof any more."""
        for how in ("refused", "away", "killed"):
            with self.subTest(how):
                real, first = store.said_all, [True]
                def said_all(*a, **kw):
                    if first: first.clear(); self.third()
                    else: return real(*a, **kw)
                    if how == "away": raise store.Down("away")
                    if how == "killed": raise worker.Over
                    return real(*a, **kw)
                with mock.patch.object(store, "said_all", said_all):
                    self.first(); self.until(lambda: not first)
                    if how != "refused": time.sleep(.3); self.later_on()
                    self.told()
    def test_it_comes_when_the_worker_is_gone(self):
        """The one before had gone on over the hole and kept its words, and nobody was listening when the piece came."""
        with mock.patch.object(store, "said_all", mock.Mock(side_effect=worker.Over)) as m: self.first(); self.until(lambda: m.called)
        time.sleep(.3); self.assertIn("7。", str(self.rec(self.s, "heard"))); self.third(); self.later_on(); self.told()
    def test_half_of_what_ffmpeg_gave_is_nothing(self):
        """It is stopped by the computer after it gave a part: while the words are read, while the seconds of the late piece are measured, while the silence is looked for."""
        popen, run_ = subprocess.Popen, subprocess.run; cut = "import os, subprocess, sys; b = subprocess.run(sys.argv[2:], input=sys.stdin.buffer.read(), stdout=subprocess.PIPE).stdout; sys.stdout.buffer.write(b[:int(sys.argv[1])]); sys.stdout.flush(); os.kill(os.getpid(), 9)"
        for what in ("words", "seconds", "silence"):
            with self.subTest(what):
                self.sent(); n = []
                def Popen(cmd, *a, **kw):
                    if what == "words" and cmd[0] == "ffmpeg" and cmd[-1] == "pipe:1" and not n: n.append(1); return popen([test_flow.sys.executable, "-c", cut, "128000", *cmd], *a, **kw)
                    return popen(cmd, *a, **kw)
                def run(cmd, *a, **kw):
                    r = run_(cmd, *a, **kw)
                    if what == "seconds" and cmd[0] == "ffmpeg" and "pipe:0" in cmd: n.append(1); r = subprocess.CompletedProcess(cmd, -9, r.stdout[:int(4.08 * 32000)], b"") if len(n) == 2 else r
                    if what == "silence" and any("silencedetect" in str(x) for x in cmd): n.append(1); r = subprocess.CompletedProcess(cmd, -9, b"", b"") if len(n) == 1 else r
                    return r
                with mock.patch.object(listen, "subprocess", mock.Mock(wraps=subprocess, Popen=Popen, run=run, PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL, TimeoutExpired=subprocess.TimeoutExpired)): self.finish(); self.until(lambda: n); self.rows()
                self.told()
    def test_a_file_that_holds_what_nobody_understood(self):
        """A program before 007 put away what had failed three times, all in one file. Tried again after the step: all of it is listened to, for nobody can tell which seconds are new."""
        self.sent(); had = self.rec(self.s, "heard"); self.wrong = 3; self.finish(); self.wait("failed"); b = b"".join(self.ps); key = "sound/" + self.s + "-old"; store.files.put(key, b)
        sql("insert into file (key, person_id) values (%s, %s)", key, web.PERSON); sql("delete from piece where recording_id = %s", self.s); sql("update recording set file = %s, filed = 4, heard = %s::jsonb where id = %s", key, json.dumps(had), self.s); self.assertEqual(self.rec(self.s, "used @> 2"), False)
        self.post("retry/" + self.tid); self.told()
    def test_the_thirty_days_of_what_failed_three_times(self):
        """What was tried goes with the rest. What came since goes to a worker first, and what comes later is refused."""
        old = lambda: sql("update recording set started_at = now() - interval '31 days' where id = %s", self.s); purge = lambda: sql("select purge('30 days')")[0][0]
        self.wrong = 99; self.first(); self.wait("failed"); self.wrong = 0; self.third(); old(); self.assertEqual((purge(), self.rec(self.s, "sound_gone")), (0, False)); self.finish(); got = "".join(self.rows()); self.assertEqual([k for k in range(8) if f"{k}。" not in got], [])
        self.wrong = 99; self.first(); self.wait("failed"); self.wrong = 0; old(); purge(); self.assertTrue(self.rec(self.s, "sound_gone")); self.post(f"chunk/{self.s}/audio/2", self.ps[2], 410); self.post(f"chunk/{self.s}/audio/1", self.ps[1]); self.post("finish/" + self.s, {"pieces": 4}, 410); self.assertEqual(self.post("finish/" + self.s, {"pieces": 2})["missing"], [])
    def test_a_piece_that_comes_after_the_third_failure_was_not_tried(self):
        real, second, n, turn = store.let_go, clock.second, [], threading.RLock()          # the clock may not say in between that it has failed
        def let_go(who, rid, run, why=None, back_to=None):
            with turn:
                x = real(who, rid, run, why, back_to)
                if why and not n and self.rec(rid, "tries >= 3 and status = 'stopped'"): n.append(1); self.wrong = 0; self.third()
                return x
        def in_turn(*a):
            with turn: return second(*a)
        with mock.patch.object(store, "let_go", let_go), mock.patch.object(clock, "second", in_turn): self.wrong = 99; self.first(); got = "".join(self.rows())
        self.assertEqual(([k for k in range(8) if f"{k}。" not in got], n), ([], [1]))
    def test_a_piece_that_is_gone_in_the_middle_stops_nobody(self):
        """The list says that it is there, and it is not: that is an error like any other, and no worker turns in a circle."""
        real = store.sound
        for what, piece, late in (("as it is listened to", 3, False), ("as the late seconds are counted", 2, True)):
            with self.subTest(what):
                failed = lambda: self.rec(self.s, "error is not null"); away = [True]
                def sound(who, rid, at, upto=None):
                    if not away or late != (upto is not None) or at > piece: return real(who, rid, at, upto)
                    if at == piece: time.sleep(.05); return at, b""
                    return real(who, rid, at, min(upto or piece, piece))
                try:
                    if late: self.sent()
                    with mock.patch.object(store, "sound", sound): self.finish() if late else self.first(range(4)); self.until(failed)
                finally: away.clear()
                self.later_on(); self.assertEqual([k for k in ((4, 5) if late else range(8)) if f"{k}。" not in "".join(self.rows())], [])
for x in [x for x in dir(test_flow.Sound) if x.startswith("test_")]: setattr(Late, x, None)                                           # only its tools

class Silenced(unittest.TestCase):
    """A piece from the middle never came. Every piece carries its own time, so what follows stays at its seconds, in both forms that phones send."""
    def cut(self, form):
        if form == "mp4": return tones(10)
        pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-f", "s16le", "-ar", "48000", "-ac", "1", "-"], input=b"".join(tones(10)), capture_output=True, check=True).stdout
        b = subprocess.run(["ffmpeg", "-v", "error", "-f", "s16le", "-ar", "48000", "-ac", "1", "-i", "-", "-c:a", "libopus", "-b:a", "64k", "-cluster_time_limit", "2000", "-live", "1", "-f", "webm", "-"], input=pcm, capture_output=True, check=True).stdout
        at = [m.start() for m in re.finditer(b"\x1f\x43\xb6\x75", b)]; return [b[x:y] for x, y in zip([0, *at[1:]], [*at[1:], len(b)])]
    def test_mp4(self): self.hole("mp4")
    def test_webm(self): self.hole("webm")
    def hole(self, form):
        ps = self.cut(form); self.assertGreaterEqual(len(ps), 5); some = b"".join(p for i, p in enumerate(ps) if i != 2); new = listen.silenced(some, [[1, 2], [7, 8]]); high = lambda b: [f if v > 5 else 0 for v, f in (loud(b, k + .2, k + .8) for k in range(10))]                 # 5 of 32767: what stays rings a little in this form
        self.assertEqual([k for k, f in enumerate(high(some)) if not f], [4, 5]); self.assertEqual([k for k, f in enumerate(high(new)) if f], [1, 7]); self.assertEqual(new[:4] == b"\x1aE\xdf\xa3", form == "webm")
        for k in (1, 7): self.assertAlmostEqual(high(new)[k], 300 + 40 * k, delta=5); self.assertAlmostEqual(loud(new, k + .1, k + .9)[0], loud(some, k + .1, k + .9)[0], delta=300)
    def test_what_is_no_sound(self):
        for b in (b"", b"nonsense" * 99): self.assertRaises(listen.Unusable, listen.silenced, b, [[0, 1]])

class Before(unittest.TestCase):
    """The step into a database that is in use: what was deleted before it stays as it is."""
    def test_nothing_is_due_after_the_step(self):
        dsn = f"host={test_flow.TMP} dbname=old user=host"; all_ = postgres.steps()
        with mock.patch.object(postgres, "steps", lambda: [f for f in all_ if f.stem < "007"]): postgres.load(dsn)
        with psycopg.connect(dsn + " options='-c search_path=musagetes'", autocommit=True) as c:
            c.execute("insert into person (id, name) values ('00000000-0000-4000-8000-000000000001', 'x')"); p = "00000000-0000-4000-8000-000000000001"; c.execute("insert into credential (id, person_id, kind, name, hash) values ('mac1', %s, 'computer', '', sha256('x'))", (p,)); c.execute("insert into session (person_id, id, computer_id, host) values (%s, 'claude-00000001', 'mac1', 'claude:1')", (p,))
            for t, stage in (("done1", "done"), ("open1", "open"), ("ready1", "ready")):
                c.execute("insert into file (key, person_id) values (%s, %s)", ("report/" + t, p))
                c.execute("insert into todo (id, person_id, session, kind, title, file, sha256, imported, stage) values (%s, %s, 'claude-00000001', 'report', 't', %s, 'x', true, %s)", (t, p, "report/" + t, stage)); c.execute("insert into recording (id, person_id, todo_id, status, expected) values (%s, %s, %s, 'sent', 0)", ("rec-" + t, p, t))
                for i, src in (("s", "spoken"), ("n", "typed"), ("q", "question")): c.execute("insert into item (todo_id, person_id, id, source, recording_id, said) values (%s, %s, %s, %s, %s, '{\"quote\": \"旧话\", \"start\": 1, \"end\": 2}')", (t, p, i, src, "rec-" + t if src == "spoken" else None))
        postgres.load(dsn)
        with psycopg.connect(dsn + " options='-c search_path=musagetes'", autocommit=True) as c:
            self.assertEqual(postgres.version(c), all_[-1].stem); self.assertEqual(c.execute("select count(*) from to_wipe()").fetchone(), (0,)); self.assertEqual(c.execute("select todo_id, id from item where wiped is null order by 1, 2").fetchall(), [("done1", "q"), ("open1", "q"), ("ready1", "q")])
            c.execute("select begin_as(%s)", (p,)) ; self.assertEqual(c.execute("select count(*) from item where said::text like '%旧话%'").fetchone(), (9,))
            c.execute("update item set stands = '{\"kind\": \"note\"}' where todo_id = 'done1' and id = 's'"); c.execute("update item set stands = null where todo_id = 'done1' and id = 's'"); self.assertEqual(c.execute("select todo_id, recording_id from to_wipe()").fetchall(), [("done1", "rec-done1")])         # put back and deleted once more: that is new
class Stepped(Talking):
    BEFORE = "007"
    """People, reports and sound from before the step, over the same requests as ever. Then the step, and they go on."""
    def setUp(self):
        n = "old" + test_flow.uuid.uuid4().hex[:8]; self.dsn = f"host={test_flow.TMP} dbname={n} user=host"; steps = postgres.steps()
        with mock.patch.object(postgres, "steps", lambda: [f for f in steps if f.stem < self.BEFORE]): postgres.load(self.dsn)
        c = psycopg.connect(self.dsn + " options='-c search_path=musagetes'", autocommit=True); [c.execute(l) for i in (10, 13) for l in steps[i].read_text().splitlines() if "add column if not exists" in l]            # of 011 and 014: it is the program of today that writes into the tables of then
        c.execute("create function to_throw(t text) returns jsonb language sql stable as $$ select '{}'::jsonb $$")          # and asks what 030 answers
        idle = Pool(); claim = store.claim; self.addCleanup(lambda: [x.close() for x in (c, *idle)])
        self.patch(test_flow, "HOST", c); self.patch(store, "IDLE", idle); self.patch(store, "dsn", lambda: self.dsn.replace("user=host", "user=musagetes_app")); self.patch(store, "claim", lambda *a: (d := claim(*a)) and {"hush": None, **d}); self.patch(web, "PERSON", store.owner("o", "o")); store.this_computer(web.PERSON, test_flow.TOKEN, "mac"); self.then = contextlib.ExitStack(); self.then.enter_context(mock.patch.object(store, "still", store.agent)); real = store.do; self.then.enter_context(mock.patch.object(store, "do", lambda c, fn, *a, **kw: None if fn == "begun" else real(c, fn, *a, **kw))); self.addCleanup(self.then.close); super().setUp()          # nor was it known then since when somebody had their keys, nor (step 019) whether a start had come before
    def step(self): self.then.close(); postgres.load(self.dsn); self.assertEqual((postgres.version(test_flow.HOST), self.open_()), (postgres.steps()[-1].stem, 0))
    def rounds(self):
        for _ in range(3): self.wipe()
    def test_a_report_with_something_deleted_long_ago_is_used_as_ever(self):
        s = self.talk(); a, b, c = self.wait(); self.put(s); self.edit(b["id"], gone=True); self.edit("note-1", summary="老王的薪水"); self.edit("note-1", gone=True); self.send(); self.pass_(); self.step(); f = self.rec(s, "file")
        self.home(); self.draft(); fix = lambda k, v, r: self.phone("POST", "/api/correct/" + self.tid, {k: v}, **{"X-Request": r}); fix(a["id"], "费用改成三千", "r1"); self.post("undo/" + self.tid, {"of": "r1"}); fix(a["id"], "费用改成五千", "r2"); fix(c["id"], None, "r3"); fix("note-2", "再加一条", "r4"); self.due(); m = self.last()
        self.assertEqual((words(m), [w["id"] for w in m["withdrawn"]]), (["费用改成五千", "再加一条"], [c["id"]])); self.rounds(); self.said, self.looks = three(); t = self.talk(); d = [i for i in self.wait() if not i.get("gone")]; self.assertEqual(len([i for i in d if i["id"].startswith(t)]), 3); self.put(t); self.send(); self.rounds()
        self.assertEqual((self.rec(s, "file"), self.rec(s, "shut")), (f, False)); self.assertGreater(loud(self.sound(s), 2.8, 4.4)[0], 6000); self.assertEqual({k: x["quote"] for k, x in sql("select id, said from item where id = %s", b["id"])}, {b["id"]: "千万别告诉老王。"}); self.assertIn("act", everywhere("老王的薪水"))
    def test_one_thrown_away_beside_one_that_is_being_checked(self):
        """The to-do is not at rest at the moment of the step. What was deleted before it stays, what is deleted after it goes, also from the same recording."""
        s = self.talk(); self.wait(); self.put(s); self.post("drop/" + self.tid, {}); self.said = [{**u, "text": t} for u, t in zip(three()[0], ("乙一。", "乙二。", "乙三。"))]; t = self.talk(); a, b, c = [i for i in self.wait() if i["id"].startswith(t)]; self.put(t); self.edit(b["id"], gone=True); self.step(); f = self.rec(s, "file")
        self.edit(c["id"], gone=True); self.send(); self.rounds(); self.assertEqual((self.rec(s, "file"), self.rec(s, "sound_gone")), (f, False)); self.assertGreater(loud(self.sound(s), 2.8, 4.4)[0], 6000); [self.assertIn("item", everywhere(x)) for x in ("费用太高了", "千万别告诉老王", "周五之前交", "乙二")]
        self.assertEqual(everywhere("乙三"), []); self.silent(t); self.assertGreater(loud(self.sound(t), 2.8, 4.4)[0], 6000); self.assertEqual(loud(self.sound(t), 5.3, 6.8)[0], 0)
    def test_put_back_and_deleted_once_more_is_new(self):
        s = self.talk(); a, b, c = self.wait(); self.put(s); self.edit(b["id"], gone=True); self.step(); self.edit(b["id"], gone=False); self.edit(b["id"], gone=True); self.send(); self.wipe(); self.silent(s); self.assertEqual(everywhere("老王"), []); self.assertEqual(loud(self.sound(s), 2.8, 4.4)[0], 0)

class SteppedOnce(Stepped):
    """The same for the next step."""
    BEFORE = "008"
    def test_words_from_before_the_step_stay(self):
        d = self.tid = self.report(approve="上线"); fix = lambda v, r: self.phone("POST", "/api/correct/" + d, {"tap": v}, **{"X-Request": r}); approve = lambda: self.post("verdict/" + d, {"verdict": "approve", "log": test_flow.LOOKS})
        approve(); fix("旧的私话", "a1"); fix(None, "a2"); approve(); self.pass_(); self.step(); self.rounds(); self.assertIn("act", everywhere("旧的私话"))
        d = self.tid = self.report(approve="上线"); approve(); fix("新的私话", "b1"); fix(None, "b2"); approve(); self.due(); test_flow.clock.second(); self.last(); self.wipe(); self.assertEqual(everywhere("新的私话"), []); self.assertIn("act", everywhere("旧的私话"))
for x in [x for x in dir(Stepped) if x.startswith("test_")]: setattr(SteppedOnce, x, None)                                                     # only its tools

class SteppedTwice(Stepped):
    """And for the one after it."""
    BEFORE = "009"
    def test_words_from_before_the_step_stay_and_what_was_due_goes(self):
        fix = lambda v: self.phone("POST", "/api/correct/" + self.tid, {"tap": v}); new = lambda: (setattr(self, "tid", self.report(approve="上线")), self.post("verdict/" + self.tid, {"verdict": "approve", "log": test_flow.LOOKS})); left = lambda: (self.due(), test_flow.clock.second())
        new(); fix("改过的旧稿"); fix("寄出的旧稿"); left(); new(); fix("快到时候的话"); fix(None); self.post("verdict/" + self.tid, {"verdict": "approve", "log": test_flow.LOOKS}); left(); postgres.load(self.dsn); self.rounds()
        self.assertEqual(everywhere("快到时候的话"), []); [self.assertIn("act", everywhere(x)) for x in ("改过的旧稿", "寄出的旧稿")]; new(); fix("改过的新稿"); fix("寄出的新稿"); left(); self.rounds(); self.assertEqual(everywhere("改过的新稿"), []); self.assertIn("message", everywhere("寄出的新稿"))
for x in [x for x in dir(Stepped) if x.startswith("test_")]: setattr(SteppedTwice, x, None)                                                    # only its tools

class Leaving(Base):
    def test_an_account_goes_while_a_sound_is_put_away(self):
        """Both take the recording first and the files after it. The other way round each waits for the other, and the person is told to try again."""
        who = sql("insert into person (issuer, subject, name) values ('x', 'leaves', 'L') returning id")[0][0]; self.addCleanup(sql, "delete from person where id = %s", who); r = sql("insert into recording (person_id) values (%s) returning id", who)[0][0]; sql("insert into file (key, person_id, drop_at) values ('leaves', %s, now())", who)
        with psycopg.connect(test_flow.HOST.info.dsn) as c:
            c.execute("select from musagetes.recording where id = %s for no key update", (r,)); t = threading.Thread(target=store.forget, args=(store.Who(who),)); t.start(); end = time.time() + 20
            while not sql("select count(*) from pg_stat_activity where wait_event_type = 'Lock'")[0][0]: self.assertLess(time.time(), end); time.sleep(.02)
            self.assertEqual(c.execute("select key from musagetes.file where person_id = %s for update nowait", (who,)).fetchall(), [("leaves",)])
        t.join(20); self.assertEqual(sql("select count(*) from person where id = %s", who), [(0,)])
    def test_an_account_goes_while_the_clearing_up_holds_its_recordings(self):
        """The clearing up goes through many recordings in any order. The database ends one of the two, and here it is the deleting: it begins again by itself."""
        who = sql("insert into person (issuer, subject, name) values ('x', 'leaves too', 'L') returning id")[0][0]; self.addCleanup(sql, "delete from person where id = %s", who); a, b = sorted(sql("insert into recording (person_id) values (%s) returning id", who)[0][0] for _ in range(2)); lock = "select from musagetes.recording where id = %s for update"; bad = []
        def go():
            try: store.forget(store.Who(who))
            except Exception as e: bad.append(e)
        with psycopg.connect(f"host={test_flow.TMP} dbname=t user=super options='-c deadlock_timeout=20s'") as c:                    # it is never the one that is ended
            c.execute(lock, (b,)); t = threading.Thread(target=go); t.start(); end = time.time() + 20
            while not sql("select count(*) from pg_stat_activity where wait_event_type = 'Lock'")[0][0]: self.assertLess(time.time(), end); time.sleep(.02)
            c.execute(lock, (a,))
        t.join(20); self.assertEqual((bad, sql("select count(*) from person where id = %s", who)), ([], [(0,)]))

class Restored(Talking):
    """An older dump takes the place of the database: what was deleted after it was made does not come back with it."""
    def setUp(self): sql("delete from erased"); super().setUp()
    def dump(self): f = Path(tempfile.mkdtemp(dir=test_flow.TMP)) / "d"; subprocess.run([test_flow.BIN + "pg_dump", "-Fc", "-h", test_flow.TMP, "-U", "super", "-f", f, "t"], check=True); self.made = {**getattr(self, "made", {}), f: getattr(self, "passed", 0)}; return f
    def back(self, f, gone=None):
        """The dump beside the one in use, as every restore makes it. Gives a way to ask it, and what was deleted again."""
        gone = gone or sql("select erased_here()")[0][0]; self.n_ = getattr(self, "n_", 0) + 1; name = f"back_{f.parent.name.lower()}_{self.n_}"; sql(f'create database "{name}"'); at = ["-h", test_flow.TMP, "-U", "super"]; subprocess.run([test_flow.BIN + "pg_restore", *at, "--exit-on-error", "-d", name, f], check=True)
        c = psycopg.connect(f"host={test_flow.TMP} dbname={name} user=super options='-c search_path=musagetes'", autocommit=True); self.addCleanup(lambda: (c.close(), sql(f'drop database "{name}"'))); ask = lambda q, *a: (lambda r: r.fetchall() if r.description else None)(c.execute(q, a)); self.ask_ = ask
        ask("update act set at = at - make_interval(mins => %s)", getattr(self, "passed", 0) - self.made.get(f, 0))                  # `pass_` moves what has happened, so it moves it here as well
        n = ask("select erase_again(%s)", json.dumps(gone))[0][0]; return ask, {k: v for k, v in n.items() if v}
    def clear(self, ask):
        """The minute after, eleven minutes later."""
        ask("update act set at = at - interval '11 min'"); [ask("select set_config('musagetes.person', %s, false), wipe_deleted(%s, %s)", str(p), t, r) for p, t, r in ask("select * from to_wipe()")]
        return lambda text: [t for (t,) in ask("select tablename from pg_tables where schemaname = 'musagetes' order by 1") if ask(f"select count(*) from musagetes.{t} x where x::text like %s", f"%{text}%")[0][0]]
    def stand(self, ask): return [(q or {}).get("quote") for q, in ask("select stands from item where todo_id = %s order by n", self.tid)]
    def test_numbers_that_were_taken_away(self):
        """Before the dump or after it. What was gone in the dump stays away, whatever the list says, and another that took its name since stays."""
        p = sql("select person_id from todo where id = %s", self.tid)[0][0]; self.addCleanup(lambda: sql("delete from number where person_id = %s", p)); who = store.Who(str(p)); new = lambda n, v="1": sql("insert into number (person_id, name, value, at) values (%s, %s, %s, now()) returning id", p, n, v)[0][0]; i, _ = new("one"), new("stays")
        left = lambda f, *gone: self.back(f, *gone)[0]("select name, value from number where gone_at is null order by name"); both = [("one", "1"), ("stays", "1")]; f = self.dump(); early = sql("select erased_here()")[0][0]; self.assertEqual(left(f), both)
        store.drop_number(who, i); g = self.dump(); self.assertEqual((left(f), left(g), left(g, early)), (both[1:],) * 3); store.undo_number(who, i); self.assertEqual((left(f), left(g)), (both, both[1:]))
        store.drop_number(who, i); new("one", "2"); h = self.dump(); both[0] = ("one", "2"); self.assertEqual((left(h), left(h, early)), (both,) * 2)
        sql("update number set gone_at = gone_at - interval '61 seconds' where id = %s", i); store.clear_numbers(); self.assertEqual(sql("select count(*) from number where id = %s", i), [(0,)]); self.assertEqual((left(f), left(g), left(h)), (both[1:], both[1:], both))
    def test_what_was_said_to_any_agent_is_not_done_twice(self):
        """Heard, answered or taken back since the dump, and gone with its report: out of the dump it would be as if nobody had heard it. What nobody has heard waits on."""
        p = sql("select person_id from todo where id = %s", self.tid)[0][0]; who = store.Who(str(p)); self.addCleanup(lambda: sql("delete from sentence where person_id = %s", p)); say = lambda t: store.say_to_any(who, t, t); ids = {t: say(t) for t in ("waits", "heard", "answered", "deleted", "back")}; f = self.dump(); early = sql("select erased_here()")[0][0]
        left = lambda f, *gone: {t for t, in self.back(f, *gone)[0]("select text from sentence")}; self.assertEqual(left(f, early), {*ids}); sql("update sentence set read_at = clock_timestamp() where id = %s", ids["heard"]); store.unsay(who, ids["back"])
        one, two = self.report(), self.report(); self.addCleanup(lambda: sql("delete from todo where id = %s", one)); sql("update sentence set todo_id = %s where id = %s", one, ids["answered"]); sql("update sentence set todo_id = %s where id = %s", two, ids["deleted"]); g = self.dump()
        sql("delete from todo where id = %s", two); self.assertEqual(left(f), {"waits"}); self.assertEqual(left(g), {"waits", "answered"}); self.assertEqual(self.back(g)[1].get("said to any agent"), 1)          # the one that an agent has goes as well, for nobody knows how far it is, and whoever restores is told
    def test_the_board_and_a_computer_that_was_switched_off(self):
        """What a session was told of, or was given, is not called out a second time by a backup from before that; the lines go with their sentence; and a computer that was switched off stays off."""
        p = sql("select person_id from todo where id = %s", self.tid)[0][0]; who = store.Who(str(p)); self.addCleanup(lambda: sql("delete from sentence where person_id = %s", p)); told, given, nobody = (store.say_to_any(who, t, t) for t in ("told", "given", "nobody")); d = sql("insert into credential (person_id, kind, name, hash) values (%s, 'computer', 'x', sha256('board')) returning id", p)[0][0]; self.addCleanup(lambda: sql("delete from credential where id = %s", d))
        def left(f): ask, n = self.back(f); return ask("select (select string_agg(text, ',' order by text) from sentence where person_id = %s), (select count(*) from called), (select count(*) from post), (select board from credential where id = %s)", p, d)[0], n.get("said to any agent", 0)
        before = self.dump(); self.assertEqual(left(before), (("given,nobody,told", 0, 0, True), 0))
        sql("insert into called (person_id, sentence_id, session, round) values (%s, %s, 's', 1)", p, told); sql("insert into post (person_id, sentence_id, computer, text) values (%s, %s, 'x', 'a line')", p, told); sql("update sentence set given_at = clock_timestamp() where id = %s", given); store.share_board(who, d, False); self.assertEqual(left(before), (("nobody", 0, 0, False), 2))
        after = self.dump(); store.unsay(who, told); self.assertEqual(left(after)[0], ("nobody", 0, 0, False))
    def test_rows_that_were_deleted_after_the_dump(self):
        """Also while they wait to be cleared away. What was not deleted stays, and what is written down has none of their words."""
        for cleared in (True, False):
            with self.subTest(cleared=cleared):
                self.tid = self.report(); s = self.talk(); a, b, c = self.wait(); self.put(s); self.edit("note-1", summary="老王的薪水"); f = self.dump(); self.edit(b["id"], gone=True); self.edit("note-1", gone=True); self.send(); self.wipe() if cleared else None
                gone = sql("select erased_here()")[0][0]; self.assertNotRegex(json.dumps(gone, ensure_ascii=False), "老王|薪水"); ask, n = self.back(f); self.assertEqual(n, {"rows": 2}); self.assertEqual(self.stand(ask), ["费用太高了。", None, "周五之前交。", None]); self.assertEqual(ask("select stage from todo where id = %s", self.tid), [("ready",)])
                texts = lambda: [str(x) for q in ("select said::text || stands::text || edit::text from item", "select body::text from act", "select body::text from message") for x, in ask(q + " where todo_id = %s", self.tid)]
                self.assertNotRegex("".join(texts()), "老王|薪水")          # at once, while they are still looking it through: nothing is there to be tapped back
                with self.assertRaises(psycopg.Error) as no: ask("select set_config('musagetes.person', %s, false)", str(web.PERSON)); ask("select set_rows(%s, %s)", self.tid, json.dumps({b["id"]: {"kind": "note", "quote": "回来"}}))
                self.assertEqual(no.exception.sqlstate, "MU409")
                ask("update todo set stage = 'open' where id = %s", self.tid); left = self.clear(ask); self.assertEqual((left("老王"), left("薪水")), ([], [])); self.assertIn("item", left("费用太高了")); self.assertEqual(ask("select hush is not null, sound_gone from recording where id = %s", s), [(True, False)])
    TWO = "千万别告诉老王。周五之前交。"
    def two(self):
        """Three sentences, the last two in one row, and nothing sent yet."""
        self.tid = self.report(); self.said = [{"start": .2, "end": 1.8, "text": "费用太高了。"}, {"start": 2, "end": 3.9, "text": "千万别告诉老王。"}, {"start": 4, "end": 5.5, "text": "周五之前交。"}]; self.looks = {"blocks": BLOCKS, "duration": 9000, "events": [{"t": 100, "type": "tap", "id": "a"}]}
        s = self.talk(); a, b = self.wait(); self.assertEqual(b["quote"], self.TWO); self.put(s); return s, a["id"], b["id"]
    def loud_(self, s): return [loud(self.sound(s), x, y)[0] for x, y in ((.4, 1.7), (2.2, 3.7), (4.2, 5.3))]
    def words_(self, ask, i): return ask("select coalesce(stands->>'summary', stands->>'quote') from item where id = %s", i)[0][0]
    def test_one_sentence_of_a_row(self):
        """It was taken out after the dump, and the rest was sent. The copy has it neither in words nor in sound, and the other sentences stay in both. Whether nobody has looked at it yet, it was looked at, or it was cleared away."""
        for when in ("at once", "looked at", "cleared"):
            with self.subTest(when):
                sql("delete from struck"); sql("delete from todo"); s, a, b = self.two(); was = self.loud_(s); f = self.dump(); self.edit(b, summary="周五之前交。"); self.send(); when == "looked at" and store.look_over(); when == "cleared" and (self.wipe(), self.silent(s))
                gone = sql("select erased_here()")[0][0]; self.assertNotRegex(json.dumps(gone, ensure_ascii=False), "老王|周五"); ask, n = self.back(f); has = lambda t: [x for x in ("item", "act", "message") if ask(f"select 1 from {x} x where x.todo_id = %s and x::text like %s", self.tid, f"%{t}%")]
                self.assertEqual(has("老王"), []); self.assertIn("item", has("费用太高了"))
                if when == "at once": self.assertEqual((n, self.words_(ask, b)), ({"rows": 1}, None))                                     # not a minute old, so nobody can say which sentence it was: the row goes
                else: self.assertEqual((n, self.words_(ask, b)), ({"sentences": 1}, "周五之前交。"))
                with self.using(ask):
                    self.assertNotIn("老王", str(self.draft())); self.send(); store.wipe(); self.wipe(); self.silent(s); self.assertEqual(everywhere("老王"), []); now = self.loud_(s); self.assertEqual(now[1], 0); self.assertAlmostEqual(now[0], was[0], delta=400)
                    if when != "at once": self.assertAlmostEqual(now[2], was[2], delta=400); self.assertIn("周五之前交。", words(self.last()))
    def test_one_sentence_of_a_row_that_was_already_put_otherwise(self):
        """The dump has it in the words the person wrote themselves, or no longer uses it but still has it lying there."""
        for first, then in (("千万别告诉老王。周五交。", "周五之前交。"), ("周五之前交。", None)):
            with self.subTest(first):
                sql("delete from struck"); sql("delete from todo"); s, a, b = self.two(); self.edit(b, summary=first); f = self.dump(); then and self.edit(b, summary=then); self.send(); store.look_over(); ask, n = self.back(f); self.assertEqual(self.words_(ask, b), "周五之前交。")
                with self.using(ask): self.send(); self.wipe(); self.silent(s); self.assertEqual((everywhere("老王"), self.loud_(s)[1]), ([], 0)); self.assertIn("周五之前交。", words(self.last()))
    def test_one_sentence_of_what_was_typed(self):
        self.tid = self.report(); s = self.talk(); self.wait(); self.put(s); self.edit("note-1", summary="老王的薪水太高。周五交。"); self.edit("note-2", summary="别的话。"); f = self.dump(); self.edit("note-1", summary="周五交。"); self.send(); store.look_over(); ask, n = self.back(f); self.assertEqual((self.words_(ask, "note-1"), self.words_(ask, "note-2")), (None, "别的话。")); self.assertEqual(ask("select count(*) from act where body::text like '%%薪水%%'"), [(0,)])
    def test_the_same_dump_once_more(self):
        """After a restore they go back to the same dump again: what the first one left out or took out stays so."""
        for looked in (False, True):
            with self.subTest(looked=looked):
                sql("delete from struck"); sql("delete from todo"); sql("delete from erased"); s, a, b = self.two(); self.edit("note-1", summary="老王的薪水。"); f = self.dump(); self.edit(b, summary="周五之前交。"); self.edit("note-1", gone=True); self.send(); looked and store.look_over(); first, _ = self.back(f); left = [self.words_(first, x) for x in (a, b, "note-1")]; self.assertEqual(left, ["费用太高了。", "周五之前交。" if looked else None, None])
                for _ in range(2): first, _ = self.back(f, first("select erased_here()")[0][0]); self.assertEqual([self.words_(first, x) for x in (a, b, "note-1")], left); self.assertEqual(first("select count(*) from act where body::text like '%%老王%%'"), [(0,)])
    def test_only_put_otherwise(self):
        """No sentence was taken out, so the copy keeps the row as it was."""
        s, a, b = self.two(); f = self.dump(); self.edit(b, summary="千万别告诉小王。周五以前交。"); self.send(); self.wipe(); ask, n = self.back(f); self.assertEqual((n, self.words_(ask, b)), ({}, self.TWO)); self.assertEqual(ask("select wipe, uncut from recording where id = %s", s), [(False, False)])
    def test_something_else_in_its_place(self):
        """All of the row, or one of its sentences, was made something else: nobody can say what is left of it. The row goes, and none of its sound goes along."""
        for new in ("另说。", "另说。周五之前交。"):
            with self.subTest(new):
                sql("delete from struck"); sql("delete from todo"); s, a, b = self.two(); f = self.dump(); self.edit(b, summary=new); self.send(); self.wipe(); self.assertEqual((self.rec(s, "uncut"), everywhere("老王")), (True, [])); ask, n = self.back(f); self.assertEqual((n, self.words_(ask, b), self.words_(ask, a)), ({"rows": 1}, None, "费用太高了。"))
    def test_put_back_after_it_was_taken_out(self):
        """Before it was sent, and also afterwards, when it was written down already that the sentence is gone."""
        for sent in (False, True):
            with self.subTest(sent=sent):
                sql("delete from struck"); sql("delete from todo"); s, a, b = self.two(); f = self.dump(); self.edit(b, summary="周五之前交。")
                if sent: self.send(); store.look_over(); self.assertEqual(sql("select count(*) from struck"), [(1,)]); self.post("correct/" + self.tid, {b: self.TWO}); self.leave()
                else: self.edit(b, summary=self.TWO); self.send()
                self.wipe(); ask, n = self.back(f); self.assertEqual((n, self.words_(ask, b)), ({}, self.TWO))
    def test_the_program_from_before_cleared_it(self):
        """It did not write down which sentence it was: the row goes, and never comes back."""
        s, a, b = self.two(); f = self.dump(); self.edit(b, summary="周五之前交。"); self.send()
        with mock.patch.object(store, "look_over", lambda: None): self.wipe()
        ask, n = self.back(f); self.assertEqual((n, self.words_(ask, b)), ({"rows": 1}, None)); self.assertEqual(self.words_(ask, a), "费用太高了。")
    def test_a_recording_that_was_thrown_away_after_the_dump(self):
        s = self.talk(); self.wait(); self.put(s); f = self.dump(); self.post("drop/" + self.tid); self.wipe(); ask, n = self.back(f); self.assertEqual(n, {"rows": 3, "recordings": 1}); self.assertEqual(ask("select stage from todo where id = %s", self.tid), [("open",)]); left = lambda t: [q for q in ("item", "act", "message", "recording") if ask(f"select 1 from {q} x where x::text like %s", f"%{t}%")]; self.assertEqual(left("老王"), []); self.assertEqual(ask("select sound_gone from recording where id = %s", s), [(True,)])
    def test_nobody_had_listened_to_it_when_the_dump_was_made(self):
        """Thrown away altogether: it is gone. Some of it deleted: it waits for the person, and the phone rings once for all of them. Nothing deleted, or only said in other words: it is listened to as always."""
        for how in ("dropped", "discarded", "some", "something else", "none", "in other words"):
            with self.subTest(how):
                self.tid = self.report(); other = self.report(); ss = []
                for t in (self.tid, other): self.tid, mine = t, self.tid; ss.append(self.talk(finish=False)); self.tid = mine
                f = self.dump(); first = self.tid
                for t, s in zip((first, other), ss):
                    self.tid = t
                    if how == "discarded": self.post("discard/" + s); continue
                    self.post("finish/" + s, {"pieces": len(tones(8))}); rows = self.wait(); self.put(s); self.edit(rows[1]["id"], gone=True) if how == "some" else self.post("drop/" + t) if how == "dropped" else self.edit(rows[1]["id"], summary="千万别告诉小王。") if how == "in other words" else self.edit(rows[1]["id"], summary="另说") if how == "something else" else None; self.send() if how != "dropped" else None
                self.wipe() if how != "discarded" else None; self.tid = first; ask, n = self.back(f); state = ask("select status, sound_gone, work_at is null from recording where id = any(%s)", ss); stages = [x for x, in ask("select stage from todo where id in (%s, %s)", first, other)]
                if how in ("dropped", "discarded"): self.assertEqual((n, state, stages), ({"recordings": 2}, [("discarded", True, True)] * 2, ["open"] * 2))
                if how in ("some", "something else"):
                    self.assertEqual((n, state, stages), ({"recordings to try again": 2}, [("failed", False, True)] * 2, ["failed"] * 2)); self.assertEqual(ask("select count(notify_at) from todo"), [(1,)])
                    ask("select set_config('musagetes.person', %s, false), retry_said(%s)", str(web.PERSON), first); self.assertEqual(ask("select status, work_at is not null, (select complete from sound_of(r.id)) from recording r where id = %s", ss[0]), [("stopped", True, True)])
                if how == "in other words": self.assertTrue(self.rec(ss[0], "shut"))
                if how in ("none", "in other words"): self.assertEqual((n, {x[0] for x in state}), ({}, {"recording"}))
                self.assertEqual(ask("select count(*) from message where by = 'service'"), [(0,)])
    def test_words_in_the_place_of_an_approval(self):
        """Taken away: they go. Only corrected, and not sent yet when the dump was made: they are taken back, as all that waited. Written after they were deleted, and sent: they stay."""
        for how in ("taken away", "corrected", "later"):
            with self.subTest(how):
                d = self.tid = self.report(approve="上线"); fix = lambda v: self.post("correct/" + d, {"tap": v}); approve = lambda: self.post("verdict/" + d, {"verdict": "approve", "log": test_flow.LOOKS}); approve(); fix("先别上，老王不同意")
                if how == "later": fix(None); approve(); self.wipe(); fix("新写的理由"); self.due(); test_flow.clock.second(); f = self.dump()
                else: f = self.dump(); fix(None) if how == "taken away" else fix("改成周五"); approve() if how == "taken away" else None; self.due(); test_flow.clock.second(); self.wipe()
                ask, n = self.back(f); got = ask("select stands->>'summary' from item where todo_id = %s", d); self.assertEqual((n, got), {"taken away": ({"rows": 1}, [(None,)]), "corrected": ({"taken back before leaving": 1}, [(None,)]), "later": ({}, [("新写的理由",)])}[how])
                if how == "taken away": self.assertEqual(self.clear(ask)("老王不同意"), [])
    def test_words_over_an_approval_in_a_copy_from_before_step_009(self):
        """That step keeps every wording it finds in the log. What was deleted since goes all the same, and the approval that a letter had stands again."""
        d = self.tid = self.report(approve="上线"); self.post("verdict/" + d, {"verdict": "approve", "log": test_flow.LOOKS}); self.due(); test_flow.clock.second(); self.last(); self.pass_(); self.post("correct/" + d, {"tap": "先别上，老王不同意"})
        sql("update act set kept = true where todo_id = %s", d); f = self.dump(); sql("update act set kept = false where todo_id = %s", d); self.post("correct/" + d, {"tap": None}); self.due(); test_flow.clock.second(); self.wipe(); self.assertEqual(everywhere("老王不同意"), [])
        ask, n = self.back(f); self.assertEqual(n, {"rows": 1, "letters not told again": 1}); self.assertEqual(ask("select stands->>'kind' from item where todo_id = %s", d), [("approve",)]); self.assertEqual(self.clear(ask)("老王不同意"), [])
    def using(self, ask):
        """The program goes on with the copy."""
        name = ask("select current_database()")[0][0]; dsn = f"host={test_flow.TMP} dbname={name}"; idle = Pool(); host = psycopg.connect(dsn + " user=host options='-c search_path=musagetes'", autocommit=True)
        with contextlib.ExitStack() as all_:                                                       # whatever goes wrong from here on, the tests after this one have their own database again
            for p in (mock.patch.object(test_flow, "HOST", host), mock.patch.object(store, "IDLE", idle), mock.patch.object(store, "dsn", lambda: dsn + " user=musagetes_app")): all_.enter_context(p)
            all_.callback(lambda: [c.close() for c in (host, *idle)]); all_.callback(lambda: self.until(lambda: sql("select count(*) from recording where run is not null or work_at is not null") == [(0,)]));          # whoever still listens there would go on in the other database
            self.assertEqual(sql("select current_database()"), [(name,)]); return all_.pop_all()
    def approve(self): self.post("verdict/" + self.tid, {"verdict": "approve", "log": test_flow.LOOKS})
    def fix(self, v, **more): self.post("correct/" + self.tid, {"tap": v, **more})
    def leave(self): self.due(); test_flow.clock.second()
    def receive(self):
        """What a session that asks now is given, when everything that could leave has left."""
        self.later(61); test_flow.clock.second(); return self.agent("read")["letters"]
    def kinds(self, letters): return [(i["kind"], i.get("summary") or i.get("quote")) for m in letters for i in m["items"]]
    def tap(self, ask): return ask("select stands->>'kind', stands->>'summary' from item where todo_id = %s and id = 'tap'", self.tid)[0]
    def test_an_account_and_those_who_were_signed_out(self):
        """The account goes with all that is theirs, and only a digest says so. A computer that was let in again is not shut out."""
        (p,), = sql("insert into person (issuer, subject, name) values ('x', 'anna', 'Anna') returning id"); sql("insert into file (key, person_id, drop_at) values ('report/anna', %s, null)", p)
        ids = [i for i, in sql("insert into credential (person_id, kind, name, hash) select %s, k, n, sha256(n::bytea) from (values ('browser', 'lost'), ('computer', 'old'), ('computer', 'again'), ('browser', 'mine')) v (k, n) returning id", web.PERSON)]; f = self.dump()
        sql("update credential set revoked_at = clock_timestamp() where id = any(%s)", ids[:3]); sql("update credential set revoked_at = null where id = %s", ids[2]); sql("delete from person where id = %s", p); self.assertNotIn(str(p), json.dumps(sql("select erased_here()")[0][0])); self.addCleanup(lambda: sql("delete from credential where id = any(%s)", ids))
        ask, n = self.back(f); self.assertEqual(n, {"accounts": 1, "connections": 2}); self.assertEqual(ask("select name from credential where id = any(%s) and revoked_at is null order by 1", ids), [("again",), ("mine",)]); self.assertEqual(ask("select revoked_at from credential where id = %s", ids[0]), sql("select revoked_at from credential where id = %s", ids[0]))
        self.assertEqual(ask("select name from person where id = %s", p), []); self.assertEqual(ask("select count(*) from sign_in('lost')"), [(0,)])
    def test_a_connection_that_was_taken_over_stays_ended(self):
        """The dump is from before the service ended it, and its keys were good then."""
        p = web.PERSON; (i,), = sql("insert into credential (person_id, kind, name, hash) values (%s, 'computer', 'was', sha256('was')) returning id", p); sql("select give_keys(%s, %s, 'c', 'acc', 'ref')", p, i); sql("insert into session (person_id, id, computer_id, host) values (%s, 'mcp-0a1b2c3d', %s, 'mcp:x')", p, i); f = self.dump()
        sql("update ticket set used_at = now() - interval '6 min' where hash = sha256('ref')"); self.assertEqual(sql("select renew_keys('ref', 'c', 'a2', 'r2')"), [(None,)]); sql("insert into ticket (hash, person_id, kind, asked, expires_at) values (sha256('code'), %s, 'code', %s, now() + interval '1 min')", p, json.dumps({"client": "c", "redirect": "r", "challenge": "h", "name": "now", "renews": i, "then": sql("select generation(c) from credential c where id = %s", i)[0][0]}))
        (new,), = sql("select trade_code('code', 'c', 'r', 'h', 'a3', 'r3')"); self.addCleanup(lambda: sql("delete from credential where id = any(%s)", [i, new])); self.assertNotEqual(new, i); self.assertEqual(sql("select computer_id from session where id = 'mcp-0a1b2c3d'"), [(new,)]); self.assertEqual(sql("select credential_id from sign_in('a3')"), [(new,)])
        ask, n = self.back(f); self.assertEqual(n, {"connections": 1}); self.assertEqual([ask(f"select count(*) from sign_in('{k}')") for k in ("was", "acc", "a3")], [[(0,)]] * 3); self.assertEqual(ask("select renew_keys('ref', 'c', 'a4', 'r4')"), [(None,)])
    def test_a_connection_after_a_restore(self):
        """The copy says that it may be taken up again. Only if that is still so where it was in use. And old keys that new ones had taken the place of are not good again."""
        p = web.PERSON; made = lambda n: (lambda i: (sql("select give_keys(%s, %s, 'c', %s, %s)", p, i, n + "-a", n + "-r"), i)[1])(sql("insert into credential (person_id, kind, name, hash) values (%s, 'computer', %s, sha256(%s::bytea)) returning id", p, n, n.encode())[0][0]); code = lambda n, i: sql("insert into ticket (hash, person_id, kind, asked, expires_at) values (sha256(%s::bytea), %s, 'code', %s::jsonb || jsonb_build_object('then', (select generation(c) from credential c where id = %s)), now() + interval '1 min')", n.encode(), p, json.dumps({"client": "c", "redirect": "r", "challenge": "h", "name": "x", "renews": i}), i)
        trade = lambda n: sql("select trade_code(%s, 'c', 'r', 'h', %s, %s)", n.encode(), n.encode() + b"-a", n.encode() + b"-r")[0][0]; ended, taken, still, later, live = ids = [made(n) for n in ("ended", "taken", "still", "later", "live")]; self.addCleanup(lambda: sql("delete from credential where id = any(%s) or name = 'x'", ids))
        for i in (ended, taken, still): sql("select lapse(%s, %s)", p, i)
        f = self.dump(); sql("select end_connection(%s, %s)", p, ended); code("t", taken); self.assertTrue(trade("t")); sql("select lapse(%s, %s)", p, later); code("l", live); self.assertEqual(trade("l"), live); ask, n = self.back(f)
        self.assertEqual(n, {"connections": 1, "connections with older keys": 1}); self.assertEqual(dict(ask("select id, lapsed from credential where id = any(%s)", ids)), {ended: False, taken: False, still: True, later: True, live: False}); self.assertEqual([i for i, in ask("select id from credential where id = any(%s) and revoked_at is null", ids)], [live])
        for k in ("live", "live-a", "l-a", "later-a", "taken-a"): self.assertEqual(ask("select count(*) from sign_in(%s)", k.encode()), [(0,)], k)
        self.assertEqual(ask("select renew_keys('live-r', 'c', 'q1', 'q2')"), [(None,)]); again, n = self.back(f, ask("select erased_here()")[0][0]); self.assertEqual(again("select count(*) from sign_in('live-a')"), [(0,)]); lost, _ = self.back(f, {"erased": []}); self.assertEqual(lost("select count(*) from credential where lapsed"), [(0,)])          # and nobody knows when what was in use cannot be read
    def test_one_restore_after_another_and_all_or_nothing(self):
        """The record goes along, so the second restore knows as well what was deleted before the first one. It is kept for sixty days."""
        s = self.talk(); a, b, c = self.wait(); self.put(s); f = self.dump(); self.edit(b["id"], gone=True); self.send(); self.wipe(); ask, n = self.back(f); gone = ask("select erased_here()")[0][0]; self.assertIn(["item", f"{self.tid}/{b['id']}"], [x[:2] for x in gone["erased"]]); f2 = Path(tempfile.mkdtemp(dir=test_flow.TMP)) / "d"; f2.write_bytes(f.read_bytes())
        ask, n = self.back(f2, gone); self.assertEqual((n, self.stand(ask)), ({"rows": 1}, ["费用太高了。", None, "周五之前交。"]))
        f3 = Path(tempfile.mkdtemp(dir=test_flow.TMP)) / "d"; f3.write_bytes(f.read_bytes()); bad = {**gone, "dropped": [["k", "no time"]]}
        with self.assertRaises(psycopg.Error): self.back(f3, bad)
        self.assertEqual(self.stand(self.ask_), ["费用太高了。", "千万别告诉老王。", "周五之前交。"]); self.assertEqual(self.ask_("select count(*) from erased where key = %s", f"{self.tid}/{b['id']}"), [(0,)])
        sql("update erased set at = now() - interval '61 days' where what = 'item'"); store.purge(); self.assertEqual(sql("select count(*) from erased where what = 'item'"), [(0,)])
    def test_the_later_time_of_a_file_counts(self):
        sql("insert into dropped values ('report/k', now() - interval '20 days')"); f = self.dump(); sql("update dropped set at = now() - interval '1 day' where key = 'report/k'"); self.addCleanup(lambda: sql("delete from dropped where key = 'report/k'")); ask, _ = self.back(f); self.assertEqual(ask("select at > now() - interval '2 days' from dropped where key = 'report/k'"), [(True,)])
    def test_the_program_cannot_write_the_record(self):
        for q in ("select erase_again('{}')", "select erased_here()", "delete from erased", "insert into erased values ('person', 'x')"):
            with self.assertRaises(psycopg.errors.InsufficientPrivilege), store.tx(store.Who(web.PERSON)) as c: c.execute(q)

class Queue(Restored):
    """Nothing leaves by itself after a restore. What was waiting to leave waits for the person, and what a session has read it does not get again."""
    def quiet(self, f, n, gone=None):
        ask, got = self.back(f, gone); self.assertEqual(got, n)
        with self.using(ask): self.assertEqual(self.receive(), [])
        return ask
    def test_double(self):
        """A restore of A and then one of B: what was written after the deletion stays, however often the deletion is repeated and cleared up."""
        self.tid = self.report(approve="上线"); self.approve(); self.fix("要删甲"); a = self.dump(); self.fix(None); self.approve(); self.leave(); self.last(); self.wipe(); self.fix("留下乙"); self.leave(); b = self.dump(); then = dict((k, at) for w, k, at in sql("select erased_here()")[0][0]["erased"] if w == "item")
        ask, _ = self.back(b); self.assertEqual(self.tap(ask), ("note", "留下乙")); first, _ = self.back(a); self.assertEqual(self.tap(first), (None, None))
        for cleared in (False, True):
            with self.subTest(cleared=cleared):
                if cleared: self.assertEqual(self.clear(first)("要删甲"), [])
                gone = first("select erased_here()")[0][0]; self.assertEqual({k: at for w, k, at in gone["erased"] if w == "item"}, then); second, _ = self.back(b, gone); self.assertEqual(self.tap(second), ("note", "留下乙")); self.assertIn("item", self.clear(second)("留下乙")); self.assertEqual(self.tap(second), ("note", "留下乙"))
    def test_double_with_sound(self):
        """The same for spoken rows: the time of the deletion is written down once, also for the recording, and what was said later stays."""
        s = self.talk(); x, y, z = self.wait(); self.put(s); a = self.dump(); self.edit(y["id"], gone=True); self.send(); gone = sql("select erased_here()")[0][0]; self.wipe(); self.assertEqual({(w, k) for w, k, _ in gone["erased"] if w not in ("aside", "read")}, {("item", f"{self.tid}/{y['id']}"), ("part", s)})
        self.assertEqual(sql("select count(distinct at) from erased where key in (%s, %s)", s, f"{self.tid}/{y['id']}"), [(1,)]); self.said = [{"start": 1, "end": 3, "text": "后来说的乙。"}]; t = self.talk(); self.wait(); self.put(t); self.send(); b = self.dump(); then = sql("select what, key, at from erased where what in ('item', 'part') order by 1, 2")
        first, _ = self.back(a); first("update todo set stage = 'open' where id = %s", self.tid); self.clear(first); second, _ = self.back(b, first("select erased_here()")[0][0]); self.assertEqual(second("select what, key, at from erased where what in ('item', 'part') order by 1, 2"), then); self.assertIn("后来说的乙。", self.stand(second)); self.assertNotIn("千万别告诉老王。", self.stand(second)); self.assertEqual(second("select status, shut, sound_gone from recording where id = %s", t), [("sent", False, False)])
    def test_merge(self):
        """An approval was sent, and then taken back in favour of words, and these too: nothing of it is sent along with the other row."""
        self.tid = self.report(approve="上线"); self.approve(); self.leave(); self.agent("got", ids=[self.last()["id"]]); self.fix("暂停上线", **{"note-1": "核实数字"}); f = self.dump(); self.fix(None); self.leave(); self.agent("got", ids=[self.last()["id"]]); self.wipe(); ask = self.quiet(f, {"rows": 1, "taken back before leaving": 1}); self.assertEqual((self.tap(ask), ask("select stage from todo where id = %s", self.tid)), ((None, None), [("open",)]))
        with self.using(ask): self.approve(); self.assertEqual(self.kinds(self.receive()), [("approve", "批准：上线")])          # only when they say it once more
    def test_taken_back_after_it_was_read(self):
        """The approval had left when the dump was made. What the person writes after the restore goes without it, when the session knows that it is off. When it does not know yet, the approval stands there, and can be taken back."""
        for how, then in (("only fetched", [("approve", "批准：上线")]), ("told", []), ("words", []), ("not told", [("approve", "批准：上线")]), ("again", [("approve", "批准：上线")])):
            with self.subTest(how):
                sql("delete from todo"); self.tid = self.report(approve="上线"); self.approve(); self.post("correct/" + self.tid, {"note-1": "第一句"}); self.leave(); got = lambda: self.agent("got", ids=[self.last()["id"]]); self.last() if how == "only fetched" else got(); f = self.dump(); self.phone("POST", "/api/correct/" + self.tid, {"tap": "先别上" if how == "words" else None}, **{"X-Request": "off-" + how}); self.leave(); got() if how not in ("not told", "only fetched") else None
                if how == "again": self.post("undo/" + self.tid, {"of": "off-again"}); self.leave(); got()
                ask = self.quiet(f, {"letters not told again": 1} if how == "only fetched" else {}); self.assertEqual(self.tap(ask)[0], None if how in ("told", "words") else "approve")
                with self.using(ask): self.post("correct/" + self.tid, {"note-3": "另一句"}); self.assertCountEqual(self.kinds(self.receive()), then + [("note", "第一句"), ("note", "另一句")])
    def test_taken_back_before_it_was_read(self):
        """The session never got the approval. Whether what took it back has left or not, and whatever it was: the approval is in no letter after the restore."""
        for v in (None, "先别上"):
            for left in (True, False):
                with self.subTest(v=v, left=left):
                    sql("delete from todo"); self.tid = self.report(approve="上线"); self.approve(); self.post("correct/" + self.tid, {"note-1": "第一句"}); self.leave(); f = self.dump(); self.pass_(2); self.fix(v); self.leave() if left else None; ask, n = self.back(f); self.assertEqual(n, {"letters not told again": 1}); self.assertEqual(self.tap(ask), (None, None))
                    with self.using(ask): self.assertEqual(self.receive(), []); self.post("correct/" + self.tid, {"note-3": "另一句"}); self.assertCountEqual(self.kinds(self.receive()), [("note", "第一句"), ("note", "另一句")])
    def test_undo(self): self.tid = self.report(approve="上线"); self.approve(); f = self.dump(); self.post("undo/" + self.tid); self.wipe(); self.assertEqual(self.tap(self.quiet(f, {"taken back before leaving": 1})), (None, None))
    def test_premail(self): self.tid = self.report(approve="上线"); self.approve(); f = self.dump(); self.agent("got", ids=[m["id"] for m in self.receive()]); self.quiet(f, {"taken back before leaving": 1})
    def test_tapnew(self): self.tid = self.report(approve="上线"); self.approve(); self.fix("删掉甲"); f = self.dump(); self.fix(None); self.approve(); self.fix("新写乙"); self.leave(); self.wipe(); self.assertEqual(self.clear(self.quiet(f, {"rows": 1}))("删掉甲"), [])
    def test_answers(self):
        """Answers that had not left: the questions are open again, and nobody is told."""
        t = self.tid = self.ask(); self.post(f"save/{t}/a", {"choice": "今天"}); f = self.dump(); self.leave(); self.agent("got", ids=[self.last()["id"]]); ask = self.quiet(f, {"taken back before leaving": 1}); self.assertEqual(ask("select count(*) from item where todo_id = %s and stands is not null", t), [(0,)]); self.assertEqual(ask("select stage from todo where id = %s", t), [("open",)])
    def test_unsent(self):
        """A correction that was taken back: what was sent stands."""
        self.said = self.said[:1]; s = self.talk(); a, = self.wait(); self.put(s); self.send(); self.agent("got", ids=self.letters()); self.phone("POST", "/api/correct/" + self.tid, {a["id"]: "撤销乙"}, **{"X-Request": "r1"}); f = self.dump(); self.post("undo/" + self.tid, {"of": "r1"}); self.wipe(); ask = self.quiet(f, {"taken back before leaving": 1}); self.assertEqual(self.stand(ask), ["费用太高了。"]); self.assertEqual(self.clear(ask)("撤销乙"), [])
    def letter(self): self.said = self.said[:1]; s = self.talk(); a, = self.wait(); self.put(s); self.post("send/" + self.tid, {"shown": [a["id"]]}); return a          # and no session has asked for it
    def test_aside(self):
        """The only row of it was taken back at once. The letter is still in the table and says so, or its to-do does while the taking back waits to leave."""
        for left, handed in ((True, False), (False, False), (True, True), (False, True)):          # handed: a session has fetched it, and has not said that it arrived
            with self.subTest(left=left, handed=handed):
                sql("delete from todo"); self.said, self.looks = three(); self.tid = self.report(); a = self.letter(); self.last() if handed else None; f = self.dump(); self.post("correct/" + self.tid, {a["id"]: None}); self.leave() if left else None; self.assertEqual(sql("select aside_at is not null or replaced_by is not null, read_at is null from message where todo_id = %s and by = 'person' order by act limit 1", self.tid), [(left, True)]); self.wipe(); self.quiet(f, {"letters not told again": 1})
    def test_read(self):
        """Also when a third copy takes the place of one that never knew the letter."""
        old = self.dump(); self.letter(); f = self.dump(); self.agent("got", ids=[m["id"] for m in self.receive()]); ask = self.quiet(f, {"letters not told again": 1}); self.assertEqual(ask("select read_at is not null, aside_at is null from message where by = 'person'"), [(True, True)]); first, _ = self.back(old); self.quiet(f, {"letters not told again": 1}, first("select erased_here()")[0][0])
    def test_unread(self):
        """Nobody has read it here either, or the one in use does not know it, as on the way back to a newer copy, or cannot be asked: it is given as ever, once."""
        old = self.dump(); self.letter(); f = self.dump(); first, _ = self.back(old)
        for gone in (None, first("select erased_here()")[0][0], {}):
            ask, n = self.back(f, gone if gone != {} else {"none": 0}); self.assertEqual(n, {})
            with self.using(ask): self.assertEqual(self.kinds(m := self.receive()), [("note", "费用太高了。")]); self.agent("got", ids=[m[0]["id"]]); self.assertEqual(self.receive(), [])
    def test_unread_and_another_took_its_place(self):
        """It is given when all it says stands in the other one as well. Else it is not: it would say what the person has changed."""
        for how, n in (("more", {}), ("changed", {"letters not told again": 1})):
            with self.subTest(how):
                sql("delete from todo"); self.said, self.looks = three(); self.tid = self.report(); a = self.letter(); f = self.dump(); self.post("correct/" + self.tid, {"note-1": "还有这句"} if how == "more" else {a["id"]: "改过的话"}); self.leave(); self.assertEqual(len(self.letters()), 2); ask, got = self.back(f); self.assertEqual(got, n); old = self.letters()[0]
                if how == "changed":
                    with self.using(ask): self.assertEqual(self.agent("read", id=old)["letters"], [])          # nor under the number that a notice named before
                with self.using(ask): self.assertEqual(self.kinds([m for m in self.receive() if m["id"] in self.letters()]), [("note", "费用太高了。")] if how == "more" else [])
    def test_waiting_and_nobody_can_say_what_was_deleted(self): self.tid = self.report(approve="上线"); self.approve(); f = self.dump(); self.leave(); self.assertEqual(self.tap(self.quiet(f, {"taken back before leaving": 1}, {"none": 0})), (None, None))
    def test_inprogress(self):
        """Struck out on the page where they look it through, and neither sent nor thrown away: it is not deleted yet, and stands there again."""
        s = self.talk(); a, b, c = self.wait(); self.put(s); f = self.dump(); self.edit(b["id"], gone=True); ask = self.quiet(f, {}); self.assertIn("千万别告诉老王。", self.stand(ask)); self.assertEqual(ask("select stage from todo where id = %s", self.tid), [("ready",)])
    def test_live(self):
        """What a session was told while they talked goes, whatever became of the rows."""
        s = self.talk(); self.wait(); self.put(s); sql("insert into message (person_id, by, to_session, todo_id, title, body, expires_at) select person_id, 'service', session, id, title, jsonb_build_object('live', '[]'::jsonb, 'recording', %s::text), now() + interval '1 hour' from todo where id = %s", s, self.tid); f = self.dump(); ask, n = self.back(f, {"none": 0}); self.assertEqual((n, ask("select count(*) from message where body ? 'live'")), ({}, [(0,)]))

class Again(Restored, Late):
    """A recording of which something was deleted is listened to again only when the person says so. What nobody had listened to is not taken for deleted."""
    def state(self, ask): return ask("select status, error, sound_by is null, work_at is null, sound_gone from recording where id = %s", self.s)[0]
    STILL = ("failed", "restored", True, True, False)
    def nothing_wakes_it(self, f):
        ask, n = self.back(f); self.assertEqual((n["recordings to try again"], self.state(ask)), (1, self.STILL))
        with self.using(ask):
            for step in (lambda: sql("update recording set sound_by = now() where id = %s", self.s), lambda: [self.post(f"chunk/{self.s}/audio/{i}", x) for i, x in enumerate(self.ps)], lambda: self.post("finish/" + self.s, {"pieces": len(self.ps)}), lambda: sql("update recording set sound_by = now() where id = %s", self.s)): step(); test_flow.clock.second(); time.sleep(.2); now = self.state(sql); self.assertEqual((now[:2], now[3:]), (self.STILL[:2], self.STILL[3:]))
            self.assertEqual(sql("select count(*) from message where body ? 'live'"), [(0,)]); self.assertTrue(sql("select have @> int4range(0, %s) from sound_of(%s)", len(self.ps), self.s)[0][0])          # it was taken: nothing is lost
            self.post("retry/" + self.tid); self.until(lambda: self.rec(self.s, "status") != "stopped"); self.assertEqual((self.rec(self.s, "status"), self.draft()["stage"]), ("heard", "ready"))
        return ask
    def test_resume(self):
        self.tid = self.report(); s = self.s = self.talk(which=(0, 1), finish=False); f = self.dump(); [self.post(f"chunk/{s}/audio/{i}", self.ps[i]) for i in range(2, len(self.ps))]; self.post("finish/" + s, {"pieces": len(self.ps)}); rows = self.wait(); self.put(s); self.edit(rows[1]["id"], gone=True); self.send(); self.wipe(); self.silent(s); self.nothing_wakes_it(f)
    def test_sent(self):
        self.first(); self.rows(); self.put(self.s); self.send(); self.third(); f = self.dump(); self.finish(); add = [i for i in self.wait() if "4。" in i.get("quote", "")]; self.assertTrue(add); self.put(self.s); [self.edit(i["id"], gone=True) for i in add]; self.edit("note-1", summary="留下这句"); self.send(); self.wipe(); self.silent(self.s); self.nothing_wakes_it(f)
    def test_failed(self):
        """What could not be read was thrown away. The record outlives the clearing up."""
        self.first(); self.rows(); self.put(self.s); self.send(); self.third(); f = self.dump(); self.wrong = 3; self.finish(); self.wait("failed"); self.post("drop/" + self.tid, {"failed": True}); what = lambda: [w for w, k, _ in sql("select erased_here()")[0][0]["erased"] if k == self.s]; self.assertEqual(what(), ["part"]); self.wipe(); self.silent(self.s); self.assertEqual(what(), ["part"]); self.nothing_wakes_it(f)
    def test_unheard(self):
        """Every row that stood there was deleted, and a piece nobody had listened to was there. The sound stays."""
        self.first(); rows = self.wait(); self.put(self.s); self.third(); f = self.dump(); [self.edit(i["id"], gone=True) for i in rows]; self.edit("note-1", summary="留下这句"); self.send(); self.assertEqual([w for w, k, _ in sql("select erased_here()")[0][0]["erased"] if k == self.s], ["part"]); ask, n = self.back(f); self.assertEqual((n["recordings to try again"], self.state(ask)), (1, self.STILL)); self.assertEqual(ask("select count(*) from piece where recording_id = %s", self.s)[0][0] + ask("select filed from recording where id = %s", self.s)[0][0] > 0, True)
    def test_nothing_was_deleted(self):
        """It goes on by itself, as ever."""
        self.s = s = self.talk(which=(0, 1), finish=False); f = self.dump(); ask, n = self.back(f); self.assertEqual(n, {})
        with self.using(ask): [self.post(f"chunk/{s}/audio/{i}", self.ps[i]) for i in range(2, len(self.ps))]; self.post("finish/" + s, {"pieces": len(self.ps)}); self.wait(); self.assertEqual(self.rec(s, "status"), "heard")

class Upgraded(Stepped):
    """What was deleted before the step that writes it down is found in the tables. The dump is from before that step as well."""
    BEFORE = "010"
    def test_upgrade(self):
        t = self.talk(); self.wait(); self.put(t); other, self.tid = self.tid, self.report(); s = self.talk(); b = self.wait()[1]; self.put(s); c = sql("insert into credential (person_id, kind, name, hash) values (%s, 'browser', 'lost', sha256('lost')) returning id", web.PERSON)[0][0]; name = sql("select current_database()")[0][0]; f = Path(tempfile.mkdtemp(dir=test_flow.TMP)) / "d"; at = ["-h", test_flow.TMP, "-U", "super"]
        subprocess.run([test_flow.BIN + "pg_dump", "-Fc", *at, "-f", f, name], check=True); self.post("drop/" + other); self.edit(b["id"], gone=True); self.send(); real = store.do
        with mock.patch.object(store, "do", lambda c, fn, *a, **kw: real(c, fn, *(a[:3] if fn == "wipe_deleted" else a), **kw)), mock.patch.object(store, "look_over", lambda: None): self.wipe()          # as the program of then called it
        self.silent(s); sql("update credential set revoked_at = clock_timestamp() where id = %s", c); self.step(); gone = sql("select erased_here()")[0][0]
        self.assertLessEqual({("item", f"{self.tid}/{b['id']}"), ("part", s), ("recording", t), ("credential", c)}, {(w, k) for w, k, _ in gone["erased"]}); n = "back_" + name; sql(f'create database "{n}"'); subprocess.run([test_flow.BIN + "pg_restore", *at, "--exit-on-error", "-d", n, f], check=True); dsn = f"host={test_flow.TMP} dbname={n} user=host"; postgres.load(dsn)
        with psycopg.connect(dsn + " options='-c search_path=musagetes'", autocommit=True) as db: db.execute("update act set at = at - interval '11 min'"); db.execute("select erase_again(%s)", (json.dumps(gone),)); self.assertEqual(db.execute("select (select stands from item where id = %s), (select revoked_at is not null from credential where id = %s), (select sound_gone from recording where id = %s)", (b["id"], c, t)).fetchone(), (None, True, True))
for c, base in ((Queue, Restored), (Again, Restored), (Again, Late), (Upgraded, Stepped)):
    for x in [x for x in dir(base) if x.startswith("test_") and x not in vars(c)]: setattr(c, x, None)                                            # only their tools
