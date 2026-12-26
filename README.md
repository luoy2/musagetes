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
| `hear.py`, `hear_openai.py`, `hear_grok.py`, `hear_gemini.py` | speech to text while the person talks, by Doubao, OpenAI, Grok or Gemini; runs where the speech key is |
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

Needs [Homebrew](https://brew.sh), and [Tailscale](https://tailscale.com) signed in on this Mac, with its `tailscale` command, and on the phone.

The service calls `tailscale` too, and an alias of yours does not reach it. See whether it is found:

    env PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin /bin/sh -c 'command -v tailscale'

If that prints nothing and the app is from Tailscale's own site: Settings, CLI integration, Install Now. Only for the app from the App Store, make a launcher
instead. What is there already stays:

    (set -C; f="$(brew --prefix)/bin/tailscale" && [ ! -L "$f" ] && printf '#!/bin/sh\nexec env TAILSCALE_BE_CLI=1 /Applications/Tailscale.app/Contents/MacOS/Tailscale "$@"\n' > "$f" && chmod +x "$f")

Then install:

    brew install uv ffmpeg rsync postgresql@17
    git clone https://github.com/luoy2/musagetes && cd musagetes
    uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.lock
    mkdir -p ~/.local/bin ~/Library/LaunchAgents && ln -s "$PWD/musagetes" ~/.local/bin/musagetes
    echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zprofile && . ~/.zprofile
    musagetes setup

`setup` makes a Postgres of its own, the tables, and `~/.config/musagetes/config.json`. Start the service; it answers `{"ok": true}`:

    cp app.musagetes.plist ~/Library/LaunchAgents/
    launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/app.musagetes.plist
    curl -sS --retry 9 --retry-connrefused http://127.0.0.1:58470/health

Give it an address for the phone. The last line prints it, `https://<this Mac>.<your tailnet>.ts.net:8443`:

    tailscale serve --bg --https=8443 http://127.0.0.1:58470
    tailscale serve status

On the phone, open that address in Safari, add it to the Home Screen, open it there and allow notifications.

Then the plugin, for the agents you use. The folder stays where it is: both read it from there.

    claude plugin marketplace add "$PWD" && claude plugin install musagetes@musagetes
    codex plugin marketplace add "$PWD" && codex plugin add musagetes@musagetes

Start Claude Code with `--dangerously-load-development-channels=plugin:musagetes@musagetes` and answers enter the session by
themselves; the flag can stand next to the same flag for another channel. A session started without it is woken by the
plugin's listener instead. Both repeat a letter until the session has read it.

Agents on another computer need only a link. Add `"address": "https://<this Mac>.<your tailnet>.ts.net:8443"` to the settings below, and [connect them](docs/self-hosting.md#your-agents) with that address and `/mcp`.
That computer has to be signed in to Tailscale as the same user as this Mac, and you agree in a browser on that computer, not on the phone.

### Settings

`musagetes setup` writes `~/.config/musagetes/config.json` with `database` in it, and that is enough to start. Add beside it what you want, in the
shape of `config.example.json`, and leave out what you have not got. It counts at once, without a restart.

- `speech`: without it questions, taps and typed answers work, and talking does not.
- `backup.to`: a folder on another disk or machine, where the database and the files go each night. Without it the phone is told once a day, and `/health` says so after 26 hours.
- `keep_sound`, such as `"30d"`, deletes older sound; without it sound stays. What was deleted before it was sent goes in either case.
- `vision` is called only when a review ends while its agent cannot be reached.

A key is never in the file, only a command that prints it. The examples use 1Password (`op read …`). Without it, a file that only you can read
does. Paste the line, then copy the key, and only then press Enter. A file that is there already stays: delete it first when the key is a new one.

One key, for OpenAI, Grok, Gemini or a Doubao account with one API key, is `"key_command": "cat ~/.config/musagetes/speech.key"` in `speech`. With Doubao take
`app_id_command` and `access_key_command` out then, because those two come first:

    (set -C; umask 077; pbpaste > ~/.config/musagetes/speech.key)

A Doubao account with an app id and an access key has two files. This is for the app id, `"app_id_command": "cat ~/.config/musagetes/speech.app-id"`:

    (set -C; umask 077; pbpaste > ~/.config/musagetes/speech.app-id)

And this for the access key, `"access_key_command": "cat ~/.config/musagetes/speech.access-key"`:

    (set -C; umask 077; pbpaste > ~/.config/musagetes/speech.access-key)

Speech is Doubao, OpenAI, Grok or Gemini, with your own key. The service also reads a whole recording again when the live stream broke.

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
- **Gemini**: `"speech": { "vendor": "gemini", "key_command": "op read 'op://<vault>/<item>/gemini_key'" }`. `model` is optional
  (`gemini-transcribe-live-1`). It hears by itself which language is spoken. It gives no seconds, so half a second of pause ends a passage, as with OpenAI. Tried with
  made-up recordings: words appear half a second after they are spoken and stay as they are .7 s after the end of a sentence. About $0.40 for an hour of speech; long silences are skipped.
  In our test 14 of 158 sentences appeared only after the speaker paused. During continuous speech we showed interim text for up to 21 seconds;
  the sound is split at about 28 seconds even without a pause.
  Without billing Google uses what you send to improve its products, and people may read it: turn billing on for the project before you speak about real work.

`speech.ssh` is optional: it names another computer that holds the speech key and makes that call. That
computer needs `websocket-client` installed for its system `python3`.

`musagetes read` draws a picture of each passage with the Chrome or Chromium on that computer, if there is one.
