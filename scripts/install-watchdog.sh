#!/usr/bin/env bash
# Install (or reinstall) the watchdog as a macOS launchd agent: every 15 minutes and at login it runs
# `lab paper watchdog --heal`, which reloads the paper and recorder jobs if launchd came back without them
# (as after the reboots of 2026-10-29 and 2026-11-04) and shows a notification. Uninstall with --uninstall.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="com.agent-research-lab.watchdog"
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
  <array><string>$REPO/.venv/bin/lab</string><string>paper</string><string>watchdog</string><string>--heal</string></array>
  <key>WorkingDirectory</key><string>$REPO</string>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>900</integer>
  <key>StandardOutPath</key><string>$REPO/data/logs/watchdog.out</string>
  <key>StandardErrorPath</key><string>$REPO/data/logs/watchdog.err</string>
</dict>
</plist>
EOF
plutil -lint "$PLIST" >/dev/null
launchctl bootstrap "$DOMAIN" "$PLIST"
echo "installed $LABEL: checks the paper and recorder jobs every 15 minutes and at login"
