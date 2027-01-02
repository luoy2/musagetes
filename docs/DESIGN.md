# Design

Black, white and grey.

## Ruled out

- Purple, gradients, glows and illustrated icons. Musical, mythological or festive decoration.
- A label or sentence that repeats what is visible. Loose spacing.

## Rules

- **Colour carries one meaning.** Red is the person's voice: the record and stop buttons, and in a report the circles and pins
  around what something was said about. Everything else is
  `--fg`, `--sub`, `--mut`, `--line`, `--soft` on `--bg`, with a dark set for the dark scheme.
- **One black button per screen, as wide as its words**, and on the first screen the square beside the search field, which gives an agent a task. The button there says 「开始任务」, nothing more. An approval button says 「批准」, and the act it approves stands beside it in full, never cut.
- **The wordmark is the only title of the first screen.** It is set in type.
- **One list, no tabs**: what waits stands at the top in bold, what is done always goes on below it, by day like
  conversations, back to the first one. Each has a tag, 问卷 or Artifact; only what whoever runs the service tells everybody has another, Musagetes, which no agent can give, and neither of the two filters shows it. Opened, it has that name at the top and no buttons below. One field searches titles and words, the two
  tags filter, both for the whole list. A search that finds nothing says so and leads back.
- **The square turns into a field.** Its sign flies to the left of it, and the field stands in the place of the search until something was sent or they press elsewhere while it is empty. Typed or spoken, the words stay in it until 「发送」, which is there only
  when there are words. The search only searches: the two filters come with the search field and go with it. What was said stands first in the list, in quotes, with who has it and for how long, and dots while somebody is at it; its report takes that place and has the sentence below its title, and above the report when it is open, also above what they answered once it is put away. It is found by that sentence too. What went wrong with it stands at the field, not over the page.
- **What agents wrote to each other never looks like the person's words**: grey, light, no quotes, by the name of what each is at. It stands below the sentence when that is opened, and above the report when the sentence there is tapped. Nothing says beforehand that there is any. The switch of each computer lies in its row on the page of the account.
- **Numbers are one row, all of one size**, and scroll sideways; beside a list that stays, two rows. A new value changes in its place and moves nothing. After an hour a value turns grey and says how old it is. A tap opens one line: its project, when it came, and the trash.
  They stand above the list, except while it is searched, also on a wide window where nothing waits: opening something moves neither them nor the list.
- **Lists follow the Codex sidebar**: dates as the only group names, one line per item (two on a phone), the tag at the right, a
  soft grey block for what is selected.
- **From 1100 pixels on, and on an open iPhone Duo held wide, the list stays at the left** and what is open stands at the right. The first
  task is already open there and the next one follows after sending, so nothing has to be started. Below
  1100 pixels, one screen at a time.
- **A question's title is its first sentence.** The background stands under it, smaller. Lists show the title only; under the title of a questionnaire of several questions that is done, one grey line has what each of them asked, cut where the row ends.
- **Icons are Phosphor**, regular, and filled when selected (MIT, licence in `app.html`). None are drawn by hand.
- **Text entry is one control everywhere**: a field with the red button in it. It opens with the cursor; only the red button records. Words appear while they are spoken; typing takes over at once and the late dictation is dropped.
  While they speak their voice stands under the words as a wave: bars that keep their place and rise with how loud it is, from the middle to both ends. The row is there
  from the first moment, so nothing moves when the first words come.
- **Over a report a key turns the whole bar into one field.** It stands at the left, the black button in the middle, the red one at the right, and the red one never moves: it is outside this field, and who would rather speak taps it, and the words stay. 「发送」 is there only
  when there are words: at the end of one line, below them when there are more, and then the words have the whole width and the field grows upwards. Empty it closes when they tap elsewhere, in the report beside what stands there, or on Esc. A part of the report that they tap while it is open, or tapped just before and did not scroll away from, is framed and goes out with the words; a second tap lets go of it, another part takes its place. With none the words are about all of it. What they add before they send goes by the same rule wherever the report stands beside the check. On a wide window it is 680 pixels at most, in the middle. Once speech is used up the same field stands open.
- **Dictation says at once how it is.** Used up: no red button, and the one line that says when it is back, under the field; found out at the tap, the microphone closes at once and the same line comes. Stop shows three dots where the button was, at the press. Words that could not be had: 「再试一次」 stands there, and until they are there or thrown away the field is not left.
- **A tap sends, stopping does not.** Dictated words stay in the field like typed ones, and 「确定」 beside them sends them. It always has its place, so it never comes up under the finger that stops, and the red button does not move from
  the first tap to the last word: the words grow downwards. No keyboard opens. The field stands open again wherever they come back to words that were not sent, also when the page was closed or taken away by the phone meanwhile: they lie in that browser, for that person alone, until they are sent or deleted, thirty days at most. Two of their own pages show the same words. On the check page 「发送」 still follows, and
  a stop adds the words there. After an act
  「撤回」 stands at the lower right for six seconds with a line that runs out, works while it fades, and goes when they open something else. Where rows and a field stand, on the check page and among what is done, it has a strip of its own: it covers nothing, and nothing moves when it comes or goes. Over a report it stands above the field, however high that is. A correction in which
  nothing was changed closes by itself: on Esc, on a tap beside it, on leaving. What was tapped, changed or
  sent stands among what is done at once, not when the list is read the next time, and stands there once, also a finished report they spoke about; that the agent hears of it a minute later is nowhere said.
- **What was said is checked on one page**: one row for each thing, changed by tapping it, deleted at its
  right, with a question and its answers inside the row where something is unclear. Rows appear while they are written. Below
  them a field for one more remark, 「原文」 at the top, 「发送」 as the only black button. With no row left it says 「没有意见」. What was sent says that only when they tapped it: who takes back all they said has the field in front of them and writes on.
- **A remark shows what it is about**: a picture of the
  block as it looked while they spoke, a chart as a chart, a table row under the names of its columns. Picture left and words
  right where there is room, else one above the other; several remarks about one block share its picture. One that is wider than its place fades at the right while there is more of it, and can be moved there. A tap leads to the
  place in the report, and nothing moves where that can be seen whole already. The same table stands in what was sent. Where no picture can be drawn that says
  what the page says, the words of the passage stand on pale red: rather no picture than a wrong one. A picture that is drawn anew has its place from the start:
  nothing moves under the finger. In two columns the marked report stands beside the remarks.
- **What was said can be moved to another part**, while it is checked and after it was sent: a tap on the picture leads to the report, with the words
  below it in one column and the picture outlined in two; a tap on another part moves them there at once, and 「撤回」 puts them back. All that stands under
  that picture goes along, or the one sentence that was just being corrected; beside the report of what was sent a tap on another part moves that one without the picture. Opened with 「原文」, a tap there is about what they add.
- **What was sent keeps its report**: the version they looked at, laid out as
  while it was checked, with its circles and pins, also when nothing was said. In two columns it stands beside the remarks and a picture moves it to its
  place; in one column 「原文」 at the top opens it, and back leads to the remark they were at. Where it is lost, the words stand alone.
- **After it was sent they still speak about a passage**: a tap in the report circles it, and what they add now in the field, which in one column stands below
  the report and grows upwards, is about that. A second tap on it lets go. Then the circle has its pin, and it is told like any other change.
- **An answered questionnaire stands there as it was asked**: every
  question that was answered with its background, all choices and theirs marked, one below the other. Choosing again there asks once, at the bottom, and names the
  session: by its name, else by its folder and program, never by a number. Nothing is stored before 「覆盖并重发」; 「取消」 marks the old choice
  again, and own words that were not sent stand in their field when they come back. An answer that is taken back leaves its question there, to be chosen again. Within the minute in which nothing was told yet a tap still counts at once, also after 「覆盖并重发」. What another device answered since is never overwritten unseen: the page says so, their own words stay in the field, and the way on is 「跳过」 or, to choose otherwise, the answer among what is done; there the other device's answer is shown first, and then they may try again. Where the questions are lost, the words stand alone.
- **While they talk, a red frame stands around the block their words are tied to**: light while it follows, full while they speak.
  It holds from the first sound, long before a word is recognized: on
  the block under the mouse; without a mouse, or once it has left the report, on the one slightly above the middle. A report that is on the screen as a whole, with nothing in it to scroll or swipe, has no frame then: what is said counts for all of it, until they tap a block. A mouse that rests on a block still says that they mean this one. While the mouse or the
  page is still on its way, it holds where they come to rest. The one above the middle is only a guess: a mouse that comes to the report within a second and a half of the first sound
  takes the frame along to where it rests, once, with what they have said until then. Else it stays there wherever the mouse goes, until they pause. Only a tap moves it,
  at once, to what was tapped.
  What they tapped goes before all that: the frame stays on it through pauses and further sentences, and a tap shortly before the recording counts too. It follows again after a second tap on
  the same place (on a button or a link that is no letting go), once they have scrolled by a quarter of the screen (where the app leads them does not count), or when the block is out of sight; with a mouse
  also when something was said over it and the mouse then rests on another block, not on empty ground. A tap that was let go is about nothing they say after it. It glides from block to block in 150 ms and goes with the page as it scrolls: nobody may see it stall.
- **No words over the report while they talk, a figure that moves**:
  the small working figure with its changing word, in a red pin on the upper right corner of the block. A sound without words leaves nothing.
- **Then the block is circled**: a thin red
  line, no ground, and the pin as a round tag. The mouse on it, or a tap, shows what was said there, below the block, so that both can be
  read. One circle for a block, however often it was spoken about. It is the same on the check page and in what was sent. A tap on the words themselves leads to them, open to be corrected.
- **A microphone that gives nothing is named at once**: 「麦克风没有声音」 stands where the level was.
- **A stop is a pause** (when the next one opened by itself, it looked as if this one had been sent). The report stays as it is, its circles too, with 「核对并发送」 in the middle, the red button where the finger is and the key for typing at the left, where it was before they spoke. Words typed there end in 「添加」: they join what was said, and nothing leaves before the check.
  While the words are written the small moving mark stands at the left. 「核对并发送」 leads to what was heard, a page named 「核对意见」, and only there it is sent: with the same word on both, everybody took the first for the sending. If they leave without sending, it stands below what waits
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
  a second when something follows, a little over one when all is done. It runs when the service has the answer. A tap skips it. Screen readers hear 已发送. What was sent is found below what waits. A remark that is added to a report already sent gets the same mark, over the page they stay on. Only the mark takes a tap there, and what is around it works on.
- **Two languages, one layout.** English is longer: `test_words.py` looks at every page in English on five sizes, and nothing may be cut, stand outside or stay Chinese. A new sentence is written as say`…` in Chinese and gets its English in `words.js`.
- **Feedback about the app is the same as over a report**: a speech balloon beside the cross, or in the head of the list on a wide window, grey like the bell. A strip with the bin, the balloon in red, the time, the level and the red stop
  takes the place of the foot of the page, and the same thin frame and circles lie over the app. It leads to the same check page, without 「原文」.
- **More context is no option like the others**: an open book in place of the circle, and larger than 「其他，我来说」 below it.
- **Signing in is one button with the mark of the provider**, where anybody may come in with an account they have. A code is asked for only by who came with a link, or where there is no such account.
- **Letting an agent in** is built like the consent page of Supabase: who asks, for whom, what it may do and what it does not see, one button, 「取消」, and where it leads. No field.
- **Both languages say the thing, neither translates the other.** A sentence is written as somebody would say it there.
- **An empty list is a window**: the light of a window
  on a wall, slanted by the hour and never cut off by the edge of the screen, in the greys of the interface, and one short story in the interface's own type. `scenes.js`
  holds 95 lights, each with the shadow of one real thing that moves slowly, never an icon, and the two lines that belong to
  that thing, in both languages (at least 90 by day and by night, one to one). The hero is always "Agent", never a name of its own; sometimes "you" come in too. Nobody is "he" or "she".
  They come in random order, none twice before all were seen, and some only at night. A tap turns to the next, and so do 45
  seconds. `node test/check_scenes.js` holds the count and the pairs. It is the one place for words that only cheer.
- **Who has no agent yet sees what to give one**, in the place of the window: one heading and 「复制 MCP 地址」: how to use it comes with the connection. No search, no list. It goes by itself when the first agent is connected.
- **The way onto the Home Screen** is shown on an iPhone the first time the list is opened in a browser and nothing waits in it, since what the agent sent comes first: numbered steps, each with the thing to look for as the phone draws it. One line above the list always leads to it.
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
- `site/privacy.html` looks the same, without figures. It says only what the program does: who changes what is stored, for how long, or who gets it, changes the page in the same commit. What is true only with a setting stands between `<!--counted-->` and `<!--/counted-->`, and what is true only without it between `<!--no counted-->` and `<!--/no counted-->`; `recorded` in the same way is what is true once the app is recorded too.
- `site/self-host.html` has the same look and one picture: what stays inside the network, and what leaves it. Its steps are the ones of the README and `docs/self-hosting.md`, and change with them. What was not tried is said there. Only here are agents and speech services named, because the commands name them.
