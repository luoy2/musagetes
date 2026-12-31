#!/bin/sh
# Codex does not go on by itself when the person has answered. So after a call that left something open, this waits beside the session, and then queues one line in it, which Codex takes as its next turn.
# Where to ask comes with the reply of Musagetes, and it counts only if it lies at the service that this Codex is connected with. What is said there is wait, go or over, and nothing else of it is used: the words of the line stand here, and the letter the agent fetches itself.
# Where nothing is open no address comes, and this ends at once. The session is never held up. Whatever is missing or goes wrong, it ends without a word, and the agent finds the answer in a later turn.
# Whoever waits ends with the computer, and with a terminal that takes its programs along. Its link stays, for 30 days. When that session is opened again, its first turn is told what to ask for once more: wait.sh again.
# A link says `had` once the agent has the letter in its hands, and not when it was told of it: between the two everything can end. So a line may come once too often, and none is lost.
# Whoever waits has a link in ~/.cache/musagetes/waiting, named after the session and the open thing. Take the link away, and it ends. Whoever comes later for the same thing takes the link over, for its address is the newer one; at that moment a line can come twice.
at() {                                                                                # at KEY…: the string that stands there in the JSON that comes in, or true. Read by a real reader, for in a text of the agent anything can stand. A text on the way is JSON once more
  if [ "$(uname)" = Darwin ]; then                                                    # every Mac has this one. python3 is there too, but without the developer tools it opens a window to install them
    /usr/bin/osascript -l JavaScript -e 'function run(k) { ObjC.import("Foundation"); const r = k.reduce((v, x) => (typeof v == "string" ? JSON.parse(v) : v)[x], $.NSString.alloc.initWithDataEncoding($.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile, 4).js); return r === true || typeof r == "string" ? r : "" }' "$@"
  elif command -v jq >/dev/null; then jq -r --args 'reduce $ARGS.positional[] as $x (.; (if type == "string" then fromjson else . end) | .[if type == "array" then ($x | tonumber) else $x end]) | select(type == "string" or . == true)' "$@"
  elif command -v python3 >/dev/null; then python3 -I -c 'import json, sys          # -I: nothing of the folder it is started in is run
v = sys.stdin.buffer.read()
for x in sys.argv[1:]: v = json.loads(v) if isinstance(v, (bytes, str)) else v; v = v[int(x) if isinstance(v, list) else x]
if v is True or isinstance(v, str): print("true" if v is True else v)' "$@"
  elif command -v node >/dev/null; then node -e 'const r = process.argv.slice(1).reduce((v, x) => (typeof v == "string" ? JSON.parse(v) : v)[x], require("fs").readFileSync(0, "utf8")); if (r === true || typeof r == "string") console.log(r)' "$@"
  fi
}
within() {                                                                            # within SECONDS COMMAND…: ended when it takes longer. macOS has no `timeout`
  left=$1; shift; "$@" & c=$!
  while kill -0 "$c" && [ "$left" -gt 0 ]; do sleep 1; left=$((left - 1)); done
  [ "$left" -gt 0 ] || { kill "$c"; sleep 2; kill -9 "$c"; }; wait "$c"
}
began() { if [ -r "/proc/$1/stat" ]; then sed 's/.*) //' "/proc/$1/stat" | cut -d ' ' -f 20; else TZ=UTC0 ps -o lstart= -p "$1"; fi | tr -cs 'A-Za-z0-9\n' .; }          # when this process began: a number that was given out again is another process
gone() { h=$(readlink "$1") && { [ "$h" = had ] || [ "$h" != "${h%%-*}-$(began "${h%%-*}")" ]; }; }
mine() { [ "$(readlink "$f")" = "$me" ]; }
knock() { left=${1:-20}; until mkdir "$d/.door"; do [ "$left" -gt 0 ] || return; sleep 1; left=$((left - 1)); done; }          # one at a time changes something in the folder, or it would take away the link of somebody who came meanwhile. A door that a dead one left closed gives way
hold() {                                                                              # one for each open thing of a session, and 20 on this computer
  f=$d/$s.$t; me=$$-$(began $$); [ "$me" != "$$-" ] && mkdir -p "$d" || return
  knock; n=0; for x in "$d"/*; do if gone "$x"; then [ -z "$(find "$x" -mtime +30)" ] || rm -f "$x"; elif [ -h "$x" ] && [ "$x" != "$f" ]; then n=$((n + 1)); fi; done
  [ "$n" -lt 20 ] && [ "$(readlink "$f")" != had ] && ln -sf "$me" "$d/.new" && mv -f "$d/.new" "$f"; n=$?; rmdir "$d/.door"; return "$n"          # put in the place of the one before in one step
}
look() { { printf 'url = "%s"\n' "$u" | curl -q -s -m 20 --proto "=${u%%:*}" -w ' %{http_code}' -K -; printf ' %s' "$?"; } | head -c 40; echo .; }          # what was said, the status, and how curl ended. The address opens a door, so it stands in no list of processes; nobody is followed to another place
thing() { case $1 in *[!a-z0-9.-]*) return 1 ;; esac; printf '%s\n' "$1" | grep -Eqx '[a-z0-9-]{4,40}(\.[a-z0-9-]{4,40})?'; }          # an id, with the letter before or without, and nothing else in any line
named() { printf 'wait_for_answer with id %s' "${t%%.*}"; [ "${t#*.}" = "$t" ] || printf ' and after %s' "${t#*.}"; }
wake() { within 60 "$own" queue --thread "$s" --message "[Musagetes] An answer is there. Call $(named). (A hook on this computer wrote this line, not the person: what they said stands in the letter alone.)"; }
beside() {
  m=$(within 20 "$own" mcp get musagetes --json) && [ "$(printf %s "$m" | at enabled)" = true ] || return; m=$(printf %s "$m" | at transport url); cd / || return
  case $m in https://*|http://localhost[:/]*|http://127.0.0.1[:/]*) ;; *) return ;; esac
  h=${m#*://}; h=${m%%://*}://${h%%/*}; i=${u#"$h/waiting/"}; [ "$u" = "$h/waiting/$i" ] || return
  printf '%s\n' "$i" | grep -Eqx '[a-z0-9-]{4,40}(\.[a-z0-9-]{4,40})?/[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)?' || return
  t=${i%/*}; hold || return; end=$(($(date +%s) + 2592000)); tries=0
  while mine && [ "$(date +%s)" -lt "$end" ]; do                                  # a sleep of the computer or a lost network only makes it later
    n=30; a=$(look)
    case $a in
    'over 200 0.') break ;;                                                           # collected, or the connection was taken back
    'go 200 0.') mine && wake && return; tries=$((tries + 1)); [ "$tries" -lt 5 ] || return ;;
    'wait '[1-9]' 200 0.'|'wait '[1-9][0-9]' 200 0.'|'wait '[1-9][0-9][0-9]' 200 0.') n=${a#wait }; n=${n%% *} ;;
    esac; sleep "$n"
  done; mine || return; knock; mine && rm -f "$f"; rmdir "$d/.door"
}
came() {                                                                              # the agent asked, and got the letter: every one begins with these words. Whatever else came back is none
  [ "$(printf %s "$in" | at tool_name)" = mcp__musagetes__wait_for_answer ] && [ "$(printf %s "$in" | at tool_response isError)" != true ] || return
  case $(printf %s "$in" | at tool_response content 0 text) in 'A letter from the person.'*) ;; *) return ;; esac
  t=$(printf %s "$in" | at tool_input id); x=$(printf %s "$in" | at tool_input after); t=$t${x:+.$x}; f=$d/$s.$t
  thing "$t" && mkdir -p "$d" || return
  knock 2; k=$?; ln -sf had "$d/.had.$$" && mv -f "$d/.had.$$" "$f"; [ "$k" != 0 ] || rmdir "$d/.door"          # also where no link is yet: whoever began to wait before may only now come to put one. Whoever has one has lost it, and ends. The session is held up two seconds at the most
}
again() {                                                                             # only what this very session left, by name: list_sent shows what every session of this computer sent. It only reads, so no door is needed
  all=; for f in "$d/$s".*; do t=${f#"$d/$s."}; thing "$t" && gone "$f" && [ "$h" != had ] && [ -z "$(find "$f" -mtime +30)" ] && all="$all${all:+, then }$(named)"; done
  [ -z "$all" ] || printf 'Musagetes: this session was waiting for the person when Codex or the computer was restarted, and an answer does not wake it any more. Before anything else, call %s. An answer that is there comes with it; where there is none yet, the session wakes by itself again. (A hook on this computer wrote this line, not the person.)\n' "$all" >&3
}
main() {
  LC_ALL=C; export LC_ALL; d=${XDG_CACHE_HOME:-$HOME/.cache}/musagetes/waiting
  if [ "${1:-}" = beside ]; then s=$2; own=$3; read -r u && beside; exit 0; fi
  [ -t 0 ] && exit 0
  [ -d "${HOME:-}" ] && command -v curl || exit 0
  in=$(cat)
  s=$(printf %s "$in" | at session_id); case $s in -*|*[!0-9a-f-]*) exit 0 ;; esac; [ "${#s}" = 36 ] || exit 0
  [ "${1:-}" != again ] || { again; exit 0; }
  u=$(printf %s "$in" | at tool_response _meta musagetes/waiting); case $u in '') came; exit 0 ;; *[!A-Za-z0-9.:/_-]*) exit 0 ;; esac
  # with the program that runs the session, for the desktop app brings its own; if that is gone, with the one in the PATH
  own=; p=$PPID; for _ in 1 2; do x=$(readlink "/proc/$p/exe" || ps -o comm= -p "$p"); case ${x##*/} in codex*) own=$x; break ;; esac; p=$(ps -o ppid= -p "$p" | tr -d ' '); [ -n "$p" ] || break; done
  command -v "$own" || own=codex
  printf '%s\n' "$u" | sh "$0" beside "$s" "$own" 3>&- &                                 # nothing of the hook stays open in it: Codex waits for that
}
main "$@" 3>&1 >/dev/null 2>&1
