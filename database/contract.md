# The contract between the parts

Two sides are built from this file: the **service** (`store.py`, `web.py`, `worker.py`, `clock.py`; `serve` runs them in one process) and the **client** (`client.py`: the commands `send ask read listen channel` and the plugin). They share `config.py` and nothing else. The service also owns `rules.py` and `listen.py`. The mesh between agents (`agent_send`, `agent_sessions`, `agent_name`, `agent_sent`, `write_to`, `hand_over`) has no function and no route in step 1.

## 1. Rules for every function of `store.py`

- `who = store.Who(person, device)`: a uuid as text, and a credential's id or None. Worker and tick pass `Who(person, None)`.
- One call is one transaction: `begin`, `select begin_as(person, device)`, the work, `commit`. Section 5 adds `set local role musagetes_agent` after `begin_as` and `reset role` before a statement of its own. Driver: psycopg 3 (in `.venv`, still to be added to `requirements.lock`) with `prepare_threshold=None`; login role `musagetes_app`, whose settings hold search path and time limits.
- Times leave as text, `%Y-%m-%dT%H:%M:%S%z`, local. `todo` is a to-do's id, `rid` a recording's, `run` the uuid that `claim` gave.
- `request`: the phone's or client's id for one action, the same when it is sent again. `page`: the page number the phone had. Both may be None.
- After its commit the store itself calls `store.start_worker(person, rid)` when the database asked for a worker ('start', `"start": true`, or `wants_worker`). `serve` sets that variable. Nobody else starts a worker, except the tick.

| SQLSTATE | Python | HTTP: `{"error": text}` |
|---|---|---|
| MU409 | `rules.Changed` | 409; for the phone the text is `changed` |
| MU404 | `KeyError` | 404; for the phone `not found` |
| MU403 | `PermissionError` | 403 |
| MU400, class 22, class 23 | `ValueError` | 400 |
| MU429 | `store.TooMuch` | 429 |
| MU425 | `store.MoreSound` | only the worker meets it |
| no connection, 55P03, 57014, class 08 | `store.Down` | 503, try again |

## 2. Store for `web`: the phone

Replies have the keys and meanings of the program before; what differs is said here.

| Function → reply | Database | Notes |
|---|---|---|
| `sign_in(secret) → (Who, kind)` or None | `sign_in(secret bytes)` | kind: `browser`, `computer`. No `begin_as` |
| `phone(person, secret, name) → (Who, new secret or None)` | `sign_in`, else insert `credential` (`browser`, `hash = sha256(secret)`) | the cookie, section 6 |
| `archive(who, words, tag, before, todo) → {entries, next, waiting?}` | select; the first search after a report has come writes its `words`, one search at a time | what is done, the newest first, 40 at a time. An entry is a letter (`kind` `answers` or `review`, with its `rows`), an answer that still waits to leave, under the id of its to-do, or finished work (`product`, `unread`). `next` goes into `before` for the page after it; null: that was the last. `words`: all of them must stand in the title, the text of the report, the questions or the answers, in capitals or not. With words also `waiting`: the ids of the reports that still wait and have them. `tag`: `questions` or `artifact`. `todo`: only what belongs to this one. `GET /api/archive?words=&tag=&before=&todo=` |
| `home(who) → {surveys, docs, done}`, with `feedback: true` for whoever has the button | select | `done` is the first page of `archive`. `GET /api/home` without `list` in its query also gives `letters` and `artifacts`, the same entries as two lists, for a page that was open before they were one. Each entry also has `page`. A letter has `session`: the name, else the id, of the session that would get a correction, and `asker`, how the person is told of it: `{name}`, else `{folder, program}`, and both may be null. `folder` is the last part of the project's path; a value with a slash is not kept; the client sends it for its own session only, and the first one stays. An answer has `choice`, the option alone. `left`: when the agent is told of it, which may lie ahead. A row of a sent review that was said over a block names it: `path` and `place` (its words); the phone draws the picture of it from the report. `saved` is always null. A question shows while `stands` and `sent` are both null; `stage` `open` and `done` read as null; a held verdict hides its report |
| `say_to_any(who, text, request) → id`, `unsay(who, id) → bool` | `say_sentence`, `drop_sentence`; tables `listener`, `sentence` (033) | what is said to no agent in particular: `POST /api/say`, `/api/say/<id>/drop` → `{heard}`, whether an agent may have it already; asked once more it is `true`. A request is one sentence for good: after it was taken back, the same request is `Late` (410). `home` has `said`, what is not answered yet: `[{id, text, added, at, with, since}]`, `at` `agent`, `looking` or `nobody`; and an entry whose report answers one has it as `asked`, in `/api/archive` too, where a search looks in it as well |
| `board_shown(who, id) → [line]`, `share_board(who, credential, on)` | select `post`; `share_board`; tables `called`, `post`, `credential.board` (035) | what the sessions said to each other about it. id: of the sentence, or of the report that answers it. `GET /api/said/<id>/board` → `{lines: [{from, about, computer, text, at, to?}]}`, the oldest first; `to`: it was for that session alone. `POST /api/connections/<id>/board` `{on}`: whether the sessions of this computer hear what is said to all, and write to others. `connections` has it as `board` |
| `hear`, `has_heard`, `take`, `write_line`, `board`, `pass_on`, `there_now` | `hear_anything`, `heard_anything`, `take_sentence`, `write_post`, `read_posts`, `pass_to`; `answer_letter` in `put` | for the tools of an agent. Each session that is told gets a letter with an id of its own, by which the service knows which session answers |
| `put_ring(who, sealed)`, `take_ring(who, sha256 of it) → sealed`, `ring_over(who) → bool`, `due_rings() → [{credential, closed, letters}]`, `rang(row, how)` | the same; table `ring` (039) | an address that wakes an agent, one for each connection: `ring.py`. `POST /ring/<ticket>` gives the secret it is signed with, once. `due_rings` each minute; how: `heard`, `later`, `over`. The database cannot read what is sealed, and no export holds it |
| `drop_number(who, id)`, `undo_number(who, id)` | `drop_number`, `undo_number`; table `number` (032) | `POST /api/number/<id>/drop`, `/undo`, for a minute. `home` has `numbers`: `[{id, name, project, value, at}]`, those with a value |
| `announce(title, page, until, instead, send) → {people, again, id?, at?}`, `tell_one() → {person, id, title}` or None | `announcement`, `announced`, `unopened`, `people()`, `tell_one()` | what whoever runs the service tells everybody (020). title: `{zh, en}`. In `home` it stands among `docs` with `notice: true`, once opened in `archive` as a `product` with `notice: true`; `report` and `todo` take its id, everything that answers does not know it |
| `review_open()`, `review_in(name, password, device) → cookie` or None, `for_review(who)`, `an_agent(person, name) → who` | `review_open`, `review_in`; `review_put` and `review_state` only as the owner of the tables (`review.py`) | the one account for who reviews the plugin. Whatever was wrong, the answer is None. While it is closed, `sign_in`, `trade_code`, `renew_keys` and `redeem` let nobody into it, whatever they hold, and opening it again brings back nothing that was made before |
| `first_time(who, step) → uuid` or None, `filmed(who, notice) → bool`, `had_back(who) → bool` | `first_time(step)`, table `counted` (027); `announcement`, `announced` | for `counts.py`: the random number of the account if it never took this step before, and whether they were told that the app is recorded: `GET /api/film` gives `{film}`. The first only with `posthog.steps` or `posthog.notice` in the configuration, the second only with `notice` |
| `waiting(who) → int` | select | the badge, counted as before |
| `todo(who, todo) → {id, type, title, source, stage, done, silent, approve, final, opened, letter, page, sha256}` | select | takes the place of `meta`. type: `report`, `question` or `feedback` |
| `questions(who, todo) → [question]` | `item.said` in order | ValueError when it is a report. `GET /api/questions/<todo>` gives them for a questionnaire that was answered |
| `report(who, todo, opened=False) → bytes` | select, then `files.get` | opened: `hold_me()`, then `note('opened', 'person', todo, null, '{}')`, once |
| `about(who, todo) → str or [question]` | as above | the argument for `rules.names_in` |
| `draft(who, todo, watched=True) → {stage, silent, items, page}` | select; watched: `seen(todo, page)` | items: `rules.corrected({**rules.item(id), **said, "id": id}, {id: edit})` of rows not sent, without the `gone` |
| `keep_answer(who, todo, qid, a, request, page)` | `set_rows`; a empty: `take_back` | `rules.reply(q, a)` without `id`. Nothing there to take back and nothing sent: no error. a empty and a page: if another device was at that answer since, Elsewhere (409), also where it took it back itself and nothing is there any more |
| `tap(who, todo, what, log, request, page)` | `set_rows({"tap": …}, said => {"tap": {"attention": rules.attention(log, [])}})` | `{"kind": "none"}`, or approve: `kind, target: todo.approve, summary: "批准：" + target, block: {"text": target}` |
| `undo(who, todo, request, of=None)` | None: `take_back(todo, {tap})`; else `undo_set(todo, of, request)` | of: the request of the one `change` that is undone, whatever has waited or left since. Undone once, it stays so: asked again it changes nothing. The row changed since: Changed. No such change: KeyError |
| `change(who, todo, {row: words, answer, None or False}, request, page)` | False: `take_back`, as it was sent, and Changed for an answer or a tap that was not sent yet; the rest: `set_rows` with `edits` | a label of the question becomes `choice`, other words `text`; an answer is `{choice}`, `{text}` or `{more: true}`; `tap: {approve: the act}` approves a report after remarks were sent about it: ValueError for other words, Changed where it is approved already or no remark stands any more, KeyError where nothing was sent; with `empty: true` the page showed the question without an answer: then it may be given anew, and Changed where another one stands meanwhile; `note-…`: `{kind: note, summary, edited_by_owner}`, said `rules.note`; as `{text, at: {block_id, path, target, section}}` also with `block` and `placed_by_owner`, about a report, and without `at` about no part of it, also when it was stored with one before; a row that stands, `{at: {…}, was: {path, text}}` without words: it is about that passage, its words stay, and Changed where it no longer reads as `was`, what the page showed; other words keep the passage it stands at; `tap`, once sent: `{kind: note, summary, edited_by_owner, block: {text: target}}`. Both kinds in one call: the second uses `request + ":back"`. `note-…` also about an open report without a letter when something of theirs was on its way before, as when all of it was taken back within its minute; the database refuses it otherwise |
| `edit(who, todo, {row: {summary?, answer?, gone?, at?: {block_id, path, target, section, was}}}, request, page)` | `set_rows(rows, request, page, said, edits)` | rows: `rules.settled(rules.corrected(…))` without `id`, or null. edits: whole, merged by `rules.keep`. Not `ready`: Changed. page: the draft as the phone read it last; a row that another device was at since then: Changed |
| `check_out(who, todo, shown, request, page) → letter id` | `press_send(todo, the present page, shown, request, looked)` | page: the draft as the phone read it last; None from a page of before. A shown row that does not stand any more, or a row that another device was at since that page: `Changed`. What the same device did since then is no reason. looked: `attention` of the recordings that are `heard`, merged as `deliver` did. Already `done` without a stage: its letter, no error |
| `throw(who, todo, these, failed, request)`, `drop(who, todo, failed)`, `retry(who, todo)` | `drop_these`; `drop_said`; `retry_said`, then `wants_worker` for each | these: `[{id, seq, have}]`, as `draft` names them in `drops` (`to_throw`): each recording with the entry of the log by which it was last heard, failed or had something thrown away, and the pieces that were there. failed: only what could not be read was meant. All of them or none. The same request once more, discarded, or unknown: done. One of another report, or none: refused. No longer as it was named, or no longer what was meant: Changed. `drop` takes whatever there is and is for a page from before |
| `start(who, todo or None, device, request) → rid` | `done_before`, `pays`, `start_recording` | None: into a text field, device `{"about": todo}`. An old request gives its recording, whatever is left. Whether they have the larger allowance is asked once, and the recording keeps it |
| `drop_report(who, todo)`, `keep_report(who, todo)`, `drop_reports()` | `drop_report`, `keep_report`, `to_drop`, `drop_now` | One report, or what was said about the app itself, for good. Its room is free at once; for six seconds it can be taken back, later `Changed`. Then the report, its file, recordings, pictures, letters and what was said about it are gone, also from a copy that is restored. `removed` keeps for 60 days that there was one: a session that still waits is told once, and asked for later its letters are `{from: "service", id, kind: "removed", text}` |
| `start_feedback(who, todo, device) → rid` | insert `todo` (kind `feedback`), `start_recording` | what the person says about Musagetes itself. `POST /api/start` with `feedback: true`; the phone makes the 32 hex digits up, so a repeated request makes no second one. It goes to whoever sent the to-do that `feedback` names in the configuration, so only the person who has that to-do has the button. Anybody else: KeyError. The rest is as for a report, under the same id. Empty or thrown away, it is in no list and in no count |
| `put_film(who, rid, bytes)`, `films(who, todo) → {rid: [{items, w, h, whole, png}]}` | `add_film`, select | `POST /api/pictures/<rid>`, `GET /api/pictures/<todo>`. Only for feedback: the parts of the app they spoke about, as the phone drew them: `[{id, w, h, whole, png}]`, `png` in base64, `id` the block as the log names it; one that looks different is another block. `items`: the rows about it, by that number alone, here as in the letter (`rules.drawn`). The first one for a recording counts |
| `put_piece(who, rid, n, data) → bool` | `put_piece` | False: thrown away, not kept |
| `looks(who, rid, log) → [block id]` | update `recording.looks` unless discarded | the blocks of `rules.said_rows` over `heard` that end 1 s before `log.duration` |
| `begin(who, rid, pieces=None, why="person") → {status, missing: [n]}` | `stop_recording` | None: nobody waits for more sound |
| `discard(who, rid)` | `discard_recording` | |
| `words(who, rid) → {text, status}` | select `heard`, `tail` | text field only. The row is gone: KeyError |
| `hearing(who, rid, log=None) → {text, tail}` | select `heard`, `tail`, `tail_at` | what is being said over a report: the last 8 finished sentences, and the unfinished one, which goes nowhere else. Thrown away: both empty. No such row: KeyError. With `log`, `{events: [{t, type, id}], duration}` in ms: `{text, id, live, said, from, to}`, the last row by `rules.said_rows`, its block, whether it is still being said, the blocks of the finished rows before it, and the seconds around which the phone sends its events the next time |
| `device(who, {endpoint, keys}) → bool` new | `credential.push, push_id, push_host` | sealed by `seal`/`push_id`, key `ROOT/seal.key`. The same `push_id` is first taken off the person's other entries, and by the database off everybody else's: a phone tells only who signed in on it last |
| `belongings(person) → {name, made, todos, answers, letters, between_agents, recordings, connections}` | select | all that somebody takes along, for `export.py`; without what they deleted, and with `whole` false for sound that may still have something of it: not silent yet, or never to be cut for certain (`sound_to_take`, `recording.uncut`). One look at one moment, and no file is read meanwhile |
| `phones(person) → [(credential id, address)]`, `holds(person, id, address) → bool`, `forget_phone(person, id, address)` | select, update to null | `holds` right before each phone is told: only this very address with its keys; forget at 404 and 410, under the same condition |

Where the other old functions went: `folder, meta, recordings, unsent` → `todo` and selects; `new_todo, ask` → `put`; `answer, deliver, verdict, correct, settle, due, release` → the database; `analyse` → `worker.py`; `letters, read` → `read`; `voice, awake, reachable` → `reachable`.

## 3. Store for the worker

The order: `claim`, sound and `keep`, `tell_live`, after the stop the rows, `said_all`, `file_sound`. Status other than `recording` or `stopped` at `claim`: only `file_sound` is left. A lease lasts 15 s; `keep` renews it, so it is called at least every 5 s, **also while `recap` runs** (up to 60 s).

| Function → reply | Database | Notes |
|---|---|---|
| `claim(who, rid) → dict` or None | `claim` | the row of `recording`; None when its id is null. A new `run` each time |
| `state(who, rid) → {status, have, missing, complete, looks, heard, used, covered}` | select, `sound_of(rid)` | ranges as lists `[[a, b], …]`, b not included |
| `sound(who, rid, n) → (m, bytes)` | `recording.file`, `piece` | pieces n to m-1 without a hole; m = n: not there. n is 0 or at least `filed` |
| `keep(who, rid, run, more=[], tail=[]) → bool` | `keep`, then `tail_at` | more: finished sentences `{start, end, text}`. tail: the unfinished one in pieces, `(start, end, text)`; its words go to `tail`, their seconds and lengths to `tail_at` (migration 004). False: stop at once |
| `let_go(who, rid, run, why=None, back_to=None) → bool` | `let_go` | why: it counts as a failed try |
| `tell_live(who, rid, run, rows) → float` | `tell_live` | rows of `rules.said_rows`, each `{start, end, **rules.mark(row)}`. The reply is the second up to which the agent was told |
| `reachable(who, todo) → bool` | `voice_until > clock_timestamp()` of `todo.session` | |
| `said_all(who, rid, run, read, items, filled=None) → stage` | `said_all` | items: `rules.item` dicts with `start < end`, also the ones with `ask`. The store makes `said` (without `id`) and `stands` (`settled(corrected(item, {}))` without `id`). MoreSound: listen on |
| `over_hole(who, rid, run, a, b) → bool or None` | `over_hole` | before a worker goes on over the pieces a to b that are missing. False: something has come there, look again. None: the recording is not its own any more |
| `file_sound(who, rid, run, upto)` | insert `file`, `files.put`, `file_sound` | the row in `file` first, committed, then the object |

**When the agent cannot be reached.** After the last sentence, before `said_all`, and only when there are items: `reachable` is False → `listen.recap(items, title)` once. It puts `summary` and `by_model` into the items and leaves `quote`. Any error, also a missing `vision`: the words go on alone. No other call to a model anywhere.

## 4. Store for the tick

| Function → reply | Database |
|---|---|
| `due() → [{what, person, id}]` every second. `leave`: `touch(person)`. `work`: `wake(person, rid)`. `quiet`: `begin(Who(person, None), rid, None, "page closed")` | `due()`; `touch` is an empty transaction; `wake` asks `wants_worker` and starts a worker |
| `notices(person=None) → [{what, person, id, title}]` each minute; `web` calls it with its person after `put` | `take_notices`. `person` null: for the owner |
| `noticed(person, what, id)` after a push that worked | `todo.notify_at = null`; for `unread` and `old …` nothing |
| `ticked()`, `backed_up()`, `last(what)`, `overdue() → [str]`, `purge(keep_sound)`, `sweep_files()` | `health.at`, `overdue`, `purge`, `spent_files` (delete the object, then name it in the next call) |

Text of a push, `{title, body, id, badge}`, by `what`: `new` the first question or nothing; `ready` "N 段话，等你发送"; `failed` "没转成文字，点开重试"; `silent` "没听清，点开再说一次"; `stuck` "没寄出去，一小时后再试"; `unread` "一天了，对方还没读"; `old tick`, `old backup` "定时任务停了", "备份过期了".

## 5. The agents' routes

Request: `POST`, JSON, header `Authorization: Bearer <token>`. No Tailscale header and no `X-Talk` is asked for. Reply: JSON. `session` is an address, `claude:<uuid>` or `codex:<uuid>`; the computer comes from the token, so another computer's sessions cannot be named. Errors, beside the table in section 1: **401** `{"error": "token"}`: no token, unknown, revoked or not a computer's; **413** body over 40 MB.

| Route | Request | Reply |
|---|---|---|
| `/agent/put` | `{session, request_id, kind: "report", title, source, html, approve?, final?, folder?}` or `{session, request_id, kind: "questions", title, source, questions, folder?}` | `{id, url: "/t/<id>", notified, listening}` |
| `/agent/wait` | `{session, process, take, told, deaf}` | `{notices: [notice], every}` |
| `/agent/read` | `{session, id?, folder?}` | `{letters: [letter]}` |
| `/agent/got` | `{session, ids}` | `{read: n}` |
| `/agent/tell` | `{session, request_id, text, to}` or `{session, request_id, text, reply_to}` | `{id, to, listening}` |
| `/agent/sessions` | `{session, about?}` | `{sessions: [{id, name, client, computer, about, me, listening}]}` |
| `/agent/name` | `{session}`, and one of `name`, `give_to`, `drop: true` or none | `{name}`: the name it has now, or null. Given away again to the session that has it already: done, not refused |
| `/agent/sent` | `{session}` | `{sent: [{id, to, at, step, title}]}`, the last 20 |
| `GET /agent/file/<letter id>/<what>?session=<address>` | what: `report`, or `film-<rid>` | the bytes; 404 when `agent_read(session, letter id)` does not name that file |

A letter of kind `feedback` has `feedback` (the to-do; each remark is `<feedback>/<item>` and keeps that number), `app` (`version, width, height, browser`, of the first recording), and `items` whose place is said in our own names: `page`, `part`, `tapped`. What stood on the screen is in `on_screen` and nowhere else. `files` has `film-<recording>`: `[{items, png}]`, the pictures of the rows in this letter and no other, chosen by the service from when each was said, so that no correction changes them; `musagetes read` makes `picture` out of it. Of an open report there is neither its title nor a picture.

Behind them, `Who` from `sign_in`: `put(who, **body) → {id, listening}` (`agent_put`), `wait(who, session, process, take, told, deaf) → [notice]` (`agent_wait`), `read(who, session, id) → [letter]` (`agent_read`), `got(who, session, ids) → int` (`agent_got`), `letter_file(who, session, letter, what) → (bytes, content type)`.

- **put.** `request_id` is required, made once per command and sent again with every repeat: the same id and content give the same `id`; the same id with other content is 400. `html` is the page as text. A title is required (the client takes it from `<title>` or the file name). Questions need `text` and their own `id`, options a `label`. `notified`: phones that took the push. `listening`: a process speaks for that session now.
- **wait.** `session`: one address, several with commas, or `codex:*` for all of that client on this computer. `process`: a text that stays the same as long as the process lives, also when it starts itself again. `take`: true only in the first question of a new process that speaks at once. `told`: ids said in the session since the last question; one that is not named comes again after 60 s. `deaf`: addresses whose last message could not be delivered, in every question until one was. `every`: seconds until the next question. Another process speaks for the session: no notices, ask on. Letters that are due together are one notice: its `id` holds all their ids with commas and goes into `told` as it is, its `text` says how many there are and ends with `musagetes read` and those ids. A colleague's word is always a notice of its own and waits for no minute. What the person does waits for a minute first, also for a process that has just started.
- **read.** `id`: one letter, or several with commas, each printed once; a letter that still waits and is not named stays where it is. Without `id`: everything unread, also what still waits.
- **deaf** is not known to `agent_wait`: after it, in the same transaction, `reset role; update session set voice_until = clock_timestamp()` for those hosts of this computer. So `reachable` says no.
- A **notice** is `{session: <address>, kind, id, title, from, n, text}`, every value but `n` a text. `text` is complete and ends up in the session as it is; the client adds nothing. `kind`: `letter` (from the person), `word` (from a colleague), `live` (what the service says: words said right now, words to forget, a name that moved, a report that the person has deleted). Only `letter` and `word` are named in `told`, read and confirmed. `n`: how often it was said before. The service words `text` in `rules.py` with the sentences of today's `notice`, `Live.tell` and `hush`; `marks` are the note's `live` rows without `start` and `end`.
- When to say an unread letter again is the database's business (10 min, 1 h, 4 h, then daily). The client keeps no clock for it.
- **read.** No id: all unread. An id nobody knows: no letters, no error. One about a report that the person has deleted: `kind` is `removed`, and `text` (`rules.REMOVED`, in the language of the person) says that there is no answer, which is neither an approval nor "no comment". Read again is allowed. Handing out does not confirm.
- **tell.** `to` is a name or a session's id, never the person; `reply_to` a colleague's letter that was handed out to this session, which counts as read with the answer. `request_id` as in `put`. A letter of the person is not answered here: no page shows the answer. Refusals are sentences in Chinese for the agent to read, and nothing was sent then.
- **name.** `give_to` is the session's place, not only its name: unread letters, open questions and open reports go to the other one, and what the person answers from then on reaches that one. The command says so to the session that gave it. What the other one had itself written to this session stays here.
- **sessions** ends after 100; the one that asks stands first. The client says at 100 that there may be more.
- **What another session wrote never stands in ours as it is.** A title, an `about` and the name of a computer go through `rules.line`: one line, no brackets or tags, no signs nobody sees, cut. `text` is printed only inside the JSON, with every kind of line break written out. Titles of the person's letters go the same way, because `send --to` lets another session choose them.
- **Known limit.** Which session speaks is what the client says; the token stands for the computer. Programs under the same system account are not kept apart from each other. None of them can write as the person: `from` comes from the column `by`.
- **Known limit.** A Codex thread counts as there for 10 minutes after its last command here (`read`, `got`, `sent`, `sessions`, `tell`, `name`, `put`): the helper that listens for all threads cannot say which of them is at work. One that works longer without a command can lose its name to a session of this computer that asks for it; after a day its letters and to-dos go along.
- A **letter** has the shape the skill explains, `{from, id, at, kind, title, …}`, and the client prints it as JSON. `from` is `机主` or the colleague's name or id, which holds only small Latin letters, digits, hyphens and one slash. The first five keys come from columns; nothing in `body` replaces them. The service makes it from `body`:

| From | `kind` | Keys |
|---|---|---|
| a report | `review` | `how` (`rules.HOW`, in the language of the person: `store.speaks`), `items` (rows but `kind: none`), `attention` (one dict), `as_spoken`, `sound_missing` |
| questions | `answers`; `withdrawn` when only that is left; `remark` when only notes are | `answers`, `remarks` (texts of `note-…`), `still_open` |
| the person, directly | `remark` | `remarks` with one text |
| a colleague | `word` | `how` (`rules.WORD`), `text`, `reply_to` (the message it answers, if it is an answer), no `title`; it is not the person's and approves nothing |

  Any of them may have `no_comment`, `changed`, `withdrawn` (`[{id, question?, was: text}]`, the text from `choice`, `text`, `summary`, `quote` or `target`, the first there is), `replaces` (the last id of the list, the earlier ones in `replaces_too`), `instead_of` (the old id that was asked for), `given_to` (a session that had this text before: check first whether it is done), and `files`: `[{what, url, sha256?}]` with `url` a path of the route above.
- An item with `by_model` has `summary` and `quote`; its id is not in `as_spoken`. The person's correction has `edited_by_owner` instead, and no `quote`: what they struck out is not told. `placed_by_owner`: they moved it to this `block` themselves.
- **got**: after the letter was written to `ROOT/letters/<id>.json` and printed. If `got` fails, the letter stays unread; that is not an error of `read`.
- **Pictures.** The client fetches the file `report` of the letter, draws as `pictures` does today (at most eight, into `ROOT/pictures/<letter id>/`), and sets `picture` in the item before it prints. Without a browser, or on any error: without.

**The client.** `channel` asks with `take` true, if the channel is on; `listen` with `take` false when `channel_on()`, so it stands by, else true. After `renew` the process goes on with its name from `MUSAGETES_PROCESS` and `take` false. No connection or 503: `listen` and `channel` try again after 1, 2, 4 … 30 s, for ever; the commands for 20 s, then exit 1 with one sentence. 401: the same for the commands without waiting; `listen` and `channel` go on asking, read `computer.json` again each time, say so in the session after a minute, and once more when they are accepted again. Other errors: the text to stderr, exit 1. `send` and `ask` print what they print today, and the warning when a Claude session is not `listening`. The Codex helper names a message in `told` when `codex queue` took it or timed out, and the address in `deaf` when it was refused.

## 6. Tokens, cookies, first start

- **This computer's token** lies in `config.COMPUTER` = `ROOT/computer.json`, mode 0600: `{"url": "http://127.0.0.1:58470", "token": "<43 signs>"}`. The client reads it at every start and takes no other source. `ROOT` follows `MUSAGETES_STATE`, so a trial service and its commands find each other and never the real ones.
- `serve` makes it before it opens the port, in this order; each step can be repeated after a crash:
  1. `store.owner(login, name) → person`: `person_of('tailscale', login, name, true)`, login as `owner_login` finds it. Then `update person set speech_allowed_at = coalesce(speech_allowed_at, now())`: whoever runs the service has put the speech key there.
  2. No file: `token = secrets.token_urlsafe(32)`, file written whole (`.tmp`, 0600, `os.replace`). Another port than in the file: `url` is written anew.
  3. `store.this_computer(person, token, hostname) → bool`: the hash is known → True, or False when revoked (the service says so in its log and leaves it). Unknown, and there is a computer of that name or only one at all → it gets this token and keeps its sessions: insert a `link` (`buys computer`, `renews` its id, one minute), then `redeem(code, sha256(token), hostname)`. Else insert a `computer`.
- The hash is SHA-256 of the token's UTF-8 bytes, everywhere. A move from the program before the database runs steps 2 and `to_new(…, owner=("tailscale", login), key=<seal.key>, token=<token bytes>)` before the first `serve`.
- **The phone** still comes in by the header `Tailscale-User-Login`. Which phone it is says the cookie `musagetes`: 43 random signs, set by `GET /` and `/t/<id>` when `sign_in` does not know it; `HttpOnly; SameSite=Lax; Path=/; Max-Age=34560000`, and `Secure` behind `X-Forwarded-Proto: https`. A request without it works, with `device` None.
- The phone's routes, bodies and replies stay, except: `POST /api/heard/<rid>` with `log` gives `hearing`, asked twice a second while they talk and at once after a tap (`GET` without it: a page from before 2026-12-25); `/api/finish/<rid>` may have the body `{"pieces": n}` and replies `{status, missing}`; every POST may have the headers `X-Request` and `X-Page`; every reply has `X-Version` (hash of `app.html` and `backend.js`). `/api/talk/<rid>/end` waits up to 80 s for `heard`, then 503. New: `GET /api/heard/<rid>` → `hearing`, to be asked once a second. Gone, because nothing calls them: `/api/todos`, `/api/chunk/<rid>/screen/<n>`.
- A page of ours says at the end of an address of `/api/…` and `/report/…` for whom it asks: `as=<the mark that X-Who gave its list>`; a recording says whose it is itself, and of the frames only that of an announcement says it. If somebody else is signed in the answer is 412, and nothing was read or written. Without `as` (the first request of a page, a page of before) it is answered for whoever is signed in. It is taken off the address at once and stands in no log.
- `GET /health`, without any sign-in: 200 `{"ok": true}`, or 503 `{"overdue": […]}`. `read-only` among them: the database takes nothing at the moment.

## 7. Configuration

`~/.config/musagetes/config.json` (`MUSAGETES_CONFIG`). Commands that print a key, never a key.

| Key | Meaning | Without it |
|---|---|---|
| `database` | connection text for `musagetes_app`, such as `host=/path/to/socket dbname=musagetes user=musagetes_app`; `MUSAGETES_DATABASE` goes first | `serve` ends and says so |
| `speech.ssh, .app_id_command, .access_key_command, .stream` | as today | no words; sound is kept, the recording fails and can be tried again |
| `vision.url, .model, .key_command` | the model for `recap`, as today | the words alone |
| `keep_sound` | such as `"30d"` | for ever |
| `backup.to` | a folder on another disk or machine | no backup; `/health` says so after 26 h |
| `feedback` | the id of something an agent has sent, as `list_sent` gives it: what the feedback button takes goes to that agent, and only the person who got it has the button | no button |
| `ask_every` | seconds, `every` in the reply of `wait` | 2 |

Environment, for both sides: `MUSAGETES_STATE` (`ROOT`), `MUSAGETES_PORT`; for the client `MUSAGETES_CODEX`. In `ROOT` the service adds `computer.json`, `seal.key` (32 bytes, 0600), `vapid.pem` as before and `files/`; the client `letters/`, `pictures/` and `requests/`. The folders `todos`, `sessions`, `mail`, `decisions` belong to the old program and are not touched.

## Changes

From the service, while it was built (nothing the client sees):

- `sound(who, rid, n, upto=None)` can end before piece `upto`; `state(who, rid, full=True)` leaves the long columns out when `full` is false. New in `store.py`: `said_before(who, rid, words)`, so that late sound gives rows only where it reads differently, and `last_backup()`.
- `retry` with nothing that failed is no error, as before. `home` shows a remark written under a questionnaire also after it was sent; it used to disappear.
- A worker whose stream fails lets go and drops the words of that try; the pause of 5 s before the next one also comes after the stop. A piece that arrives at the last moment inside a hole starts the listening again without counting as a failure.
- `backup.database`: the connection for `pg_dump`, which has to pass row security. Without it: `database` without its `user`, so the system user who owns the cluster. Seven dumps, one for each day of the week, by `rsync` after four in the morning; `seal.key` is not in it.

From the client, while it was built:

- **Who starts what.** `musagetes` runs `client.py`; its command `serve` does `from web import serve; serve()`. So `web.py` has a `serve()` that starts all parts. Until it is there, the script `musagetes` still runs `server.py`; its last line changes to `client.py` with it.
- **The Codex helper** had no one to start it: `serve` runs `client.helper` in a daemon thread, `import client` in the service is only for that. It asks for `codex:*` under the fixed name `helper`, so after a restart of the service it speaks at once and not after 70 s. A thread that refuses is tried again after 60 s to 10 min, as today. A trial on a copy of real data sets `MUSAGETES_CODEX=/usr/bin/true`, or old letters go into real threads.
- **A repeated command.** `send` and `ask` that got no reply leave their `request_id` in `ROOT/requests/` (named by a hash of the content). The same command within an hour uses it again, so an agent that simply runs it once more doubles nothing.
- **`renew`** also carries the ids for `told`. `MUSAGETES_PROCESS` counts only in the process that wrote it, not in its children.
