#!/usr/bin/env node
// What a page tells PostHog, without a browser and without a network: the real package, in a window that is played, tells a fetch that only writes down. Run with node test/check_posthog.mjs
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { execFile, execFileSync } from 'node:child_process'
import fs from 'node:fs'
import { registerHooks } from 'node:module'
import os from 'node:os'
import { pathToFileURL } from 'node:url'
import vm from 'node:vm'
import { gunzipSync } from 'node:zlib'
const at = f => pathToFileURL(`${process.env.BUILT}/posthog/${f}`), KEY = 'phc_dummy', TO = 'https://posthog.example', APP = 'https://app.example'
// sha384 of the files as posthog-js 1.467.13 names them in its dist/integrity.json: nobody changed them here
const SAME = { 'module.slim.no-external.js': 'GAsPmkim4JHOAbL3Ee3hHVvATcFVltqDKyzODGbIP1XyDowostYJphFsEIPTlWfn', 'extension-bundles.js': '8gp7fN9ZbLglAOb1/kMdk4fi25MOqX+CBw9P81m/E7o+gNLZ3zzTvoBqJ/794SLb', 'posthog-recorder.js': 'l/wJfEE3e/RNfvWLB9PVOJnfHp2UxyswgTvHNAU3J1hQI0sWQN3SudMlBYZ/LL6D' }
const FIELDS = ['token', 'distinct_id', '$session_id', '$window_id', '$insert_id', '$time', '$lib', '$lib_version', '$process_person_profile', '$snapshot_bytes', '$snapshot_data', '$geoip_disable']

// What a recorder could see of the app, with a made-up word wherever a word can stand
const W = 'Quittenbrot', ID = '3f9d2c7b81e04a55', LABELS = ['aria-label', 'title', 'alt', 'placeholder', 'href', 'src', 'srcset', 'value', 'data-act', 'data-anything', 'content', 'rr_src', 'rr_dataURL', 'aria-description', 'name', 'for', 'xlink:href', 'onclick', 'made-up-tomorrow']
const el = (tagName, attributes, ...childNodes) => ({ type: 2, tagName, attributes, childNodes, id: 1 }), text = t => ({ type: 3, textContent: t, id: 2 })
// A style with a word in every place where one can stand. What is behind the variable that is not ours goes with it
const SHEET = `.row{color:red}/* ${W} "${W}' */.row::after{content:"${W} \\" ${W}"}.a{background:url(https://api.example/${ID})}.b{background:url( "${W})" )}.c{color:var(--fg)}.d{--name:${W};left:0}.e{font-family:${W}}`, SHEETED = '.row{color:red} .row::after{content:""}._{background:none}._{background:none}._{color:var(--fg)}._{'
const TREE = { initialOffset: { top: 0, left: 0 }, node: { type: 0, id: 3, childNodes: [{ type: 1, name: 'html', id: 4 }, el('html', { lang: W }, el('head', {}, el('title', {}, text(W + ' (2)')), el('style', { _cssText: SHEET }, { type: 3, isStyle: true, textContent: SHEET, id: 5 })),
  el('body', { class: 'wide', style: `width: 12px; background: url("https://api.example/${ID}"); --name: "${W}"; --line: ${W}; font-family: ${W}; /* ${W} */ --x: 3px` }, { type: 5, textContent: W, id: 6 }, el('button', { class: 'row', 'aria-pressed': 'true', 'aria-current': W, id: ID, ...Object.fromEntries(LABELS.map(k => [k, `${W} ${ID}`])) }, text(` ${W} 问题 `)), el('svg', { viewBox: '0 0 256 256', fill: W, stroke: `url(#${ID})`, 'clip-path': `url("${W}")`, 'stroke-width': W, transform: W, d: W, id: W }), el('iframe', { class: 'paper', rr_width: '390px', rr_height: '700px', rr_src: 'https://api.example/report/' + ID }))) ] } }
const MOVED = { source: 0, texts: [{ id: 2, value: W }], removes: [], adds: [{ parentId: 1, nextId: null, node: el('p', { title: W }, text(W)) }], attributes: [{ id: 1, attributes: { 'aria-label': W, class: 'row on', style: { width: '3px', left: false, height: ['4px', 'important'], top: W, 'background-image': [`url(${ID})`, 'important'], '--name': W, '--at': W, '--x': '2px' }, hidden: null, title: { made: W } } }, { id: 1, attributes: { style: `content:"${W}";top:1px`, _cssText: SHEET, fill: W, id: ID } }] }
// The rules that a page changes in a style while it is open
const RULES = [{ source: 8, id: 5, adds: [{ rule: SHEET, index: 0 }], replace: W }, { source: 13, id: 5, index: [0], set: { property: '--name', value: W } }, { source: 15, id: 4, styleIds: [1], styles: [{ styleId: 1, rules: [{ rule: SHEET }] }] }]
if (process.argv[2] === 'page') {                                               // one page, played: which one, the time zone
  let [, , , which, zone, film, then] = process.argv; const sent = [], kept = [], loaded = [], hears = {}, on = { addEventListener(t, f) { (hears[t] ||= []).push(f) }, removeEventListener() {}, dispatchEvent() {} }, happens = t => { for (const f of hears[t] || []) f({ type: t }) }
  const store = () => { const m = new Map(); return { getItem: k => m.get(k) ?? null, setItem: (k, v) => { kept.push(k); m.set(k, v) }, removeItem: k => m.delete(k) } }
  process.on('uncaughtException', e => { process.stderr.write(e.stack.slice(0, 900) + '\n'); process.exit(1) })                // by itself node would show the line, and the package is one line
  const define = (k, value) => Object.defineProperty(globalThis, k, { value, configurable: true, writable: true })
  let cookie = 0, options, who = 'anna', down = false, stopped = 0, gone = false, slow = null, gate = null; const asked = [], own = []; registerHooks({ load(url, context, next) { own.push(url.split('/').at(-1)); return next(url, context) } }); const read = async b => { b = b instanceof Blob ? Buffer.from(await b.arrayBuffer()) : Buffer.from(b || ''); return JSON.parse(b[0] === 31 ? gunzipSync(b) : b) }
  define('window', globalThis); define('onpagehide', null); define('self', globalThis); Object.assign(globalThis, on)
  define('location', new URL(which === 'home' ? 'https://example.test/?search=words#anchor' : APP + '/t/secret-number?search=words')); define('localStorage', store()); define('sessionStorage', store()); define('screen', { width: 1, height: 1 }); define('Element', class {})
  define('document', { ...on, location, referrer: 'https://before.example/secret', title: 'secret title', visibilityState: 'visible', get hidden() { return this.visibilityState === 'hidden' }, readyState: 'complete', get cookie() { return '' }, set cookie(v) { cookie++ }, createElement: n => { n === 'i' || loaded.push(n); return { setAttribute() {}, remove() {}, style: {} } }, querySelector: () => null, querySelectorAll: () => [], getElementsByTagName: () => [], documentElement: {}, body: { append() {} } }); define('innerWidth', 1); define('innerHeight', 1); define('getComputedStyle', () => ({ padding: '0px' }))
  define('navigator', { userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36', language: 'en', webdriver: false, onLine: true, sendBeacon: (to, b) => { sent.push([to, read(b), 'beacon', true]); return true } })
  define('fetch', async (to, o) => { if (String(to).startsWith('https://api.example/api/home')) return new Response('{"surveys": [], "docs": [], "done": {"entries": []}}', { headers: { 'X-Who': who } }); if (String(to).startsWith('https://api.example/')) { asked.push([String(to), o.credentials]); await slow; return new Response(film || '{}', { status: gone || (film ? 200 : 401), headers: { 'X-Who': who } }) } sent.push([String(to), read(o?.body), 'fetch', !down]); return new Response('{}', { status: down ? 500 : 200 }) })
  const Packs = CompressionStream; define('CompressionStream', class { constructor(kind) { const s = new Packs(kind); this.writable = s.writable; this.readable = s.readable.pipeThrough(new TransformStream({ flush: () => gate })) } })          // the package's own, held back while there is a gate
  const say = (type, data) => options.emit({ type, data, timestamp: Date.now() })
  const record = Object.assign(o => { options = o; say(4, { href: location.href, width: 1, height: 1 }); say(2, which === 'home' ? { node: { id: 1 }, initialOffset: {} } : TREE); return () => { stopped++ } }, { addCustomEvent: (tag, payload) => say(5, { tag, payload }), takeFullSnapshot() {}, mirror: { getId: () => 1, getNode: () => null }, freezePage() {} })
  let rrweb; define('__PosthogExtensions__', { get rrweb() { return rrweb }, set rrweb(v) { rrweb = { ...v, record } } })
  const zoned = Intl.DateTimeFormat.prototype.resolvedOptions; Intl.DateTimeFormat.prototype.resolvedOptions = function () { return { ...zoned.call(this), timeZone: zone || undefined } }
  const real = console.log; console.log = console.warn = console.error = () => {}
  if (which === 'home') { const { home } = await import(at('home.js')); home(KEY, TO, APP) } else { vm.runInThisContext(`const VERSION = '', SERVICE = 'https://api.example'\n${fs.readFileSync(new URL('../web/words.js', import.meta.url), 'utf8')}\n${process.env.BACKEND}`); const { app } = await import(at('app.js')); if (process.env.FIRST) { [who, film] = [process.env.FIRST, '{"film": true}']; await vm.runInThisContext('backend').load(); who = 'anna' } app(KEY, TO, vm.runInThisContext('backend')); process.env.FIRST || await vm.runInThisContext('backend').load() }          // the list, which says whose page it is
  await new Promise(f => setTimeout(f, 1500)); options && say(3, { source: 2, type: 2, id: 1, x: 5, y: 5 })
  if (which === 'app' && options) { say(3, MOVED); say(3, { source: 5, id: 9, text: W, isChecked: true }); say(3, { source: 9, id: 9, commands: [W] }); say(3, { source: 11, payload: [W] }); for (const r of RULES) say(3, r); say(6, { plugin: 'x', payload: W }) }
  if (process.env.CASE) {                                                        // one packet at a time: how it is held up, and what changes meanwhile
    const [how, change] = process.env.CASE.split(' '), backend = which === 'app' && vm.runInThisContext('backend'), rest = ms => new Promise(f => setTimeout(f, ms)), move = x => say(3, { source: 2, type: 2, id: 1, x, y: x }), ids = async l => (await Promise.all(l.map(x => x[1]))).flatMap(b => [].concat(b.batch || b).map(e => e.uuid))
    const seen = v => { document.visibilityState = v; happens('visibilitychange') }, hold = () => { let go; const p = new Promise(f => go = f); p.go = go; return p }, other = () => { if (change === 'person') who = 'berta'; if (change === 'zone') zone = 'Europe/Berlin'; if (change === 'lost') gone = 500 }
    await rest(2500); let out = {}, before = sent.length; const since = () => ids(sent.slice(before)), arrived = () => ids(sent.filter(x => x[3])), fails = async () => { before = sent.length; down = true; move(6); await rest(2600); out.failed = await since(); down = false }
    if (how === 'share') { who = 'berta'; gone = 404; await backend.file({ id: 'r', title: 't' }).catch(() => {}); who = 'anna'; gone = false; before = sent.length; move(6) }
    if (how === 'first') { gate = hold(); move(6); await rest(3000) }
    if (how === 'again') { await fails(); down = true; gate = hold(); await rest(5000) }          // it is being packed for the second time
    if (how === 'first' || how === 'again') { out.early = await since(); before = sent.length; other(); change === 'person' && await backend.questions('x').catch(() => {}); down = false; gate.go(); gate = null; move(9) }
    if (how === 'back') {                                                        // away, with one that did not arrive and one that never left; back, and the service takes its time to say whose page it is
      await fails(); before = sent.length; seen('hidden'); move(7); await rest(5500); other(); slow = hold(); seen('visible'); move(8); await rest(3000); out.unknown = await since(); before = sent.length; slow.go(); slow = null; if (change === 'lost') { await rest(9000); gone = false; seen('visible') }
    }
    await rest(6000); happens('pagehide'); await rest(200); real(JSON.stringify({ ...out, after: await since(), arrived: await arrived(), stopped })); process.exit()
  }
  if (then) {                                                                    // it was recorded until now, some of it is on its way, some waits, and some did not arrive: then the zone or the person is another one
    const backend = which === 'app' && vm.runInThisContext('backend'), rest = ms => new Promise(f => setTimeout(f, ms)); down = true; await rest(5500); const before = sent.length; say(3, { source: 2, type: 2, id: 1, x: 6, y: 6 })
    if (then === 'person') { who = 'berta'; await backend.questions('x').catch(() => {}) } else if (then !== 'same') zone = then === 'none' ? '' : then
    if (process.env.SEEN) happens('visibilitychange'); const closed = stopped; down = false; await rest(9000); who = 'anna'; if (then !== 'same') zone = 'Asia/Tokyo'; backend && await backend.questions('x').catch(() => {}); happens('visibilitychange'); say(3, { source: 2, type: 2, id: 1, x: 7, y: 7 }); happens('online'); await rest(4000); for (const t of ['beforeunload', 'pagehide']) happens(t); await rest(200)
    const uuids = async f => (await Promise.all(sent.filter(f).map(x => x[1]))).flatMap(b => [].concat(b.batch || b).map(e => e.uuid)); real(JSON.stringify({ before, lost: await uuids(x => !x[3]), arrived: await uuids(x => x[3]), after: (await Promise.all(sent.slice(before).map(async ([to, b]) => [to, await b]))), closed, stopped })); process.exit()
  }
  await new Promise(f => setTimeout(f, 300))
  if (which === 'home') for (const href of ['https://github.com/', APP + '/']) for (const f of hears.click) f({ type: 'click', isTrusted: true, target: { closest: () => ({ href }) } })
  const quick = sent.length; if (which === 'app' && !options) { real(JSON.stringify({ sent, asked, own })); process.exit() } await new Promise(f => setTimeout(f, 5000)); for (const f of hears.pagehide || hears.beforeunload || []) f({ type: 'pagehide' }); await new Promise(f => setTimeout(f, 200))
  const { emit, plugins, ...rest } = options || {}; real(JSON.stringify({ sent: await Promise.all(sent.map(async ([to, b, how]) => [to, await b, how])), quick, kept, cookie, loaded, asked, own, options: options && { ...rest, plugins: plugins?.length } })); process.exit()
}
// The scripts as they are built, and backend.js as it lies beside an app that is recorded: it alone knows whose page it is
process.env.BUILT = fs.mkdtempSync(os.tmpdir() + '/posthog-'); process.on('exit', () => fs.rmSync(process.env.BUILT, { recursive: true, force: true }))
const BACKEND = execFileSync('python3', ['-c', 'import front, sys; front.counted(front.Path(sys.argv[1])); sys.stdout.write((front.REPO / "web/backend.js").read_text().replace(front.OTHER, front.MAY))', process.env.BUILT], { cwd: import.meta.dirname + '/../server', encoding: 'utf8' })
const page = (which, zone, film = '', then = '', env = {}) => new Promise((done, no) => execFile(process.execPath, ['--no-warnings', import.meta.filename, 'page', which, zone, film, then], { timeout: 90000, maxBuffer: 1e8, env: { ...process.env, BACKEND, ...env } }, (e, out) => e ? no(e) : done(JSON.parse(out))))
const events = p => p.sent.flatMap(([to, b]) => [].concat(b.batch || b).map(e => ({ to, ...e })))
let n = 0; const check = (what, f) => { f(); n++ }
// Every page that is played, side by side: they mostly wait
const HOMES = ['Europe/Berlin', 'America/New_York'], NEVER = [['Asia/Tokyo', '{"film": false}', 1], ['Asia/Tokyo', '', 1], ['Asia/Tokyo', '{"film": "yes"}', 1], ['Atlantic/Madeira', '{"film": true}', 0], ['', '{"film": true}', 0], ['Asia/Tokyo', '{"film": true}', 1, 'berta']], TRUE = '{"film": true}'
const STOPS = ['app same', 'home same', ...['app person', 'app Europe/Berlin', 'app none', 'home Atlantic/Canary'].flatMap(x => [x, x + ' seen'])].map(x => x.split(' '))
const CASES = ['app share', ...['app', 'home'].flatMap(w => ['first', 'again'].flatMap(h => ['same', 'zone', ...(w === 'app' ? ['person'] : [])].map(c => `${w} ${h} ${c}`))), 'app back same', 'app back person', 'app back zone', 'app back lost'].map(x => [x.split(' ')[0], x.replace(/^\w+ /, '')])
const [homes, never, stops, [filmed], cases] = await Promise.all([HOMES.map(z => page('home', z)), NEVER.map(([z, film, , FIRST = '']) => page('app', z, film, '', { FIRST })), STOPS.map(([which, then, SEEN = '']) => page(which, 'Asia/Tokyo', TRUE, then, { SEEN })), [page('app', 'Asia/Tokyo', TRUE)], CASES.map(([which, CASE]) => page(which, 'Asia/Tokyo', TRUE, '', { CASE }))].map(x => Promise.all(x)))
const { elsewhere, path, frames, front, only, shape, stars, veil, css } = await import(at('rules.js'))

check('the package is the one we pinned', () => { for (const [f, d] of Object.entries(SAME)) assert.equal(createHash('sha384').update(fs.readFileSync(at(f))).digest('base64'), d, f) })
check('no European browser is recorded, nor one that does not say', () => {
  const all = Intl.supportedValuesOf('timeZone'); assert(all.length > 300)
  for (const z of [...all.filter(z => /^(Europe|Arctic)\//.test(z)), 'Atlantic/Reykjavik', 'Atlantic/Canary', 'Atlantic/Madeira', 'Atlantic/Azores', 'Atlantic/Faroe', 'Atlantic/Faeroe', 'Atlantic/Jan_Mayen', 'Arctic/Longyearbyen', 'Asia/Nicosia', 'Asia/Famagusta', 'Asia/Istanbul', 'Africa/Ceuta', 'Indian/Reunion', 'America/Guadeloupe', 'UTC', 'Etc/GMT+1', 'GB', 'Eire', 'Iceland', 'CET', '', undefined, null]) assert.equal(elsewhere(z), false, z)
  for (const z of ['America/New_York', 'Asia/Shanghai', 'Asia/Tokyo', 'Africa/Lagos', 'Australia/Sydney', 'Pacific/Auckland', 'Atlantic/Bermuda']) assert.equal(elsewhere(z), true, z)
})
check('an address goes without what stands behind its path', () => { assert.equal(path('https://a.example/privacy?q=secret#x'), 'https://a.example/privacy'); for (const u of ['', undefined, 'data:text/plain,secret', 'blob:https://a.example/1', 'mailto:secret@example.com']) assert.equal(path(u), '') })
check('only named events and fields leave', () => {
  const f = only(['x', '$snapshot']); assert.equal(f({ event: 'y', properties: {} }), null); assert.equal(f(null), null); assert.equal(f({ event: '$snapshot', properties: { $snapshot_data: 'packed' } }), null)
  assert.deepEqual(f({ uuid: 1, event: 'x', timestamp: 2, $set: { secret: 1 }, properties: { token: 't', $current_url: 'secret', $referrer: 'secret' } }), { uuid: 1, event: 'x', timestamp: 2, properties: { $geoip_disable: true, token: 't' } })
  assert.deepEqual(frames([{ type: 5, data: { payload: 'secret' } }, { type: 6 }, { type: 3, data: 1 }], path), [{ type: 3, data: 1 }])
})
for (const [i, zone] of HOMES.entries()) check('the home page in ' + zone, () => {
  const p = homes[i], es = events(p), of = x => es.filter(e => e.event === x), film = es.filter(e => e.event === '$snapshot'), all = JSON.stringify(p.sent)
  assert.deepEqual([of('home opened').length, of('open pressed').length], [1, 1]); assert(p.sent.slice(0, p.quick).some(([, b, how]) => how === 'beacon' && [].concat(b.batch || b).some(e => e.event === 'open pressed')), 'Open leaves the page: it is told at once')
  for (const [to] of p.sent) assert(['/e/', '/s/'].includes(new URL(to).pathname) && to.startsWith(TO + '/'), to)
  for (const e of es) assert.deepEqual(Object.keys(e.properties).filter(k => !FIELDS.includes(k)), [], e.event)
  assert.equal(new Set(es.map(e => e.properties.distinct_id)).size, 1); assert.equal(new Set(es.map(e => e.properties.$session_id)).size, 1); assert.doesNotMatch(all, /search|words|anchor|secret|before\.example|Macintosh|New_York|Berlin/)
  assert.equal(p.cookie, 0); assert.deepEqual(p.kept.filter(k => !/^__/.test(k)), []); assert.deepEqual(p.loaded.filter(x => x === 'script'), [])
  if (zone.startsWith('Europe')) { assert.equal(film.length, 0); assert.equal(p.options, undefined); return }
  const seen = film.flatMap(e => e.properties.$snapshot_data); assert.deepEqual([...new Set(seen.map(x => x.type))].sort(), [2, 3, 4]); assert.equal(seen.find(x => x.type === 4).data.href, 'https://example.test/')
  assert.deepEqual([p.options.maskAllInputs, p.options.recordCrossOriginIframes, !!p.options.recordCanvas, p.options.plugins, !!p.options.collectFonts], [true, false, false, 0, false])
})
const clean = x => assert.doesNotMatch(JSON.stringify(x), new RegExp(`${W}|${ID}|问题`))
check('of an attribute only the shape leaves the app', () => {
  for (const k of LABELS) assert.equal(shape(k, W), '', k); for (const [k, v] of [['class', 'row on'], ['rr_width', '390px'], ['d', 'M0 0h1'], ['stroke-width', '2'], ['fill', 'currentColor'], ['fill', 'var(--fg)'], ['fill', 'rgb(1, 2, 3)'], ['stroke', '#0a0b0c'], ['stroke', 'none'], ['fill-rule', 'evenodd'], ['aria-hidden', 'true'], ['id', 'app'], ['style', 'width:3px'], ['style', '--at: 12px; transform: scaleY(0.4)']]) assert.equal(shape(k, v), v, k)
  for (const k of ['fill', 'stroke', 'clip-path', 'stroke-dasharray', 'clip-rule', 'viewBox', 'points', 'd', 'width', 'transform', 'opacity', 'id']) for (const v of [W, `url(#${ID})`, `url("${W}")`, `1 ${W}`, `var(--${W})`, `"${W}"`, 'Salat', '#Quittenbrot', '\\51', 'Jo']) assert.equal(shape(k, v), '', k + ' ' + v)
  assert.equal(shape('aria-current', W), ''); assert.equal(shape('id', ID), ''); assert.equal(shape('style', `background:url(${W});content:'${W}';font-family:${W};--${W}:1;--x:${W};${W}:1;--x:(a;${W});left:2px`), 'left:2px'); assert.equal(shape('_cssText', SHEET), SHEETED); assert.equal(stars('Ja, 问题 \n1'), '*** ** \n*'); assert.equal(stars('哪天\u3000几点\u00a0a\tb'), '*******\t*'); for (const v of [undefined, null, 3, {}]) assert.equal(stars(v), ''); assert.equal(front(`${APP}/t/${ID}?x=${W}`), APP + '/')
})
check('a class and a font only when our own style has it', () => {
  assert.equal(shape('class', `row ${W} on`), 'row on'); assert.equal(shape('class', W), ''); assert.equal(css(`.row.${W}, .${W}-1{color:red}`), '.row._, ._{color:red}')
  assert.equal(css(`.row{font-family:${W}, system-ui;color:red}`), '.row{font-family:, system-ui;color:red}'); assert.equal(css(`.row{font: 700 12px/1.2 ${W},sans-serif}.on{FONT-FAMILY :12${W}}`), '.row{font: 700 12px/1.2 ,sans-serif}.on{FONT-FAMILY :}')
})
check('of a recording of the app nothing leaves that anybody wrote', () => {
  const [a, b] = veil([{ type: 2, data: TREE }, { type: 3, data: MOVED }]); clean([a, b]); const body = a.data.node.childNodes[1].childNodes[1]
  assert.equal(body.attributes.style, 'width: 12px'); assert.equal(body.childNodes[1].childNodes[0].textContent, ' *********** ** '); assert.deepEqual(body.childNodes[2].attributes, { viewBox: '0 0 256 256', fill: '', stroke: '', 'clip-path': '', 'stroke-width': '', transform: '', d: '', id: '' }); assert.deepEqual(body.childNodes[3].attributes, { class: 'paper', rr_width: '390px', rr_height: '700px', rr_src: '' }); const style = a.data.node.childNodes[1].childNodes[0].childNodes[1]; assert.deepEqual([style.childNodes[0].textContent, style.attributes._cssText], [SHEETED, SHEETED])
  assert.deepEqual(b.data.attributes[0].attributes, { 'aria-label': '', class: 'row on', style: { width: '3px', left: false, height: ['4px', 'important'], '--x': '2px' }, hidden: null, title: '' }); assert.deepEqual(b.data.attributes[1].attributes, { style: 'top:1px', _cssText: SHEETED, fill: '', id: '' }); assert.equal(TREE.node.childNodes[1].attributes.lang, W, 'the page itself stays as it is')
  assert.deepEqual(veil(RULES.map(data => ({ type: 3, data }))), []); assert.deepEqual(veil([{ type: 3, data: { source: 9, commands: W } }, { type: 3, data: { source: 16, x: W } }, { type: 3, data: 'packed' }, { type: 2, data: 'packed' }, { type: 5, data: W }, { type: 6, data: W }, { type: 3, data: { source: 'constructor' } }]), []); assert.deepEqual(veil([{ type: 0, data: { x: W } }]), [{ type: 0, data: {} }])
})
check('the app is recorded with all of it hidden, and nothing of it is counted in the browser', () => {
  const p = filmed, es = events(p); assert.deepEqual([...new Set(es.map(e => e.event))], ['$snapshot']); clean(p.sent); assert.doesNotMatch(JSON.stringify(p.sent), /search|secret|Tokyo|Macintosh/); assert.deepEqual(p.asked, Array(2).fill(['https://api.example/api/film?as=anna', 'include']))
  for (const [to] of p.sent) assert.equal(to.split('?')[0], TO + '/s/'); for (const e of es) assert.deepEqual(Object.keys(e.properties).filter(k => !FIELDS.includes(k)), [])
  const seen = es.flatMap(e => e.properties.$snapshot_data); assert.deepEqual(seen.map(x => [x.type, x.data.source]), [[4, undefined], [2, undefined], [3, 2], [3, 0], [3, 5]]); assert.equal(seen[0].data.href, APP + '/')
  const { maskTextSelector, maskAllInputs, blockSelector, recordCrossOriginIframes, plugins, collectFonts } = p.options; assert.deepEqual([maskTextSelector, maskAllInputs, recordCrossOriginIframes, plugins, !!collectFonts], ['*', true, false, 0, false]); for (const t of ['iframe', 'img', 'canvas', 'video', 'image']) assert(blockSelector.split(',').includes(t), t); assert.equal(p.cookie, 0); assert.deepEqual(p.kept.filter(k => !/^__/.test(k)), [])
})
check('who was not told yet, is not signed in, is in Europe or is not whose page it is loads no recorder', () => {
  for (const [i, [zone, film, asks]] of NEVER.entries()) { const p = never[i]; assert.deepEqual([p.sent, p.asked.length, p.own.filter(f => f !== 'app.js' && f !== 'rules.js')], [[], asks, []], zone + film) }
})
check('nobody else and no European zone is recorded from then on, also not what was waiting', () => {
  const film = p => events({ sent: p.after }).filter(e => e.event === '$snapshot')
  for (const [i, p] of stops.entries()) {
    const [, then, seen] = STOPS[i], what = STOPS[i].join(' '); assert(p.before > 0, what); assert.equal(p.stopped, then === 'same' ? 0 : 1, what); if (seen) assert.equal(p.closed, 1, what)
    if (then === 'same') { assert(p.lost.length && film(p).length > 1, 'it goes on: ' + what); for (const id of p.lost) assert(p.arrived.includes(id), 'what did not arrive is sent again until it has: ' + what) } else assert.deepEqual(film(p), [], what)
  }
})
for (const [i, [which, what]] of CASES.entries()) check(`${which}, ${what}: a packet leaves only as long as it is certain that it may`, () => {
  const p = cases[i], [how, change] = what.split(' '); if (p.failed) assert(p.failed.length, 'one did not arrive')
  if (how === 'back') assert.deepEqual(p.unknown, [], 'nothing leaves while nobody knows whose page it is')
  if (change === 'same') { assert.equal(p.stopped, 0); assert([...p.early || [], ...p.after].length > 0, 'it goes on'); for (const id of p.failed || []) assert(p.arrived.includes(id), 'and what did not arrive is sent again until it has') }
  else { assert.deepEqual(p.after, []); assert.equal(p.stopped, 1) }
})
check('every answer of the service is asked who is signed in: there is no other way to it than fetch, and app.js looks at what each gives', () => {
  // but for the note of a page that died: it is written before anybody is known, is about nobody, and its answer is not read. Nor is that of /alive, which is asked whether there is a network at all
  const died = /<script>[^]*?<\/script>/.exec(fs.readFileSync(new URL('../web/app.html', import.meta.url), 'utf8'))[0]; assert.match(died, /to=__SERVICE__\+'\/died'/); assert.deepEqual(died.match(/\bfetch\(\w+|XMLHttpRequest|sendBeacon\(\w+|EventSource/g), ['sendBeacon(to', 'fetch(to', 'fetch(alive']); assert.match(died, /alive=__SERVICE__\+'\/alive'/)
  const all = ['../web/app.html', '../web/backend.js', '../web/holding.js', '../posthog/app.js', '../posthog/home.js', '../posthog/tab.js', '../posthog/rules.js'].map(f => fs.readFileSync(new URL(f, import.meta.url), 'utf8')).join('\n').replace(died, '')
  const ways = all.match(/\bfetch\(.*|XMLHttpRequest|sendBeacon\(|EventSource|[=,(]\s*(?:window\.)?fetch\b(?!\()/g); assert(ways.length > 2); for (const w of ways) assert(w.startsWith('fetch(SERVICE + '), w)
})
check('what our own style, ids and drawings have is on the lists, and leaves as it is', () => {
  const read = f => fs.readFileSync(new URL(f, import.meta.url), 'utf8'), app = read('../web/app.html'), all = app + read('../web/scenes.js'), sheet = /<style>([^]*?)<\/style>/.exec(app)[1].replace(/\/\*[^]*?\*\//g, ' '), same = (k, v) => assert.equal(shape(k, v), v, k)
  assert.equal(css(sheet), sheet.replace(/(["'])[^"']*\1/g, '""')); for (const [, id] of app.matchAll(/\bid="([^"]*)"/g)) same('id', id)
  for (const [, k, v] of all.matchAll(/ (d|style|points|viewBox|transform|fill|stroke|(?:fill|stroke|clip)-[a-z]+|c?[xy][12]?|r[xy]?)="([^"$'+]*)"/g)) same(k, v)
  const { sunAt, lights } = vm.runInNewContext(read('../web/scenes.js') + '\n;({ sunAt, lights: Array.from({ length: 48 }, (_, i) => lightOf(Object.keys(scenes)[0], new Date(2026, 5, 1, i >> 1, i % 2 * 30))) })'); assert.match(sunAt(.5), /skewX/)          // the light of the empty list, at every half hour
  for (const x of lights) for (const [, v] of x.matchAll(/ style="([^"]*)"/g)) same('style', v); assert.equal(shape('style', `--sun:skewX(${W}) skewY(2deg);left:1px`), 'left:1px')
  for (const f of ['../web/app.html', '../web/backend.js', '../web/holding.js', '../web/scenes.js']) assert.doesNotMatch(read(f), /insertRule|deleteRule|adoptedStyleSheets|CSSStyleSheet|createElement\('style'\)|<style[^]*<style/, f + ' changes no style while it is open')
})
console.log(`posthog: ${n} checks passed`)
