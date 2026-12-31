// What the app says about its own screen while somebody records feedback on it: which part they look at or tap, by names of our own.
// The names go into issues, so nothing that stands on the screen may get into one; that is kept apart as the text of the part.
const ownScreen = (() => {
  // The innermost part that is listed here counts. A part of a list is a row: every row is a block of its own, under one name.
  const PARTS = {
    '.queue .done .row': '已完成列表', '.queue .row': '待处理列表', '.queue .done .group': '日期', '.queue .group': '问卷标题', '.libraryList .notice': '通知提示', '.zero': '空列表', '.find label': '搜索框', '.find .tagged': '过滤', '.home': '列表顶栏', '#library': '列表',
    '.progress': '进度', '.options .option': '选项', '.options .editor': '其他答案', '.split .why': '问题说明', '.split .reference': '参考报告', '.split h1': '问题',
    '.paper': '报告', '.answer .place': '说到的地方', '.answer .editor': '改字', '.answer': '意见', '.editor.add': '补充一句', '.copyText': '全文',
    '.alert': '出错提示', '.error': '出错提示', '#takeBack': '撤回', '.idle': '空页面的光影', '#workspace > header': '顶栏', '#workspace footer': '底栏', '#delivery': '发送动画', '.onto': '添加到主屏幕', '#workspace main': '正文', '#workspace': '正文'
  }
  const LISTED = Object.keys(PARTS).join()
  const nameOf = e => PARTS[Object.keys(PARTS).find(s => e.matches(s))]
  // Every control by what it does. FREE: those that only turn pages. Any other is pointed at while they record, and does nothing: it would send, change or throw away.
  const ACTS = {
    back: '返回', exit: '关闭', fold: '收起侧栏', unfold: '展开侧栏', notify: '打开通知', tag: '过滤', clear: '清除搜索', all: '显示全部', 'more-past': '再取一次', tale: '换一幅光影', q: '一个问题', doc: '一份报告', letter: '一条已完成的', product: '一份成品', resume: '开始任务', next: '开始任务',
    step: '进度的一格', pick: '选项', context: '要更多背景', other: '其他', skip: '跳过', custom: '确定答案', reference: '参考报告', share: '分享', approve: '批准或没有意见', check: '核对', talk: '开始录音', stop: '停止录音', discard: '丢弃录音', view: '原文', place: '说到的地方',
    edit: '一条意见的文字', commit: '确定改字', delete: '删除一条', add: '添加', send: '发送', drop: '丢弃录音', more: '再录一段', retryDraft: '重试转写', retry: '再试一次', dictate: '听写', stopDictate: '停止听写', cancelDictate: '取消听写', feedback: '反馈', takeBack: '撤回', account: '账号', guide: '添加到主屏幕的说明', take: '交给 agent 的说明', keep: '不覆盖', overwrite: '覆盖并重发', said: '说过的话', type: '打字', typed: '打字发送', task: '交给 agent 一件事', untask: '清除要交给 agent 的话', tell: '发给 agent', word: '说过的一句话', lines: 'agent 之间写的几行', unsay: '拿掉说过的一句话', number: '一个指标', unnumber: '拿掉指标'
  }
  const FREE = new Set(['back', 'exit', 'fold', 'unfold', 'tag', 'clear', 'all', 'more-past', 'tale', 'q', 'doc', 'letter', 'product', 'resume', 'next', 'step', 'reference', 'check', 'view'])
  const control = e => e?.closest?.('[data-act], #takeBack'), act = b => b.id === 'takeBack' ? 'takeBack' : b.dataset.act.split(':')[0]
  // A report that is open, and the line above it that names it: whose report that is, the letter does not say. Of these there is the name of the part, and no picture.
  const report = e => { const p = document.querySelector('#workspace .paper:not([hidden])'); return !!p && (e.contains(p) || e.matches('#workspace > header')) }
  // data-unsent: words of theirs that wait for one more yes before anybody gets them. They are in no text and in no picture (clip.js).
  const KEPT = '[data-unsent], textarea', open = e => { const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT), all = []; while (w.nextNode()) if (!w.currentNode.parentElement.closest(KEPT + ', [hidden]')) all.push(w.currentNode.data); return all.join(' ') }
  const words = e => (e.localName === 'iframe' ? e.title : e.querySelector(KEPT) ? open(e) : e.innerText || e.querySelector('input')?.placeholder || '').replace(/\s+/g, ' ').trim().slice(0, 240)
  // The number of a part is that of its picture: the same part looking the same is the same block, also after the page was drawn again, and one that looks different gets the next number. They are counted anew for each recording, and what a part holds is compared whole. What was typed into a field is in neither.
  let looks = new Map; const look = t => { if (!looks.has(t)) looks.set(t, looks.size + 1); return looks.get(t) }
  const block = e => { const b = e?.closest?.(LISTED); if (!b) return null; const page = document.querySelector('#app').dataset.page || '', part = nameOf(b), theirs = report(b); return { el: b, page, part, text: theirs ? part : words(b), id: page + '|' + part + '|' + (theirs ? 0 : look(page + '|' + part + '|' + b.outerHTML)) } }
  const shown = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.right > 0 && r.left < innerWidth && r.bottom > 0 && r.top < innerHeight && !e.closest('[hidden]') && getComputedStyle(e).visibility !== 'hidden' }
  // The part at a point. Between parts the nearest one counts, but not the whole of a page: that is what is left when nothing else is near.
  const WHOLE = /^(列表|正文)$/
  function at(x, y) {
    const hit = block(document.elementFromPoint(x, y)); if (hit && !WHOLE.test(hit.part)) return hit
    let best = innerHeight / 4, near = null
    for (const e of document.querySelectorAll(LISTED)) {
      if (WHOLE.test(nameOf(e)) || !shown(e) || hit && !hit.el.contains(e)) continue
      const r = e.getBoundingClientRect(), d = Math.hypot(Math.max(r.left - x, 0, x - r.right), Math.max(r.top - y, 0, y - r.bottom)); if (d < best) { best = d; near = e }
    }
    return near ? block(near) : hit
  }
  // How a part looks now, as the service keeps it. Where a report lies in it, the picture stays empty there: it cannot be read from here.
  async function picture(b) {
    const got = b.el.isConnected && !report(b.el) && block(b.el).id === b.id && await drawPart(b.el).catch(() => null); if (!got) return null
    const u = new Uint8Array(got.png); let s = ''; for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000))
    return { id: b.id, w: got.w, h: got.h, whole: got.whole, png: btoa(s) }
  }
  const named = e => { const b = control(e); return b && ACTS[act(b)] || null }, free = e => { const b = control(e); return b ? FREE.has(act(b)) : !e?.closest?.('a[href], input, textarea, select, label') }
  // For one recording: what they look at and what they tap, told as probe.js tells it of a report, and the marks over it. Only what turns pages works meanwhile.
  function follow() {
    looks = new Map
    const layer = document.body.appendChild(Object.assign(document.createElement('div'), { className: 'over mine' })); layer.setAttribute('aria-hidden', 'true')
    const known = new Map, film = new Map, drawing = new Map, failed = new Map, off = new AbortController, on = (what, f) => addEventListener(what, f, { capture: true, signal: off.signal })
    let note = null, mouse = null, tapped = null, held = null, last = null, said = []
    const say = m => note?.(m)
    // The part with this name, while it is to be seen: a page that is drawn again has it once more.
    const find = id => { const k = known.get(id); if (!k) return null; if (k.el.isConnected && k.page === page()) return shown(k.el) ? k.el : null
      if (k.page !== page()) return null; for (const e of document.querySelectorAll(LISTED)) if (nameOf(e) === k.part && shown(e) && block(e).id === id) return k.el = e; return null }
    const page = () => document.querySelector('#app').dataset.page || ''
    const meet = b => { if (known.has(b?.id)) known.get(b.id).el = b.el; else if (b) { known.set(b.id, b); say({ type: 'blocks', blocks: { [b.id]: b.text }, sections: { [b.id]: b.page }, paths: { [b.id]: b.part } }) } return b?.id ?? null }
    // Drawn while it stands there, and once more after a tap, when it may look different. A phone keeps no more than this of it.
    // It cannot be drawn while the page is still coming into view, nor when it was drawn anew at that moment: while they speak about it that is tried again (look), and what was drawn before stays until there is a newer one.
    const draw = (b, anew) => {
      if (!b || !note || report(b.el) || film.size >= 60 || !anew && (film.has(b.id) || drawing.has(b.id) || failed.get(b.id)?.n >= 8 || Date.now() - failed.get(b.id)?.at < 400)) return
      const t = note.at(), going = picture(b).catch(() => null).then(p => {
        if (drawing.get(b.id) === going) drawing.delete(b.id)
        if (!p || p.png.length >= 2e6) failed.set(b.id, { n: (failed.get(b.id)?.n || 0) + 1, at: Date.now() }); else if (!(film.get(b.id)?.t > t)) film.set(b.id, { ...p, t })
      }); drawing.set(b.id, going)
    }
    const point = () => { if (tapped) { const e = find(tapped); if (e) return tapped = meet(block(e)); tapped = null; say({ type: 'drop' }) } return meet(mouse ? at(mouse.x, mouse.y) : at(innerWidth / 2, innerHeight * .42)) }
    const lay = (e, cls, id) => { const r = e.getBoundingClientRect(), i = layer.querySelector(`i[data-of="${CSS.escape(cls + id)}"]`) || layer.appendChild(Object.assign(document.createElement('i'), { className: cls })); i.dataset.of = cls + id; Object.assign(i.style, { left: r.left + 'px', top: r.top + 'px', width: r.width + 'px', height: r.height + 'px' }); return i }
    const look = () => {
      const now = held || point(); if (now !== last && !held) say({ type: 'look', id: now }); last = now
      const there = new Set(said.filter(id => find(id)).map(id => lay(find(id), 'about', id))), e = now && find(now); if (e) { const i = lay(e, 'aim', now); i.classList.toggle('held', !!held); there.add(i); if (held) draw(known.get(now)) }
      for (const i of [...layer.children]) if (!there.has(i) && !i.matches('.tap')) i.remove()
    }
    const timer = setInterval(look, 120)
    on('scroll', look); on('resize', look)
    for (const k of ['pointermove', 'pointerdown', 'pointerover']) on(k, e => { if (e.target.closest?.('#remark')) return; mouse = e.pointerType === 'mouse' ? { x: e.clientX, y: e.clientY } : null })
    const tap = (b, text, x, y) => { const id = meet(b); if (!id) return; draw(b, true); if (held) say({ type: 'hold', id: held = id }); tapped = id; say({ type: 'tap', id, ...(text && { text }) }); if (x) { const i = layer.appendChild(Object.assign(document.createElement('i'), { className: 'tap' })); i.style.left = x + 'px'; i.style.top = y + 'px'; setTimeout(() => i.remove(), 1300) } look() }
    // Before the app hears of it. What the app itself clicks comes by here too: that is no tap of theirs, but it may do no more than theirs.
    on('click', e => { if (e.target.closest('#remark')) return; if (e.isTrusted) tap(block(e.target) || at(e.clientX, e.clientY), named(e.target), e.clientX, e.clientY); if (!free(e.target)) { e.preventDefault(); e.stopImmediatePropagation() } })
    on('mousedown', e => { if (!free(e.target) && !e.target.closest('#remark')) e.preventDefault() })
    on('beforeinput', e => e.preventDefault()); on('submit', e => { e.preventDefault(); e.stopImmediatePropagation() }); on('focusin', e => { if (e.target.matches('input, textarea')) e.target.blur() })
    return {
      into(f) { note = f; for (const b of known.values()) note({ type: 'blocks', blocks: { [b.id]: b.text }, sections: { [b.id]: b.page }, paths: { [b.id]: b.part } }); last = null; look() },
      // They begin to speak: the frame stays where it is until they pause.
      voice(speaks) { if (speaks && !held) { held = point(); if (held) { say({ type: 'hold', id: held }); draw(known.get(held)) } } else if (!speaks && held) { held = null; say({ type: 'free' }) } look() },
      said(rows) { said = [...new Set(rows.map(r => r.id).filter(Boolean))]; look() },
      touched(frame) { if (shown(frame)) tap(block(frame)) },                        // in a report: that is one part of our screen, whatever stands in it
      // What is still being drawn is waited for, but not for long.
      async film() { await Promise.race([Promise.all(drawing.values()), new Promise(go => setTimeout(go, 5000))]); let size = 0; return [...film.values()].filter(p => (size += p.png.length) < 8e6) },
      close() { clearInterval(timer); off.abort(); layer.remove() }
    }
  }
  return { PARTS, ACTS, picture, at, block, shown, control: named, free, follow }
})()
