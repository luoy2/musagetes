// Everything the app reads and writes. app.html knows only this object.
const backend = (() => {
  const wait = ms => new Promise(f => setTimeout(f, ms))
  let version = null                                                                              // of the page that the service would give now
  async function call(path, body, { tries = 1, time = 20000, raw, id } = {}) {              // id: a request that comes twice is done once
    for (let i = 1; ; i++) {
      try {
        const r = await fetch(SERVICE + '/api/' + path, { credentials: 'include', signal: AbortSignal.timeout(time), ...(body === undefined ? {} : { method: 'POST', headers: { 'X-Talk': '1', ...(id && { 'X-Request': id }) }, body: raw ? body : JSON.stringify(body) }) })
        version = r.headers.get('X-Version') || version
        if (r.ok) return await r.json()
        const why = (await r.json().catch(() => ({}))).error
        throw Object.assign(fault(r.status === 409 ? say`这一条已经寄走了，在列表里点开它再改` : r.status === 404 ? say`这一项已经不在了` : r.status === 403 ? say`这台设备没有权限` : r.status === 401 ? say`登录过期了，重新打开这一页` : (r.status === 429 || r.status === 410) && why ? why : say`出错了：${why || r.status}`), { final: r.status < 500, status: r.status })
      } catch (e) {
        const err = e.final !== undefined ? e : fault(navigator.onLine === false ? say`没有网络` : location.hostname.endsWith('.ts.net') ? say`连不上，Tailscale 开了吗？` : say`连不上，过一会再试`)
        if (err.final || i >= tries) throw err
        await wait(400 * 2 ** i)
      }
    }
  }
  const cut = id => { const i = id.indexOf('/'); return [id.slice(0, i), id.slice(i + 1)] }        // question ids repeat between questionnaires

  // The app keeps one text per answer. A choice with words after it is stored as both.
  const labels = new Map
  const apart = (q, a) => { const l = a?.text && (labels.get(q) || []).find(l => a.text === l || a.text.startsWith(l + '\n')); return l ? { choice: l, text: a.text.slice(l.length).trim() } : a }

  // Agents write the background into the question. Its first sentence is the question, the rest explains it.
  const split = t => { const m = /^([^？?\n]{4,}?[？?])\s*([\s\S]+)$/.exec(t); return m ? [m[1], m[2]] : [t, ''] }
  const plain = q => { const [text, rest] = split(q.text); return Object.assign(q, { text, why: [rest, q.why].filter(Boolean).join('\n') }) }

  // ---------- what the report says about itself: what is on the screen, what was tapped ----------
  let near = null; const logs = new Map                                                       // near: the to-do the owner is at, for the names in it
  const fresh = more => ({ t0: Date.now(), events: [], blocks: {}, sections: {}, paths: {}, seen: new Set, ...more })
  // A report may run scripts of its own, and those can write to us as well as probe.js can. What does not look like its messages is left aside, and so is what comes faster than a
  // hand, an eye and a screen that is drawn anew make it. The worst a report can do is to say that it was tapped itself: words may stand at the wrong block then, and nothing is ever approved by it.
  const KINDS = ['look', 'hold', 'tap', 'blocks', 'where', 'swipe', 'view', 'free'], name = x => x == null || typeof x === 'string' && x.length <= 60, RATE = 2000
  const fits = (f, m) => {
    const now = Date.now(), t = f.told ||= { at: now, n: 0 }; if (now - t.at > 1000) Object.assign(t, { at: now, n: 0 }); if (++t.n > RATE) return false
    if (!KINDS.includes(m.type) || !Number.isFinite(m.at) || m.at > now + 2000 || !name(m.id)) return false
    if (m.type === 'view') return Array.isArray(m.ids) && m.ids.length <= 200 && m.ids.every(name)
    if (m.type === 'blocks') return [m.blocks, m.sections, m.paths].every(o => { if (!o || typeof o !== 'object') return false; const all = Object.entries(o); return all.length <= 3000 && all.every(([k, v]) => k.length <= 60 && typeof v === 'string' && v.length <= 8000) })
    return true
  }
  addEventListener('message', e => {
    const f = e.data?.talk === 1 && [...document.querySelectorAll('iframe')].find(f => f.contentWindow === e.source), log = f && logs.get(f.src.split('/').pop())
    if (e.data?.type === 'clip' && f) { keep(f, f.src.split('/').pop(), e.data, !f.clipped && log?.live ? (e.data.at - log.t0) / 1000 : 0); f.clipped?.(); return }
    if (!log || f.clipped || !fits(f, e.data)) return
    const { talk, at, ...m } = e.data
    // Drawn now, since the report may look different later. After a tap, or when the page has drawn itself again, it is drawn anew.
    const draw = id => { if (!id || !log.live || log.t1 || log.asked.has(id)) return; log.asked.add(id); const x = { id, path: log.paths[id], text: log.blocks[id] }; asked(f, x); e.source.postMessage({ talk: 'clip', of: [x] }, '*') }
    if (m.type === 'look') draw(log.now = m.id)
    if (m.type === 'hold') draw(m.id)
    if (m.type === 'tap' || m.type === 'blocks') { if (m.type === 'tap') draw(m.id); clearTimeout(log.anew); log.anew = setTimeout(() => { log.asked?.clear(); draw(log.now); if (m.type === 'tap') draw(m.id) }, 500) }
    if (m.type === 'where') { backend.onwhere?.(f, at, m); return }                      // what the app marks has moved
    if (m.type === 'tap') backend.ontap?.(f, m, m.id && log.blocks[m.id] && { block: m.id, path: log.paths[m.id], place: log.blocks[m.id].slice(0, 240), section: log.sections[m.id] })
    if (m.type === 'swipe') { backend.onswipe?.(m.right); return }
    if (m.type === 'view') for (const i of m.ids) log.seen.add(i)                    // also before the recording
    if (m.type === 'blocks') { Object.assign(log.blocks, m.blocks); Object.assign(log.sections, m.sections); Object.assign(log.paths, m.paths); return }
    if (at >= log.t0 && log.events.length < 50000) log.events.push({ t: at - log.t0, ...m })
    if (m.type === 'tap') log.poke?.()                                                 // the words go to it at once
  })
  // Not every browser tells a report in a sandbox that the mouse has left it.
  addEventListener('pointerover', e => { if (e.pointerType === 'mouse' && e.target.localName !== 'iframe' && !e.target.closest('.over')) for (const f of document.querySelectorAll('iframe')) f.contentWindow.postMessage({ talk: 'away' }, '*') })
  // How the blocks looked that something was said about, as pictures: report, place and words → [{ url, w, h, whole, t }], the newest last, and none when it cannot be drawn. t: seconds into the recording.
  // The report makes them, so only what was asked for is taken, only as PNG of a bounded size, and the pictures of the last reports only.
  const clips = new Map, called = ({ path, text }) => path + '\n' + text, of = id => clips.get(id) || new Map
  const asked = (f, x) => (f.wanted ||= new Set).add(called(x)), size = b => { const d = new DataView(b); return b.byteLength > 24 && b.byteLength < 8e6 && d.getUint32(0) === 0x89504e47 && d.getUint32(4) === 0x0d0a1a0a && d.getUint32(16) * d.getUint32(20) < 7e6 }
  const keep = (f, id, { id: block, png, w, h, whole, path, text }, t) => {
    const k = called({ path, text }); if (!f.wanted?.delete(k)) return
    const mine = of(id); clips.delete(id); clips.set(id, mine); if (clips.size > 6) { const [old, all] = clips.entries().next().value; for (const p of [...all.values()].flat()) URL.revokeObjectURL(p.url); clips.delete(old) }
    const all = mine.get(k) || mine.set(k, []).get(k); if (png instanceof ArrayBuffer && size(png) && w > 0 && h > 0 && (mine.n = (mine.n || 0) + 1) <= 200) all.push({ url: URL.createObjectURL(new Blob([png], { type: 'image/png' })), w: +w, h: +h, whole: !!whole, id: block, t, wide: f.clientWidth })
  }
  const told = l => ({ events: l.events, blocks: l.blocks, sections: l.sections, paths: l.paths, seen: [...l.seen], duration: (l.t1 || Date.now()) - l.t0 })

  // ---------- microphone ----------
  const TYPES = ['audio/mp4', 'audio/webm;codecs=opus'], CAN = t => MediaRecorder.isTypeSupported(t)
  async function microphone() {
    try { return await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }) }
    catch (e) { throw fault(e.name === 'NotAllowedError' ? say`麦克风没打开。到网站设置里允许` : say`麦克风用不了`) }
  }
  // They begin to speak, and they pause: heard here within a tenth of a second, while the words take one or two. tell(true), say(false). at: ms, v: how loud the voice is, asked every 20 ms.
  // The numbers come from 13 real recordings, 402 sentences: 385 were heard. PAUSE is the one of rules.py.
  const PAUSE = 600, voice = tell => { let floor = .001, on = false, last = 0, lately = []
    return (at, v) => { const loud = v > Math.max(.003, floor * 3); floor += (v - floor) * (v < floor ? .2 : .002); lately = [...lately.slice(-6), loud]; if (loud) last = at
      if (!on && lately.filter(Boolean).length > 2) tell(on = true); else if (on && at - last >= PAUSE) { lately = []; tell(on = false) } } }
  // onDeaf(true): the microphone gives nothing at all, not even the noise of a quiet room (11:17 on 2026-12-25: 74 seconds of zeros, and nobody said so).
  function meter(stream, onLevel, onVoice, onDeaf) {
    const ac = new (window.AudioContext || webkitAudioContext)(), an = ac.createAnalyser(), mic = ac.createMediaStreamSource(stream); an.fftSize = 256
    mic.connect(an); ac.resume(); let ear, none = null, deaf = false, ever = false
    const listens = (at, v) => { if (v || ac.state !== 'running') { ever ||= !!v; none = null } else none ??= at; const now = none !== null && at - none >= (ever ? 5000 : 2000); if (now !== deaf) onDeaf?.(deaf = now) }
    if (onVoice) {                                                                          // where a voice is loud: a key or a click of the mouse is not
      const low = ac.createBiquadFilter(), high = ac.createBiquadFilter(), of = ac.createAnalyser(), wave = new Float32Array(of.fftSize = 1024), hears = voice(onVoice); low.type = 'highpass'; low.frequency.value = 100; high.type = 'lowpass'; high.frequency.value = 1000
      mic.connect(low); low.connect(high); high.connect(of); ear = setInterval(() => { of.getFloatTimeDomainData(wave); let sum = 0; for (const x of wave) sum += x * x; hears(performance.now(), Math.sqrt(sum / wave.length)) }, 20)
    }
    const buf = new Uint8Array(an.fftSize), raw = new Float32Array(an.fftSize), t = setInterval(() => { an.getByteTimeDomainData(buf); let m = 0; for (const v of buf) m = Math.max(m, Math.abs(v - 128)); onLevel(Math.min(1, m / 60)); an.getFloatTimeDomainData(raw); listens(performance.now(), raw.some(x => x)) }, 100)
    return () => { clearInterval(t); clearInterval(ear); ac.close().catch(() => {}) }
  }
  // What was said over a report lies on this device until the service has it: they go on to the next one before it has left, and a page can be closed or the network gone.
  // A device that cannot keep anything still sends all of it, as long as the page is open. One operation after another, so that nothing is taken away before it was put there.
  const shelf = (() => {
    let db = null; const from = id => IDBKeyRange.bound([id], [id, []])
    const open = () => db ||= new Promise((f, no) => { const r = indexedDB.open('sound', 1); r.onupgradeneeded = () => { r.result.createObjectStore('row', { keyPath: 'id' }); r.result.createObjectStore('piece') }; r.onsuccess = () => f(r.result); r.onerror = () => no(r.error) })
    const run = async (mode, work) => { const t = (await open()).transaction(['row', 'piece'], mode), r = work(t.objectStore('row'), t.objectStore('piece')); return await new Promise((f, no) => { t.oncomplete = () => f(r?.result); t.onerror = t.onabort = () => no(t.error) }) }
    // The row is held by the page that records or sends it: another one leaves it alone.
    const hold = id => new Promise(f => { const none = () => f(() => {}); try { navigator.locks ? navigator.locks.request('sound ' + id, { ifAvailable: true }, l => l ? new Promise(free => f(free)) : f(null)).catch(none) : none() } catch { none() } })
    // n: the number of the next piece. going: the piece that is on its way, and the last bit of sound in it; it goes again under the same number.
    const on = (row, free) => { let last = Promise.resolve(), over = false, broken = false; const then = work => last = over ? last : last.then(work).catch(() => { broken = true }), keep = work => then(() => run('readwrite', work)), write = more => { const now = () => Object.assign(row, more); return keep(s => { s.put(now()) }).then(now) }; return {      // once something could not be kept, for want of room, no more sound is: what lies there has no hole. How far it got is still written down
      get broken() { return broken },
      row, write, add: (k, blob) => then(async () => { const b = await blob.arrayBuffer(); if (!broken) await run('readwrite', (_, p) => { p.put(b, [row.id, k]) }) }), send: (n, to) => write({ n: n + 1, going: [n, to] }),
      sent: to => { const now = () => Object.assign(row, { going: null, gone: to }); return keep((s, p) => { p.delete(IDBKeyRange.bound([row.id], [row.id, to])); s.put(now()) }).then(now) },
      async left() { const ks = await run('readonly', (_, p) => p.getAllKeys(from(row.id))), bs = await run('readonly', (_, p) => p.getAll(from(row.id))); return bs.map((b, i) => ({ k: ks[i][1], b })) },
      gone: () => { const end = then(async () => { try { await run('readwrite', (s, p) => { s.delete(row.id); p.delete(from(row.id)) }) } finally { (await free)?.() } }); over = true; return end } } }                 // what comes after it, such as the last bit of sound of a recording that was thrown away, is not kept
    return { begin(todo) { const row = { id: Date.now().toString(36) + Math.random().toString(36).slice(2), todo, sid: null, n: 0, going: null }, me = on(row, hold(row.id)); me.write(); return me },
      async rest() { const out = []; for (const row of await run('readonly', s => s.getAll()).catch(() => [])) { const free = await hold(row.id); if (free) out.push(on(row, free)) } return out } }
  })()
  // The service takes no more of this recording. It lies here until the person throws it away, and is not sent again.
  const late = text => fault(text, { final: true, status: 410 })
  // Pieces leave one after another. What waited meanwhile leaves together, but never more than MOST at once: a weak line has to get a piece through
  // within its time, or the same one would go again and again. A piece whose answer was lost goes again as it was, under the same number.
  const MOST = 64000
  function recorder(stream, types, options, every, put, kept) {
    const type = types.find(CAN), r = new MediaRecorder(stream, { ...(type ? { mimeType: type } : {}), ...options }), left = []; let n = 0, k = 0, going = null, running = null
    const started = new Promise(f => r.onstart = () => f(Date.now())), done = new Promise(f => r.onstop = f)
    const next = () => { let i = 0, size = 0; do size += left[i++][1].size; while (i < left.length && size + left[i][1].size <= MOST); const all = left.splice(0, i); return [n++, new Blob(all.map(x => x[1]), { type: r.mimeType }), all.at(-1)[0]] }
    const all = async tries => { while (going || left.length) { if (!going) { going = next(); if (kept) await Promise.race([kept.send(going[0], going[2]), wait(1000)]) } const [i, b, to] = going; await put(i, b, tries); kept?.sent(to); going = null } }
    const flush = tries => running ||= all(tries).finally(() => running = null)                  // one at a time, and it takes everything that waits
    r.ondataavailable = e => { if (e.data.size) { left.push([++k, e.data]); kept?.add(k, e.data); flush(3).catch(() => {}) } }
    r.start(every)
    return { started, mime: () => r.mimeType, count: () => n, made: () => k, async close() { if (r.state !== 'inactive') r.stop(); await Promise.race([done, wait(4000)]) }, async rest() { await running?.catch(() => {}); await flush(4) }, halt() { left.length = 0; going = null; if (r.state !== 'inactive') r.stop() } }
  }
  const quiet = stream => stream?.getTracks().forEach(t => t.stop())

  // The size of the window and what the phone keeps for itself at each side, for the service's log.
  const view = () => { const e = document.createElement('i'); e.style.cssText = 'position:fixed;visibility:hidden;padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left)'; document.body.append(e); const p = getComputedStyle(e).padding.replaceAll('px', '').replaceAll(' ', ','); e.remove(); return innerWidth + 'x' + innerHeight + '-' + p + '-' + screen.width + 'x' + screen.height }
  const tidy = done => { for (const l of done.entries) for (const x of l.rows || []) if (x.about) x.about = split(x.about)[0]; return done }
  return {
    get version() { return version },
    // What is finished, a page at a time. before: the `next` of the page above. With words also `waiting`: the reports that still wait and have them
    async past({ words, tag, before, todo }) { return tidy(await call('archive?' + new URLSearchParams(Object.entries({ words, tag, before, todo }).filter(x => x[1])), undefined, { tries: 2 })) },
    async load() {
      const signIn = e => { if (e.status === 401) location.replace(SERVICE + '/sign-in?next=' + encodeURIComponent(location.pathname)); throw e }
      const d = await call('home?list&' + view(), undefined, { tries: 2 }).catch(signIn)
      for (const s of d.surveys) for (const q of s.questions) { plain(q).id = s.id + '/' + q.id; labels.set(q.id, q.options.map(o => o.label)); if (q.saved?.choice && q.saved.text) q.saved = { text: q.saved.choice + '\n' + q.saved.text } }
      tidy(d.done)
      navigator.setAppBadge?.(d.surveys.length + d.docs.filter(x => x.stage !== 'working' && !backend.leaving?.(x.id)).length).catch(() => {})
      return d
    },
    async questions(id) { return (await call('questions/' + id, undefined, { tries: 2 })).map(plain) },                           // of a questionnaire that was answered, as they were asked
    async save(survey, question, answer) { const [t, q] = cut(question); near = t; await call('save/' + t + '/' + encodeURIComponent(q), apart(question, answer), { tries: 3 }) },
    async report(id) { near = id; logs.set(id, fresh()); return SERVICE + '/report/' + id },
    async has(id) { const c = new AbortController(), r = await fetch(SERVICE + '/report/' + id, { credentials: 'include', signal: c.signal }).catch(() => null); c.abort(); if (r?.ok || r?.status === 404) return r.ok; throw fault(say`报告没取到`) },
    clip: (id, x) => { const all = of(id).get(called({ path: x.path, text: x.place })) || []; return all.findLast(p => x.end == null || p.t <= x.end) || all[0] },       // as it looked while they spoke
    // Draws what is missing from the report itself, on a page that nobody sees, as wide as the one it was drawn on before, else as a phone. rows: { path, place, wide }
    async draw(id, rows) {
      const left = rows.map(x => ({ path: x.path, text: x.place, wide: x.wide || Math.min(innerWidth, 360) })).filter((x, i, all) => !of(id).has(called(x)) && all.findIndex(y => called(y) === called(x)) === i); if (!left.length) return false
      const paint = async (w, of) => {
        const f = document.createElement('iframe'); f.setAttribute('sandbox', 'allow-scripts'); f.setAttribute('aria-hidden', 'true'); f.tabIndex = -1
        f.style.cssText = `position:fixed;left:0;top:0;border:0;opacity:0;z-index:-1;pointer-events:none;width:${w}px;height:${innerHeight}px`; f.src = SERVICE + '/report/' + id
        let n = of.length; const done = new Promise(ok => f.clipped = () => --n || ok()); for (const x of of) asked(f, x); f.onload = () => setTimeout(() => f.contentWindow?.postMessage({ talk: 'clip', of, unseen: true }, '*'), 300)
        document.body.append(f); await Promise.race([done, wait(8000)]); f.remove()
      }
      await Promise.all([...new Set(left.map(x => x.wide))].map(w => paint(w, left.filter(x => x.wide === w))))
      const mine = of(id); clips.set(id, mine); for (const x of left) if (!mine.has(called(x))) mine.set(called(x), [])
      return true
    },
    async file({ id, title }) {
      const r = await fetch(SERVICE + '/api/file/' + id, { credentials: 'include' }).catch(() => null); if (!r?.ok) throw fault(say`报告没取到`)
      return new File([await r.blob()], title.replace(/[\\/:*?"<>|]/g, ' ') + '.html', { type: 'text/html' })
    },
    async record(id, onLevel, onRows, onDeaf) {
      // Sound is kept from the first moment: the words that come right after the tap count. The screen is not recorded, since
      // its prompt held up the sound, and the report itself tells what is on it.
      const notes = [], mic = await microphone()
      const sid = call('start', { report: id, device: { ua: navigator.userAgent, w: innerWidth, h: innerHeight, screen: false, angle: window.screen.orientation?.angle ?? null } }, { tries: 2 }).then(r => r.session)
      sid.catch(() => {})
      const kept = shelf.begin(id); sid.then(s => kept.write({ sid: s }), () => kept.gone())
      const a = recorder(mic, TYPES, { audioBitsPerSecond: 64000 }, 500, async (n, b, tries) => call('chunk/' + await sid + '/audio/' + n, b, { raw: true, tries, time: 60000 }), kept)
      const t0 = await a.started, { blocks, sections, paths, seen } = logs.get(id) || fresh(), mine = fresh({ blocks, sections, paths, seen, t0, live: true, asked: new Set }), mime = { audio: a.mime() }; logs.set(id, mine)
      for (const f of document.querySelectorAll('iframe')) if (f.src.endsWith('/' + id)) f.contentWindow.postMessage({ talk: 'view' }, '*')             // it says what is on the screen now
      const paper = m => { for (const f of document.querySelectorAll('iframe')) if (f.src.endsWith('/' + id)) f.contentWindow.postMessage(m, '*') }
      paper({ talk: 'aim', on: true })                                                       // a frame stands around what the words will be tied to
      const off = meter(mic, onLevel, on => paper({ talk: 'voice', on }), onDeaf)
      try { await sid } catch (e) { a.halt(); off(); quiet(mic); throw e }
      // What was said about which block, for the app. far: all of it, a few seconds old. close: the last sentences, also the one that is not over.
      let far = [], close = []; const give = () => { const end = far.at(-1)?.end ?? 0; onRows([...far, ...close.filter(r => r.start >= end - .01)]) }
      const tell = async tries => { const { rows } = await call('log/' + await sid, { ...told(mine), mime, notes }, { tries }); if (rows && !mine.t1) { far = rows; give() } }
      mic.getAudioTracks()[0].onmute = () => notes.push('mic muted at ' + (Date.now() - mine.t0))
      const timer = setInterval(() => tell(1).catch(() => {}), 5000), lock = await navigator.wakeLock?.request('screen').catch(() => null)
      const gone = () => mine.events.push({ t: Date.now() - mine.t0, type: document.hidden ? 'hidden' : 'shown' }); document.addEventListener('visibilitychange', gone)
      let over = false, shut = null, known = { from: 0, to: 0 }                                         // where the words belong the service decides, by one rule for here, the check page and the letter;
      const lately = () => {                                                                // it only has to know what was looked at and tapped around those words, and just now. A lost request is made up for by the next
        const all = mine.events.filter(e => /^(look|tap|hold|free)$/.test(e.type)), last = type => all.findLastIndex(e => e.type === type && e.t <= known.from * 1000), hold = last('hold'), first = hold < 0 ? last('look') : Math.min(hold, last('look'))
        return all.filter((e, k) => k >= first && e.t <= known.to * 1000 || k >= all.length - 300).map(({ t, type, id }) => ({ t, type, id }))
      }
      ;(async () => { const s = await sid; while (!over) { await Promise.race([wait(200), new Promise(f => mine.poke = f)]); if (!document.hidden) try {
        const h = await call('heard/' + s, { events: lately(), duration: Date.now() - mine.t0 }, { time: 5000 }); if (over) break
        known = h; close = h.rows || []; give()
      } catch {} } })()
      const end = () => { over = true; paper({ talk: 'aim', on: false }); off(); clearInterval(timer); document.removeEventListener('visibilitychange', gone); quiet(mic); lock?.release().catch(() => {}) }
      return {
        // The microphone closes first, and then another recording can begin. What follows can fail and be called again.
        close() { return shut ||= (async () => { await a.close(); mine.t1 = Date.now(); end(); kept.write({ log: { ...told(mine), mime, notes }, made: a.made() }) })() },
        async stop() { await this.close(); if (kept.row.late) throw late(kept.row.late); try { await a.rest(); await tell(4); await call('finish/' + await sid, { pieces: a.count() }, { tries: 4 }) } catch (e) { if (e.status === 410) await kept.write({ late: e.message }); else if (kept.broken) Object.assign(e, { told: true, message: say`手机存不下这段录音，先别关这一页。${e.message}` }); throw e } kept.gone() },
        async discard() { a.halt(); end(); kept.gone(); if (!kept.row.late) await call('discard/' + await sid, '', { raw: true, tries: 3 }) }
      }
    },
    // Recordings that a page from before could not hand over, because it was closed or had no network. They are stopped as any other; the service knows which sound it has.
    async unsent() {
      return (await shelf.rest()).map(kept => { const { row } = kept; return { id: row.todo, async close() {}, async discard() { kept.gone(); if (row.sid && !row.late) await call('discard/' + row.sid, '', { raw: true, tries: 3 }) },
        async stop() {
          if (row.late) throw late(row.late)
          const put = async some => { if (!row.going) await kept.send(row.n, some.at(-1).k); await call('chunk/' + row.sid + '/audio/' + row.going[0], new Blob(some.map(x => x.b)), { raw: true, tries: 4, time: 60000 }); await kept.sent(row.going[1]) }
          try {
            if (!row.sid) await kept.write({ sid: (await call('start', { report: row.todo }, { tries: 2 })).session })
            const first = row.going && (await kept.left()).filter(x => x.k <= row.going[1]); if (first?.length) await put(first); else row.going = null
            const all = await kept.left(), from = (row.gone ?? 0) + 1, whole = row.made === from - 1 + all.length && all.every((x, i) => x.k === from + i)      // the page ended while they talked, or the phone had no room: the last of it is nowhere, and the letter has to say so
            let some = [], size = 0; for (const x of all) { if (size && size + x.b.byteLength > MOST) { await put(some); some = []; size = 0 } some.push(x); size += x.b.byteLength } if (size) await put(some)
            if (row.log) await call('log/' + row.sid, row.log, { tries: 4 }); await call('finish/' + row.sid, { pieces: row.n + !whole }, { tries: 4 }); if (!whole) backend.onshort?.(row.todo)
          } catch (e) { if (e.status === 410) await kept.write({ late: e.message }); if (e.status !== 404) throw e }                                 // the report is gone: nobody waits for it
          kept.gone()
        } } })
    },
    async retry(id) { await call('retry/' + id, {}, { tries: 2 }) },
    async drop(id, failed) { await call('drop/' + id, { failed }, { tries: 2 }) },
    async draft(id) { near = id; return call('draft/' + id) },
    async place(id, rows) { await call('edit/' + id, Object.fromEntries(rows.map(x => [x.id, { at: { block_id: x.block, path: x.path, target: x.place, section: x.section, was: x.from } }])), { tries: 3 }) },              // what was said, moved to another block
    async edit(id, item, change) { await call('edit/' + id, { [item]: change }, { tries: 3 }) },
    async send(id, shown) { await call('send/' + id, { shown }, { tries: 3, time: 40000 }) },
    async undo(todo, id, of) { await call('undo/' + todo, of ? { of } : {}, { tries: 2, id }) },                          // of: the one change that is taken back. Without it: the verdict
    async verdict(id, value) { await call('verdict/' + id, { verdict: value, log: logs.has(id) ? told(logs.get(id)) : {} }, { tries: 3 }) },
    async dictate(onText, onLevel, onDeaf) {
      const mic = await microphone(); let sid = null, failed = null, over = false
      const id = call('talk/start', { todo: near }, { tries: 2 }).then(r => sid = r.id, e => { failed = e })
      const r = recorder(mic, TYPES, { audioBitsPerSecond: 64000 }, 400, async (n, b, tries) => { await id; if (failed) throw failed; await call('talk/' + sid + '/' + n, b, { raw: true, tries, time: 60000 }) })
      const off = meter(mic, onLevel, null, onDeaf)
      const poll = (async () => { await id; let last = ''; while (!over && sid) { await wait(300); try { const { text } = await call('talk/' + sid); if (!over && text && text !== last) onText(last = text) } catch {} } })()
      const end = () => { over = true; off(); quiet(mic) }
      return {
        async stop() { await r.close(); end(); await r.rest(); await id; if (failed) throw failed; return (await call('talk/' + sid + '/end', '', { raw: true, tries: 2, time: 90000 })).text },
        async cancel() { r.halt(); end(); await id; if (sid) call('talk/' + sid + '/cancel', '', { raw: true }).catch(() => {}) }
      }
    },
    async correct(todo, changes, id) { await call('correct/' + todo, changes, { tries: 2, id }) },                            // a row's new words, { choice }, { text } or { more } for an answer, with `empty` where it shows none, null to take it back

    // ---------- notifications ----------
    async notices() {                                     // what the owner still has to do for them: null, 'install', 'ask', 'off'
      if ('serviceWorker' in navigator) await navigator.serviceWorker.register('/sw.js').catch(() => {})
      const app = navigator.standalone || matchMedia('(display-mode: standalone)').matches
      if (/iPhone|iPad/.test(navigator.userAgent) && !app) return 'install'
      if (!('PushManager' in window)) return null
      if (Notification.permission === 'denied') return app ? 'off' : null
      if (Notification.permission !== 'granted') return 'ask'
      return this.subscribe().then(() => null, () => 'ask')                                // allowed, and yet this device is not known: the bell stays
    },
    async subscribe() {
      if (Notification.permission !== 'granted' && await Notification.requestPermission() !== 'granted') return false
      const { key: KEY } = await call('key'), key = Uint8Array.from(atob(KEY.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(KEY.length / 4) * 4, '=')), c => c.charCodeAt(0))
      await navigator.serviceWorker.register('/sw.js')                                     // it may not have come when the page was opened, and `ready` alone waits for it forever
      const w = await Promise.race([navigator.serviceWorker.ready, wait(10000).then(() => { throw Error('no service worker') })]), s = await w.pushManager.getSubscription() || await w.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key })
      await call('device', s); return true
    }
  }
})()
