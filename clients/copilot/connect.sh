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
{{wait.sh}}
END
}
if command -v copilot >/dev/null; then
  for d in "$HOME/.copilot" ${COPILOT_HOME:+"$COPILOT_HOME"}; do [ -d "$d" ] && once "$d" g && { copilot_in "$d"; take; }; done
  for d in ${COPILOT_HOME:+"$(dirname "$COPILOT_HOME")"/*} "$HOME"/.copilot*; do [ -f "$d/config.json" ] && [ -d "$d/session-state" ] && once "$d" g && { copilot_in "$d"; take; }; done
fi
