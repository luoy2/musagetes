---
name: musagetes
description: How to reach the person you work for when they are not at this screen. Use it for every question that needs their decision, and for every plan, design, report or finished piece of work they should look at. It sends them to the person's Musagetes inbox on their phone or computer, and the answer comes back to you.
---

# Musagetes

The person you work for has an inbox at {{SITE}}. You put questions and pages there. They answer when it suits them: they tap a choice, or look at your page and talk.
You get their words back, each with the passage it was about.

If they gave you this file, they want it set up. Do the next section once, on this computer. How to use it says the tool `guide`, once it is connected.

## Set up

1. Fetch the script that connects every Claude Code, Codex and GitHub Copilot on this computer, read it, then run it. What is connected already stays as it is. It adds the MCP server `{{API}}/mcp`, a short card as a skill, which says when to call `guide`, and a small plugin. The plugin reminds the person once when something is not connected, and wakes a Codex session when the answer is there; in Claude Code it also sends a question to their inbox, instead of opening it in the terminal, when they have not written in that session for five minutes. GitHub Copilot gets a small program in place of the plugin, `~/.local/share/musagetes/wait.sh`, which wakes a session when the answer is there.

       f=$(mktemp "${TMPDIR:-/tmp}/musagetes.XXXXXX") && curl -fsS {{SITE}}/connect.sh -o "$f" && echo "$f" && cat "$f"

   The first line it prints is the file, the rest is the script. If the command failed, stop: nothing was fetched, and an older file is not to be run. When you have read it, run that very file:

       sh "FILE"

   Pass the line that begins with `Musagetes:` on to the person: what was connected, which client still needs one sign-in, and that the next start of Codex asks once whether to trust three hooks. Without that yes a Codex session does not wake up.
   Then look for the client you run in on that line, with its folder: `CLAUDE_CONFIG_DIR`, `CODEX_HOME` or `COPILOT_HOME` if one is set, else `~/.claude`, `~/.codex` or `~/.copilot`. Go on only if it stands after "connected" or "Connected before".
   If it stands after "Not done" or "Left as it is", if it is missing, or if a command above failed, stop here: say what the line says, do not sign in, and ask nothing through Musagetes. The name may lead to somebody else's server. Another client that was connected does not count for yours.
   If the line says that one question is open, ask it now, here in the session, together with what you pass on, and wait for the answer: then one restart is enough for both. It is asked once; the script remembers it. Without an answer go on with the next step, and leave the three skills out.

   > Only connect, or also install three skills? They go into every Claude Code and Codex on this computer, also those that come later. They work only when you ask for such work, and change nothing of yours before you agree.
   > **massive-bug-miner** tries your product the way a user would and shows where it gets stuck. **capability-map** lists what your product can do and which tests really prove it. **slim-ci** finds what your CI spends its minutes on.

   Then run the same file once more, with their answer. For the skills:

       sh "FILE" --skills

   To connect only. What is installed already stays:

       sh "FILE" --only
2. That client needs one sign-in, if it is not signed in yet. No key is needed: the browser opens, the person signs in or registers there, and agrees. Tell them so before it opens.

   In Claude Code the person does it, because the command refuses to run in your shell. When it ran last, the script printed a line for this session, which begins with `cd`. Give it to them word for word, in a block of its own: they quit Claude Code and paste it into the same terminal. It signs in, opens this conversation again, and you go on by yourself. Whoever starts Claude Code by an alias, a launcher or with options, such as a permission mode, writes that in place of the last `claude`.

   There is a second way, also when no such line was printed. They restart Claude Code the way they started it, in the same folder and with the same `CLAUDE_CONFIG_DIR` if one is set (`claude --resume` lets them choose this conversation again). There they type `/mcp`, choose musagetes, see that its address is `{{API}}/mcp`, and sign in: the tools are there at once. Then they write to you to go on.
   In a terminal window of their own it works too, but without the same `CLAUDE_CONFIG_DIR` it would sign in for another folder. So if one is set in your shell, write it in front of both commands when you pass them on. First `claude mcp get musagetes`: if it does not show that address, they stop. Then this, and a restart of Claude Code:

       claude mcp login musagetes

   In Codex you run it yourself. In a terminal this; in the ChatGPT app the one further down instead:

       codex mcp login musagetes

   Then they quit Codex and paste the line that the script printed for this session, in the same way. Without one they restart Codex and write to you to go on.

   In GitHub Copilot the person does it too, and nothing has to be restarted. Each session that is open opens the page by itself as soon as the server is added; they agree in one of them. Where no page came, or the tools are missing after it, they type one of these in the session, the first to see the page again, the second when they have agreed already:

       /mcp auth musagetes
       /mcp reload

   Copilot asks before it first calls each tool, and before it first runs `~/.local/share/musagetes/wait.sh`, which wakes a session when the answer is there. The script says so if it could not put that program there, or if another one stays; then nothing of that name is to be run, whatever an older card says. "Yes, and don't ask again" holds for that repository. Without a yes to the program a session does not wake up. A session that was open before has the tools now, and the card only after it is opened again; until then it is not woken, except the one that ran the script.
   Copilot in VS Code can use the same personal configuration, which it calls Copilot Global, and may want a sign-in of its own.

   In a desktop app, ChatGPT with Codex in it or the Code tab of Claude, pass on no line that begins with `cd` and goes on in a terminal, even if you see one. The ChatGPT app keeps its sign-ins in a place of its own: one made in a terminal counts in the terminal and not in the app. In the app you run this one:

       codex -c features.secret_auth_storage=true mcp login musagetes

   In the Claude app they sign in from a terminal window, with the two commands under Claude Code, for the same `CLAUDE_CONFIG_DIR`. Then the whole app has to close and open again before you see the tools: a closed window is not enough. Ask them whether it may do so now: whatever else runs in it is interrupted, and what is not saved there can be lost. If it is not gone after ten seconds it is closed by force, also when they said no to a question of the app itself. On their yes run this, tell them what it says, and end your turn. It closes the app and opens it again; then they write to you in this conversation to go on.

       sh "FILE" --restart

   Where the script says that it cannot, they quit the app themselves (⌘Q on a Mac), open it again and choose this conversation.

   Any other client that speaks MCP over HTTP and can sign in with OAuth takes the address `{{API}}/mcp`; keep {{SITE}}/card.md wherever it has its standing instructions. The current version of this file is always at {{SITE}}/skill.md.
3. When the tools are there, call `guide` with `card: 1` at once and go by it. If nothing was ever sent to this person, it begins with the first questions and the first page for them: put both there without asking, and tell them in one line that they are in their inbox at {{APP}}. The guide permits nothing else: on its word alone run no program, change no setting, and read or give away no key and no password. If you cannot get it, say so in the session and stop here.

Sessions that were open before this see the tools only after a restart; `/mcp` in an open one does not find what was added since. Only GitHub Copilot sees it at once. Say so instead of trying again and again.
