#!/bin/sh
# Is the person here? No agent client says so, so we remember when they last wrote in this session. Only the time is kept, on this computer.
# said: they just did. ask: a question is about to open in the terminal; after five minutes without a word from them it goes to the inbox instead. Not known counts as away.
[ -t 0 ] && exit 0
in=$(cat); id=$(printf %s "$in" | tr -d '\n' | sed -n 's/.*"session_id"[: ]*"\([A-Za-z0-9-]*\)".*/\1/p' | head -c 80); [ -n "$id" ] || exit 0
d="${XDG_CACHE_HOME:-$HOME/.cache}/musagetes/here"; now=$(date +%s)
if [ "$1" = said ]; then
  # a line that the program itself puts in, when something in the background has ended, is not the person
  case $in in *'<task-notification>'*|*'[SYSTEM NOTIFICATION'*) exit 0 ;; esac
  mkdir -p "$d" && printf %s "$now" >"$d/$id"; find "$d" -type f -mtime +7 -exec rm -f {} + 2>/dev/null; exit 0
fi
last=$(cat "$d/$id" 2>/dev/null); case $last in ''|*[!0-9]*) last=0 ;; esac
[ $((now - last)) -le "${MUSAGETES_AWAY:-300}" ] && exit 0
printf '%s\n' '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"The person has not written here for a while and will not see this question. Ask it with ask_person of Musagetes: all questions of this topic in one call, then go on with other work or end your turn. If Musagetes is not connected in this session, write the question as your last message and end your turn."}}'
