# The report style

Copy `report.html`, fill every `{{…}}`, delete the pieces you do not need, and leave the style block as it is. `example.html` is a filled one. The page is one file: pictures as `data:` addresses, no scripts, nothing loaded from elsewhere, under 20 MB. Set `lang` to the language you write in.

## Which piece when

| Piece | Use it for |
|---|---|
| `h1` | The conclusion as a sentence, not the topic |
| `.lead` | One to three things they must know if they read nothing else |
| `.ask` | The one decision you want. None wanted: leave it out |
| `.nums` | Two to four figures the decision rests on |
| `figure` | What is seen faster than read: a screenshot, a course over time. The caption says what to see in it |
| `table` | The same facts about several things. Repeat each column name in `data-k`: on a phone a row becomes a card |
| `.tag` with `ok`, `wait`, `bad` or nothing | A verdict in one to three words that is clear without its colour |
| `.list` | Findings, one an item: the claim in bold, a tag for how sure you are, then how you know |
| `details` | Evidence few will open: a log, a long table, a letter in full |
| `.steps` | What you do after a yes, with dates |
| `.sources` | Where the figures come from, and from when |

## What to leave out

- A heading that names the kind of section ("Overview", "Key takeaways"), and a sentence that repeats a heading or a figure.
- How you worked, paths, ids, and words only you use. If one is needed, say what it is.
- Anything you did not check, unless it says so: tag it `Likely` or `Not known`.

## How it is read in Musagetes

People scroll and talk. Their words come back tied to the block they were looking at or tapped.

- **One remarkable thing, one block.** Blocks are headings, paragraphs, list items, table rows, pictures, `pre` and `summary`. A bare `div` is none, so a remark about it lands on something else. Two things they may judge differently are two items.
- **One approval a report**, passed as `approve`. It names the act so that it stands alone: what, where, how much, until when ("Add a second van on the four Saturdays from 6 to 27 February, for $1,220"). `.ask` asks for the same act and says what a yes does not cover. Draw no buttons.
- **Several decisions** are questions, not a report: see `ASKING.md`.
- **Nothing they approve may be folded.** What never came on the screen is not approved.
- After their remarks change the same page and send it again whole. Keep what they did not speak about.

## Without Musagetes

If the tools are missing or a call fails, do not wait for them. Save the page, give its full path, say the conclusion in two sentences, and ask the question of `.ask` right there, with your client's own question tool if it has one. The same rule holds: only a plain yes to that act is an approval. Until then do only what needs none.
