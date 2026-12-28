"""Screen Tracker: records activity and serves the dashboard on this computer only."""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import report  # noqa: E402
from categories import NAMES  # noqa: E402
from icons import Icons  # noqa: E402
from mac import GAP, Tracker  # noqa: E402
from imports import import_netflix, import_youtube  # noqa: E402
from store import Store, day_start  # noqa: E402
from urls import clean_url  # noqa: E402

PORT = 8765
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css"), "/icon.png": ("icon.png", "image/png"),
         "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json")}
ALLOWED = {"idle_minutes": r"[1-9]\d?", "window_titles": "[01]", "safari": "[01]"}


class App:
    def __init__(self, store, tracker, icons, demo=False):
        self.store, self.tracker, self.icons, self.demo = store, tracker, icons, demo
        self.extension_seen = 0
        self.video_check = None  # newest video seen by the extension; kept in memory only

    def heartbeat(self, d):
        now = time.time()
        self.extension_seen = now
        page = clean_url(str(d.get("url", "")))
        if self.store.paused() or not page:
            return
        title = str(d.get("title", ""))[:300] or page["domain"]
        if d.get("type") == "icon":
            self.icons.add_site(page["domain"], str(d.get("data", "")))
        elif d.get("type") == "name":
            if page["domain"] == "netflix.com" and title not in ("Netflix", page["domain"]):
                self.store.name_netflix(page["url"], title)
        elif d.get("type") == "check":
            old = self.video_check
            state = str(d.get("state", ""))[:40]
            # A paused video in another tab must not hide the one that is playing.
            if state == "playing" or not old or old["state"] != "playing" or now - old["at"] > 15:
                self.video_check = {"site": page["domain"], "state": state, "at": now,
                                    "note": str(d.get("note", ""))[:80]}
        elif d.get("type") == "site" and self.tracker.active:
            self.store.beat_visit(page["domain"], title, page["url"], now, GAP)
        elif d.get("type") == "video":
            played = min(max(float(d.get("played", 0)), 0), 70)
            length = d.get("duration")
            length = float(length) if isinstance(length, (int, float)) and 0 < length < 1e6 else None
            if played:
                self.store.beat_video("browser", page["domain"], title, str(d.get("channel", ""))[:200],
                                      page["url"], played, length, now)

    def status(self):
        now = time.time()
        return {"demo": self.demo, "paused": self.store.paused(), "settings": self.store.settings(),
                "tracking": self.demo or now - self.tracker.last_ok < 30, "active": self.tracker.active,
                "errors": self.tracker.errors,
                "limits": self.store.q("SELECT kind,name,minutes FROM limits"), "extension": self.demo or now - self.extension_seen < 120,
                "video_check": self.video_check if self.video_check and now - self.video_check["at"] < 120 else None}


def handler(app, port):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, kind="application/json", extra=()):
            if not isinstance(body, (bytes, str)):
                body = json.dumps(body)
            body = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            for k, v in (("Content-Type", kind if kind.startswith("image") else kind + "; charset=utf-8"), ("Content-Length", str(len(body))),
                         ("Cache-Control", "max-age=86400" if kind.startswith("image") else "no-store"), ("X-Content-Type-Options", "nosniff"),
                         ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer"),
                         ("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'"), *extra):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def allowed(self, write):
            """Keep other websites away from the data (DNS rebinding and cross-site requests)."""
            if self.headers.get("Host") not in hosts:
                return False
            if not write:
                return True
            origin = self.headers.get("Origin", "")
            ours = origin in {"http://" + h for h in hosts}
            ext = origin.startswith("chrome-extension://") and self.path == "/api/heartbeat"
            return (ours or ext) and self.headers.get("X-Screen-Tracker") == "1"

        def do_GET(self):
            if not self.allowed(False):
                return self.send(403, {"error": "forbidden"})
            u = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path in FILES:
                    name, kind = FILES[u.path]
                    with open(os.path.join(HERE, "web", name), "rb") as f:
                        return self.send(200, f.read(), kind)
                if u.path == "/api/status":
                    return self.send(200, app.status())
                if u.path == "/api/unnamed":
                    return self.send(200, app.store.unnamed_netflix())
                if u.path == "/api/day":
                    return self.send(200, report.day(app.store, dt.date.fromisoformat(q["date"])))
                if u.path == "/api/trends":
                    return self.send(200, report.trends(app.store, dt.date.fromisoformat(q["date"]),
                                                        30 if q.get("days") == "30" else 7))
                if u.path == "/api/detail" and q["kind"] in ("app", "site"):
                    return self.send(200, report.detail(app.store, q["kind"], q["name"], dt.date.fromisoformat(q["date"])))
                if u.path == "/api/search":
                    return self.send(200, report.search(app.store, q["q"][:100]))
                if u.path == "/api/icon" and q["kind"] in ("app", "site"):
                    data = app.icons.get(q["kind"], q["name"])
                    if data:
                        return self.send(200, data, "image/png")
                if u.path == "/api/export.csv":
                    return self.send(200, app.store.export_csv(), "text/csv",
                                     [("Content-Disposition", "attachment; filename=screen-tracker.csv")])
                self.send(404, {"error": "not found"})
            except (KeyError, ValueError, OverflowError):
                self.send(400, {"error": "bad request"})

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            if not self.allowed(True) or size > 200_000_000:
                self.close_connection = True
                return self.send(403, {"error": "forbidden"})
            raw = self.rfile.read(size)
            now = time.time()
            try:
                if self.path == "/api/import-youtube":
                    return self.send(200, {"added": import_youtube(app.store, raw)})
                if self.path == "/api/import-netflix":
                    return self.send(200, import_netflix(app.store, raw))
                d = json.loads(raw or b"{}")
                if self.path == "/api/heartbeat":
                    app.heartbeat(d)
                elif self.path == "/api/pause":
                    app.store.set_paused(bool(d["paused"]), now)
                elif self.path == "/api/settings":
                    for k, v in d.items():
                        if k not in ALLOWED or not re.fullmatch(ALLOWED[k], str(v)):
                            raise ValueError(k)
                    for k, v in d.items():
                        app.store.set(k, v)
                        app.tracker.retry.clear()
                        app.tracker.errors.clear()
                elif self.path in ("/api/category", "/api/limit"):
                    kind, name = d["kind"], str(d["name"])[:300]
                    if self.path == "/api/category" and kind in ("app", "site") and d["category"] in NAMES:
                        app.store.set_category(kind, name, d["category"])
                    elif self.path == "/api/limit" and kind in ("app", "site", "category") and 0 <= int(d["minutes"]) <= 1440:
                        app.store.set_limit(kind, name, int(d["minutes"]))
                    else:
                        raise ValueError(kind)
                elif self.path == "/api/delete":
                    if d.get("all") is True:
                        app.store.delete_range(0, now + 1, now)
                    else:
                        day = dt.date.fromisoformat(d["date"])
                        app.store.delete_range(day_start(day), day_start(day + dt.timedelta(1)), now)
                else:
                    return self.send(404, {"error": "not found"})
                self.send(200, {"ok": True})
            except (KeyError, ValueError, TypeError, AttributeError):
                self.send(400, {"error": "bad request"})
    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.expanduser("~/ScreenTracker/data"))
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--demo", action="store_true", help="show made-up data; records nothing")
    a = ap.parse_args()
    if a.demo:
        from demo import fill
        store, icons = Store(":memory:"), Icons("")
        fill(store)
    else:
        os.makedirs(a.data, mode=0o700, exist_ok=True)
        store, icons = Store(os.path.join(a.data, "tracker.db")), Icons(os.path.join(a.data, "icons"))
    app = App(store, Tracker(store, icons=icons), icons, a.demo)
    server = ThreadingHTTPServer(("127.0.0.1", a.port), handler(app, a.port))
    server.daemon_threads = True
    if not a.demo:
        app.tracker.start()
    print(f"Screen Tracker is running: http://127.0.0.1:{a.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
