# Pages on Vercel, the service on ECS, Postgres at Supabase

The same program as in [self-hosting.md](self-hosting.md); only the settings differ. **Nothing of this has run in the cloud yet.** What was tried stands at the end. The files for it are in `cloud/`.

    app.example.org   Vercel      seven files that never change between two versions
    api.example.org   ECS         one container: API, MCP, reports, sound, sign-in
                      Supabase    everything but the files; also the sound of a recording that is still going on
                      S3          reports, finished sound, the nightly dump

Both names must be under one domain. Reports and sound go straight to `api`, never through Vercel.

## From nothing to a running service

By hand, because it takes an account, money or a consent:

1. AWS: an account, and somebody in it who may make what [`cloud/stack.yaml`](../cloud/stack.yaml) lists. Every role in it is held inside a policy named `musagetes-limit`; that has to exist first and allow at least what the four roles say.
2. Supabase: a project with Postgres 17 in `us-east-1`. Switch its Data API off.
3. A domain whose DNS is at Vercel, and a Vercel project for the pages: `vercel project create NAME`, then `vercel domains add app.example.org NAME`. A second one for the home page, with `example.org`.
4. A key for speech, and at Google a client of the type "Web application" with the redirect address `https://api.example.org/signed-in`.

Then, each once. `AWS_PROFILE` names a profile that takes the role `musagetes-setup` for 5 to 7, and `musagetes-release` for 8 to 10:

    [profile musagetes-release]
    role_arn = arn:aws:iam::<account>:role/musagetes-release
    source_profile = musagetes

5. `cloud/stack.sh example.org musagetes-<files>` makes everything in AWS. After a few minutes it prints the DNS record that proves the domain for the certificate, and waits. Make that record at once: the session lasts an hour. At the end make the CNAME for `api`.
6. `cloud/secrets.sh database <pooler> <project>` takes the administrator's password on stdin and makes all the others.
7. `cloud/secrets.sh speech-key`, `sign-in-secret` and `settings`, each from stdin.
8. `cloud/image.sh <linux>` builds the image on a machine you reach with ssh: ARM with Docker, or one whose Docker can run ARM.
9. `VERCEL_PROJECT=prj_… VERCEL_SCOPE=… cloud/release.sh`, with `VERCEL_TOKEN` in the environment, makes the tables, brings the pages, and starts the service.
10. `cloud/site.sh COMMIT FOLDER` writes the home page with its `/privacy` into a folder, to be read. `VERCEL_SITE=prj_… VERCEL_PROJECT=prj_… VERCEL_SCOPE=… cloud/site.sh COMMIT`, with `VERCEL_SITE_TOKEN`, brings it to where everybody sees it. Each token is made for its one project (`vercel tokens create`); a login of somebody else on that computer is never used. `release.sh` never does.

The stack begins with no container. So image, keys and database may come after it, and one stack is enough: with two, every address and role would have to be handed from one to the other. `release.sh` starts the first container.
`stack.sh` can be run again after every change of `stack.yaml`: it takes the version and the number of containers from the service that runs, so it neither stops it nor brings another version.

## Settings

[`cloud/settings.example.json`](../cloud/settings.example.json) is all of it. The container gets it as `MUSAGETES_SETTINGS`. It holds no key, only the command that prints it. Sound is deleted after 30 days (`keep_sound`). With `"join": "anyone"` the service starts only when all four `limits` are there.
Signing in by invitation (`"with": "code"`) needs `musagetes invite` inside the container. Nothing here opens a way in for that; to let in only certain people, name their addresses in `join`.

The keys lie in SSM under `/musagetes/`. Those of the administrator lie under `/musagetes/setup/`: only the task that makes the tables and the one of a restore can read them. Who may open the bucket is the business of the role the service runs with; no key for it exists.
Keep a copy of `seal-key` and `push-key`: without the first everybody has to sign in again, without the second every phone has to allow notifications again.

`musagetes site out` writes the home page with its `/privacy`. It wants three more settings: `site`, the address where they will lie, and for the privacy page `operator`, the person or company that runs the service, and `contact`, a mail address. Without them nothing is written. The service itself uses two of them: with `site` the page to sign in links to `/privacy`, and `contact` is given to the push services.

## Database

| Who | Login | Where |
|---|---|---|
| the service | `musagetes_app.<project>` | the pooler, port 6543 (one transaction at a time) |
| `setup`, once before each new version | `postgres.<project>` as `MUSAGETES_ADMIN` | the pooler, port 5432 (a whole session) |
| a restore, while the service stands still, and its rehearsal | the same as `setup` | the same |
| the nightly dump | `musagetes_backup.<project>`, may only read | the pooler, port 5432 |

`setup` runs as a task of its own. Only this one and the task of a restore (below) know the administrator; the service never does. The tables lie in the schema `musagetes`, which Supabase's Data API does not show; switch that API off.

## A new version

`cloud/image.sh <linux>`, then `cloud/release.sh`, for a commit. It stops at the first failure:

1. `setup`, as a task with the new image. A step only adds, so the version that still runs goes on.
2. The pages, made from the same commit.
3. The service. ECS starts the new container before it stops the old one. The old one gets SIGTERM, hands its recordings over after the last finished sentence, and ends within three seconds. If the new one does not come up, ECS keeps the old one, and `release.sh` says so.

Pages first, service second: an open page loads itself anew when the service names a newer version.

An image carries the id of its commit and cannot be written over; the last 20 stay. A definition of a task is never changed, only added. New keys and settings count from the next `release.sh` on, also for the same commit.

The load balancer asks `/alive`. `/health` also says that a backup is late, which is for a monitor: a restart would not help. Idle time 120 s (a byte comes every 20 s), and 30 s to let old connections go. The dump is made after four in the morning, UTC.

## When something is wrong

`cloud/watch.sh` once, as the role `musagetes-setup`, after the first release and before that role ends. It makes a stack of its own from [`cloud/watch.yaml`](../cloud/watch.yaml): six alarms, a budget for Amazon alone, a role that only looks, and what a restore needs. It asks for the address that gets the mail of the budget on stdin.
The budget counts what carries the mark `project`. Amazon knows a mark only some hours after something carries it; until then the script ends with 3, and has to run once more.

The alarms send nothing by themselves. The [monitor](../monitor/README.md) on a computer of yours reads them every five minutes, asks `/health`, and tells once a month when all costs together pass $80, and again at $130. It stops nothing. If that computer is off, only the mail of the budget is left.

**A new version is bad.** `cloud/release.sh <the commit before>`. The tables stay as they are: a step only adds, and an older `setup` leaves a newer database alone. The image has to be among the last 20.

**What people wrote is damaged or gone.** As the role `musagetes-restore`:

1. `cloud/restore.sh list`: the nightly dumps, by the time (UTC) they were made. They reach back some twelve days, and what somebody deletes is gone from all of them within fourteen. A file that was deleted can be fetched for seven days only.
2. `cloud/restore.sh try TIME`: that dump is read in, looked at and taken back, all in one transaction that nobody else sees. The service runs on. Do this once a month as well.
3. `cloud/restore.sh now TIME`: the service stops, the dump takes the place of what is in use, files that are gone from the bucket come back from their older version, and the service starts. **What was written after the dump is then only in a dump that it makes of what was in use**, and names at its end. That one lies in `backup/before/` with a copy of every file it uses, some twelve days and never more than fourteen: so nothing that happens to a file later touches the way back, and meanwhile the files take up twice the room.
   What was deleted for good since the dump was made is deleted from it again, in the same transaction: words, recordings, accounts, and the phones and computers that were signed out.
4. The way back is `now` again, with the time it named. `list` marks these with `before`.
5. `cloud/restore.sh start` goes on after a `now` that was cut off, and starts the service. One that runs is stopped first.

There is one database in use at any moment. First the service loses its login, whoever starts it. What is in use goes into the bucket, is fetched again, compared, and read to its end; then its files, and last a mark, without which `list` and `now` do not know it. Taking it away, filling in the dump, the newer steps and the look whether all is there are one transaction: whatever breaks before its end leaves everything as it was. The service gets its login back when one look finds every table, every file in its length and every report with its digest, and that the service can use them, or when it is certain that nothing was changed. Until then `start` is the way on; it can be run as often as needed.

A dump that lacks a table, that the service cannot use, in which there is nobody, or that names files which are lost for good is refused, with the number. `now` also stops when what is in use cannot say any more what was deleted since. `anyway` at the end accepts these last three. A dump of `musagetes` on a computer of one's own is refused as well, and changes nothing: its tables belong to a login that the cloud does not have. One at a time: `now` and `start` refuse while another restore has not ended, also one that is only stopping, and say which. Two things see to that: the lock in the database lets only one write to it, and the look at the tasks keeps out a second one while the first has lost its connection but has not ended yet. A service that stood still before is started by `start` alone.

A rehearsal locks no table in use. Measured on one computer, 25 December 2026, without a network between: with 93 MB of tables `try` took 2 seconds and `now` 5, the program 75 MB of memory. The database grows by the size of the dump meanwhile, and gives nearly all of it back. With a thousand reports, and 50 ms for each answer of the bucket, `try` took 9 seconds and `now` 21.

**After a restore nothing leaves by itself.** An approval, an answer, a remark or a correction that was waiting for its minute when the dump was made is taken back: the person gives it again. A letter that was read, taken back or replaced meanwhile stays where it is and is not told again. What a session was told while somebody talked is gone; the letter counts.

**Known limits.** When what is in use is lost or cannot be read, nobody knows what was deleted after the dump, and it comes back with it; nor which letters were read, and those that were unread in the dump are given once more. An account that was deleted before step 010, and words that somebody wrote in the place of an approval and deleted before it, were written down nowhere: they come back with a dump from before that. What was struck out on the page where a report is looked through, and neither sent nor thrown away, stands there again. Words that somebody had corrected and sent are what they were in the letter before. Something taken back of which the session had not heard yet stands again, as the session believes it does. A letter that was unread, and replaced by another that says something else, is not given any more, and the other one is not in the dump. A recording that nobody had listened to when the dump was made, and of which something was deleted later, is not listened to by itself, whatever the phone still sends: its sound is there, and the person tries it again, and then sees also what they had deleted, or throws it away. What somebody deleted by mistake is deleted once more by the restore, and there is no way around it here: they were promised that it is gone. Only `restore.sh` looks whether another restore runs: whoever starts the task without it has the lock in the database alone. A restore that loses its connection ends within seconds, but a copy that the bucket was already asked for can still arrive a few seconds later. The tables have no digest of a recording: only its length is compared. A file that was lost before the restore is lost after it as well: the number is printed, and going back to that one needs `anyway`. A file that somebody deletes after a restore can lie in what the restore saved until that expires.

It runs inside the cloud, so nothing of anybody comes to your computer, and prints times, numbers and kinds of errors, never the text of one.

**Whoever may take the role `musagetes-release` or `musagetes-restore` can read and change everything of everybody.** Both choose which program runs with the keys. That is anybody, and any agent, on a computer where the user `musagetes` works. The role `musagetes-watch` cannot: it sees alarms, costs and the log.

Our dump cannot be restored by hand with `pg_restore` alone. Supabase's administrator is no superuser, and some functions belong to `musagetes_app`, which may get them only while it may create in the schema; the dump gives rights at its very end. `restore.py` makes the schema first, with that right, and takes the right away again.

## Sign-in and Safari

The cookie belongs to `api` alone and is set on a page of `api`. Safari cuts a cookie to seven days when an answer to a `fetch` sets it from another address than the page's; so no such answer ever sets one.
Only the page at `front` may call with the cookie: another site gets no answer, and what changes something is not even sent.

A report comes from `api`, in a frame without an origin and without a network. It reads neither the cookie nor the page around it.

## What was tried

On 2026-12-25, on a Mac: both addresses as two ports of `localhost`, in Chromium 161 and WebKit 27.2: signing in, answering, recording, checking, sending. `test_hosted.py` holds the rules for who may call.
`test_box.py`: an administrator who is no superuser; two containers one after the other with empty disks and a stand-in for S3. The tests of the main flow and of signing in (89) ran with every trace on the connection thrown away before each transaction, as a pooler does.

The same day `cloud/`: cfn-lint finds nothing in `stack.yaml`; every right that the public schemas of CloudFormation name for it was compared with those we ask for. The scripts ran with the real `aws` command against a stand-in on the same computer.
`setup` and `serve` ran with `settings.example.json` and the environment of `stack.yaml`: sign-in page, dump into a stand-in for S3, end on SIGTERM. Every locked package has a finished wheel for Linux on ARM. `test_cloud.py` holds what this page says about rights, keys and order.

`test_restore.py`: a restore by an administrator who is no superuser, over the network, with a stand-in for a bucket that keeps versions: tables, functions, owners and rights are what they were. Killed, and with its connection cut, at everything that it asks of the bucket; two at once; dumps that are cut off, empty or lack a table; lost files; and back again. `restore.sh` and `watch.sh` ran against a played `aws`.

**Not tried:** making the stacks, and whether the rights are enough; building the image; Supabase, its pooler, and names with a project behind them; S3 itself; ECS, its load balancer and the certificate; Vercel; Google; Safari on an iPhone, above all signing in from the Home Screen.
