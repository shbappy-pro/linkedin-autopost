"""Today's real AI headlines (RSS) for the 'Recent AI news' pillar. Returns [] if nothing can be fetched."""
import datetime as dt
import email.utils
import html
import re
import xml.etree.ElementTree as ET

import requests

FEEDS = {
    "TechCrunch": "https://techcrunch.com/category/artificial-intelligence/feed/",
    "The Verge": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "VentureBeat": "https://venturebeat.com/category/ai/feed/",
    "MIT Technology Review": "https://www.technologyreview.com/topic/artificial-intelligence/feed",
}
UA = {"User-Agent": "Mozilla/5.0 (SHBappyLinkedInBot; +https://www.linkedin.com/in/shbappy)"}


def _text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _when(s):
    try:
        t = email.utils.parsedate_to_datetime(s)
    except Exception:  # noqa: BLE001
        try:
            t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:  # noqa: BLE001
            return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def headlines(max_age_hours=72, limit=8):
    now = dt.datetime.now(dt.timezone.utc)
    out = []
    for name, url in FEEDS.items():
        try:
            root = ET.fromstring(requests.get(url, headers=UA, timeout=20).content)
        except Exception as e:  # noqa: BLE001
            print(f"  ai news: {name} failed ({type(e).__name__})")
            continue
        ns = {"a": "http://www.w3.org/2005/Atom"}
        items = root.findall(".//item") or root.findall(".//a:entry", ns)
        for it in items[:15]:
            g = lambda tag: (it.findtext(tag) or it.findtext("a:" + tag, namespaces=ns) or "")  # noqa: E731
            link = g("link") or (it.find("a:link", ns).get("href") if it.find("a:link", ns) is not None else "")
            when = _when(g("pubDate") or g("published") or g("updated"))
            if not when or (now - when).total_seconds() > max_age_hours * 3600:
                continue
            out.append({"source": name, "title": _text(g("title")), "summary": _text(g("description") or g("summary"))[:400],
                        "link": link.strip(), "when": when.strftime("%d %b %Y")})
    out.sort(key=lambda x: x["when"], reverse=True)
    return out[:limit]
