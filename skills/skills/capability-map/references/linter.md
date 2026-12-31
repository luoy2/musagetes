# Table and checker

`capabilities.toml`:

```toml
[project]
scan    = "node scripts/entries.mjs"                 # prints every entry found in the code, one per line
product = ["app/**", "lib/**", "worker/**"]          # changes here need a Capability line
except  = ["**/*.test.ts", "scripts/**"]

[chains]
"From signing up to the first payment" = ["signup", "pay"]

[signup]
name    = "Sign up"
state   = "live"
entries = ["page /signup", "POST /api/signup"]

[pay]
name    = "Pay"
state   = "live"                                     # or "planned"
entries = ["POST /api/checkout", "button pay"]
planned = ["button gift"]                            # decided, not built. Move it to entries when it is
by_hand = ["button pay"]                             # no chain can go through it, a person tries it

[engineering.cleanup]
name    = "Nightly cleanup"
entries = ["cron cleanup"]
```

`project`, `chains` and `engineering` cannot be ids of abilities. With Python 3.9 and 3.10 the checker reads only the TOML shown here: strings, true and false, lists of strings.

## The scanner

It belongs to the project, because only the project knows how its entries are written. It reads files below the current directory, needs no installed packages, and
prints sorted lines. Derive entries from structure: route files, the handler table, `data-act` attributes, the cron configuration. If buttons are plain `onClick`
handlers in many places, give each an attribute such as `data-act` first, or the scanner will miss new ones without a word.
A scanner that overlooks a whole new kind is not noticed: try it with one deliberate addition of every kind.

## The commands

| Command | When | Refuses |
|---|---|---|
| `capabilities.py` | always | an entry in the code and not in the table, or the reverse; a live ability in no chain |
| `capabilities.py commit` | hook `pre-commit` | table and code entered in one commit; a new ability that is not `planned` |
| `capabilities.py message FILE` | hook `commit-msg` | product code without `Capability: id[, id]` or `none` |
| `capabilities.py history REV` | release, CI | commits that went round the hooks |
| `capabilities.py ran FILE` | after the chains | a live entry that no chain went through |

Python 3.9+ and git 2.35+. Git hooks: a tracked folder with `git config core.hooksPath hooks`. If the project has a hook manager, add the two calls there. Hooks
can be skipped, so CI runs the first, the fourth and the fifth. `scan` is a shell command from the table: a change to it deserves the same review as code.

While the chains run, the program appends each entry it dispatches to the file named by an environment variable, in tests only. That file is what `ran` reads.

What it cannot see: new behaviour behind an old button. The `Capability` line and the review are there for that. Say so in the report.
