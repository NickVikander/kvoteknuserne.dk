"""Henter nyheder om EU's kvotesystem fra udvalgte kilders RSS-feeds.

Kører i GitHub Actions (se .github/workflows/news.yml). Nye historier tilføjes
news.json med "vis": true og lægges i et pull request til godkendelse.
Afvis en historie ved at sætte "vis": false i pull requestet, før det flettes;
så dukker den ikke op igen. Kun overskrift, kilde, dato og link gemmes.
"""
import email.utils
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

SOURCES = [
    {"name": "Europa-Kommissionen", "url": "https://climate.ec.europa.eu/node/2/rss_en"},
    {"name": "Europa-Parlamentet", "url": "https://www.europarl.europa.eu/rss/committee/envi/en.xml",
     "title_prefix": ("Press release", "Briefing")},
    {"name": "Carbon Brief", "url": "https://www.carbonbrief.org/feed/"},
]

KEYWORDS = re.compile(
    r"\bEU ETS\b|\bETS2?\b|emissions? trading|carbon market|carbon price|market stability reserve|\bMSR\b|"
    r"emission allowance|\bEUAs?\b|\bCBAM\b|carbon border|kvote|kvotehandel|kvotesystem|CO2-pris|CO₂-pris",
    re.IGNORECASE,
)
MAX_AGE_DAYS = 30      # nye forslag skal være højst så gamle
MAX_ITEMS = 150        # så mange historier gemmes i alt
ATOM = "{http://www.w3.org/2005/Atom}"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Kvoteknuserne-nyheder/1.0 (+https://nickvikander.github.io/kvoteknuserne.dk/)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def parse_date(text):
    if not text:
        return None
    text = text.strip()
    try:
        d = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d


def clean(text):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip()


def items(xml):
    root = ET.fromstring(xml)
    for it in root.iter("item"):
        yield (clean(it.findtext("title")), (it.findtext("link") or "").strip(),
               parse_date(it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date")),
               clean(it.findtext("description")))
    for it in root.iter(ATOM + "entry"):
        link = it.find(ATOM + "link")
        yield (clean(it.findtext(ATOM + "title")), link.get("href", "") if link is not None else "",
               parse_date(it.findtext(ATOM + "updated") or it.findtext(ATOM + "published")),
               clean(it.findtext(ATOM + "summary")))


def main():
    path = "news.json"
    news = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else []
    known = {n["url"] for n in news}
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
    new, status = [], []
    for src in SOURCES:
        try:
            found = 0
            for title, link, date, desc in items(fetch(src["url"])):
                if not title or not link or link in known:
                    continue
                if date is None or date < cutoff:
                    continue
                if "title_prefix" in src and not title.startswith(src["title_prefix"]):
                    continue
                if not KEYWORDS.search(title + " " + desc):
                    continue
                title = re.sub(r"^(Press release|Briefing)\s*-\s*", "", title)
                new.append({"title": title, "url": link, "source": src["name"],
                            "date": date.strftime("%Y-%m-%d"), "vis": True,
                            "added": datetime.now(timezone.utc).strftime("%Y-%m-%d")})
                known.add(link)
                found += 1
            status.append(f"| {src['name']} | OK | {found} |")
        except Exception as e:  # en kilde, der fejler, må ikke stoppe de andre
            status.append(f"| {src['name']} | Fejl: {type(e).__name__} | 0 |")
    news = sorted(news + new, key=lambda n: n["date"], reverse=True)[:MAX_ITEMS]
    json.dump(news, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    body = ["Nye historier om kvotesystemet, fundet automatisk. Tjek listen, og flet (merge) for at vise dem på siden.",
            "", "**Afvis en historie:** ret dens `\"vis\": true` til `\"vis\": false` i news.json i dette pull request, før du fletter. Så kommer den ikke igen.", ""]
    body += [f"- {n['date']} · {n['source']}: [{n['title']}]({n['url']})" for n in new] or ["Ingen nye historier."]
    body += ["", "| Kilde | Status | Nye |", "|---|---|---|"] + status
    open("pr_body.md", "w", encoding="utf-8").write("\n".join(body) + "\n")
    print("\n".join(status))
    print(f"{len(new)} nye historier")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"new_count={len(new)}\n")


if __name__ == "__main__":
    main()
