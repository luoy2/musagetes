# Musagetes

Conduct your AI agents from your phone: answer their questions, and review their work by looking at it and talking.
Answers go back to the Claude Code or Codex session that asked, and wake it.

[PRODUCT.md](PRODUCT.md) says what it is for, [CONTRIBUTING.md](CONTRIBUTING.md) how to work on it, [SECURITY.md](SECURITY.md) how to report a hole. [MIT licence](LICENSE).

## Parts

| Path | What it is |
|---|---|
| `client.py` | the commands an agent runs; they speak HTTP to the service |
| `web.py` | the service: the phone's pages and routes, the agents' routes, notices on the phones; `serve` starts it with the next two |
| `worker.py` | one recording: listens while the person talks, passes the words on, makes the rows |
| `clock.py` | what has to happen by itself: letters that are due, workers, notices, clearing up, the backup |
| `store.py` | the only file with SQL |
| `rules.py` | the words of every row: what the phone shows and what the agent gets |
| `listen.py` | from sound to sentences, and the one call to a model when an agent is away |
| `accounts.py`, `mcp.py`, `front.py`, `files.py` | for people who sign in and agents that come by a link: who may come in, the MCP address, the pages at a place of their own, reports and sound in a bucket |
| `words.js`, `words.py` | what we say to a person, in Chinese and English: the pages and the service read the same table |
| `postgres.py` | `musagetes setup`: the database and its tables |
| `config.py` | the state folder, the port and the configuration file |
| `app.html` | the app: every screen and its logic. It holds no data of its own |
| `backend.js` | the one object the app talks to: loading, saving, sending, recording, dictation, notifications |
| `hear.py`, `hear_openai.py`, `hear_grok.py` | speech to text while the person talks, by Doubao, OpenAI or Grok; runs where the speech key is |
| `probe.js` | added to each report: names its blocks, says where they stand in the page, and records taps, what is on screen and what is looked at |
| `sw.js`, `manifest.webmanifest`, `icon.png` | the Home Screen app and its notifications |
| `backend/` | the store, in Postgres: design, schema, contract between the parts, proof |
| `plugin/`, `.claude-plugin/` | one plugin for Claude Code and Codex |
| `connect/`, `site/` | for agents that come by a link: the hooks, the skill, the script that connects every client on a computer, and the page that hands them out |
| `monitor/` | watches a service on a Mac, and copies its data every hour |
| `config.example.json` | where to find speech recognition, and the model that sums up when an agent is away |
| `Dockerfile`, `compose.yaml`, `config.docker.json` | the service and a Postgres in containers: [docs/self-hosting.md](docs/self-hosting.md) |

## Install on Linux

With Docker: [docs/self-hosting.md](docs/self-hosting.md).

## Install on a Mac

Needs Python 3.12, `uv`, `ffmpeg`, `rsync`, Tailscale and Postgres 17 on a unix socket, with `backend/schema.sql` loaded by a role that may
create roles. `database` in the config says where it is. Run in this folder:

    uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.lock
    uv pip install --python .venv/bin/python -r requirements-test.txt && .venv/bin/python -m playwright install chromium webkit     # for the tests
    ln -s "$PWD/musagetes" ~/.local/bin/musagetes
    mkdir -p ~/.config/musagetes && cp -n config.example.json ~/.config/musagetes/config.json   # then edit it
    cp app.musagetes.plist ~/Library/LaunchAgents/
    launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/app.musagetes.plist
    tailscale serve --bg --https=8443 http://127.0.0.1:58470

    claude plugin marketplace add "$PWD" && claude plugin install musagetes@musagetes
    codex plugin marketplace add "$PWD" && codex plugin add musagetes@musagetes

Start Claude Code with `--dangerously-load-development-channels=plugin:musagetes@musagetes` and answers enter the session by
themselves; the flag can stand next to the same flag for another channel. A session started without it is woken by the
plugin's listener instead. Both repeat a letter until the session has read it.

`speech.ssh` in the config is optional: it names another computer that holds the speech key and makes that call. That
computer needs `websocket-client` installed for its system `python3`.

Speech is Doubao, OpenAI or Grok, with your own key. `speech` in `~/.config/musagetes/config.json` describes the one in use; keys are never in
the file, only the commands that print them. The service also reads a whole recording again when the live stream broke.

- **Doubao** (Volcengine), the default, as in `config.example.json`. The account needs its streaming recognition
  (`volc.seedasr.sauc.duration`, or another one named in `speech.stream`). An account with one API key instead of an app id and an access
  key names `key_command` in place of the two. Outside China BytePlus documents the same protocol and the same `stream` at another
  address, which we have not tried: `"url": "wss://voice.ap-southeast-1.bytepluses.com/api/v3/sauc/bigmodel_async"`.
- **OpenAI**: `"speech": { "vendor": "openai", "key_command": "op read 'op://<vault>/<item>/openai_key'" }`. `model` is optional
  (`gpt-live-transcribe`). It gives no seconds, so a pause of half a second ends a passage, and sentences spoken without one share its
  seconds by length: their place in the report is less exact than with Doubao. Not tried with a real key yet.
- **Grok**: `"speech": { "vendor": "grok", "key_command": "op read 'op://<vault>/<item>/grok_key'" }`. `model` is optional. It gives the seconds of
  each word and hears by itself which language is spoken, also when it changes; numbers stay as they were spoken, because writing them in figures
  needs one fixed language. $0.20 for an hour of sound, and silence is sent too. Not tried with a real key yet.

`backup.to` names a folder on another disk or machine: each night the database and the files go there. Without it the phone is told once a day.
`keep_sound`, such as `"30d"`, deletes older sound; without it sound stays. What was deleted before it was sent goes in either case.

`vision` in the config is optional. It is called only when a review ends while its agent cannot be reached.

`musagetes read` draws a picture of each passage with the Chrome or Chromium on that computer, if there is one.

On the phone, open the Tailscale address in Safari, add it to the Home Screen, open it there and allow notifications.
