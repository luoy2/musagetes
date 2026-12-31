"""The picture of a block that something was said about, made in a real browser from the report itself. Needs Chrome or Chromium. Run in test/ with ../.venv/bin/python -m unittest test_clip"""
import re, struct, sys, tempfile, unittest, zlib
from pathlib import Path
from here import REPO
from unittest import mock
import client
from test_probe import CHROME, shown
PAGE = """<!doctype html><meta charset="utf-8"><style>body{margin:0;background:#fff}.dark{background:rgb(9,9,9);color:#fff}.mark::before{content:"甲 ";color:red}.bar{fill:rgb(1,2,3)}td,th{width:300px}</style>
<div class="dark"><h1 class="mark" onclick="evil()">标题</h1></div><svg viewBox="0 0 300 100"><rect class="bar" width="50" height="80"/><text x="9" y="90">图</text><image href="https://example.com/a.png"/></svg>
<table><tr><th>栏目</th><th>字数</th></tr><tr><td>来信</td><td>510</td></tr></table><figure style="background-image:url(https://example.com/b.png)"><script>evil</script><img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" width="40" height="40" alt="小图">说明<a href="https://example.com/c">链接</a></figure>
<p id="same">第一段</p><p>第二段</p><input type="password" value="geheim"><ol start="4"><li>四</li><li>五</li></ol>%s"""
STEPS = """<script>addEventListener('load', async () => {
  const out = {}, got = {}; let drawn; const write = XMLSerializer.prototype.serializeToString, send = postMessage; XMLSerializer.prototype.serializeToString = function (x) { return drawn = write.call(this, x) }; window.postMessage = (m, to) => send(m.type === 'clip' && m.png ? { ...m, svg: drawn } : m, to); addEventListener('message', e => { if (e.data.type === 'clip') got[e.data.text] = e.data }); const wait = ms => new Promise(f => setTimeout(f, ms)); await wait(400); let come = 0; addEventListener('message', e => { if (e.data.type === 'clip') come++ })
  // Chrome's quick clock does not wait for what other threads do.
  HTMLImageElement.prototype.decode = function () { return new Promise((f, no) => { if (this.complete && this.naturalWidth) f(); else { this.onload = f; this.onerror = no } }) }
  HTMLCanvasElement.prototype.toBlob = function (f) { const b = Uint8Array.from(atob(this.toDataURL().split(',')[1]), c => c.charCodeAt()).buffer; f({ arrayBuffer: () => b }) }
  const answers = async (n, go) => { const to = come + n; go(); for (let i = 0; i < 3000 && come < to; i++) await wait(20) }
  const page = () => document.documentElement.outerHTML, ask = async of => { await answers(of.length, () => postMessage({ talk: 'clip', of }, '*')) }, id = s => __talk.name(document.querySelector(s))
  const inside = async x => { const d = new DataView(x.png); return d.getUint32(0) === 0x89504e47 && d.getUint32(16) === x.w * 2 && d.getUint32(20) === x.h * 2 }
  %s
  const p = document.createElement('pre'); p.id = 'out'; p.textContent = JSON.stringify(out); document.body.replaceChildren(p)
})</script>"""
def clip(steps, more=""):
    scripts = "".join("<script>" + (REPO / "web" / f).read_text() + "</script>" for f in ("probe.js", "clip.js")); return shown(scripts + PAGE % more + STEPS % steps, "600,900", 100000)
class BrowserLaunch(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "darwin", "macOS login keychain")
    def test_the_account_home_is_only_for_the_browser(self):
        import chrome_launch, os, pwd
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, HOME=home, CFFIXED_USER_HOME=home):
            env = chrome_launch.environment("scratch")
            self.assertEqual(env["HOME"], pwd.getpwuid(os.getuid()).pw_dir)
            self.assertNotIn("CFFIXED_USER_HOME", env)
            self.assertEqual(env["MAC_CHROMIUM_TMPDIR"], "scratch")
            self.assertEqual((os.environ["HOME"], os.environ["CFFIXED_USER_HOME"]), (home, home))

    def test_only_an_absent_default_allows_a_temporary_browser_to_use_a_mock(self):
        import chrome_launch, subprocess
        missing = b"security: SecKeychainCopyDefault: A default keychain could not be found."
        with mock.patch.object(chrome_launch.sys, "platform", "darwin"), mock.patch.object(subprocess, "run") as run:
            for code, out, err, expected in [(0, b"login", b"", []), (1, b"", missing, ["--use-mock-keychain"])]:
                run.return_value = subprocess.CompletedProcess([], code, out, err)
                self.assertEqual(chrome_launch.test_switches({}), expected)
                ignored = chrome_launch.chromium_options()["ignore_default_args"]
                self.assertEqual("--use-mock-keychain" in ignored, not expected)
                self.assertIn("--password-store=basic", ignored)
            for err in [b"permission denied", b"interaction not allowed", b""]:
                run.return_value = subprocess.CompletedProcess([], 1, b"", err)
                with self.assertRaises(RuntimeError): chrome_launch.test_switches({})

            run.side_effect = subprocess.TimeoutExpired("security", 5)
            with self.assertRaises(subprocess.TimeoutExpired): chrome_launch.test_switches({})

    def test_a_failed_driver_leaves_its_profile_where_the_test_cleans_up(self):
        import chrome_launch, contextlib, os
        before = os.environ.get("TMPDIR")
        seen = []
        def start():
            folder = Path(os.environ["TMPDIR"])
            seen.append(folder)
            (folder / "profile").mkdir()
            raise TimeoutError
        driver = mock.Mock()
        driver.return_value.start.side_effect = start
        with contextlib.ExitStack() as stack, mock.patch.object(unittest, "enterModuleContext", stack.enter_context), mock.patch.object(sys, "platform", "darwin"):
            with self.assertRaises(TimeoutError): chrome_launch.test_driver(driver)
            self.assertEqual(os.environ.get("TMPDIR"), before)
            self.assertTrue((seen[0] / "profile").is_dir())
        self.assertFalse(seen[0].exists())

    def check_launch(self, call, parent):
        import os, pwd
        env = call.kwargs["env"]
        self.assertEqual(os.environ["HOME"], parent)
        if sys.platform == "darwin":
            self.assertEqual(env["HOME"], pwd.getpwuid(os.getuid()).pw_dir)
            self.assertNotIn("CFFIXED_USER_HOME", env)
        folder = Path(env["MAC_CHROMIUM_TMPDIR"])
        self.assertEqual([a for a in call.args[0] if a.startswith("--user-data-dir=")], [f"--user-data-dir={folder}/profile"])
        self.assertFalse(folder.exists())

    def test_disposable_profiles_are_removed_even_if_launch_fails(self):
        import chrome_launch, os, subprocess, test_probe
        class FailedLaunch(Exception): pass
        with (tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, HOME=home, CFFIXED_USER_HOME=home),
              mock.patch.object(test_probe, "CHROME", sys.executable),
              mock.patch.object(chrome_launch, "test_switches", return_value=["--use-mock-keychain"]),
              mock.patch.object(subprocess, "Popen", side_effect=FailedLaunch) as launch):
            with self.assertRaises(FailedLaunch): shown("<p>test", "800,600")
            self.check_launch(launch.call_args, home)
            self.assertIn("--use-mock-keychain", launch.call_args.args[0])

    def test_real_reports_never_use_the_test_fallback(self):
        import chrome_launch, os, subprocess
        with (tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, HOME=d, CFFIXED_USER_HOME=d, MUSAGETES_TEST_HEADLESS="1"),
              mock.patch.object(chrome_launch, "headless_shell", return_value=sys.executable),
              mock.patch.object(client, "ROOT", Path(d)), mock.patch.object(client, "call", return_value=b"<p>test"),
              mock.patch.object(client, "CHROMES", (sys.executable,)), mock.patch.object(chrome_launch, "test_switches") as fallback,
              mock.patch.object(subprocess, "Popen", side_effect=InterruptedError) as launch):
            with self.assertRaises(InterruptedError): client.pictures({"id": "test", "items": [{"block": {"path": "p"}}]}, [{"what": "report", "url": "/x"}])
            fallback.assert_not_called()
            self.assertNotIn("--use-mock-keychain", launch.call_args.args[0])
            self.check_launch(launch.call_args, d)

@unittest.skipUnless(CHROME, "no browser")
class Clip(unittest.TestCase):
    def test_every_kind_of_block_as_it_looks_and_the_report_stays_as_it_is(self):
        r = clip("""const before = page(); await ask(['h1', 'svg', 'tr:nth-of-type(2)', 'figure', 'li:nth-of-type(2)'].map(s => ({ id: id(s), text: s }))); out.same = page() === before
          out.svg = Object.values(got).map(x => x.svg); out.good = []; for (const x of Object.values(got)) out.good.push(await inside(x)); out.whole = Object.values(got).map(x => x.whole)""")
        self.assertTrue(r["same"]); self.assertEqual(r["good"], [True] * 5); h1, chart, row, figure, li = r["svg"]; self.assertEqual(r["whole"], [False, True, True, True, False])
        self.assertIn("background-color:rgb(9, 9, 9)", h1); self.assertIn("甲", h1); self.assertIn("fill:rgb(1, 2, 3)", chart); self.assertTrue("栏目" in row and "510" in row, row[:200]); self.assertIn("data:image/gif", figure); self.assertIn('value="5"', li)
        for s in r["svg"]: self.assertIsNone(re.search(r"<script|onclick|example\.com|geheim|evil", s))                      # nothing runs in it, nothing is fetched by it
    def test_a_picture_says_what_the_page_says(self):
        r = clip("""const of = ['#hero', '#pale', '#ring', '#shared', '#below', '#box', '#number', '#hidden'].map(path => ({ path, text: (e => e.innerText || e.textContent)(document.querySelector(path)).replace(/\\s+/g, ' ').trim() })); await ask(of); out.svg = Object.fromEntries(of.map(x => [x.path, got[x.text].svg || null]))
          out.good = []; for (const x of Object.values(got)) if (x.png) out.good.push(await inside(x))""", '''<style>#ring circle{transform:rotate(-90deg);transform-origin:50% 50%}#number::before{content:counter(n) "."}</style><div style="background:linear-gradient(90deg,rgb(1,1,1),rgb(2,2,2))"><h2 id="hero" style="color:#fff">渐变</h2></div>
          <div style="background:rgb(3,3,3)"><div style="background:rgba(255,255,255,.06)"><p id="pale">半透明</p></div></div><svg id="ring" viewBox="0 0 9 9" width="90"><circle cx="4" cy="4" r="3"/><text>环</text></svg><svg width="0" height="0"><defs><linearGradient id="gr"><stop offset="0" stop-color="rgb(4,4,4)"/></linearGradient><symbol id="star"><path d="M0 0h9"/></symbol></defs></svg>
          <svg id="shared" width="90" height="90"><rect width="50" height="50" fill="url(#gr)"/><use href="#star"/><text y="80">共用</text></svg><table><tr><th>地区</th><th>产品</th></tr><tr><td rowspan="2">华东</td><td>甲款</td></tr><tr id="below"><td>乙款</td></tr></table>
          <p id="box" style="border:2px solid;padding:18px;width:100px;background:rgb(5,5,5)">框</p><p id="number">编号</p><div style="opacity:0"><p id="hidden">还没出现</p></div>'''); s = r["svg"]
        self.assertIn("linear-gradient", s["#hero"]); self.assertTrue(s["#pale"].index("rgb(3, 3, 3)") < s["#pale"].index("0.06")); self.assertRegex(s["#ring"], r"transform:matrix[^\"]*transform-origin"); self.assertTrue('id="gr"' in s["#shared"] and 'id="star"' in s["#shared"] and "rgb(4, 4, 4)" in s["#shared"])
        self.assertTrue(s["#below"].index("地区") < s["#below"].index("华东") < s["#below"].index("乙款") and "甲款" not in s["#below"]); self.assertTrue(all(x in s["#box"] for x in ("box-sizing: border-box", "width: 140px", "height: 62px"))); self.assertEqual(s["#box"].count("rgb(5, 5, 5)"), 1); self.assertNotIn("counter", s["#number"]); self.assertIsNone(s["#hidden"]); self.assertEqual(r["good"], [True] * 7)
    def test_a_page_nobody_sees_is_drawn_as_it_is_once_it_has_come_into_view(self):
        r = clip("""await answers(2, () => postMessage({ talk: 'clip', unseen: true, of: [{ path: '#late', text: '慢慢出现' }, { path: '#bar', text: '九成' }] }, '*')); out.svg = [got['慢慢出现'].svg, got['九成'].svg]""", '''<style>#late{opacity:0;transition:opacity 9s}#late.in{opacity:1}#bar i{display:block;height:9px;width:90px;animation:grow 60s both}@keyframes grow{from{width:0}}</style><div style="height:3000px"></div><p id="late">慢慢出现</p><p id="bar">九成<i></i></p>
          <script>setInterval(() => { const e = document.querySelector('#late'); if (e?.getBoundingClientRect().top < innerHeight) e.classList.add('in') }, 20)</script>''')
        self.assertTrue(r["svg"][0]); self.assertIn("width:90px", r["svg"][1])
    def test_blocks_with_the_same_words_are_told_apart_by_their_place(self):
        r = clip("""const seen = []; addEventListener('message', e => { if (e.data.type === 'clip') seen.push([e.data.path, e.data.svg && (e.data.svg.match(/rgb\\(\\d, 0, 0\\)/) || [])[0]]) })
          await ask(['#x', '#y', '#gone'].map(path => ({ path, text: '一样的话' }))); out.seen = seen""", '<p id="x" style="color:rgb(1,0,0)">一样的话</p><p id="y" style="color:rgb(2,0,0)">一样的话</p>')
        self.assertEqual(r["seen"], [["#x", "rgb(1, 0, 0)"], ["#y", "rgb(2, 0, 0)"], ["#gone", None]])                     # rather none than the wrong one
    def test_after_the_page_was_opened_again_a_block_is_found_by_its_place_and_its_words(self):
        r = clip("""await ask([{ path: 'p:nth-of-type(2)', text: '第二段' }, { path: 'p:nth-of-type(1)', text: '第二段 ' }, { path: '#same', text: '四' }, { path: 'p:nth-of-type(1)', text: '早就删掉的' }]); out.at = Object.fromEntries(Object.entries(got).map(([k, x]) => [k, x.svg ? [x.id === id('p:nth-of-type(2)') || x.id === id('li'), x.svg.includes(k)] : null]))""")
        self.assertEqual((r["at"]["第二段"], r["at"]["四"], r["at"]["早就删掉的"]), ([True, True], [True, True], None))              # the words decide, not the place
    def test_a_field_looks_as_the_page_made_it(self):
        r = clip("""await ask([{ path: '#find', text: '搜索框' }]); out.svg = got['搜索框'].svg""", '<style>#find input{appearance:none;border:0;background:none;padding:0}</style><label id="find">搜索框<input placeholder="搜索"></label>')
        field = re.search(r"<input[^>]*>", r["svg"])[0]; self.assertIn("background-color:rgba(0, 0, 0, 0)", field); self.assertIn("border-top-width:0px", field); self.assertIn("padding-left:0px", field)       # left out, the browser would draw a frame of its own
    def test_a_picture_made_while_they_talk_is_the_block_as_it_was_sent(self):
        r = clip("""let on; addEventListener('message', m => { if (m.data.type === 'look') on = m.data.id });                 // it is told once, and that may be while the picture is drawn
          const e = document.querySelector('.round'), n = id('.round'), of = [{ id: n, text: '圆角的一块' }], bytes = () => new Uint8Array(got['圆角的一块'].png).join(); e.scrollIntoView(); await ask(of); const before = got['圆角的一块'].svg, points = bytes(); postMessage({ talk: 'aim', on: true }, '*'); e.dispatchEvent(new PointerEvent('pointermove', { clientX: e.getBoundingClientRect().left + 5, clientY: e.getBoundingClientRect().top + 5, pointerType: 'mouse', bubbles: true }))
          for (let i = 0; i < 100 && on !== n; i++) await wait(100); postMessage({ talk: 'marks', ids: [n] }, '*'); await ask(of); out.aimed = on === n; out.same = got['圆角的一块'].svg === before && bytes() === points && points.length > 99; out.round = before.includes('17px')""", '<style>.round{border-radius:17px;background:#eee;padding:9px;margin-bottom:900px}</style><p class="round">圆角的一块</p>')
        self.assertEqual((r["aimed"], r["same"], r["round"]), (True, True, True))
def dots(png):
    """The rows of an 8-bit PNG as bytes, and how many bytes a dot has."""
    b = Path(png).read_bytes(); w, h, _, kind = struct.unpack(">IIBB", b[16:26]); n = {2: 3, 6: 4}[kind]; i, z = 8, b""
    while i < len(b): size, name = struct.unpack(">I4s", b[i:i + 8]); z += b[i + 8:i + 8 + size] if name == b"IDAT" else b""; i += size + 12
    z = zlib.decompress(z); rows, up = [], bytes(w * n)
    for y in range(h):
        f, r = z[y * (w * n + 1)], bytearray(z[y * (w * n + 1) + 1:(y + 1) * (w * n + 1)])
        for x in range(len(r) if f else 0):
            a, u, c = r[x - n] if x >= n else 0, up[x], up[x - n] if x >= n else 0; q = a + u - c
            r[x] = r[x] + (a if f == 1 else u if f == 2 else (a + u) // 2 if f == 3 else min((abs(q - a), 0, a), (abs(q - u), 1, u), (abs(q - c), 2, c))[2]) & 255
        rows.append(up := bytes(r))
    return rows, n
@unittest.skipUnless(CHROME, "no browser")
class Snapshot(unittest.TestCase):
    """What the agent gets to see with a letter. For a day every block further down came out as a white page, and nothing noticed."""
    def drawn(self, css, colours, script=""):
        page = "<!doctype html><meta charset=utf-8><style>body{margin:0}p{margin:0;height:500px}" + css + f"</style><script>{script}</script><main>" + "".join(f'<p style="background:rgb{c}">{i}</p>' for i, c in enumerate(colours)) + "</main>"
        m = {"id": "x", "items": [{"block": {"path": f"main > p:nth-of-type({i + 1})"}} for i in range(len(colours))]}
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(client.os.environ, MUSAGETES_TEST_HEADLESS="1"), mock.patch.object(client, "ROOT", Path(t)), mock.patch.object(client, "call", lambda url: page.encode()):
            client.pictures(m, [{"what": "report", "url": "/x"}]); out = []
            for i in m["items"]: rows, n = dots(i["picture"]); out.append({tuple(r[x * n:x * n + 3]) for r in rows[::20] for x in range(5, len(r) // n, 60)})
        return out
    def test_the_block_is_in_its_picture_and_marked_wherever_it_stands_in_the_report(self):
        colours = [(20, 60, 200), (20, 200, 60), (200, 200, 20), (120, 20, 200), (20, 180, 180)]
        names = "const scrollTo = () => { throw Error() }, innerHeight = 'x', setTimeout = 0, e = 1, q = 2, r = 3, m = 4, b = 5, later = 6, tall = 7"
        for name, css in {"long": "", "its own names": "", "glides": "html{scroll-behavior:smooth}", "scrolls inside": "html,body{height:100%;overflow:hidden}main{height:100%;overflow:auto}"}.items():
            for i, seen in enumerate(self.drawn(css, colours, names if name == "its own names" else "")):
                marked = [round(a * .85 + b * .15) for a, b in zip(colours[i], (232, 72, 45))]
                with self.subTest(name, block=i): self.assertTrue(any(all(abs(a - b) < 4 for a, b in zip(marked, c)) for c in seen), (marked, seen))
    @unittest.skipUnless(sys.platform == "darwin", "only macOS refuses there")
    def test_a_browser_whose_last_part_is_only_just_gone_still_leaves_its_picture(self):
        code = """#!/usr/bin/env python3
import os, sys, time
r, w = os.pipe()
if os.fork(): os.read(r, 1); os._exit(0)
z = os.fork()
if not z: os._exit(0)
os.setpgid(0, 0); time.sleep(.3); open([a for a in sys.argv if a.startswith("--screenshot=")][0][13:], "w").write("x"); os.write(w, b"1"); time.sleep(3)
"""
        with tempfile.TemporaryDirectory() as t, mock.patch.object(client, "ROOT", Path(t)), mock.patch.object(client, "CHROMES", (t + "/chrome",)), mock.patch.object(client, "call", lambda url: b"<p>x"):
            Path(t, "chrome").write_text(code); Path(t, "chrome").chmod(0o700); m = {"id": "x", "items": [{"block": {"path": "p"}}]}; client.pictures(m, [{"what": "report", "url": "/x"}]); self.assertTrue(Path(m["items"][0]["picture"]).exists())
