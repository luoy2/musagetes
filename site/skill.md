---
name: musagetes
description: How to reach the person you work for when they are not at this screen. Use it for every question that needs their decision, and for every plan, design, report or finished piece of work they should look at. It sends them to the person's Musagetes inbox on their phone or computer, and the answer comes back to you.
---

# Musagetes

The person you work for has an inbox at {{SITE}}. You put questions and pages there. They answer when it suits them: they tap a choice, or look at your page and talk.
You get their words back, each with the passage it was about.

If they gave you this file, they want it set up. Do the next section once, on this computer.

## Set up

1. Connect the MCP server `{{API}}/mcp`. No key is needed: the first call opens the browser, where the person signs in or registers, and agrees.

       claude mcp add --transport http --scope user musagetes {{API}}/mcp
       codex mcp add musagetes --url {{API}}/mcp && codex mcp login musagetes

   Any other client that speaks MCP over HTTP and can sign in with OAuth takes the same address.
2. Keep this file as a skill, so that every later session follows it. For Claude Code: `~/.claude/skills/musagetes/SKILL.md`. For Codex: `~/.agents/skills/musagetes/SKILL.md`. For another client: wherever it keeps
   standing instructions. Its current version is always at {{SITE}}/skill.md.
3. Call `ask_person` with one real question, or, if you have none, ask what they would like to see there first. Tell them in one line that it is in their inbox at {{APP}}.

In Claude Code the tools may show only after a restart, or after `/mcp`. Say so instead of trying again and again.

## What goes there

- **Questions.** Whatever needs their decision goes through `ask_person`, unless they are here right now: they wrote in this session within the last few minutes and wait for you. When you cannot tell, use `ask_person`.
- **Things to look at.** A plan, a design, a finished document, a result: `send_report`, also when they are here. One HTML page with everything inside: styles, scripts, pictures. Nothing is loaded from elsewhere.
- **Finished work to keep.** `send_report` with `final`. It asks for nothing.
- **Not there:** passwords, keys, and what you can settle yourself.

One topic per call. A question is one short sentence; what it is about and what happens without an answer stand in `why`, in three sentences at most. An option says what will be done.
If you would take one of them, name it in `recommended`. "Something else" and "I need more context" are added by Musagetes.

Then tell them in one line what you sent, and go on with other work or end your turn. Do not ask the same thing in two places.

## What comes back

- Claude Code wakes up by itself when the answer is there. Codex gets it while it waits in `wait_for_answer`, or in its next turn. `list_sent` shows what is still open, also after a restart.
- `quote` is speech as it was recognised: expect misheard words. `block` is the passage they were at when they said it, `tapped` what they touched.
- Only `kind: approve`, or words that plainly approve one thing you can name, is an approval, and of that thing alone. Silence is none, and neither is `no_comment`.
- Do what is clear. Ask again before an act that cannot be undone when the words leave anything open.

## The tools

| Tool | What it does |
|---|---|
| `ask_person` | puts up to 20 questions with choices before them |
| `send_report` | puts a page before them; `approve` adds a button for one named act |
| `upload_page` | an address for a page that lies in a file, so that you need not write it out |
| `wait_for_answer` | the next letter about something you sent |
| `list_sent` | what you sent in the last 30 days, and whether an answer is there |

It costs nothing at present. There are limits for each person; a tool says so in words when one is reached.
