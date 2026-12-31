# Workflow snippets

Copy and adapt. Action versions are examples; use the versions the repository already pins.

## Concurrency

Cancel a superseded pull request run. On the default branch, let a running run finish; GitHub keeps at most one pending run per group, so a newer push replaces the one still waiting.

```yaml
concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

Give scheduled and manual runs their own group, so they neither cancel nor wait behind pushes:

```yaml
concurrency:
  group: ${{ github.event_name == 'schedule' && format('{0}-nightly', github.workflow) || format('{0}-{1}', github.workflow, github.ref) }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

## Checkout

A job that only runs a few scripts. Files in the repository root are included; `actions/checkout` then skips the contents of everything else:

```yaml
      - uses: actions/checkout@v4
        with:
          sparse-checkout: |
            .github/scripts
```

List every directory the job reads, including local actions such as `.github/actions/setup`.

A job that needs the history, for example to diff against the base. All commits and file names, but file contents only for the commit it checks out:

```yaml
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
          filter: blob:none
```

If a later step reads an old version of a file, git downloads that file then. It needs the credentials the checkout stored, so do not set `persist-credentials: false` on such a job in a private repository.

Keep the plain checkout for jobs that build, run the test suite or scan the whole tree.

## Triggers

One event per change: `push` only on the default branch, `pull_request` for everything else. The default `pull_request` types (`opened`, `synchronize`, `reopened`) are enough for tests.

```yaml
on:
  push:
    branches: [main]
  pull_request:
  workflow_dispatch:
```

On a workflow that is **not** a required check, skip documentation-only changes:

```yaml
on:
  pull_request:
    paths-ignore:
      - "docs/**"
      - "**/*.md"
```

Do not put `paths` or `paths-ignore` on the workflow that holds the required check: when it does not start, the check stays pending and the pull request cannot merge.

## Plan, test, one required check

The `plan` job turns the diff into a list of test directories (`scripts/plan_tests.py`, copied into the repository, for example as `.github/scripts/plan_tests.py`). Test jobs run only what the plan selected. The last job is the only required check.

```yaml
jobs:
  plan:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    outputs:
      full: ${{ steps.plan.outputs.full }}
      tests: ${{ steps.plan.outputs.tests }}
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
          filter: blob:none
      - id: plan
        env:
          # Pull request: diff against the merge base. Push: against the previous head
          # (or the last commit whose run passed, if you record it).
          BASE: ${{ github.event_name == 'pull_request' && github.event.pull_request.base.sha || github.event.before }}
          HEAD_SHA: ${{ github.event_name == 'pull_request' && github.event.pull_request.head.sha || github.sha }}
        run: python3 .github/scripts/plan_tests.py --base "$BASE" --head "$HEAD_SHA" --github-output

  unit:
    needs: plan
    if: needs.plan.outputs.tests != ''
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip
      - run: pip install -r requirements-dev.txt
      - env:
          TESTS: ${{ needs.plan.outputs.tests }}
        # TESTS is a space-separated list of directories from the test map.
        run: python -m pytest $TESTS

  all-tests-passed:
    name: All tests passed
    if: always()
    needs: [plan, unit]
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - env:
          NEEDS: ${{ toJSON(needs) }}
        run: |
          python3 - <<'EOF'
          import json, os, sys
          needs = json.loads(os.environ["NEEDS"])
          bad = {job: n["result"] for job, n in needs.items() if n["result"] not in ("success", "skipped")}
          if needs["plan"]["result"] != "success":
              bad["plan"] = needs["plan"]["result"]
          for job, n in needs.items():
              print(f"{job}: {n['result']}")
          if bad:
              print(f"failed: {bad}")
              sys.exit(1)
          print("tests run:", needs["plan"]["outputs"].get("tests") or "(none)")
          EOF
```

`unit` is skipped when the plan selected nothing, and the aggregate counts a skipped job as passed. A failed or cancelled job, or a plan that did not succeed, fails the check. Make `All tests passed` the only required status check in branch protection.

## Timeouts

Set `timeout-minutes` on every job, about twice its usual duration, to bound a hang rather than the work. Give long steps their own limit, so a hang fails that step instead of the job ending as "cancelled":

```yaml
    steps:
      - name: Integration tests
        timeout-minutes: 15
        run: python -m pytest tests/integration
```

## Caching

Use the `cache` input of the setup action where there is one (`actions/setup-python`, `actions/setup-node`, `actions/setup-go`, `actions/setup-java`); otherwise `actions/cache` keyed by the lockfile:

```yaml
      - uses: actions/cache@v4
        with:
          path: ~/.cache/my-tool
          key: my-tool-${{ runner.os }}-${{ hashFiles('**/my-tool.lock') }}
          restore-keys: my-tool-${{ runner.os }}-
```

`actions/cache` scopes a pull request's cache to its ref; a pull request can restore the default branch's cache but cannot overwrite it. On self-hosted runners with a shared cache directory, keep separate directories for default-branch runs and pull request runs for the same reason.

## Nightly only when something changed

A scheduled job can skip itself when nothing in its paths changed since its last successful run:

```yaml
      - id: changed
        env:
          GH_TOKEN: ${{ github.token }}
        run: |
          last=$(gh run list --workflow "${{ github.workflow }}" --branch main --status success \
                 --limit 1 --json headSha --jq '.[0].headSha // empty')
          # No earlier successful run, or something changed in these paths: run.
          if [ -n "$last" ] && git diff --quiet "$last" HEAD -- src/importer tests/integration/importer; then
            echo "run=false" >> "$GITHUB_OUTPUT"
          else
            echo "run=true" >> "$GITHUB_OUTPUT"
          fi
      - if: steps.changed.outputs.run == 'true'
        run: python -m pytest tests/integration/importer
```

The checkout needs `fetch-depth: 0` so the last successful commit is present, and the job needs `permissions: actions: read` for `gh run list`.
