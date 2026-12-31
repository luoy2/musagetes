// The recording somebody has in hand, and those that were stopped and have not all left yet. It touches neither the page nor what stands on it: whoever draws is told (on), and says in words of its own what went wrong.
const holding = (() => {
  let now = null, on = {}
  const jobs = new Map, missing = new Set                                         // by the id of the report: what was stopped, { doc, handle, closing, going, error, late }; and of which a piece could not be kept
  // Thrown away is marked with the press, not with the answer: from then on it never leaves, and whoever tries again only tells the service once more. away: the service has heard it.
  const off = async handle => { handle.thrown = true; await handle.discard(); handle.away = true }, send = handle => handle.thrown ? off(handle) : handle.stop()
  // One that has not left yet goes along: the report is ready to be sent when all of it is there. One that came too late holds nothing up, and is told of after that.
  // going: the one before is on its way, or was. What is refused after their press stays refused.
  function along(was, next, going) {
    let left = false, sent = false
    return { press() { was.press?.(); next.press?.() }, close: () => next.close?.(), stop: async () => {
      let late
      const way = going; going = null
      if (!left) try { await (way ? way.catch(() => send(was)) : send(was)); left = true } catch (e) { if (was.thrown) left = true; else if (e.status !== 410) throw e; else late = e }          // thrown away: that this was not heard holds up nothing that was said since
      if (!sent) { await send(next); sent = true }
      if (late) throw late
    }, discard: async () => { const all = await Promise.allSettled([left || was.discard(), sent || next.discard()]), no = all.find(x => x.reason); if (no) throw no.reason } }          // what is with the service already was not meant
  }
  // The sound leaves on its own, whatever is on the screen. again: the person pressed. Without it a recording that was refused stays where it is.
  // All until the first await happens at once, so that whoever calls can draw right after it: the stage, the job, the entry in the list.
  async function hand(job, again) {
    const d = job.doc
    if (again) job.handle.press?.()
    delete job.error; d.stage = 'working'; job.closing = true
    jobs.set(d.id, job); on.place?.(d)
    const last = () => jobs.get(d.id) === job
    try { await job.handle.close?.(); job.closing = false; on.closed?.(); await (job.going = send(job.handle)); if (last()) jobs.delete(d.id) }
    catch (err) { if (last()) { job.error = err; job.late = err.status === 410; d.stage = 'failed' } }
    finally { job.closing = false }
  }
  const alone = job => void hand(job).then(() => on.handed?.(job))
  return {
    // place(doc): it is on its way and has to stand in the list. closed(): a microphone has closed. handed(job): one has left, or has not, without anybody waiting for it. rested(s): nothing is in hand any more.
    with(service, hooks) {
      on = hooks; service.leaving = id => jobs.has(id); service.onshort = id => missing.add(id)          // short: a recording that a page from before could not keep whole
      addEventListener('online', () => { for (const job of jobs.values()) if (job.error && !job.late) alone(job) })          // tried again by itself when the network is back
    },
    // ---------- in hand ----------
    // The very thing, no copy: an answer that comes late asks whether it is still this one, and not whether it is one of the same kind. kind: report, field or feedback.
    get now() { return now },
    begin(s) { return now = s },
    end(s) { if (now === s) { now = null; queueMicrotask(() => on.rested?.(s)) } },
    // Stops what is said into a field, once the microphone is open and the last sentence is there; or throws away what is in hand, at once. However often it is asked, one end comes of it. s.ends(): they wait for the last words. s.said(text). s.undo(): as before it began. s.over(open): the field is free, or it goes on.
    async release(cancel = false) {
      const s = now
      if (!s || s.kind === 'feedback') return
      if (s.closing && !(cancel && !s.handle)) return s.closing                 // stopped, and nobody has allowed the microphone yet: it can still be thrown away
      const field = s.kind === 'field'
      s.closing = (async () => {
        let handle = s.handle                                                     // thrown away: the microphone closes with the press, also while it opens or the service has not answered yet
        try {
          if (!handle) { if (cancel || !field) s.quit.abort(); else handle = await s.open }
          if (field) {
            if (cancel) await handle?.cancel()
            else { s.ends(); s.said(await handle.stop()) }
            if (cancel) s.undo()
            s.over(false)
          } else if (handle) await off(handle)
        } catch (e) {
          s.no = field && !cancel && handle?.no                                    // they stopped before the refusal was here: there is nothing to try again
          s.gone = field && e.status === 412                                       // somebody else is signed in: no second try helps. When nobody is, they can sign in elsewhere and try again
          if (handle && !s.no && !s.gone) { s.closing = null; if (field && !cancel) s.over(true); throw e }
          if (field) s.over(false)
        }
        this.end(s)
      })()
      return s.closing
    },
    // ---------- stopped, and not all of it has left ----------
    of: id => jobs.get(id), all: () => [...jobs.values()],
    // Another recording can begin once the microphone of the one before has closed, also over the same report: on a weak line its sound may take minutes to leave.
    closing: () => [...jobs.values()].some(job => job.closing),
    add(job) { const before = jobs.get(job.doc.id); if (before && before !== job) job.handle = along(before.handle, job.handle, before.going); delete job.doc.silent; return hand(job, true) },
    again(id) { const job = jobs.get(id); delete job.doc.silent; return hand(job, true) },
    // What a page from before could not hand over: first all of it is entered, and leaves after the list was drawn with it. doc: of one that is not here yet
    take(handle, doc) { const old = jobs.get(handle.id); if (old) old.handle = along(old.handle, handle); else jobs.set(handle.id, { doc: doc(), handle }) },
    leave() { for (const job of [...jobs.values()]) alone(job) },
    // The very one they meant: another may stand in its place when it is gone.
    async discard(job) { await off(job.handle); if (jobs.get(job.doc.id) === job) jobs.delete(job.doc.id) },
    // Asking whether a piece is missing changes nothing. told(id): they have been told, or it no longer matters; says whether there was anything to tell.
    short: id => missing.has(id), told: id => missing.delete(id)
  }
})()
