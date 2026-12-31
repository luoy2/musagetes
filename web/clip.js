// Runs inside the sandboxed report, after probe.js: draws one block as it stands on the screen now, as a PNG. It only reads the
// page and changes nothing in it. A picture that could say something else than the page is not made: then the words stand there. The app shows the picture as an image, where no script runs and nothing is fetched.
(() => {
  const { parent, CSS, Image } = window, [setTimeout, getComputedStyle, addEventListener, matchMedia] = ['setTimeout', 'getComputedStyle', 'addEventListener', 'matchMedia'].map(n => window[n].bind(window))     // as in probe.js
  const SVG = 'http://www.w3.org/2000/svg', XHTML = 'http://www.w3.org/1999/xhtml', PAD = 12
  const DOWN = 'color font-family font-size font-style font-weight font-stretch font-variant-numeric font-variant-caps font-feature-settings letter-spacing word-spacing line-height text-align text-indent text-transform white-space word-break overflow-wrap line-break visibility direction writing-mode list-style-type list-style-position border-collapse border-spacing caption-side tab-size fill fill-opacity fill-rule stroke stroke-width stroke-opacity stroke-dasharray stroke-dashoffset stroke-linecap stroke-linejoin text-anchor paint-order marker-start marker-mid marker-end'.split(' ')
  const sides = (a, b) => ['top', 'right', 'bottom', 'left'].map(s => a + s + b)
  const OWN = ['display', 'position', 'top', 'right', 'bottom', 'left', 'float', 'clear', 'box-sizing', 'width', 'height', ...sides('margin-', ''), ...sides('padding-', ''), ...sides('border-', '-width'), ...sides('border-', '-style'), ...sides('border-', '-color'),
    ...'border-top-left-radius border-top-right-radius border-bottom-right-radius border-bottom-left-radius background-color background-image background-size background-position background-repeat background-origin background-clip box-shadow opacity overflow-x overflow-y transform translate rotate scale transform-origin transform-box vertical-align flex-direction flex-wrap flex-grow flex-shrink flex-basis justify-content justify-items justify-self align-content align-items align-self row-gap column-gap order grid-template-columns grid-template-rows grid-template-areas grid-column-start grid-column-end grid-row-start grid-row-end grid-auto-flow table-layout column-count column-width text-decoration-line text-decoration-style text-decoration-color text-overflow object-fit object-position z-index filter clip-path mix-blend-mode stop-color stop-opacity dominant-baseline baseline-shift appearance -webkit-line-clamp -webkit-box-orient'.split(' ')]
  const NOT = /^(script|style|iframe|frame|object|embed|video|audio|link|meta|base|template|noscript|title)$/, UNSEEN = /^(defs|linearGradient|radialGradient|stop|pattern|marker|clipPath|mask|symbol|filter|fe\w+)$/
  const KEEP = { img: ['alt', 'width', 'height'], td: ['colspan', 'rowspan'], th: ['colspan', 'rowspan'], ol: ['start', 'reversed'], li: ['value'], input: ['type', 'placeholder'], textarea: ['placeholder'], details: ['open'], col: ['span'] }
  // What a property is when nobody has set it. It need not be said, and that keeps the picture small.
  const ZERO = { display: 'inline', position: 'static', float: 'none', clear: 'none', 'box-sizing': 'content-box', 'background-color': 'rgba(0, 0, 0, 0)', 'background-image': 'none', 'background-size': 'auto', 'background-position': '0% 0%', 'background-repeat': 'repeat', 'background-origin': 'padding-box', 'background-clip': 'border-box', 'box-shadow': 'none', opacity: '1', transform: 'none', translate: 'none', rotate: 'none', scale: 'none', 'transform-box': 'view-box', 'vertical-align': 'baseline',
    'flex-direction': 'row', 'flex-wrap': 'nowrap', 'flex-grow': '0', 'flex-shrink': '1', 'flex-basis': 'auto', order: '0', 'grid-auto-flow': 'row', 'text-decoration-line': 'none', 'text-overflow': 'clip', 'object-fit': 'fill', 'object-position': '50% 50%', filter: 'none', 'clip-path': 'none', 'mix-blend-mode': 'normal', '-webkit-line-clamp': 'none', '-webkit-box-orient': 'horizontal', 'dominant-baseline': 'auto', appearance: 'none' }
  const idle = (k, v, s) => v === ZERO[k] || /^(margin|padding)-|-(radius|width)$/.test(k) && v === '0px' || /^(auto|normal)$/.test(v) || /^overflow/.test(k) && v === 'visible' || /^grid-template/.test(k) && v === 'none' || /^border-.*-(style|color)$/.test(k) && s.getPropertyValue(k.replace(/(style|color)$/, 'width')) === '0px'
    || k === 'transform-origin' && s.transform === 'none' && [s.rotate, s.scale].every(v => !v || v === 'none') || /^text-decoration-(style|color)$/.test(k) && s.textDecorationLine === 'none' || /^stop-/.test(k)
  const seen = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 }
  const words = e => (e?.alt || e?.innerText || e?.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 240)

  function style(s, up, svg, root, field) {                                       // field: something to write in. The browser gives it a look of its own, so there everything is said
    let out = ''
    for (const k of DOWN) { const v = s.getPropertyValue(k); if (v && (root || v !== up.getPropertyValue(k))) out += k + ':' + v + ';' }
    for (const k of OWN) {
      let v = s.getPropertyValue(k); if (!v || !field && idle(k, v, s)) continue
      if (svg && /^(display|width|height|top|right|bottom|left|position|box-sizing)$/.test(k) && !(k === 'display' && v === 'none')) continue
      if (k === 'position' && v === 'fixed') v = 'absolute'
      if (k === 'position' && v === 'sticky') v = 'relative'
      if (/^(top|right|bottom|left)$/.test(k) && /sticky|static/.test(s.position)) continue
      if (/image$/.test(k) && /url\((?!["']?(data:|#))/.test(v)) continue
      out += k + ':' + v + ';'
    }
    return out
  }
  function copy(e, up, left, root, dim = 1) {
    const tag = e.localName, svg = e.namespaceURI === SVG
    if (NOT.test(tag) || --left.n < 0 || !window.__talk && e.matches('[data-unsent]')) return null
    const s = getComputedStyle(e)
    if (!svg && s.display === 'none' || !svg && !root && e.checkVisibility && !e.checkVisibility() && s.display !== 'contents') return null
    dim *= s.opacity
    let out
    if (tag === 'canvas') { out = document.createElementNS(XHTML, 'img'); try { out.setAttribute('src', e.toDataURL()) } catch { return null } }
    else out = document.createElementNS(svg ? SVG : XHTML, /^[a-z][\w.-]*$/i.test(tag) ? tag : 'div')
    if (svg) for (const a of e.attributes) { if (/^(on|style$|class$|data-)/i.test(a.name)) continue; if (/href$/i.test(a.name)) { if (/^(#|data:image\/)/.test(a.value)) out.setAttribute('href', a.value) } else if (!a.prefix) try { out.setAttribute(a.name, a.value) } catch {} }
    else for (const k of KEEP[tag] || []) if (e.hasAttribute(k)) out.setAttribute(k, e.getAttribute(k))
    if (tag === 'img') { const src = e.currentSrc || e.src; if (!src.startsWith('data:')) return null; out.setAttribute('src', src) }
    if (tag === 'input') { if (/^(checkbox|radio)$/.test(e.type)) e.checked && out.setAttribute('checked', ''); else if (e.type !== 'password' && window.__talk) out.setAttribute('value', e.value) }                   // of our own screen not what they typed
    if (tag === 'option' && e.selected) out.setAttribute('selected', '')
    if (tag === 'li' && !root) out.setAttribute('value', nth(e))
    if (!(svg && UNSEEN.test(tag))) out.setAttribute('style', style(s, up, svg && tag !== 'svg', root, /^(input|textarea|select|button)$/.test(tag) && !/^(checkbox|radio)$/.test(e.type)))
    else if (tag === 'stop') out.setAttribute('style', 'stop-color:' + s.stopColor + ';stop-opacity:' + s.stopOpacity)
    if (dim > .1 && (/^(img|canvas|input|textarea|select|svg)$/.test(tag) || [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim()))) left.shown = true
    if (tag === 'textarea') { if (window.__talk) out.textContent = e.value; return out }
    const extra = which => { const p = !svg && getComputedStyle(e, which), c = p?.content; if (!c || c === 'none' || c === 'normal' || p.display === 'none') return; const t = c.match(/^"((?:[^"\\]|\\.)*)"/); if (!t && !/^""/.test(c) || /\bcounters?\(/.test(c)) return       // a number that is worked out while the page is laid out cannot be read
      const x = document.createElementNS(XHTML, 'span'); x.setAttribute('style', style(p, s)); x.textContent = t ? t[1].replace(/\\(["\\])/g, '$1') : ''; out.append(x) }
    extra('::before')
    for (const n of e.childNodes) { if (n.nodeType === 3) out.append(n.data.replace(/[^\t\n\r\x20-\ud7ff\ud800-\udfff\ue000-\ufffd]/g, '')); else if (n.nodeType === 1) { const c = copy(n, s, left, false, dim); if (c) out.append(c) } }
    extra('::after')
    return out
  }
  const nth = li => { const all = [...li.parentElement?.children || []].filter(x => x.localName === 'li'); return li.hasAttribute('value') ? li.value : (li.parentElement?.start || 1) + all.indexOf(li) }
  const near = e => { const r = e.getBoundingClientRect(), w = e.offsetWidth, h = e.offsetHeight; return w === undefined || Math.abs(w - r.width) < 1 && Math.abs(h - r.height) < 1 ? r : { width: w, height: h } }       // its own size, also inside something that is scaled
  // The ground a block stands on belongs to the elements around it: colours that let the next one through, and gradients, which are laid where they are in the page.
  const LAID = ['background-image', 'background-size', 'background-position', 'background-repeat', 'background-origin', 'background-clip', 'border-top-left-radius', 'border-top-right-radius', 'border-bottom-right-radius', 'border-bottom-left-radius']
  const ground = (e, W, H, shift) => { const at = e.getBoundingClientRect(), out = []; let solid = false
    for (let x = e.parentElement; x && !solid; x = x.parentElement) { const s = getComputedStyle(x), c = s.backgroundColor, none = /^(transparent|rgba\(.*, 0\))$/.test(c)
      if (s.backgroundImage !== 'none') { if (/url\((?!["']?data:)|-webkit-|element\(/.test(s.backgroundImage) || s.backgroundAttachment === 'fixed') return null; const r = x.getBoundingClientRect(); out.unshift(`left:${r.left - at.left + PAD + shift}px;top:${r.top - at.top + PAD}px;width:${r.width}px;height:${r.height}px;background-color:${c};` + LAID.map(k => k + ':' + s.getPropertyValue(k)).join(';')) }
      else if (!none) { out.unshift(`left:0;top:0;width:${W}px;height:${H}px;background-color:${c}`); solid = !/^rgba|\/ /.test(c) }
    }
    return [solid ? '' : `left:0;top:0;width:${W}px;height:${H}px;background-color:` + (matchMedia('(prefers-color-scheme:dark)').matches && /dark/.test(getComputedStyle(document.documentElement).colorScheme) ? '#121212' : '#fff'), ...out].filter(Boolean) }
  const el = (tag, style) => { const x = document.createElementNS(XHTML, tag); x.setAttribute('style', style); return x }

  // A row says little without the names of its columns, and something wrong under the names of others: a cell that reaches down from a row above is part of it.
  const row = (tr, left, heads) => { const part = tr.parentElement, rows = [...part.children].filter(x => x.localName === 'tr'), grid = rows.map(() => []), me = rows.indexOf(tr)
    rows.slice(0, me + 1).forEach((r, y) => { let x = 0; for (const c of r.cells) { while (grid[y][x]) x++; for (let b = 0; b < (c.rowSpan || rows.length); b++) for (let a = 0; a < c.colSpan; a++) if (grid[y + b]) grid[y + b][x + a] = c } })
    const s = getComputedStyle(tr), out = copy(tr, getComputedStyle(tr.closest('table')), left); if (!out) return null; out.replaceChildren()
    for (const c of new Set(heads ? tr.cells : Object.values(grid[me]))) { const d = copy(c, s, left); if (!d) continue; if (!heads) d.removeAttribute('rowspan'); d.style.height = 'auto'; out.append(d) }
    out.style.height = near(tr).height + 'px'; return out }

  function clip(e) {
    const left = { n: 1500 }, box = near(e); let w = box.width, h = box.height, shift = 0, body
    if (!(w > 0 && h > 0)) return null
    let dim = 1; for (let x = e.parentElement; x; x = x.parentElement) dim *= getComputedStyle(x).opacity
    if (dim < .1 || getComputedStyle(e).opacity < .1) return null                // it has not come into view yet
    const mount = (x, from) => { const s = from ? getComputedStyle(from) : null; x.setAttribute('style', (s ? style(s, s, false, true) : '') + x.getAttribute('style') + ';margin:0;position:relative;top:auto;left:auto;right:auto;bottom:auto;float:none;transform:none;translate:none;rotate:none;scale:none;opacity:1'); return x }
    if (e.localName === 'tr' && e.closest('table')) {
      const t = e.closest('table'), first = t.rows[0], head = (t.tHead?.rows.length ? [...t.tHead.rows] : first.querySelector('th') && ![...first.cells].some(c => c.rowSpan > 1) ? [first] : []).filter(seen), names = head.includes(e) ? [] : head
      body = el('table', style(getComputedStyle(t), getComputedStyle(t), false, true)); mount(body)
      const inner = el('tbody', 'display:table-row-group'); body.append(inner)
      for (const r of [...names, e]) { const c = row(r, left, names.length > 1 && r !== e); if (!c) return null; inner.append(c) }
      w = near(t).width; h = [...names, e].reduce((n, r) => n + near(r).height, 0); body.style.height = h + 'px'; body.style.width = w + 'px'
    } else {
      const c = copy(e, getComputedStyle(e.parentElement || e), left, true); if (!c) return null
      if (e.localName === 'li') { c.setAttribute('value', nth(e)); if (getComputedStyle(e).listStyleType !== 'none') shift = Math.ceil(parseFloat(getComputedStyle(e).fontSize) * 2.2) }
      body = el('div', 'display:block;width:' + w + 'px')
      if (e.namespaceURI !== SVG) { mount(c); if (getComputedStyle(e).display === 'inline') c.style.display = 'inline-block'; c.style.boxSizing = 'border-box'; c.style.width = w + 'px'; c.style.height = h + 'px' } else { c.setAttribute('width', w); c.setAttribute('height', h); c.setAttribute('style', c.getAttribute('style') + ';display:block;margin:0') }
      body.append(c)
    }
    if (left.n < 0 || words(e) && !left.shown) return null
    const root = document.createElementNS(SVG, 'svg'), W = Math.ceil(w + shift + 2 * PAD), H = Math.ceil(h + 2 * PAD), at = (n, o) => { const x = document.createElementNS(SVG, n); for (const k in o) x.setAttribute(k, o[k]); root.append(x); return x }
    const under = ground(e, W, H, shift); if (!under) return null
    root.setAttribute('width', W); root.setAttribute('height', H); root.setAttribute('viewBox', `0 0 ${W} ${H}`)
    const css = at('style', {}); css.textContent = '@namespace h url(' + XHTML + ');h|*{all:unset}h|input,h|textarea{all:revert}'
    const floor = el('div', `display:block;position:relative;overflow:hidden;width:${W}px;height:${H}px`); for (const u of under) floor.append(el('div', 'display:block;position:absolute;' + u))
    at('foreignObject', { width: W, height: H }).append(floor)
    const defs = at('defs', {})
    at('foreignObject', { x: PAD + shift, y: PAD, width: Math.ceil(w) + 1, height: Math.ceil(h) + 1, style: 'overflow:visible' }).append(body)
    // What a chart takes from elsewhere in the page, such as a gradient or a sign, comes along.
    const write = () => new XMLSerializer().serializeToString(root); let svg = write()
    for (let again = true, had = new Set; again;) { again = false
      for (const [, a, b] of svg.matchAll(/url\((?:&quot;|["'])?#([^)"'&]+)|href="#([^"]+)"/g)) { const id = a || b, d = had.has(id) || document.getElementById(id); if (had.has(id) || !d || d.namespaceURI !== SVG || root.querySelector('[id="' + CSS.escape(id) + '"]')) continue; had.add(id); const c = copy(d, getComputedStyle(d.parentElement), left); if (!c) return null; defs.append(c); again = true }
      if (again) svg = write() }
    const faces = []; for (const sheet of document.styleSheets) try { for (const r of sheet.cssRules) if (r.type === 5 && /url\(["']?data:/.test(r.cssText) && svg.includes(r.style.getPropertyValue('font-family').replace(/["']/g, ''))) faces.push(r.cssText) } catch {}
    if (faces.length) { css.textContent += faces.join(''); svg = write() }
    return svg.length > 3e6 ? null : { svg, w: W, h: H, whole: /^(svg|img|figure)$/.test(e.localName) || e.localName === 'tr' && W <= 640 }       // a wider row would be too small to read: it is moved sideways instead
  }
  // Only points of colour leave the report: nothing in the picture can run or be slow to draw in the app.
  async function paint({ svg, w, h, whole }) {
    const i = new Image, c = document.createElement('canvas'), k = Math.min(2, 4000 / Math.max(w, h), Math.sqrt(6e6 / w / h)); i.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg); await i.decode(); c.width = w * k; c.height = h * k
    if (/url\(["']?(&quot;)?data:|(src|href)="data:/.test(svg)) { c.getContext('2d').drawImage(i, 0, 0, c.width, c.height); await wait(80) }       // WebKit has pictures inside a picture only the second time
    const g = c.getContext('2d'); g.clearRect(0, 0, c.width, c.height); g.drawImage(i, 0, 0, c.width, c.height)
    return { png: await (await new Promise(f => c.toBlob(f, 'image/png'))).arrayBuffer(), w, h, whole }
  }
  const wait = ms => new Promise(f => setTimeout(f, ms)), settle = () => { for (const a of document.getAnimations()) try { a.finish() } catch {} }
  // While it is being read nothing is hurried: the picture waits until the block has stopped moving, but not for what never ends.
  const still = async e => { await wait(250); const run = e.getAnimations({ subtree: true }).filter(a => a.playState === 'running' && a.effect?.getComputedTiming().endTime < 1e5); if (run.length) await Promise.race([Promise.allSettled(run.map(a => a.finished)), wait(2500)]) }
  const inView = e => new Promise(f => { const o = new IntersectionObserver(l => { if (l.some(x => x.isIntersecting)) { o.disconnect(); f(true) } }); o.observe(e); setTimeout(() => { o.disconnect(); f(false) }, 1200) })
  if (!window.__talk) { window.drawPart = async e => { const got = clip(e); return got && await paint(got) }; return }       // in the app itself, for feedback on it (own.js): nobody sends a message there
  const find = x => x.id ? __talk.of(x.id) : __talk.find(x)
  addEventListener('message', async m => {
    if (m.source !== parent || m.data?.talk !== 'clip') return
    // In a page that nobody sees everything comes into view once, as it did when it was read, and has finished moving. A browser may leave such a page asleep:
    // then a report that waits for things to come into view stays half empty, and is not drawn.
    let asleep = false; if (m.data.unseen) {
      const waits = [...document.scripts].slice(2).some(s => /IntersectionObserver/.test(s.textContent))
      for (const x of m.data.of) { const e = find(x); e?.scrollIntoView({ block: 'center', behavior: 'instant' }); if (e && waits && !asleep) asleep = !await inView(e); else await wait(60) }
      await wait(300); settle(); await wait(400); settle()
    }
    for (const x of m.data.of) {
      const e = asleep ? null : find(x), at = Date.now(); if (e && !m.data.unseen) await still(e)
      let got = null; try { got = e && clip(e); if (got) got = await paint(got) } catch { got = null }
      parent.postMessage({ talk: 1, at, type: 'clip', id: e && __talk.name(e), path: x.path, text: x.text, ...got }, '*')
    }
  })
})()
