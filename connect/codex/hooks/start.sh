#!/bin/sh
# A session begins. Is Musagetes connected here, is it signed in, and does the other client on this computer have it? Each of these is said once, to the agent, and never again.
# start.sh claude|codex. It reads files on this computer and calls nobody. Whatever goes wrong, the session begins as always. Claude Code has a file of its own in connect/hooks. Codex leaves this one out until the person has trusted it again whenever a letter in it changes: only for what Codex itself needs.
# It says only what the files show, and nothing where they can be read in two ways. Whether somebody has signed in, Codex keeps in the keychain, which is not looked into: for Codex that is never said. An entry whose address cannot be compared with the guide's is not called connected, and nothing is said about it.
[ -t 0 ] || cat >/dev/null
[ -d "${HOME:-}" ] || exit 0
LC_ALL=C; export LC_ALL
c=${CLAUDE_CONFIG_DIR:-$HOME/.claude}; j=${CLAUDE_CONFIG_DIR:-$HOME}/.claude.json; x=${CODEX_HOME:-$HOME/.codex}
of() { cat "$@" 2>/dev/null | head -c 100000 | grep -Eo "https?://[A-Za-z0-9.:/_-]+$end" | head -n 1; }          # the first address with this end in a guide
both() { a=$(of "$c/skills/musagetes/SKILL.md" "$HOME/.claude/skills/musagetes/SKILL.md"); b=$(of "$HOME/.agents/skills/musagetes/SKILL.md"); if [ "$1" = codex ]; then own=$b; else own=$a; fi; }
end='/skill\.md'; both "$1"; guide=${own:-$a$b}; how=${guide:+ The guide is at $guide, under \"Set up\".}
end=/mcp; both "$1"; mcp=${own:-$a$b}; differ=; [ -z "$a" ] || [ -z "$b" ] || [ "$a" = "$b" ] || differ=1          # the guide of this client counts; without one, the other's

# Each gives 0: connected, 1: not there, 2: the name leads somewhere else, 3: cannot be told
compare() { [ -n "$1" ] && [ -n "$mcp" ] || return 3; case $1 in *"\"$mcp\""*|*"'$mcp'"*) return 0 ;; esac; [ -n "$own" ] && return 2; return 3; }
in_claude() {                                                                         # in_claude FOLDER FILE: by the plugin of one's own computer, or by the address
  grep -Eqs '"musagetes@musagetes"[: ]*true' "$1/settings.json" && return 0
  grep -qs '"musagetes"' "$2" || return 1
  grep -qs '^  "mcpServers": {' "$2" || return 3
  compare "$(sed -n '/^  "mcpServers": {/,/^  }/p' "$2" 2>/dev/null | sed -n '/^    "musagetes": {/,/^    }/p')"
}
part() { awk -v a="[$2]" -v b="[$3]" '{ sub(/[ \t\r]+$/, "") } /^\[/ { on = ($0 == a || $0 == b); if (on) print; next } on' "$1/config.toml" 2>/dev/null; }
off() { printf '%s\n' "$1" | grep -Eq '^ *enabled *= *false'; }
in_codex() {
  grep -qs musagetes "$1/config.toml" || return 1
  p=$(part "$1" 'plugins."musagetes@musagetes"' "plugins.'musagetes@musagetes'"); [ -z "$p" ] || off "$p" || return 0
  [ -n "$p" ] || ! grep -qs 'musagetes@musagetes' "$1/config.toml" || return 3
  p=$(part "$1" mcp_servers.musagetes 'mcp_servers."musagetes"'); [ -n "$p" ] || { grep -Eqs '^[^#]*mcp_servers.*musagetes|^ *.?musagetes.? *=' "$1/config.toml" && return 3; return 1; }
  off "$p" && return 1; compare "$p"
}
no_claude() { in_claude "$HOME/.claude" "$HOME/.claude.json"; case $? in 0|3) return 1 ;; esac; for f in "$c/.claude.json" "$HOME"/.claude*/.claude.json "$HOME"/.claude*/*/.claude.json; do [ -f "$f" ] || continue; in_claude "${f%/*}" "$f"; case $? in 0|3) return 1 ;; esac; done; return 0; }
no_codex() { for f in "$x" "$HOME"/.codex*; do in_codex "$f"; case $? in 0|3) return 1 ;; esac; done; return 0; }
say() {                                                                               # say WHAT WORDS: what cannot be remembered is not said, or it would come every time
  m=${XDG_CACHE_HOME:-$HOME/.cache}/musagetes/told; f=$m/$1-$(printf %s "$here" | cksum | tr -dc 0-9); [ -e "$f" ] && return
  mkdir -p "$m" 2>/dev/null && : 2>/dev/null >"$f" && [ -e "$f" ] && printf 'Musagetes: %s Tell the person in one line, once; do nothing about it unless they want it.\n' "$2"
}
if [ "$1" = codex ]; then here=$x; other='Claude Code'; in_codex "$x"; else here=$c; other=Codex; in_claude "$c" "$j"; fi
case $? in
1) say lost "it is not connected in this client, so ask_person and send_report are missing.$how" ;;
2) say taken "in this client the name musagetes leads somewhere else than to $mcp, the address of the guide, so it is not connected.$how" ;;
0) if [ "$1" != codex ] && grep -Eqs '"musagetes"' "$c/mcp-needs-auth-cache.json"; then say sign "it is connected here, but nobody has signed in: /mcp, or \`claude mcp login musagetes\` in a terminal, opens the browser."
  elif [ -z "$differ" ] && if [ "$1" = codex ]; then [ -d "$HOME/.claude" ] && no_claude; else [ -d "$HOME/.codex" ] && no_codex; fi; then say other "it is connected here, but not in $other on this computer.$how"; fi ;;
esac
exit 0
