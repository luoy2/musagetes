#!/bin/sh
# Connects every Claude Code, every Codex and every GitHub Copilot on this computer to Musagetes, each with its own commands. Claude Code and Codex get three things:
#   the MCP server; a card as a skill, which leads to the guide that the service gives; a small plugin, which says once at the start of a session when something here is not connected.
#   In Codex the plugin also wakes a session when the answer is there: Claude Code does that by itself.
#   In Claude Code the plugin does one thing more: when the person has not written in a session for five minutes, a question that would open in the terminal goes to their Musagetes inbox instead.
#   GitHub Copilot gets the server, the card, and ~/.local/share/musagetes/wait.sh: a small program that the agent begins, and that wakes a session when the answer is there.
# With --skills it also installs the plugin musagetes-skills: three skills and a report style, text and scripts that an agent runs only on purpose. With --only it does not, and either answer is remembered, so that the person is asked once.
# What is there already stays as it is. No browser is opened and nobody is signed in; only a session of GitHub Copilot that is open sees the server at once, and opens the page to sign in by itself. The line that begins with Musagetes: says what was done: pass it on to the person.
# Below it stands, for the session of an agent that this runs in, the one line that the person pastes into the terminal to sign in and to go on in it.
# With --restart it does one thing only: the desktop app of ChatGPT or Claude in which this session runs is closed and opened again, for before that it does not see what was added. Whatever else runs in it is interrupted, so the person is asked first.
# What a client has, it is asked itself; where its answer is not plain, nothing is changed there and that line says so.
# All of it is one function that the last line begins: of a download that broke off, nothing runs.
option=${1:-}; [ $# -lt 2 ] || option="$*"
main() {
mcp='{{API}}/mcp'; guide='{{SITE}}/skill.md'; card='{{SITE}}/card.md'; plugins=${MUSAGETES_PLUGINS:-sino-aesthetics/musagetes}; patience=${MUSAGETES_PATIENCE:-60}; was=; [ -n "${MUSAGETES_PLUGINS:-}" ] || was=luoy2/musagetes          # the name of the same repository until December 2026, which a list from then still has
stop() { printf 'Musagetes: %s Nothing was changed.\n' "$1"; exit 1; }
for a in "$mcp" "$guide"; do case $a in http://[!{]*/*|https://[!{]*/*) ;; *) stop "\"$a\" is no address, so this script was never filled in." ;; esac; done
[ -d "${HOME:-}" ] || stop "there is no home folder to look in."
me=; here=$(pwd -P); claude_at=${CLAUDE_CONFIG_DIR:-}; codex_at=${CODEX_HOME:-$HOME/.codex}          # me: the client in whose shell this runs, by the number it gives its session. Two numbers: one was started out of the other, and nobody can tell which
case ${CLAUDE_CODE_SESSION_ID:+claude}${CODEX_THREAD_ID:+codex} in claude) me=claude; id=$CLAUDE_CODE_SESSION_ID ;; codex) me=codex; id=$CODEX_THREAD_ID ;; esac; case ${id:=x}$here in *[[:cntrl:]]*) me= ;; esac; case $id in *[!0-9a-f-]*) me= ;; esac
cd / || exit; t=$(mktemp -d) || exit; trap 'rm -rf "$t"' EXIT; GIT_TERMINAL_PROMPT=0; export GIT_TERMINAL_PROMPT
case $option in ''|--skills|--only|--restart) ;; *) stop "\"$option\" is no option: --skills, --only, --restart, or none." ;; esac
app=; store=; case "$me|${CODEX_INTERNAL_ORIGINATOR_OVERRIDE:-}|${CLAUDE_CODE_ENTRYPOINT:-}" in          # the desktop app this session runs in, by the mark that each leaves for its programs. With the marks of both, or the numbers of both, one runs inside the other: then it is none, and nothing is closed
  'codex|Codex Desktop|') app=ChatGPT; bundle=com.openai.codex; link=codex://threads/$id; store='-c features.secret_auth_storage=true ' ;;          # store: where this app keeps its sign-ins. One made without it lies in the keychain, where the app does not look
  'claude||claude-desktop') app=Claude; bundle=com.anthropic.claudefordesktop; link= ;; esac
if [ "$option" = --restart ]; then
  by_hand="The person quits the whole app (Cmd-Q on a Mac, a closed window is not enough) and opens it again."
  [ -n "$app" ] || stop "this session does not run in the desktop app of ChatGPT or Claude, or it cannot be told from here. $by_hand"
  # A helper in a session of its own, for it has to outlive the app. It asks the system for the app, never for a number of a process that somebody else may have by now, holds on to that one, says so in $t/ready, and does nothing unless it finds $t/go five seconds later.
  # First kindly, after ten seconds by force; when that does not help either, it is left alone and not opened
  end='function run(a) { ObjC.import("AppKit"); var all = $.NSRunningApplication.runningApplicationsWithBundleIdentifier(a[0]); if (all.count != 1) throw new Error("not one, but " + all.count);
    var x = all.objectAtIndex(0), at = x.bundleURL.path.js, wait = function (s) { for (var i = 0; i < s * 5 && !x.terminated; i++) $.NSRunLoop.currentRunLoop.runUntilDate($.NSDate.dateWithTimeIntervalSinceNow(0.2)); return x.terminated; };
    $(at).writeToFileAtomicallyEncodingError(a[1] + "/ready", true, $.NSUTF8StringEncoding, null); if (wait(5)) throw new Error("it went by itself"); if (!$.NSFileManager.defaultManager.fileExistsAtPath(a[1] + "/go")) throw new Error("nobody said go");
    x.terminate; if (!wait(10)) { x.forceTerminate; if (!wait(10)) throw new Error("it stays"); } return at; }'
  perl -MPOSIX -e 'setsid() > 0 or exit 1; exec @ARGV' sh -c 'at=$(osascript -l JavaScript -e "$1" "$2" "$4") && sleep 1 && open -a "$at" ${3:+"$3"}; rm -rf "$4"' x "$end" "$bundle" "$link" "$t" </dev/null >/dev/null 2>&1 &
  i=0; while [ ! -s "$t/ready" ] && [ "$i" -lt 15 ]; do sleep 0.2; i=$((i + 1)); done; { [ -s "$t/ready" ] && : >"$t/go"; } || stop "$app cannot be closed from here. $by_hand"
  trap - EXIT; echo "Musagetes: $app closes in a few seconds and opens again. Tell the person: if that has not happened after a minute, quit it and open it by hand; then write to you in this conversation to go on. End your turn now."; exit 0
fi
real() { [ ! -L "${answer%/*}" ] && [ ! -L "$answer" ] && [ -f "$answer" ]; }          # the answer is a plain file of ours: a link may lead to a file of somebody else
answer=${XDG_CONFIG_HOME:-$HOME/.config}/musagetes/skills; said=; if real; then said=$(cat "$answer" 2>/dev/null); case $said in yes|no) ;; *) said= ;; esac; fi          # yes or no, and nothing else counts
had=; new=; own=; sign=; note=; trust=; kit=; kept=; ours=; line=; live=; wakes=; can=; seen=:
short() { case $1 in "$HOME"/*) printf '~%s' "${1#"$HOME"}" ;; *) printf %s "$1" ;; esac; }
typed() { case $1 in *[!A-Za-z0-9_./-]*) printf "'%s'" "$(printf %s "$1" | sed "s/'/'\\\\''/g")" ;; *) short "$1" ;; esac; }          # as it is typed in a shell
add() { eval "x=\$$1"; eval "$1=\${x:+\$x$3}\$2"; }                                     # add LIST WHAT BETWEEN
same() { [ "$(cd "$1" 2>/dev/null && pwd -P)" = "$(cd "$2" 2>/dev/null && pwd -P)" ]; }
flat() { printf %s "$1" | LC_ALL=C tr -cs 'A-Za-z0-9' -; }
began() {                                                                             # the folder in which this session of Claude Code was begun, for only there it is opened again: Claude Code names a folder after it, and the shell stands in it or below
  for f in "${claude_at:-$HOME/.claude}/projects"/*/"$id.jsonl"; do [ -f "$f" ] || continue; k=$(flat "$(basename "$(dirname "$f")")"); d=$here; while [ "$(flat "$d")" != "$k" ]; do [ "$d" != / ] || return; d=$(dirname "$d"); done; printf %s "$d"; return; done
}
on='"Musagetes is connected. Go on with the setup."'
once() { p=$(cd "$1" 2>/dev/null && pwd -P) || return 1; case $seen in *":$2$p:"*) return 1 ;; esac; seen="$seen$2$p:"; }
limit() {                                                                             # limit COMMAND…: its words go to $t/o, and it is ended when it takes too long. macOS has no `timeout`
  "$@" </dev/null >"$t/o" 2>&1 & c=$!; i=0
  while kill -0 "$c" 2>/dev/null; do [ "$i" -lt $((patience * 5)) ] || { kill "$c"; sleep 1; kill -9 "$c"; wait "$c"; echo "it took longer than $patience seconds and was stopped; how far it came was not checked, so please look" >"$t/o"; return 124; } 2>/dev/null; sleep 0.2; i=$((i + 1)); done; wait "$c"
}
keep() {                                                                              # keep yes or no: a new file is put in the place of the old one, never through a link
  g=; { mkdir -p "${answer%/*}" && [ ! -L "${answer%/*}" ] && { [ ! -e "$answer" ] && [ ! -L "$answer" ] || real; } && g=$(mktemp "${answer%/*}/.skills.XXXXXX") && printf '%s\n' "$1" >"$g" && mv -f "$g" "$answer"; } 2>/dev/null || { [ -z "$g" ] || rm -f "$g"; return 1; }
}
why() { grep -v '^ *$' "$t/o" | tail -n 1 | cut -c 1-200; }
out() { add note "$n: $1" "; "; tell; exit; }                                             # nothing more is done for this one
plugin() { awk -v w="\"$1@musagetes\"" '/^ *"(id|pluginId)": / { on = index($0, w) } on && /^ *"enabled": / { print ($0 ~ /true/) ? "on" : "off"; exit }' "$t/o"; }          # on, off or nothing, from the client's own list
mine() {                                                                              # mine FILE CLIENT: is there the plugin of a Musagetes on this computer? Then nothing is added
  file=$1; case $(plugin musagetes) in on) ours=1; add own "$n" ", "; skills "$2"; tell; exit ;; '') ! grep -qs 'musagetes@musagetes' "$1" || out "its settings name the plugin of a Musagetes on this computer, but it does not list it; nothing was changed" ;; esac
}
skills() {                                                                            # skills CLIENT: on --skills, or where a client is new and the person said yes before. There already, or switched off: both stay
  can=1; case $three in off) [ "$option" != --skills ] || add note "$n has the three skills switched off, and they stay so" "; " ;; esac
  [ -z "$three" ] || { add kept "$n" ", "; return; }
  [ "$option" = --skills ] || { [ -z "$option" ] && [ "$said" = yes ] && [ "${2:-}" = new ]; } || return 0
  put "$1" musagetes-skills; w=$(why); limit "$1" plugin list --json
  if [ -n "$(plugin musagetes-skills)" ]; then add kit "$n" ", "; else add note "$n is without the three skills: $w" "; "; fi
}
taken='the name musagetes already leads somewhere else there; it stays, and this one was not added'
from() {                                                                              # from CLIENT: does the list of plugins called musagetes lead to ours there? It is added only where the client says that it has none of this name: Claude Code would put ours in the place of another
  limit "$1" plugin marketplace list --json || return
  case $(at=$plugins was=$was awk 'NR == 1 { first = $0 } NF { last = $0 } /"musagetes"/ { named = 1 } /^ *"marketplaces": \[/ { codex = 1 } /^ *"name": / { on = /: "musagetes",?$/ }
    on && /^ *"(repo|path|url|source)": / { v = $0; sub(/^ *"[a-z]*": "/, "", v); sub(/",?$/, "", v); for (n in ENVIRON) if ((n == "at" || n == "was") && ENVIRON[n] != "" && (v == ENVIRON[n] || v == "https://github.com/" ENVIRON[n] ".git")) ours = 1 }
    END { whole = first == "[]" && NR == 1 || first == "[" && last == "]" || first == "{" && last == "}" && codex; print !whole ? "" : ours ? "ours" : named ? "other" : "none" }' "$t/o") in
    ours) ;; none) limit "$1" plugin marketplace add "$plugins" ;; other) echo "$taken" >"$t/o"; return 1 ;; *) echo "its list of marketplaces could not be read" >"$t/o"; return 1 ;; esac
}
put() {                                                                               # put CLIENT PLUGIN: only from ours, or from the folder that the plugin of a Musagetes on this computer came from. An older copy of the list is fetched anew once
  ! grep -qs "$2@musagetes" "$file" || { echo "its settings name it, but its list does not show it; nothing was changed" >"$t/o"; return 1; }          # perhaps switched off
  [ -n "$ours" ] || from "$1" || return
  "${1}_put" "$2"
}
lay() { g=; { mkdir -p "${1%/*}" && g=$(mktemp "${1%/*}/.new.XXXXXX") && cat >"$g" && chmod "$2" "$g" && mv -f "$g" "$1"; } 2>/dev/null || { [ -z "$g" ] || rm -f "$g"; return 1; }; }          # lay FILE MODE: what comes in is put in the place of the old one, in one step
skill() {                                                                             # skill FOLDER [LINE]: the card, with a line more for this client. Only into a real folder, never through a link into somebody's repository
  if [ -L "$1" ] || [ -L "$1/musagetes" ] || [ -L "$1/musagetes/SKILL.md" ]; then add note "$(short "$1") is a link, so the guide was not put there" "; "; return; fi
  [ -s "$t/skill" ] || { curl -fsS -m 20 "$card" -o "$t/guide.part" 2>/dev/null && mv "$t/guide.part" "$t/skill"; }; [ "$(head -n 1 "$t/skill" 2>/dev/null)" = --- ] || { add note "the guide could not be fetched from $card" "; "; return; }
  if [ -e "$1/musagetes/SKILL.md" ] && ! grep -qF "$guide" "$1/musagetes/SKILL.md"; then add note "$(short "$1/musagetes") holds another guide, which stays" "; "; return; fi
  { cat "$t/skill" && { [ -z "${2:-}" ] || printf '%s\n' "$2"; }; } >"$t/card" 2>/dev/null && lay "$1/musagetes/SKILL.md" 644 <"$t/card" || add note "the guide could not be written into $(short "$1")" "; "
}
# each client is looked at in a shell of its own; tell hands the lists back, take fetches them
tell() { for l in had new own sign note trust kit kept line app live wakes can; do eval "printf '%s\n' \"\$$l\"" | tr -d '\000-\011\013-\037' | tr '\n' ' ' | sed 's/ $//' >"$t/list.$l"; done; }
take() { for l in had new own sign note trust kit kept line app live wakes can; do eval "$l=\$(cat \"\$t/list.$l\")"; done; }

# Claude Code: a folder is one of its own when it holds .claude.json. The usual one keeps that file beside it, and is meant when CLAUDE_CONFIG_DIR is not set.
claude_put() { limit claude plugin install "$1@musagetes" --scope user || { limit claude plugin marketplace update musagetes && limit claude plugin install "$1@musagetes" --scope user; }; }
claude_in() (                                                                         # claude_in FOLDER, or nothing for the usual one
  d=${1:-$HOME/.claude}; n="Claude Code ($(short "$d"))"
  if [ -n "$1" ]; then h="CLAUDE_CONFIG_DIR=$(typed "$1") "; CLAUDE_CONFIG_DIR=$1; export CLAUDE_CONFIG_DIR; else h=${CLAUDE_CONFIG_DIR:+env -u CLAUDE_CONFIG_DIR }; unset CLAUDE_CONFIG_DIR; fi
  leads() { grep -qxF "  URL: $mcp" "$t/o"; }
  limit claude plugin list --json || out "$(why)"; [ "$(head -c 1 "$t/o")" = '[' ] || out "its list of plugins could not be read; nothing was changed"
  three=$(plugin musagetes-skills); mine "$d/settings.json" claude; small=$(plugin musagetes-connect); first=
  if limit claude mcp get musagetes; then leads || out "$taken"; add had "$n" ", "
  elif ! grep -q 'No MCP server named' "$t/o"; then out "$(why)"
  elif limit claude mcp add --transport http --scope user musagetes "$mcp" && limit claude mcp get musagetes && leads; then first=new; add new "$n" ", "; add sign "$n: ${h}claude mcp login musagetes" "; "
  else out "$(why)"; fi
  if [ "$me" = claude ] && { [ -z "$1$claude_at" ] || { [ -n "$1" ] && [ -n "$claude_at" ] && same "$1" "$claude_at"; }; } && grep -q 'Needs authentication' "$t/o" && d_=$(began) && [ -n "$d_" ]; then line="cd $(typed "$d_") && ${h}claude mcp login musagetes && ${h}claude --resume $id $on"; fi
  if [ -z "$small" ]; then                                                            # there already, or switched off by the person: both stay
    put claude musagetes-connect; w=$(why); limit claude plugin list --json; [ -n "$(plugin musagetes-connect)" ] || add note "$n is without the small plugin: $w" "; "
  fi
  skills claude "$first"; skill "$d/skills"; tell
)
if command -v claude >/dev/null; then
  { [ -d "$HOME/.claude" ] || [ -f "$HOME/.claude.json" ]; } && { claude_in ""; take; }
  for f in ${CLAUDE_CONFIG_DIR:+"$CLAUDE_CONFIG_DIR/.claude.json"} ${CLAUDE_CONFIG_DIR:+"$(dirname "$CLAUDE_CONFIG_DIR")"/*/.claude.json} "$HOME"/.claude*/.claude.json "$HOME"/.claude*/*/.claude.json; do [ -f "$f" ] && once "$(dirname "$f")" c && { claude_in "$(dirname "$f")"; take; }; done
fi

# Codex: the usual folder, the one CODEX_HOME names, and others only with the marks that Codex leaves in its own: many programs have a config.toml. Adding a name twice would overwrite the first without a word, so it is added only where Codex itself says that there is none.
codex_put() { limit codex plugin add "$1@musagetes" || { limit codex plugin marketplace upgrade musagetes && limit codex plugin add "$1@musagetes"; }; }
marked() { [ -f "$1/config.toml" ] && [ -f "$1/installation_id" ] && [ -d "$1/sessions" ]; }
codex_in() (
  d=$1; n="Codex ($(short "$d"))"; at=; [ "$app" != ChatGPT ] || ! same "$d" "$codex_at" || at=$store; h="CODEX_HOME=$(typed "$d") "; [ "$d" != "$HOME/.codex" ] || { h=; [ "${CODEX_HOME:-$d}" = "$d" ] || h="env -u CODEX_HOME "; }; CODEX_HOME=$d; export CODEX_HOME
  leads() { grep -qE "^ *\"url\": " "$t/o" && grep -qF "\"url\": \"$mcp\"" "$t/o"; }
  limit codex plugin list --json || out "$(why)"; grep -q '^ *"installed": \[' "$t/o" || out "its list of plugins could not be read; nothing was changed"
  three=$(plugin musagetes-skills); mine "$d/config.toml" codex; small=$(plugin musagetes-connect-codex); first=
  if limit codex mcp get musagetes --json; then leads || out "$taken"; ! grep -q '^ *"enabled": false' "$t/o" || out "musagetes is switched off there, and stays so"; add had "$n" ", "
  elif ! grep -qi 'no mcp server named' "$t/o"; then out "$(why)"
  elif limit codex -c 'mcp_oauth_credentials_store="disabled"' mcp add musagetes --url "$mcp" && limit codex mcp get musagetes --json && leads; then first=new; add new "$n" ", "; [ -n "$at" ] || add sign "$n: ${h}codex mcp login musagetes" "; "          # "disabled" is for this one call: without it Codex opens the browser and waits
  else out "$(why)"; fi
  if [ "$me" = codex ] && same "$d" "$codex_at"; then
    is=; ! limit codex $at mcp list --json || is=$(awk '/^    "name": / { on = /"musagetes"/ } on && /^    "auth_status": / { gsub(/.*: "|",?$/, ""); print; exit }' "$t/o")          # of ours alone, by its place in the list: a server can have a setting called name. Codex also says unknown, and ends well
    case $is in not_logged_in) line="cd $(typed "$here") && ${h}codex resume $id $on"; [ -z "$at" ] || add sign "$n: ${h}codex ${at}mcp login musagetes" "; " ;; o_auth|bearer_token) ;;
      *) [ -z "$at" ] || { app=unseen; add note "$n: whether the app is signed in could not be seen${is:+ ($is)}. Run this script again before anybody signs in or closes the app" "; "; } ;; esac
  fi
  if [ -z "$small" ]; then
    put codex musagetes-connect-codex; w=$(why); limit codex plugin list --json; if [ -n "$(plugin musagetes-connect-codex)" ]; then trust=1; else add note "$n is without the small plugin: $w" "; "; fi
  fi
  skills codex "$first"; skill "$HOME/.agents/skills"; tell
)
if command -v codex >/dev/null; then
  for d in "$HOME/.codex" ${CODEX_HOME:+"$CODEX_HOME"}; do [ -d "$d" ] && once "$d" x && { codex_in "$d"; take; }; done
  for d in ${CODEX_HOME:+"$(dirname "$CODEX_HOME")"/*} "$HOME"/.codex*; do marked "$d" && once "$d" x && { codex_in "$d"; take; }; done
fi

# GitHub Copilot: the usual folder, the one COPILOT_HOME names, and others only with the marks that Copilot leaves in its own. It takes neither the small plugin nor the three skills.
# Its sessions are woken by a program that the agent begins (clients/copilot/wait.sh). Copilot reads the card in ~/.agents only where COPILOT_HOME names no other folder, so it has one of its own, which also names that program.
copilot_in() (
  d=$1; n="GitHub Copilot ($(short "$d"))"; COPILOT_HOME=$d; COPILOT_AUTO_UPDATE=false; export COPILOT_HOME COPILOT_AUTO_UPDATE
  leads() { grep -qF "\"url\": \"$mcp\"" "$t/o"; }
  if limit copilot mcp get musagetes --json; then leads || out "$taken"; ! grep -q '^ *"enabled": false' "$t/o" || out "musagetes is switched off there, and stays so"; add had "$n" ", "
  elif ! grep -q 'Server "musagetes" not found' "$t/o"; then out "$(why)"
  elif limit copilot mcp add --transport http musagetes "$mcp" && limit copilot mcp get musagetes --json && leads; then add new "$n" ", "; add live "$n" ", "; add sign "$n: /mcp auth musagetes, typed in a session of it" "; "
  else out "$(why)"; fi
  wake=; [ -e "$HOME/.local/share/musagetes/wait.sh" ] && bare= || bare=1; ! waiter || { [ -z "$live$bare" ] || wakes=1; wake="- One program you may run for it, in GitHub Copilot: \`~/.local/share/musagetes/wait.sh\` with what a reply of Musagetes gives after it, in the background. The script that connected this computer put it there. It only asks whether an answer is there, and you are woken when it ends."; }; skill "$d/skills" "$wake"; tell
)
waiter() {                                                                            # whether it lies there now, and asks this service
  w=$HOME/.local/share/musagetes; if [ -L "$w" ] || [ -L "$w/wait.sh" ]; then add note "$(short "$w") is a link, so the program that wakes Copilot was not put there" "; "; return 1; fi
  if [ -e "$w/wait.sh" ] && ! grep -qF 'Waits beside a session of GitHub Copilot' "$w/wait.sh"; then add note "$(short "$w/wait.sh") is another program, which stays" "; "; return 1; fi
  if [ -e "$w/wait.sh" ] && ! grep -qF '"{{API}}/waiting/' "$w/wait.sh"; then add note "$(short "$w/wait.sh") waits for another Musagetes, and stays" "; "; return 1; fi
  lay "$w/wait.sh" 755 <<'END' || { add note "the program that wakes Copilot could not be written into $(short "$w")" "; "; return 1; }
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
END
}
if command -v copilot >/dev/null; then
  for d in "$HOME/.copilot" ${COPILOT_HOME:+"$COPILOT_HOME"}; do [ -d "$d" ] && once "$d" g && { copilot_in "$d"; take; }; done
  for d in ${COPILOT_HOME:+"$(dirname "$COPILOT_HOME")"/*} "$HOME"/.copilot*; do [ -f "$d/config.json" ] && [ -d "$d/session-state" ] && once "$d" g && { copilot_in "$d"; take; }; done
fi

[ -n "$had$new$own$note" ] || stop "none of Claude Code, Codex and GitHub Copilot was found on this computer."
say=; case $option in --skills) [ -z "$kit$kept" ] || say=yes ;; --only) say=no ;; esac
[ -z "$say" ] || [ "$say" = "$said" ] || keep "$say" || add note "the answer about the skills could not be written into $(short "$answer"), so it will be asked again" "; "
ask=; [ -n "$option$said$kit$kept" ] || [ -z "$can" ] || ask=1
[ "$option" = --skills ] || kept=
fresh=$new$kit; [ "$new" != "$live" ] || fresh=$kit; [ "$app" != unseen ] || { app=; fresh=; }          # nothing about closing it before that is known
case $sign in *'claude mcp login'*) hand=1 ;; *) hand= ;; esac
printf '%s\n' "Musagetes:${new:+ connected $new.}${had:+ Connected before: $had.}${own:+ Left as it is, with the plugin of a Musagetes on this computer: $own.}${sign:+ Each of these needs one sign-in in the browser: $sign.}${hand:+ The command of Claude Code refuses to run in the shell of an agent: the person restarts Claude Code the way it was started and signs in under /mcp, or runs the command in a terminal window, just as it stands here.}${trust:+ The next start of Codex asks once whether to trust three hooks of musagetes-connect-codex: one reminds, one wakes a session when the answer is there, and one lets a session that was restarted ask again.}${kit:+ The three skills are installed in $kit.}${kept:+ The three skills were there before in $kept.}${ask:+ One question to the person is open, which the guide has word for word: only connect, or also install three skills. After their answer run this script once more, with --skills or with --only.}${fresh:+ Sessions that are open now see it only after a restart. A desktop app has to be quit as a whole for that; a closed window is not enough.}${live:+ Copilot needs no restart: its open sessions see it at once, and each opens the page to sign in by itself. One sign-in is enough; where the tools are missing after it, the person types /mcp reload.}${wakes:+ Copilot asks before it first runs ~/.local/share/musagetes/wait.sh, which lies there now: without that yes a session does not wake up when the answer is there.}${app:+ This session runs in such an app, $app. After the sign-in ask the person whether it may close now and open again: whatever else runs in it is interrupted, it is closed by force if it is not gone after ten seconds, and what is not saved there can be lost. On their yes run this script once more, with --restart.}${note:+ Not done: $note.}"
[ -z "$line" ] || [ -n "$app" ] || printf '%s\n    %s\n' "$([ "$me" = claude ] && printf 'The line for this session, which signs in and goes on, in a terminal:' || printf 'The line for this session, for after the sign-in, in a terminal:')" "$line"
[ -n "$had$new$own" ]
}
main
