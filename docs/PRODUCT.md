# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

One person who directs many AI coding agents at once and is often away from the computer, with a phone in hand. The people
it is for are technical. Nothing personal or specific to one computer goes into the code.

The agents are the second audience: they send work and questions, and act on what comes back.

## Product Purpose

Musagetes (Apollo as leader of the Muses) is the one place from which a person conducts their agents.
It has two parts:

1. **Questions.** Agents ask for decisions. The person picks an answer.
2. **Review.** Agents hand over finished work. The person looks at it and talks. What they said, what they pointed at and
   what they were looking at become separate items for the agent.

Success: the person finishes an item on the phone without breaking their flow, and the agent carries on correctly
without asking again.

## Positioning

Looking and talking is the whole review. The product knows which block was on screen and for how long, so the person
never has to describe where they mean. It belongs to no agent vendor.

## How it is offered

Open source under the MIT licence, and free. Anyone can run it themselves, or use the hosted service, which runs the same code. Agents connect to it by one MCP address.

- One code base. Nothing works only in the hosted version except running it for people.
- Self-hosting stays complete, so that private reports never have to leave one's own computer.

## Operating Context

- Agents run in Claude Code and Codex sessions on the person's computer, which the phone reaches over Tailscale; or anywhere, with a service that has
  an address of its own.
- The app, the sign-in pages and the notices speak Chinese to a browser that asks for Chinese first, and English to every other. Only our own words change: what a person, an agent or a report says stays as it is. `words.js` holds both.
- The notices that wake a session are Chinese; the guide and the tools speak English. `how` in a letter, which says how to read it, is in the language of the person: the one of the browser in which they last spoke over a report, else of the phones that are notified, and Chinese where neither is known. The names of its fields and their values, `from` among them, are the same in both.
- Speech is mostly Chinese with English terms. Phones are used in both orientations.
- Over a report they can type instead of speaking: a key opens a field, and 「发送」 beside the words sends them like a tap, with a few seconds to take them back.
- A report that asked for an approval and got remarks instead stays open for it, and that is no refusal: the letter says `not_approved`, and below what they sent the act stands with its button, as below the report. Whoever comes round to it taps there: it goes out like every change, with the remarks, in one letter that takes the place of the one before. No comment and what is only taken back say nothing of it, nor does a second letter beside an approval that held when it was sent.
- The person's words are ready to be checked about a second after they stop. They can leave; a notification says so, or
  that it could not be read or nothing was understood.
- A stop is a pause: they stay where they are in the report,
  talk on as often as they like, and leave when they send. What was said is written down meanwhile, and they may go to something else without waiting. Until all of it has arrived the sound is kept on the phone: a page that was closed, or was without a network, hands it over
  when it is opened again. A recording that is thrown away is deleted there too, once it is known that its owner is there: without a network or a sign-in it is silent until then. When somebody else signs in there first, nobody can say any more whose press that was: it is kept, and the next time its owner opens the app it is handed over like any other, to be checked before it is sent.
  What they delete before sending is gone for good ten minutes after the last change: its words everywhere, and its seconds in the sound. What was in a letter stays, also when it was taken back.
  If part of a recording has not arrived, this waits for it for a week. Sound that comes later is not taken: the phone says so and keeps it until they throw it away.

## Capabilities and Constraints

Working: questionnaires with one screen per question, reports reviewed by talking over them, speech turned into text
while the person talks (over a report and in every text field) and heard by the agent as it is said, their own words to correct and send, each with the passage it is about, answers that one tap sends, approving one named act,
"no comment", taking a tap back within seconds, changing what was sent, finished work kept in the same list, letters that wake the sending
session, decision records, and plugins for both clients.

- Whoever has just connected their first agent finds something at once: a questionnaire (whether to watch the tutorial, where the site has one, and what is to come here) and a short draft of how the two work together, which they change by talking over it. The service has both ready and tells the
  agent in `guide`, until something was sent. The set-up prints one line that signs in and goes on in the same session. As long as nothing came, the empty inbox holds the sentence to give to an agent.

- Whoever runs a service can tell everybody who has an account something, in the app: a new price, new terms, the end of the service. It comes from a command on the computer of the service, in both languages, and
  each person sees theirs. It waits once among what waits, and stands among what is done from the moment it was opened. It asks for nothing: nobody can speak over it, no agent hears of it, and it counts in no limit. Phones are told once, twenty
  people at a time and a minute between. Once sent it stands; only another can take its place. Who registers later sees what is still in force.

- One person can say what is wrong with Musagetes itself, on the page where they see it: whoever got the thing that `feedback` in the configuration names has one more button on every page, and what they say goes to the
  agent that sent that thing. Nobody else sees a button. They talk as over a report, and the pages turn as always meanwhile; answering, approving, sending and deleting are only pointed at. Each sentence has the page and
  the part of it, by names of ours, what was tapped, and a picture of how the part looked. What stood on it, which can be somebody else's, has a field of its own in the letter. Which report was open is not said.

- Numbers the person wants to have in view stand at the top of the list, eight at most. They tell an agent which one; the agent asks for a small script with `keep_number`, writes into it how the value is worked out, and lets a hook run it at the end of every
  turn. No model works a value out, and the service keeps only the last one, as the text that the script gave. When nothing new comes the last value stays, and after an hour it says how old it is; which agent is still open is not
  guessed. The script can set that one number and do nothing else, until the connection ends or the person takes the number away. They can have it back for a moment; then the script is told that it is not wanted any more, and the
  number does not come back by itself.

- They can say something without choosing an agent. Every session that waits hears it: first those that began to wait within the last hour, after a minute without anybody the others too. They settle it on a board: the first that takes it answers, the others write down in a line what they know, and nobody takes
  it twice. If nobody has taken it after three minutes, it is given to the one that began to wait last. Whoever has it can give it to the session it concerns, three times at most. What comes back is always one report, and the list names what it answers; a second one is refused. In the first eight seconds nobody
  hears it; then whoever waits hears it at once, and until it is answered they can take it back: it stands in the field again and goes nowhere by itself, and they are told when an agent may have it already. The same words are one request, however often they are sent and from whichever of their pages. Is nobody there, it lies until somebody comes.
  Which of their agents has it is shown, and since when. It becomes free again when that agent is signed out, when it was given to it and not fetched within five minutes, or when it has written nothing for half an hour and does not wait any more either; then the others hear of it once more, five rounds at most.
- One session can write a line to another, which wakes only that one. It never looks like the person's word: it begins otherwise and says that it approves nothing. Only the person speaks to all. 50 lines on one board, 60 an hour from session to session. They see every line that belongs to what they said, and can
  switch all of this off for a computer: then its sessions hear nothing that is said to all, and write nothing; what one of them has already, it finishes. The lines go with what they said, those without it after thirty days, and all of them are in the copy they can take along.
  Of the programs that wait beside sessions of Codex, six at a time are kept for each connection, and the oldest makes room: what is said wakes those six.

- Every question also offers "I need more context", which has a mark of its own because it sends work back, and "Something else". The first
  sends the question back: the agent answers with a report that explains the background, and the person decides by talking over it.
- An approval exists only when the agent named one act and the person pressed the button that names it, or said it.

The screen is not recorded: Safari refuses it, and Chrome's prompt held up the sound until the first words were lost. The report itself tells what was
on the screen, looked at and tapped.

The name of the product is not a theme for its interface. After sending there is a short animation that gives a sense of accomplishment and makes people want to come back.

[DESIGN.md](DESIGN.md) records the visual design.

Constraints:

- An approval given on the phone counts the same as one given in the terminal.
- Speech becomes text through the streaming recognition of Doubao, OpenAI, Grok or Gemini, whichever the configuration names; the whole recording is transcribed again only when the
  stream broke.
- The receiving agent does the understanding, on its user's account, and asks back what it does not understand. It gets marks: words, the block of its HTML, taps, and
  pictures its own computer draws. We pay for a model only when the agent cannot be reached at the stop; that model writes
  one sentence for each stretch of words.
- Attention is estimated from what sits slightly above the middle of the screen. It is not eye tracking.

## Brand Commitments

- Name: Musagetes, everywhere, also on the phone. Say mew-SAJ-i-teez, /mjuːˈsædʒɪtiːz/.
- "Avoid unnecessary secondary labels and descriptions. Let the layout do the explaining."

## Product Principles

- Looking and talking is enough.
- A tap is the answer: it is not confirmed. Speech is different, because a
  machine writes it down and other voices get into it: the words are checked and then sent.
- Finishing should feel good enough to want the next one.
- Interrupt only when guessing could cause wrong work.
- Show, don't tell.
