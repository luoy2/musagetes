# Musagetes

**Avoid unnecessary secondary labels and descriptions. Let the layout do the explaining.**

This holds for every screen of the app and for every page an agent sends through it.

- Remove subtitles, captions, hints and helper sentences that repeat a heading, a control or a visible state.
- Show state with a mark, a position or a number. Keep field labels, errors and the way out of an error in words.
- While the person looks and talks, the app only takes notes: no voice, no cards, no words over the report. A small moving figure stands at the block they
  speak about; then the block is circled, and its tag shows what was said.
- A tap is sent at once: picking an answer, approving. No confirm button, no second tap. It can be taken
  back for a few seconds; later changes are made where it stands among what is done. Dictation is the exception: the words stay in
  the field until 「确定」. So is choosing again in a
  questionnaire that was sent: one question first, whether to overwrite the answer and send it again to the session that asked.
- The agent is told of everything they did for it at once, a minute after the last of it. Five minutes after the first it goes out in any
  case; that limit is ours. It is stored at once, and what is changed or taken back meanwhile leaves no trace.
- What was said over a report is checked first: when they stop, their own words, which they correct, then 「发送」. A stop is a pause: they stay in the report, with one button to talk on and one to send.
  Never take them away from what they read, say or write.
- Sending is the reward: a short, professional moment that makes finishing feel good. A tap skips it, and it runs
  only once the service has the answer. No music, no mythology, no celebration kitsch.

Read [PRODUCT.md](PRODUCT.md) before you change behaviour, [DESIGN.md](DESIGN.md) before you change how it looks, and `./musagetes --help` for the commands.

## Rules

- We record and mark, the agent understands. The service turns speech into text and ties each stretch to
  the block of HTML it was said over. It runs no language model, except to sum up when the agent cannot be reached at the
  stop. Rules of our own never complete a word, drop one, or turn a remark into an approval.
- Every answer returns to the session that asked. A letter is in the database before anyone is told about it. Only `store.py` holds SQL; what protects a letter is
  decided in `backend/schema.sql` and proved by `backend/proof/run.sh`.
- No agent acts before the person sends. While they talk the agent hears the words, to remember and not to act on. Only the letter counts: nothing they have not seen or have deleted is in it. Silence is never passed on as
  "no comment". A question left open is passed on as open, and never as an approval.
- No vendor is assumed. A new agent client needs an address, a way to be woken and a plugin, and nothing else changes.
- The code holds no machine details and no keys. They live in `~/.config/musagetes/config.json`, which names the
  commands that fetch a key when it is needed.
- Reports are untrusted pages: keep them in the sandboxed frame with no network access.
- Recordings, letters and decisions live in the database and in `~/.local/state/musagetes`, never in this repository. `pages/` is ignored
  because it can show other projects' private work.

## Capabilities

What the product can do stands in [capabilities.toml](capabilities.toml). A new ability is entered there first, as `planned`, in a commit of its own; the code follows, and every commit names the abilities it touches
(`Capability: talk, mark`). `./release` is the only way to go live. The checks say what is missing and how to put it right; do not go round them.

## Check a change

Work in a worktree: the main checkout is live, and its pages are read at every request. `./check.sh quick` while you work; `./release check` is all of it, some eight minutes, and a second one waits at `check.sh` until the first is through; `./release BRANCH "what"` goes live.
`./release post` says what the test after going live has not seen yet, and `./release post off 8h` puts that test off.

- `test_chains.py`: the four chains in both browser engines. A new way in is gone through there, and its content looked at. `test_random.py`: what always has to be true. A case it finds: write it down as a test with a name of its own.
- `test_agents.py`: the real Claude Code and Codex, set up from nothing by the guide in `site/skill.md`, until the answer is back in the session that asked. It opens them in Rex, with a model that is played; without Rex or one of them the full check does not pass.
- `compare.py`: the stand-in of `test_app.py` against the service, the rules and the page of the version before against this one.
- `.venv/bin/python trial.py` starts a copy with made-up work. Open it in a browser and use what you changed, at phone width in both orientations too. If you start a copy with `./musagetes serve` instead, name a `MUSAGETES_STATE`, `MUSAGETES_PORT` **and `MUSAGETES_DATABASE`** of its own, with
  `MUSAGETES_CODEX=/usr/bin/true`.

