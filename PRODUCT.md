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
It has three parts:

1. **Questions.** Agents ask for decisions. The person picks an answer.
2. **Review.** Agents hand over finished work. The person looks at it and talks. What they said, what they pointed at and
   what they were looking at become separate items for the agent.
3. **Focus.** The person sets what matters in this period, sees it live, and agents push towards it. It is not only a
   metric: "how many pull requests are open" is one example of something to watch.

Success: the person finishes an item on the phone without breaking their flow, and the agent carries on correctly
without asking again.

## Positioning

Looking and talking is the whole review. The product knows which block was on screen and for how long, so the person
never has to describe where they mean. It belongs to no agent vendor.

## How it is offered

Open source under the MIT licence, and free. Anyone can run it themselves; a hosted version of the same code is planned. Agents connect to it by one MCP address.

- One code base. Nothing works only in the hosted version except running it for people.
- Self-hosting stays complete, so that private reports never have to leave one's own computer.

## Operating Context

- Agents run in Claude Code and Codex sessions on the person's computer, which the phone reaches over Tailscale; or anywhere, with a service that has
  an address of its own.
- The app, the sign-in pages and the notices speak Chinese to a browser that asks for Chinese first, and English to every other. Only our own words change: what a person, an agent or a report says stays as it is, and so does what agents are told. `words.js` holds both.
- Speech is mostly Chinese with English terms. Phones are used in both orientations.
- The person's words are ready to be checked about a second after they stop. They can leave; a notification says so, or
  that it could not be read or nothing was understood.
- A stop is a pause: they stay where they are in the report,
  talk on as often as they like, and leave when they send. What was said is written down meanwhile, and they may go to something else without waiting. Until all of it has arrived the sound is kept on the phone: a page that was closed, or was without a network, hands it over
  when it is opened again. A recording that is thrown away is deleted there too.
  What they delete before sending is gone for good ten minutes after the last change: its words everywhere, and its seconds in the sound. What was in a letter stays, also when it was taken back.
  If part of a recording has not arrived, this waits for it for a week. Sound that comes later is not taken: the phone says so and keeps it until they throw it away.

## Capabilities and Constraints

Working: questionnaires with one screen per question, reports reviewed by talking over them, speech turned into text
while the person talks (over a report and in every text field) and heard by the agent as it is said, their own words to correct and send, each with the passage it is about, answers that one tap sends, approving one named act,
"no comment", taking a tap back within seconds, changing what was sent, finished work kept in the same list, letters that wake the sending
session, decision records, and plugins for both clients.

- Every question also offers "I need more context", which has a mark of its own because it sends work back, and "Something else". The first
  sends the question back: the agent answers with a report that explains the background, and the person decides by talking over it.
- An approval exists only when the agent named one act and the person pressed the button that names it, or said it.

The screen is not recorded: Safari refuses it, and Chrome's prompt held up the sound until the first words were lost. The report itself tells what was
on the screen, looked at and tapped.

Not built: Focus.

Tried and put aside: a live voice call during the review, with answers on the spot and edits to the page. Reviewing and taking notes does not need it.

Tried and rejected: feedback drawn as musical notes, performed after sending with a baton, harp sounds and a laurel wreath. The name of the product is
not a theme for its interface. What stands is a short animation after sending that gives a sense of accomplishment and makes people want to come back.

[DESIGN.md](DESIGN.md) records the visual design.

Constraints:

- An approval given on the phone counts the same as one given in the terminal.
- Speech becomes text through the streaming recognition of Doubao, OpenAI, Grok or Gemini, whichever the configuration names; the whole recording is transcribed again only when the
  stream broke.
- The receiving agent does the understanding, on its user's account, and asks back what it does not understand. It gets marks: words, the block of its HTML, taps, and
  pictures its own computer draws. We pay for a model only when the agent cannot be reached at the stop; that model writes
  one sentence for each stretch of words.
- Attention is estimated from what sits slightly above the middle of the screen. It is not eye tracking.

Undecided: how a focus is set and measured, how agents receive it, and how it appears on the phone.

## Brand Commitments

- Name: Musagetes, everywhere, also on the phone. Say mew-SAJ-i-teez, /mjuːˈsædʒɪtiːz/.
- "Avoid unnecessary secondary labels and descriptions. Let the layout do the explaining."

## Product Principles

- Looking and talking is enough.
- A tap is the answer: it is not confirmed. Speech is different, because a
  machine writes it down and other voices get into it: the words are checked and then sent. Sent unchecked, a letter
  once turned the sound of a video into an approval.
- Finishing should feel good enough to want the next one.
- Interrupt only when guessing could cause wrong work.
- Show, don't tell.
