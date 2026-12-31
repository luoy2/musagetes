# The test map

One JSON file maps source paths to the test directories that cover them. `scripts/plan_tests.py` reads it with the list of changed files and prints which tests to run. Keep it in the repository, for example as `.github/ci-test-map.json`.

## Format

```json
{
  "modules": {
    "billing": {
      "paths": ["src/billing/**"],
      "tests": ["tests/unit/billing"]
    },
    "api": {
      "paths": ["src/api/**", "openapi.yaml"],
      "tests": ["tests/unit/api"]
    },
    "shared": {
      "paths": ["src/shared/**"],
      "tests": ["tests/unit/shared", "tests/unit/billing", "tests/unit/api"]
    }
  },
  "full_run": [
    "pyproject.toml",
    "requirements*.txt",
    ".github/workflows/**",
    ".github/scripts/plan_tests.py",
    "tests/conftest.py"
  ],
  "no_tests": [
    "docs/**",
    "*.md",
    "LICENSE"
  ]
}
```

- `modules`: each module lists the paths it owns and the test directories to run when any of them changes. A module that others depend on (`shared` above) lists its consumers' tests too.
- `full_run`: a change to any of these runs every module's tests. Keep it short: lockfiles and dependency manifests, workflow files, the planner itself, fixtures every test uses.
- `no_tests`: changes that need no tests.
- Patterns use Python's `fnmatch`: `*` also matches `/`, so `docs/**` and `docs/*` both cover everything under `docs/`, and `*.md` covers Markdown files in every directory.
- Paths are relative to the repository root.

## Rules the planner applies

1. A changed path matches `full_run`: run everything.
2. A changed path matches `no_tests`: ignore it.
3. A changed path matches one or more modules: run their tests.
4. A changed path matches nothing: the plan fails and names the path. Add it to a module or to `no_tests` in the same pull request.
5. The map file itself changed: compare it with the version at the base commit. Modules whose entry was added, removed or changed run their tests; a change to `full_run` or `no_tests` runs everything, because it changes the rules for every path.
6. No usable base (a new branch, a force push whose previous head is gone, or a base of all zeros): run everything.

`full_run` is checked first, so a path that is in both `full_run` and `no_tests` runs everything.

Put the map file itself in no module and in neither list; rule 5 handles it.

## Output

```
python3 scripts/plan_tests.py --base origin/main --head HEAD
```

prints JSON:

```json
{"full": false, "modules": ["api"], "tests": ["tests/unit/api"], "unmapped": [], "changed": 2}
```

With `--github-output` it also writes `full`, `modules` and `tests` (space-separated directories) to `$GITHUB_OUTPUT` for later jobs. Exit status: 0 for a plan, 2 when paths are unmapped, 1 for a usage error or an unreadable map.

## Keeping it honest

- Map to test directories, not files, so new tests run without a map change.
- When the planner fails on an unmapped path, add the path; do not add a catch-all pattern that maps everything to the full suite.
- Review the map when you split or merge modules, the same way you review the code.
- Run the whole suite on the default branch on a schedule as a backstop, and treat a failure that the pull request plans missed as a missing map line.
