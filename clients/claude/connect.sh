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
