#!/usr/bin/env bash
# Install (or reinstall) the hourly data recorder as a macOS launchd agent for
# the current user. It runs scripts/record.sh at minute 2 of every hour from
# this checkout. Uninstall with: scripts/install-recorder.sh --uninstall
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="com.agent-research-lab.record"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
if [[ "${1:-}" == "--uninstall" ]]; then
  rm -f "$PLIST"
  echo "removed $LABEL"
  exit 0
fi

mkdir -p "$HOME/Library/LaunchAgents" "$REPO/data/logs"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array><string>/bin/bash</string><string>$REPO/scripts/record.sh</string></array>
  <key>StartCalendarInterval</key>
  <dict><key>Minute</key><integer>2</integer></dict>
  <key>StandardOutPath</key><string>$REPO/data/logs/launchd.out</string>
  <key>StandardErrorPath</key><string>$REPO/data/logs/launchd.err</string>
</dict>
</plist>
EOF
plutil -lint "$PLIST" >/dev/null
launchctl bootstrap "$DOMAIN" "$PLIST"
echo "installed $LABEL: runs $REPO/scripts/record.sh at minute 2 of every hour"
echo "log: $REPO/data/logs/record.log"
