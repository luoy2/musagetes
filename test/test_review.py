"""The account for the people who review the plugin: who gets in, what they cannot do there, and what closing it ends. Nobody else notices any of it. Run in test/ with ../.venv/bin/python -m unittest test_review"""
import contextlib, hashlib, io, json, os, re, secrets, threading, time, unittest, uuid
from unittest import mock
import psycopg
import test_hosted as H
from test_hosted import A, T, Agent, Person, ask, due, sql, words
import accounts, client, postgres, review, store
LIMITS = {"speech_minutes": 20, "reports": 200, "storage_mb": 100}; PASSWORD = secrets.token_hex(16); sha = lambda p: hashlib.sha256(p.encode()).hexdigest()
setUpModule, tearDownModule = H.setUpModule, H.tearDownModule
class Guest(Person):
    """A browser that came in with the name and the password."""
    def __init__(self, name="reviewer", password=PASSWORD, next_="/"):
        self.name = name; self.r, self.b = self.form("/review", {"name": name, "password": password, "next": next_}, cookie=""); c = re.search(r"musagetes=([\w-]+)", self.r.getheader("Set-Cookie") or ""); self.cookie = c and c[1]; self.who = c and store.sign_in(self.cookie.encode())[0]
def run(what=None, name=None, hash_="", wait=0):
    with mock.patch("sys.stdin", io.StringIO(hash_ + "\n")), contextlib.redirect_stdout(io.StringIO()) as out: review.run(what, name, wait=wait)
    return out.getvalue()
class Reviewers(unittest.TestCase):
    def setUp(self):
        x = mock.patch.dict(os.environ, MUSAGETES_ADMIN="host"); x.start(); self.addCleanup(x.stop)
        f = T.TMP / "config.json"; self.addCleanup(f.write_text, f.read_text()); self.set(limits={"review": LIMITS}); self.fresh(); self.addCleanup(self.fresh); run("on", "reviewer", sha(PASSWORD))
    def set(self, **kw): (T.TMP / "config.json").write_text(json.dumps({"address": A, "sign_in": {"with": "code"}, **kw}))
    def fresh(self):
        accounts.tries.at.clear(); accounts.calls.at.clear(); sql("delete from review")
        for i, in sql("select id from person where issuer = 'review'"): store.forget(store.Who(str(i)))
    def page(self): r, b = ask("GET", "/sign-in"); self.assertEqual(r.status, 200); return b.decode()
    def test_the_right_words_open_the_one_account_and_nothing_else_does(self):
        self.assertIn('action="/review"', self.page()); g = Guest(next_="/t/abc"); self.assertEqual((g.r.status, g.r.getheader("Location")), (303, "/t/abc")); p, = sql("select person_id from review")[0]; self.assertEqual(g.who.person, str(p))
        no = [Guest("reviewer", "wrong"), Guest("somebody", PASSWORD), Guest("reviewer", ""), Guest("", "")]; run("off"); no.append(Guest()); self.assertNotIn('action="/review"', self.page()); self.fresh(); no.append(Guest())
        for x in no: self.assertEqual((x.r.status, x.cookie), (403, None)); self.assertIn("用户名或密码不对。", x.b.decode())
        self.assertIn('value="reviewer"', no[0].b.decode()); self.assertIn("<details open>", no[0].b.decode()); self.assertNotIn("wrong", no[0].b.decode()); self.assertEqual(ask("POST", "/review", "name=reviewer", Content_Type="application/x-www-form-urlencoded", Origin="https://evil.example")[0].status, 403)
    def test_the_program_cannot_look_up_who_or_what_it_is(self):
        with store.tx() as c:
            for q in ("select * from review", "update review set open = true", "select review_put()", "select review_state()", "select shut(null)", "select for_reviewers(null)", "select hold_review(null)"):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege): c.execute("savepoint s"); c.execute(q)
                c.execute("rollback to s")
    def test_ten_tries_and_then_none_for_ten_minutes(self):
        self.assertEqual([Guest(password="x").r.status for _ in range(11)], [403] * 10 + [429]); self.assertEqual(Guest().r.status, 429)
    def test_the_address_a_caller_makes_up_does_not_count(self):
        """Ours is the last one that was added; with two proxies of ours in front it is the one before."""
        go = lambda x: ask("POST", "/review", "name=a&password=b", Content_Type="application/x-www-form-urlencoded", Origin=A, X_Forwarded_For=x)[0].status
        self.assertEqual([go(f"192.0.2.{n}, 198.51.100.1") for n in range(11)], [403] * 10 + [429]); self.assertEqual(go("192.0.2.1, 198.51.100.2"), 403)
        self.set(limits={"review": LIMITS}, proxies=2); accounts.tries.at.clear(); self.assertEqual([go(f"192.0.2.{n}, 198.51.100.1, 203.0.113.{n}") for n in range(11)], [403] * 10 + [429]); self.assertEqual(go("192.0.2.1, 198.51.100.2, 203.0.113.1"), 403)
    def test_they_find_the_examples_and_nothing_of_ours(self):
        sql("insert into announcement (title, page, words, digest) values ('{\"zh\": \"价\", \"en\": \"p\"}', '<p>', 'x', sha256('a'))"); self.addCleanup(sql, "delete from announced; delete from announcement"); other = Person("neu" + uuid.uuid4().hex[:6])
        seen = lambda: json.dumps(Guest().api("home"), ensure_ascii=False); s = seen(); self.assertIn("Plan for the second shop", s); self.assertIn("Spring menu", s); self.assertNotIn('"价"', s); self.assertNotIn('"first"', s); self.assertIn('"价"', json.dumps(other.api("home"), ensure_ascii=False)); run("reset"); self.assertEqual([seen().count(x) for x in ("Plan for the second shop", '"价"', '"first"')], [s.count(x) for x in ("Plan for the second shop", '"价"', '"first"')])
        g = Agent(Guest()); self.assertTrue(words(g.tool("guide")).startswith("# Musagetes: how to use it")); self.assertEqual(json.loads(words(g.tool("list_sent"))), []); i = g.ask()["taskId"]; me = Guest(); me.api(f"save/{i}/a", {"choice": "明天"}); due(); self.assertIn("明天", json.dumps(g.task(i), ensure_ascii=False))
    def test_what_was_answered_there_was_collected(self):
        on = [True]; t = threading.Thread(target=lambda: [(due(), time.sleep(.2)) for _ in iter(lambda: on[0], False)]); t.start()
        try: run("reset", wait=20)
        finally: on.clear(); on.append(False); t.join()
        p, = sql("select person_id from review")[0]; self.assertEqual(sql("select count(*), count(read_at) from message where person_id = %s", p)[0], (2, 2))
    def test_closing_ends_everything_that_was_open(self):
        for how in (lambda: run("off"), lambda: run("on", "reviewer", sha("another")), lambda: run("reset")):
            accounts.tries.at.clear(); run("on", "reviewer", sha(PASSWORD)); g = Guest(); a = Agent(g); link = store.invite(g.who); code = a.agree(); rec = store.start(g.who, None, None, None); store.put_piece(g.who, rec, 0, b"x" * 100); other = Person("neu" + uuid.uuid4().hex[:6]); b = Agent(other); how()
            self.assertEqual(g.get("/api/home")[0].status, 401); a.say("tools/list", status=401); self.assertEqual(a.refresh()[0], 400); a.code = code; self.assertEqual(a.token()[0], 400); self.assertIsNone(store.sign_in((store.enter(link, "x") or "").encode())); self.assertEqual(sql("select count(*) from recording where id = %s", rec)[0][0], 0)
            self.assertRaises(Exception, store.put_piece, g.who, rec, 1, b"y"); b.say("tools/list"); self.assertEqual(b.refresh()[0], 200); self.assertEqual(other.get("/api/home")[0].status, 200)
    def test_opened_again_nothing_from_before_is_alive(self):
        """Closed and opened with the same password: who had a cookie, a connection or a code that nobody had used has to come in anew."""
        for how in (lambda: run("off"), lambda: run("on", "reviewer", sha("another")), lambda: run("reset")):
            accounts.tries.at.clear(); run("on", "reviewer", sha(PASSWORD)); g = Guest(); a = Agent(g); link = store.invite(g.who); code = a.agree(); how(); run("on", "reviewer", sha(PASSWORD))
            self.assertIsNone(store.sign_in(g.cookie.encode())); a.say("tools/list", status=401); self.assertEqual(a.refresh()[0], 400); a.code = code; self.assertEqual(a.token()[0], 400); self.assertIsNone(store.enter(link, "x")); self.assertFalse(store.connected(store.Who(g.who.person, g.who.device, g.who.keyed))); self.assertEqual(store.may_renew(Guest().who), [])
    def test_closing_and_a_key_that_is_made_at_that_moment(self):
        """One after the other, whichever comes first: a code that is traded, keys that are renewed, a link, and what the program puts there itself."""
        def ways():
            g = Guest(); a = Agent(g); code, link = a.agree(), store.invite(g.who); new = lambda: (secrets.token_bytes(8), secrets.token_bytes(8)); v = accounts.b64(hashlib.sha256(a.verifier.encode()).digest())
            yield "code", store.Who(), lambda c, k: store.do(c, "trade_code", code.encode(), a.id, a.q["redirect_uri"], v, *k), new(); yield "refresh", store.Who(), lambda c, k: store.do(c, "renew_keys", a.keys["refresh_token"].encode(), a.id, *k), new(); yield "link", store.Who(), lambda c, k: store.do(c, "redeem", link.encode(), store.sha(k[0]), "x"), new()
            yield "a code of the program", g.who, lambda c, k: c.execute("insert into ticket (hash, person_id, kind, asked, expires_at) values (%s, me(), 'code', '{}', now() + interval '1 h') returning 1", (store.sha(k[0]),)).fetchone(), new(); yield "a link of the program", g.who, lambda c, k: c.execute("insert into credential (person_id, kind, buys, hash, expires_at) values (me(), 'link', 'browser', %s, now() + interval '1 h') returning 1", (store.sha(k[0]),)).fetchone(), new()
        alive = lambda k: sql("select (select count(*) from credential where hash = any (%s) and revoked_at is null) + (select count(*) from ticket where hash = any (%s))", *[[store.sha(x) for x in k]] * 2)[0][0]
        for first in ("key", "closing"):
            for i in range(5):
                accounts.tries.at.clear(); accounts.calls.at.clear(); name, who, make, k = list(ways())[i]                       # each on its own: the closing before it has ended all of the last
                with self.subTest(name, first=first):
                    if first == "key":
                        with store.tx(who) as c: self.assertTrue(make(c, k)); t = threading.Thread(target=run, args=("off",)); t.start(); time.sleep(.4); self.assertTrue(t.is_alive(), "it did not wait")
                        t.join(20); self.assertFalse(t.is_alive())
                    else:
                        got = []
                        def late():
                            try:
                                with store.tx(who) as c: got.append(make(c, k))
                            except PermissionError: got.append(None)
                        with postgres.connect(postgres.owner(store.database())) as o: o.execute("begin; select musagetes.review_put(opened => false)"); t = threading.Thread(target=late); t.start(); time.sleep(.4); self.assertTrue(t.is_alive(), "it did not wait"); o.execute("commit")
                        t.join(20); self.assertEqual(got, [None])
                    run("on", "reviewer", sha(PASSWORD)); self.assertEqual(alive(k), 0)
    def test_a_dump_from_before_a_new_account_can_be_restored(self):
        """The dump names the account that was deleted since. Deleting it again must not end the restore, and nobody comes in afterwards."""
        p, = sql("select person_id from review")[0]; g = Guest(); gone = json.dumps({"erased": [["person", sql("select digest_of(%s)", p)[0][0], "2026-01-01T00:00:00+00:00"]]})
        with contextlib.suppress(psycopg.Rollback), postgres.connect(postgres.owner(store.database())) as c, c.transaction(force_rollback=True):
            c.execute("set local search_path = musagetes, pg_temp"); c.execute("select erase_again(%s)", (gone,)); self.assertEqual(c.execute("select count(*) from person where id = %s", (p,)).fetchone()[0], 0); self.assertFalse(c.execute("select review_open()").fetchone()[0])
        with postgres.connect(postgres.owner(store.database())) as c, c.transaction(force_rollback=True):          # and one that is there still is shut, with all that was signed in
            c.execute("set local search_path = musagetes, pg_temp"); c.execute("select erase_again()"); self.assertFalse(c.execute("select review_open()").fetchone()[0]); self.assertEqual(c.execute("select count(*) from credential where person_id = %s and revoked_at is null", (p,)).fetchone()[0], 0)
        self.assertEqual(g.get("/api/home")[0].status, 200)
    def test_examples_that_are_not_answered_in_time_change_nothing(self):
        g = Guest(); was = sql("select person_id, hash, open from review"); n = sql("select count(*) from person")
        with mock.patch.object(store, "read", lambda *a: []): self.assertRaisesRegex(SystemExit, "not answered in time", run, "reset", wait=.1)
        with mock.patch.object(store, "tap", side_effect=ValueError("it broke")): self.assertRaisesRegex(ValueError, "it broke", run, "reset")
        self.assertEqual((sql("select person_id, hash, open from review"), sql("select count(*) from person")), (was, n)); self.assertEqual(g.get("/api/home")[0].status, 200)
    def test_without_a_limit_it_can_be_closed_and_not_opened(self):
        self.set(limits={}); run("off"); self.assertFalse(sql("select open from review")[0][0])
        for a in (("on", "reviewer", sha(PASSWORD)), ("reset",)): self.assertRaisesRegex(SystemExit, "limits.review", run, *a)
    def test_only_the_account_that_was_made_for_it_counts(self):
        """Also when the row names another: nobody comes in, and nothing there is touched."""
        a = Person("neu" + uuid.uuid4().hex[:6]); p, = sql("select person_id from review")[0]; sql("update review set person_id = %s", a.who.person); self.assertIsNone(Guest().cookie); self.assertNotIn('action="/review"', self.page())
        for x in (("off",), ("on", "reviewer", sha("x")), ("reset",)): self.assertRaisesRegex(SystemExit, "not the account for reviewers", run, *x)
        self.assertEqual(a.get("/api/home")[0].status, 200); sql("update review set person_id = %s", p); accounts.tries.at.clear(); self.assertTrue(Guest().cookie); sql("update person set subject = 'other' where id = %s", p); self.assertIsNone(Guest().cookie); self.assertRaisesRegex(SystemExit, "not the account", run, "off")
    def test_an_account_that_is_shut_lets_nobody_in_whatever_was_forgotten(self):
        g = Guest(); a = Agent(g); code = a.agree(); sql("update review set open = false"); self.assertIsNone(store.sign_in(g.cookie.encode())); a.say("tools/list", status=401); self.assertEqual(a.refresh()[0], 400); a.code = code; self.assertEqual(a.token()[0], 400)
        sql("update review set open = true"); self.assertIsNotNone(store.sign_in(g.cookie.encode()))          # it was this and nothing else
    def test_nobody_deletes_it(self):
        g = Guest(); self.assertNotIn("删除账号", g.get("/connections")[1].decode()); self.assertIn("删除账号", Person("neu" + uuid.uuid4().hex[:6]).get("/connections")[1].decode())
        for q in ({"do": "delete"}, {"do": "forget", "proof": accounts.signed("forget", [g.who.person, g.who.device], 300)}): self.assertEqual(g.form("/connections", q)[0].status, 403)
        self.assertRaises(ValueError, store.forget, g.who); self.assertEqual(g.get("/api/home")[0].status, 200)
    def test_it_has_limits_of_its_own_and_a_new_start_does_not_clear_them(self):
        g = Guest(); p = g.who.person; self.assertEqual([x for x, in sql("select sent from used where person_id = %s", p)], [4]); minute = 480_000; sql("update used set sent = 200, sound = %s where person_id = %s", 20 * minute, p); all_ = lambda: sql("select sound_today()")[0][0]; before = all_()
        for _ in range(2): run("reset"); g = Guest(); self.assertNotEqual(g.who.person, p); p = g.who.person; self.assertEqual(sql("select sent, sound from used where person_id = %s", p), [(200, 20 * minute)]); self.assertEqual(all_(), before)
        self.assertRaisesRegex(store.Spent, "sound", store.start, g.who, None, None, None); self.assertIn("nothing more", words(Agent(g).ask())); self.assertRegex(run(), r"20 of 20 min .* 200 of 200 "); sql("update used set sent = 0, sound = 0 where person_id = %s", p)
        sql("update file set bytes = 100000000 where key = (select key from file where person_id = %s limit 1)", p); self.assertIn("nothing more", words(Agent(g).tool("send_report", title="x", html="<p>x"))); other = Person("neu" + uuid.uuid4().hex[:6]); sql("insert into used (person_id, sent, sound) values (%s, 999, %s)", other.who.person, 99 * minute); self.assertEqual(Agent(other).ask()["status"], "working"); store.start(other.who, None, None, None); sql("delete from used where person_id = %s", other.who.person)
    def test_a_new_start_is_whole_or_nothing(self):
        was, = sql("select person_id from review"); used = sql("select sent, sound from used where person_id = %s", was[0]); put, do = store.put, store.do; n = []
        def third(*a, **kw): n.append(1); assert len(n) < 3, "cut off"; return put(*a, **kw)
        def swap(c, fn, *a, **kw): assert not fn.endswith("review_put"), "cut off"; return do(c, fn, *a, **kw)
        for of, broken in (("put", third), ("do", swap)):
            with mock.patch.object(store, of, broken), self.assertRaisesRegex(AssertionError, "cut off"): run("reset")
            self.assertEqual(sql("select person_id from review"), [was]); self.assertEqual(sql("select sent, sound from used where person_id = %s", was[0]), used); self.assertEqual(sql("select count(*) from todo where person_id = %s", was[0])[0][0], 4); self.assertEqual(Guest().who.person, str(was[0]))
        with mock.patch.object(store, "forget", lambda who: None): run("reset")
        now, = sql("select person_id from review"); self.assertNotEqual(now, was); self.assertEqual(sql("select count(*) from todo where person_id = %s", now[0])[0][0], 4); self.assertEqual(sql("select sent, sound from used where person_id = %s", now[0]), used); self.assertEqual(sql("select count(*) from person where issuer = 'review'")[0][0], 3); run("reset"); self.assertEqual(sql("select count(*) from person where issuer = 'review'")[0][0], 1)
    def test_who_runs_the_service_has_to_say_everything(self):
        self.fresh(); no = lambda why, *a: self.assertRaisesRegex(SystemExit, why, run, *a); no("no account", "off"); no("no account", "reset"); self.assertIn("no account", run()); no("SHA-256", "on", "reviewer", PASSWORD); no("SHA-256", "on", "", sha("x")); self.set(); no("limits.review", "on", "reviewer", sha("x")); self.set(limits={"review": {**LIMITS, "reports": None}}); no(": reports", "on", "reviewer", sha("x"))
        (T.TMP / "config.json").write_text("{}"); no("one person", "on", "reviewer", sha("x")); self.set(limits={"review": LIMITS}); self.assertEqual(sql("select count(*) from review")[0][0], 0)
        with mock.patch("sys.argv", ["musagetes", "review"]), contextlib.redirect_stdout(io.StringIO()) as out: client.main()
        self.assertEqual(out.getvalue(), "There is no account for reviewers.\n"); a = Person("neu" + uuid.uuid4().hex[:6]); self.assertRaisesRegex(ValueError, "somebody", lambda: self.owner("review_put", fresh=a.who.person, called="x", password_hash=bytes(32), opened=True))
    def owner(self, fn, **kw):
        with postgres.connect(postgres.owner(store.database())) as c:
            c.row_factory = psycopg.rows.dict_row
            try: return store.do(c, "musagetes." + fn, **kw)
            except psycopg.Error as e: raise store.worded(e) from e
if __name__ == "__main__": unittest.main()
