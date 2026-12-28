# Screen Tracker

A private screen time app for the Mac. It records which apps, websites and videos you use, and when. Your history is stored only on your Mac.

![The Day view, showing a colour-coded timeline of one day](docs/day.png)

![The Trends view, showing seven days by category and a weekly heatmap](docs/trends.png)

Both pictures use made-up data.

## 1. Install on the Mac

Choose **Code > Download ZIP** on this page and unzip it. Open **Terminal**, type `bash ` (with a space after it), drag `install.command` into the window and press Return. The dashboard opens at http://127.0.0.1:8765 and app tracking starts right away.

If macOS asks to install Command Line Tools, accept, then run the installer again.

## 2. Add websites and videos

**Chrome, Edge, Brave or Arc:** open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and choose the `extension` folder inside `ScreenTracker` in your home folder. Tabs that were already open are picked up too. After an update, click the round arrow on Screen Tracker in `chrome://extensions`. The extension doesn't run in incognito windows.

**Safari:** in the dashboard, open Settings and turn on **Record Safari pages and YouTube**. This includes private windows, and video time is an estimate.

## 3. Use it

- **Day:** your whole day as one timeline, coloured by category. Point at a block to see what it was.
- **Trends:** the last 7 or 30 days, compared with the period before, and when you're usually on your Mac.
- **Click any app or website** to see its last 14 days, change its category or set a daily limit. Click a category under the timeline to limit the whole category. Your Mac shows a notification when you reach a limit; macOS may ask you to allow this, or list it as Script Editor in Notifications settings.
- **History:** search everything ever recorded.
- **As an app:** in Chrome, open the dashboard and choose menu > Cast, save, and share > Install page as app. It then has its own window and Dock icon.

App icons are read from the apps on your Mac, and website icons from Chrome's own cache.

**Netflix and YouTube on other devices:** import `NetflixViewingHistory.csv` (Netflix > Account > profile > Viewing activity > Download all) or `watch-history.json` (https://takeout.google.com, YouTube history only, format JSON) in Settings. Netflix gives only the date, and YouTube only the start time. In Chrome, the extension asks Netflix for each video's name using your existing sign-in.

## What it can't do

- Track your iPhone. An earlier version could; if you gave Python Full Disk Access for it, you can turn that off in System Settings > Privacy & Security.
- Know whether you're looking at the screen. It stops after 3 minutes without input unless something keeps the display on, such as a video.

## Privacy

Web addresses are saved without the part after `?`, except YouTube video IDs. Keystrokes, passwords and screenshots are never recorded. The history file isn't encrypted by the app, so keep FileVault on. Pausing or deleting a period also stops imports from filling it back in.

To remove it, run `uninstall.command` the same way as the installer.

To preview with made-up data: `python3 app/main.py --demo --port 8770`
To run the tests: `python3 -m unittest discover tests`
