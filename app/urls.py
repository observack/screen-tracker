from urllib.parse import parse_qs, urlsplit


def clean_url(url):
    """Drop queries, fragments and logins: they can hold searches, tokens and passwords."""
    try:
        u = urlsplit(url)
        host = (u.hostname or "").lower()
        port = u.port
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or not host:
        return None
    domain = host[4:] if host.startswith("www.") else host
    clean = f"{u.scheme}://{host}{':%d' % port if port else ''}{u.path}"
    youtube = False
    if domain in ("youtube.com", "m.youtube.com", "music.youtube.com"):
        v = parse_qs(u.query).get("v", [""])[0]
        if u.path == "/watch" and v.replace("-", "").replace("_", "").isalnum():
            clean, youtube = "https://www.youtube.com/watch?v=" + v, True
        elif u.path.startswith("/shorts/"):
            clean, youtube = "https://www.youtube.com" + u.path, True
        domain = "youtube.com" if domain == "m.youtube.com" else domain
    return {"url": clean[:1000], "domain": domain, "youtube": youtube}
