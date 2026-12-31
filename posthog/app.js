// The app: recorded for who has been told of it, with all text hidden before it leaves the browser. It is hidden twice: by the recorder as it looks, and by our own rules in what is about to go.
import { elsewhere, shape, stars, veil } from './rules.js'
const HIDE = { maskTextSelector: '*', maskTextFn: stars, maskAllInputs: true, maskInputFn: stars, maskAttributeFn: shape, blockSelector: 'iframe,img,picture,image,video,audio,canvas,object,embed', slimDOMOptions: { comment: true, headMetaDescKeywords: true, headMetaSocial: true, headFavicon: true } }
// Whose answers this page gets: each one says it, whichever way it was asked for. Two people: over for good.
let who = null, two = false
const ask = globalThis.fetch.bind(globalThis)
const watch = () => { globalThis.fetch = async (...a) => { const r = await ask(...a), now = r.headers.get('X-Who'); if (now) { who ||= now; two ||= now !== who } return r } }
// Asked when the page is opened: who reads the notice now is recorded from the next time on. backend.js asks, because it knows whose page this is: the permission is theirs alone, and ends for good with the first answer to somebody else.
export const app = async (key, at, backend) => {
  try {
    const { film } = await (elsewhere(Intl.DateTimeFormat().resolvedOptions().timeZone) && (watch(), await backend.film()) ? import('./tab.js') : {})
    if (film) await film(key, at, { clean: veil, hide: HIDE, theirs: () => !backend.other && !two, mine: () => backend.film() })
  } catch {}                                                                    // not recorded, and nothing else
}
