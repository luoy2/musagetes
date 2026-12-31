// The PostHog package with all of it off that we do not use. Its number lives in memory: no cookie, nothing kept, and another one each time a page is loaded.
// What it would ask PostHog for, whether to record and how, is said here, so nothing there can switch anything on.
import posthog from './module.slim.no-external.js'
import { elsewhere, only } from './rules.js'
export const zone = () => Intl.DateTimeFormat().resolvedOptions().timeZone
const start = (key, at, more, name) => {
  (window._POSTHOG_REMOTE_CONFIG ||= {})[key] = { config: { supportedCompression: ['gzip-js'], hasFeatureFlags: false, sessionRecording: { endpoint: '/s/', consoleLogRecordingEnabled: false } }, siteApps: [] }
  return posthog.init(key, { api_host: at, persistence: 'memory', person_profiles: 'never', autocapture: false, rageclick: false, capture_heatmaps: false, capture_dead_clicks: false, capture_pageview: false, capture_pageleave: false, capture_performance: false, capture_exceptions: false,
    enable_recording_console_log: false, disable_surveys: true, disable_product_tours: true, disable_conversations: true, disable_web_experiments: true, advanced_disable_flags: true, disable_external_dependency_loading: true, save_referrer: false, save_campaign_params: false, debug: false, ...more }, name)
}
// Gives what counts one of these names. `now`: the page may be gone in a moment
export const count = (key, at, names) => { const p = start(key, at, { disable_session_recording: true, before_send: only(names) }, 'count'); return Object.assign((what, now) => p.capture(what, {}, now ? { send_instantly: true, transport: 'sendBeacon' } : {}), { me: () => ({ distinctID: p.get_distinct_id(), sessionID: p.get_session_id() }) }) }
// Records the page, unless the browser is in Europe: then not even the recorder is loaded. After the first no nothing leaves any more, until the page is loaded anew.
// theirs(): has nobody else signed in, as far as is known. mine(): the service is asked whose page it is, now and each time it comes back into view, for somebody else can have signed in meanwhile. From the moment it goes out of view until the answer everything waits here. No answer is a no.
export async function film(key, at, { me, clean, hide, theirs = () => true, mine } = {}) {
  let p, over = false, known = !mine, turn = 0; const waits = []
  const end = () => { over = true; waits.length = 0; p?.stopSessionRecording() }, may = () => { if (!over && !(elsewhere(zone()) && theirs())) end(); return !over }
  const look = async () => {
    if (!may() || !mine) return
    const n = ++turn; known = false; if (document.hidden) return
    const yes = await mine().catch(() => false); if (n !== turn || over) return
    if (!yes) return end()
    known = true; for (const go of waits.splice(0)) go()
  }
  if (!may()) return
  document.addEventListener('visibilitychange', look); look()
  const [{ SessionReplayExtensions }] = await Promise.all([import('./extension-bundles.js'), import('./posthog-recorder.js')])
  if (!may()) return
  p = start(key, at, { bootstrap: me, extensionClasses: SessionReplayExtensions, before_send: only(['$snapshot'], clean),
    session_recording: { maskAllInputs: true, compress_events: false, recordCrossOriginIframes: false, recordHeaders: false, recordBody: false, captureCanvas: { recordCanvas: false }, ...hide } }, 'film')
  // The two ways out of the package, also for what is tried again. preferSyncCompression is its own word for packing at once instead of a while later: from this last look to the network nothing waits any more.
  for (const [o, name] of [[p._retryQueue, 'retriableRequest'], [p, '_send_request']]) { const send = o[name].bind(o), out = (what, ...more) => { if (may()) known ? send({ ...what, preferSyncCompression: true }, ...more) : waits.push(() => out(what, ...more)) }; o[name] = out }
}
