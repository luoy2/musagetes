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

{{CLIENTS}}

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
