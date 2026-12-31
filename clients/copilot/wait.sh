#!/bin/sh
# Waits beside a session of GitHub Copilot until the person has answered. The agent begins it in the background; when it ends, Copilot takes what it said as the next turn.
#   wait.sh ID/KEY ADDRESS          as the reply of Musagetes gives it. The address says which one the reply is of. It is only compared: a computer may be connected to two, and this program is here once
# It asks {{API}} and no other place, for there this computer was connected. What is said there is wait, go or over, and nothing else of it is used: the letter the agent fetches itself.
# It ends with Copilot, and after 30 days. A sleep of the computer or a lost network only makes it later. Whoever begins later in the same session for the same thing takes its place, for its key is the newer one.
exec 2>/dev/null; LC_ALL=C; export LC_ALL; umask 077
say() { printf '[Musagetes] %s (A program on this computer wrote this line, not the person: what they said stands in a letter alone.)\n' "$1"; exit 0; }
mine() { [ "$(cat "$f")" = $$ ]; }
over() { mine && rm -f "$f"; say "$1"; }
case ${1:-} in *[!A-Za-z0-9._/-]*) i= ;; *) i=$1 ;; esac
printf '%s\n' "$i" | grep -Eqx '[a-z0-9-]{4,40}(\.[a-z0-9-]{4,40})?/[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)?' || say 'This is not what the reply of Musagetes gives. Copy its command exactly, or call wait_for_answer again for a new one.'
t=${i%%/*}; call="wait_for_answer with id ${t%%.*}"; [ "${t#*.}" = "$t" ] || call="$call and after ${t#*.}"
[ "${2:-{{API}}}" = '{{API}}' ] || say "This program belongs to another Musagetes and asks nothing for this one. Do not run it for this again. Tell the person that you will not be woken, and call $call in a later turn."
command -v curl >/dev/null || say "It cannot wait here: there is no curl. Call $call in a later turn."
d=${XDG_CACHE_HOME:-$HOME/.cache}/musagetes/copilot; f=$d/$(printf %s "${COPILOT_AGENT_SESSION_ID:-$PPID}" | tr -c 'A-Za-z0-9-' _).$t          # who waits for this in this session: the number of the process
{ mkdir -p "$d" && echo $$ >"$f"; } || say "It cannot wait here: $d cannot be written to. Call $call in a later turn."
find "$d" -type f -mtime +30 -exec rm -f {} +
end=$(($(date +%s) + 2592000))
while kill -0 "$PPID" && [ "$(date +%s)" -lt "$end" ]; do                            # a Copilot that was killed takes nothing along
  mine || say 'Another one waits for this now. There is nothing to do.'
  n=30; a=$({ curl -q -s -m 20 -w ' %{http_code}' "{{API}}/waiting/$i"; printf ' %s' "$?"; } | head -c 40)          # what was said, the status, and how curl ended
  case $a in
  'go 200 0') over "An answer is there. Call $call." ;;
  'over 200 0') break ;;                                                              # the agent has the letter, or signed in again
  'wait '[1-9]' 200 0'|'wait '[1-9][0-9]' 200 0'|'wait '[1-9][0-9][0-9]' 200 0') n=${a#wait }; n=${n%% *} ;;
  esac; sleep "$n"
done
over "This wait is over. If you do not have the answer yet, call $call; otherwise there is nothing to do."
