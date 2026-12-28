"""Made-up activity for previewing the dashboard."""
import datetime as dt
import random
import time

from store import day_start

APPS = [("Google Chrome", 10), ("Visual Studio Code", 7), ("Slack", 3), ("Notes", 2), ("Spotify", 1), ("Finder", 1),
        ("WhatsApp", 2), ("Final Cut Pro", 3)]
SITES = [("youtube.com", "YouTube", 5), ("github.com", "Pull requests", 4), ("docs.google.com", "Trip budget", 3),
         ("reddit.com", "r/macapps", 2), ("instagram.com", "Instagram", 2), ("claude.ai", "Claude", 3),
         ("netflix.com", "Netflix", 2), ("wikipedia.org", "Espresso", 1), ("mail.google.com", "Inbox", 1)]
VIDEOS = [("How espresso machines work", "Sample Channel A", "youtube.com", 912),
          ("A quiet train ride through the Alps", "Sample Channel B", "youtube.com", 3600),
          ("Learn Python in one hour", "Sample Channel C", "youtube.com", 3540),
          ("Sample Show: S1 E3: The Trip", "", "netflix.com", 1400), ("Sample Film", "", "netflix.com", 6100)]


def fill(store):
    rnd = random.Random(4)
    now = time.time()
    pick = lambda xs: rnd.choices(xs, [x[-1] for x in xs])[0]
    for back in range(62):
        day = day_start(dt.date.today() - dt.timedelta(back))
        weekend = dt.date.fromtimestamp(day).weekday() > 4
        for a, b in [(11, 13), (16, 18.5), (21, 23)] if weekend else [(9, 12.6), (13.6, 17.8), (20.4, 22.6)]:
            t, end = day + (a + rnd.random() * .6) * 3600, day + (b - rnd.random() * .5) * 3600
            while t < end:
                app, n = pick(APPS)[0], rnd.expovariate(1 / 600) + 60
                if t + n > now:
                    break
                store.q("INSERT INTO sessions(device,source,app,title,start,end) VALUES('mac','demo',?,'',?,?)", (app, t, t + n))
                if app == "Google Chrome":
                    s = pick(SITES)
                    store.q("INSERT INTO visits(domain,title,url,start,end) VALUES(?,?,?,?,?)",
                            (s[0], s[1], "https://" + s[0] + "/", t, t + n))
                t += n + rnd.random() * 60
        for i, (title, ch, site, length) in enumerate(rnd.sample(VIDEOS, 3)):
            w, t = length * rnd.uniform(.2, 1), day + (12 + i * 4) * 3600
            if t + w < now:
                store.q("INSERT INTO videos(source,site,title,channel,url,start,end,watched,duration) VALUES('demo',?,?,?,?,?,?,?,?)",
                        (site, title, ch, f"https://www.{site}/", t, t + w, w, length))
    store.set_limit("site", "youtube.com", 60)
    store.set_limit("category", "Social", 45)
