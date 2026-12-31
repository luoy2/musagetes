"""Everything we say to a person is there in both languages, and fits in both. Run in test/ with ../.venv/bin/python -m unittest test_words"""
import json, re, unittest
from here import REPO
import test_app, words
from words import ENGLISH
HAN = re.compile(r"[\u3400-\u9fff]")
def key(template):
    """The place of each ${…} in a template of the pages, braces inside it included, becomes {0}, {1}."""
    out, n, i = "", 0, 0
    while i < len(template):
        if template.startswith("${", i):
            deep, j = 1, i + 2
            while deep: deep += {"{": 1, "}": -1}.get(template[j], 0); j += 1
            out += "{%d}" % n; n += 1; i = j
        else: out += template[i]; i += 1
    return out
def plain(code, comment):
    """The code without its comments."""
    return "\n".join(re.sub(rf"(^|\s){comment}(\s.*)?$", "", l) for l in code.split("\n"))
PAGES = {f: plain((REPO / "web" / f).read_text(), "//") for f in ("app.html", "backend.js")}; SERVICE = {f: plain((REPO / "server" / f).read_text(), "#") for f in ("web.py", "accounts.py", "store.py", "export.py", "mcp.py")} | {f.name: plain(f.read_text(), "#") for f in sorted((REPO / "hosted").glob("*.py")) if not f.name.startswith("test_") and "played" not in f.name}
class Words(unittest.TestCase):
    def test_all_of_it_is_there_in_both(self):
        """No Chinese in the pages stands outside say, and the table holds what is said and nothing else."""
        said = set()
        for f, code in PAGES.items(): said |= {key(t) for t in re.findall(r"say`([^`]*)`", code)}; self.assertEqual([l.strip()[:120] for l in re.sub(r"say`[^`]*`", "", code).split("\n") if HAN.search(l)], [], f)
        for f, code in SERVICE.items(): code = re.sub(r'""".*?"""', "", code, flags=re.S); said |= {t for t in [b for _, b in re.findall(r'''say\((["'])(.*?)\1''', code)] + (re.findall(r'"([^"\n]*)"', code) if f not in ("store.py", "export.py") else []) if HAN.search(t) and "<" not in t and "{say" not in t}
        self.assertEqual((sorted(x for x in said if x not in ENGLISH), sorted(x for x in ENGLISH if x not in said)), ([], []))
        for zh, en in ENGLISH.items(): self.assertFalse(HAN.search(en), en); self.assertEqual(sorted(re.findall(r"\{\d\}", zh)), sorted(re.findall(r"\{\d\}", en)), zh)
    def test_the_service_speaks_as_it_is_asked(self):
        for header, want in (("zh-CN,zh;q=0.9,en;q=0.8", "zh"), ("zh", "zh"), ("ZH-Hant-TW", "zh"), ("en-US,zh;q=0.9", "en"), ("de", "en"), ("", "en"), (None, "en")): words.asked(header); self.assertEqual(words.tongue(), want, header)
        self.assertEqual((words.say("{0} 段话，等你发送", 3), words.say("{0} 段话，等你发送", 3, to="zh")), ("3 remarks, ready to send", "3 段话，等你发送")); words.asked("zh"); self.assertEqual(words.say("允许 {0} 连接？", "{0}"), "允许 {0} 连接？")
SIZES = "393,780", "780,393", "466,678", "951,669", "1280,800", "1440,900"
@unittest.skipUnless(test_app.CHROME, "no browser")
class English(unittest.TestCase):
    """The longer words, on every size: nothing is cut, nothing stands on something else, and nothing of ours is Chinese. What the agent wrote stays as it is."""
    LOOK = """const app_ = document.querySelector('#app'), look = () => ({ zh: [...document.querySelectorAll('#app *')].filter(e => e.offsetParent).flatMap(e => [...[...e.childNodes].filter(n => n.nodeType === 3).map(n => n.data), ...['aria-label', 'placeholder'].map(a => e.getAttribute(a) || '')]).filter(t => /[\\u3400-\\u9fff]/.test(t)),
        wide: [document.documentElement, ...document.querySelectorAll('#workspace, #library, main, footer, header, .libraryList')].filter(e => e.checkVisibility() && e.scrollWidth > e.clientWidth + 1).map(e => e.className || e.tagName),
        out: all('button, .group, small, h1, .notice').filter(e => { const r = e.getBoundingClientRect(); return r.width && (r.left < -1 || r.right > innerWidth + 1) }).map(e => e.innerText),
        cut: all('button').filter(e => !e.closest('.queue') && getComputedStyle(e).overflow !== 'visible' && e.scrollWidth > e.clientWidth + 1).map(e => e.innerText), low: all('footer button').filter(e => e.getBoundingClientRect().height < 44).map(e => e.innerText) }); const seen = out.seen = {}; """
    def shown(self, data, steps, at="12:00"):
        for size in SIZES:
            r = test_app.app(data, self.LOOK + steps, size, lang="en-US", at=at); self.assertNotIn("error", r, size)
            for page, x in r["seen"].items(): self.assertEqual(x, {"zh": [], "wide": [], "out": [], "cut": [], "low": []}, (size, page))
            yield size, r
    ASK = "D.surveys = [{ id: 's', title: 'Launch', questions: ['Which day?', 'Who reads it?'].map((text, i) => ({ id: 'q' + i, key: 's/q' + i, survey: 's', text, why: 'The window is on Friday', recommended: 'Friday', options: [{ label: 'Friday', detail: 'The longest window' }, { label: 'Monday' }] })) }]; "
    def test_the_list_and_a_question(self):
        data = self.ASK + """D.docs = [{ id: 'a', title: 'Plan', added: ago(1), stage: null }, { id: 'b', title: 'Costs', added: ago(1), stage: 'ready', count: 12 }, { id: 'c', title: 'People', added: ago(1), stage: 'failed' }, { id: 'e', title: 'Room', added: ago(1), stage: 'working' }]
          const noon = days => { const t = new Date(); if (days) { t.setDate(t.getDate() - days); t.setHours(12, 0, 0, 0) } return t.toISOString() }                 // an hour ago is yesterday, just after midnight
          D.letters = [0, 1, 5, 20, 90].map((d, i) => ({ id: 'l' + i, todo: 't' + i, kind: i % 2 ? 'answers' : 'review', title: 'Letter ' + i, at: noon(d), left: noon(d), picked: i !== 1, rows: [] }))"""
        for size, r in self.shown(data, """home(0); await wait(400); seen.list = look(); out.list = words('.queue .row'); out.groups = words('.queue .group'); if (!all('.option').length) await press('.queue .row', 'Which day'); seen.question = look(); out.options = words('.option'); out.icons = new Set(all('.option').map(e => e.querySelector('path').getAttribute('d').length)).size; await press('.option.other'); seen.other = look()"""):
            for x in ("Not transcribed", "Not picked up"): self.assertTrue(any(x in row for row in r["list"]), (size, x, r["list"]))
            self.assertEqual(r["groups"][:4], ["Today", "Yesterday", "Past 7 days", "Past 30 days"], size); self.assertRegex(r["groups"][4], r"^[A-Z][a-z]+ 20\d\d$"); self.assertEqual(r["options"], ["Friday Recommended The longest window", "Monday", "I need more context The agent sends a page that explains", "Something else"], size); self.assertEqual(r["icons"], 2, size)
    def test_the_days_of_the_list_at_any_hour(self):
        """Yesterday begins at midnight and not a day ago, at whatever hour they look."""
        for hour, minute in (0, 30), (5, 0), (12, 0), (23, 30):
            r = test_app.app("""{ const Real = Date, on = new Real().setHours(%d, %d, 0, 0) - Real.now(); Date = class extends Real { constructor(...a) { a.length ? super(...a) : super(Real.now() + on) } static now() { return Real.now() + on } } }
              const at = (days, h, m) => { const t = new Date(); t.setDate(t.getDate() - days); t.setHours(h, m, 0, 0); return t.toISOString() }
              D.letters = [[0, 0, 1], [1, 23, 59], [1, 0, 1], [2, 23, 59], [7, 0, 1], [8, 23, 59], [30, 0, 1]].map((t, i) => ({ id: 'l' + i, todo: 't' + i, kind: 'answers', title: 'Letter ' + i, at: at(...t), left: at(...t), picked: true, rows: [] }))""" % (hour, minute),
              "home(0); await wait(400); out.hour = new Date().getHours(); out.list = all('.queue .group, .queue .row').map(e => e.matches('.group') ? e.innerText : (e.innerText.match(/Letter \\d/) || [''])[0]).filter(Boolean)", lang="en-US")
            self.assertNotIn("error", r); self.assertEqual((r["hour"], r["list"][-11:]), (hour, ["Today", "Letter 0", "Yesterday", "Letter 1", "Letter 2", "Past 7 days", "Letter 3", "Letter 4", "Past 30 days", "Letter 5", "Letter 6"]), (hour, minute))
    def test_talking_checking_and_a_letter(self):
        data = """D.docs = [{ id: 'a', title: 'Plan', added: ago(1), stage: 'ready', count: 2, approve: 'Go live tonight' }]; D.draft = { stage: 'ready', items: [{ id: 'x', summary: 'Shorter', block_id: 'b', path: 'p', place: 'Costs' }, { id: 'y', summary: 'Good', block_id: null }] }
          D.asked = { t: [{ id: 'a', text: 'Which day?', options: [{ label: 'Friday' }, { label: 'Monday' }] }] }; D.letters = [{ id: 'l', todo: 't', kind: 'answers', title: 'Launch day', at: ago(2), left: ago(2), picked: true, editable: true, session: 'studio/a-long-name-of-a-session', asker: { name: 'studio/a-long-name-of-a-session' }, rows: [{ id: 'a', about: 'Which day?', choice: 'Friday', text: 'Friday', more: false }] }]"""
        for size, r in self.shown(data, """home(0); await wait(400); await press('.queue .row', 'Plan'); if (all('[data-act=check]').length) await press('[data-act=check]'); await wait(900); seen.check = look(); out.check = words('footer .primary'); home(0); await wait(300); await press('.queue .row', 'Which day?'); seen.letter = look(); await press('.option', 'Monday'); seen.again = look(); out.again = words('footer')"""):
            self.assertEqual(r["check"], ["Send"], size); self.assertIn("This replaces your answer and sends it again to studio/a-long-name-of-a-session.", r["again"][0], size)
    def test_nothing_waits_and_no_agent_yet(self):
        for more, says in ("connect: { mcp: 'https://x/mcp' }", "Connect your first agent"), ("first: true", "Send me my first question and page through Musagetes."):
            for size, r in self.shown("", "backend.load = async () => ({ surveys: [], docs: [], artifacts: [], letters: [], done: { entries: [], next: null }, account: '/connections', %s }); await refresh(); await wait(300); seen.begin = look(); out.says = words('.begin h1')" % more): self.assertEqual(r["says"], [says], size)
        for at in ("06:05", "12:00", "18:30", "23:00"):          # the light on the wall stands elsewhere
            for size, r in self.shown("", "seen.empty = look(); out.idle = words('.idle')", at): self.assertIn("Nothing needs you right now", r["idle"][0], size)
