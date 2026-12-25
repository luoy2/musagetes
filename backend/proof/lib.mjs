// Every call goes the way the program would go: role musagetes_app (musagetes_agent for agents), one transaction, begin_as first.
// Each transaction takes any free connection and wipes it before use, as a transaction pooler may: nothing can lean on what an earlier one left behind.
// `host` owns the tables. The proof uses it only to look at results and to move time.
import pg from 'pg'
let good = 0, bad = 0
export const DB = process.env.DB, sleep = ms => new Promise(f => setTimeout(f, ms))
export const check = (what, ok, seen) => { ok ? good++ : bad++; console.log(`${ok ? 'ok  ' : 'FAIL'} ${what}${seen === undefined ? '' : ` [${typeof seen === 'string' ? seen : JSON.stringify(seen)}]`}`) }
export const part = t => console.log('\n' + t)
export const open = async (user = 'musagetes_app') => { const c = new pg.Client({ user, database: DB }); c.on('error', () => {}); await c.connect(); return c }
export const host = await open('host'); await host.query('set search_path = musagetes, pg_temp')
let line = Promise.resolve()
export const sql = (q, ...v) => { const r = line.then(async () => (await host.query(q, v)).rows); line = r.catch(() => {}); return r }
export const one = async (q, ...v) => Object.values((await sql(q, ...v))[0] ?? {})[0]
const free = [], waiting = []; for (let i = 0; i < 10; i++) free.push(await open())
const take = () => free.length ? Promise.resolve(free.splice(Math.floor(Math.random() * free.length), 1)[0]) : new Promise(f => waiting.push(f)), give = c => waiting.length ? waiting.shift()(c) : free.push(c)
/** One request of the program: wipe, begin, who, work, commit. */
export async function as([person, device], work, role) {
  const c = await take()
  try {
    await c.query('discard all'); await c.query('begin')
    try { await c.query('select begin_as($1, $2)', [person, device ?? null]); if (role) await c.query('set local role ' + role); const r = await work(c); await c.query('commit'); return r }
    catch (e) { await c.query('rollback').catch(() => {}); throw e }
  } finally { give(c) }
}
const run = (who, role, f, v) => as(who, async c => (await c.query(`select * from ${f}(${v.map((_, i) => '$' + (i + 1)).join()})`, v)).rows, role)
/** A function with one value. */
export const call = async (who, f, ...v) => Object.values((await run(who, undefined, f, v))[0] ?? {})[0]
/** A function that returns rows, or one whole row. */
export const rows = (who, f, ...v) => run(who, undefined, f, v)
export const agent = (who, f, ...v) => run(who, 'musagetes_agent', f, v)
export const no = async p => { try { await p; return 'allowed' } catch (e) { return e.code || e.message } }

// ---------- people, computers, to-dos ----------
let k = 0
export const person = name => one("insert into person (name, speech_allowed_at) values ($1, now()) returning id", name)
export const device = (p, kind = 'computer', name = '') => one("insert into credential (person_id, kind, name, hash) values ($1, $2, $3, sha256(convert_to($4, 'UTF8'))) returning id", p, kind, name, DB + ++k)
export const questions = JSON.stringify(['a', 'b', 'c'].map(id => ({ id, text: id + '?', options: [{ label: 'today' }, { label: 'tomorrow' }] })))
export const all = { a: { choice: 'today' }, b: { choice: 'today' }, c: { choice: 'today' } }
export const send = async (pc, self, to, words, answers = null, request = null) => (await agent(pc, 'agent_send', self, to, words, answers, request))[0]
export const file = async p => { const key = 'f/' + DB + ++k; await sql('insert into file (key, person_id) values ($1, $2)', key, p); return key }
export const putAsk = async (pc, s, req = null, title = 'Q') => (await agent(pc, 'agent_put', s, 'questions', title, 'q.json', req, null, null, questions))[0].agent_put
export const putReport = async (pc, s, approve = null, req = null, title = 'R') => (await agent(pc, 'agent_put', s, 'report', title, 'r.html', req, await file(pc[0]), 'sha', null, approve))[0].agent_put
export const set = (who, t, r, req = null, seen = null) => call(who, 'set_rows', t, JSON.stringify(r), req, seen)
export const past = t => sql("update todo set leaves_at = clock_timestamp() - interval '1 s' where id = $1 and leaves_at is not null", t)
export const letters = t => sql("select id, body, replaced_by, read_at, act, to_session, at from message where todo_id = $1 and by = 'person' order by act", t)
/** The minute is over for everything that waits. */
export const minute = who => as(who, async c => { await c.query('select hold_me()'); for (const q of ['update session set batch_since = null, batch_at = null where batch_at is not null',
  "update todo set leaves_at = now() - interval '2 s' where leaves_at > now()", "update message set told_at = now() - interval '2 s', announce_at = now() - interval '2 s', warn_at = now() + interval '1 day' where told_at > now() and announce_at is not null"]) await c.query(q) })
/** The id of a session, as others write to it. */
export const sid = host => one('select id from session where host = $1', host)
export const uid = (n, client = 'claude') => `${client}:${String(n).padStart(8, '0')}-1111-4111-8111-111111111111`
export const todo = async t => (await sql('select *, extract(epoch from leaves_at - clock_timestamp())::float as wait from todo where id = $1', t))[0]
/** What the clock does when nobody is there: nothing. The next request of any kind finds that it has left. */
export const look = who => as(who, async () => {})
export const leaveNow = async (who, t) => { await past(t); await look(who); return (await letters(t)).at(-1) }
export const done = async () => { console.log(`\n${good} passed, ${bad} failed`); await Promise.all([host, ...free].map(c => c.end())); process.exit(bad ? 1 : 0) }
