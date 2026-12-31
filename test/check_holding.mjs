// web/holding.js alone, in random order: a microphone, a service and a clock that are played, and a book beside them that says of every
// recording whose it is, what it belongs to and how many pieces it has. Nothing that was said may be missing, go elsewhere, or be thrown away unnamed.
//   node test/check_holding.mjs            all of it, some seconds
//   node test/check_holding.mjs SEED       one round, step by step
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const source = process.env.HOLDING || readFileSync(fileURLToPath(new URL('../web/holding.js', import.meta.url)), 'utf8')
const PEOPLE = ['anna', 'berta'], REPORTS = ['one', 'two']
const calm = () => new Promise(done => setImmediate(done))                              // every promise that can go on has gone on
const dice = seed => () => { seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296 }
const wrong = (text, more = {}) => Object.assign(new Error(text), more)

async function round(seed, text = source, steps = 120) {
  const rnd = dice(seed), one = list => list[Math.floor(rnd() * list.length)], told = []
  const say = (...a) => told.push(a.join(' '))
  const on = {}, holding = new Function('addEventListener', text + '\nreturn holding')((name, f) => on[name] = f)
  let who = 'anna', net = true, n = 0
  const book = [], waiting = []                                                         // waiting: what was asked and is not answered yet. The dice say which answer comes first
  const later = (name, f) => new Promise((done, no) => waiting.push({ name, go: () => { try { done(f()) } catch (e) { no(e) } } }))
  const service = x => { if (!net) throw wrong('no network'); if (!who) throw wrong('nobody', { status: 401 }); if (who !== x.who) throw wrong('another', { status: 412 }) }
  const check = (ok, what) => { if (!ok) throw wrong(`${what} (seed ${seed})\n  ${told.join('\n  ')}`) }

  // As backend.record gives it: closing comes first and once, what follows can fail and be called again, and what is thrown away never leaves.
  function handle(x) {
    let shut
    return {
      close: () => shut ||= later('close ' + x.n, () => { x.mic = false; x.said = x.pieces }),
      async stop() {
        await this.close(); if (x.away) throw wrong('')
        await later('leave ' + x.n, () => { service(x); if (x.away) throw wrong(''); check(!x.got, `recording ${x.n} came twice`); x.got = { pieces: x.said, doc: x.doc } })
      },
      async discard() { x.away = true; x.mic = false; await later('discard ' + x.n, () => { if (x.got || x.binned) return; service(x); x.binned = true }) },
      press() {}
    }
  }
  const settle = p => p.catch(() => {}), docs = REPORTS.map(id => ({ id }))
  let asking = 0                                                                        // a discard is on its way: the page takes no tap meanwhile (pending)
  holding.with({}, { rested() {}, closed() {}, handed() {}, place() {} })
  const free = () => !holding.now && !holding.closing() && !asking && who === 'anna'
  const acts = {
    begin() {
      if (!free()) return
      const doc = one(docs), s = holding.begin({ kind: 'report', quit: { abort() { s.quits = true; x.mic = false } } }), x = { n: ++n, who, doc: doc.id, pieces: 0, mic: true, kept: true }
      s.doc = doc; s.x = x; book.push(x); say('begin', x.n, 'over', doc.id)
      s.open = later('open ' + x.n, () => { if (s.quits) { x.mic = false; throw wrong('') } service({ who: x.who }); return handle(x) })
      s.open.then(h => { if (holding.now === s) s.handle = h; else h.discard().catch(() => {}) }, () => { x.mic = false; x.kept = false; if (holding.now === s) holding.end(s) })
    },
    dictate() {
      if (!free()) return
      const s = holding.begin({ kind: 'field', quit: { abort() { s.quits = true; x.mic = false } }, ends() {}, said() {}, undo() {}, over() {} }), x = { n: ++n, who, pieces: 0, mic: true, field: true, kept: false }
      book.push(x); say('dictate', x.n); s.x = x
      s.handle = { stop: () => later('words ' + x.n, () => { x.mic = false; service(x) }), cancel: async () => { x.mic = false } }; s.open = Promise.resolve(s.handle)
    },
    speak() { const x = holding.now?.x; if (x?.mic) { x.pieces++; say('speak', x.n) } },
    stop() {
      const s = holding.now; if (!s?.handle || s.closing) return
      say('stop', s.x.n); if (s.kind === 'field') return void settle(holding.release(false))
      holding.end(s); settle(holding.add({ doc: s.doc, handle: s.handle }))
    },
    release() { const s = holding.now; if (!s) return; say('throw away', s.x.n); if (!s.closing) s.x.kept = false; settle(holding.release(true)) },
    again() { const job = one(holding.all()); if (!job?.error || holding.now || asking) return; say('again', job.doc.id); settle(holding.again(job.doc.id)) },
    discard() {
      const job = one(holding.all()); if (!job?.error || holding.now || asking) return
      const named = book.filter(x => x.doc === job.doc.id && x.kept && !x.got); say('discard', job.doc.id, 'with', named.map(x => x.n)); for (const x of named) x.kept = false          // all of it stands on that page
      asking++; settle(holding.discard(job)).then(() => asking--)
    },
    network() { net = !net; say(net ? 'network' : 'no network'); if (net) on.online?.() },
    person() { who = who === 'anna' ? one([...PEOPLE, null]) : 'anna'; say('signed in:', who) },
    answer() { if (!waiting.length) return; const [a] = waiting.splice(Math.floor(rnd() * waiting.length), 1); say('answer:', a.name); a.go() }
  }
  const often = { begin: 4, speak: 6, stop: 4, answer: 9 }, names = Object.keys(acts).flatMap(name => Array(often[name] || 1).fill(name)), still = () => {
    check(book.filter(x => x.mic).length < 2, 'two microphones are open')
    for (const x of book) {
      if (x.got) check(x.got.doc === x.doc && x.got.pieces === x.pieces, `recording ${x.n} came with ${x.got.pieces} of ${x.pieces} pieces`)
      if (x.away) check(!x.kept || x.got, `recording ${x.n} was thrown away, and nobody named it`)
      if (x.kept && !x.got && holding.now?.x !== x) check(holding.of(x.doc), `recording ${x.n} is nowhere`)
    }
  }
  for (let i = 0; i < steps; i++) { acts[one(names)](); await calm(); still() }
  // She is back, and there is a network: with a press for each all of it arrives.
  who = 'anna'; net = true; say('-- she is back')
  for (let i = 0; i < 200 && (waiting.length || holding.now || holding.all().length); i++) {
    if (waiting.length) acts.answer(); else if (holding.now) holding.now.handle ? acts.stop() : check(false, 'what is in hand never ends'); else acts.again()
    await calm(); still()
  }
  check(!holding.now && !holding.all().length, 'something never leaves: ' + holding.all().map(j => j.doc.id + ' ' + j.error?.message))
  for (const x of book) check(!x.mic && (!x.kept || x.got), `recording ${x.n} did not arrive`)
  return { told, arrived: book.filter(x => x.got).length }
}

// Holes that were there once, or could be: put back, each has to be found.
const HOLES = {
  'the one before is lost when another is stopped': ['job.handle = along(before.handle, job.handle, before.going)', '0'],
  'a refused one is forgotten': ["job.error = err; job.late", 'jobs.delete(d.id); job.late'],
  'discard takes whatever stands there by now': ['if (jobs.get(job.doc.id) === job) jobs.delete(job.doc.id)', 'jobs.clear()'],
  'another begins before the microphone has closed': ["some(job => job.closing)", 'some(() => false)']
}
const given = process.argv[2]
if (given) { console.log((await round(+given)).told.join('\n')); process.exit() }
let arrived = 0
for (let seed = 1; seed <= 3000; seed++) arrived += (await round(seed)).arrived
if (arrived < 3000) throw wrong(`only ${arrived} recordings arrived: the rounds do nothing`)
for (const [name, [a, b]] of Object.entries(HOLES)) {
  if (source.split(a).length !== 2) throw wrong(`the hole "${name}" has no place in holding.js any more`)
  let found = 0
  for (let seed = 1; seed <= 3000 && !found; seed++) await round(seed, source.replace(a, b)).catch(() => found = seed)
  if (!found) throw wrong(`not found: ${name}`)
  console.log(`found in round ${found}: ${name}`)
}
console.log(`3000 rounds, ${arrived} recordings arrived: checks passed`)
