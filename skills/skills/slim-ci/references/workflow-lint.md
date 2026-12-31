# Workflow lint checklist

Check workflow files before they run, as a pre-commit hook or the first CI job. A broken workflow fails late and wastes a run; most of these checks are a few lines each over the parsed YAML. `actionlint` covers syntax, expressions and shell; the items below are the CI-cost rules it does not know about.

## Every workflow

- The file parses, and has `name`, `on` and `jobs`.
- Every job has `runs-on` or `uses` (a reusable workflow).
- Every job that runs on a runner has `timeout-minutes`.
- Workflows triggered by `pull_request` or `push` have a `concurrency` group; pull request runs cancel in progress.
- `push` is limited to the default branch (or release branches) when the same workflow also runs on `pull_request`.
- `pull_request` does not list `edited`, `labeled` or `assigned` unless a job reads them.
- No fixed paths under `/tmp`; use `${{ runner.temp }}`, so two jobs on one self-hosted machine do not collide.
- No two `env` keys that differ only in case.

## The workflow with the required check

- No `paths` or `paths-ignore` at the workflow level.
- Exactly one aggregate job, with `if: always()` and `needs` listing every other job, and its name matches the required check in branch protection.
- The aggregate fails on any result other than `success` or `skipped`, and on a plan job that did not succeed.

## Scheduled and long jobs

- Each long step has its own `timeout-minutes`, and the steps' limits add up to less than the job's, so a hang fails a step instead of cancelling the job.
- A scheduled job that reports failures (an issue comment, a chat message) does so in a step with `if: failure()`, and that step has its own short timeout.

## Runners

- Every `runs-on` label is one the repository actually has. Keep the list in one file and check against it, including expressions such as `${{ vars.RUNNER || 'ubuntu-latest' }}`.
- Jobs that need a specific machine start with a short check of cores, memory and required tools, and fail fast when the runner does not match.
