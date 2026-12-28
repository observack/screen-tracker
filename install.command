#!/bin/bash
# Installs or updates Screen Tracker for this user. Needs no admin password.
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/ScreenTracker"
LABEL="local.screentracker"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

[ "$(uname)" = Darwin ] || { echo "This installer is for macOS."; exit 1; }
if ! /usr/bin/xcode-select -p >/dev/null 2>&1; then
  echo "Your Mac needs Apple's free Command Line Tools, which include Python."
  echo "Click Install in the window that opens. When it finishes, run this installer again."
  /usr/bin/xcode-select --install || true
  exit 1
fi
PY=/usr/bin/python3
"$PY" -c 'import sys, sqlite3; sys.exit(sys.version_info < (3, 9))' || { echo "Python 3.9 or newer is needed. Update macOS or the Command Line Tools."; exit 1; }

mkdir -p "$DEST/data" "$HOME/Library/LaunchAgents"
chmod 700 "$DEST" "$DEST/data"
if [ "$SRC" != "$DEST" ]; then
  rm -rf "$DEST/app" "$DEST/extension"
  cp -R "$SRC/app" "$SRC/extension" "$SRC/uninstall.command" "$SRC/README.md" "$DEST/"
fi

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>$DEST/app/main.py</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>LimitLoadToSessionType</key><string>Aqua</string>
  <key>StandardErrorPath</key><string>$DEST/data/errors.log</string>
</dict></plist>
EOF

launchctl bootout "gui/$UID/$LABEL" 2>/dev/null || true
sleep 1
launchctl bootstrap "gui/$UID" "$PLIST"

for _ in $(seq 20); do
  if curl -fs http://127.0.0.1:8765/api/status >/dev/null; then
    echo "Screen Tracker is running and will start when you log in."
    echo "Browser extension folder: $DEST/extension"
    open http://127.0.0.1:8765
    exit 0
  fi
  sleep 0.5
done
echo "It was installed but didn't start. Details: $DEST/data/errors.log"
exit 1
