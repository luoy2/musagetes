"""database/now.sql and hosted/now.sql say what is in force in the database, without what hosted/ adds and with it. Needs Postgres 17. Run in test/ with ../.venv/bin/python -m unittest test_now"""
import contextlib, os, re, socket, tempfile, unittest
from pathlib import Path
from unittest import mock
import here, now

class Now(unittest.TestCase):
    FILE = next(iter(now.FILES))
    @classmethod
    def setUpClass(c): c.enterClassContext(mock.patch.object(now.postgres, "FOLDERS", now.FILES[c.FILE])); c.db = c.enterClassContext(now.database()); c.file = c.FILE.read_text()
    def check(self, file=None):
        """What `now.py check` says, on the database that is here already."""
        with mock.patch.object(now, "database", lambda: contextlib.nullcontext(self.db)), mock.patch.object(now, "FILES", {file or self.FILE: now.postgres.FOLDERS}):
            try: now.main(["check"]); return ""
            except SystemExit as e: self.assertNotIn(e.code, (0, None)); return e.code
    def block(self, name): return re.findall(rf"(?:^-- [^\n]*\n)*^create function {name}\(.*?\$\$;$", self.file, re.M | re.S)
    def test_the_file_is_up_to_date(self):
        self.assertEqual(self.check(), ""); self.db.execute("set timezone = 'Asia/Shanghai'; set datestyle = 'German'; set search_path = public"); self.assertEqual(self.check(), "")        # and does not depend on who asks
    def test_every_table_and_function_is_in_it_once_as_the_database_has_it(self):
        for kind, there, q in (("function", r"^create function (\w+)\(.*? as \$\$(.*?)\$\$;$", "select proname, prosrc from pg_proc where pronamespace = 'musagetes'::regnamespace"), ("table", r"^create table (\w+) (\()$", "select tablename, '(' from pg_tables where schemaname = 'musagetes'")):
            with self.subTest(kind): has = sorted(self.db.execute(q).fetchall()); self.assertTrue(has); self.assertEqual(sorted(re.findall(there, self.file, re.M | re.S)), has)
    def test_another_name_a_drop_and_two_of_one_name(self):
        [new], [old] = self.block("forget_stale"), self.block("forget_words"); self.assertIn("\n-- migrations/018-one-sentence-stays-gone.sql\n", "\n" + new); self.assertIn("\n-- migrations/009-what-stays-in-the-log.sql, there still forget_stale\n", "\n" + old)
        for gone in ("unsaid", "as_kept", "forget_unsaid"): self.assertEqual(self.block(gone), [])
        [wipe] = self.block("wipe_deleted"); self.assertIn("unsure boolean", wipe); self.assertIn("-- migrations/016-to-take-along.sql\n", wipe); self.assertEqual(len(self.block("sound_today")), 2)
        [sent] = self.block("undo_set"); self.assertTrue(sent.startswith("-- One change, and not another, is put back"), sent[:200])                   # with the comment above it
    def test_it_opens_its_own_database_whatever_the_environment_names(self):
        with socket.create_server(("127.0.0.1", 0)) as other:
            other.settimeout(.2); far = {"PGHOSTADDR": "127.0.0.1", "PGPORT": str(other.getsockname()[1]), "PGHOST": "localhost"}
            with mock.patch.dict(os.environ, far):
                with now.database() as c: self.assertEqual(now.postgres.version(c), now.postgres.steps()[-1].stem); self.assertEqual([k for k in os.environ if k.startswith("PG")], [])
                self.assertEqual({k: os.environ[k] for k in far}, far)          # whoever called has them again
            self.assertRaises(TimeoutError, other.accept)          # nobody knocked there
    def test_it_writes_nothing_into_a_database_that_is_not_its_own(self):
        with mock.patch.object(now.postgres, "load") as load, mock.patch.object(now, "folder_of", return_value="/tmp"), self.assertRaisesRegex(SystemExit, "another database"), now.database(): pass
        load.assert_not_called()
    def test_an_old_file_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "now.sql"; self.assertIn(now.RUN, self.check(f)); f.write_text(self.file); self.assertEqual(self.check(f), ""); f.write_text(self.file.replace("clock_timestamp()", "now()", 1)); self.assertIn(now.RUN, self.check(f))
        for change in ("alter table person add x text", "alter function pays rename to paid", "drop index credential_one_phone", "drop policy own on act"):
            with self.subTest(change), self.db.transaction(force_rollback=True): self.db.execute("set local search_path = musagetes; " + change); self.assertIn(now.RUN, self.check())

@unittest.skipUnless(len(now.FILES) > 1, "this copy has no hosted/")
class Layer(Now):
    FILE = [*now.FILES][-1]
class Alone(unittest.TestCase):
    def test_a_database_that_has_more_upon_it_is_left_alone(self):
        """Opened by a program without hosted/, it would take away what the steps in hosted/ made, and they would count as done."""
        with mock.patch.object(now.postgres, "FOLDERS", now.postgres.FOLDERS[:1]), mock.patch.object(now.postgres, "steps", lambda: sorted(f for f in now.postgres.FOLDERS[0].glob("[0-9]*.sql") if f.stem < self.upto)):
            self.upto = "038"
            with now.database() as c:
                c.execute("create table musagetes.more (x int); insert into musagetes.more values (1); create table musagetes.idle (x int)"); self.upto = "039"
                with self.assertRaisesRegex(now.postgres.psycopg.Error, "has more upon it.*table more"): now.postgres.load(c.info.dsn)
                self.assertLess(now.postgres.version(c), "038"); c.execute("delete from musagetes.more"); now.postgres.load(c.info.dsn); self.assertGreater(now.postgres.version(c), "038")          # what an earlier version left behind, with nothing in it, is in nobody's way
