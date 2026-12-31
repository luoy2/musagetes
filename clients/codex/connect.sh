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
