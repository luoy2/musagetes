#!/usr/bin/env bash
# Installs the monitor and the hourly copy on this Mac from what is committed, or takes it away.
#   monitor/install.sh [COMMIT]      default HEAD; copied to ~/.local/share/musagetes-monitor/<commit>, so that
#                                    editing the repository never changes what runs
#   monitor/install.sh --uninstall
# The host file ~/.config/musagetes/monitor.json has to exist: host.example.json shows it.
set -euo pipefail
cd "$(dirname "$0")/.."
JOBS="monitor:300 backup:3600"
GUI="gui/$(id -u)"
NAME=$(python3 -B -c 'import config; print(config.service())')
if [ "${1:-}" = --uninstall ]; then
  for job in $JOBS; do
    label=$NAME-${job%:*}
    launchctl bootout "$GUI/$label" 2>/dev/null || true
    rm -f "$HOME/Library/LaunchAgents/$label.plist"; echo "removed $label"
  done; exit 0
fi
HOST="$HOME/.config/musagetes/monitor.json"
PY=$(command -v python3)
STATE=$("$PY" -c 'import json, os, sys; print(os.path.expanduser(json.load(open(sys.argv[1]))["state"]))' "$HOST")
SHA=$(git rev-parse --short=12 "${1:-HEAD}^{commit}")
TARGET="$HOME/.local/share/musagetes-monitor/$SHA"
mkdir -p "$TARGET" "$STATE"; chmod 700 "$STATE"
git archive "$SHA" monitor | tar -xf - -C "$TARGET"
for job in $JOBS; do
name=${job%:*} LABEL=$NAME-${job%:*} PLIST="$HOME/Library/LaunchAgents/$NAME-${job%:*}.plist"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array><string>$PY</string><string>-B</string><string>$TARGET/monitor/$name.py</string></array>
  <key>EnvironmentVariables</key>
  <dict><key>PATH</key><string>/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string><key>LANG</key><string>en_US.UTF-8</string></dict>
  <key>StandardOutPath</key><string>$STATE/launchd-$name.log</string>
  <key>StandardErrorPath</key><string>$STATE/launchd-$name.log</string>
  <key>StartInterval</key><integer>${job#*:}</integer>
  <key>RunAtLoad</key><true/>
</dict>
</plist>
PL
plutil -lint "$PLIST" >/dev/null
launchctl bootout "$GUI/$LABEL" 2>/dev/null || true
for _ in 1 2 3 4 5; do launchctl bootstrap "$GUI" "$PLIST" 2>/dev/null && break; sleep 1; done
launchctl print "$GUI/$LABEL" >/dev/null && echo "installed $LABEL from $SHA"
done
