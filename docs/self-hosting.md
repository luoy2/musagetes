# Musagetes on your own Linux computer

It runs: tried on 26 December 2026 on ARM, from the first line below to a browser that is signed in, with the backup, the way back and an update. What was not tried stands at the end.

## What you need

- A computer that is always on, with Docker and its Compose plugin.
- An address with HTTPS that your phone reaches. Without HTTPS a phone gives neither microphone nor notifications.
- For speech: your own key, see below. Questions, taps and typed answers work without one.

## Start

    git clone https://github.com/sino-aesthetics/musagetes && cd musagetes
    ./start

It asks for your address and for a speech key; Enter leaves either out. Then it makes two passwords, writes the settings, builds and starts everything and prints a link to sign in.

| Address | What it is for |
|---|---|
| none | the browser on that computer |
| `musagetes.example.org`, a name that leads to that computer, with ports 80 and 443 open | phones too: Caddy starts beside it and gets the certificate by itself |
| one with a port, or one that ends in `.ts.net`, or when another server has port 80 or 443 there already | phones too, once [HTTPS](#https-in-front) leads to it |

The passwords and the key stand in `.env`, which only you can read. They are printed nowhere, and they are in no backup: keep that file. If a database is there and `.env` is not, it stops and changes nothing. It knows the database by the name of the folder: if you had set `COMPOSE_PROJECT_NAME` in the lost `.env`, set it in the shell first.

It asks one line at a time: paste the address, press Enter, then the key.

Broken off, it goes on from there when you run it again. A password or key that is set in your shell and differs from `.env` stops it, since Docker would take the one of the shell. Until somebody has signed in, it prints a new link each time.

A line that you write into `.env` yourself is `NAME=value`, without quotes, spaces or a note behind it; Docker and `./start` could read anything else in two ways, so it stops at one. With a speech key goes `SPEECH_VENDOR=openai`, `grok`, `gemini` or `doubao`.

Run it again and it updates: `git pull`, a new image, a start. A copy from before 31 December 2026 cannot pull, because the repository began anew, and goes on with the old version. Run `git fetch && git reset --hard origin/main` in it once, which also undoes what you changed in our files, and then `./start`. No password changes and nothing is deleted. `./start https://…` changes the address.

### The same by hand

    (umask 077; for n in POSTGRES_PASSWORD MUSAGETES_PASSWORD; do echo "$n=$(openssl rand -hex 24)"; done > .env)
    echo "TZ=Europe/Berlin" >> .env                  # yours: the backup is made after four in the morning
    cp deploy/config.docker.json config.json                # must be readable for everybody: the container has a user of its own

`config.json` is your settings file. Write into it, right after the first `{` and before the first start, the address people use and who vouches for them; without these two the service does not start:

    "address": "https://musagetes.example.org",
    "sign_in": { "with": "code" },

Put it in the place of the one in the image, with a file `compose.override.yaml`:

    services:
      musagetes:
        volumes: ["./config.json:/app/config.docker.json:ro"]

Then start it, and make a link for yourself:

    docker compose up -d
    curl -sS --retry 9 --retry-all-errors http://127.0.0.1:58470/health      # {"ok": true}
    docker compose exec musagetes musagetes invite Anna

The link opens once [HTTPS](#https-in-front) stands in front. After a later change to `config.json`: `docker compose restart musagetes`. After one to `.env`: `docker compose up -d`.

`setup` makes the tables and ends; then the service starts. The first password is the administrator's, for the tables and the
backup. With the second the program does everything else, as `musagetes_app`, which sees one person's rows at a time.
Both take effect when the database is made: to change one later, change it in Postgres (`\password`) and in `.env`. Keep `.env`: it is in no backup.

Postgres is on no network but that of the two containers. The service is on `127.0.0.1` of the computer; leave it there, since a port that
Docker publishes goes past `ufw`.

## Sign-in

With `"with": "code"`, `docker compose exec musagetes musagetes invite Anna` prints a link for Anna. It is good once, for a day. The same name is the same person.
Somebody who is signed in adds their other phone or browser themselves, at `/connections`, behind the small figure at the top of the app: it shows a code that is good for ten minutes.
There they can download everything of theirs as one zip: the reports to look at, without scripts or network, and as they were sent, the sound, all answers and a page that lists them. What they deleted is not in it. A recording from which something deleted could not be cut out for certain is left out as a whole, and the page says so.
There they can also delete their account: everything of theirs goes, the files within two hours. Backups keep it until they are written over.

With an OpenID provider, such as Google, people need no link:

    "sign_in": { "with": "openid", "name": "Google", "issuer": "https://accounts.google.com", "client_id": "…",
                 "client_secret_command": "printenv SIGN_IN_SECRET", "join": ["anna@example.org", "@example.org"] }

The secret goes into `.env`, as `SIGN_IN_SECRET=…`. Register `https://musagetes.example.org/signed-in` at the provider as the redirect address. `join` says whose mail address may come in; `"anyone"` lets everybody in whose mail address is verified there, five an hour from one place, and
they use your speech key: the service then starts only with all the limits below. Everybody sees only their own things.

If your database is that of a Supabase project, people can have the number of its Auth as well, for tables of yours that know them by it. With `"auth": { "url": "https://….supabase.co", "key": "…" }` in `sign_in`, the key being the publishable one, the service shows Supabase Auth what Google said and keeps the number
that comes back. It only works with Google, needs the database of that same project, and Google switched on there with the same `client_id`. Supabase then has the mail address, the name and the picture address, so your privacy page has to say so; whoever deletes their account is deleted there too, within a minute or two, so do not share that project with another product.
Nobody is let in or kept out by it, and nobody waits for it: when it does not answer, people come in as before. Leave it out and nothing is asked, and nothing of what else lies in that Auth is touched.

Everybody uses the same speech key and the same disk. What one person may use of it, in 30 days and altogether:

    "limits": { "speech_minutes": 900, "reports": 600, "storage_mb": 2000, "speech_minutes_a_day_for_all": 1000 }

Without `limits` there are none, and `reports` may be left out. The last is for all of them together, by the day of the database. A recording that has begun is always finished. Minutes are reckoned from the size of the sound as phones record it.

Without `sign_in` the service asks `tailscale` on its computer whose it is, and takes the header `Tailscale-User-Login` as proof. The image has no `tailscale`, so that is only for a service [without containers](../README.md). Whoever reaches the port can write
that header, so then nothing may stand in front of it except `tailscale serve`.

### Without a way out

An agent may name itself by a page on its own site, which the service then fetches. In a network that lets nothing out, switch that off at the top level of the settings file:

    "client_documents": false

Then no such page is fetched, and an agent registers here itself, as Claude Code and Codex can. Agents that are already connected stay so. Without the line it is on. Where a page cannot be fetched, the log names the site and the kind of fault, and the person is told so.

## Telling everybody something

    docker compose exec -T musagetes musagetes announce /dev/stdin --title 中文标题 --title-en "English title" < page.html

says how many people will see it. With `--send` behind it, it is sent: everybody who has an account finds it in the app once, and phones with notifications are told, twenty people at a time and a minute between. That is tried once for each person: whoever did not get it finds it in the app. The page holds both languages, each in an element with
`lang="zh"` or `lang="en"`; everybody sees their own. Once sent it stands, and the same call again sends nothing. `--instead ID` puts another in its place. Who registers later sees it too, with `--until 2027-01-30` only before that day.

## Speech

Speech recognition is Doubao (Volcengine), OpenAI, Grok or Gemini, with your own key. For Doubao, with its streaming recognition (`volc.seedasr.sauc.duration`), put into `.env`:

    SPEECH_APP_ID=…
    SPEECH_ACCESS_KEY=…

and run `docker compose up -d` again. The sound goes to that service and to no other, and with it a short list of terms from the page that is talked about, so that it recognizes them.

For OpenAI put `SPEECH_KEY=…` there. In the settings file, `"speech": { "vendor": "openai", "key_command": "printenv SPEECH_KEY" }` takes the place of the whole `"speech": { … }` that is there: with two of them the last one counts.

For Grok the same with `"vendor": "grok"`. By its documentation it keeps requests and answers for 30 days, unless the team turns on Zero Data Retention in its console.

For Gemini the same with `"vendor": "gemini"` and a key of the Gemini API. Turn on billing for its project first: without it Google uses what is sent to improve its products, and people may read it. Of the paid service Google says it [does not use prompts or responses to improve its products](https://aistudio.google.com/docs/terms), [keeps text prompts, context and responses for 55 days](https://aistudio.google.com/docs/usage-policies), to check for misuse and to meet legal obligations, and that authorized employees may review what is flagged. It does not say how long it keeps the sound itself.

Instead of a service it can be your own speech program, on this computer or in your network: `"speech": { "vendor": "command", "command": ["/opt/speech/filter"] }`. It reads the sound and writes sentences, and the sound goes nowhere else unless the program sends it there. [speech-command.md](speech-command.md) describes the protocol, with a small program to begin from; `musagetes speech-check` says whether yours keeps to it.

A key is never in the settings file. It names the command that prints the key: `printenv SPEECH_APP_ID`, or `cat /run/secrets/speech_app_id`.
`deploy/config.example.json` shows `vision`, the model that sums up when an agent cannot be reached; the README says what `keep_sound` does.

## Your agents

Any agent that speaks MCP needs one link, `https://musagetes.example.org/mcp`. It opens the browser once, and there you agree:

Look first, then run the one command that fits. A second `codex mcp add` replaces the entry without asking, with all you had set there.

| | Claude Code | Codex |
|---|---|---|
| Look | `claude mcp get musagetes` | `codex mcp get musagetes --json` |
| It says that there is none | `claude mcp add --transport http --scope user musagetes https://musagetes.example.org/mcp`, then `claude mcp login musagetes` | `codex mcp add musagetes --url https://musagetes.example.org/mcp`, which signs in as well |
| It has this address | `claude mcp login musagetes` | `codex mcp login musagetes` |
| It has another address, or fails in another way | Change nothing until you know why | Change nothing until you know why |

`claude mcp login` needs a terminal window: an agent cannot run it for you. A session that was open sees a new server only after a restart. A desktop app has to be quit as a whole for that; a closed window is not enough. In Claude Code you can then sign in under `/mcp` instead. If you use a `CLAUDE_CONFIG_DIR`, set the same one for all three commands: each folder has a sign-in of its own.

### With a key instead of the browser

Where the browser cannot come back to the agent, or a client cannot sign in, give the agent a key. This is for people who came by `musagetes invite`; Anna stands for the name that was used there. On the computer of the agent, as the user it runs as, and in the folder of Musagetes:

    key() { ( set +x; umask 077; d=~/.config/musagetes; mkdir -p "$d" && f=$(mktemp "$d/new.XXXXXX") || exit
    docker compose exec -T musagetes musagetes key Anna --name "$1" --days 90 --to - > "$f" && [ -s "$f" ] && mv "$f" "$d/$2" || { rm -f "$f"; echo "no key for $1"; exit 1; } ); }
    key Claude claude.key
    key Codex codex.key

The key stands in that file, which only you can read, and not on the screen. If the service runs on another computer, begin the second line with `ssh SERVER cd FOLDER '&&'`; a name with a space in it does not come through there. Without containers `musagetes key Anna --name Claude --days 90 --to ~/.config/musagetes/claude.key` does all of it. Without `--days` the key has no last day.
Each agent gets a key of its own. The same name again makes a new key: the old one ends, and questions and letters stay. When something breaks off in between, do the same once more. A name that Anna has signed in with a browser is refused: take another. `musagetes key Anna --name Claude --end` ends a key, and so does Anna at `/connections`.

Whoever has the key can ask Anna questions and read her answers. Every program that runs as the same user of the computer can read the file. Never put the key itself into a command, a settings file of a project or a chat.

For Claude Code, which then fetches the key from the file each time it connects:

    claude mcp add-json --scope user musagetes - <<'END'
    {"type": "http", "url": "https://musagetes.example.org/mcp",
     "headersHelper": "printf '{\"Authorization\": \"Bearer %s\"}' \"$(cat ~/.config/musagetes/claude.key)\""}
    END

For Codex, which takes it from the environment it is started in:

    codex mcp add musagetes --url https://musagetes.example.org/mcp --bearer-token-env-var MUSAGETES_KEY
    ( set +x; MUSAGETES_KEY=$(cat ~/.config/musagetes/codex.key) && export MUSAGETES_KEY && exec codex )

Another client needs a place for a header of its own, `Authorization: Bearer` and the key.

What an agent has to know the service gives it itself, in the tool `guide`. Until somebody has sent you something, it begins with your first questions and a first page, and the agent puts both into your inbox. After an update of the service it is the new one, and nothing is done on the other computers. Only when the guide says that the card there is old, connect that computer once more.
For Claude Code there is also a small plugin, `connect/`: once you have not written in a session for five minutes, a question it would open in the terminal goes to Musagetes instead.
It remembers the time of your last message, on that computer only. When a session begins, it also says once if Musagetes is not connected there, not signed in, or missing in Codex on the same computer. `connect/codex/` reminds in the same way in Codex, which asks you to trust it; whether you have signed in, Codex keeps in the keychain, so that one is not said there. A `musagetes-connect` from before version 0.2.0 does not remind: `claude plugin marketplace update musagetes`, then `claude plugin update musagetes-connect@musagetes`.
With `site` in the configuration, `musagetes site` also writes `connect.sh`: it connects every Claude Code, Codex and GitHub Copilot on a computer at once. With `--skills` it also installs the plugin `musagetes-skills` in Claude Code and Codex: three skills, which work without Musagetes as well. With `--only` it does not, and does not ask again.

Claude Code goes on by itself when an answer comes, also after the session was closed and opened again. Codex does so with the plugin in `connect/codex/`, from version 0.2.0 and Codex 0.149, once you have trusted its hooks: after a question a small program waits on that computer, asks the service every few seconds only whether an answer is there, and then queues one line in the session with `codex queue`. It asks nobody but the service that this Codex is connected with. At most 20 wait at once, and none longer than 30 days.
You can go on typing meanwhile. A session that you closed takes the line when you open it again; with the background server of Codex it goes on without a window. After a restart of Codex or of the computer nothing waits any more: write anything in that session, and it fetches the answer, or waits again (from version 0.3.0; after the update Codex asks once more whether you trust the hooks). An older plugin: `codex plugin marketplace upgrade musagetes`, then `codex plugin add musagetes-connect-codex@musagetes`.

GitHub Copilot goes on when a command in the background ends. So `connect.sh` puts a small program on that computer, `~/.local/share/musagetes/wait.sh`; the agent begins it after a question, and it asks this service only whether an answer is there. Copilot asks you once in each repository whether it may run. It ends with the session: after you opened that again, the agent begins it anew when it looks for the answer.

This holds for every computer where agents run, also the one with the containers. Nothing else of this repository has to be there.

## Backup

Each night the database and the files go to the volume `backup`: seven dumps, one for each day of the week. After 26 hours without one `/health` answers with an
error, and Docker calls the container unhealthy. That volume is on the same disk. Put a folder of another disk or machine in its place,
in `compose.override.yaml`; it has to belong to user 10001:

    volumes:
      backup: { driver_opts: { type: none, o: bind, device: /mnt/other/musagetes } }

Do this before the first start, or remove the old volume (`docker volume rm musagetes_backup`). Two keys are not in the backup. Without them the phones have to be allowed notifications again, so copy them once, and not into this folder:

    mkdir -p -m 700 ~/musagetes-keys
    docker compose cp musagetes:/state/seal.key ~/musagetes-keys/ && docker compose cp musagetes:/state/vapid.pem ~/musagetes-keys/

What was deleted goes from the backup too, thirteen days later. When that would be more than fifty files and more than half of them, nothing is deleted, and the file `backup.stopped` in the state folder says how many of how many. Once you know why:

    docker compose exec -w /app musagetes .venv/bin/python -c "import clock; clock.forget(True)"

One of the two at a time, by night or by hand. That holds for what runs on this computer: when `backup.to` is another machine and the connection breaks in the middle of a deletion, what already runs there may still finish.

## Back from a backup

The number is the day of the week, 0 is Monday. What was in use stays as database `before`.

    ( set -e
    docker compose stop musagetes
    docker compose run --rm setup                    # on a new computer: the logins, which are in no dump
    docker compose run --rm --entrypoint sh setup -ec '
      export PGHOST=postgres PGUSER=$MUSAGETES_ADMIN PGPASSWORD=$MUSAGETES_ADMIN_PASSWORD; cd /app; f=$(mktemp)
      createdb restored
      pg_restore --exit-on-error -d restored /backup/musagetes-3.dump
      .venv/bin/python -c "import os, postgres, psycopg; postgres.load(postgres.owner(psycopg.conninfo.make_conninfo(os.environ[\"MUSAGETES_DATABASE\"], dbname=\"restored\")))"
      psql -v ON_ERROR_STOP=1 -1 -d musagetes -c "copy (select musagetes.erased_here()) to stdout" >$f
      { echo "create temp table was (j jsonb); copy was from stdin;"; cat $f; echo "\\."; echo "select musagetes.erase_again(j) from was;"; } | psql -v ON_ERROR_STOP=1 -1 -d restored
      psql -v ON_ERROR_STOP=1 -1 -d postgres -c "alter database musagetes rename to before" -c "alter database restored rename to musagetes"
      rsync -a /backup/files /state/'
    docker compose up -d )

Paste all of it at once: the first command that fails ends it, and the service stays stopped. Until the two databases change their names, what was in use is as it was: `docker compose up -d` goes on with it, and `dropdb restored` clears up. After that only the last line but one is
left to do again, before the service starts.

Before the names change, what was deleted for good since the dump was made is deleted again: words, recordings, accounts, and the phones and computers that were signed out. The database in use says what that is. When it cannot say it any more, this ends there. To go on all the same, put
`psql -v ON_ERROR_STOP=1 -1 -d restored -c "select musagetes.erase_again()"` in the place of the two lines with `erased_here` and `erase_again`: then all of that comes back with the dump. Look through what is there, and sign out again what should not come in.

That line does one thing more, and so it is never left out: nothing leaves by itself after a restore. What was waiting to be sent when the dump was made is taken back, and the person gives it again.

It also closes the account for reviewers, if there is one: `musagetes review on` opens it again.

On a new computer put `seal.key` and `vapid.pem` back into `/state` first, owned by user 10001.

## Updating

`./start` does it, or by hand (a copy from before 31 December 2026 needs the one step from the start of this page first):

    git pull && docker compose build --pull && docker compose pull postgres && docker compose up -d

`setup` runs first and only adds to the tables. Postgres stays at 17: another major version cannot read its folder, it needs a dump and the way back above.

## HTTPS in front

With [Caddy](https://caddyserver.com) on the same computer, which gets its certificate by itself:

    musagetes.example.org {
        reverse_proxy 127.0.0.1:58470 {
            header_up -Tailscale-User-Login
        }
    }

Keep the `header_up` line: it takes away the header that only `tailscale serve` may write. Caddy itself sets `X-Forwarded-Proto`, by which the cookie becomes `Secure`.

With Tailscale instead, only for your own devices: `tailscale serve --bg --https=8443 http://127.0.0.1:58470`. What `tailscale serve status` then prints is the `address`; people sign in all the same.

## Settings from the environment

| Name | Without it | |
|---|---|---|
| `MUSAGETES_ADDRESS` | `127.0.0.1` | where it listens; `0.0.0.0` in the image |
| `MUSAGETES_PORT` | `58470` | |
| `MUSAGETES_STATE` | `~/.local/state/musagetes` | files and keys; `/state` in the image |
| `MUSAGETES_CONFIG` | `~/.config/musagetes/config.json` | `/app/config.docker.json` in the image |
| `MUSAGETES_SETTINGS` | that file | all of its JSON at once, for a container without a file of its own |
| `MUSAGETES_DATABASE` | `database` in that file | as libpq writes it: `host=… dbname=… user=musagetes_app password=…` |
| `MUSAGETES_ADMIN`, `MUSAGETES_ADMIN_PASSWORD` | the system user, on a socket | who makes the tables and the backup, in the same database. `serve` runs without them, but then makes no backup |
| `MUSAGETES_BACKUP_PASSWORD` | no such login | for `setup`: makes `musagetes_backup`, a login that only reads, for the nightly dump |

A Postgres of your own does as well: version 17, and an administrator who may create roles and databases and passes row security.

## What was tried

On 2026-12-26, on Ubuntu 24.04 on ARM with Docker 29 and Compose 5.8, from a fresh clone, as it stands above: the build, the first start, an invitation, signing in through Caddy, a stranger's `Tailscale-User-Login` (refused), the refusal at `/mcp` that sends an agent to sign in, the backup into
the volume and into another folder, the way back, clearing up, the health check that turns red without a backup, the update, and a key out of `.env`. `test_box.py` repeats what needs no Docker.

Later that day, there as well, `./start`: from nothing with both questions left out, with an address and a key typed in, run again with a newer version, taken down and started again, without its `.env`, with the port taken, broken off in the middle, and with HTTPS of its own, whose certificate Caddy made itself because the name was a made-up one. Passwords, settings and data stayed as they were each time. `test_start.py` repeats it with a played Docker. Not tried: a certificate for a name on the internet, and x86.

**Not tried:** x86_64 (every locked package has a finished wheel for it), a certificate from outside (Caddy used one of its own), speech from a container with a real key, an OpenID provider, a phone.
