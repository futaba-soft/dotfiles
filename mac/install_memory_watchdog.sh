#!/bin/bash
set -eu

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
LABEL="com.futaba-soft.memory-watchdog"
OLD_LABEL="com.synpuls.memory-watchdog"  # synpuls→futaba-soft 移行前のラベル(2026-11-29)
TEMPLATE="$SCRIPT_DIR/launchagents/$LABEL.plist.template"
TARGET_DIR="$HOME/Library/LaunchAgents"
TARGET="$TARGET_DIR/$LABEL.plist"
DOMAIN="gui/$(id -u)"

mkdir -p "$TARGET_DIR" "$HOME/Library/Logs/memory-watchdog"
escaped_home=$(printf '%s' "$HOME" | sed 's/[&|]/\\&/g')
sed "s|__HOME__|$escaped_home|g" "$TEMPLATE" > "$TARGET.tmp"
plutil -lint "$TARGET.tmp" >/dev/null
mv -f "$TARGET.tmp" "$TARGET"

launchctl bootout "$DOMAIN/$OLD_LABEL" 2>/dev/null || true
rm -f "$TARGET_DIR/$OLD_LABEL.plist"
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$TARGET"
launchctl enable "$DOMAIN/$LABEL"
launchctl kickstart -k "$DOMAIN/$LABEL"

echo "Memory Watchdogを有効にしました: $TARGET"

