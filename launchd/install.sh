#!/bin/bash
# Installs (or reinstalls) the user-level launch agent. No admin rights needed.
set -euo pipefail
LABEL=com.joe.battery.sampler
PROJECT="$(cd "$(dirname "$0")/.." && pwd)"
TARGET="$HOME/Library/LaunchAgents/$LABEL.plist"
mkdir -p "$PROJECT/state" "$HOME/Library/LaunchAgents"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
cp "$PROJECT/launchd/$LABEL.plist" "$TARGET"
launchctl bootstrap "gui/$(id -u)" "$TARGET"
echo "loaded $LABEL; log: $PROJECT/state/sampler.log"
