"""What the report says about itself, in a real browser: which block the words are tied to, and which one has the frame. Needs Chrome or Chromium. Run in test/ with ../.venv/bin/python -m unittest test_probe"""
import html, json, os, re, shutil, signal, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from here import REPO
import chrome_launch
CHROME = chrome_launch.headless_shell(required=True) if sys.platform == "darwin" else next((c for c in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium", "google-chrome", "chromium", "chromium-browser") if shutil.which(c)), None)
PAGE = """<!doctype html><meta charset="utf-8"><style>body{margin:0}.two{display:grid;grid-template-columns:1fr 1fr;gap:100px;padding:20px}p{margin:0;height:300px}</style>
<div class="two"><div><p>左一</p><p>左二</p><p>左三</p><p>左四</p><p>左五</p></div><div><p>右一</p><p>右二</p><p>右三</p><p>右四</p><p>右五</p></div></div>"""
STEPS = """<script>addEventListener('load', async () => {
  const words = {}, out = []; let at, stood; addEventListener('message', e => { if (e.data.type === 'where') stood = e.data })
  // what the frame stands around: the block that lies where the report says the frame is
  const near = (e, b) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].every((x, i) => Math.abs(x - b[i]) < 1) }, page = () => document.documentElement.outerHTML, asSent = page(); addEventListener('message', e => { if (e.data.type === 'blocks') Object.assign(words, e.data.blocks); if (e.data.type === 'look') at = e.data.id })
  const wait = ms => new Promise(f => setTimeout(f, ms)), point = (type, x, y, kind = 'mouse') => (document.elementFromPoint(x, y) || document.documentElement).dispatchEvent(new PointerEvent(type, { clientX: x, clientY: y, pointerType: kind, bubbles: true }))
  const note = async what => { await wait(400); out.push([what, words[at] || null, stood?.aim?.[1] ? __talk.all().filter(e => near(e, stood.aim[1])).map(e => e.innerText) : [], page() === asSent, stood?.said.map(([b, row, of]) => (__talk.all().find(e => near(e, b))?.innerText || 'elsewhere') + (of.length > 1 ? of.length : ''))]) }
  await wait(300); postMessage({ talk: 'view' }, '*'); postMessage({ talk: 'aim', on: true }, '*'); await note('start')
  const x = innerWidth * .75, y = 100
  %s
  const p = document.createElement('pre'); p.id = 'out'; p.textContent = JSON.stringify(out); document.body.replaceChildren(p)
})</script>"""
def shown(page, size, budget=9000, again=True):
    """What a page wrote about itself into <pre id="out">, once it is through. A browser that gives nothing at all for a minute did not start: it is opened once more."""
    with tempfile.TemporaryDirectory() as t:
        env = chrome_launch.environment(t)
        f = Path(t) / "page.html"; f.write_text(page)
        with open(f"{t}/out", "w") as o: p = subprocess.Popen([shutil.which(CHROME), *chrome_launch.test_switches(env), "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={t}/profile", f"--window-size={size}", f"--virtual-time-budget={budget}", "--dump-dom", f.as_uri()], stdout=o, stderr=subprocess.DEVNULL, start_new_session=True, env=env)           # killed, it leaves its own temporary folders behind: in here they go with the rest
        end = time.time() + 60; out = ""
        try:
            while "</html>" not in out and time.time() < end: time.sleep(.2); out = Path(t, "out").read_text()
        finally:
            try: os.killpg(p.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError): pass                      # it has ended already
            p.wait()
    if again and not out: return shown(page, size, budget, False)
    m = re.search(r'<pre id="out"[^>]*>(.*?)</pre>', out, re.S); assert m, f"the page did not get through: {out[-300:]!r}"; return json.loads(html.unescape(m[1]))
# The shell uses the whole window as the viewport. Keep the initial aim (42% of
# its height) inside the first row, which runs from y=20 to y=320.
AIM_SIZE = "1200,720"
def walk(steps, size=AIM_SIZE):
    """[what was done, the block the words are tied to now, the blocks with a frame]"""
    return shown("<script>" + (REPO / "web/probe.js").read_text() + "</script>" + PAGE + STEPS % steps, size)
@unittest.skipUnless(CHROME, "no browser")
class Aim(unittest.TestCase):
    def test_a_report_may_use_any_name_for_its_own(self):
        """A report whose script had a `parent` of its own was never circled, and nothing said over it had a place."""
        names = "parent performance CSS setTimeout clearTimeout requestAnimationFrame cancelAnimationFrame getComputedStyle addEventListener scrollBy innerWidth innerHeight scrollY".split(); steps = "point('pointermove', x, y); await note('right')"
        own = "<script>" + "".join(f"const {n} = null;" for n in names) + "</script>"; plain = STEPS.replace("<script>", "<script>{const [addEventListener, setTimeout, innerWidth, innerHeight] = [window.addEventListener.bind(window), window.setTimeout.bind(window), window.innerWidth, window.innerHeight];").replace("</script>", "}</script>")
        got = shown("<script>" + (REPO / "web/probe.js").read_text() + "</script>" + own + PAGE + plain % steps, AIM_SIZE); self.assertEqual(got, walk(steps)); self.assertEqual(got[-1][2], ["右一"])
    def test_the_frame_is_where_the_mouse_is(self):
        got = walk("""point('pointermove', x, y); await note('right')
          point('pointermove', innerWidth / 2, y); await note('between')
          point('pointermove', x, y); await note('right again'); scrollTo(0, 600); dispatchEvent(new Event('scroll')); await note('scrolled, the mouse is still')
          postMessage({ talk: 'away' }, '*'); await note('left the report'); point('pointermove', x, y); await note('back'); document.documentElement.dispatchEvent(new PointerEvent('pointerleave', { pointerType: 'mouse' })); await note('left the window')""")
        for what, tied, framed, same, _ in got: self.assertEqual((framed, same), ([tied], True), what)                           # the words go where the frame is
        now = {what: tied for what, tied, *_ in got}
        self.assertEqual((now["start"], now["right"], now["right again"], now["scrolled, the mouse is still"]), ("左一", "右一", "右一", "右三")); self.assertIn(now["between"], ("左一", "右一")); self.assertEqual((now["left the report"], now["back"], now["left the window"]), ("左三", "右三", "左三"))
    def test_the_frame_holds_from_the_first_sound_until_they_pause(self):
        """However the mouse moves and the page scrolls; only a tap moves it. The words have their own block, and the log says what was held and when."""
        got = shown("<script>" + (REPO / "web/probe.js").read_text() + "</script>" + PAGE + STEPS % """const log = []; addEventListener('message', e => { if (['hold', 'free'].includes(e.data.type)) log.push([e.data.type, words[e.data.id] || null, e.data.at]) })
          const id = t => __talk.name(__talk.all().find(e => e.innerText === t)), voice = on => postMessage({ talk: 'voice', on }, '*'), see = async (what, ms = 400) => { await wait(ms); const of = b => b && __talk.all().filter(e => near(e, b)).map(e => e.innerText)[0]; out.push([what, of(stood.aim?.[1]) || null, stood.live, page() === asSent, log.splice(0).map(x => x.slice(0, 2))]) }; out.length = 0
          point('pointermove', x, y); await see('listens'); voice(true); await see('speaks', 40); point('pointermove', 100, 450); await see('the mouse goes on'); scrollTo(0, 200); dispatchEvent(new Event('scroll')); await see('scrolls'); document.elementFromPoint(x, 500).click(); await see('taps another'); voice(false); await see('pauses')
          voice(true); await see('speaks again'); voice(false); await wait(100); const t = Date.now(); point('pointermove', x, 150); voice(true); await wait(30); point('pointermove', x, 500); await see('the mouse was on its way', 300); scrollTo(0, 1200); dispatchEvent(new Event('scroll')); await see('far away'); voice(false); await see('is free there')
          voice(true); await wait(50); postMessage({ talk: 'aim', on: false }, '*'); await see('stopped'); voice(true); await see('too late')""", AIM_SIZE)
        self.assertTrue(all(x[3] for x in got)); at = {x[0]: (x[1], x[2], x[4]) for x in got}
        self.assertEqual([at[k] for k in ("listens", "speaks", "the mouse goes on", "scrolls")], [("右一", False, []), ("右一", True, [["hold", "右一"]]), ("右一", True, []), ("右一", True, [])])
        self.assertEqual([at[k] for k in ("taps another", "pauses", "speaks again")], [("右三", True, [["hold", "右三"]]), ("右三", False, [["free", None]]), ("右三", True, [["hold", "右三"]])], got)
        frame, live, log = at["the mouse was on its way"]; self.assertEqual((frame, live, log[-1]), ("右三", True, ["hold", "右三"]))                      # it comes to rest first
        self.assertEqual((at["far away"][1], at["is free there"][1], at["stopped"][:2], at["too late"]), (True, False, (None, False), (None, False, [])), got)
    def test_a_mouse_that_comes_right_after_the_first_word_knows_better_than_a_guess(self):
        """They press the button, speak, and move to the passage: the first remark was about whatever stood at the middle of the screen (2026-12-26)."""
        at = self.tapped("""<style>p{position:absolute;left:0;width:500px;height:80px;margin:0}</style><p style="top:0">甲</p><p style="top:300px">中</p><p style="top:600px">乙</p><p style="top:1500px">下面</p>""", """const seen = []; addEventListener('message', e => { if (e.data.type === 'where') { const t = [e.data.live, e.data.aim?.[0]].join(); if (t !== seen.at(-1)) seen.push(t) } }), went = t => postMessage({ talk: 'away' }, '*') ?? wait(150)
          const over = (x, y) => point('pointermove', x, y), begins = async ms => { await voice(false, '-', 300); await went(); seen.length = log.length = 0; postMessage({ talk: 'voice', on: true }, '*'); await wait(ms) }
          await begins(300); for (const y of [40, 200, 320, 500, 640]) { over(100, y); await wait(40) } await wait(100); dispatchEvent(new Event('scroll')); await see('comes in time');          // this browser draws no pictures of its own accord, and at each of them the report looks where the mouse is
          out.push(['in one move', seen.length]); over(100, 40); await see('goes on')
          await begins(1700); over(100, 640); await see('comes too late'); await begins(300); over(100, 640); await wait(30); await went(); await see('only passes'); await begins(300); its('甲').click(); await wait(30); over(100, 640); await see('was tapped first'); its('甲').click()
          await begins(300); over(100, 640); await wait(20); await voice(false, 'pauses at once', 100); over(100, 40); await wait(600); await voice(true, 'was there before', 100); over(100, 640); await see('and goes away')
          await voice(false, '-', 300); await went(); its('乙').click(); await voice(true, 'a tap before it', 300); over(100, 40); await see('stays with the tap')""", 40000)
        self.assertEqual({k: v[0] for k, v in at.items() if k not in ("-", "in one move")}, {"comes in time": "乙", "goes on": "乙", "comes too late": "中", "only passes": "中", "was tapped first": "甲", "pauses at once": "乙", "was there before": "甲", "and goes away": "甲", "a tap before it": "乙", "stays with the tap": "乙"})
        self.assertEqual((at["comes in time"], at["in one move"], at["pauses at once"][2]), (["乙", True, ["hold", "hold"]], [2], ["hold", "hold", "free"]), at)          # full all the while, and there in one move: what they said since they began goes along
    def test_the_block_they_tapped_keeps_the_frame(self):
        """In a pause it had stayed at the middle of the screen whatever they tapped, and the next words went there. It is let go by another tap, a scroll, or a mouse that rests elsewhere once something was said."""
        got = shown("<script>" + (REPO / "web/probe.js").read_text() + "</script>" + PAGE + STEPS % """const log = []; addEventListener('message', e => { if (['hold', 'free', 'tap'].includes(e.data.type)) log.push([e.data.type, words[e.data.id] || null]) }); out.length = 0
          const its = t => __talk.all().find(e => e.innerText === t), see = async (what, ms = 700) => { await wait(ms); const b = stood.aim?.[1]; out.push([what, b ? __talk.all().filter(e => near(e, b)).map(e => e.innerText)[0] : null, stood.live, log.splice(0)]) }
          const tap = async (t, what, ms) => { its(t).click(); await see(what, ms) }, voice = async (on, what) => { postMessage({ talk: 'voice', on }, '*'); if (what) await see(what) }, roll = async (y, what) => { scrollTo(0, y); dispatchEvent(new Event('scroll')); await see(what) }, send = m => postMessage(m, '*')
          await tap('右三', 'tapped', 60); await voice(true, 'speaks'); await voice(false, 'pauses'); await voice(true, 'speaks on'); await voice(false); await roll(100, 'a little further'); await roll(290, 'scrolled on'); await roll(0, 'back')
          await tap('右二', 'another'); await tap('左三', 'and another'); await tap('左三', 'the same again'); await voice(true, 'says it there'); await tap('右二', 'while they speak'); await voice(false, 'paused after it'); await voice(true); await wait(100); await tap('右二', 'again while they speak'); await voice(false, 'let go then')
          await tap('右二', 'once more'); its('右二').style.display = 'none'; await voice(true, 'it is gone'); await voice(false); document.querySelectorAll('p')[6].style.display = ''; await wait(400); log.length = 0
          send({ talk: 'aim', on: false }); await tap('右三', 'before the recording'); send({ talk: 'view' }); send({ talk: 'aim', on: true }); await see('it begins'); await voice(true, 'first words'); await voice(false)
          await tap('右二', 'tapped again'); send({ talk: 'marks', ids: [], at: __talk.name(its('右三')) }); await wait(50); dispatchEvent(new Event('scroll')); await see('the app scrolled', 1700); out.push(['by', scrollY > innerHeight / 4]); await roll(scrollY + 60, 'and they a little'); await roll(0, 'and they far')
          point('pointermove', x, y); await see('a mouse'); await tap('右一', 'clicked'); point('pointermove', 100, 450); await see('went on without a word'); send({ talk: 'away' }); await see('at the button'); await voice(true, 'speaks at it'); await voice(false, 'said it')
          point('pointermove', x, y); await see('comes back'); point('pointermove', 100, 450); await see('rests elsewhere'); await tap('右一', 'clicked again'); await voice(true); await wait(100); point('pointermove', 100, 450); point('pointermove', 100, 451); await see('it moves while they speak'); await voice(false, 'and rests there')
          document.body.insertAdjacentHTML('beforeend', '<details><summary>更多</summary>里面</details><table><tr><td>一</td><td>二</td></tr></table>'); send({ talk: 'away' }); await wait(500); scrollTo(0, 9999); dispatchEvent(new Event('scroll')); await wait(500); log.length = 0
          const cell = async (n, what) => { document.querySelectorAll('td')[n].click(); await see(what) }; await tap('更多', 'opened'); await tap('更多', 'shut'); await cell(0, 'a cell'); await cell(1, 'its neighbour'); await cell(1, 'the same cell')""", AIM_SIZE, 60000)
        at = {x[0]: (x[1], x[2]) for x in got if len(x) > 2}; log = {x[0]: x[3] for x in got if len(x) > 2}; is_ = lambda **k: self.assertEqual({w.replace("_", " "): at[w.replace("_", " ")] for w in k}, {w.replace("_", " "): v for w, v in k.items()})
        is_(tapped=("右三", False), speaks=("右三", True), pauses=("右三", False), speaks_on=("右三", True), a_little_further=("右三", False), scrolled_on=("左二", False), back=("左一", False)); self.assertEqual((log["speaks"], log["speaks on"]), ([["hold", "右三"]],) * 2)
        is_(another=("右二", False), and_another=("左三", False), the_same_again=("左一", False), says_it_there=("左一", True), while_they_speak=("右二", True), paused_after_it=("右二", False), again_while_they_speak=("右二", True), let_go_then=("左一", False), it_is_gone=("左一", True)); self.assertEqual(log["the same again"], [["tap", None]])           # to let go says nothing about a block
        is_(before_the_recording=(None, False), it_begins=("右三", False), first_words=("右三", True)); self.assertIn(["by", True], got); is_(the_app_scrolled=("右二", False), and_they_a_little=("右二", False), and_they_far=("左一", False))
        is_(a_mouse=("右一", False), clicked=("右一", False), went_on_without_a_word=("右一", False), at_the_button=("右一", False), speaks_at_it=("右一", True), said_it=("右一", False), comes_back=("右一", False), rests_elsewhere=("左二", False), it_moves_while_they_speak=("右一", True), and_rests_there=("左二", False))
        is_(opened=("更多", False), shut=("更多", False)); self.assertEqual([at[k][0] for k in ("a cell", "its neighbour")], ["一\t二"] * 2); self.assertNotEqual(at["the same cell"][0], "一\t二")
    def test_a_report_that_is_there_as_a_whole_has_no_block_of_its_own_accord(self):
        """Without a mouse and a tap nothing says which part they mean: the words were given to whatever stood in the middle (trial of 2026-12-27). Whatever scrolls has a middle again."""
        short = "<style>p{height:100px;margin:0}</style><p>甲</p><p>乙</p><p>丙</p><p>丁</p>"
        at = self.tapped(short, """await voice(true, 'speaks'); await voice(false, 'pauses'); await tap('乙', 'taps'); await voice(true, 'speaks there'); await voice(false); await tap('乙', 'lets go'); await voice(true, 'and on'); await tap('丙', 'taps while they speak'); await voice(false); its('丙').click()
          point('pointermove', 100, 350); await see('a mouse'); postMessage({ talk: 'away' }, '*'); await see('it left'); document.body.insertAdjacentHTML('beforeend', '<div style="height:60px;overflow:auto"><p>戊</p></div>'); await wait(500); dispatchEvent(new Event('scroll')); await see('something scrolls')""", 30000)
        self.assertEqual({k: v[0] for k, v in at.items() if k}, {"speaks": None, "pauses": None, "taps": "乙", "speaks there": "乙", "lets go": None, "and on": None, "taps while they speak": "丙", "a mouse": "丁", "it left": None, "something scrolls": "丁"}); self.assertTrue(at["speaks"][1])
    def test_what_has_to_be_swiped_is_not_there_as_a_whole(self):
        """Two cards side by side, a block that scrolls in itself, a page wider than the screen: what is in the middle is what they brought there."""
        for name, body in (("cards", "<div style='display:flex;overflow-x:auto;margin-top:300px'><p style='flex:none;width:1200px'>甲</p><p style='flex:none;width:1200px'>乙</p></div>"), ("itself", "<pre style='margin-top:300px;height:60px;overflow:auto'>甲\n\n\n\n\n\n\n\n</pre>"), ("wide", "<p style='margin-top:300px;width:2000px'>甲</p>")):
            with self.subTest(name): at = self.tapped("<style>body,p{margin:0}</style>" + body, "await voice(true, 'speaks')"); self.assertTrue(at["speaks"][0] and at["speaks"][0].startswith("甲"), at)
    LINES = "<style>html{scroll-behavior:smooth}body{margin:0}p{height:100px;margin:0}</style>" + "".join(f"<p>段{n}</p>" for n in range(40))
    def tapped(self, body, steps, budget=20000):
        """{what was done: [the block with the frame, whether they speak, what the log got]}. A block is called by its data-n, or by its text."""
        got = shown("<script>" + (REPO / "web/probe.js").read_text() + "</script><!doctype html><meta charset=\"utf-8\">" + body + STEPS % ("""const log = []; addEventListener('message', e => { if (['hold', 'free', 'tap', 'drop'].includes(e.data.type)) log.push(e.data.type) }); out.length = 0
          const its = t => __talk.all().find(e => (e.dataset.n || e.innerText) === t), see = async (what, ms = 700) => { await wait(ms); const b = stood.aim?.[1], e = b && __talk.all().find(e => near(e, b)); out.push([what, e ? e.dataset.n || e.innerText : null, stood.live, log.splice(0)]) }
          const tap = (t, what, ms) => { its(t).click(); return see(what, ms) }, voice = (on, what, ms) => { postMessage({ talk: 'voice', on }, '*'); return see(what, ms) }, roll = (y, what, ms) => { scrollTo({ top: y, behavior: 'instant' }); dispatchEvent(new Event('scroll')); return see(what, ms) }
          """ + steps), "1200,800", budget); return {what: rest for what, *rest in got}
    def test_the_log_says_when_they_let_go(self):
        """Without it the tap still claimed the words that came after it."""
        at = self.tapped(self.LINES, """await tap('段1', 'tapped'); await tap('段1', 'again'); await tap('段1', 'once more'); await roll(300, 'scrolled away'); await roll(0, 'back')
          await voice(true, 'speaks'); await tap('段1', 'taps'); await tap('段1', 'and again'); await voice(false, 'pauses'); await tap('段1', 'one'); await tap('段2', 'another')""")
        self.assertEqual({k: v[2] for k, v in at.items()}, {"tapped": ["tap"], "again": ["drop", "tap"], "once more": ["tap"], "scrolled away": ["drop"], "back": [], "speaks": ["hold"], "taps": ["hold", "tap"], "and again": ["tap", "drop"], "pauses": ["free"], "one": ["tap"], "another": ["tap"]})
        self.assertEqual([at[k][0] for k in ("tapped", "taps", "and again", "another")], ["段1", "段1", "段1", "段2"]); self.assertNotIn("段1", [at[k][0] for k in ("again", "scrolled away", "back", "pauses")])
    def test_a_tapped_button_stays_the_same_when_its_text_changes(self):
        """The second of two with the same words got the name of the first, and with it the frame and the next sentence."""
        at = self.tapped("""<style>button,p{position:absolute;left:0;width:300px;height:40px;margin:0}</style><button data-n="first" style="top:20px" onclick="this.textContent = this.textContent === 'Open' ? 'Close' : 'Open'">Open</button><p style="top:280px">中间</p><button data-n="second" style="top:500px">Open</button><p style="top:1500px">下面</p>""",
          """const was = __talk.name(its('second')); await tap('first', 'its text has changed'); await voice(true, 'speaks'); await tap('first', 'changes while they speak'); await voice(false, 'pauses'); out.push(['name', was === __talk.name(its('second'))])
          const anew = its('first').cloneNode(true); anew.dataset.n = 'anew'; its('first').replaceWith(anew); await see('drawn anew'); anew.remove(); await see('taken away')""")
        self.assertEqual({k: v[0] for k, v in at.items()}, {"its text has changed": "first", "speaks": "first", "changes while they speak": "first", "pauses": "first", "name": True, "drawn anew": "anew", "taken away": "中间"})
    def test_a_tapped_card_that_was_swiped_away_is_not_picked_again(self):
        at = self.tapped("""<style>div{position:absolute;left:300px;top:250px;width:600px;overflow-x:auto;display:flex;gap:20px}p{flex:none;width:580px;height:60px;margin:0}</style><div>""" + "".join(f"<p>卡{n}</p>" for n in range(4)) + "</div>",
          """const swipe = (x, what) => { const s = document.querySelector('div'); s.scrollLeft = x; s.dispatchEvent(new Event('scroll')); return see(what) }; point('pointermove', 200, 280); await tap('卡0', 'tapped'); await swipe(600, 'swiped'); await swipe(1200, 'swiped on')""")
        self.assertEqual({k: v[0] for k, v in at.items()}, {"tapped": "卡0", "swiped": "卡1", "swiped on": "卡2"})
    def test_the_same_cell_lets_go_also_when_the_table_was_drawn_anew(self):
        at = self.tapped("""<style>p{position:absolute;left:0;top:280px;margin:0}</style><div></div><p>中间</p><p style="top:1500px">下面</p><script>{ const t = document.querySelector('div'), draw = () => t.innerHTML = '<table><tr><td>一</td><td>二</td></tr><tr><td>三</td><td>四</td></tr></table>'; draw(); t.onclick = draw }</script>""",
          """const cell = (n, what) => { document.querySelectorAll('td')[n].click(); return see(what) }; await cell(0, 'a cell'); await cell(1, 'its neighbour'); await cell(1, 'the same cell'); await cell(3, 'the row below'); await cell(3, 'the same again')""")
        self.assertEqual({k: v[0] for k, v in at.items()}, {"a cell": "一\t二", "its neighbour": "一\t二", "the same cell": "中间", "the row below": "三\t四", "the same again": "中间"})
    def test_a_mouse_that_only_passed_takes_nothing_along_when_it_comes_back_too_late(self):
        """Found by the review: it left within the time and came back after it, before the report had looked again, and the frame went with it."""
        at = self.tapped("""<style>p{position:absolute;left:0;width:500px;height:80px;margin:0}</style><p style="top:0">甲</p><p style="top:300px">中</p><p style="top:600px">乙</p><p style="top:1500px">下面</p>""", """postMessage({ talk: 'away' }, '*'); await wait(150); const began = performance.now(); postMessage({ talk: 'voice', on: true }, '*')
          await wait(1470); point('pointermove', 100, 640); document.documentElement.dispatchEvent(new PointerEvent('pointerleave')); await wait(50); out.push(['late', performance.now() - began > 1500]); point('pointermove', 100, 40); await wait(100); dispatchEvent(new Event('scroll')); await see('came back')""")
        self.assertEqual((at["late"], at["came back"][0]), ([True], "中"), at)
    def test_the_app_that_did_not_scroll_does_not_hold_the_frame(self):
        """Found by the review: a passage in view is not scrolled to, and still their own scrolling had begun from nothing again."""
        at = self.tapped(self.LINES, """await tap('段5', 'tapped'); await roll(150, 'they a little', 200); postMessage({ talk: 'marks', ids: [], at: __talk.name(its('段6')) }, '*'); await see('the app shows', 100); out.push(['stays', scrollY]); await roll(300, 'they go on', 200)""")
        self.assertEqual({k: v[0] for k, v in at.items() if k != "they go on"}, {"tapped": "段5", "they a little": "段5", "the app shows": "段5", "stays": 150}); self.assertNotEqual(at["they go on"][0], "段5", at)
    def test_they_scroll_on_right_after_the_app_led_them(self):
        """For a second and a half it had counted as the scrolling of the app, and the frame stayed on what they had left."""
        at = self.tapped(self.LINES, """await tap('段7', 'tapped'); postMessage({ talk: 'marks', ids: [], at: __talk.name(its('段9')) }, '*'); await see('the app leads', 100); out.push(['by', scrollY > innerHeight / 4]); await roll(scrollY + 60, 'they a little', 200); await roll(Math.max(0, scrollY - 320), 'they far', 200)""")
        self.assertEqual({k: v[0] for k, v in at.items()}, {"tapped": "段7", "the app leads": "段7", "by": True, "they a little": "段7", "they far": "段6"})
    def test_a_passage_they_can_see_does_not_move(self):
        """The page had always scrolled it to the middle, and the next click hit the row beside the one they meant."""
        at = self.tapped("<header style='position:fixed;top:0;width:100%;height:50px;background:#ccc'></header>" + self.LINES, """const lead = async (t, y) => { scrollTo({ top: y, behavior: 'instant' }); await wait(50); const was = scrollY; postMessage({ talk: 'marks', ids: [], at: __talk.name(its(t)) }, '*'); await wait(50); const r = its(t).getBoundingClientRect(); out.push([t + ' ' + y, scrollY - was, Math.round(r.top + r.height / 2 - innerHeight / 2)]) }
          for (const [t, y] of [['段2', 0], ['段7', 100], ['段10', 1000], ['段10', 950], ['段8', 50], ['段20', 0]]) await lead(t, y)""")
        still = [k for k, (moved, _) in at.items() if not moved]; self.assertEqual(still, ["段2 0", "段7 100", "段10 950"]); self.assertEqual([v[1] for k, v in at.items() if k not in still], [0] * 3, at)          # one that is cut, below, above or by a header that stays, goes to the middle as before
    def test_a_mouse_lets_go_only_where_it_rests_on_another_block(self):
        at = self.tapped("""<style>p{position:absolute;left:0;width:500px;height:80px;margin:0}</style><p style="top:0">甲</p><p style="top:200px">乙</p>""", """point('pointermove', 100, 40); await tap('甲', 'tapped'); await voice(true, 'speaks'); await voice(false, 'pauses')
          point('pointermove', 700, 260); await see('on empty ground'); point('pointermove', 100, 240); await wait(200); await voice(true, 'speaks before it rests', 900); await voice(false, 'pauses there')""")
        self.assertEqual({k: v[:2] for k, v in at.items()}, {"tapped": ["甲", False], "speaks": ["甲", True], "pauses": ["甲", False], "on empty ground": ["甲", False], "speaks before it rests": ["甲", True], "pauses there": ["乙", False]})
    def test_a_frame_with_the_number_of_a_timer_takes_nothing_away(self):
        """The mouse was followed no more until the next tap, when the picture just drawn had the number of the timer that waited to look."""
        got = walk("""const real = window.setTimeout; let n = 0; window.requestAnimationFrame = f => { real(f, 16); return n }; window.setTimeout = (f, ms) => { const i = real(f, ms); if (ms === 120) n = i; return i }
          postMessage({ talk: 'aim', on: true }, '*'); await wait(30); point('pointermove', x, y); await note('right'); point('pointermove', 100, y); await note('left')""")
        self.assertEqual([tied for _, tied, *_ in got], ["左一", "右一", "左一"])
    def test_a_finger_changes_nothing(self):
        got = walk("""point('pointermove', x, y, 'touch'); await note('finger'); point('pointermove', x, y); await note('mouse'); point('pointerdown', x, y, 'touch'); await note('finger after a mouse')""")
        self.assertEqual([(tied, framed) for _, tied, framed, *_ in got], [("左一", ["左一"]), ("左一", ["左一"]), ("右一", ["右一"]), ("左一", ["左一"])])
    def test_the_report_stays_as_it_was_sent(self):
        """Before, while and after they talk, after a tap and with marks: letter by letter the same. The marks follow when the page moves, and the frame goes when it is over."""
        got = walk("""const id = t => __talk.name(__talk.all().find(e => e.innerText === t)); point('pointermove', x, y); await note('talks'); document.elementFromPoint(x, y).click(); await wait(500); await note('tapped')
          postMessage({ talk: 'marks', ids: [id('右一')] }, '*'); await note('marked'); postMessage({ talk: 'marks', ids: [id('右一'), id('左一')] }, '*'); await note('one more'); scrollTo(0, 40); dispatchEvent(new Event('scroll')); await note('scrolled')
          postMessage({ talk: 'aim', on: false }, '*'); await note('stopped'); postMessage({ talk: 'marks', ids: [] }, '*'); await note('sent')""")
        self.assertTrue(all(same for *_, same, _ in got), got); at = {what: (framed, said) for what, _, framed, _, said in got}
        self.assertEqual((at["talks"], at["marked"][1], at["one more"][1], at["scrolled"][1]), ((["右一"], []), ["右一"], ["右一", "左一"], ["右一", "左一"])); self.assertEqual((at["stopped"], at["sent"]), (([], ["右一", "左一"]), ([], [])))
    COVERED = """<!doctype html><meta charset="utf-8"><style>body{margin:0;height:3000px}p{margin:0 20px 20px;height:100px}header{position:fixed;top:0;left:0;right:0;height:56px;background:#222;z-index:2}.pad{height:20px}figure{float:right;width:70%;height:60px;margin:0;background:#ccc}dialog{margin:0;left:0;top:300px;width:100%;height:200px;border:0;padding:0;box-sizing:border-box}</style>
<header>页眉</header><div class="pad"></div><p>第一段</p><p>第二段</p><p>第三段</p><figure></figure><p>有图的一段</p><p>数到 <b>0</b></p><dialog>弹窗</dialog>"""
    def places(self, steps):
        """What the report says of its blocks: {first words: [top, bottom]}. id(words) names a block as it is called now."""
        return shown("<script>" + (REPO / "web/probe.js").read_text() + "</script>" + self.COVERED + """<script>addEventListener('load', async () => { const out = {}, wait = ms => new Promise(f => setTimeout(f, ms)); let stood, asked = [], all = []; addEventListener('message', e => { if (e.data.type === 'where') all.push(stood = e.data) })
          const id = t => __talk.name(__talk.all().find(e => e.innerText.startsWith(t))), mark = (...ts) => { asked = ts; postMessage({ talk: 'marks', ids: ts.map(id) }, '*') }, at = () => Object.fromEntries(stood.said.map(([b, row, of]) => [asked[of[0]], [b[1], b[1] + b[3]]])), real = t => { const r = __talk.all().find(e => e.innerText.startsWith(t)).getBoundingClientRect(); return [r.top, r.bottom] }
          await wait(300); %s
          const p = document.createElement('pre'); p.id = 'out'; p.textContent = JSON.stringify(out); document.body.replaceChildren(p) })</script>""" % steps, "800,700")
    def test_what_lies_over_a_block_is_not_marked(self):
        r = self.places("""mark('第一段', '第二段', '第三段', '有图'); await wait(300); out.first = at(); out.real = real('第一段'); scrollTo(0, 100); dispatchEvent(new Event('scroll')); await wait(300); out.under = at(); scrollTo(0, 0); document.querySelector('dialog').show(); dispatchEvent(new Event('scroll')); await wait(400); out.dialog = at()
          document.querySelector('dialog').close(); document.querySelector('dialog').showModal(); dispatchEvent(new Event('scroll')); await wait(400); out.modal = at(); document.querySelector('dialog').close(); dispatchEvent(new Event('scroll')); await wait(400); out.again = at()""")
        self.assertEqual(r["real"], [20, 120]); self.assertEqual(r["first"], {"第一段": [56, 120], "第二段": [140, 240], "第三段": [260, 360], "有图": [380, 480]}); self.assertEqual(r["under"], {"第二段": [56, 140], "第三段": [160, 260], "有图": [280, 380]})
        self.assertEqual(r["dialog"], {"第一段": [56, 120], "第二段": [140, 240], "第三段": [260, 300]}); self.assertEqual(r["modal"], {}); self.assertEqual(r["again"], r["first"])
    def test_a_letter_finds_its_block_by_where_it_stood_and_what_it_said(self):
        """A letter keeps the path and the words of a block, not its name. What is not surely the same gets no ground: rather none than a wrong one."""
        got = walk("""const mark = async (what, ids, at) => { postMessage({ talk: 'marks', ids, at }, '*'); await note(what) }, path = '.two>div:nth-child(2)>p:nth-child(4)'; await mark('both', [{ path, text: '右四' }], { path, text: '右四' }); const y1 = scrollY; out.push(['moved', y1 > 300])
          await mark('moved since', [{ path: '.two>p', text: '左三' }]); await mark('other words', [{ path, text: '从前的话' }, { path: '((', text: '没有' }, null]); document.querySelector('p').textContent = '右五'; await mark('twice there', [{ path: '.gone', text: '右五' }])""")
        self.assertEqual({x[0]: x[4] if len(x) > 2 else x[1] for x in got if x[0] != "start"}, {"both": ["右四"], "moved": True, "moved since": ["左三"], "other words": [], "twice there": []})
    def test_a_block_keeps_its_ground_when_its_text_changes(self):
        r = self.places("""mark('数到', '第三段'); await wait(300); out.first = Object.keys(at()).length; const was = id('数到'); for (const n of [1, 2]) { document.querySelector('b').textContent = n; await wait(500) }; out.renamed = id('数到') !== was; out.later = stood.said.map(([b]) => b[1]).sort(); out.real = [real('第三段')[0], real('数到')[0]].sort()
          postMessage({ talk: 'marks', ids: [was, id('第三段'), id('数到')] }, '*'); await wait(300); out.twice = stood.said.length; document.querySelector('b').closest('p').remove(); await wait(500); out.removed = stood.said.length""")
        self.assertEqual((r["first"], r["renamed"], r["later"], r["twice"], r["removed"]), (2, True, r["real"], 2, 1))
    def test_the_place_that_is_asked_for_is_named_with_its_box(self):
        r = self.places("""postMessage({ talk: 'marks', ids: [], at: id('有图') }, '*'); await wait(300); out.now = stood.now && [stood.now[1], stood.now[1] + stood.now[3]]; out.real = real('有图'); out.said = stood.said.length; await wait(1900); out.gone = stood.now""")
        self.assertEqual((r["now"], r["said"], r["gone"]), (r["real"], 0, None))
