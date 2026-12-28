"""Starting categories. The user's own choices always win."""

NAMES = ["Work", "Social", "Communication", "Entertainment", "Learning", "Other"]

BROWSERS = {"Google Chrome", "Safari", "Microsoft Edge", "Brave Browser", "Arc", "Firefox", "Opera", "Vivaldi",
            "Chromium", "Google Chrome Beta", "Google Chrome Canary", "Safari Technology Preview", "Dia"}

APPS = {
    "Work": "Visual Studio Code|Code|Cursor|Xcode|Terminal|iTerm2|Warp|Ghostty|Claude|ChatGPT|Notion|Obsidian|Notes|Pages|"
            "Numbers|Keynote|Microsoft Word|Microsoft Excel|Microsoft PowerPoint|Figma|Sketch|Preview|TextEdit|Calendar|"
            "Reminders|Final Cut Pro|DaVinci Resolve|CapCut|Adobe Premiere Pro 2026|Canva|Linear|GitHub Desktop|Postman|"
            "Freeform|Script Editor|PyCharm|IntelliJ IDEA|Zed|Sublime Text",
    "Communication": "Messages|Mail|WhatsApp|Telegram|Slack|Discord|Microsoft Teams|zoom.us|FaceTime|Signal|Messenger|"
                     "Microsoft Outlook|Spark|Phone",
    "Entertainment": "Spotify|Music|TV|VLC|IINA|QuickTime Player|Steam|Podcasts|Photos|Netflix|Chess|Photo Booth|Games",
    "Learning": "Books|Kindle|Anki|Dictionary",
}

SITES = {
    "Work": "github.com|gitlab.com|docs.google.com|drive.google.com|sheets.google.com|notion.so|figma.com|claude.ai|"
            "claude.com|chatgpt.com|gemini.google.com|canva.com|linear.app|atlassian.net|vercel.com|calendar.google.com|"
            "stackoverflow.com|studio.youtube.com|console.cloud.google.com|aws.amazon.com|localhost",
    "Social": "instagram.com|facebook.com|x.com|twitter.com|reddit.com|tiktok.com|linkedin.com|threads.net|threads.com|"
              "pinterest.com|snapchat.com|bsky.app|tumblr.com",
    "Communication": "mail.google.com|web.whatsapp.com|web.telegram.org|discord.com|slack.com|meet.google.com|zoom.us|"
                     "teams.microsoft.com|outlook.live.com|outlook.office.com|messenger.com|messages.google.com",
    "Entertainment": "youtube.com|netflix.com|primevideo.com|disneyplus.com|hotstar.com|jiohotstar.com|twitch.tv|"
                     "spotify.com|music.youtube.com|hulu.com|max.com|hbomax.com|crunchyroll.com|tv.apple.com|imdb.com|"
                     "soundcloud.com|chess.com|sonyliv.com|zee5.com",
    "Learning": "wikipedia.org|coursera.org|udemy.com|khanacademy.org|edx.org|duolingo.com|medium.com|substack.com|"
                "developer.mozilla.org|w3schools.com|freecodecamp.org|arxiv.org|quizlet.com|brilliant.org",
}
APP_MAP = {n: c for c, names in APPS.items() for n in names.split("|")}
SITE_MAP = {n: c for c, names in SITES.items() for n in names.split("|")}


class Categories:
    def __init__(self, store):
        self.own = {(r["kind"], r["name"]): r["category"] for r in store.q("SELECT * FROM categories")}

    def app(self, name):
        return self.own.get(("app", name)) or APP_MAP.get(name, "Other")

    def site(self, domain):
        """The most specific match wins, so mail.google.com is not treated as google.com."""
        parts = domain.split(".")
        names = [".".join(parts[i:]) for i in range(len(parts))]
        for n in names:
            if ("site", n) in self.own:
                return self.own["site", n]
        return next((SITE_MAP[n] for n in names if n in SITE_MAP), "Other")
