#!/usr/bin/env python3
"""Build /archive/: titles, dates and links from the publications' public RSS feeds.

  build_archive.py import SNAPSHOT.json BRANDS.json   feed snapshot -> archive.json, index.html and feed.xml in archive/
  build_archive.py render                             archive/archive.json -> the same files

BRANDS.json is the private brand registry the feed reader uses. It says which code belongs to which address, so a feed
error in the snapshot, which is filed under a code, lands on the right publication.

The snapshot also holds post text, brand codes and the list of excluded brands. None of it is copied. Only a title, a
date and a link to the original post are published, for exactly the publications in archive_roster.json. The roster also
pins the SHA-256 of each host's approved logo in archive/logos; neither command writes a logo. Both commands pass
everything through check() and check_logos() and build every file in memory first, so anything unexpected stops the
build (ValueError) with the published files as they were.
"""
import datetime as dt
import hashlib
import json
import os
import re
import sys
import unicodedata
from email.utils import format_datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rss_check  # noqa: E402

ARCHIVE = HERE.parent / "archive"
ROSTER = {row["host"]: row for row in json.loads((HERE / "archive_roster.json").read_text(encoding="utf-8"))}
ET = ZoneInfo("America/New_York")
TOPICS = {"gaming": "Gaming", "ai": "AI", "nature": "Nature", "news": "News", "tabletop": "Tabletop"}


def local(stamp):
    return dt.datetime.fromisoformat(stamp).astimezone(ET)


def day(stamp):
    when = local(stamp)
    return f"{when:%b} {when.day}, {when.year}"


def moment(stamp):
    when = local(stamp)
    return f"{day(stamp)} at {when.hour % 12 or 12}:{when:%M} {'AM' if when.hour < 12 else 'PM'} ET"


def need(ok, why):
    if not ok:
        raise ValueError(why)


def canonical(stamp):
    """A timestamp in the one form that is published: UTC, whole seconds, +00:00."""
    need(isinstance(stamp, str), "a date is not text")
    when = dt.datetime.fromisoformat(stamp)
    need(when.tzinfo is not None, "a date has no zone")
    return when.astimezone(dt.timezone.utc).isoformat(timespec="seconds")


def check_title(title):
    need(isinstance(title, str) and title and title == " ".join(title.split()), "a title is empty or holds odd spaces")
    need(not any(unicodedata.category(c).startswith("C") for c in title), "a title holds a control character")
    # Site rules: no quotes (Kyle 2026-12-22), no en or em dash and no "Studio" in visible text (Kyle 2026-12-19).
    need(not re.search(r"[\u201c\u201d\"\u2013\u2014]|\bstudio\b", title, re.I), "a title breaks a site rule")


def check(data, roster=None):
    """Raise unless data is exactly what may be published. Returns data."""
    roster = ROSTER if roster is None else roster
    need(set(data) == {"checked_at", "publications"}, "unexpected fields")
    need(data["checked_at"] == canonical(data["checked_at"]), "checked_at is not in the published form")
    need(dt.datetime.fromisoformat(data["checked_at"]) <= dt.datetime.now(dt.timezone.utc), "checked in the future")
    hosts = [p["host"] for p in data["publications"]]
    need(len(hosts) == len(set(hosts)) and set(hosts) == set(roster), "the publications are not exactly the roster")
    links = set()
    for row in data["publications"]:
        host = row["host"]
        need(set(row) == {"name", "topic", "host", "logo", "feed", "posts"}, f"{host}: unexpected fields")
        need(re.fullmatch(r"[a-z0-9]+\.substack\.com", host), "a strange host")
        need((row["name"], row["topic"]) == (roster[host]["name"], roster[host]["topic"]), f"{host}: name or topic")
        need(row["topic"] in TOPICS.values(), f"{host}: unknown topic")
        need(row["logo"] == f"logos/{host.split('.')[0]}.webp", f"{host}: not its own logo")
        need(row["feed"] in ("available", "unavailable"), f"{host}: feed state")
        need(row["feed"] == "available" or not row["posts"], f"{host}: posts beside a feed error")
        need(len(row["posts"]) <= 5, f"{host}: more than 5 posts")
        for post in row["posts"]:
            need(set(post) == {"title", "date", "link"}, f"{host}: unexpected post fields")
            check_title(post["title"])
            need(post["date"] == canonical(post["date"]), f"{host}: a date is not in the published form")
            need(post["date"] < data["checked_at"], f"{host}: a post dated after the check")
            need(re.fullmatch(rf"https://{re.escape(host)}/p/[a-z0-9-]+", post["link"]), f"{host}: a strange link")
            need(post["link"] not in links, f"{host}: a post listed twice")
            links.add(post["link"])
    need(links, "no publication has a post")
    return data


def check_logos(folder):
    """Raise unless folder holds each roster host's own approved logo and nothing else."""
    want = {f"{host.split('.')[0]}.webp": row["logo_sha256"] for host, row in ROSTER.items()}
    need({p.name for p in folder.glob("*")} == set(want), "archive/logos is not exactly the roster's logos")
    for name, sha in want.items():
        path = folder / name
        need(path.is_file() and not path.is_symlink(), f"{name}: not a file")
        need(hashlib.sha256(path.read_bytes()).hexdigest() == sha, f"{name}: not the approved logo for its host")


def import_feeds(snapshot, codes, roster=None):
    """The publishable part of a feed snapshot. codes is the registry's own {code: subdomain}."""
    checked = dt.datetime.fromtimestamp(snapshot["fetched_at"], dt.timezone.utc)
    barred = set(snapshot["excluded"]) | {brand["code"] for brand in snapshot["parked"]}
    need(set(snapshot["errors"]) <= {brand["code"] for brand in snapshot["brands"]}, "a feed error for no listed brand")
    rows = []
    for brand in snapshot["brands"]:
        need(codes.get(brand["code"]) == brand["subdomain"], "a brand code that is not this address's own")
        need(brand["code"] not in barred, "the snapshot lists an excluded or parked brand")
        need(brand["group"] in TOPICS, "unknown topic")
        posts = [{"title": " ".join(post["title"].split()), "date": canonical(post["date"]), "link": post["link"]}
                 for post in brand["posts"][:5]]
        rows.append({"name": brand["name"], "topic": TOPICS[brand["group"]], "host": brand["subdomain"] + ".substack.com",
                     "logo": f"logos/{brand['subdomain']}.webp",
                     "feed": "unavailable" if brand["code"] in snapshot["errors"] else "available", "posts": posts})
    rows.sort(key=lambda row: row["name"].casefold())
    rows.sort(key=lambda row: max((p["date"] for p in row["posts"]), default=""), reverse=True)
    return check({"checked_at": checked.isoformat(timespec="seconds"), "publications": rows}, roster)


def card(publication):
    name, topic = escape(publication["name"]), escape(publication["topic"])
    title = (f'<a href="https://{escape(publication["host"])}/" target="_blank" rel="noopener noreferrer">{name}</a>'
             if publication["feed"] == "available" else name)
    out = [f'      <article class="card" data-topic="{topic}">',
           f'        <header><img src="{escape(publication["logo"])}" alt="" width="56" height="56" loading="lazy">',
           f'          <div><h2>{title}</h2><p class="topic">{topic}</p></div></header>']
    for post in publication["posts"]:
        out.append(f'        <a class="post" href="{escape(post["link"])}" target="_blank" rel="noopener noreferrer">'
                   f'<span>{escape(post["title"])}</span> <time datetime="{escape(post["date"])}">{day(post["date"])}</time></a>')
    if publication["feed"] == "unavailable":
        out.append('        <p class="none">Feed unavailable when checked</p>')
    elif not publication["posts"]:
        out.append('        <p class="none">No posts in the feed when checked</p>')
    return "\n".join(out + ["      </article>"])


def coverage(data):
    feeds = [p["feed"] for p in data["publications"]]
    return f'{feeds.count("available")} of {len(feeds)} publication feeds were available'


def page(data):
    publications = data["publications"]
    posts = sum(len(p["posts"]) for p in publications)
    topics = [t for t in TOPICS.values() if any(p["topic"] == t for p in publications)]
    options = "".join(f'<option value="{t}">{t}</option>' for t in topics)
    cards = "\n".join(card(p) for p in publications)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self'; style-src 'self'; script-src 'self'; base-uri 'none'; form-action 'none'">
  <title>The Archive | Lichforge</title>
  <meta name="description" content="Recent posts from the Lichforge publications: titles, dates and links to the originals.">
  <meta property="og:title" content="The Archive | Lichforge">
  <meta property="og:image" content="https://lichforge.studio/assets/lichforge-og.png">
  <link rel="canonical" href="https://lichforge.studio/archive/">
  <link rel="alternate" type="application/rss+xml" title="The Archive" href="feed.xml">
  <link rel="icon" type="image/png" href="../assets/favicon.png">
  <link rel="stylesheet" href="../styles.css">
  <link rel="stylesheet" href="archive.css">
  <script src="archive.js" defer></script>
</head>
<body>
  <div class="backdrop"></div>
  <main class="archive">
    <header class="top">
      <a class="home" href="../"><img src="../assets/lichforge-logo.png" alt="Lichforge home" width="220"></a>
      <h1>The Archive</h1>
      <p class="facts">{posts} recent posts. {coverage(data)} when checked, <time datetime="{escape(data["checked_at"])}">{moment(data["checked_at"])}</time>.</p>
    </header>
    <div class="tools" hidden>
      <label>Search <input id="search" type="search" autocomplete="off"></label>
      <label>Topic <select id="topic"><option value="">All</option>{options}</select></label>
      <p id="found" role="status"></p>
    </div>
    <div class="cards">
{cards}
    </div>
    <footer>LICHFORGE <a href="feed.xml">RSS</a></footer>
  </main>
</body>
</html>
"""


def feed(data):
    posts = sorted(((local(post["date"]), p["name"], post) for p in data["publications"] for post in p["posts"]),
                   key=lambda row: (row[0], row[2]["link"]), reverse=True)
    items = "\n".join(
        f"""  <item>
    <title>{escape(f"{name}: {post['title']}", quote=False)}</title>
    <link>{escape(post["link"])}</link>
    <guid>{escape(post["link"])}</guid>
    <pubDate>{format_datetime(when.astimezone(dt.timezone.utc))}</pubDate>
  </item>""" for when, name, post in posts)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
<channel>
  <title>The Archive | Lichforge</title>
  <link>https://lichforge.studio/archive/</link>
  <description>Titles, dates and links to the originals. {coverage(data)} when checked.</description>
  <lastBuildDate>{format_datetime(dt.datetime.fromisoformat(data["checked_at"]))}</lastBuildDate>
{items}
</channel>
</rss>
"""


def outputs(data):
    """Every text file the archive publishes, checked: {file name: bytes}."""
    check(data)
    rss = feed(data).encode("utf-8")
    need(rss_check.check(rss) == [], "the RSS file is not valid")
    return {"archive.json": (json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8"),
            "index.html": page(data).encode("utf-8"), "feed.xml": rss}


def publish(files, folder):
    """Write files only once all of them exist in memory; each replaces the old one whole."""
    for name, raw in files.items():
        new = folder / (name + ".new")
        new.write_bytes(raw)
        os.replace(new, folder / name)


def main(argv, folder=ARCHIVE):
    if len(argv) == 3 and argv[0] == "import":
        snapshot, registry = (json.loads(Path(name).read_text(encoding="utf-8")) for name in argv[1:])
        codes = {brand["code"]: brand["subdomain"] for brand in registry["brands"]}
        need(len(codes) == len(registry["brands"]) == len(set(codes.values())), "the registry repeats a code or address")
        data = import_feeds(snapshot, codes)
    elif argv == ["render"]:
        data = json.loads((folder / "archive.json").read_text(encoding="utf-8"))
    else:
        print(__doc__)
        return 2
    check_logos(folder / "logos")
    publish(outputs(data), folder)
    print(f'{sum(len(p["posts"]) for p in data["publications"])} posts; {coverage(data)}')
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
