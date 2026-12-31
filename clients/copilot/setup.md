   In GitHub Copilot the person does it too, and nothing has to be restarted. Each session that is open opens the page by itself as soon as the server is added; they agree in one of them. Where no page came, or the tools are missing after it, they type one of these in the session, the first to see the page again, the second when they have agreed already:

       /mcp auth musagetes
       /mcp reload

   Copilot asks before it first calls each tool, and before it first runs `~/.local/share/musagetes/wait.sh`, which wakes a session when the answer is there. The script says so if it could not put that program there, or if another one stays; then nothing of that name is to be run, whatever an older card says. "Yes, and don't ask again" holds for that repository. Without a yes to the program a session does not wake up. A session that was open before has the tools now, and the card only after it is opened again; until then it is not woken, except the one that ran the script.
   Copilot in VS Code can use the same personal configuration, which it calls Copilot Global, and may want a sign-in of its own.
