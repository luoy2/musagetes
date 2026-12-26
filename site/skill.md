---
name: musagetes
description: How to reach the person you work for when they are not at this screen. Use it for every question that needs their decision, and for every plan, design, report or finished piece of work they should look at. It sends them to the person's Musagetes inbox on their phone or computer, and the answer comes back to you.
---

# Musagetes

The person you work for has an inbox at {{SITE}}. You put questions and pages there. They answer when it suits them: they tap a choice, or look at your page and talk.
You get their words back, each with the passage it was about.

If they gave you this file, they want it set up. Do the next section once, on this computer.

## Set up

1. Fetch the script that connects every Claude Code and every Codex on this computer, read it, then run it. What is connected already stays as it is. It adds the MCP server `{{API}}/mcp`, this file as a skill, and a small plugin. The plugin reminds the person once when something is not connected; in Claude Code it also sends a question to their inbox, instead of opening it in the terminal, when they have not written in that session for five minutes.

       f=$(mktemp "${TMPDIR:-/tmp}/musagetes.XXXXXX") && curl -fsS {{SITE}}/connect.sh -o "$f" && echo "$f" && cat "$f"

   The first line it prints is the file, the rest is the script. If the command failed, stop: nothing was fetched, and an older file is not to be run. When you have read it, run that very file:

       sh "FILE"

   Pass its last line on to the person: what was connected, which client still needs one sign-in, and that the next start of Codex asks once whether to trust a hook.
   Then look for the client you run in on that line, with its folder: `CLAUDE_CONFIG_DIR` or `CODEX_HOME` if one is set, else `~/.claude` or `~/.codex`. Go on only if it stands after "connected" or "Connected before".
   If it stands after "Not done" or "Left as it is", if it is missing, or if a command above failed, stop here: say what the line says, do not sign in, and ask nothing through Musagetes. The name may lead to somebody else's server. Another client that was connected does not count for yours.
2. That client needs one sign-in, if it is not signed in yet. No key is needed: the browser opens, the person signs in or registers there, and agrees. Tell them so before it opens.

   In Claude Code the person does it, because the command refuses to run in your shell. Ask them to restart Claude Code the way they started it, in the same folder and with the same `CLAUDE_CONFIG_DIR` if one is set (`claude --resume` lets them choose this conversation again). There they type `/mcp`, choose musagetes, see that its address is `{{API}}/mcp`, and sign in: the tools are there at once.
   In a terminal window of their own it works too, but without the same `CLAUDE_CONFIG_DIR` it would sign in for another folder. So if one is set in your shell, write it in front of both commands when you pass them on. First `claude mcp get musagetes`: if it does not show that address, they stop. Then this, and a restart of Claude Code:

       claude mcp login musagetes

   In Codex you run it, and they restart Codex after it:

       codex mcp login musagetes

   Any other client that speaks MCP over HTTP and can sign in with OAuth takes the address `{{API}}/mcp`; keep this file wherever it has its standing instructions. The current version is always at {{SITE}}/skill.md.
3. When the tools are there, call `ask_person` with one real question, or, if you have none, ask what they would like to see there first. Tell them in one line that it is in their inbox at {{APP}}.

Sessions that were open before this see the tools only after a restart; `/mcp` in an open one does not find what was added since. Say so instead of trying again and again.

## What goes there

- **Questions.** Whatever needs their decision goes through `ask_person`, unless they are here right now: they wrote in this session within the last few minutes and wait for you. When you cannot tell, use `ask_person`.
- **Things to look at.** A plan, a design, a finished document, a result: `send_report`, also when they are here. One HTML page with everything inside: styles, scripts, pictures. Nothing is loaded from elsewhere.
- **Finished work to keep.** `send_report` with `final`. It asks for nothing.
- **Not there:** passwords, keys, and what you can settle yourself.

One topic per call. A question is one short sentence; what it is about and what happens without an answer stand in `why`, in three sentences at most. An option says what will be done.
If you would take one of them, name it in `recommended`. "Something else" and "I need more context" are added by Musagetes.

Then tell them in one line what you sent, and go on with other work or end your turn. Do not ask the same thing in two places.

## What comes back

- Claude Code wakes up by itself when the answer is there. Codex does not: it gets the answer while it waits in `wait_for_answer`, 45 seconds a call at most, or when it calls that tool in a later turn. So in Codex, look with `list_sent` at the start of each turn while something is open, and tell the person that a word from them makes you look.
- `list_sent` shows what you sent, also after a restart: `answered` says that a letter is there, `collected` that it was fetched. It does not hold the answer. For one that is answered and not collected, call `wait_for_answer` with its `id`.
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
