---
name: slim-ci
description: Cut the runner minutes and waiting time a repository spends in GitHub Actions, especially when coding agents open many pull requests. Measure where the minutes go, stop duplicate and superseded runs, choose tests from the diff, split tests into layers, keep one required check, cache safely, and handle flaky tests without reruns. Use when CI is slow or expensive, when asked to audit, speed up or restructure workflows, or before adding more runners.
---

# Slim CI

Coding agents push far more often than people do, and every push can start every workflow. CI then gets slow and expensive in two ways: runs that should not happen at all, and runs that do more work than the change needs. Fix them in this order, measuring between steps:

1. Measure where the minutes go.
2. Stop runs that do nothing useful.
3. Run less in each run: choose tests from the diff, split tests into layers.
4. Run the rest cheaper: caching, job shape, timeouts.
5. Add runner capacity last, and only if jobs wait in the queue.

## Ground rules

- Change CI only when the person asked for it. Propose the change, with the measurement behind it, before you edit workflows.
- One change at a time. Compare comparable runs before and after; do not judge from a single run.
- Never make CI green by adding automatic reruns, raising thresholds, or skipping tests that fail.
- Keep the name of the required check stable. Branch protection refers to it by name.

## 1. Measure first

Run `scripts/ci_minutes.py` (needs `gh`, signed in) on the repository:

```
python3 scripts/ci_minutes.py --repo OWNER/REPO --runs 100
```

It prints, per workflow, event and job: how many runs, total and median run minutes, and median time waiting in the queue. Look for:

- the two or three workflows or jobs that take most of the minutes;
- the same work started by two events (for example `push` and `pull_request` on the same commit);
- many runs per pull request, most of them superseded by a newer push;
- long queue times (a capacity problem, section 7) versus long run times (a work problem, sections 2 to 6);
- short jobs that spend most of their time in the checkout step (section 6, "Download less code"). The script does not show steps: open one run of each frequent job and compare the checkout step with the rest.

## 2. Stop runs that do nothing

- **Cancel superseded pull request runs.** Group runs by workflow and ref; cancel the running one only for pull requests. On the default branch, let a running run finish: GitHub keeps one pending run per group, so a newer push replaces the one still waiting. YAML: `references/workflow-snippets.md`, "Concurrency".
- **One event per change.** Run `push` only on the default branch and use `pull_request` for branches; a workflow on both `push` (all branches) and `pull_request` runs twice for every pull request push. Do not add `edited` or `labeled` to `pull_request` unless a job needs them: a title edit should not start the test suite.
- **Docs-only changes.** On workflows that are not required checks, use `paths` or `paths-ignore`. On the required workflow, do not: a required check whose workflow never starts stays "pending" and blocks the merge. Decide inside the workflow instead (sections 3 and 4).
- **Scheduled workflows.** Keep only what must run on a timer. A nightly job can skip itself when nothing in its paths changed since its last successful run.

## 3. Choose tests from the diff

Keep one map from source paths to test directories, and let a script turn the diff into a list of tests. Format and rules: `references/test-map.md`. Script: `scripts/plan_tests.py`.

- **A path the map does not cover fails the plan.** It does not silently run everything or nothing; the author adds a line to the map. This keeps the map honest as the code grows.
- **A short list of paths forces a full run**: dependency lockfiles, the workflow files, shared test fixtures, the test runner's configuration.
- **A short list needs no tests**: documentation, images.
- **Map to test directories, not files**, so new test files run without editing the map.
- **Editing the map selects only the modules whose entries changed.** Changing the full-run or no-tests lists is a rule change and runs everything.
- **Diff against the right base.** A pull request against its merge base. A push to the default branch against the last commit whose run passed, so a run that was replaced while queued owes nothing.

The map costs maintenance: every new directory needs a line. In a repository with clear module boundaries that cost is small next to running the whole suite on every push. If the code has no boundaries, start with two or three coarse modules.

## 4. Keep one required check

Make a single job the required check: it runs with `if: always()`, needs every other job, and computes pass or fail in a script. Jobs the plan skipped count as passed; a failed or cancelled job, or a failed plan, fails the check. Print the tests that did not run, so a reviewer sees what the green check does not cover. YAML: `references/workflow-snippets.md`, "One required check".

## 5. Split tests into layers

- **Unit layer.** No network, no subprocesses, no database. Enforce it with a fixture or plugin that fails such calls, and report tests that take more than a fraction of a second. Pull request runs run this layer for the selected modules.
- **Integration layer.** Its own directory, so the directory decides the layer. Run it on a schedule or after merge to the default branch, not on every pull request push. A red run alerts the team and names the first bad commit; it does not block merges. If integration is the only real signal (for example, a client library for an external API), keep a small smoke set on pull requests and run the rest on the schedule.
- **Repository-wide checks** that scan the whole tree (lint rules, forbidden imports, generated files that must be up to date) run in a pre-commit hook. Each check declares the globs that wake it and caches its result per file content, so a commit that touches nothing relevant costs nothing. Keep the hooks in the repository and point `core.hooksPath` at them so every agent gets them. Run the full set once on the default branch or nightly as a backstop.

## 6. Run the rest cheaper

- **Download less code.** Every job pays for its own checkout, and in a repository of a few hundred MB that can take longer than the job's work. This needs no cache. YAML: `references/workflow-snippets.md`, "Checkout".
  - A job that only runs a few scripts: check out only the directories it reads (`sparse-checkout`). On kubernetes/kubernetes, one directory instead of the whole tree cut the download from 54 to 7 MB (10.1 to 0.8 seconds in one run).
  - A job that needs the history, such as the one that diffs against the base: fetch all commits but not the old file contents (`fetch-depth: 0` with `filter: blob:none`). On the main branch of django/django this cut the download from 257 to 66 MB (25.7 to 7.3 seconds with the checkout, in one run).
  - Start with the job every other job waits for, then the short jobs that run most often.
  - Before you switch a job, list every path it reads, including local actions (`./.github/actions/...`) and scripts that scan the tree or check that files exist. Those need the whole tree. Run the old and the new checkout on the same commit and compare the job's output. If a full run gives the job more to do than a pull request does, compare on a full run too: a final check that looks up every selected test file can pass on a small plan and fail on the full one.
- **Turn off the audit inside `npm ci`.** Unless told otherwise, `npm ci` also looks up known vulnerabilities. On a runner that starts with an empty npm cache, it downloads the registry data (every published version) of the packages that have an advisory, and that can take longer than the install. Set `npm_config_audit: "false"` in the workflow's top-level `env`.
  - Measured with an empty cache and install scripts off: actions/toolkit went from about 23.6 to 3.5 seconds (4 runs each), docsifyjs/docsify from about 11.8 to 3.4 (2 runs each). webpack/webpack-dev-server gained about a second or less, so compare your own install log first.
  - Vulnerabilities never fail `npm ci`; it only prints a count. If someone uses that count, run `npm audit` in one scheduled job instead of in every job. `npm audit` exits with code 1 when it finds something, so that job turns red; that is expected, and it should not be a required check.
- **Cache dependencies**, keyed by the lockfile hash (the `cache` input of the `setup-*` actions, or `actions/cache`). On self-hosted runners keep the cache on the same disk as the workspace, so package managers can hardlink instead of copy, and keep caches written by pull request runs apart from the default branch's cache, so an untrusted run cannot poison it. `actions/cache` already scopes a pull request's cache to its ref.
- **Skip builds whose inputs did not change**: hash the inputs and compare with the last successful build.
- **One job per group of tests, not one per module.** Every job pays for checkout, setup and dependency install.
- **Serialize jobs that compete** for one database or a small runner pool; running them side by side can make each one slower than running them in turn.
- **Timeouts from measured durations.** Set `timeout-minutes` to about twice the usual duration of the job, to bound a hang rather than the work. Give long steps their own `timeout-minutes`, so a hang shows as a failed step instead of a cancelled job that nobody reads.
- **Lint the workflows** before they run. Checklist: `references/workflow-lint.md`.

## 7. Add capacity last

If section 1 shows jobs waiting in the queue rather than running long, the repository needs more runners at the times it is busy. Options are larger GitHub-hosted runners, autoscaling self-hosted runners (Actions Runner Controller), or a per-minute runner service such as Runner Relay. Whichever you choose:

- try a new runner type on a non-required copy of one job first, and compare duration and failures before switching `runs-on`;
- start each job with a short check that the runner is what the job expects (cores, memory, tools), and fail fast if not.

## Flaky tests

- No automatic reruns of failed tests, and no quarantine list that only grows.
- Read the logs of the failed run first. Do not rerun just to see whether it passes.
- Classify a failure the same day: product bug, test bug, or infrastructure.
- Infrastructure faults (a lost runner, a registry that timed out) may be rerun, and only those.
- A test bug is fixed or the test is deleted, in a pull request that says why. A test that fails without a code change twice in a row and is not catching a real defect goes.

## Rules for agents working in the repository

With the person's agreement, put these in `AGENTS.md` or `CLAUDE.md`:

- Before pushing, run the test plan for your change and run only the selected tests locally. Say in the pull request which tests you did not run.
- When CI fails, read the failed job's log before doing anything else. Do not rerun to confirm.
- Never weaken a test, raise a threshold or add a rerun to get a green check.
- A new source directory needs a line in the test map in the same pull request.

## Report back

After a change, report: minutes per workflow before and after over comparable runs (from `scripts/ci_minutes.py`), what changed, and which tests no longer run on pull requests and where they run instead.
