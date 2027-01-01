// What may leave the browser for PostHog. Small functions that need no page, so that node can test them.
// Recorded is only a browser whose time zone is certainly not European. These are European, or belong to the EU, without the name saying so; UTC, no zone and names of old are not certain.
const EUROPE = new Set(['Atlantic/Reykjavik', 'Atlantic/Canary', 'Atlantic/Madeira', 'Atlantic/Azores', 'Atlantic/Faroe', 'Atlantic/Faeroe', 'Atlantic/Jan_Mayen', 'Asia/Nicosia', 'Asia/Famagusta', 'Asia/Istanbul', 'Africa/Ceuta',
  'America/Guadeloupe', 'America/Martinique', 'America/Cayenne', 'America/Marigot', 'America/St_Barthelemy', 'Indian/Reunion', 'Indian/Mayotte'])
export const elsewhere = zone => /^(America|Asia|Africa|Australia|Pacific|Indian|Antarctica|Atlantic)\/./.test(zone || '') && !EUROPE.has(zone)
// An address without what stands behind the path: no search words, no anchor
export const path = u => { try { const x = new URL(u); return /^https?:$/.test(x.protocol) ? x.origin + x.pathname : '' } catch { return '' } }
// Of a recording only what the page looked like and what moved in it. The package also puts its own settings and the addresses into it.
export const frames = (all, address) => all.filter(x => x.type <= 4).map(x => x.type === 4 ? { ...x, data: { ...x.data, href: address(x.data.href) } } : x)
// Everything the package sends goes through here, last thing: events that are not named are dropped, and of the others only these fields leave
const FIELDS = ['token', 'distinct_id', '$session_id', '$window_id', '$insert_id', '$time', '$lib', '$lib_version', '$process_person_profile', '$snapshot_bytes', '$snapshot_data']
export const only = (names, clean = all => frames(all, path)) => e => {
  if (!e || !names.includes(e.event)) return null
  const p = { $geoip_disable: true }; for (const f of FIELDS) if (f in e.properties) p[f] = e.properties[f]
  if (e.event === '$snapshot') { if (!Array.isArray(p.$snapshot_data)) return null; if (!(p.$snapshot_data = clean(p.$snapshot_data)).length) return null }          // packed already, so nobody can look at it: not sent
  return { uuid: e.uuid, event: e.event, timestamp: e.timestamp, properties: p }
}

// ---------- the app: how it looks and what moves in it, and nothing that anybody wrote, was sent or said ----------
export const stars = s => typeof s === 'string' ? s.replace(/[^ \t\r\n]/g, '*') : ''          // other kinds of space are typed, too
export const front = u => { try { return new URL(u).origin + '/' } catch { return '' } }          // the number of a report stands in the path
// Of an attribute only what gives the page its shape. Labels, titles, addresses and our own marks are emptied, and so is every one that nobody has thought of yet; rr_src, which the recorder makes of the address of a report, is one of them.
const SHAPE = /^(type|role|rows|cols|hidden|disabled|open|dir|xmlns|preserveAspectRatio|rr_(width|height|left|top|position|transform|display|scrollLeft|scrollTop|open_mode))$/, SAYS = /^aria-(hidden|pressed|current|disabled|busy|expanded|selected|checked)$/
const DRAWN = /^(viewBox|points|x|y|x1|y1|x2|y2|cx|cy|r|rx|ry|width|height|transform|opacity|fill|stroke|(fill|stroke|clip)-[a-z]+)$/, LINE = /^(?:[\s\d.,+-]|e-?\d|z(?=m)|[mlhvcsqtaz](?![a-z]))*$/i
// What app.html and scenes.js really have, each by its name: the ids, the variables of the style, what is set at an element itself, and the words that may stand in a value. check_posthog.mjs compares them.
const list = s => new Set(s.split(' ')), IDS = list('app delivery library lines sentStatus subject takeBack title workspace'), VARS = list('a at band bg clock d day dx dy f fg from g h high hover i inset k l light line most mut o r reach rec room said selected side sidebar soft sub sun sx sy t tilt up w wall x x2 y y2')
const SET = list('left top right bottom width min-width height transform'), WORDS = list('px s ms deg vw vh cqw cqh dvh calc clamp min max tan atan2 var env safe-area-inset-top safe-area-inset-right safe-area-inset-bottom safe-area-inset-left color-mix in srgb rgb rgba transparent currentColor currentcolor none auto round evenodd nonzero translate translateY scale scaleY rotate matrix skewX skewY')
// The classes and the fonts that the style of app.html has: front.py writes them in here when the folder is built. Unwritten, none goes through
const CLASSES = list('{{CLASSES}}'), FONTS = list('{{FONTS}}'), SIZE = /^([\d.]+(px|em|rem|%)?|"")$/
// Nothing but numbers, colours, brackets that close and these words
const plain = v => (v.match(/(?:--)?[^\s\d.,()%*/+-][^\s.,()*/+%]*/g) || []).every(w => /^#[\da-f]{3,8}$/i.test(w) || (w.startsWith('--') ? VARS.has(w.slice(2)) : WORDS.has(w))) && v.split('(').length === v.split(')').length
// The text of a style: without comments, addresses and quoted words. What cannot be read for certain ends it there: a quote that does not close, a sign written as a number, a letter that no style of ours has, a variable that is not ours or holds something else.
const TOLD = /(\/\*[^]*?\*\/)|(url\(\s*(?:"(?:[^"\\\n]|\\[^])*"|'(?:[^'\\\n]|\\[^])*'|[^\s()"'\\]*)\s*\))|("(?:[^"\\\n]|\\[^])*"|'(?:[^'\\\n]|\\[^])*')|(?:\/\*|url\(|["'\\]|[^\0-\x7f])[^]*$/gi
export const css = s => {
  s = String(s).replace(TOLD, (_, comment, address, words) => comment ? ' ' : address ? 'none' : words ? '""' : '').replace(/\.(-?[_a-z][\w-]*)/gi, (all, name) => CLASSES.has(name) ? all : '._')
    .replace(/(\bfont(?:-family)?\s*:)([^;{}]*)/gi, (_, what, value) => what + value.replace(/[^\s,/]+/g, w => SIZE.test(w) || FONTS.has(w) ? w : ''))
  const bad = [...s.matchAll(/(^|[^\w-])--([^\s:;,(){}]*)(?:\s*:([^;{}]*)(?=([;{}]?)))?/g)].find(([, , name, value, end]) => !VARS.has(name) || end === '{' || value && !plain(value))
  return bad ? s.slice(0, bad.index + bad[1].length) : s
}
// What is set at an element itself: only what we set there
const set = (name, value) => (SET.has(name) || name.startsWith('--') && VARS.has(name.slice(2))) && plain(String(value))
const inline = s => s.split(';').filter(x => { const [name, value] = x.split(/:([^]*)/); return value !== undefined && set(name.trim(), value) }).join(';')
export const shape = (name, value) => name === 'style' ? inline(value) : name === 'class' ? value.split(/\s+/).filter(x => CLASSES.has(x)).join(' ') : name === '_cssText' ? css(value) : name === 'id' ? IDS.has(value) ? value : '' : name === 'd' ? LINE.test(value) ? value : '' : SAYS.test(name) ? /^(true|false|page|mixed)$/.test(value) ? value : '' : DRAWN.test(name) ? plain(value) ? value : '' : SHAPE.test(name) ? value : ''
const styles = o => Object.fromEntries(Object.entries(o).filter(([k, v]) => Array.isArray(v) ? v.every(x => set(k, x) || x === 'important') : set(k, v === false ? '' : v)))
const shapes = a => Object.fromEntries(Object.entries(a || {}).map(([k, v]) => [k, v && typeof v === 'object' ? k === 'style' ? styles(v) : '' : typeof v === 'string' ? shape(k, v) : v]))
const node = n => { const m = { ...n }; if ('attributes' in m) m.attributes = shapes(m.attributes); if ('textContent' in m) m.textContent = m.isStyle ? css(m.textContent) : m.type === 5 ? '' : stars(m.textContent); if (m.childNodes) m.childNodes = m.childNodes.map(node); return m }
// What the recorder saw, by the number it gives each kind: 0 the page changed, 5 a field, the others are places and sizes. A kind that is not here does not leave: 9 is what was drawn, 11 what the page wrote down for its makers, and 8, 13 and 15 are rules of a style that a page changes while it is open, which ours never does
const MOVED = { 0: d => ({ ...d, texts: (d.texts || []).map(t => ({ ...t, value: stars(t.value) })), attributes: (d.attributes || []).map(a => ({ ...a, attributes: shapes(a.attributes) })), adds: (d.adds || []).map(a => ({ ...a, node: node(a.node) })) }), 5: d => ({ ...d, text: stars(d.text) }) }
for (const k of [1, 2, 3, 4, 6, 7, 12, 14]) MOVED[k] = d => d
export const veil = all => frames(all, front).map(x => x.type < 2 ? { ...x, data: {} } : x.type === 2 ? x.data?.node && { ...x, data: { ...x.data, node: node(x.data.node) } } : x.type === 3 ? x.data && Object.hasOwn(MOVED, x.data.source) && { ...x, data: MOVED[x.data.source](x.data) } : x).filter(Boolean)
