"""Reads what is on screen, using only tools that ship with macOS."""
import datetime as dt
import re
import subprocess
import threading
import time

import report
from store import day_start
from urls import clean_url

POLL = 5            # seconds between checks
GAP = 20            # a longer silence means the Mac slept, so start a new session
MAX_VIDEO_IDLE = 3 * 3600  # with no input this long, assume nobody is watching

AWAY_APPS = {"loginwindow", "ScreenSaverEngine"}


def run(cmd, timeout=4):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout).strip()[:300] or f"{cmd[0]} failed")
    return p.stdout.strip()


def parse_app(text):
    m = re.search(r'"(?:LSDisplayName|name)"\s*=\s*"((?:[^"\\]|\\.)*)"', text)
    return m.group(1) if m else None


def parse_idle(text):
    vals = [int(v) for v in re.findall(r'"HIDIdleTime"\s*=\s*(\d+)', text)]
    if not vals:
        raise RuntimeError("could not read idle time")
    return min(vals) / 1e9


def parse_display_awake(text):
    """True when an app (normally a playing video or a call) is keeping the display on."""
    return bool(re.search(r"^\s*(?:PreventUserIdleDisplaySleep|NoDisplaySleepAssertion)\s+[1-9]", text, re.M))


def front_app():
    asn = run(["/usr/bin/lsappinfo", "front"])
    return parse_app(run(["/usr/bin/lsappinfo", "info", "-only", "name", asn])) if asn.startswith("ASN") else None


def idle_seconds():
    return parse_idle(run(["/usr/sbin/ioreg", "-r", "-d", "4", "-c", "IOHIDSystem"]))


def display_awake():
    return parse_display_awake(run(["/usr/bin/pmset", "-g", "assertions"]))


def window_title():
    return run(["/usr/bin/osascript", "-e",
                'tell application "System Events" to get name of front window of '
                "(first application process whose frontmost is true)"])


def safari_tab():
    out = run(["/usr/bin/osascript", "-e",
               'tell application "Safari" to return (URL of current tab of front window) & linefeed & '
               "(name of current tab of front window)"])
    url, _, title = out.partition("\n")
    return url, title


def app_folder(app):
    """Where the front app lives, for its icon. Checked against the name in case it just changed."""
    asn = run(["/usr/bin/lsappinfo", "front"])
    m = re.search(r'"(?:LSBundlePath|bundlepath)"\s*=\s*"([^"]+)"', run(["/usr/bin/lsappinfo", "info", "-only", "bundlepath", asn]))
    return m.group(1) if m and front_app() == app else None


def notify(title, text):
    # Passed as arguments, so a name can never run as a script.
    run(["/usr/bin/osascript", "-e", "on run argv", "-e", "display notification (item 2 of argv) with title (item 1 of argv)",
         "-e", "end run", title, text])


class Tracker(threading.Thread):
    def __init__(self, store, probes=None, clock=time.time, icons=None):
        super().__init__(daemon=True)
        self.store, self.clock = store, clock
        self.p = probes or {"app": front_app, "idle": idle_seconds, "awake": display_awake,
                            "title": window_title, "safari": safari_tab, "folder": app_folder,
                            "notify": notify}
        self.icons, self.known, self.next_limits = icons, set(), 0
        self.active = False
        self.last_ok = 0
        self.errors = {}
        self.retry = {}

    def optional(self, name, now):
        """A probe needing permission. After a failure wait a minute, so it is not hammered."""
        if now < self.retry.get(name, 0):
            return None
        try:
            v = self.p[name]()
            self.errors.pop(name, None)
            return v
        except Exception as e:
            self.errors[name] = str(e)
            self.retry[name] = now + 60
            return None

    def tick(self):
        now = self.clock()
        if self.store.paused():
            self.active = False
            return
        s = self.store.settings()
        app = self.p["app"]()
        idle = self.p["idle"]()
        away = not app or app in AWAY_APPS
        if not away and idle > float(s["idle_minutes"]) * 60:
            away = idle > MAX_VIDEO_IDLE or not self.p["awake"]()
        self.active = not away
        self.last_ok = now
        self.errors.pop("tracker", None)
        if away:
            return
        title = ""
        if s["window_titles"] == "1":
            title = (self.optional("title", now) or "")[:300]
        self.store.beat_session("mac", "mac", app, title, now, GAP)
        if self.icons and app not in self.known:
            self.known.add(app)
            try:
                self.icons.learn(app, self.p["folder"](app))
            except Exception:
                pass  # an icon is never worth losing time records for
        if now >= self.next_limits:
            self.next_limits = now + 30
            self.check_limits(now)
        if s["safari"] == "1" and app == "Safari":
            tab = self.optional("safari", now)
            page = clean_url(tab[0]) if tab else None
            if page:
                self.store.beat_visit(page["domain"], tab[1][:300], page["url"], now, GAP)
                if page["youtube"]:
                    # Safari can't tell us play/pause; this is time with the video page in front.
                    name = re.sub(r"^\(\d+\) | - YouTube$", "", tab[1])
                    self.store.beat_video("safari", "youtube.com", name[:300], "", page["url"], POLL, None, now)

    def check_limits(self, now):
        date = dt.date.fromtimestamp(now)
        if not self.store.q("SELECT 1 FROM limits WHERE notified<>?", (date.isoformat(),)):
            return
        rows = report.segments(self.store, day_start(date), now)
        for r in report.limits(self.store, rows):
            if r["seconds"] >= r["minutes"] * 60 and r["notified"] != date.isoformat():
                self.store.q("UPDATE limits SET notified=? WHERE kind=? AND name=?", (date.isoformat(), r["kind"], r["name"]))
                h, m = divmod(r["minutes"], 60)
                length = " ".join(x for x in (f"{h}h" if h else "", f"{m}m" if m else "") if x)
                try:
                    self.p["notify"](f"{r['name']}: daily limit reached", f"You've used your {length} for today.")
                except Exception as e:
                    self.errors["notify"] = str(e)

    def run(self):
        while True:
            try:
                self.tick()
            except Exception as e:
                self.active = False
                self.errors["tracker"] = str(e)
            time.sleep(POLL)
