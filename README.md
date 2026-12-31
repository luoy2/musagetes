# Musagetes

Conduct your AI agents from your phone: answer their questions, and review their work by looking at it and talking.
Answers go back to the Claude Code or Codex session that asked, and wake it.

[PRODUCT.md](docs/PRODUCT.md) says what it is for, [CONTRIBUTING.md](CONTRIBUTING.md) how to work on it, [SECURITY.md](SECURITY.md) how to report a hole. [MIT licence](LICENSE).

## Install on Linux

With Docker and its Compose plugin:

    git clone https://github.com/sino-aesthetics/musagetes && cd musagetes
    ./start

It asks for an address and a speech key, both may be left out, and prints a link to sign in. Run it again and it updates. The rest: [docs/self-hosting.md](docs/self-hosting.md).

## Install on a Mac

Needs [Homebrew](https://brew.sh), and [Tailscale](https://tailscale.com) signed in on this Mac, with its `tailscale` command, and on the phone.

The service calls `tailscale` too, and an alias of yours does not reach it. See whether it is found:

    env PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin /bin/sh -c 'command -v tailscale'

If that prints nothing and the app is from Tailscale's own site: Settings, CLI integration, Install Now. Only for the app from the App Store, make a launcher
instead. What is there already stays:

    (set -C; f="$(brew --prefix)/bin/tailscale" && [ ! -L "$f" ] && printf '#!/bin/sh\nexec env TAILSCALE_BE_CLI=1 /Applications/Tailscale.app/Contents/MacOS/Tailscale "$@"\n' > "$f" && chmod +x "$f")

Then install:

    brew install uv ffmpeg rsync postgresql@17
    git clone https://github.com/sino-aesthetics/musagetes && cd musagetes
    uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r server/requirements.lock
    mkdir -p ~/.local/bin ~/Library/LaunchAgents && ln -s "$PWD/musagetes" ~/.local/bin/musagetes
    echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zprofile && . ~/.zprofile
    musagetes setup

`setup` makes a Postgres of its own, the tables, and `~/.config/musagetes/config.json`. Start the service; it answers `{"ok": true}`:

    cp deploy/app.musagetes.plist ~/Library/LaunchAgents/
    launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/app.musagetes.plist
    curl -sS --retry 9 --retry-connrefused http://127.0.0.1:58470/health

Give it an address for the phone. The last line prints it, `https://<this Mac>.<your tailnet>.ts.net:8443`:

    tailscale serve --bg --https=8443 http://127.0.0.1:58470
    tailscale serve status

On the phone, open that address in Safari. On an iPhone it shows how to put it on the Home Screen, where alone it can send notifications. Open it there and tap the bell.

Then the plugin, for the agents you use. The folder stays where it is: both read it from there.

    claude plugin marketplace add "$PWD" && claude plugin install musagetes@musagetes
    codex plugin marketplace add "$PWD" && codex plugin add musagetes@musagetes

Start Claude Code with `--dangerously-load-development-channels=plugin:musagetes@musagetes` and answers enter the session by
themselves; the flag can stand next to the same flag for another channel. A session started without it is woken by the
plugin's listener instead. Both repeat a letter until the session has read it.

Three skills go well with it: one tries a product as a user would, one lists what a product can do and which tests prove it, one cuts CI minutes. Each shows what it found and changes nothing before you agree. They work without Musagetes too.

    claude plugin marketplace add sino-aesthetics/musagetes && claude plugin install musagetes-skills@musagetes
    codex plugin marketplace add sino-aesthetics/musagetes && codex plugin add musagetes-skills@musagetes

With the plugin from above, or if you added this list some time before, the first half of each line is already done: leave it out, because Claude Code would put this address in place of your folder. Other agents: `npx skills add https://github.com/sino-aesthetics/musagetes/tree/main/skills`.

Agents on another computer need only a link. Add `"address": "https://<this Mac>.<your tailnet>.ts.net:8443"` to the settings below, and [connect them](docs/self-hosting.md#your-agents) with that address and `/mcp`.
That computer has to be signed in to Tailscale as the same user as this Mac, and you agree in a browser on that computer, not on the phone.

### Settings

`musagetes setup` writes `~/.config/musagetes/config.json` with `database` in it, and that is enough to start. Add beside it what you want, in the
shape of `deploy/config.example.json`, and leave out what you have not got. It counts at once, without a restart.

- `speech`: without it questions, taps and typed answers work, and talking does not.
- `backup.to`: a folder on another disk or machine, where the database and the files go each night. Without it the phone is told once a day, and `/health` says so after 26 hours.
- `keep_sound`, such as `"30d"`, deletes older sound; without it sound stays. What was deleted before it was sent goes in either case.
- `vision` is called only when a review ends while its agent cannot be reached.
- `moved`, such as `"https://inbox.example.org"`, when the service of this computer runs elsewhere now: stop it here first. `musagetes ask`, `send`, `read` and the other commands for agents then reach nothing here and name the tools to use there instead.
- `closed`: the folder with the last backups of a service that was stopped on this computer. Only the check before a release reads it, to compare the rules for sentences.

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

- **Doubao** (Volcengine), the default, as in `deploy/config.example.json`. The account needs its streaming recognition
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
  made-up recordings: words appear half a second after they are spoken and are final 0.7 s after the end of a sentence. About $0.40 for an hour of speech; long silences are skipped.
  In our test 14 of 158 sentences appeared only after the speaker paused. During continuous speech we showed interim text for up to 21 seconds;
  the sound is split at about 28 seconds even without a pause.
  Without billing Google uses what you send to improve its products, and people may read it: turn billing on for the project before you speak about real work.

`speech.ssh` is optional: it names another computer that holds the speech key and makes that call. That
computer needs `websocket-client` installed for its system `python3`.

`musagetes read` draws a picture of each passage with the Chrome or Chromium on that computer, if there is one.

## Parts

| Folder | What lies there |
|---|---|
| `server/` | `client.py`: the commands an agent runs; they speak HTTP to the service |
| | `web.py`: the phone's pages and routes, the agents' routes, notices; `serve` starts it with `worker.py`, which hears one recording, and `clock.py`, which does what is due |
| | `store.py`: the only file with SQL. `postgres.py`: `musagetes setup`. `config.py`: the state folder, the port, the configuration |
| | `rules.py`: the words of every row, for the phone and for the agent. `words.py` reads the table of `web/words.js` |
| | `listen.py`: from sound to sentences, with `hear.py`, `hear_openai.py`, `hear_grok.py` or `hear_gemini.py`, which run where the speech key is |
| | `layer.py`: what the program asks whoever hosts it for others; here nobody pays |
| | `accounts.py`, `mcp.py`, `front.py`, `files.py`: for people who sign in and agents that come by a link |
| | `capabilities.toml`: what the product can do |
| `web/` | `app.html`: every screen and its logic. `backend.js`: the one object it talks to |
| | `probe.js`: added to each report; names its blocks, records taps and what is looked at |
| | `words.js`: what we say to a person, in Chinese and English |
| `database/` | the store, in Postgres: design, schema, contract between the parts, proof |
| `plugin/`, `.claude-plugin/` | one plugin for Claude Code and Codex |
| `skills/` | the plugin `musagetes-skills`: three skills, copied from the repositories where they are kept, and the form for a report |
| `connect/`, `site/` | for agents that come by a link: the hooks, the skill, the script that connects every client on a computer, and the page that hands them out |
| `deploy/` | the settings to start from. With containers: `start`, `Dockerfile`, `compose.yaml`, [docs/self-hosting.md](docs/self-hosting.md) |
| `test/`, `tools/` | the tests and a copy to try things out; the checks and the release |

The other folders, and where a new file goes: [AGENTS.md](AGENTS.md#where-things-go).
