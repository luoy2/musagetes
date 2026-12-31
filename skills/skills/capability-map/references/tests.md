# Tests

## What a test file really proves

Every file gets one row. Open it: the name often promises more than the test does.

| `kind` | It is one when |
|---|---|
| `end-to-end` | it goes in where the customer goes in (page, address over HTTP, command) and looks at the result the customer gets. The service may run inside the test process; only what lies outside the product may be replaced |
| `property` | inputs or orders are made up by the test, and a rule must hold for all of them |
| `differential` | two things that have to agree get the same input |
| `unit` | it calls a part directly, or replaces a part of the product itself: routing, sign-in, database |
| `helper` | it holds no test |

- A handler called without its routing and sign-in is `unit`, also with a real database. Say in `proves` what was left out.
- A file with two kinds gets a list, the stronger one first.
- `proves` is one sentence in the words of the table: what would be noticed if this file turned red.
- Names an ability only if the file would turn red when that ability breaks.

**Verdict**: `keep`, `merge` or `drop`. They are proposals; nothing happens to a file because of them.

- `keep` when in doubt, and always when a file guards money, permissions or the loss of data and no named stronger test does.
- `merge` when two files prove the same thing for two variants, and one could take the cases of the other. Name the other in `into`.
- `drop` when a named stronger test turns red for the same faults, when what it tests is gone, when nothing runs it and nobody would, or when it can only pass.
  Say which, and by which file.
- Equal coverage is no reason: two tests that touch the same lines can catch different faults.
- Judge by seconds and by upkeep, not by the count. Many fast tests cost little.
- A file that stays because nobody knows what it is for: `keep`, with that said in `why`.

## Chains, end to end

Three to six. Each is something a customer comes for, from the first step to the result they hold in hand. Every live ability is in at least one. What is rarely
used gets no chain of its own: put it where a customer would do it on the way.

- Real page, real service, real database, real command. Replace only what lies outside: payment, mail, a paid model. A stand-in gets a differential test, below.
- Look at the content. "There is a picture" also passes when the picture is blank.
- The program writes down which entries were gone through, in the one place where they are dispatched. A test that claims an ability and never touches its entry does not count.
- Several browser engines when customers have them.
- Never against production data. A copy of its own, made-up customers, test keys.

## Property tests

What must be true whatever happens. Use a library that makes up cases and shrinks them (Hypothesis, fast-check, the fuzzing of Go). Look for rules in this order:

1. **Nothing lost, nothing twice.** The same request several times counts once. Money and quota first.
2. **Order does not matter, or it is refused.** Pieces late, repeated, missing.
3. **Done and taken back equals not done.**
4. **Strangers.** One customer never sees or changes what is another's.
5. **Limits hold.** Never below zero, never more than was paid for.
6. **A state moves only along allowed ways.** Write the smallest model of what should be true, let random actions run against model and program, and compare after each.

A rule names what varies. "Works correctly" is no rule. Keep each failing case and try it first in later runs. Once understood, it also becomes an ordinary test with a name.

## Differential tests

Two things that have to agree, with the same input. Worth it where the two are really maintained separately:

| Pair | Why |
|---|---|
| The page of the last version with the service of this one | Pages stay open while the service is replaced |
| The stand-in in the tests and the real service | When they drift apart, every test on the stand-in is worth nothing |
| Two databases, browser engines or languages that are offered | One is what the developer looks at |
| The rule before and after a change, on past data | Print counts, never content. Whoever changed the rule must have expected that many |
| What the customer is shown and what is charged or stored | Price page against payment provider, usage shown against usage billed |
| One rule written twice: page and service, page and command, code and API description | Usually only one side is tested |

Search the history first (`fix`, `revert`, incidents). A pair that has already caused a fault comes before one that sounds plausible. Three to six pairs are enough.
A shallow clone has little history: say how far back you could look.

## Cutting old tests

Only when chains, property and differential tests stand, and only in a round of its own:

1. List the faults repaired in the past, from the history. On a branch that is thrown away afterwards, put each back once and run only the new tests.
2. A fault they catch: the old tests for it become candidates. One they miss goes into a chain or a property first.
3. A merge is a deletion too. Move the cases first; the emptied file then goes on the list.
4. Write the second report ([report.md](report.md), "The second report"). It names every file, with the reason, and the commit at which you looked.
5. **Wait for the approval of exactly this list.** Files the person did not approve stay. If the list changes, ask again.
6. Before you delete: `python3 SKILL/scripts/testfiles.py REPO --approved delete.json`. It refuses when a file has changed since. Delete only what it prints, one commit for each
   group, so that each can be taken back.
7. Report what was measured: files, tests and seconds before and after, faults put back and caught. "Not measured" is an answer too.

## After a release

A read-only look at production straight after it: right version, pages answer, no new errors in the log. If the skill `massive-bug-miner` is installed, it can then try the abilities
that the release touched (from the `Capability:` lines of the commits) on a separate copy.
