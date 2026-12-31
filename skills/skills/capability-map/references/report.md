# The report

`scripts/report.py` makes the page, so that two projects can be compared. The look is the `<style>` of `assets/report.html`; put your own page with the same class names there to change it.
A complete example is in the folder `examples` of the repository this skill comes from.

`report.json`:

```json
{
  "product": "The shop",
  "title": "Every order is tested up to payment, and none after it",
  "lang": "en",
  "source": "shop, commit abc1234 of 2026-01-31. Read only; nothing was run.",
  "summary": ["9 of 16 abilities are tested end to end.", "Refunds are in no test."],
  "groups": [{"name": "Buying", "abilities": [
    {"id": "pay", "name": "Pay", "state": "live", "tested": true, "reaches": "By card. Vouchers are in no test.", "entries": ["POST /api/checkout", "button pay"]}]}],
  "engineering": [{"name": "Nightly cleanup", "entries": ["cron cleanup"]}],
  "dead": [{"entry": "POST /api/old-basket", "why": "no page calls it any more"}],
  "found": "found.json",
  "objects": [{"name": "Order", "create": ["pay"], "find": ["orders"], "change": "not needed", "delete": "missing"}],
  "chains": [{"name": "From the shelf to the receipt", "steps": ["search", "pay"]}],
  "gaps": [{"what": "A payment that arrives twice may ship twice", "evidence": "app/webhook.ts:40 does not look for the order. No test sends it twice."}],
  "properties": [{"rule": "A payment notice counts once, however often it comes", "varies": "number, order, at the same time", "today": false}],
  "differentials": [{"pair": "Prices on the page and at the payment provider", "why": "Differed in abc1234", "today": false}],
  "tests": "tests.json",
  "tests_note": "All run on every push (.github/workflows/ci.yml). Times are from the CI run of 2026-01-30.",
  "open": [{"question": "Is a refund an ability of its own?", "mine": "yes. Customers ask for it by that word."}],
  "steps": [{"what": "Table and checker", "done": "an added button, command and address are each refused"}],
  "changed": [{"said": "Where is the voucher?", "did": "It has its own row now"}]
}
```

- `product`: its name. The approval begins with it.
- `title`: the finding, as one sentence. `summary`: one to three sentences that can be read alone. Take the numbers from the line "Counted" that the script prints.
- `tested` is true only when an automated test goes from the real entry to the real result today. `reaches`: how far, when it covers only a part of what is offered.
- `found.json`: every entry that the searches brought up, `[{"entry": "POST /api/checkout"}, {"entry": "button buy now", "same_as": "button pay"}]`. Each must be placed in an
  ability, in engineering or in `dead`, or stand for one that is.
- `objects`: a cell holds ids of abilities, `"not needed"`, `"missing"`, or `{"by": ["orders"], "but": "only for 30 days"}`.
- `gaps`: at most eight, the worst for the customer first. `evidence` names a `file:line` or a commit that you opened yourself. A suspicion is written as one.
- `today`: whether such a test exists.
- `open`: at most three, each with your own pick. They are answered by talking over the page, so do not ask the same in a questionnaire.
- `steps`: what will be done after a yes, and how one can tell that it is done. Deleting and merging tests is never one of them. `time` is optional.
- `changed`: from the second round on.
- `lang`: `en` and `zh` have their words built in. For another language give `"labels"`; the script names the ones it needs.
- Customer's words, no private data, no secrets, no internal addresses.

`tests.json` is what `testfiles.py` printed, with these filled in for each file: `proves`, `kind`, `abilities`, `verdict`, and `why` (and `into`) for whatever does not stay.
`runs` only where a file differs from `tests_note`, for example "by hand". In a very large project files that prove the same thing may be one row, with a pattern as
`file`, the number of files as `files`, and the sum of their `tests`. What is to be merged or dropped is always named by itself.

## Sending it

Look at the page first, at 390 and 1280 pixels, light and dark. Then:

- **Musagetes** is connected: `send_report` with `title` and `approve` (for a page in a file `upload_page` first), or `musagetes send report.html --title "…" --approve "…"`.
- **Not connected**: give the path of the page in the conversation, with the summary, and ask there for the same approval.

`approve` is the line "Approval" that the script printed, word for word. It covers these steps and nothing else.

## The second report

Only for cutting old tests. `delete.json`, made with the same script (`report.py delete.json delete.html --repo REPO`):

```json
{
  "product": "The shop",
  "title": "Twelve old test files can go",
  "lang": "en",
  "source": "shop, commit abc1234 of 2026-02-14",
  "summary": ["All 9 faults put back were caught without them."],
  "numbers": {"before": {"files": 60, "tests": 410, "seconds": 340}, "after": {"files": 48, "tests": 350, "seconds": 190}},
  "faults": [{"fault": "A notice that came twice shipped twice", "commit": "def5678", "caught_by": "tests/chains/buy.spec.ts"}],
  "delete": {"commit": "abc1234", "files": [{"file": "tests/old/basket.test.ts", "seconds": 12.5, "why": "tests/chains/buy.spec.ts turns red for the same two faults"}]}
}
```

The page ends with the approval and the name of every file. Leave out numbers that were not measured.
