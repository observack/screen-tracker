"""History files downloaded from YouTube and Netflix."""
import csv
import datetime as dt
import io
import json
import re

from urls import clean_url


def import_youtube(store, raw):
    """Google Takeout > YouTube > watch-history.json"""
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError("not a watch-history file")
    added = 0
    for r in rows:
        if not isinstance(r, dict):
            continue
        page = clean_url(str(r.get("titleUrl", "")))
        if not page or not page["youtube"] or "time" not in r:
            continue
        # Some Python 3.9 builds only accept 3 or 6 fractional digits.
        stamp = re.sub(r"\.\d+", "", r["time"]).replace("Z", "+00:00")
        subs = r.get("subtitles") or [{}]
        added += store.import_video(re.sub(r"^Watched ", "", str(r.get("title", "")))[:300],
                                    str(subs[0].get("name", ""))[:200], page["url"],
                                    dt.datetime.fromisoformat(stamp).timestamp())
    return added


def netflix_dates(texts):
    """Netflix writes 12/27/26 or 27/12/26 depending on the account, so work out which from the whole file."""
    nums = [tuple(int(n) for n in re.split(r"[/.-]", t.strip())) for t in texts]
    if any(len(n) != 3 for n in nums):
        raise ValueError("unknown date format")
    fits = []
    for y, m, d in ((2, 0, 1), (2, 1, 0), (0, 1, 2)):
        try:
            days = [dt.date(n[y] + (2000 if n[y] < 100 else 0), n[m], n[d]) for n in nums]
        except ValueError:
            continue
        if max(days) > dt.date.today() + dt.timedelta(1) or min(days).year < 2000:
            continue
        # The file is newest first, so the right reading has the fewest steps forward in time.
        fits.append((sum(b > a for a, b in zip(days, days[1:])), len(fits), days))
    if not fits:
        raise ValueError("unknown date format")
    return min(fits)[2]


def import_netflix(store, raw):
    """Netflix > Account > profile > Viewing activity > Download all"""
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    rows = [r for r in rows if r.get("Title") and r.get("Date")]
    if not rows:
        raise ValueError("not a Netflix history file")
    counts = {"added": 0, "known": 0, "blocked": 0}
    for r, day in zip(rows, netflix_dates([r["Date"] for r in rows])):
        counts[store.import_netflix(r["Title"][:300], day)] += 1
    return counts
