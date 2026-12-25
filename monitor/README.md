# Watching the running service

`monitor.py` looks at the service every five minutes. It only reads. It says nothing while all is well, tells the
operators after two bad rounds in a row, and tells them again when it is over.

| Looks at | Wrong when |
|---|---|
| the service on its own port | it does not answer |
| the address the phone uses | the first screen (`/api/home`) does not come through it |
| letters | unread for 30 minutes |
| taps | not sent 3 minutes after they were due |
| recordings | 5 minutes without sound and not closed, 10 minutes in transcription, or failed and left for 10 minutes |
| the token of this computer (new program) | the service refuses it: no session gets an answer. Told in the first round, not the second |
| the disk | less than 10 GiB free |
| the hourly copy | the newest one is older than 130 minutes, or there is none |

An outage is repeated every 6 hours. One letter, tap or recording is named once. Messages carry ids and times, never what was said.

With `weekly` in the host file it also sends one reminder in the first round after 9 on Monday, to those named there. It goes out
once, later under the same id if it could not be sent. A Mac that is off all Monday leaves that week out.

It knows both programs. Where `/health` answers with `ok` or `overdue`, the data is in the database: `/health` reports the
minute job and the backup, and the old folder is no longer read. Letters and recordings are then not watched
here: the new service itself tells the phone about a letter that stays unread; a recording that is stuck is not covered yet.

Limits are in `config.json`. What belongs to one computer (addresses, folders, the command that sends a message) is in
`~/.config/musagetes/monitor.json`; `host.example.json` shows it.

    python3 -m unittest discover -s monitor -p 'test_*.py'
    monitor/monitor.py --dry-run          # one look, sends and keeps nothing
    monitor/install.sh                    # after a commit; --uninstall takes it away
    launchctl kickstart gui/$(id -u)/app.musagetes-monitor          # or -backup

They keep `state.json`, `runs-YYYYMM.jsonl`, `backup.json`, `backups-YYYYMM.jsonl` and `launchd-*.log` in the state folder of the host file.
`backup.py` looks at the monitor every hour and says when it has not run for 20 minutes; the monitor looks at the copies.
Nothing says so when both have stopped.

## The hourly copy

`backup.py` copies the whole folder of the service, without its log, to the `backup` folder of the host file and keeps the
last 48. Each copy is the folder as it stood at one moment: when anything changed meanwhile, it is made again. Its name is the
time in UTC. It is on the same disk, so it helps against a mistake and not against a broken disk.

Once the data is in the database, a copy is a dump, the stored files and the keys (`seal.key`: without it no phone can be told
anything). They go to `hourly` inside that folder, again the last 48; the copies of the old folder stay. The new program's own
nightly backup, `backup.to`, is another one and belongs somewhere else than `hourly`.

To go back to a copy of the old folder: stop the service, move the folder aside, `cp -Rcp` a copy into its place, start the service.

### Back to a copy of the database

    monitor/restore.sh ~/.local/state/musagetes-backup/hourly/<time>Z
    monitor/restore.sh --back <time>

The second line goes away from it again, to the time that the restore named at its end; without a time it lists them. The first
reads the copy into a database beside the one in use, checks that every stored file is there, and only then stops the service,
changes the two, runs `musagetes setup` and starts the service again: a few seconds. It ends other connections itself and finds
Postgres without a `PATH`. It stops at the first failure and says what state that leaves; run it again after the repair.

On a computer that has nothing yet, install the program with its LaunchAgent and run `musagetes setup` first: a dump holds no
logins, and a Postgres without them refuses it.

Nothing is written over, in either direction: what was in use stays as database `musagetes_before_<time>` and as folder
`before-<time>` of the state folder, with the files and keys. What the owner did after the copy was made is only in there. After
`--back` it is the other way round: what they did since the restore is in the new `musagetes_before_<time>`. The two are never
put together by themselves. Remove both parts by hand once somebody has looked.

A trial needs a `HOME`, a `MUSAGETES_LABEL` and a `MUSAGETES_PORT` of its own: launchd knows only the label, not the `HOME`.

## Before Postgres is started again

macOS has 32 pieces of shared memory for the whole Mac (`sysctl kern.sysv.shmmni`) and every Postgres takes one, also each
temporary one of a test. When none is left, a Postgres that starts anew fails; one that runs is not touched. So first:

    ipcs -m | grep -c '^m'                # above 25: wait until the tests have ended
    ipcs -mop                             # NATTCH 0 and a CPID that has ended: left behind by a Postgres that was killed

Remove a piece that was left behind (`ipcrm -m ID`) only when it is known whose it was. Stop a temporary Postgres with
`pg_ctl stop -m immediate`, never with `kill -9`. Starting the service (`app.musagetes`, or what `service` in the configuration names) again does not touch Postgres.
