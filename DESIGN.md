# Design

Black, white and grey.

## Ruled out

- Purple, gradients, glows and illustrated icons. Musical, mythological or festive decoration.
- A label or sentence that repeats what is visible. Loose spacing.

## Rules

- **Colour carries one meaning.** Red is the person's voice: the record and stop buttons, and in a report the circles and pins
  around what something was said about. Everything else is
  `--fg`, `--sub`, `--mut`, `--line`, `--soft` on `--bg`, with a dark set for the dark scheme.
- **One black button per screen, as wide as its words.** On the first screen it says 「开始任务」, nothing more. An approval button says 「批准」, and the act it approves stands beside it in full, never cut.
- **The wordmark is the only title of the first screen.** It is set in type.
- **One list, no tabs**: what waits stands at the top in bold, what is done always goes on below it, by day like
  conversations, back to the first one. Each has a tag, 问卷 or Artifact, never another. One field searches titles and words, the two
  tags filter, both for the whole list. A search that finds nothing says so and leads back.
- **Lists follow the Codex sidebar**: dates as the only group names, one line per item (two on a phone), the tag at the right, a
  soft grey block for what is selected.
- **From 1100 pixels on, and on an open iPhone Duo held wide, the list stays at the left** and what is open stands at the right. The first
  task is already open there and the next one follows after sending, so nothing has to be started. Below
  1100 pixels, one screen at a time.
- **A question's title is its first sentence.** The background stands under it, smaller. Lists show the title only.
- **Icons are Phosphor**, regular, and filled when selected (MIT, licence in `app.html`). None are drawn by hand.
- **Text entry is one control everywhere**: a field with the red button in it. It opens with the cursor; only the red button records. Words appear while they are spoken; typing takes over at once and the late dictation is dropped.
  While they speak their voice stands under the words as a wave: bars that keep their place and rise with how loud it is, from the middle to both ends. The row is there
  from the first moment, so nothing moves when the first words come.
- **A tap sends, stopping does not.** Dictated words stay in the field like typed ones, and 「确定」 beside them sends them. It always has its place, so it never comes up under the finger that stops, and the red button does not move from
  the first tap to the last word: the words grow downwards. No keyboard opens. The field stands open again wherever they come back to words that were not sent. On the check page 「发送」 still follows, and
  a stop adds the words there. After an act
  「撤回」 stands at the lower right for six seconds with a line that runs out, and goes when they open something else. Where rows and a field stand, on the check page and among what is done, it has a strip of its own: it covers nothing, and nothing moves when it comes or goes. A correction in which
  nothing was changed closes by itself: on Esc, on a tap beside it, on leaving. What was tapped, changed or
  sent stands among what is done at once, not when the list is read the next time, and stands there once, also a finished report they spoke about; that the agent hears of it a minute later is nowhere said.
- **What was said is checked on one page**: one row for each thing, changed by tapping it, deleted at its
  right, with a question and its answers inside the row where something is unclear. Rows appear while they are written. Below
  them a field for one more remark, 「原文」 at the top, 「发送」 as the only black button. With no row left it says 「没有意见」. What was sent says that only when they tapped it: who takes back all they said has the field in front of them and writes on.
- **A remark shows what it is about**: a picture of the
  block as it looked while they spoke, a chart as a chart, a table row under the names of its columns. Picture left and words
  right where there is room, else one above the other; several remarks about one block share its picture. A tap leads to the
  place in the report. The same table stands in what was sent. Where no picture can be drawn that says
  what the page says, the words of the passage stand on pale red: rather no picture than a wrong one. A picture that is drawn anew has its place from the start:
  nothing moves under the finger. In two columns the marked report stands beside the remarks.
- **What was said can be moved to another part**, as long as it is checked: a tap on the picture leads to the report, with the words
  below it in one column and the picture outlined in two; a tap on another part moves them there at once, and 「撤回」 puts them back. All that stands under
  that picture goes along, or the one sentence that was just being corrected.
- **What was sent keeps its report**: the version they looked at, laid out as
  while it was checked, with its circles and pins, also when nothing was said. In two columns it stands beside the remarks and a picture moves it to its
  place; in one column 「原文」 at the top opens it, and back leads to the remark they were at. Where it is lost, the words stand alone.
- **An answered questionnaire stands there as it was asked**: every
  question that was answered with its background, all choices and theirs marked, one below the other. Choosing again there asks once, at the bottom, and names the
  session: by its name, else by its folder and program, never by a number. Nothing is stored before 「覆盖并重发」; 「取消」 marks the old choice
  again, and own words that were not sent stand in their field when they come back. An answer that is taken back leaves its question there, to be chosen again. Within the minute in which nothing was told yet a tap still counts at once. Where the questions are lost, the words stand alone.
- **While they talk, a red frame stands around the block their words are tied to**: light while it follows, full while they speak.
  It holds from the first sound, long before a word is recognized: on
  the block under the mouse; without a mouse, or once it has left the report, on the one slightly above the middle. While the mouse or the
  page is still on its way, it holds where they come to rest. It stays there wherever the mouse goes, until they pause. Only a tap moves it,
  at once, to what was tapped. It glides from block to block in 150 ms and goes with the page as it scrolls: nobody may see it stall.
- **No words over the report while they talk, a figure that moves**:
  the small working figure with its changing word, in a red pin on the upper right corner of the block. A sound without words leaves nothing.
- **Then the block is circled**: a thin red
  line, no ground, and the pin as a round tag. The mouse on it, or a tap, shows what was said there, below the block, so that both can be
  read. One circle for a block, however often it was spoken about. It is the same on the check page and in what was sent.
- **A microphone that gives nothing is named at once**: 「麦克风没有声音」 stands where the level was.
- **A stop is a pause** (when the next one opened by itself, it looked as if this one had been sent). The report stays as it is, its circles too, with 「发送」 in the middle and the red button where the finger is.
  While the words are written the small moving mark stands at the left. 「发送」 leads to what was heard, and there it is sent. If they leave without sending, it stands below what waits
  until it can be checked, then in its place in the list. No page changes by itself while they read, talk or write.
- **Half a report is never taken for a whole one** (one came to a phone only in part and looked finished). No browser says that a connection broke, so
  after eight seconds 「报告没加载完」 stands at the bottom with a way to try again; coming back to the app tries by itself. Until it is whole nobody records over it or approves it.
- **Nothing is drawn into a report**. The frame, the circles, the pins and the ring of a
  tap lie in a layer over it. Only the pins take a touch, and after a stop the words that a pin
  shows: a tap on them opens the check page at that very sentence, ready to be changed. With a mouse there is time to get from the pin to them. The report only says where its blocks are, and stays letter by letter as it was sent.
- **A swipe goes back** to the question or report before, also after it was sent, to choose again. A swipe
  the other way goes on. In a questionnaire an answered step of the line above the question leads back to it too; after choosing again they are where they were. The line stays thin, a finger has 44 pixels. The list at the left folds away with one button and stays as it was left.
- **Working is a small figure that sorts itself**, with a word that changes (Tidying, Marbling, Jiggling…). With reduced motion
  it says 处理中 and stands still. In the list it is three dots that hop, beside the tag, and no word; what is ready to be sent has no mark of its own.
- **Sending is a mark, never words**: the three dots of the working figure join into a check, in under half
  a second when something follows, a little over one when all is done. It runs when the service has the answer. A tap skips it. Screen readers hear 已发送. What was sent is found below what waits.
- **Two languages, one layout.** English is longer: `test_words.py` looks at every page in English on five sizes, and nothing may be cut, stand outside or stay Chinese. A new sentence is written as say`…` in Chinese and gets its English in `words.js`.
- **More context is no option like the others**: an open book in place of the circle, and larger than 「其他，我来说」 below it.
- **Signing in is one button with the mark of the provider**, where anybody may come in with an account they have. A code is asked for only by who came with a link, or where there is no such account.
- **Letting an agent in** is built like the consent page of Supabase: who asks, for whom, what it may do and what it does not see, one button, 「取消」, and where it leads. No field.
- **Both languages say the thing, neither translates the other.** A sentence is written as somebody would say it there.
- **An empty list is a window**: the light of a window
  on a wall, slanted by the hour, in the greys of the interface, and one short story in the interface's own type. `scenes.js`
  holds 95 lights, each with the shadow of one real thing that moves slowly, never an icon, and the two lines that belong to
  that thing, in both languages (at least 90 by day and by night, one to one). The hero is always "Agent", never a name of its own; sometimes "you" come in too. Nobody is "he" or "she".
  They come in random order, none twice before all were seen, and some only at night. A tap turns to the next, and so do 45
  seconds. `node check_scenes.js` holds the count and the pairs. It is the one place for words that only cheer.
- **Who has no agent yet sees what to give one**, in the place of the window: one heading and 「复制 MCP 地址」: how to use it comes with the connection. No search, no list. It goes by itself when the first agent is connected.
- **No text that adds nothing**: no "all done", no totals, no zero counts, no title above a list that explains itself.
- **Both orientations are first class.** Landscape puts the question left and the options right. Checked at 393×780, 951×587,
  1440×900 and 1728×1000, light and dark. On a phone nothing tappable is smaller than 44 pixels.
- **A phone that folds is one phone.** An iPhone Duo as a Home Screen app is 466×678 closed and 951×669 open, either way round, and the
  clock takes 84 points at one side only. Held wide, the phone sometimes names them at the top: the columns still reach the top
  and the right side makes room. Each side keeps its own safe area, never the larger of the two. Open and
  held wide it has the two columns of the computer, with everything as large as a finger; closed or upright, one column. Folding
  while typing or recording loses nothing.
- Agents' names for things are not shown. The app says 问卷 and Artifact. Only the question before overwriting names the session.

## The home page

`site/index.html` stands apart from the app: yellow, with figures of three dots that are drawn by its own script.

- English. No maker's agent is named. A headline for each part and nothing under it: the pictures explain.
- The figures come in several kinds. They work with windows that count what is unread, and hold up questions that can be answered there.
- What it shows of the product is recorded from the product, with made-up content, and recorded again when the product looks different. No number is claimed.
- Words, figures and movement come first, the recordings last and only when they are near. Without movement each scene stands as a picture.
- `site/privacy.html` looks the same, without figures. It says only what the program does: who changes what is stored, for how long, or who gets it, changes the page in the same commit.
