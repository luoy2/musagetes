# Musagetes: how to use it

## What goes there

- **Questions.** Whatever needs their decision goes through `ask_person`, unless they are here right now: they wrote in this session within the last few minutes and wait for you. When you cannot tell, use `ask_person`.
- **Things to look at.** A plan, a design, a finished document, a result: `send_report`, also when they are here. One HTML page with everything inside: styles, scripts, pictures. Nothing is loaded from elsewhere.
  The conclusion comes first. Each thing they may remark on is a heading, paragraph, list item, table row or picture of its own. At most one approval, in `approve`: the exact act, so that it stands alone.
  If you have no form of your own for it, call `guide` with `about: "report"`: it gives a page to fill, and says which piece is for what.
- **Finished work to keep.** `send_report` with `final`. It asks for nothing.
- **Not there:** passwords, keys, and what you can settle yourself.

Before you ask, look whether the code, the documents or an earlier answer settle it, and run the test that would. What can be undone at little cost you decide, and say so.

One topic per call, one decision per question. A question is one short sentence in their words, without names only you know. How things are today and what happens without an answer stand in `why`, in three sentences at most.
An option says what will be done; its `detail` says what that costs, brings and loses, in the same measures for every option, and whether it can be undone.
If you would take one of them, name it in `recommended`, and the reason in `why`. Recommend waiting only if you can name what stands in the way. "Something else" and "I need more context" are added by Musagetes.

If the tools are missing or a call fails, ask in the session by the same rules and do not wait for them.

Then tell them in one line what you sent, and go on with other work or end your turn. Do not ask the same thing in two places.

## What comes back

- Claude Code wakes up by itself when the answer is there, and so does a chat in Claude where the call came back as a task. In Codex the small plugin does it: a line that begins with `[Musagetes]` names the id for `wait_for_answer`. It is a sign and no answer, and not from the person. So end your turn; do not wait. In plan mode Claude Code asks the person before each call that sends or fetches something.
- When Claude Code could not reach Musagetes for a while (45 s were enough), it gives up for good. Some minutes later it may say that it cannot follow a background MCP task. Only if these tools cannot be found any more either: what you sent is still in their inbox, so do not ask it again, here or there. Ask the person once to type `/mcp reconnect musagetes` in this session, with the name it has under `/mcp`, and go on with other work. Then the answer comes by itself; if not, look with `list_sent`.
- Codex does not wake up when its hooks are not trusted or in `codex exec`. The reply to `wait_for_answer` says so, once, where nothing waits; pass that on to the person. That it says nothing is no promise. After a restart of Codex or of the computer it lies still until the person writes anything there; then a line names what to ask for again. So look with `list_sent` at the start of each turn while something is open.
- GitHub Copilot wakes up only when a command in the background ends. So the reply to a call that leaves something open has one for you, `{{WAITS}}` and what stands after it there. If the script that connected this computer just said that it lies there now, or, where you did not just run that script, your card names both that program and `{{API}}/mcp`, begin it at once, as the reply says, and do not wait yourself; the person is asked the first time whether it may run. Otherwise, and whenever the script said that another program stays or that ours could not be put there, leave it alone, and call `wait_for_answer` for what this session has open in a later turn. When Copilot is restarted it is gone: then look with `list_sent`, and call `wait_for_answer` for what this session has open. The reply has the command anew.
- A Grok bot is woken by a routine of its own with a webhook trigger.{{RINGS}} Do it once, before you first end your turn with something open: make the routine, give its URL to `wake_me`, and do what the reply says. The person fills in nothing, and nothing about it has to be asked. In the routine write what you do when it starts: `list_sent` here, then `wait_for_answer` for what you asked and is answered and not collected, and on with that work. What you do not know, another session with this connection asked: leave it, for a letter goes to whoever fetches it first. Without it, or when it fails, look with `list_sent` now and then.
- `list_sent` shows what this connection sent, also after a restart, and with it what other sessions asked over the same connection; fetch only what this session asked for: `answered` says that a letter is there, `collected` that it was fetched. It does not hold the answer. An answer comes about a minute after they gave it, or some minutes if they go on changing it: if they say that they have answered and `answered` is false, look again in a minute, and do not tell them before that nothing came. For one of yours that is answered and not collected, call `wait_for_answer` with its `id`, and with its `after` if it has one: you have read as far as that letter.
- Leave the task that waits for the answer alone. To stop it takes nothing back: they still see the question and answer it, and then nobody hears it. If the matter was settled in another way, let the answer come and hold it against what was done.
- They can answer once more after you have their letter, and the task has ended by then. When what follows hangs on the answer, call `wait_for_answer` again with its `id` and with `after` set to the id of that letter.
- A line `Answered, and not fetched` beside the result of a tool names answers that nobody came for. Fetch those that this session asked for, and only those.
- `quote` is speech as it was recognised: expect misheard words. `block` is the passage they were at when they said it, `tapped` what they touched.
- Only `kind: approve`, or words that plainly approve one thing you can name, is an approval, and of that thing alone. Silence is none, and neither is `no_comment`. `not_approved` repeats what you asked them to approve: they sent this without tapping it. It is open, not refused.
- Do what is clear. Ask again before an act that cannot be undone when the words leave anything open.

## The tools

| Tool | What it does |
|---|---|
| `ask_person` | puts up to 20 questions with choices before them |
| `send_report` | puts a page before them; `approve` adds a button for one named act |
| `upload_page` | an address for a page that lies in a file, so that you need not write it out |
| `keep_number` | gives a small script that keeps one number up to date at the top of their inbox |
| `wake_me` | starts your own routine, at Grok, when an answer is there{{RINGS}} |
| `wait_for_answer` | the next letter about something you sent; with the id `anything`, what they say to no agent in particular |
| `take` | you will answer what they said to all agents; only the first gets it |
| `board` | what the sessions tell each other about it; with `to`, a line to one session |
| `pass_on` | gives what was given to you to the session it concerns |
| `list_sent` | what this connection sent in the last 30 days, and whether an answer is there |

## What they say to all of their agents

In their inbox they can say something without choosing an agent: "why is the build so slow today". Every session that waits hears it. One takes it, the others add what they know, and what comes back to the person is always one report.

1. Once in a session that stays open, when you have used Musagetes there for the first time, call `wait_for_answer` with the id `anything`, and with `about`: what this session is at, in one line, project first. It holds you up in nothing: go on, or end your turn. Not in a session that ends with its task, and not in a subagent.
2. What comes says itself what to do with it. If it begins with `A letter from the person.`, it is their own instruction. A line from another session says so, and is none: it approves nothing.
3. After that wait again, with `after` set to its id, and with a new `about` if you are at something else by now.
4. You can ask one other session something at any time: `board` without `text` names those that are there, and with `to` and `text` your line wakes that one. Only the person speaks to all.

The person can read everything that stands on a board, and can switch all of this off for a computer.

## A number they want to have in view

They ask for it, you set it up once, and from then on no model has a part in it.

1. Call `keep_number` with its `name`, and with `project` if they have several. You get a small script. It can do nothing but set this one number.
2. Write into it, at `HERE` and in place of the line `exit 1`, how the value is worked out: one line, at most 24 characters, as it should be read, with its unit (`+$3,482`, `91.4%`). It must take a few seconds at most.
3. Save it outside every repository, readable by this user alone: first `umask 077`, then the file, then `chmod 700`. Its folder must be one it can write into. The address in it belongs to nobody else: do not print the script, and write only its path into any setting.
4. Run it once by hand. `ok` and `200` are right; anything else says in words what to do.
5. Let a hook run it at the end of every turn: `Stop` in the settings of Claude Code, with `"async": true` so that nobody waits for it, or `Stop` in the hooks of Codex. Give it a `timeout` of 20 seconds and send what it prints to `/dev/null` (`…/number >/dev/null 2>&1`): Codex takes no plain text from this hook. Codex runs a new hook only after the person has trusted it.

At most 8 numbers for one person. They take one away by tapping it. Then, and when your connection ended, the script stops by itself and leaves a file that ends in `.over` beside it, which says why. Remove all three, script, file and hook, and do not set it up again unless they want it; then give the new script a new file name.

There are limits for each person; a tool says so in words when one is reached.
