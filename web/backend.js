// Everything the app reads and writes. app.html knows only this object.
const backend = (() => {
  const wait = ms => new Promise(f => setTimeout(f, ms))
  let version = null                                                                              // of the page that the service would give now
  // The mark of whoever is signed in, as the last answer said it: another tab can have signed somebody else in. first: whose page this is, by the list that it shows and by nothing else. A service of before names nobody.
  // Every request says for whom it is asked, and the service gives it to nobody else (412): so nothing of another person ever comes onto this page, and nothing said here goes to them. A recording says whose it is itself.
  let me = null, first = null, other = false
  const said = who => { me = who; if (who && first) other ||= who !== first; return who }          // other: somebody else has signed in since this page was opened. It stays so until the page is read anew
  let shown = null; const known = new Promise(f => shown = f)                                     // the list is there: from then on it is known whose page this is
  const marked = (path, as = first) => as ? path + (path.includes('?') ? '&' : '?') + 'as=' + as : path, idOf = f => f.src.split('/').pop().split('?')[0]          // idOf: of the report in a frame
  // It was said to somebody else than who made this recording, or a 404 of a service that names nobody: then it says nothing about the recording.
  const theirs = (e, row) => e.who ? e.who !== row.who : e.status === 404
  // What was said about the app itself has no report that could be gone. That nobody takes it now, before the service has begun a recording of it, is said of the settings: it waits, and they can throw it away. removed: they deleted for good what it was added to.
  const early = (e, row) => !!row.ours && !row.sid && e.status === 404 && !e.removed
  async function call(path, body, { tries = 1, time = 20000, raw, id, page, over, begin, as, owner } = {}) {        // begin(): it is asked for now, also at a second try. id: a request that comes twice is done once. page: what they answer as this page read it, so that nothing from another device since then is overwritten unseen. over(): nobody wants it any more
    for (let i = 1; ; i++) {
      try {
        begin?.()
        const r = await fetch(SERVICE + marked('/api/' + path, as), { credentials: 'include', signal: AbortSignal.timeout(time), ...(body === undefined ? {} : { method: 'POST', headers: { 'X-Talk': '1', ...(id && { 'X-Request': id }), ...(page != null && { 'X-Page': String(page) }) }, body: raw ? body : JSON.stringify(body) }) })
        version = r.headers.get('X-Version') || version; const who = said(r.headers.get('X-Who'))
        if (r.ok) {
          const x = await r.json(), to = as ?? first; if (who && to && who !== to) throw fault(say`登录过期了，重新打开这一页`, { final: true, status: 412, who })          // it was asked before anybody knew whose page this is, or of a service that did not look
          if (owner) { first ||= who; shown() } return x
        }
        const why = (await r.json().catch(() => ({}))).error
        throw Object.assign(fault(r.status === 409 ? say`这一条已经寄走了，在列表里点开它再改` : r.status === 404 ? say`这一项已经不在了` : r.status === 403 ? say`这台设备没有权限` : r.status === 401 || r.status === 412 ? say`登录过期了，重新打开这一页` : (r.status === 429 || r.status === 410) && why ? why : say`出错了：${why || r.status}`), { final: r.status < 500, status: r.status, who, sent: why === 'told', elsewhere: why === 'elsewhere', removed: why === 'removed' })
      } catch (e) {
        const err = e.final !== undefined ? e : fault(navigator.onLine === false ? say`没有网络` : location.hostname.endsWith('.ts.net') ? say`连不上，Tailscale 开了吗？` : say`连不上，过一会再试`)
        if (err.final || i >= tries) throw err
        await wait(400 * 2 ** i); if (over?.()) throw err
      }
    }
  }
  const unique = () => Date.now().toString(36) + Math.random().toString(36).slice(2)                // one for each start of a recording: every try of it carries the same
  const whose = ({ row }) => row.who || ''                                                          // '': one from before, that names nobody: it is asked for whoever is signed in, as then
  // The start of a recording. What was said waits for it: when every answer was lost, whoever needs it next asks anew, under the same number. After a refusal only the person does, by pressing again (press):
  // that overrides what stands there at that moment, and nothing that comes later. What lies on the phone (kept) remembers it. Everything that goes to a recording asks here for its id: once it is thrown away (drop) nobody gets it, and no start leaves any more.
  // drop(tell): tell the service, if it has a recording. Nobody waits for a start that is still on its way: it is told when that is answered.
  const opening = (path, body, kept) => {
    const as = kept && whose(kept)
    let id = kept?.row.id ?? unique(), known = kept?.row.sid, on = known ? Promise.resolve(known) : null, no = kept?.row.no ? fault(kept.row.no, { final: true }) : null, away = false
    const here = sid => { if (away) throw fault('', { final: true }); return sid }, over = () => away
    const start = async () => {
      here(); if (no?.final) throw no
      if (no) on = no = null
      return here(await (on ||= call(path, body, { tries: 2, id, over, as }).then(r => { known = r.session ?? r.id; kept?.write({ sid: known }); return known }, e => {
        no = e; if (e.final && e.status !== 401 && e.status !== 404 && !(kept && theirs(e, kept.row))) kept?.write({ no: e.message }); throw e })))                       // 401: they sign in, and that was all it asked for. 404: the report is gone
    }
    return Object.assign(start, { over, press() { if (no?.final) { on = no = null; kept?.write({ no: null }) } }, shut() { away = true }, async drop(tell) { away = true; if (known) await tell(known); else on?.then(tell).catch(() => {}) }, anew() { on = no = known = null; id = unique() } })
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
  const KINDS = ['look', 'hold', 'tap', 'blocks', 'where', 'swipe', 'view', 'free', 'drop'], name = x => x == null || typeof x === 'string' && x.length <= 60, RATE = 2000
  const fits = (f, m) => {
    const now = Date.now(), t = f.told ||= { at: now, n: 0 }; if (now - t.at > 1000) Object.assign(t, { at: now, n: 0 }); if (++t.n > RATE) return false
    if (!KINDS.includes(m.type) || !Number.isFinite(m.at) || m.at > now + 2000 || !name(m.id)) return false
    if (m.type === 'view') return Array.isArray(m.ids) && m.ids.length <= 200 && m.ids.every(name)
    if (m.type === 'blocks') return [m.blocks, m.sections, m.paths].every(o => { if (!o || typeof o !== 'object') return false; const all = Object.entries(o); return all.length <= 3000 && all.every(([k, v]) => k.length <= 60 && typeof v === 'string' && v.length <= 8000) })
    return true
  }
  addEventListener('message', e => {
    const f = e.data?.talk === 1 && [...document.querySelectorAll('iframe')].find(f => f.contentWindow === e.source), log = f && logs.get(idOf(f))
    if (e.data?.type === 'clip' && f) { keep(f, idOf(f), e.data, !f.clipped && log?.live ? (e.data.at - log.t0) / 1000 : 0); f.clipped?.(); return }
    if (!log || f.clipped || !fits(f, e.data)) return
    const { talk, at, selects, again, ...m } = e.data
    // Drawn now, since the report may look different later. After a tap, or when the page has drawn itself again, it is drawn anew.
    const draw = id => { if (!id || !log.live || log.t1 || log.asked.has(id)) return; log.asked.add(id); const x = { id, path: log.paths[id], text: log.blocks[id] }; asked(f, x); e.source.postMessage({ talk: 'clip', of: [x] }, '*') }
    if (m.type === 'look') draw(log.now = m.id)
    if (m.type === 'hold') draw(m.id)
    if (m.type === 'tap' || m.type === 'blocks') { if (m.type === 'tap') draw(m.id); clearTimeout(log.anew); log.anew = setTimeout(() => { log.asked?.clear(); draw(log.now); if (m.type === 'tap') draw(m.id) }, 500) }
    if (m.type === 'where') { backend.onwhere?.(f, at, m); return }                      // what the app marks has moved
    if (m.type === 'tap') backend.ontap?.(f, selects || again ? { ...m, selects, again } : m, m.id && log.blocks[m.id] && { block: m.id, path: log.paths[m.id], place: log.blocks[m.id].slice(0, 240), section: log.sections[m.id] })
    if (m.type === 'drop') backend.onleft?.(f)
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
  const clips = new Map, filmed = new Map, ours = new Map, called = ({ path, text }) => path + '\n' + text, of = id => clips.get(id) || new Map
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
  const wanted = (signal, mic) => { if (signal?.aborted) { quiet(mic); throw fault('') } }           // asked by whoever waited for the microphone, right before the recording opens: from there on it listens itself
  // They begin to speak, and they pause: heard here within a tenth of a second, while the words take one or two. tell(true), say(false). at: ms, v: how loud the voice is, asked every 20 ms.
  // The numbers were tried on recordings of people who speak. PAUSE is the one of rules.py.
  const PAUSE = 600, voice = tell => { let floor = .001, on = false, last = 0, lately = []
    return (at, v) => { const loud = v > Math.max(.003, floor * 3); floor += (v - floor) * (v < floor ? .2 : .002); lately = [...lately.slice(-6), loud]; if (loud) last = at
      if (!on && lately.filter(Boolean).length > 2) tell(on = true); else if (on && at - last >= PAUSE) { lately = []; tell(on = false) } } }
  // onDeaf(true): the microphone gives nothing at all, not even the noise of a quiet room.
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
    const disk = () => open().then(() => true, () => false)          // asked for once in the life of a page: where it says no, nothing of this page was ever written down
    const run = async (mode, work) => { const t = (await open()).transaction(['row', 'piece'], mode), r = work(t.objectStore('row'), t.objectStore('piece')); return await new Promise((f, no) => { t.oncomplete = () => f(r?.result); t.onerror = t.onabort = () => no(t.error) }) }
    // The row is held by the page that records or sends it: another one leaves it alone.
    const hold = id => new Promise(f => { const none = () => f(() => {}); try { navigator.locks ? navigator.locks.request('sound ' + id, { ifAvailable: true }, l => l ? new Promise(free => f(free)) : f(null)).catch(none) : none() } catch { none() } })
    // n: the number of the next piece. going: the piece that is on its way, and the last bit of sound in it; it goes again under the same number.
    const on = (row, free) => { let last = Promise.resolve(), over = false, broken = false; const then = work => last = over ? last : last.then(work).catch(() => { broken = true }), keep = work => then(() => run('readwrite', work)), write = more => { const now = () => Object.assign(row, more); return keep(s => { s.put(now()) }).then(now) }; return {      // once something could not be kept, for want of room, no more sound is: what lies there has no hole. How far it got is still written down
      get broken() { return broken },
      row, write, add: (k, blob) => then(async () => { const b = await blob.arrayBuffer(); if (!broken) await run('readwrite', (_, p) => { p.put(b, [row.id, k]) }) }), send: (n, to) => write({ n: n + 1, going: [n, to] }),
      sent: to => { const now = () => Object.assign(row, { going: null, gone: to }); return keep((s, p) => { p.delete(IDBKeyRange.bound([row.id], [row.id, to])); s.put(now()) }).then(now) },
      async left() { const ks = await run('readonly', (_, p) => p.getAllKeys(from(row.id))), bs = await run('readonly', (_, p) => p.getAll(from(row.id))); return bs.map((b, i) => ({ k: ks[i][1], b })) },
      // thrown: they threw it away. What cannot be deleted then is marked before anybody else may have it; and if that cannot be written either, it stays held, and is said: it would come back.
      gone: thrown => { let no = null; over = false; const end = then(async () => { try { await run('readwrite', (s, p) => { s.delete(row.id); p.delete(from(row.id)) }) } catch (e) { if (thrown && await disk()) try { row.thrown = true; await run('readwrite', s => s.put(row)) } catch { no = e; return } } (await free)?.() }); over = true; return end.then(() => { if (no) throw no }) },
      // Thrown away, or not: written also after the row was let go, and only if it is still there. What cannot be written is said: it would come back.
      async mark(thrown) { await last; row.thrown = thrown; if (await disk() && await run('readonly', s => s.get(row.id))) await run('readwrite', s => s.put(row)) },
      leave: () => { const end = then(async () => (await free)?.()); over = true; return end } } }                 // it stays where it is, for whoever may have it. gone: what comes after it, such as the last bit of sound of a recording that was thrown away, is not kept
    return { begin(todo) { const row = { id: unique(), todo, who: first, sid: null, n: 0, going: null }, it = on(row, hold(row.id)); it.write(); return it },
      // Only those of whoever is signed in. The others stay as they are, and nobody hears of them.
      async rest() { return (await Promise.all((await run('readonly', s => s.getAll()).catch(() => [])).map(async row => { const free = await hold(row.id); if (!free) return; const it = on(row, free); if (await own(it)) return it; if (row.thrown && row.who && first && row.who !== first) await it.mark(false).catch(() => {}); await it.leave() }))).filter(Boolean) } }
  })()
  // Without a mark on both sides the report says whose it is: only the one it belongs to is given it, and only on a page of their own: somebody else can sign in while it is asked. Reading that changes nothing, and the answer is not waited for to its end.
  const there = async (path, time = 20000) => { const c = new AbortController, t = setTimeout(() => c.abort(), time), r = await fetch(SERVICE + path, { credentials: 'include', signal: c.signal }).catch(() => null); clearTimeout(t); c.abort(); return r }
  // What was said about the app itself belongs to no report whose owner could be asked for: there only the name that was written down counts.
  const where = row => (row.ours ? '/api/pictures/' : '/api/file/') + row.todo
  const own = async ({ row, write }) => { if (row.who && first) return row.who === first; const r = await there(where(row)), who = r && said(r.headers.get('X-Who')); if (row.ours && who) return who === row.who; if (who && r.ok) await write({ who }); return !!r?.ok && (!who || who === first) }
  // Thrown away: on a page that stayed open while somebody else signed in, it is not theirs to delete. So it is asked each time, and it is deleted only when its owner is there. Says whether it was thrown away.
  // When nobody can say who is there, for want of a network, a service or a sign-in, the press is written down and the recording stays silent: whoever opens the app next lets it go if it is theirs. If it is not, it may have been their press, and the mark is taken away.
  const bin = async kept => {
    const { row } = kept, r = await there(where(row), 8000), now = r?.headers.get('X-Who'); if (now) said(now)
    if (now && row.who ? now === row.who : !other && !row.ours && r?.ok) { await kept.gone(true); return true }
    const unknown = !now && !other && (!r || r.status === 401 || r.status >= 500)
    if (unknown || row.thrown) await kept.mark(unknown)
    await kept.leave().catch(() => {}); return unknown }
  // The service takes no more of this recording. It lies here until the person throws it away, and is not sent again.
  const late = text => fault(text, { final: true, status: 410 })
  // Pieces leave one after another. What waited meanwhile leaves together, but never more than MOST at once: a weak line has to get a piece through
  // within its time, or the same one would go again and again. A piece whose answer was lost goes again as it was, under the same number.
  const MOST = 64000
  function recorder(stream, types, options, every, put, kept) {
    const type = types.find(CAN), r = new MediaRecorder(stream, { ...(type ? { mimeType: type } : {}), ...options }), left = [], said = []; let n = 0, k = 0, going = null, running = null
    const started = new Promise(f => r.onstart = () => f(Date.now())), done = new Promise(f => r.onstop = f)
    const next = () => { let i = 0, size = 0; do size += left[i++][1].size; while (i < left.length && size + left[i][1].size <= MOST); const all = left.splice(0, i); return [n++, new Blob(all.map(x => x[1]), { type: r.mimeType }), all.at(-1)[0]] }
    const all = async tries => { while (going || left.length) { if (!going) { going = next(); if (kept) await Promise.race([kept.send(going[0], going[2]), wait(1000)]) } const [i, b, to] = going; await put(i, b, tries); kept?.sent(to); going = null } }
    const flush = tries => running ||= all(tries).finally(() => running = null)                  // one at a time, and it takes everything that waits
    r.ondataavailable = e => { if (e.data.size) { left.push([++k, e.data]); kept ? kept.add(k, e.data) : said.push([k, e.data]); flush(3).catch(() => {}) } }
    r.start(every)
    return { started, mime: () => r.mimeType, count: () => n, made: () => k, async close() { if (r.state !== 'inactive') r.stop(); await Promise.race([done, wait(4000)]) }, async rest() { await running?.catch(() => {}); await flush(4) }, anew() { left.splice(0, left.length, ...said); n = 0; going = null }, halt() { r.ondataavailable = null; left.length = 0; going = null; if (r.state !== 'inactive') r.stop() } }
  }
  const quiet = stream => stream?.getTracks().forEach(t => t.stop())

  // The size of the window and what the phone keeps for itself at each side, for the service's log.
  const view = () => { const e = document.createElement('i'); e.style.cssText = 'position:fixed;visibility:hidden;padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left)'; document.body.append(e); const p = getComputedStyle(e).padding.replaceAll('px', '').replaceAll(' ', ','); e.remove(); return innerWidth + 'x' + innerHeight + '-' + p + '-' + screen.width + 'x' + screen.height }
  const tidy = done => { for (const l of done.entries) for (const x of l.rows || []) if (x.about) x.about = split(x.about)[0]; return done }
  let badge = {}, lists = 0, newest = 0                      // newest: which of the lists asked for the number on the icon is from. One that comes late does not put an older number there
  return {
    get version() { return version },
    get other() { return other },
    get mine() { return first },                                                                  // the mark of whoever's page this is, once the list is there
    // What is finished, a page at a time. before: the `next` of the page above. With words also `waiting`: the reports that still wait and have them
    async past({ words, tag, before, todo }) { return tidy(await call('archive?' + new URLSearchParams(Object.entries({ words, tag, before, todo }).filter(x => x[1])), undefined, { tries: 2 })) },
    async load() {
      let nth; const when = performance.now(), signIn = e => { if (e.status === 401 && backend.leave?.(when) !== false) { if (typeof born === 'object') born?.gone?.(); location.replace(SERVICE + '/sign-in?next=' + encodeURIComponent(location.pathname)) } throw e }
      const d = await call('home?list&' + view(), undefined, { tries: 2, owner: true, begin: () => nth = ++lists }).catch(signIn)
      for (const s of d.surveys) for (const q of s.questions) { plain(q).id = s.id + '/' + q.id; q.page = s.page; labels.set(q.id, q.options.map(o => o.label)); if (q.saved?.choice && q.saved.text) q.saved = { text: q.saved.choice + '\n' + q.saved.text } }
      tidy(d.done)
      const n = d.surveys.length + d.docs.filter(x => x.stage !== 'working' && !backend.leaving?.(x.id)).length
      if (nth > newest && (newest = nth) && (n !== badge.n || Date.now() - badge.at > 60000)) { badge = { n, at: Date.now() }; navigator.setAppBadge?.(n).catch(() => {}) }          // not at every list. But again after a minute: a notification sets it too (sw.js), and this page does not hear of that
      return d
    },
    async questions(id) { return (await call('questions/' + id, undefined, { tries: 2 })).map(plain) },                           // of a questionnaire that was answered, as they were asked
    async save(survey, question, answer, page) { const [t, q] = cut(question); near = t; await call('save/' + t + '/' + encodeURIComponent(q), apart(question, answer), { tries: 3, page }) },
    // notice: an announcement is everybody's, so to open it says for whom, and it is asked before whether that is still so. A report of theirs is nobody else's anyway, and its own scripts would see the mark.
    async report(id, notice) {
      near = id; logs.set(id, fresh()); if (!notice) return SERVICE + '/report/' + id
      const r = await there(marked('/api/file/' + id)); if (r) said(r.headers.get('X-Who')); if (r?.status === 412 || other) throw fault(say`登录过期了，重新打开这一页`); return SERVICE + marked('/report/' + id)
    },
    async has(id) { const r = await there('/report/' + id); if (r?.ok || r?.status === 404) return r.ok; throw fault(say`报告没取到`) },
    clip: (id, x) => { if (ours.has(id)) return ours.get(id).get(x.id); const all = of(id).get(called({ path: x.path, text: x.place })) || []; return all.findLast(p => x.end == null || p.t <= x.end) || all[0] },       // as it looked while they spoke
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
    // The pictures of what was said about the app itself were drawn while they spoke, and the service keeps them. True when there are some that the page does not show yet.
    // The service says which belongs to which row, here as in the letter. They may speak once more: then there are new ones. missing: whose picture is not here; it is asked once for the same ones.
    async pictures(id, missing) {
      const key = missing.map(x => x.id).join(); if (!missing.length || filmed.get(id) === key) return false; filmed.set(id, key)
      const got = await call('pictures/' + id, undefined, { tries: 2 }).catch(() => null); if (!got) { filmed.delete(id); return false }
      const mine = new Map; ours.get(id)?.forEach(x => URL.revokeObjectURL(x.url)); ours.set(id, mine)
      for (const { png, w, h, whole, items } of Object.values(got).flat()) { const b = Uint8Array.from(atob(png), c => c.charCodeAt(0)).buffer; if (!size(b)) continue; const x = { url: URL.createObjectURL(new Blob([b], { type: 'image/png' })), w, h, whole }; for (const i of items) mine.set(i, x) }
      return mine.size > 0
    },
    async file({ id, title }) {
      const r = await fetch(SERVICE + marked('/api/file/' + id), { credentials: 'include' }).catch(() => null); if (r) said(r.headers.get('X-Who')); if (!r?.ok) throw fault(say`报告没取到`)
      return new File([await r.blob()], title.replace(/[\\/:*?"<>|]/g, ' ') + '.html', { type: 'text/html' })
    },
    // signal: they threw it away before this gave a handle
    // eye: what they speak about is this app and no report (own.js). It says what is looked at in place of the report, and gives the pictures.
    async record(id, onLevel, onRows, onDeaf, signal, eye) {
      // Sound is kept from the first moment: the words that come right after the tap count. The screen is not recorded, since
      // its prompt held up the sound, and the report itself tells what is on it.
      const notes = [], mic = await microphone(); wanted(signal, mic); if (other) { quiet(mic); throw fault(say`登录过期了，重新打开这一页`) } const kept = shelf.begin(id); if (eye) kept.write({ ours: true });
      const start = opening('start', { report: id, ...(eye && { feedback: true }), device: { ...(eye && { version: VERSION }), ua: navigator.userAgent, w: innerWidth, h: innerHeight, screen: false, angle: window.screen.orientation?.angle ?? null } }, kept); start().catch(() => {})
      const a = recorder(mic, TYPES, { audioBitsPerSecond: 64000 }, 500, async (n, b, tries) => call('chunk/' + await start() + '/audio/' + n, b, { raw: true, tries, time: 60000, over: start.over, as: whose(kept) }), kept)
      const paper = eye ? m => m.talk === 'voice' && eye.voice(m.on) : m => { for (const f of document.querySelectorAll('iframe')) if (idOf(f) === id) f.contentWindow.postMessage(m, '*') }
      let over = false, off = null, timer = null, gone = null, lock = null
      const end = () => { over = true; paper({ talk: 'aim', on: false }); off?.(); clearInterval(timer); document.removeEventListener('visibilitychange', gone); quiet(mic); lock?.release().catch(() => {}) }
      const discard = async () => { a.halt(); end(); start.shut(); if (await bin(kept)) await start.drop(async sid => { if (!kept.row.late) await call('discard/' + sid, '', { raw: true, tries: 3, as: whose(kept) }) }) }
      signal?.addEventListener('abort', () => discard().catch(() => {}))
      const spare = async e => { const heard = (e.status === 401 || early(e, kept.row) || theirs(e, kept.row)) && (mine.t1 = Date.now(), await kept.write({ log: { ...told(mine), mime, notes } }), await kept.left().catch(() => [0])).length; await (heard ? kept.leave() : kept.gone()) }          // refused, but not to them, or for want of a sign-in: what they have said by then leaves later, as from a page that was closed: the last bit is missing
      const t0 = await a.started; if (over) throw fault('')
      const { blocks, sections, paths, seen } = logs.get(id) || fresh(), mine = fresh({ blocks, sections, paths, seen, t0, live: true, asked: new Set }), mime = { audio: a.mime() }; logs.set(id, mine)
      eye?.into(Object.assign(({ type, blocks: b, sections: s, paths: p, ...m }) => { if (type === 'blocks') { Object.assign(mine.blocks, b); Object.assign(mine.sections, s); Object.assign(mine.paths, p); return } if (!over) mine.events.push({ t: Date.now() - t0, type, ...m }); if (type === 'tap') mine.poke?.() }, { at: () => (Date.now() - t0) / 1000 }))
      paper({ talk: 'view' })                                                                // it says what is on the screen now
      paper({ talk: 'aim', on: true })                                                       // a frame stands around what the words will be tied to
      off = meter(mic, onLevel, on => paper({ talk: 'voice', on }), onDeaf)
      try { await start() } catch (e) { if (e.final) { a.halt(); end(); if (!start.over()) void spare(e); throw e } }                // without a network they go on talking, as when it fails later: what was said since the tap lies here
      if (over) throw fault('')                                                              // or they threw it away meanwhile
      // What was said about which block, for the app. far: all of it, a few seconds old. close: the last sentences, also the one that is not over.
      let far = [], close = []; const give = () => { const end = far.at(-1)?.end ?? 0; onRows([...far, ...close.filter(r => r.start >= end - .01)]) }
      const tell = async tries => { const { rows } = await call('log/' + await start(), { ...told(mine), mime, notes }, { tries, over: start.over, as: whose(kept) }); if (rows && !mine.t1) { far = rows; give() } }
      mic.getAudioTracks()[0].onmute = () => notes.push('mic muted at ' + (Date.now() - mine.t0))
      timer = setInterval(() => tell(1).catch(() => {}), 5000); navigator.wakeLock?.request('screen').then(l => over ? l.release() : lock = l).catch(() => {})
      gone = () => mine.events.push({ t: Date.now() - mine.t0, type: document.hidden ? 'hidden' : 'shown' }); document.addEventListener('visibilitychange', gone)
      let shut = null, known = { from: 0, to: 0 }                                         // where the words belong the service decides, by one rule for here, the check page and the letter;
      const lately = () => {                                                                // it only has to know what was looked at and tapped around those words, and just now. A lost request is made up for by the next
        const all = mine.events.filter(e => /^(look|tap|hold|free|drop)$/.test(e.type)), last = type => all.findLastIndex(e => e.type === type && e.t <= known.from * 1000), hold = last('hold'), first = hold < 0 ? last('look') : Math.min(hold, last('look'))
        return all.filter((e, k) => k >= first && e.t <= known.to * 1000 || k >= all.length - 300).map(({ t, type, id, all }) => ({ t, type, id, ...(all ? { all } : {}) }))
      }
      ;(async () => { while (!over) { await Promise.race([wait(200), new Promise(f => mine.poke = f)]); if (!document.hidden) try {
        const h = await call('heard/' + await start(), { events: lately(), duration: Date.now() - mine.t0 }, { time: 5000, as: whose(kept) }); if (over) break
        known = h; close = h.rows || []; give()
      } catch {} } })()
      return {
        // The microphone closes first, and then another recording can begin. What follows can fail and be called again.
        close() { return shut ||= (async () => { await a.close(); mine.t1 = Date.now(); end(); await Promise.race([kept.write({ log: { ...told(mine), mime, notes }, made: a.made() }), wait(1000)]) })() },          // the last of it lies here before the page may leave
        press: start.press,
        async stop() { await this.close(); if (kept.row.late) throw late(kept.row.late); try { await start(); await a.rest(); await tell(4); const film = await eye?.film(); if (film?.length) await call('pictures/' + await start(), film, { tries: 2, time: 60000, over: start.over, as: whose(kept) }).catch(() => {}); await call('finish/' + await start(), { pieces: a.count() }, { tries: 4, over: start.over, as: whose(kept) }) } catch (e) { if (e.status === 410) await kept.write({ late: e.message }); else if (kept.broken) throw fault(say`手机存不下这段录音，先别关这一页。${e.message}`, { status: e.status }); throw e } kept.gone() },
        discard
      }
    },
    // Recordings that a page from before could not hand over, because it was closed or had no network. They are stopped as any other; the service knows which sound it has.
    async unsent() {
      const all = await shelf.rest(); if (other) { await Promise.all(all.map(kept => kept.leave())); return [] }          // somebody else has signed in while it was asked whose they are
      const back = all.map(kept => { const { row } = kept, start = opening('start', { report: row.todo, ...(row.ours && { feedback: true }) }, kept); return { id: row.todo, ours: row.ours, press: start.press, async close() {}, async discard() { start.shut(); if (await bin(kept)) await start.drop(async sid => { if (!row.late) await call('discard/' + sid, '', { raw: true, tries: 3, as: whose(kept) }) }) },
        async stop() {
          if (row.late) throw late(row.late)
          const put = async some => { if (!row.going) await kept.send(row.n, some.at(-1).k); await call('chunk/' + await start() + '/audio/' + row.going[0], new Blob(some.map(x => x.b)), { raw: true, tries: 4, time: 60000, over: start.over, as: whose(kept) }); await kept.sent(row.going[1]) }
          try {
            await start()
            const first = row.going && (await kept.left()).filter(x => x.k <= row.going[1]); if (first?.length) await put(first); else row.going = null
            const all = await kept.left(), from = (row.gone ?? 0) + 1, whole = row.made === from - 1 + all.length && all.every((x, i) => x.k === from + i)      // the page ended while they talked, or the phone had no room: the last of it is nowhere, and the letter has to say so
            let some = [], size = 0; for (const x of all) { if (size && size + x.b.byteLength > MOST) { await put(some); some = []; size = 0 } some.push(x); size += x.b.byteLength } if (size) await put(some)
            if (row.log) await call('log/' + await start(), row.log, { tries: 4, over: start.over, as: whose(kept) }); await call('finish/' + await start(), { pieces: row.n + !whole }, { tries: 4, over: start.over, as: whose(kept) }); if (!whole) backend.onshort?.(row.todo)
          } catch (e) { if (theirs(e, row)) return kept.leave(); if (e.status === 410) await kept.write({ late: e.message }); if (early(e, row)) throw fault(say`连不上，过一会再试`, { status: 404 }); if (e.status !== 404) throw e }                                 // the report is gone: nobody waits for it
          kept.gone()
        } } })
      return back.filter((one, i) => !all[i].row.thrown || void one.discard().catch(() => {}))          // thrown away when nobody could say whose it is: now it goes, and nobody hears of it
    },
    async retry(id) { await call('retry/' + id, {}, { tries: 2 }) },
    async drop(id, recordings, failed, request) { await call('throw/' + id, { recordings, failed }, { tries: 2, id: request }) },          // as `drops` of the draft named them. failed: they were seen as not understood
    async draft(id) { near = id; return call('draft/' + id) },
    async place(id, rows, page) { await call('edit/' + id, Object.fromEntries(rows.map(x => [x.id, { at: { block_id: x.block, path: x.path, target: x.place, section: x.section, was: x.from } }])), { tries: 3, page }) },              // what was said, moved to another block
    async edit(id, item, change, page) { await call('edit/' + id, { [item]: change }, { tries: 3, page }) },
    async send(id, shown, page) { await call('send/' + id, { shown, page }, { tries: 3, time: 40000 }) },
    async say(text, request) { return (await call('say', { text, request_id: request }, { tries: 2 })).id },          // to no agent in particular
    async unsay(id) { return (await call('say/' + id + '/drop', {}, { tries: 2 })).heard },          // whether an agent may have it already
    async board(id) { return (await call('said/' + id + '/board', undefined, { tries: 2 })).lines },          // what the sessions wrote below something they said; id: of the sentence, or of its report
    async dropNumber(id) { await call('number/' + id + '/drop', {}, { tries: 2 }) },
    async undoNumber(id) { try { await call('number/' + id + '/undo', {}, { tries: 2 }) } catch (e) { throw e.status === 409 ? fault(say`放不回来了，位置给了别的指标`, { final: true, status: 409 }) : e } },
    async undo(todo, id, of) { await call('undo/' + todo, of ? { of } : {}, { tries: 2, id }) },                          // of: the one change that is taken back. Without it: the verdict
    async verdict(id, value) { await call('verdict/' + id, { verdict: value, log: logs.has(id) ? told(logs.get(id)) : {} }, { tries: 3 }) },
    async dictate(onText, onLevel, onDeaf, about, signal) {
      const mic = await microphone(); wanted(signal, mic); const todo = about === null ? null : about || near, open = opening('talk/start', { todo }); let over = false, no, pressed = false, again = 0
      // There is nothing left to speak with: the microphone closes as soon as that is known, whichever try it was the answer to. Only what begins is refused; what has begun is heard to its end (no: null from then on).
      let tell; const refused = new Promise(f => tell = f), start = Object.assign(async () => { try { const id = await open(); if (no === undefined) tell(no = null); return id } catch (e) { if (e.status === 429 && no === undefined) { tell(no = e); r.halt(); end() } throw e } }, open); start().catch(() => {})
      const r = recorder(mic, TYPES, { audioBitsPerSecond: 64000 }, 400, async (n, b, tries) => { try { await call('talk/' + await start() + '/' + n, b, { raw: true, tries, time: 60000, over: start.over }) } catch (e) { anew(e) } })
      // Without sound for 90 seconds the service lets go of it: all of it goes into a new one, one for each such gap, and one for each press of Stop (again: not before). The service opens it only for the person whose to-do this is: somebody else may have signed in meanwhile. about null: words that belong to no to-do. Then the mark of whom this page is for has to do, which every request bears.
      const anew = e => { if (e.status !== 404 || !todo && about !== null || Date.now() < again) throw e; again = pressed ? Infinity : Date.now() + 90000; start.anew(); r.anew() }
      const off = meter(mic, onLevel, null, onDeaf)
      const poll = (async () => { let last = ''; while (!over) { await wait(300); try { const { text } = await call('talk/' + await start()); if (!over && text && text !== last) onText(last = text) } catch {} } })()
      const end = () => { over = true; off(); quiet(mic) }
      const cancel = async () => { r.halt(); end(); await start.drop(sid => { call('talk/' + sid + '/cancel', '', { raw: true }).catch(() => {}) }) }
      signal?.addEventListener('abort', cancel)
      return {
        refused, get no() { return no },                                                        // the fault, or null
        async stop() {
          start.press(); pressed = true; again = 0; await r.close(); end(); await start(); await r.rest(); const words = async () => (await call('talk/' + await start() + '/end', '', { raw: true, tries: 2, time: 90000 })).text
          try { return await words() } catch (e) { anew(e); await r.rest(); return await words() }
        },
        cancel
      }
    },
    async correct(todo, changes, id, untold, page) { return (await call('correct/' + todo + (untold ? '?untold' : ''), changes, { tries: 2, id, page })).left },                            // a row's new words, { choice }, { text } or { more } for an answer, with `empty` where it shows none, null to take it back. untold: they were not asked, because it was not told yet. When it was, the service refuses, and the fault says `sent`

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
      await known                                                                         // this device is made known to whoever the page belongs to
      const { key: KEY } = await call('key'), key = Uint8Array.from(atob(KEY.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(KEY.length / 4) * 4, '=')), c => c.charCodeAt(0))
      await navigator.serviceWorker.register('/sw.js')                                     // it may not have come when the page was opened, and `ready` alone waits for it forever
      const w = await Promise.race([navigator.serviceWorker.ready, wait(10000).then(() => { throw Error('no service worker') })]), s = await w.pushManager.getSubscription() || await w.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key })
      await call('device', s); return true
    }
  }
})()
