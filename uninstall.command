#!/bin/bash
# Stops Screen Tracker and removes it. Your recorded data is kept.
launchctl bootout "gui/$UID/local.screentracker" 2>/dev/null
rm -f "$HOME/Library/LaunchAgents/local.screentracker.plist"
rm -rf "$HOME/ScreenTracker/app" "$HOME/ScreenTracker/extension"
echo "Removed. Your history is still in $HOME/ScreenTracker/data. Delete that folder to erase it."
