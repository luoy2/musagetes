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
- What was said over a report is checked first: when they stop, their own words, which they correct, then 「发送」. A stop is a pause: they stay in the report, with one button to talk on, one to type and one to send.
  Never take them away from what they read, say or write.
- Sending is the reward: a short, professional moment that makes finishing feel good. A tap skips it, and it runs
  only once the service has the answer. No music, no mythology, no celebration kitsch.

Read [PRODUCT.md](docs/PRODUCT.md) before you change behaviour, [DESIGN.md](docs/DESIGN.md) before you change how it looks, and `./musagetes --help` for the commands.

## Rules

- We record and mark, the agent understands. The service turns speech into text and ties each stretch to
  the block of HTML it was said over. It runs no language model, except to sum up when the agent cannot be reached at the
  stop. Rules of our own never complete a word, drop one, or turn a remark into an approval.
- Every answer returns to the session that asked. A letter is in the database before anyone is told about it. Only `store.py` holds SQL; what protects a letter is
  decided in the database: `database/now.sql` shows what is in force, a change is a new step in `database/migrations`, and `database/proof/run.sh` proves it.
- No agent acts before the person sends. While they talk the agent hears the words, to remember and not to act on. Only the letter counts: nothing they have not seen or have deleted is in it. Silence is never passed on as
  "no comment". A question left open is passed on as open, and never as an approval.
- No vendor is assumed. A new agent client needs an address, a way to be woken and a plugin, and nothing else changes.
- The program runs whole without `hosted/`. At work it asks that folder only through `server/layer.py`, whose answers hold where the folder is missing: nobody pays, and nothing speaks of it. Payment and what else is only for the hosted version never goes into another folder.
- The code holds no machine details and no keys. They live in `~/.config/musagetes/config.json`, which names the
  commands that fetch a key when it is needed.
- Reports are untrusted pages: keep them in the sandboxed frame with no network access.
- Recordings, letters and decisions live in the database and in `~/.local/state/musagetes`, never in this repository. `pages/` is ignored
  because it can show other projects' private work.

## Where things go

| Folder | What belongs there |
|---|---|
| `server/` | the programs of the service and of the command, the table of abilities, the packages they need |
| `web/` | what a browser gets from the service |
| `database/` | the design, the schema and its steps, what is in force, the proof |
| `test/` | every test, what only tests use, and the copy to try things out |
| `tools/` | what whoever changes the program runs: the checks, the comparison, the release |
| `deploy/` | settings to start from |
| `docs/` | what it does, how it looks, how it is run |
| `site/` | the home page, and what an agent fetches there |
| `plugin/`, `connect/`, `skills/`, `.claude-plugin/` | what Claude Code and Codex install |
| `clients/` | what is different from one agent client to the next |
| `posthog/` | what counts and records on the home page |
| `hooks/` | what git runs before a commit and a push |

- A new file goes into the folder whose row fits. If none does, add the row in the same commit.
- The root keeps what is looked for there: `README.md`, `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `AGENTS.md`, `CLAUDE.md`, `.gitignore`, `.dockerignore`, `Dockerfile`, `compose.yaml`, and the two commands, `musagetes` and `start`.
  `tools/places.py` reads this section: `check.sh` refuses any other file there, and a folder without a row.
- What others hold by its path does not move: the four folders that Claude Code and Codex install from, the two commands, and in the image `/app/musagetes`, `/app/.venv` and `/app/config.docker.json`.
- A program finds a file of ours by `REPO` in `server/config.py`, a test by `REPO` in `test/here.py`.

## Capabilities

What the product can do stands in [capabilities.toml](server/capabilities.toml). A new ability is entered there first, as `planned`, in a commit of its own; the code follows, and every commit names the abilities it touches
(`Capability: talk, mark`). `tools/release` is the only way to go live. The checks say what is missing and how to put it right; do not go round them.

## Check a change

Work in a worktree, never in the main checkout: `tools/release` merges there, and where a service runs from it, it reads its pages there at every request. `tools/check.sh quick` while you work; `tools/release check` is all of it, some eight minutes, and a second one waits at `check.sh` until the first is through; `tools/release BRANCH "what"` goes live.
**One round at a time goes live, by way of `staging`.** Each matter has a branch of its own, with the tests that belong to it run in both engines, and somebody else has read it; then it goes into `staging`, which has one pull request to `main` with a list of what is in the round. When all of the round is in, the whole check runs once, on `staging`; then it goes live, with the walk after it. Only what is broken on the live service is put right alone, and `staging` takes it over at once.
Where the configuration says `moved`, no service runs on this computer: the same checks, then `main` and the push, and it prints which commit to put there.
`tools/release post` says what the test after going live has not seen yet, and `tools/release post off 8h` puts that test off.

- `site/connect.sh` and `site/skill.md` are put together of `clients/common/` and the part of each client. Change them there, then run `python3 clients/build.py`. A new client is a folder in `clients/` and an entry in `clients.toml`.
- After a new step in `database/migrations`: `.venv/bin/python database/now.py` writes `database/now.sql` anew. `test_now.py` refuses an old one.
- `test_chains.py`: the four chains in both browser engines. A new way in is gone through there, and its content looked at. `test_random.py`: what always has to be true. A case it finds: write it down as a test with a name of its own.
- `test_agents.py`: the real Claude Code and Codex, set up from nothing by the guide in `site/skill.md`, until the answer is back in the session that asked. It opens them in Rex, with a model that is played; without Rex or one of them the full check does not pass.
- `test_copilot.py`: the connecting script and the program that wakes GitHub Copilot, with a Copilot that is played, and in the class `Real` the real one. That class runs only where `MUSAGETES_COPILOT` names the program; run it after a change in `clients/copilot/`.
- `compare.py`: the stand-in of `test_app.py` against the service; the rules and the page of the version before against this one; this page against the service before; and the tools, of which nothing may be taken away: one that has to go stays thirty days beside what takes its place.
- What lies on an agent's computer is a card (`site/card.md`, `plugin/skills/musagetes/SKILL.md`) and never changes by itself. How to use Musagetes stands in `site/guide.md` and `plugin/guide.md`, given out at every use: write it there. When a computer has to be connected anew, raise the number of the card, and `CARD` in `mcp.py`.
  In GitHub Copilot `clients/copilot/wait.sh` lies there too, just as long: what the service gives it after its name, and what it hears at `/waiting/`, an old one has to understand.
- `.venv/bin/python test/trial.py` starts a copy with made-up work. Open it in a browser and use what you changed, at phone width in both orientations too. If you start a copy with `./musagetes serve` instead, name a `MUSAGETES_STATE`, `MUSAGETES_PORT` **and `MUSAGETES_DATABASE`** of its own, with
  `MUSAGETES_CODEX=/usr/bin/true`.

