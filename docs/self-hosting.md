# Musagetes on your own Linux computer

It runs: tried on 26 December 2026 on ARM, from the first line below to a browser that is signed in, with the backup, the way back and an update. What was not tried stands at the end.

## What you need

- A computer that is always on, with Docker and its Compose plugin.
- An address with HTTPS that your phone reaches. Without HTTPS a phone gives neither microphone nor notifications.
- For speech: your own key, see below. Questions, taps and typed answers work without one.

## Start

    git clone https://github.com/luoy2/musagetes && cd musagetes
    (umask 077; for n in POSTGRES_PASSWORD MUSAGETES_PASSWORD; do echo "$n=$(openssl rand -hex 24)"; done > .env)
    echo "TZ=Europe/Berlin" >> .env                  # yours: the backup is made after four in the morning
    cp config.docker.json config.json                # must be readable for everybody: the container has a user of its own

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
There they can also delete their account: everything of theirs goes, the files within two hours. Backups keep it until they are written over.

With an OpenID provider, such as Google, people need no link:

    "sign_in": { "with": "openid", "name": "Google", "issuer": "https://accounts.google.com", "client_id": "…",
                 "client_secret_command": "printenv SIGN_IN_SECRET", "join": ["anna@example.org", "@example.org"] }

The secret goes into `.env`, as `SIGN_IN_SECRET=…`. Register `https://musagetes.example.org/signed-in` at the provider as the redirect address. `join` says whose mail address may come in; `"anyone"` lets everybody in whose mail address is verified there, five an hour from one place, and
they use your speech key: the service then starts only with all the limits below. Everybody sees only their own things.

Everybody uses the same speech key and the same disk. What one person may use of it, in 30 days and altogether:

    "limits": { "speech_minutes": 900, "reports": 600, "storage_mb": 2000, "speech_minutes_a_day_for_all": 1000 }

Without `limits` there are none. The last is for all of them together, by the day of the database. A recording that has begun is always finished. Minutes are reckoned from the size of the sound as phones record it.

Without `sign_in` the service asks `tailscale` on its computer whose it is, and takes the header `Tailscale-User-Login` as proof. The image has no `tailscale`, so that is only for a service [without containers](../README.md). Whoever reaches the port can write
that header, so then nothing may stand in front of it except `tailscale serve`.

## Speech

Speech recognition is Doubao (Volcengine), OpenAI, Grok or Gemini, with your own key. For Doubao, with its streaming recognition (`volc.seedasr.sauc.duration`), put into `.env`:

    SPEECH_APP_ID=…
    SPEECH_ACCESS_KEY=…

and run `docker compose up -d` again. The sound goes to that service and to no other, and with it a short list of terms from the page that is talked about, so that it recognizes them.

For OpenAI put `SPEECH_KEY=…` there, and into the settings file `"speech": { "vendor": "openai", "key_command": "printenv SPEECH_KEY" }`.

For Grok the same with `"vendor": "grok"`. By its documentation it keeps requests and answers for 30 days, unless the team turns on Zero Data Retention in its console.

For Gemini the same with `"vendor": "gemini"` and a key of the Gemini API. Turn on billing for its project first: without it Google uses what is sent to improve its products, and people may read it. Of the paid service Google says it [does not use prompts or responses to improve its products](https://aistudio.google.com/docs/terms), [keeps text prompts, context and responses for 55 days](https://aistudio.google.com/docs/usage-policies), to check for misuse and to meet legal obligations, and that authorized employees may review what is flagged. It does not say how long it keeps the sound itself.

A key is never in the settings file. It names the command that prints the key: `printenv SPEECH_APP_ID`, or `cat /run/secrets/speech_app_id`.
`config.example.json` shows `vision`, the model that sums up when an agent cannot be reached; the README says what `keep_sound` does.

## Your agents

Any agent that speaks MCP needs one link, `https://musagetes.example.org/mcp`. It opens the browser once, and there you agree:

Look first, then run the one command that fits. A second `codex mcp add` replaces the entry without asking, with all you had set there.

| | Claude Code | Codex |
|---|---|---|
| Look | `claude mcp get musagetes` | `codex mcp get musagetes --json` |
| It says that there is none | `claude mcp add --transport http --scope user musagetes https://musagetes.example.org/mcp`, then `claude mcp login musagetes` | `codex mcp add musagetes --url https://musagetes.example.org/mcp`, which signs in as well |
| It has this address | `claude mcp login musagetes` | `codex mcp login musagetes` |
| It has another address, or fails in another way | Change nothing until you know why | Change nothing until you know why |

`claude mcp login` needs a terminal window: an agent cannot run it for you. A session that was open sees a new server only after a restart. In Claude Code you can then sign in under `/mcp` instead. If you use a `CLAUDE_CONFIG_DIR`, set the same one for all three commands: each folder has a sign-in of its own.

For Claude Code there is also a small plugin, `connect/`: once you have not written in a session for five minutes, a question it would open in the terminal goes to Musagetes instead.
It remembers the time of your last message, on that computer only. When a session begins, it also says once if Musagetes is not connected there, not signed in, or missing in Codex on the same computer. `connect/codex/` does the same for Codex, which asks you to trust it; whether you have signed in, Codex keeps in the keychain, so that one is not said there. A `musagetes-connect` from before version 0.2.0 does not remind: `claude plugin marketplace update musagetes`, then `claude plugin update musagetes-connect@musagetes`.
With `site` in the configuration, `musagetes site` also writes `connect.sh`: it connects every Claude Code and Codex on a computer at once.

Claude Code goes on by itself when an answer comes, also after the session was closed and opened again. Codex does not wake up: it gets the answer while it waits, or when it looks again after you spoke to it.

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

That line does one thing more, and so it is never left out: nothing leaves by itself after a restore. What was waiting to be sent when the dump was made is taken back, and the person gives it again. The other limits stand under "Known limits" in [hosted.md](hosted.md).

On a new computer put `seal.key` and `vapid.pem` back into `/state` first, owned by user 10001.

## Updating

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

The service in one place, its pages in another, and nothing on its disk: [hosted.md](hosted.md).

A Postgres of your own does as well: version 17, and an administrator who may create roles and databases and passes row security.

## What was tried

On 2026-12-26, on Ubuntu 24.04 on ARM with Docker 29 and Compose 5.8, from a fresh clone, as it stands above: the build, the first start, an invitation, signing in through Caddy, a stranger's `Tailscale-User-Login` (refused), the refusal at `/mcp` that sends an agent to sign in, the backup into
the volume and into another folder, the way back, clearing up, the health check that turns red without a backup, the update, and a key out of `.env`. `test_box.py` repeats what needs no Docker.

**Not tried:** x86_64 (every locked package has a finished wheel for it), a certificate from outside (Caddy used one of its own), speech from a container with a real key, an OpenID provider, a phone.
