import datetime as dt
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import imports, mac, main, report  # noqa: E401,E402
from icons import Icons  # noqa: E402
from store import Store, day_start  # noqa: E402
from urls import clean_url  # noqa: E402

DAY = dt.date(2026, 12, 28)
T = day_start(DAY) + 36000


class Base(unittest.TestCase):
    def setUp(self):
        self.s = Store(":memory:")

    def secs(self, day=DAY):
        return {a["name"]: round(a["seconds"]) for a in report.day(self.s, day)["apps"]}


class TrackerTest(Base):
    def setUp(self):
        super().setUp()
        self.now, self.app, self.idle, self.awake, self.sent = T, "Chrome", 0, False, []
        self.t = mac.Tracker(self.s, {"app": lambda: self.app, "idle": lambda: self.idle, "awake": lambda: self.awake,
                                      "title": lambda: 1 / 0, "notify": lambda *a: self.sent.append(a), "safari": lambda: ("https://www.youtube.com/watch?v=abc&t=9", "(2) Cats - YouTube")},
                             clock=lambda: self.now)

    def go(self, seconds):
        for _ in range(seconds // 5):
            self.t.tick()
            self.now += 5

    def test_switch_and_sleep(self):
        self.go(60); self.app = "Slack"; self.go(65)
        self.now += 3600; self.go(65)  # asleep for an hour
        self.assertEqual(self.secs(), {"Chrome": 60, "Slack": 120})

    def test_idle_video_and_lock(self):
        self.go(65); self.idle = 400; self.go(300)
        self.assertEqual(self.secs(), {"Chrome": 60})
        self.awake = True; self.go(65)
        self.assertEqual(self.secs(), {"Chrome": 120})
        self.app = "loginwindow"; self.idle = 0; self.go(300)
        self.assertEqual(self.secs(), {"Chrome": 120})

    def test_pause_and_optional_failure(self):
        self.s.set("window_titles", 1)
        self.go(65)
        self.assertIn("title", self.t.errors)
        self.s.set_paused(True, self.now); self.go(600); self.s.set_paused(False, self.now)
        self.assertEqual(self.secs(), {"Chrome": 60})

    def test_safari(self):
        self.app = "Safari"; self.s.set("safari", 1); self.go(65)
        r = report.day(self.s, DAY)
        self.assertEqual([(v["title"], v["watched"]) for v in r["videos"]], [("Cats", 65)])
        self.assertEqual(r["sites"][0]["name"], "youtube.com")

    def test_parsers(self):
        self.assertEqual(mac.parse_app('"LSDisplayName"="Google Chrome"\n'), "Google Chrome")
        self.assertEqual(mac.parse_idle('    "HIDIdleTime" = 2500000000\n'), 2.5)
        self.assertTrue(mac.parse_display_awake("   PreventUserIdleDisplaySleep    1\n"))
        self.assertFalse(mac.parse_display_awake("   PreventUserIdleDisplaySleep    0\n   PreventUserIdleSystemSleep 1\n"))


class StoreTest(Base):
    def test_midnight_and_clock_change(self):
        m = day_start(DAY)
        self.s.beat_session("mac", "mac", "A", "", m - 10, 20); self.s.beat_session("mac", "mac", "A", "", m + 10, 20)
        self.assertEqual(self.secs(), {"A": 10})
        self.assertEqual(self.secs(DAY - dt.timedelta(1)), {"A": 10})

    def test_deleted_time_is_not_reimported(self):
        add = lambda: self.s.import_video("Cats", "", "https://www.youtube.com/watch?v=a", T)
        self.assertTrue(add()); self.assertFalse(add())
        self.s.delete_range(day_start(DAY), day_start(DAY) + 86400, T + 5000)
        self.assertFalse(add())

    def test_urls(self):
        self.assertEqual(clean_url("https://u:p@www.a.com/x?token=1#z"), {"url": "https://www.a.com/x", "domain": "a.com", "youtube": False})
        self.assertIsNone(clean_url("javascript:alert(1)"))
        self.assertIsNone(clean_url("file:///etc/passwd"))


class YouTubeTest(Base):
    def test_youtube(self):
        raw = json.dumps([{"title": "Watched Cats", "titleUrl": "https://www.youtube.com/watch?v=a1", "time": "2026-12-28T10:00:00.12Z",
                           "subtitles": [{"name": "Ch"}]}, {"title": "Visited"}])
        self.assertEqual(imports.import_youtube(self.s, raw), 1)
        self.assertEqual(imports.import_youtube(self.s, raw), 0)


class ReportTest(Base):
    def use(self, app, a, b, site=None):
        self.s.q("INSERT INTO sessions(device,source,app,start,end) VALUES('mac','mac',?,?,?)", (app, a, b))
        if site:
            self.s.q("INSERT INTO visits(domain,title,url,start,end) VALUES(?,?,'',?,?)", (site, site, a, b))

    def cats(self, r):
        return {c["name"]: round(c["seconds"]) for c in r["categories"] if c["seconds"]}

    def test_browser_time_is_split_and_adds_up(self):
        self.use("Google Chrome", T, T + 100)
        for site, a, b in (("github.com", 10, 40), ("m.reddit.com", 40, 70), ("mail.google.com", 90, 150)):
            self.s.q("INSERT INTO visits(domain,title,url,start,end) VALUES(?,'','',?,?)", (site, T + a, T + b))
        self.use("Slack", T + 100, T + 200)
        r = report.day(self.s, DAY)
        self.assertEqual(self.cats(r), {"Work": 30, "Social": 30, "Communication": 110, "Other": 30})
        self.assertEqual(sum(c["seconds"] for c in r["categories"]), r["total"])
        self.s.set_category("site", "github.com", "Learning")
        self.assertEqual(self.cats(report.day(self.s, DAY))["Learning"], 30)

    def test_usual_compares_same_time_of_day(self):
        y = day_start(DAY - dt.timedelta(1)) + 36000
        self.use("Notes", y, y + 100); self.use("Notes", y + 20000, y + 29000); self.use("Notes", T, T + 300)
        self.assertEqual(report.day(self.s, DAY, now=T + 400)["usual"], 100)

    def test_trends(self):
        for i in range(14):
            t = day_start(DAY - dt.timedelta(i)) + 36000 + 3000
            self.use("Notes", t, t + 1200)
        r = report.trends(self.s, DAY, 7, now=T + 86400)
        self.assertEqual((len(r["days"]), r["total"], r["before"], r["average"]), (7, 8400, 8400, 1200))
        self.assertEqual([round(v) for v in r["heat"][0][10:12]], [600, 600])
        self.assertEqual(report.detail(self.s, "app", "Notes", DAY)["days"][-1]["seconds"], 1200)

    def test_limit_notifies_once(self):
        sent, now = [], [T]
        t = mac.Tracker(self.s, {"app": lambda: "Notes", "idle": lambda: 0, "notify": lambda *a: sent.append(a)}, clock=lambda: now[0])
        self.s.set_limit("category", "Work", 1)
        for _ in range(40):
            t.tick(); now[0] += 5
        self.assertEqual(sent, [("Work: daily limit reached", "You've used your 1m for today.")])

    def test_search_and_icons(self):
        self.use("Notes", T, T + 5, "a_b.com")
        self.assertEqual(len(report.search(self.s, "a_b")), 1)
        self.assertEqual(report.search(self.s, "%"), [])
        i = Icons(tempfile.mkdtemp())
        i.add_site("a.com", "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAE="); i.add_site("b.com", "data:image/png;base64," + "PHN2Zz48L3N2Zz48L3N2Zz4=")
        self.assertTrue(i.get("site", "a.com")); self.assertIsNone(i.get("site", "b.com")); self.assertIsNone(i.get("app", "../../etc"))


class NetflixTest(Base):
    def test_dates(self):
        d = dt.date
        self.assertEqual(imports.netflix_dates(["12/27/25", "12/5/25"]), [d(2025, 12, 27), d(2025, 12, 5)])
        self.assertEqual(imports.netflix_dates(["27/12/25", "5/12/25"]), [d(2025, 12, 27), d(2025, 12, 5)])
        self.assertEqual(imports.netflix_dates(["1/3/25", "12/2/25", "3/2/25"]), [d(2025, 3, 1), d(2025, 2, 12), d(2025, 2, 3)])

    def test_names_filled_in_later(self):
        url = "https://www.netflix.com/watch/81"
        self.s.beat_video("browser", "netflix.com", "Netflix", "", url, 5, 1, T)
        self.s.beat_visit("netflix.com", "Netflix", url, T, 20)
        self.assertEqual(self.s.unnamed_netflix(), ["81"])
        self.s.name_netflix(url, "Show: S1 E3: The Trip")
        self.s.name_netflix(url, "Other")
        self.assertEqual(self.s.unnamed_netflix(), [])
        for t in ("videos", "visits"):
            self.assertEqual(self.s.q(f"SELECT title FROM {t}"), [{"title": "Show: S1 E3: The Trip"}])

    def test_import(self):
        now = day_start(dt.date(2025, 12, 27)) + 40000
        url = "https://www.netflix.com/watch/1"
        self.s.beat_video("browser", "netflix.com", "Show: E3: The Trip", "", url, 5, 3000, now)
        self.s.beat_video("browser", "netflix.com", "Netflix", "", url, 5, 3000, now + 5)
        self.assertEqual(self.s.q("SELECT title,watched FROM videos"), [{"title": "Show: E3: The Trip", "watched": 10}])
        self.s.q("INSERT INTO blocked VALUES(?,?)", (now - 5 * 86400, now - 5 * 86400 + 60))
        raw = b'Title,Date\n"Show: Season 1: The Trip","12/27/25"\n"Film, A","12/26/25"\n"Hidden","12/22/25"\n'
        self.assertEqual(imports.import_netflix(self.s, raw), {"added": 1, "known": 1, "blocked": 1})
        self.assertEqual(imports.import_netflix(self.s, raw)["added"], 0)
        self.assertRaises(ValueError, imports.import_netflix, self.s, b"nope")


class ServerTest(Base):
    def setUp(self):
        super().setUp()
        t = mac.Tracker(self.s); t.active = True
        srv = ThreadingHTTPServer(("127.0.0.1", 0), None)
        self.port = srv.server_port
        srv.RequestHandlerClass = main.handler(main.App(self.s, t, Icons("")), self.port)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)

    def call(self, path, body=None, **h):
        h = {k.replace("_", "-"): v for k, v in h.items()}
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", None if body is None else json.dumps(body).encode(), h)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    def test_access(self):
        ext, ours = "chrome-extension://abc", f"http://127.0.0.1:{self.port}"
        beat = {"type": "video", "url": "https://www.youtube.com/watch?v=a", "title": "Cats", "played": 5}
        self.assertEqual(self.call("/api/status"), 200)
        self.assertEqual(self.call("/api/status", Host="evil.com"), 403)
        self.assertEqual(self.call("/api/heartbeat", beat, Origin="https://evil.com", X_Screen_Tracker="1"), 403)
        self.assertEqual(self.call("/api/heartbeat", beat, Origin=ext), 403)
        self.assertEqual(self.call("/api/heartbeat", beat, Origin=ext, X_Screen_Tracker="1"), 200)
        self.assertEqual(self.call("/api/delete", {"all": True}, Origin=ext, X_Screen_Tracker="1"), 403)
        self.assertEqual(len(report.day(self.s, dt.date.today())["videos"]), 1)
        self.assertEqual(self.call("/api/delete", {"all": True}, Origin=ours, X_Screen_Tracker="1"), 200)
        self.assertEqual(self.s.q("SELECT * FROM videos"), [])
        for path in (f"/api/day?date={DAY}", f"/api/trends?date={DAY}&days=30", f"/api/detail?kind=app&name=x&date={DAY}", "/api/search?q=%25"):
            self.assertEqual(self.call(path), 200)
        self.assertEqual(self.call("/api/detail?kind=evil&name=x&date=2026-01-01"), 404)
        self.assertEqual(self.call("/api/category", {"kind": "app", "name": "X", "category": "Nope"}, Origin=ours, X_Screen_Tracker="1"), 400)
        self.assertEqual(self.call("/api/settings", {"safari": "rm"}, Origin=ours, X_Screen_Tracker="1"), 400)


if __name__ == "__main__":
    unittest.main()
