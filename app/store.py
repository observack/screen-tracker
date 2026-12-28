"""SQLite storage. Every time is a Unix timestamp in seconds."""
import csv
import datetime as dt
import io
import os
import sqlite3
import threading

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions(
  id INTEGER PRIMARY KEY, device TEXT NOT NULL, source TEXT NOT NULL,
  app TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
  start REAL NOT NULL, end REAL NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS sessions_key ON sessions(device, source, app, title, start);
CREATE INDEX IF NOT EXISTS sessions_time ON sessions(start, end);
CREATE TABLE IF NOT EXISTS visits(
  id INTEGER PRIMARY KEY, domain TEXT NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL,
  start REAL NOT NULL, end REAL NOT NULL);
CREATE INDEX IF NOT EXISTS visits_time ON visits(start, end);
CREATE TABLE IF NOT EXISTS videos(
  id INTEGER PRIMARY KEY, source TEXT NOT NULL, site TEXT NOT NULL, title TEXT NOT NULL,
  channel TEXT NOT NULL DEFAULT '', url TEXT NOT NULL,
  start REAL NOT NULL, end REAL NOT NULL, watched REAL, duration REAL);
CREATE INDEX IF NOT EXISTS videos_time ON videos(start, end);
-- Times the user paused or deleted. Importers must never fill these back in.
CREATE TABLE IF NOT EXISTS blocked(start REAL NOT NULL, end REAL);
CREATE TABLE IF NOT EXISTS categories(kind TEXT, name TEXT, category TEXT NOT NULL, PRIMARY KEY(kind, name));
CREATE TABLE IF NOT EXISTS limits(kind TEXT, name TEXT, minutes INTEGER NOT NULL, notified TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(kind, name));
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

DEFAULTS = {
    "idle_minutes": "3",
    "window_titles": "0",   # needs macOS Accessibility permission
    "safari": "0",          # needs Automation permission; cannot skip private windows
}


def day_start(date):
    """Local midnight. Built from the date so days with a clock change stay correct."""
    return dt.datetime(date.year, date.month, date.day).timestamp()


class Store:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.executescript(SCHEMA)
        if path != ":memory:":
            os.chmod(path, 0o600)

    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    # settings -------------------------------------------------------------
    def settings(self):
        out = dict(DEFAULTS)
        out.update({r["key"]: r["value"] for r in self.q("SELECT * FROM settings")})
        return out

    def set(self, key, value):
        self.q("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, str(value)))

    def set_category(self, kind, name, category):
        self.q("INSERT INTO categories VALUES(?,?,?) ON CONFLICT(kind,name) DO UPDATE SET category=excluded.category",
               (kind, name, category))

    def set_limit(self, kind, name, minutes):
        if minutes:
            self.q("INSERT INTO limits(kind,name,minutes) VALUES(?,?,?) ON CONFLICT(kind,name) "
                   "DO UPDATE SET minutes=excluded.minutes, notified=''", (kind, name, minutes))
        else:
            self.q("DELETE FROM limits WHERE kind=? AND name=?", (kind, name))

    # pause and delete -------------------------------------------------------
    def paused(self):
        return bool(self.q("SELECT 1 FROM blocked WHERE end IS NULL"))

    def set_paused(self, on, now):
        with self.lock:
            if on and not self.paused():
                self.q("INSERT INTO blocked VALUES(?,NULL)", (now,))
            elif not on:
                self.q("UPDATE blocked SET end=? WHERE end IS NULL", (now,))

    def is_blocked(self, start, end):
        return bool(self.q("SELECT 1 FROM blocked WHERE start<? AND (end IS NULL OR end>?)",
                           (max(end, start + 0.001), start)))

    def delete_range(self, a, b, now):
        with self.lock:
            self.db.execute("BEGIN")
            for t in ("sessions", "visits", "videos"):
                self.db.execute(f"DELETE FROM {t} WHERE start>=? AND start<?", (a, b))
                self.db.execute(f"UPDATE {t} SET end=? WHERE start<? AND end>?", (a, a, a))
            self.db.execute("INSERT INTO blocked VALUES(?,?)", (a, min(b, now)))
            self.db.execute("COMMIT")
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    # recording --------------------------------------------------------------
    def beat_session(self, device, source, app, title, now, gap):
        """Extend the current session, or start one if the app/title changed or time was lost."""
        with self.lock:
            last = self.q("SELECT * FROM sessions WHERE device=? AND source=? ORDER BY end DESC, id DESC LIMIT 1",
                          (device, source))
            start = now
            if last and 0 <= now - last[0]["end"] <= gap:
                self.q("UPDATE sessions SET end=? WHERE id=?", (now, last[0]["id"]))
                if last[0]["app"] == app and last[0]["title"] == title:
                    return
            self.q("INSERT OR IGNORE INTO sessions(device,source,app,title,start,end) VALUES(?,?,?,?,?,?)",
                   (device, source, app, title, start, now))

    def beat_visit(self, domain, title, url, now, gap):
        with self.lock:
            last = self.q("SELECT * FROM visits ORDER BY end DESC, id DESC LIMIT 1")
            if last and 0 <= now - last[0]["end"] <= gap:
                self.q("UPDATE visits SET end=? WHERE id=?", (now, last[0]["id"]))
                if last[0]["url"] == url:
                    self.q("UPDATE visits SET title=? WHERE id=?", (title, last[0]["id"]))
                    return
            self.q("INSERT INTO visits(domain,title,url,start,end) VALUES(?,?,?,?,?)",
                   (domain, title, url, now, now))

    def beat_video(self, source, site, title, channel, url, played, duration, now, resume=1800):
        """Add played seconds. A short pause continues the same entry."""
        with self.lock:
            if title == "Netflix":  # the player hasn't shown the name yet; reuse one seen before
                known = self.q("SELECT title FROM videos WHERE url=? AND title<>'Netflix' ORDER BY end DESC LIMIT 1", (url,))
                title = known[0]["title"] if known else title
            last = self.q("SELECT id FROM videos WHERE source=? AND url=? AND end>=? ORDER BY end DESC LIMIT 1",
                          (source, url, now - resume))
            if last:
                self.q("UPDATE videos SET end=?, watched=watched+?, title=?, channel=?, duration=? WHERE id=?",
                       (now, played, title, channel, duration, last[0]["id"]))
            else:
                self.q("INSERT INTO videos(source,site,title,channel,url,start,end,watched,duration) "
                       "VALUES(?,?,?,?,?,?,?,?,?)",
                       (source, site, title, channel, url, now - played, now, played, duration))

    def import_video(self, title, channel, url, when):
        """One YouTube-history row. Google gives a start time only, so watched stays unknown."""
        if self.is_blocked(when, when):
            return False
        if self.q("SELECT 1 FROM videos WHERE url=? AND start BETWEEN ? AND ?", (url, when - 600, when + 600)):
            return False
        self.q("INSERT INTO videos(source,site,title,channel,url,start,end) VALUES('google','youtube.com',?,?,?,?,?)",
               (title, channel, url, when, when))
        return True

    def unnamed_netflix(self):
        rows = self.q("SELECT url, max(end) FROM videos WHERE site='netflix.com' AND source='browser' "
                      "AND title='Netflix' GROUP BY url ORDER BY 2 DESC LIMIT 10")
        return [r["url"].rsplit("/", 1)[-1] for r in rows if r["url"].rsplit("/", 1)[-1].isdigit()]

    def name_netflix(self, url, title):
        """Fill in a name learned later. Never replaces one we already have."""
        with self.lock:
            for t in ("videos", "visits"):
                self.q(f"UPDATE {t} SET title=? WHERE url=? AND title='Netflix'", (title, url))

    def import_netflix(self, title, date):
        """One Netflix viewing-history row. It has a date but no time. Returns added, known or blocked."""
        a, b = day_start(date), day_start(date + dt.timedelta(1))
        # With no time given, a partly paused day can't be told apart, so leave the whole day out.
        if self.is_blocked(a, b):
            return "blocked"
        low = title.lower()
        for r in self.q("SELECT title,source FROM videos WHERE site='netflix.com' AND start>=? AND start<?", (a, b)):
            parts = r["title"].lower().split(": ")
            if r["title"] == title or (r["source"] == "browser" and parts[0] in low and parts[-1] in low):
                return "known"
        self.q("INSERT INTO videos(source,site,title,url,start,end) VALUES('netflix','netflix.com',?,'',?,?)", (title, a, a))
        return "added"

    def export_csv(self):
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["type", "device", "name", "title", "url", "start", "end", "seconds", "source"])

        def safe(s):  # stop spreadsheets from running a page title as a formula
            return "'" + s if s[:1] in "=+-@\t\r" and s else s
        iso = lambda t: dt.datetime.fromtimestamp(t).isoformat(" ", "seconds")
        for r in self.q("SELECT * FROM sessions WHERE device='mac' ORDER BY start"):
            w.writerow(["app", r["device"], safe(r["app"]), safe(r["title"]), "", iso(r["start"]), iso(r["end"]),
                        round(r["end"] - r["start"]), r["source"]])
        for r in self.q("SELECT * FROM visits ORDER BY start"):
            w.writerow(["site", "mac", r["domain"], safe(r["title"]), r["url"], iso(r["start"]), iso(r["end"]),
                        round(r["end"] - r["start"]), "browser"])
        for r in self.q("SELECT * FROM videos ORDER BY start"):
            w.writerow(["video", "", r["site"], safe(r["title"]), r["url"], iso(r["start"]), iso(r["end"]),
                        "" if r["watched"] is None else round(r["watched"]), r["source"]])
        return out.getvalue()
