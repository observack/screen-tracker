"""Turns recorded rows into what the dashboard shows. Every total comes from the same segments."""
import datetime as dt
import time

from categories import BROWSERS, NAMES, Categories
from store import day_start

DAY = dt.timedelta(1)


def segments(store, a, b, cats=None):
    """App use between a and b. Browser time is split by the website that was in front."""
    cats = cats or Categories(store)
    visits = store.q("SELECT * FROM visits WHERE start<? AND end>? ORDER BY start", (b, a))
    out, vi = [], 0

    def add(start, end, app, site, title):
        if end - start <= 0:
            return
        cat = cats.site(site) if site else "Other" if app in BROWSERS else cats.app(app)
        out.append({"start": start, "end": end, "app": app, "site": site, "title": title, "cat": cat})

    for s in store.q("SELECT * FROM sessions WHERE device='mac' AND start<? AND end>? ORDER BY start", (b, a)):
        at, end = max(s["start"], a), min(s["end"], b)
        if s["app"] in BROWSERS:
            while vi < len(visits) and visits[vi]["end"] <= at:
                vi += 1
            i = vi
            while i < len(visits) and visits[i]["start"] < end:
                v = visits[i]
                add(at, min(v["start"], end), s["app"], "", s["title"])
                at = max(at, v["start"])
                add(at, min(v["end"], end), s["app"], v["domain"], v["title"])
                at = max(at, min(v["end"], end))
                i += 1
        add(at, end, s["app"], "", s["title"])
    return out


def total(rows, key):
    acc = {}
    for r in rows:
        k = r[key]
        if k:
            acc[k] = acc.get(k, 0) + r["end"] - r["start"]
    return acc


def spent(rows):
    return sum(r["end"] - r["start"] for r in rows)


def ranked(rows, key, cat):
    return [{"name": k, "seconds": v, "cat": cat(k)} for k, v in sorted(total(rows, key).items(), key=lambda x: -x[1])
            if v >= 1]


def join(rows, keys, gap):
    out = []
    for r in rows:
        if out and all(out[-1][k] == r[k] for k in keys) and r["start"] - out[-1]["end"] < gap:
            out[-1]["end"] = r["end"]
        else:
            out.append(dict(r))
    return out


def limits(store, rows):
    by = {"app": total(rows, "app"), "site": total(rows, "site"), "category": total(rows, "cat")}
    return [{"kind": r["kind"], "name": r["name"], "minutes": r["minutes"], "notified": r["notified"],
             "seconds": by[r["kind"]].get(r["name"], 0)} for r in store.q("SELECT * FROM limits ORDER BY kind, name")]


def videos(store, a, b, count=1000):
    return store.q("SELECT * FROM videos WHERE start>=? AND start<? ORDER BY start DESC LIMIT ?", (a, b, count))


def day(store, date, now=None):
    now = now or time.time()
    cats = Categories(store)
    a, b = day_start(date), day_start(date + DAY)
    rows = segments(store, a, b, cats)
    # Compare a day in progress with the same part of earlier days, not with whole days.
    upto = min(now, b) - a
    earlier = []
    for i in range(1, 8):
        pa = day_start(date - i * DAY)
        if spent(segments(store, pa, day_start(date - (i - 1) * DAY), cats)) > 60:
            earlier.append(spent(segments(store, pa, min(pa + upto, day_start(date - (i - 1) * DAY)), cats)))
    stretches = join([{"start": r["start"], "end": r["end"]} for r in rows], [], 300)
    apps = join([{"start": r["start"], "end": r["end"], "app": r["app"]} for r in rows], ["app"], 30)
    vids = videos(store, a, b)
    by_cat = total(rows, "cat")
    return {
        "from": a, "to": b, "today": a <= now < b, "total": spent(rows),
        "usual": sum(earlier) / len(earlier) if earlier else None,
        "categories": [{"name": n, "seconds": by_cat.get(n, 0)} for n in NAMES],
        "segments": [r for r in join(rows, ["app", "site"], 30) if r["end"] - r["start"] >= 1],
        "apps": ranked(rows, "app", lambda n: "Browser" if n in BROWSERS else cats.app(n)),
        "sites": ranked(rows, "site", cats.site),
        "first": rows[0]["start"] if rows else None, "last": rows[-1]["end"] if rows else None,
        "longest": max(stretches, key=lambda r: r["end"] - r["start"]) if stretches else None,
        "switches": max(0, len(apps) - 1),
        "videos": vids, "video_seconds": sum(v["watched"] or 0 for v in vids),
        "limits": limits(store, rows) if a <= now < b else [],
    }


def trends(store, last, days, now=None):
    now = now or time.time()
    cats = Categories(store)
    out, rows, heat, seen = [], [], [[0.0] * 24 for _ in range(7)], [0] * 7
    for i in range(days - 1, -1, -1):
        d = last - i * DAY
        a = day_start(d)
        part = segments(store, a, day_start(d + DAY), cats)
        rows += part
        c = total(part, "cat")
        out.append({"date": d.isoformat(), "start": a, "total": spent(part), "cats": [c.get(n, 0) for n in NAMES]})
        if part:
            seen[d.weekday()] += 1
        for r in part:
            t = r["start"]
            while t < r["end"]:
                h = dt.datetime.fromtimestamp(t)
                stop = min(r["end"], t + 3600 - h.minute * 60 - h.second - h.microsecond / 1e6)
                heat[h.weekday()][h.hour] += stop - t
                t = max(stop, t + 0.001)
    first = last - (days - 1) * DAY
    # If the last day is still going, stop the earlier period at the same time of day.
    stop = min(day_start(first), day_start(first - DAY) + max(0, now - day_start(last)))
    before = segments(store, day_start(first - days * DAY), stop, cats)
    old = {"app": total(before, "app"), "site": total(before, "site")}
    # Only compare when the earlier period was actually tracked from its start.
    began = store.q("SELECT min(start) s FROM sessions WHERE device='mac'")[0]["s"]
    fair = bool(began and began < day_start(first - (days - 1) * DAY))
    active = [d for d in out if d["total"] > 60]
    whole = [d for d in active if d["date"] != dt.date.fromtimestamp(now).isoformat()] or active

    def top(key, cat):
        return [dict(r, before=old[key].get(r["name"], 0) if fair else None) for r in ranked(rows, key, cat)[:12]]
    by_cat = total(rows, "cat")
    return {
        "days": out, "total": spent(rows), "before": spent(before) if fair else None,
        "average": sum(d["total"] for d in whole) / len(whole) if whole else 0,
        "busiest": max(active, key=lambda d: d["total"]) if active else None,
        "categories": [{"name": n, "seconds": by_cat.get(n, 0)} for n in NAMES],
        "heat": [[v / seen[w] if seen[w] else 0 for v in row] for w, row in enumerate(heat)],
        "apps": top("app", lambda n: "Browser" if n in BROWSERS else cats.app(n)), "sites": top("site", cats.site),
        "video_seconds": sum(v["watched"] or 0 for v in videos(store, day_start(first), day_start(last + DAY), 100000)),
    }


def detail(store, kind, name, date):
    cats = Categories(store)
    out, titles = [], {}
    for i in range(13, -1, -1):
        d = date - i * DAY
        rows = [r for r in segments(store, day_start(d), day_start(d + DAY), cats) if r[kind] == name]
        out.append({"start": day_start(d), "seconds": spent(rows)})
        for r in rows:
            label = r["title"] if kind == "site" else r["site"] or r["title"]
            if label:
                titles[label] = titles.get(label, 0) + r["end"] - r["start"]
    limit = store.q("SELECT minutes FROM limits WHERE kind=? AND name=?", (kind, name))
    return {"kind": kind, "name": name, "days": out, "browser": kind == "app" and name in BROWSERS,
            "cat": cats.site(name) if kind == "site" else cats.app(name),
            "limit": limit[0]["minutes"] if limit else 0,
            "titles": [{"name": k, "seconds": v} for k, v in sorted(titles.items(), key=lambda x: -x[1])[:12] if v >= 1]}


def search(store, text):
    """Everything ever recorded that matches, newest first."""
    like = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = store.q("SELECT 'app' type, app name, title sub, '' url, start, end-start seconds, '' source FROM sessions "
                   "WHERE device='mac' AND (app LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\') ORDER BY start DESC LIMIT 300",
                   (like, like))
    rows += store.q("SELECT 'site' type, title name, domain sub, url, start, end-start seconds, '' source FROM visits "
                    "WHERE title LIKE ? ESCAPE '\\' OR domain LIKE ? ESCAPE '\\' ORDER BY start DESC LIMIT 300", (like, like))
    rows += store.q("SELECT 'video' type, title name, CASE channel WHEN '' THEN site ELSE channel END sub, url, start, "
                    "watched seconds, source FROM videos WHERE title LIKE ? ESCAPE '\\' OR channel LIKE ? ESCAPE '\\' "
                    "OR site LIKE ? ESCAPE '\\' ORDER BY start DESC LIMIT 300", (like, like, like))
    return sorted(rows, key=lambda r: -r["start"])[:300]
