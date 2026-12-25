# Pages on Vercel, the service on ECS, Postgres at Supabase

The same program as in [self-hosting.md](self-hosting.md); only the settings differ. **Nothing of this has run in the cloud yet.** What was tried stands at the end.

    app.example.com   Vercel      seven files that never change between two versions
    api.example.com   ECS         one container: API, MCP, reports, sound, sign-in
                      Supabase    everything but the files; also the sound of a recording that is still going on
                      S3          reports, finished sound, the nightly dump

Both names must be under one domain. Reports and sound go straight to `api`, never through Vercel.

## Settings

The container gets them as `MUSAGETES_SETTINGS`. They hold no key, only the command that prints it.

    { "address": "https://api.example.com", "front": "https://app.example.com",
      "sign_in": { "with": "code" },
      "limits":  { "speech_minutes": 900, "reports": 600, "storage_mb": 2000 },
      "keys":    { "seal_command": "printenv SEAL_KEY", "push_command": "printenv PUSH_KEY" },
      "files":   { "bucket": "…", "region": "us-east-1" },
      "backup":  { "to": "bucket", "database": "host=… port=5432 dbname=postgres user=musagetes_backup.<project> sslmode=require",
                   "password_command": "printenv BACKUP_PASSWORD" },
      "speech":  { … } }

`SEAL_KEY` and `PUSH_KEY` are 32 random bytes each: `openssl rand -base64 32`. Keep a copy: without the first everybody has to sign in again, without the second every phone has to allow
notifications again. Who may open the bucket is the task role's business; no key for it exists.

## Database

| Who | Login | Where |
|---|---|---|
| the service | `musagetes_app.<project>` | the pooler, port 6543 (one transaction at a time) |
| `setup`, once before each new version | `postgres.<project>` as `MUSAGETES_ADMIN` | the pooler, port 5432 (a whole session) |
| the nightly dump | `musagetes_backup.<project>`, may only read | the pooler, port 5432 |

`setup` runs as a task of its own and is the only one that knows the administrator. The tables lie in the schema `musagetes`, which Supabase's Data API does not show; switch that API off.

## A new version

1. `setup`, as a task with the new image. A step only adds, so the version that still runs goes on.
2. The pages: `musagetes front out && vercel deploy out --prod`.
3. The service. ECS starts the new container before it stops the old one. The old one gets SIGTERM, hands its recordings over after the last finished sentence, and ends within three seconds.

Pages first, service second: an open page loads itself anew when the service names a newer version.

The load balancer asks `/alive`. `/health` also says that a backup is late, which is for a monitor: a restart would not help. Idle time 120 s (a byte comes every 20 s), and 30 s to let old connections go.

## Sign-in and Safari

The cookie belongs to `api` alone and is set on a page of `api`. Safari cuts a cookie to seven days when an answer to a `fetch` sets it from another address than the page's; so no such answer ever sets one.
Only the page at `front` may call with the cookie: another site gets no answer, and what changes something is not even sent.

A report comes from `api`, in a frame without an origin and without a network. It reads neither the cookie nor the page around it.

## What was tried

On 2026-12-25, on a Mac: both addresses as two ports of `localhost`, in Chromium 161 and WebKit 27.2: signing in, answering, recording, checking, sending. `test_hosted.py` holds the rules for who may call.
`test_box.py`: an administrator who is no superuser; two containers one after the other with empty disks and a stand-in for S3. The tests of the main flow and of signing in (89) ran with every trace on the connection thrown away before each transaction, as a pooler does.

**Not tried:** Supabase, its pooler and names with a project behind them; S3 itself; ECS and its load balancer; Vercel; Safari on an iPhone, above all signing in from the Home Screen.
