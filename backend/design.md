# The backend of Musagetes

The person conducts their agents from a phone. They read reports, talk over them, tap answers, and write to a session. Agents write to each other. Everything that is meant for a session goes the same way: one row in one table, brought by one channel. The service turns speech into words and stops there. What the words mean is worked out by the agent that reads the letter, which its user already pays for. One exception: when that agent cannot be reached at the stop, a model of ours sums up.

Labels. **Ran**: shown by `proof/run.sh` on a real Postgres 17 (411 checks, about 36 s), or by a trial that is named. **Doc**: read on the vendor's page. **Inferred**: my conclusion. **Guess**: nobody has tried it. A sentence without a label is a decision.

## 1. The picture

```
 phone ──HTTPS──> web ──────SQL──────> Postgres <──SQL── worker ──> speech service
                   │  └─ "start a worker" (a hint) ────────^          (listens, passes the words on)
                   │                     Postgres <──SQL── tick, once a minute
 agent's computer ─┘                     files: a folder, or S3
   one plugin per agent client: registers the session, holds the channel, has the tools
```

Five rules carry the design:

1. **The row is the promise.** A letter, a piece of sound or a due time is stored before anybody is told "ok". Starting a worker, waking a session and pushing to a phone are hints. A lost hint costs seconds, never a letter.
2. **A letter leaves by the clock.** `todo.leaves_at` says when. Whoever touches that person's data next finds the time past, and the letter leaves first, dated with that time. Nothing has to run at the end of the minute. Ran: three hours in which nothing ran, then the agent asked and got the letter. If one letter cannot leave because of a mistake, that to-do waits an hour and the person is told; everything else goes on (ran).
3. **The database decides, the program words.** 63 small functions in `schema.sql` and `migrations/` hold every rule that protects a letter. They never call outside. The program writes the sentences and talks to other services.
4. **One lock per person.** Every change takes it first. So two changes of one person never overlap and cannot deadlock. Pieces of sound and questions without news do not take it. A program that falls silent while it holds the lock is cut off after 5 s (ran); the limits belong to the database role, so they hold behind a pooler.
5. **Nobody here interprets while the agent is there.** No label is guessed from words. Speech recognition is the service that costs per use. The one call to a model is the fallback of section 5, step 7: the agent cannot be reached at the stop. An agent hears the words while they are spoken, but no agent acts before the person sends them.

Everything works through a transaction pooler: no `LISTEN`, no session settings, no session locks, no prepared statement kept across transactions (ran as a search of the schema; not run behind Supabase's pooler).

## 2. The tables

Eleven. B had ten; `installation` is gone, `file` and `health` are new, `letter` became `message`. The functions grew from 34 to 63: names and heirs, colleagues, live words, sign-in, files, the one minute. None of them is there for later use.

| Table | What it holds |
|---|---|
| `person` | who owns the rest: `issuer` and `subject` from the sign-in, never the mail address, which can change hands. Leave to send sound to the speech service. Its row is the lock |
| `credential` | a one-time code, a phone or browser, a computer. Only the hash of the secret. A phone's push address, sealed with a key from outside the database, and its keyed hash, so one phone is told once |
| `session` | one conversation with an agent, on one computer: public id, name, what it works on, which process speaks for it, its heir |
| `message` | **the mesh**: one thing for one session: from the person (a letter), from an agent (a word), or what the person is saying right now (live) |
| `todo` | a report or a questionnaire, and its stage |
| `item` | one question, one thing said, one typed row, one tap. Rows that a model wrote whole for the old program are kept apart, source `summary`. A spoken row that was summed up while the agent was away stays `spoken`: `stands` has the words and beside them `summary` and `by_model` |
| `recording` | speech over a report or into a text field: its finished sentences, who listens now |
| `piece` | sound as it came. Key (recording, number), so a repeated piece is harmless |
| `file` | what lies in the folder or in S3. Listed before it is written, so a crash leaves nothing behind |
| `act` | the log. Rows are only added; the program has no right to change them |
| `health` | when the last tick and the last backup were |

**`item` has three columns that matter:** `said` (what came in), `stands` (what the agent would get now), `sent` (what the agent was told last). A tap, a correction and a deletion are all `stands ≠ sent`. Taking back is `stands := sent`. A letter is the difference. This is B's idea, unchanged.

**What went when the model stopped writing the rows.** `recording` went from 28 columns to 22 and `item` from 14 to 12. The live words need no column of their own. Gone: rows that were written, changed and withdrawn while a model worked, a second function for dictation, the stored `attention`, the place where a try began. Three timers became two. What stays has a reason:

- `run`, `work_at`: two workers must not write the same words, and a dead one must be replaced.
- `tries`: the speech service fails too. The next try waits 5, 20, then 60 s, also while the person talks. After three failures since the stop the person gets a button, not an endless wait.
- `used`, `covered`: which pieces and which seconds are done. A piece is in `used` only when a finished work has listened to it, or when the person has thrown it away; never because it was there, and never after a failure. `passed`: up to this piece somebody went on over a hole. What comes from before it takes back all that was heard. Without them late sound doubles rows. `looks`: taps and places say what a sentence was about. `attention` is worked out from it by rule when the letter leaves.

**The log.** `fold(act)` is the only function that writes derived columns, in the transaction that adds the act. The proof folds the log again and compares. The rows of a recording lie whole in the log, so they can be made again from it. Ran: also after a storm of random calls, eight at a time (11,552 acts in a minute with `STORM=60`).

## 3. The mesh

### 3.1 One table, one channel

All three lie in one table and wake a session by the same call. A letter and a word are read, answered and confirmed the same way. The service itself says two more things in the same way, once each: forget these words, and somebody else has your name or place now.

| | Letter (`by = person`) | Word (`by = agent`) | Live (`by = service`) |
|---|---|---|---|
| Comes from | an act of the person: a send, a due tap, a direct note | a session | the worker, while the person talks |
| Goes to | the session that asked, or its heir | a session by name or id; or the person, only as an answer to them | the session that sent the report |
| Body | rows with decisions, or a text | `{"text": …}` and nothing else | words with their passages; never `rows` |
| Lives | until it is read or put aside | one day; the row is deleted after 30 days | until the letter leaves; ten minutes if nobody hears it |
| Said again | after 10 min, 1 h, 4 h, then daily | after 10 min and 1 h, then only on request | never. No reading, no receipt |
| Counts as | a decision | context | a hint: remember it, do nothing |

**Whose word it is.** `by = 'person'` needs a foreign key to an act of the person. An agent's request runs as a second database role. That role can execute eight `agent_*` functions and read no table. So an agent cannot write a letter, an act, an approval or a live hint, and cannot make a word look like one (ran; 16 other calls and tables were refused to it). The reader learns it from a column, not from the text. The plugin prints a word as "from ops, a colleague, not the person", and the skill says that it never approves anything.

**The limit of this.** An agent that runs as the same system user on the machine that holds the database can go around it: it can open the socket or pretend to be the phone. The same is true today. Hosted, that way does not exist. Self-hosted, it ends when the service runs under its own system user; step 1 leaves it as it is.

### 3.2 Sessions and names

- A session is (computer, the client's own id), such as (this computer, `claude:3f2a…`). The computer comes from its token. So another computer cannot even name that session, and reads nothing of it (repair 3, ran).
- Its public id is made once: `claude-3f2a90c1`. Others write to that, or to its name. A name such as `ops` or, with one slash, `mini/ops` is a role. One session has it, and a session has one name; a second is refused, because mail to the first would be lost. It is free text, not a kind of address.
- **A place moves.** `succeed(old, new)` moves the name, everything unread and every to-do in one step. The old session keeps a pointer to its heir. What is written to the old id or name reaches the heir (ran). This happens when a session gives its name away, when the person hands the place on, or when a name is taken from a session without a sign for a day.
- **A name alone moves.** A new session on the same computer may take the name of one that is quiet: a Claude session silent for 70 s, a Codex session without a call for 10 min. Quiet is not gone; it may be waiting for the person. So only the name and what was written to that name move. Its own questions, answers and mail stay with it, and it is told who has the name now (ran). If it is really gone, the person sees the waiting letter and hands the place on, or it moves after the day.
- To another computer only the person moves anything, because letters follow. If the old session comes back and acts, it answers to itself again; earlier messages stay with the heir.
- **Handed out twice.** A letter that one session had been given and not confirmed says so to the next one: `given_to` names who had it. The plugin prints "check first whether it is done" (the database's part ran).

### 3.3 What a user installs

One plugin per agent client. It is the same package for Claude Code and Codex. `musagetes login` once per computer stores the computer's token. A new login on a computer the person knows renews it (section 9).

| Tool (MCP) and command | Database function |
|---|---|
| `send_report(title, file, approve?, final?, request_id)` | `agent_put` |
| `ask(title, questions, request_id)` | `agent_put` |
| `send(to, text, request_id)`, `reply(message, text, request_id)` | `agent_send` |
| `read(id?, pictures?)`, `confirm(ids)` | `agent_read`, `agent_got` |
| `sessions(about?)` | `agent_sessions` |
| `take_name(name)`, `give_name(name, to)`, `drop_name()` | `agent_name` |
| `sent()` | `agent_sent`: saved, said, handed out, read and answered are different facts |

- **`read`** prints the letter and also writes it to `letters/<id>.json` in the state folder of that computer. Then it confirms. If the reply is lost, the letter stays unread. Pictures: section 6.2.
- **An unknown name is refused.** So is an unknown argument. `send` says whether the receiver can be woken now. A send that succeeds and reaches nobody is the worst failure. So one request id for two receivers is refused as well (ran). Registering is a side effect of the first call. No separate step can be forgotten. **Any agent asks the person itself.** The answer returns to the session that asked. No session relays for others any more (ran).

### 3.4 Waking a session

Nothing connects to a computer. Each computer asks: `agent_wait`, every 2 s self-hosted (as today) and every 5 s hosted. Both are one setting. One question without news writes nothing (ran: 960 questions, no row touched).

| Client | How | State |
|---|---|---|
| Claude Code, started with the channel flag | the plugin's MCP process writes one channel notice | works today; the flag is needed while channels are a preview (doc) |
| Claude Code, without the flag | the plugin's monitor prints one line | works today |
| Codex | one helper per computer asks for `codex:*` and runs `codex queue --thread …` | the command works today; the helper is new |
| Codex's own tools | commands know the thread from `CODEX_THREAD_ID`; MCP tools need the thread as an argument, which a start hook gives | the hook is a guess |

- **One process asks for all sessions of a computer.** `agent_wait` takes several sessions in one question (ran). The first plugin process on the computer asks; the others register with it over a local socket, and one of them takes over when it ends (the local part is a guess). Hosted, it asks every 15 s when nothing has happened for an hour. Section 8 says why.
- One process speaks for a session. It has a 70 s lease. A second one stays silent. A process that has just started speaks at once and hears of everything unread (repair 1, ran). What is handed to one process goes to no other for 60 s. If it does not say "told", it comes again.
- The plugin never gives up because of an error. It waits and asks again. Only a revoked token ends it, and it says so in the session. Every value in a channel notice is a text; the mesh in use today lost notices over that. A Codex helper that dies between queueing and saying so gives the same notice twice. The letter is still one letter.

### 3.5 Chatter

An idle session must not be started again and again. 12 answers and one day come from the mesh in use today. 20 s, 2 min, 15 min and ten unread are guesses. Rule 1 slows a loop, it does not stop it: 123 turns a day still cost money. The person sees such a session in the list and can write to it; ending it happens on its computer. Four rules:

1. **Words wake at most every 20 s.** After ten wakes every 2 min, after thirty every 15 min. All that is due comes as one notice. A letter never waits, takes the words along and starts the count again. So does an hour without words. Ran: a loop that started a new thread every minute for a day, 1,440 words, made 123 wakes, and all words arrived.
2. **A chain of answers ends after 12.** The error says: put it before the person.
3. **Ten unread from one sender to one receiver** are the limit. Another sender still gets through.
4. **A word lives one day.** The sender sees that it ran out. Live words follow their own rule (section 5) and do not count as chatter.

### 3.6 What today's mesh has and this one does not

| Left out | What would bring it back |
|---|---|
| Several members, shared rooms | a second person who works with the same agents. Then every message needs a room, and row security a second rule |
| Topics, following them, sending to all | three or more sessions that must all read the same talk. Today: one word per receiver, answers know their question. Sending to all is also the quickest way to a flood |
| Merging that a sender asks for, longer lives | complaints about wakes that rule 1 does not catch |
| Passing a person's letter on, with proof | an agent that must show another one what the person decided. `message.id` could be cited; the receiver would read it by a new function |
| Agents in the cloud without a local process | an agent client that can be reached only by a call from outside. It needs a signed call per session and a policy who may start it |
| Steering a Codex turn that is running | `codex queue` waits for the next turn. If that proves too slow |

Moving over from the mesh in use is a later step; that mesh keeps running. The person can write to any session (`write_to`) and hand a place on (`hand_over`). Whether they read the talk between agents is open: the rows allow it, no screen is designed.

## 4. The life of a tap

1. The phone posts the tap with a request id. `set_rows` takes the lock, checks the choice, adds the act, sets `stands` and `leaves_at`. Then the phone gets its reply.
   **One minute for a session**. The moment belongs to the session, not to the to-do: `session.batch_since` is when the first thing began to wait, `batch_at` when all of it is told, a minute after the last act and five after the first at the latest, but never less than eight seconds after an act: so long the phone offers to take it back. Once all of it has been taken back, the next act starts anew. `gather` moves every held to-do and every letter that waits to that moment. A review that is sent becomes a letter at once; only `message.told_at`, and `announce_at` with it, lie ahead. So an agent that reads by itself gets it earlier, and is then not told again. What is changed or taken back before `told_at`, unread, leaves no trace: no `changed`, `withdrawn` or `replaces`, and no letter if nothing is left (`aside_at`); a review then waits as a report again. Each change has its request, and the log keeps what stood before it (`was`): `undo_set` puts back that one change, once, also after it has left, and then as a correction. The list shows what stands at once and dates it by the act, so nothing moves when the minute ends. What waits goes along to an heir and keeps its moment. A clock that was set back lets it go at once.
2. "Take back" sets `stands := sent`. It is refused once the letter has left. A tap that waited in a phone names the page it was made on; if another device changed that row meanwhile, it is refused and the phone says so. What the same phone did before does not count: two taps that waited together both arrive, and the later one stands (ran). The phone sends them one at a time, in order.
   An approval that was sent can be changed into words; it is a plain note then (ran).
3. After that time the next request for this person makes the letter: `begin_as` is the first statement of every request and lets due taps leave. If there is none, the tick does it within a minute. An agent that waits asks every few seconds, so in practice it is the agent who fetches it.
4. The letter says all that stands from the letter it replaces, what `changed` and what was `withdrawn`. If nobody had read the letter it replaces, it also hands on what that one had withdrawn, changed and replaced. An agent that never read it misses nothing. Ran: also after a minute of random calls the agent's picture is what stands.

Ran: 300 times a tap, its take-back and a reader met at the deadline: 105 taken back without a letter, 195 refused with one letter, nothing else (the last run). A sender killed at each table it writes to: no letter from the dead one, one in the end. 150 due taps and three racing requests: none doubled, none lost. With the lock taken out, the unique key (person, act) refused 20 of 20 second letters.

## 5. The life of a recording

| Status | Until | Then |
|---|---|---|
| `recording` | the person stops, or 90 s without a piece | `stopped` |
| `recording` | the person throws it away | `discarded`; the sound goes at once |
| `stopped` | the words are complete / there are none / the third failed try | `heard` / `silent` / `failed` |
| `heard` | the letter leaves / the person drops it | `sent` / `discarded`, or `sent` if a letter holds earlier words of it; the sound stays as today |
| any finished one | more sound than was listened to, or the phone names more pieces than were known | `stopped` again |

1. **Pieces.** Each piece is stored before it is confirmed. The first asks for a worker. Ran: twelve pieces ask for one worker, not twelve. 0.4 to 1.1 ms for 16 kB on a Mac, without the network.
2. **The worker claims it.** It gets a run number and a 15 s lease, renewed every few seconds. A new run shuts the old one out: a worker that hung and wakes up can write nothing (ran).
3. **It listens while the person talks.** It reads pieces from the table and holds the connection to the speech service. Finished sentences are stored with their seconds, the unfinished one beside them, so the phone can show both. Trial with the real service on one Mac: 0.2 to 0.35 s slower than direct. A worker killed midway made a pause of 4.6 to 4.7 s and lost nothing (3 runs of 34 s).
4. **The agent hears it live.** The worker makes rows from the new sentences and calls `tell_live`. One message leaves in 15 s; the interval is one constant in that function, because each costs the agent a turn. After the stop the rest goes at once.
   - The first message says: the person is annotating your HTML; remember this, do nothing, do not reply. The last says: wait for the letter.
   - A new worker goes on where the last message ended. The notice holds the words, so nothing has to be read.
   - When the letter leaves, the hints are deleted. What the letter lacks was deleted by the person and does not count.
   - Thrown away, or not there after all: the words are deleted here, and a session that had heard any is told once to forget them, from which second on; earlier words may stand in a letter. This also works days later (all ran).
5. **Stop.** The phone says how many pieces there are. The reply names the missing ones and the phone sends them. The first stop fixes an end 30 s later, which asking again does not move. After it the work goes on with what is there, and the letter says how many pieces are missing. The highest number ever named counts. A phone that comes back after the words were made and names more opens the recording again: nothing can be sent until the pieces are there or their 30 s are over (ran). A recording of which nothing came is counted in the next letter.
6. **Rows to check, by rule, and only after the stop.** The worker joins sentences: a pause, another place or a tap begins a new row. An utterance without a Chinese character is also cut at `. ? !` before a space, but only when its words say when each sentence was spoken; `gap` in `heard` notes that a space stood there. Each row has its seconds, the words, the passage and what was tapped. A stretch with a voice but no words becomes a row that says so. The rule is a pure function of the sentences and `looks`; it needs no service.
7. **If the agent cannot be reached, a model sums up once**. Before `said_all` the worker asks whether a process speaks for the session: `voice_until` lies ahead, so a program that starts itself again still counts as there. A Codex thread that refused its last message does not (both ran). Only then it calls `recap`. Each row keeps the person's words and gets `summary` with `by_model`. If the model fails, the words are shown alone. The database refuses a row by a model without the person's words, as an approval, or marked as the person's own (ran). There is no other call to a model. The lease is renewed while it runs.
8. **`said_all`** takes all rows in one step and ends the listening. It is refused if more sound came or if a sentence lies in no row: nothing said is dropped in silence. The to-do is `ready`, and the phone is told. The step took 3 to 6 ms (ran). In the trial the last words were there 1.0 to 1.3 s after the stop (4 runs); so the person sees their own words after about that time (inferred).
9. **Then the sound goes into one file.** The same worker does it after `said_all`, so nobody waits for storage. The recording stays on the list of work until the file is there: a dead worker or a storage that does not answer means another try (ran). What lies behind a hole stays in Postgres until the hole is filled.
10. **The person checks and sends.** They correct, delete, add. This step stays, because other voices get into a recording. `press_send` names the page and the rows on the screen: one unseen row, or a newer page, and nothing leaves (ran).

**Errors of the speech service.** In 2 of 33 trial runs it ended with 45000000, "last packet has been received already", because `hear.py` repeats the end packet every 2.5 s. Two changes: the end packet is sent once, and a try that ends in an error is never taken as complete. `let_go(…, back_to)` drops the words of that try, and the next one listens again from there. Words that an earlier worker had finished stay (ran).

**Late sound.** Each finished listening records which seconds became rows. The middle of a sentence decides whether it is new, because a second listening moves its ends a little. So a row the person deleted cannot come back (repair 8, ran). If a missing piece comes after all, the whole recording is listened to again, and only the words in the hole make rows (ran). A sentence that touches the hole may read differently now: "do … delete it" becomes "do not delete it". Then it must become a row, marked `again` with the row it is a second reading of, also when that one was deleted or sent. The database refuses to finish without it, and without the seconds that were filled (ran). The person chooses; the letter carries the mark.

**Dictation** is a recording without a to-do: no rows, no acts. The words come back into the text field. `web` stores which to-do they are for (`device.about`), so the worker can tell the speech service the names in it, as `names_in` does today. The sound goes at once, the words after a day. **Moving pictures.** Where a device can record its screen, the file goes to the storage and `add_film` ties it to the recording, also when the letter has left. It is never looked at here. iPhones cannot do it: Safari refuses (as today).

## 6. The life of a letter or a word

### 6.1 From saved to read

`saved → said → handed → read`, each a column of its own. Beside it `replaced` and `put aside`.

- **Said**: a process put the notice into the session. **Handed**: the text went out. **Read**: the client confirmed it. Only the last ends the announcing.
- An answer to the person counts as read when the phone has shown it: `seen`. Until then ten may wait, as between agents.
- An old id leads to the newest letter that replaced it, and the reply says so (repair 14, ran). An answer confirms its question in the same step.
- A letter unread for a day: the phone is told, daily. The list shows since when it waits, and for whom. The person hands the place to another session or puts the letter aside (repairs 9 and 12, ran).

Ran: 24 sessions wrote to each other and listened for 3 s. Every word was read by one session, once, without a deadlock. Half of the calls took 0.7 ms, 99 of 100 under 6 ms.

### 6.2 What a spoken letter holds

```
{"rows": [{"id": …, "at": [12.4, 17.0], "quote": "why this one, it costs twice as much",
           "block": {"path": "#costs > table > tr:nth-of-type(3)", "section": "Costs", "text": "Plan B 40 $"},
           "tapped": ["Plan B"]}],
 "as_spoken": [ids], "attention": [{"looked_at": …, "never_seen": …}], "sound_missing": 2}
```

- **`quote`** is what speech recognition wrote. `summary` is there when the person rewrote the row (`edited_by_owner`), or when a model summed it up because the agent was away (`by_model`). The person's correction takes the place of the model's sentence, of its mark (ran) and of `quote`: a sentence they struck out of a row is told to nobody. Where a model's sentence and `quote` differ, `quote` counts.
- **`as_spoken`** lists the rows that nobody has read: speech without a `summary`. So a row by a model is not in it, nor one the person rewrote (ran). The database adds it. For these the plugin prints before the letter: "These are the person's own words, written down by speech recognition. Nobody has interpreted them. There may be wrong words, half sentences and talk to themselves. Only an approval that is explicit and names one thing counts. If something is unclear and could lead to wrong work, ask back."
- **An approval as data exists only as a tap** on the act that the agent put up. The database refuses a spoken, corrected or typed row that calls itself one, whoever writes it (ran). An approval in words stays words, and the agent has to judge it.
- **Pictures are drawn on the agent's computer.** `agent_read` names the report's file and hash, as the person saw it, and the film if there is one. The program already does it (`pictures`): it opens the report in the Chrome of that computer, finds `block.path`, marks it and saves up to eight pictures. The plugin takes that function over and fetches the report first. Without a browser the letter goes without. For an agent that takes no video the plugin cuts pictures from the film. All of this costs the service nothing. The files are named only to the session that owns the letter (ran); I did not run the drawing.

## 7. The three jobs

One code base, one image: `musagetes web | worker | tick`. `musagetes serve` runs all three in one process.

| | `web` | `worker` | `tick` |
|---|---|---|---|
| Does | short requests; pushes what its own request caused | one recording: listen, pass the words on, make rows by rule, put the sound in one file, then push "ready" if the phone does not show it. Then it ends | starts what nobody took, lets due taps leave, stops closed pages, sends notices, purges, alerts |
| Started by | the request | a hint from `web` or `tick`, with nothing but the recording's id | a schedule, once a minute |
| Started twice | request ids and piece numbers make it harmless | `claim` gives it to one; the other ends | each notice goes to one caller |
| Fails | the phone or plugin repeats | the lease ends after 15 s; `due()` shows it; three failures after the stop, then `failed` with a button to try again. A failed upload is tried again until it works | the next minute |
| Stops | after the reply | saves the last sentence, `let_go`; a planned hand-over is not a failed try | after its list |
| Longest | seconds | hands over when the process ends | 50 s |

- The worst case for a lost hint is one minute. Self-hosted, `serve` looks every second instead. The program sets the person for one transaction with `begin_as`; if it forgets, it sees no row.
- **"Ready" is not pushed to a phone that shows it.** The request that serves the check page calls `seen` with its page number (ran). The notice is due 4 s after the words; the worker sends it then, and the tick does if the worker is gone.
- A worker may be started twice: the row says who works on it. `purge` and the backup set a longer time limit for their own transaction; everything else ends after 15 s.
- **A new version.** `web` changes at once; old and new both fit the schema, because a migration only adds. A running worker keeps its old code to the end of its recording (inferred).

## 8. What runs where

Here everything is one process, `serve`: `web`, the worker and the tick are threads of it, the database is a Postgres 17 of yours, reports and sound lie in a folder. The same program runs in a container with its
files in a bucket and people who sign in: [docs/hosted.md](../docs/hosted.md).

- `store.start_worker(id)` and `files.put/get/delete` are the only two places that know where they run. Only `web` and `worker` hold the key of a bucket, and every key is looked up in `file` under row security first.
- **One process per computer asks** for all its sessions, every 5 s, slower when nothing goes on: ten sessions that each ask are ten times the calls.

## 9. Signing in

**One place.** `person_of(issuer, subject, name, may_join)` turns a verified identity into a person. The program has checked the proof before it calls. Everything after it is the same everywhere: the browser gets our own cookie, whose hash is a `credential`. Provider tokens are not kept.

| Where | Who vouches | How |
|---|---|---|
| People sign in (`sign_in`) | Google, or any OpenID provider | the code flow with PKCE at `/sign-in`; `sub` is the subject. It is used once |
| Self-hosted, today's way | Tailscale | the header that `tailscale serve` adds; only the configured login may come in |
| Self-hosted, OpenID | any provider, by client id and secret in the config file | the usual code flow with PKCE. Only the configured subject may come in |
| Self-hosted, neither | the operator | `musagetes invite` prints a one-time code for ten minutes |

- Self-hosted there is one way at a time; it can be changed later and everything stays (ran).
- **A computer:** `musagetes login` shows a code that a signed-in phone approves. The token is shown once and stored in a file with mode 0600. Revoking a phone or computer is one tap.
- **The same computer again:** the phone asks "a new computer, or the computer you had?". The second answer puts the new key into the old entry (`renews`), also up to 30 days after it was revoked. Its sessions keep names, questions and mail, and the old key is dead (ran). **The same phone again:** its push address moves to the new entry, found by the keyed hash. So revoking the phone also stops its notices (ran).
- **An iPhone app on the Home Screen** may not share Safari's cookies (guess). Then the sign-in must happen inside the app, or by a code.
- Row security compares with `me()`, a setting of the transaction. It uses no function of Supabase (ran). A first sign-in three times at once made one person (ran).

## 10. How long things stay

| What | Kept |
|---|---|
| Sound and film of a report | for ever, as today. One setting, `keep_sound = 30d`, deletes older ones, also of words that were never sent (repair 4). A piece that comes just before is listened to first, and one that comes after is refused (008). Rows and letters stay |
| Sound thrown away, or dictated | deleted at once |
| What was deleted before it was sent | ten minutes after the last change to that to-do: the words from `item`, `act` and `recording`, the seconds from the sound (`wipe_deleted`, 007). What was typed waits for no recording, and neither do words written in the place of a verdict; the verdict can be given again, and its words go all the same. Of a row that stays, only the wordings go that no letter had and that do not stand now (`stale`, 009), the spoken words among them when the person put others in their place. Which act wrote a wording decides, not how it reads; `kept` only keeps a step from touching what was there. Sound: a sentence that was struck out as a whole is made silent (`rules.unstruck`), and where that is not certain nothing is. What was deleted before 007 is marked `epoch` and stays. A recording goes when all its pieces are here, all of them were listened to and no worker has it; pieces that never come are waited for seven days, and one that has come is listened to first even then. Each line of `to_wipe` is a transaction of its own Seconds go only if the recogniser timed the words itself (`exact` in `said` and `heard`; a number may be written otherwise than it was said): those of a deleted row only when every row that stays is timed so too, those of a struck sentence only when no word that is left can be its own. Else that sound stays until the recording goes (ran). It also stays where two rows share a moment, where one utterance came as one sentence with pauses in it, and where an earlier row reaches over a gap whose sound came later. |
| Reports, letters, the log | until the person deletes the to-do or the account. Both take everything below them (ran) |
| Words between agents; sessions nobody refers to | 30 days |
| Live words | until the letter leaves or the recording is thrown away. If nobody heard them, a day after they ran out at the latest |
| A recording of which no sound came | as long as its to-do: the phone may still hold the sound (ran, after nine days) |
| Backups | Supabase keeps 7 daily ones (doc), without the files. Self-hosted: section 11 |

A file is deleted in two steps: the row says when, the program deletes the object, then the row goes. If the program dies between, it does it again.

## 11. Each night

After four: `pg_dump`, then the files, to a second disk or machine that the configuration names. Only after both does it write `health.backup`. Without a target there is no backup, and the alert says so. Hosted, the same job runs in the worker's image over a direct connection (guess). A backup made before four does not stand for the day. `seal.key` is not in it. Beside it `monitor/backup.py` makes a copy every hour on the same disk, the keys included, and keeps 48. Once, before the old folder may go: restore that backup into an empty database and count.

`serve` does not open its door when the folder of a program from before the database is there and the database does not know its owner: that would be an empty Musagetes in place of a full one.

## 12. What each repair became

| # | Repair | Now | Shown |
|---|---|---|---|
| 1 | A new process hears of unread letters at once | `agent_wait(take)` | ran |
| 2 | Missing pieces | the reply names them, also after the words were made; fixed end after 30 s; the letter says how many | ran; the phone's part is designed |
| 3 | Reading bound to the computer's token | the session is looked up under that computer | ran |
| 4 | Unsent recordings purged | `purge` by age, whatever became of them | ran |
| 5 | Old to-do only for the same request id | the same words with another id, or none, are new | ran |
| 6 | No plain secrets | hashes; push addresses sealed; other keys outside | ran, a search of all columns |
| 7 | Nothing twice | one lock, run numbers, leases, unique keys | ran, with races |
| 8 | Deleted stays deleted | seconds that became rows never do so again, also when a second listening moves them a little | ran |
| 9 | Letters for a session that never returns | shown with their age; hand over, put aside; names with heirs; an old list on the phone leads to the heir | ran |
| 10 | Old phone page, newer service | every reply carries the version. A page that is older says so, finishes what it holds, then reloads | designed |
| 11 | Push only to Apple, Google, Mozilla | a rule on the column, beside the program's check | ran |
| 12 | Alerts | letter unread for a day, old backup, tick stopped: by the database, to whoever asks next, so a dead tick is reported by the next request of any phone. A notice without a person goes to the phone of the operator, whom the configuration names. Service down: `/health`, watched from outside; each plugin shows a system notice after 10 min without a reply | first three ran |
| 13 | The phone keeps taps and sound | IndexedDB until the service confirms; sent again with the same request id or number | designed; the service's part ran |
| 14 | Old id leads to the newest | `agent_read` follows it; `read` writes a file | the first ran |

## 13. What is not proven

**Needs a test before the hosted service is built, in this order:**

1. Speech from the cloud: does the service accept that address, how slow is it, how clean is the seam at a hand-over? Only a Mac was tried.
2. The time from the first piece to a listening worker in a container that has just started.
3. All of Vercel, Supabase, its pooler and its S3 interface. Nothing here has touched a cloud. The proof runs on a socket, where a call takes under 1 ms. Over a network each lock is held longer.
4. Sign-in through Google or GitHub, above all inside an iPhone Home Screen app.

**Needs a test in use:**

5. The plugin with real sessions of Claude Code and Codex. The proof plays both by calling the database.
6. **Whether agents understand raw words well enough**, which they get whenever they can be reached: wrong words, "this one", half sentences. A model that had the report and the taps did this at first. Also whether an agent really does nothing on a live hint: only the wording asks for it.
7. Pictures drawn on another computer than the one that holds the report; and one process that asks for all sessions of a computer. The Codex start hook for the MCP tools. The phone's storage: how long iOS keeps it, and what it does with an hour of sound.
8. How well the worker can name the seconds of a late piece: the proof gives them.

**Will show itself only in use.** The numbers for chatter, 15 s for live words, and a day until a quiet session counts as gone. Whether a model always treats a colleague's word as context. The database keeps the two apart; what a model makes of it is up to the model. One lock per person with one very busy person. Ran with 24 sessions; not with hundreds.

About 650 lines of SQL functions carry the rules. Fewer people read those easily than Python. The proof is the answer to that: whoever changes a function runs it in under half a minute. `proof/without.py` takes 38 repairs out, one at a time, each from the last definition of its function, and shows that a check notices each (ran). `check.sh` looks every time whether each is still found there, so a migration that writes a function anew cannot leave one behind.
