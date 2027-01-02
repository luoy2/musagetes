// Runs inside the sandboxed report: says what is visible, what was tapped and where the blocks are that the app marks. It cannot reach the
// page around it, and it leaves the report as it was sent: no attribute, no style, no element. What is drawn over it, the app draws outside.
(() => {
  // The report's own scripts may use any name for themselves, so what we need of the window is taken before they run.
  const { parent, performance, CSS } = window, [setTimeout, clearTimeout, requestAnimationFrame, cancelAnimationFrame, getComputedStyle, addEventListener, scrollBy, getSelection] = ['setTimeout', 'clearTimeout', 'requestAnimationFrame', 'cancelAnimationFrame', 'getComputedStyle', 'addEventListener', 'scrollBy', 'getSelection'].map(n => window[n].bind(window))
  // A page's rules do not cover WebRTC, which could carry the report out. Without these names there is no way to start it,
  // and a page inside the report, which would have them again, runs no scripts.
  for (const k of ['RTCPeerConnection', 'webkitRTCPeerConnection']) try { Object.defineProperty(window, k, { value: undefined }) } catch {}
  const still = new WeakSet(), hush = n => { for (const f of n.matches?.('iframe') ? [n] : n.querySelectorAll?.('iframe') || []) if (!still.has(f)) { still.add(f); f.setAttribute('sandbox', ''); const c = f.cloneNode(); still.add(c); f.replaceWith(c) } }
  new MutationObserver(l => l.forEach(m => m.addedNodes.forEach(hush))).observe(document, { childList: true, subtree: true })
  for (const k of ['localStorage', 'sessionStorage']) { const m = new Map(); try { Object.defineProperty(window, k, { value: { getItem: x => m.has(x) ? m.get(x) : null, setItem: (x, v) => m.set(x, String(v)), removeItem: x => m.delete(x), clear: () => m.clear(), key: i => [...m.keys()][i] ?? null, get length() { return m.size } } }) } catch {} }
  const say = m => parent.postMessage({ talk: 1, at: Date.now(), ...m }, '*'), txt = (e, n) => (e?.alt || e?.innerText || e?.textContent || '').replace(/\s+/g, ' ').trim().slice(0, n)
  const SEL = 'h1,h2,h3,h4,h5,p,li,tr,blockquote,figure,pre,dt,dd,summary,label,button,svg,img[alt]'
  let blocks = [], name = new Map, called = new Map, before = new Map, holders = new WeakMap, timer          // name: which block is called what. before: names that blocks had until their text changed
  const el = n => called.get(n) || (name.has(before.get(n)) ? before.get(n) : undefined), block = e => { for (; e; e = e.parentElement) if (name.has(e)) return e; return null }
  Object.defineProperty(window, '__talk', { value: { name: e => name.get(e), of: n => called.get(n), find: x => find(x), all: () => blocks } })          // for clip.js
  // A letter keeps the words of a block and where it stood, not its name. What is not surely the same is not found.
  const find = ({ path, text }) => { let e = null; try { e = path && document.querySelector(path) } catch {}; if (!e || txt(e, 240) !== text) { const same = blocks.filter(x => txt(x, 240) === text); e = same.length === 1 ? same[0] : null } return e }
  const hash = t => { let h = 5381; for (const c of t) h = (h * 33 ^ c.codePointAt(0)) >>> 0; return h.toString(36) }
  // The anchor comes from the content, so the same paragraph keeps its name in the next version of the report and when it is drawn again.
  let told = ''
  // Where a block stands in the page, so that the agent finds it in its own HTML.
  const path = e => { const out = []; for (; e && e !== document.body && e !== document.documentElement; e = e.parentElement) { if (e.id) { out.unshift('#' + CSS.escape(e.id)); break } const t = e.localName, same = [...e.parentElement?.children || []].filter(x => x.localName === t); out.unshift(same.length > 1 ? `${t}:nth-of-type(${same.indexOf(e) + 1})` : t) } return out.join(' > ') }
  // A name belongs to its block as long as that is in the page, also after its text has changed: else another one with the same words would inherit it, and what was said and tapped there.
  const scan = () => { const names = new Set(), words = {}, sections = {}, paths = {}; let sec = ''; const old = called, is = name, others = (n, e) => [old.get(n), before.get(n)].some(x => x?.isConnected && x !== e); blocks = []; name = new Map; called = new Map; holders = new WeakMap
    for (const e of document.querySelectorAll(SEL)) { const t = txt(e, 240); if (!t || blocks.length >= 3000) continue
      const h = hash(e.tagName + t), was = is.get(e); let n = was?.split('-')[0] === h ? was : h, k = 2; while (names.has(n) || others(n, e)) n = h + '-' + k++; names.add(n); name.set(e, n); called.set(n, e); blocks.push(e)
      if (/^H[1-4]$/.test(e.tagName)) sec = txt(e, 80); words[n] = t; sections[n] = sec; paths[n] = path(e) }
    if (before.size > 5000) before.clear(); for (const [n, e] of old) if (name.has(e) && name.get(e) !== n) before.set(n, e)
    const all = JSON.stringify([words, sections]); if (all === told) return false; told = all; say({ type: 'blocks', blocks: words, sections, paths }); return true }
  const section = e => { let best = ''; for (const h of document.querySelectorAll('h1,h2,h3,h4')) { if (h.compareDocumentPosition(e) & 4 || h === e) best = txt(h, 80); else break } return best }
  const across = r => r.height && r.right > 0 && r.left < window.innerWidth   // a strip swiped sideways holds blocks that are off the screen
  let shown; const view = force => { const seen = blocks.filter(e => { const r = e.getBoundingClientRect(); return across(r) && r.bottom > 0 && r.top < window.innerHeight }).slice(0, 60); const ids = seen.map(e => name.get(e)); if (force || shown !== (shown = ids.join())) say({ type: 'view', ids, section: seen[0] ? section(seen[0]) : '' }) }
  // Where they look: at the block they tapped. Without one at the mouse, while it is over the report. Else the visual centre, a little above the middle of the screen, where reading happens; of a report that is on the screen as a whole, no block.
  // point: that block now, at every picture. look: the one they rested at, for the log.
  let last, due, mouse, aimed = null, drawn = 0, tapped = null, resting = 0
  // tapped: it is what they speak about, through pauses and sentences, until they tap it again, scroll on by a quarter of the screen, or nothing of it is to be seen. Once something was said over it
  // (said), also until the mouse has moved (left) and rests on another one. e: the block itself while it is in the page, whatever it is called by now; drawn anew it is known by its name (id).
  // lies: how far the page is scrolled and where the block stands. Only where both have changed they scrolled: what opens above it moves it too.
  // drop: they let go of it. The log says when, or the tap would still claim what they say next.
  const drop = () => { say({ type: 'drop' }); return tapped = null }
  const lies = e => { let y = 0; for (let p = e; p; p = p.parentElement) y += p.scrollTop; return [y, e.getBoundingClientRect().top] }
  const theirs = () => { if (!tapped) return null; if (!tapped.e?.isConnected) tapped.e = el(tapped.id); const e = tapped.e; if (e && !e.isConnected) return tapped.id          // drawn anew: what it is now is known in a moment
    const b = e && box(e), at = b && lies(e); if (at) tapped.lies ||= at
    if (at && b[0] < window.innerWidth && b[0] + b[2] > 0 && b[1] < window.innerHeight && b[1] + b[3] > 0 && !at.every((y, i) => Math.abs(y - tapped.lies[i]) > window.innerHeight / 4)) return tapped.id = name.get(e) || tapped.id
    return drop() }
  const point = () => theirs() || under()
  const rested = () => { const b = tapped?.left && mouse && block(document.elementFromPoint(mouse.x, mouse.y)); if (b && b !== tapped.e) { drop(); look() } else if (tapped) tapped.left = false }
  const over = (x, y) => { if (tapped?.said && (x !== mouse?.x || y !== mouse.y)) tapped.left = true; mouse = { x, y }; if (hold?.guess && performance.now() - hold.since < LATE) hold.came = true; clearTimeout(resting); resting = setTimeout(() => { resting = 0; if (!hold) rested() }, SETTLE); soon() }
  // All of it is on the screen, and nothing in it scrolls: where they look cannot be told, so without a mouse or a tap it is said of the whole report.
  const whole = () => ![document.documentElement, document.body].some(p => p?.scrollHeight > window.innerHeight + 2 || p?.scrollWidth > window.innerWidth + 2)
    && ![...new Set(blocks.flatMap(e => [e, ...held(e)]))].some(p => p.scrollHeight > p.clientHeight + 2 && /auto|scroll/.test(getComputedStyle(p).overflowY) || p.scrollWidth > p.clientWidth + 2 && /auto|scroll/.test(getComputedStyle(p).overflowX))
  const under = () => { if (!mouse && whole()) return null; const x = mouse ? mouse.x : window.innerWidth / 2, y = mouse ? mouse.y : window.innerHeight * .42; let b = block(document.elementFromPoint(x, y))
    if (!b) { let best = 1e9; const far = r => across(r) ? Math.hypot(mouse ? Math.max(r.left - x, 0, x - r.right) : 0, Math.max(r.top - y, 0, y - r.bottom)) : 1e9
      for (const e of blocks) if (far(e.getBoundingClientRect()) < best) { const r = clip(e), d = r.right > r.left && r.bottom > r.top ? far(r) : 1e9; if (d < best) { best = d; b = e } } if (best > window.innerHeight / 2) b = null }
    return name.get(b) || null }
  const look = () => { due = 0; const i = point(); if (i !== last) say({ type: 'look', id: last = i }); aimed = i; where() }
  const soon = () => { due ||= setTimeout(look, 120); if (aim) { moved = performance.now(); drawn ||= requestAnimationFrame(() => { drawn = 0; aimed = point(); where() }) } }
  for (const k of ['pointermove', 'pointerdown']) addEventListener(k, e => { if (e.pointerType === 'mouse') over(e.clientX, e.clientY); else away() }, { passive: true, capture: true })
  const away = () => { if (mouse) { mouse = null; if (hold) hold.came = false; soon() } }; document.documentElement.addEventListener('pointerleave', away)
  // While the person talks, a frame shows which block their words are tied to, and what was said about is circled. The app hears where
  // they stand at every frame in which something moved. After a second of rest it is enough to look five times a second.
  // voice: they begin to speak, and in the same moment the frame stays where it is until they pause. A mouse or a page still
  // under way comes to rest first, for no longer than SETTLE. Only a tap moves it then, and what was tapped keeps it (point). What it held, and when, is in the log: by that the service ties the words.
  // guess: they spoke with no mouse over the report and nothing tapped, so the frame stands where we take them to look. A mouse that comes within LATE (came) knows better:
  // once it rests the frame goes there, in one move, and with it what they have said since they began.
  const SETTLE = 400, LATE = 1500
  let aim = false, hold = null, moved = 0, said = [], round = 0, now = null, until = 0, sent = '', drew = 0, stands = 2, next, slow, rest = 0
  const held = e => { let l = holders.get(e); if (!l) { l = []; for (let p = e.parentElement; p && p !== document.body && p !== document.documentElement; p = p.parentElement) if (getComputedStyle(p).overflow !== 'visible') l.push(p); holders.set(e, l) } return l }
  // What lies over a block at this point: something that was placed there. A picture the text flows around is not.
  const ALL = { top: -1e9, bottom: 1e9 }, above = (e, x, y) => { const t = document.elementFromPoint(x, y); if (!t || t.contains(e) || e.contains(t)) return null; let on = null, placed = false
    for (let p = t; p && !p.contains(e); p = p.parentElement) { if (getComputedStyle(p).position !== 'static') placed = true; const r = p.getBoundingClientRect(); if (placed && r.left <= x && r.right >= x && r.top <= y && r.bottom >= y) on = r }
    return placed ? on || ALL : null }                                             // none of them is at that point: the ground behind a dialog, which covers everything
  // What the containers of a block leave of it.
  const clip = e => { let { left, top, right, bottom } = e.getBoundingClientRect(); for (const p of held(e)) { const r = p.getBoundingClientRect(); left = Math.max(left, r.left); top = Math.max(top, r.top); right = Math.min(right, r.right); bottom = Math.min(bottom, r.bottom) } return { left, top, right, bottom, height: bottom - top } }
  const box = e => { let { left, top, right, bottom } = clip(e)
    // Where a header that stays, or a dialog, lies over the block there is nothing to mark: of the rest the larger part counts.
    const x = (Math.max(left, 0) + Math.min(right, window.innerWidth)) / 2, up = Math.max(top, 0), low = Math.min(bottom, window.innerHeight)
    if (low - up > 2 && x > 0 && x < window.innerWidth) { let r = above(e, x, up + 1); if (r) top = r.bottom; if (top < low && (r = above(e, x, low - 1))) bottom = r.top
      if (bottom - top > 2 && (r = above(e, x, (Math.max(top, 0) + Math.min(bottom, window.innerHeight)) / 2))) { if (r.top - top > bottom - r.bottom) bottom = r.top; else top = r.bottom } }
    return right > left && bottom > top && bottom > -window.innerHeight && top < 2 * window.innerHeight ? [left, top, right - left, bottom - top].map(x => Math.round(x * 10) / 10) : null }
  // all: no block because it is said of the whole report, which is not the same as a place nobody knows.
  const keep = id => { const all = !id && whole(); if (hold.id !== id || hold.all !== all) say({ type: 'hold', id: hold.id = id, at: hold.at, ...((hold.all = all) ? { all } : {}) }) }
  const known = () => { hold.came = false; if (mouse && (aimed = point())) { hold.guess = false; keep(aimed) } }          // it may have left again, or rest where nothing is near
  const place = id => { const e = id && el(id); return id ? [id, e ? box(e) : null, e?.localName === 'tr'] : null }
  // The blocks that were asked for, each once: box, whether it is a row of a table, and which of the asked for they are.
  const boxes = function* () { const all = new Map; said.forEach((n, i) => { const e = n && el(n); if (e) all.has(e) ? all.get(e).push(i) : all.set(e, [i]) }); for (const [e, is] of all) { const b = box(e); if (b) yield [b, e.localName === 'tr', is] } }
  const where = () => { cancelAnimationFrame(next); clearTimeout(slow);          // two numbers: a frame and a timer can have the same one, and then the timer of look() was gone for good
    if (now && Date.now() > until) now = null
    if (hold?.loose) { keep(aimed); const t = performance.now(); if (t - moved > 80 || t - hold.since > SETTLE) hold.loose = false }
    if (hold?.came && (performance.now() - moved > 80 || performance.now() - hold.since > LATE + SETTLE)) known()
    const m = { aim: aim ? place(hold ? hold.id : aimed) : null, live: !!hold && !hold.loose, now: now && box(now), said: [...boxes()], round }, t = JSON.stringify(m)
    // frame: the picture this is true for. Once it rests that is said twice more, or the app would think that it goes on.
    const same = t === sent, frame = document.timeline.currentTime
    if (!same || stands < 2 && frame !== drew) { sent = t; drew = frame; stands = same ? stands + 1 : 0; say({ type: 'where', y: window.scrollY, frame, ...m }) }
    rest = same ? rest + 1 : 0
    if (aim || said.length || now) { if (rest < 60) next = requestAnimationFrame(where); else slow = setTimeout(where, 200) } }
  addEventListener('DOMContentLoaded', () => {
    scan(); view(); look()
    // A page may draw itself again after every tap. What it shows then has to be known too.
    let again; new MutationObserver(() => { again ||= setTimeout(() => { again = 0; if (scan()) { view(); look() } }, 250) }).observe(document.documentElement, { childList: true, characterData: true, subtree: true })
  })
  addEventListener('resize', () => { rest = 0; soon() })
  addEventListener('scroll', () => { rest = 0; soon(); where(); clearTimeout(timer); timer = setTimeout(() => view(), 250) }, { passive: true, capture: true })
  addEventListener('message', e => {
    if (e.source !== parent) return
    if (e.data?.talk === 'view') { view(true); last = undefined; look() }
    if (e.data?.talk === 'away') away()
    if (e.data?.talk === 'aim') { aim = e.data.on; hold = null; aimed = point(); sent = ''; where() }
    if (e.data?.talk === 'voice' && aim) {
      if (e.data.on && !hold) { const t = performance.now(); aimed = point(); if (tapped) tapped.said = true; hold = { at: Date.now(), since: t, loose: t - moved < 80, guess: !mouse && !tapped }; keep(aimed) }
      if (!e.data.on && hold) { if (hold.came) known(); hold = null; say({ type: 'free' }); if (!resting) rested(); aimed = point() }
      rest = 0; where() }
    if (e.data?.talk === 'mouse') { if (e.data.wheel) scrollBy(...e.data.wheel); over(e.data.x, e.data.y) }                  // it is over something that the app shows above the report
    if (e.data?.talk === 'marks') { const named = x => x && typeof x === 'object' ? name.get(block(find(x))) : x, at = named(e.data.at)
      said = e.data.ids.map(named); round = e.data.round; sent = ''; const b = at && el(at)
      if (b) { for (let d = b.closest('details'); d; d = d.parentElement?.closest('details')) d.open = true
        // What they can see whole stays where it is: the finger is on its way to the row beside it.
        const [x, y, w, h] = box(b) || [], r = b.getBoundingClientRect(), whole = y >= 0 && y + h <= window.innerHeight && h > r.height - 1, wide = x >= 0 && x + w <= window.innerWidth && w > r.width - 1
        theirs(); if (!whole || !wide) { b.scrollIntoView({ block: whole ? 'nearest' : 'center', behavior: 'instant' }); if (tapped) { tapped.lies = null; theirs() } }                       // this was no scrolling of theirs, all that comes after it is
        now = b; until = Date.now() + 1500; setTimeout(where, 1520) }
      where() }
  })
  let touch; const strip = e => { for (; e; e = e.parentElement) if (e.scrollWidth > e.clientWidth + 4 && (e === document.documentElement || /auto|scroll/.test(getComputedStyle(e).overflowX))) return true }
  addEventListener('touchstart', e => { const t = e.touches[0]; touch = e.touches.length === 1 && !strip(e.target) ? { x: t.clientX, y: t.clientY, at: Date.now() } : null }, { passive: true })
  addEventListener('touchend', e => { const t = e.changedTouches[0], f = touch; touch = null; if (!f || Date.now() - f.at > 700) return; const dx = t.clientX - f.x; if (Math.abs(dx) > 64 && Math.abs(dx) > 2.2 * Math.abs(t.clientY - f.y)) say({ type: 'swipe', right: dx > 0 }) }, { passive: true })
  addEventListener('click', e => {
    const t = e.target.nodeType === 1 ? e.target : e.target.parentElement, a = t.closest('a[href]'); if (a && !a.getAttribute('href').startsWith('#')) e.preventDefault()
    const cell = t.closest('td,th'), b = block(t), row = cell?.closest('tr'), head = cell && cell.closest('table')?.querySelector('tr')?.children[cell.cellIndex]
    let own = t; while (own && !txt(own, 2)) own = own.parentElement
    const works = !!t.closest('summary,a,button,input,select,textarea,label') || undefined, spot = cell && [[...b?.querySelectorAll('tr') || []].indexOf(row), cell.cellIndex].join(), again = b && !works && theirs() && tapped.e === b && tapped.spot === spot
    if (again && !hold) drop(); else if (b) tapped = { id: name.get(b), e: b, spot, lies: lies(b), said: !!hold }
    if (b) { if (hold) { hold.loose = hold.guess = hold.came = false; hold.at = Date.now(); keep(name.get(b)) } look() }
    // A tap that lets go of a block in a pause is about nothing they say.
    say({ type: 'tap', ...again && aim && !hold ? { id: null, text: '' } : { id: name.get(b) || null, text: txt(cell || own, 240), row: row ? txt(row, 300) : undefined, column: head && head !== cell ? txt(head, 60) : undefined, works, selects: !!String(getSelection()) || undefined, again: again || undefined, near: !b && !cell && own?.parentElement ? txt(own.parentElement, 160) : undefined, section: section(t) }, x: Math.round(e.clientX), y: Math.round(e.clientY) })
    if (again && hold) drop()                    // it is about what they say now, and not about what comes after it
    setTimeout(() => { view(); look() }, 400)   // a tap may show something that was already there, hidden
  }, true)
})()
