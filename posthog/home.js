// The home page: that it was opened, that Open was pressed, and how it is used, as it stands there
import { count, film } from './tab.js'
export const home = (key, at, app) => {
  const say = count(key, at, ['home opened', 'open pressed']); say('home opened')
  addEventListener('click', e => e.target.closest?.('a')?.href === app + '/' && say('open pressed', true))
  film(key, at, { me: say.me() }).catch(() => {})                              // counted all the same
}
