"""What the report says about itself, in a real browser: which block the words are tied to, and which one has the frame. Needs Chrome or Chromium. Run with .venv/bin/python -m unittest test_probe"""
import html, json, os, re, shutil, signal, subprocess, tempfile, time, unittest
from pathlib import Path
CHROME = next((c for c in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium", "google-chrome", "chromium", "chromium-browser") if shutil.which(c)), None)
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
def shown(page, size, budget=9000):
    """What a page wrote about itself into <pre id="out">, once it is through."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        f = Path(t) / "page.html"; f.write_text(page)
        with open(f"{t}/out", "w") as o: p = subprocess.Popen([shutil.which(CHROME), "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={t}/profile", f"--window-size={size}", f"--virtual-time-budget={budget}", "--dump-dom", f.as_uri()], stdout=o, stderr=subprocess.DEVNULL, start_new_session=True, env={**os.environ, "MAC_CHROMIUM_TMPDIR": t})           # killed, it leaves its own temporary folders behind: in here they go with the rest
        end = time.time() + 60; out = ""
        try:
            while "</html>" not in out and time.time() < end: time.sleep(.2); out = Path(t, "out").read_text()
        finally:
            try: os.killpg(p.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError): pass                      # it has ended already
            p.wait()
    m = re.search(r'<pre id="out"[^>]*>(.*?)</pre>', out, re.S); return json.loads(html.unescape(m[1]))
def walk(steps, size="1200,800"):
    """[what was done, the block the words are tied to now, the blocks with a frame]"""
    return shown("<script>" + (Path(__file__).resolve().parent / "probe.js").read_text() + "</script>" + PAGE + STEPS % steps, size)
@unittest.skipUnless(CHROME, "no browser")
class Aim(unittest.TestCase):
    def test_a_report_may_use_any_name_for_its_own(self):
        """A report whose script had a `parent` of its own was never circled, and nothing said over it had a place."""
        names = "parent performance CSS setTimeout clearTimeout requestAnimationFrame cancelAnimationFrame getComputedStyle addEventListener scrollBy innerWidth innerHeight scrollY".split(); steps = "point('pointermove', x, y); await note('right')"
        own = "<script>" + "".join(f"const {n} = null;" for n in names) + "</script>"; plain = STEPS.replace("<script>", "<script>{const [addEventListener, setTimeout, innerWidth, innerHeight] = [window.addEventListener.bind(window), window.setTimeout.bind(window), window.innerWidth, window.innerHeight];").replace("</script>", "}</script>")
        got = shown("<script>" + (Path(__file__).resolve().parent / "probe.js").read_text() + "</script>" + own + PAGE + plain % steps, "1200,800"); self.assertEqual(got, walk(steps)); self.assertEqual(got[-1][2], ["右一"])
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
        got = shown("<script>" + (Path(__file__).resolve().parent / "probe.js").read_text() + "</script>" + PAGE + STEPS % """const log = []; addEventListener('message', e => { if (['hold', 'free'].includes(e.data.type)) log.push([e.data.type, words[e.data.id] || null, e.data.at]) })
          const id = t => __talk.name(__talk.all().find(e => e.innerText === t)), voice = on => postMessage({ talk: 'voice', on }, '*'), see = async (what, ms = 400) => { await wait(ms); const of = b => b && __talk.all().filter(e => near(e, b)).map(e => e.innerText)[0]; out.push([what, of(stood.aim?.[1]) || null, stood.live, page() === asSent, log.splice(0).map(x => x.slice(0, 2))]) }; out.length = 0
          point('pointermove', x, y); await see('listens'); voice(true); await see('speaks', 40); point('pointermove', 100, 450); await see('the mouse goes on'); scrollTo(0, 200); dispatchEvent(new Event('scroll')); await see('scrolls'); document.elementFromPoint(x, 500).click(); await see('taps another'); voice(false); await see('pauses')
          voice(true); await see('speaks again'); voice(false); await wait(100); const t = Date.now(); point('pointermove', x, 150); voice(true); await wait(30); point('pointermove', x, 500); await see('the mouse was on its way', 300); scrollTo(0, 1200); dispatchEvent(new Event('scroll')); await see('far away'); voice(false); await see('is free there')
          voice(true); await wait(50); postMessage({ talk: 'aim', on: false }, '*'); await see('stopped'); voice(true); await see('too late')""", "1200,800")
        self.assertTrue(all(x[3] for x in got)); at = {x[0]: (x[1], x[2], x[4]) for x in got}
        self.assertEqual([at[k] for k in ("listens", "speaks", "the mouse goes on", "scrolls")], [("右一", False, []), ("右一", True, [["hold", "右一"]]), ("右一", True, []), ("右一", True, [])])
        self.assertEqual([at[k] for k in ("taps another", "pauses", "speaks again")], [("右三", True, [["hold", "右三"]]), ("左三", False, [["free", None]]), ("左三", True, [["hold", "左三"]])], got)
        frame, live, log = at["the mouse was on its way"]; self.assertEqual((frame, live, log[-1]), ("右三", True, ["hold", "右三"]))                      # it comes to rest first
        self.assertEqual((at["far away"][1], at["is free there"][1], at["stopped"][:2], at["too late"]), (True, False, (None, False), (None, False, [])), got)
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
        return shown("<script>" + (Path(__file__).resolve().parent / "probe.js").read_text() + "</script>" + self.COVERED + """<script>addEventListener('load', async () => { const out = {}, wait = ms => new Promise(f => setTimeout(f, ms)); let stood, asked = [], all = []; addEventListener('message', e => { if (e.data.type === 'where') all.push(stood = e.data) })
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
