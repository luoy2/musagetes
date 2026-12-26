#!/bin/sh
# Connects every Claude Code and every Codex on this computer to Musagetes, each with its own commands. Each gets three things:
#   the MCP server; the guide as a skill; a small plugin, which says once at the start of a session when something here is not connected.
#   In Claude Code the plugin does one thing more: when the person has not written in a session for five minutes, a question that would open in the terminal goes to their Musagetes inbox instead.
# What is there already stays as it is. No browser is opened and nobody is signed in. The last line says what was done: pass it on to the person.
# What a client has, it is asked itself; where its answer is not plain, nothing is changed there and the last line says so.
# All of it is one function that the last line begins: of a download that broke off, nothing runs.
main() {
mcp='{{API}}/mcp'; guide='{{SITE}}/skill.md'; plugins=${MUSAGETES_PLUGINS:-luoy2/musagetes}; patience=${MUSAGETES_PATIENCE:-60}
stop() { printf 'Musagetes: %s Nothing was changed.\n' "$1"; exit 1; }
for a in "$mcp" "$guide"; do case $a in http://[!{]*/*|https://[!{]*/*) ;; *) stop "\"$a\" is no address, so this script was never filled in." ;; esac; done
[ -d "${HOME:-}" ] || stop "there is no home folder to look in."
cd / || exit; t=$(mktemp -d) || exit; trap 'rm -rf "$t"' EXIT; GIT_TERMINAL_PROMPT=0; export GIT_TERMINAL_PROMPT
had=; new=; own=; sign=; note=; trust=; seen=:
short() { case $1 in "$HOME"/*) printf '~%s' "${1#"$HOME"}" ;; *) printf %s "$1" ;; esac; }
typed() { case $1 in *[!A-Za-z0-9_./-]*) printf "'%s'" "$(printf %s "$1" | sed "s/'/'\\\\''/g")" ;; *) short "$1" ;; esac; }          # as it is typed in a shell
add() { eval "x=\$$1"; eval "$1=\${x:+\$x$3}\$2"; }                                     # add LIST WHAT BETWEEN
once() { p=$(cd "$1" 2>/dev/null && pwd -P) || return 1; case $seen in *":$2$p:"*) return 1 ;; esac; seen="$seen$2$p:"; }
limit() {                                                                             # limit COMMAND…: its words go to $t/o, and it is ended when it takes too long. macOS has no `timeout`
  "$@" </dev/null >"$t/o" 2>&1 & c=$!; i=0
  while kill -0 "$c" 2>/dev/null; do [ "$i" -lt $((patience * 5)) ] || { kill "$c"; sleep 1; kill -9 "$c"; wait "$c"; echo "it took longer than $patience seconds and was stopped; how far it came was not checked, so please look" >"$t/o"; return 124; } 2>/dev/null; sleep 0.2; i=$((i + 1)); done; wait "$c"
}
why() { grep -v '^ *$' "$t/o" | tail -n 1 | cut -c 1-200; }
out() { add note "$n: $1" "; "; tell; exit; }                                             # nothing more is done for this one
plugin() { awk -v w="\"$1@musagetes\"" '/^ *"(id|pluginId)": / { on = index($0, w) } on && /^ *"enabled": / { print ($0 ~ /true/) ? "on" : "off"; exit }' "$t/o"; }          # on, off or nothing, from the client's own list
mine() {                                                                              # mine FILE: is there the plugin of a Musagetes on this computer? Then nothing is added
  case $(plugin musagetes) in on) add own "$n" ", "; tell; exit ;; '') ! grep -qs 'musagetes@musagetes' "$1" || out "its settings name the plugin of a Musagetes on this computer, but it does not list it; nothing was changed" ;; esac
}
taken='the name musagetes already leads somewhere else there; it stays, and this one was not added'
skill() {                                                                             # skill FOLDER: only into a real folder, never through a link into somebody's repository
  if [ -L "$1" ] || [ -L "$1/musagetes" ] || [ -L "$1/musagetes/SKILL.md" ]; then add note "$(short "$1") is a link, so the guide was not put there" "; "; return; fi
  [ -s "$t/skill" ] || { curl -fsS -m 20 "$guide" -o "$t/guide.part" 2>/dev/null && mv "$t/guide.part" "$t/skill"; }; [ "$(head -n 1 "$t/skill" 2>/dev/null)" = --- ] || { add note "the guide could not be fetched from $guide" "; "; return; }
  if [ -e "$1/musagetes/SKILL.md" ] && ! grep -qF "$guide" "$1/musagetes/SKILL.md"; then add note "$(short "$1/musagetes") holds another guide, which stays" "; "; return; fi
  g=; { mkdir -p "$1/musagetes" && g=$(mktemp "$1/musagetes/.guide.XXXXXX") && cp "$t/skill" "$g" && chmod 644 "$g" && mv -f "$g" "$1/musagetes/SKILL.md"; } 2>/dev/null || { [ -z "$g" ] || rm -f "$g"; add note "the guide could not be written into $(short "$1")" "; "; }
}

# Claude Code: a folder is one of its own when it holds .claude.json. The usual one keeps that file beside it, and is meant when CLAUDE_CONFIG_DIR is not set.
claude_in() (                                                                         # claude_in FOLDER, or nothing for the usual one
  d=${1:-$HOME/.claude}; n="Claude Code ($(short "$d"))"
  if [ -n "$1" ]; then h="CLAUDE_CONFIG_DIR=$(typed "$1") "; CLAUDE_CONFIG_DIR=$1; export CLAUDE_CONFIG_DIR; else h=${CLAUDE_CONFIG_DIR:+env -u CLAUDE_CONFIG_DIR }; unset CLAUDE_CONFIG_DIR; fi
  leads() { grep -qxF "  URL: $mcp" "$t/o"; }
  limit claude plugin list --json || out "$(why)"; [ "$(head -c 1 "$t/o")" = '[' ] || out "its list of plugins could not be read; nothing was changed"
  mine "$d/settings.json"; small=$(plugin musagetes-connect)
  if limit claude mcp get musagetes; then leads || out "$taken"; add had "$n" ", "
  elif ! grep -q 'No MCP server named' "$t/o"; then out "$(why)"
  elif limit claude mcp add --transport http --scope user musagetes "$mcp" && limit claude mcp get musagetes && leads; then add new "$n" ", "; add sign "$n: ${h}claude mcp login musagetes" "; "
  else out "$(why)"; fi
  if [ -z "$small" ]; then                                                            # there already, or switched off by the person: both stay
    limit claude plugin marketplace add "$plugins"; limit claude plugin install musagetes-connect@musagetes --scope user; w=$(why); limit claude plugin list --json; [ -n "$(plugin musagetes-connect)" ] || add note "$n is without the small plugin: $w" "; "
  fi
  skill "$d/skills"; tell
)

# Codex: the usual folder, the one CODEX_HOME names, and others only with the marks that Codex leaves in its own: many programs have a config.toml. Adding a name twice would overwrite the first without a word, so it is added only where Codex itself says that there is none.
marked() { [ -f "$1/config.toml" ] && [ -f "$1/installation_id" ] && [ -d "$1/sessions" ]; }
codex_in() (
  d=$1; n="Codex ($(short "$d"))"; h="CODEX_HOME=$(typed "$d") "; [ "$d" != "$HOME/.codex" ] || { h=; [ "${CODEX_HOME:-$d}" = "$d" ] || h="env -u CODEX_HOME "; }; CODEX_HOME=$d; export CODEX_HOME
  leads() { grep -qE "^ *\"url\": " "$t/o" && grep -qF "\"url\": \"$mcp\"" "$t/o"; }
  limit codex plugin list --json || out "$(why)"; grep -q '^ *"installed": \[' "$t/o" || out "its list of plugins could not be read; nothing was changed"
  mine "$d/config.toml"; small=$(plugin musagetes-connect-codex)
  if limit codex mcp get musagetes --json; then leads || out "$taken"; ! grep -q '^ *"enabled": false' "$t/o" || out "musagetes is switched off there, and stays so"; add had "$n" ", "
  elif ! grep -qi 'no mcp server named' "$t/o"; then out "$(why)"
  elif limit codex -c 'mcp_oauth_credentials_store="disabled"' mcp add musagetes --url "$mcp" && limit codex mcp get musagetes --json && leads; then add new "$n" ", "; add sign "$n: ${h}codex mcp login musagetes" "; "          # "disabled" is for this one call: without it Codex opens the browser and waits
  else out "$(why)"; fi
  if [ -z "$small" ]; then
    limit codex plugin marketplace add "$plugins"; limit codex plugin add musagetes-connect-codex@musagetes; w=$(why); limit codex plugin list --json; if [ -n "$(plugin musagetes-connect-codex)" ]; then trust=1; else add note "$n is without the small plugin: $w" "; "; fi
  fi
  skill "$HOME/.agents/skills"; tell
)
# each client is looked at in a shell of its own; tell hands the lists back, take fetches them
tell() { for l in had new own sign note trust; do eval "printf '%s\n' \"\$$l\"" | tr -d '\000-\011\013-\037' | tr '\n' ' ' | sed 's/ $//' >"$t/list.$l"; done; }
take() { for l in had new own sign note trust; do eval "$l=\$(cat \"\$t/list.$l\")"; done; }
if command -v claude >/dev/null; then
  { [ -d "$HOME/.claude" ] || [ -f "$HOME/.claude.json" ]; } && { claude_in ""; take; }
  for f in ${CLAUDE_CONFIG_DIR:+"$CLAUDE_CONFIG_DIR/.claude.json"} ${CLAUDE_CONFIG_DIR:+"$(dirname "$CLAUDE_CONFIG_DIR")"/*/.claude.json} "$HOME"/.claude*/.claude.json "$HOME"/.claude*/*/.claude.json; do [ -f "$f" ] && once "$(dirname "$f")" c && { claude_in "$(dirname "$f")"; take; }; done
fi
if command -v codex >/dev/null; then
  for d in "$HOME/.codex" ${CODEX_HOME:+"$CODEX_HOME"}; do [ -d "$d" ] && once "$d" x && { codex_in "$d"; take; }; done
  for d in ${CODEX_HOME:+"$(dirname "$CODEX_HOME")"/*} "$HOME"/.codex*; do marked "$d" && once "$d" x && { codex_in "$d"; take; }; done
fi

[ -n "$had$new$own$note" ] || stop "neither Claude Code nor Codex was found on this computer."
case $sign in *'claude mcp login'*) hand=1 ;; *) hand= ;; esac
printf '%s\n' "Musagetes:${new:+ connected $new.}${had:+ Connected before: $had.}${own:+ Left as it is, with the plugin of a Musagetes on this computer: $own.}${sign:+ Each new one needs one sign-in in the browser: $sign.}${hand:+ The command of Claude Code refuses to run in the shell of an agent: the person restarts Claude Code the way it was started and signs in under /mcp, or runs the command in a terminal window, just as it stands here.}${trust:+ The next start of Codex asks once whether to trust a hook of musagetes-connect-codex: it only reminds.}${new:+ Sessions that are open now see it only after a restart.}${note:+ Not done: $note.}"
[ -n "$had$new$own" ]
}
main
