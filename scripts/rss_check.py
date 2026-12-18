#!/usr/bin/env python3
"""Check RSS 2.0 feeds offline: UTF-8 encoding, the RSS 2.0 schema, and link and date shapes.

It never fetches a link; it checks that each one is an absolute http(s) address.
Run: python3 scripts/rss_check.py FEED.xml [FEED.xml ...]   (exit 1 when any feed fails)
Standard library only.
"""
import email.utils
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

ATOM_LINK = "{http://www.w3.org/2005/Atom}link"
DECLARED = re.compile(rb"""^(?:\xef\xbb\xbf)?<\?xml[^>]*?encoding\s*=\s*["']([A-Za-z0-9._-]+)["']""")
# RFC 822 date-time as RSS 2.0 uses it: optional weekday, 2- or 4-digit year, zone name or offset.
RFC822 = re.compile(r"^(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), )?\d{1,2} "
                    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (?:\d{2}|\d{4}) "
                    r"\d{2}:\d{2}(?::\d{2})? (?:UT|GMT|[ECMP][SD]T|[A-IK-Z]|[+-]\d{4})$")
MEDIA_TYPE = re.compile(r"^[\w.+-]+/[\w.+-]+$", re.ASCII)
HOST = re.compile(r"[\w-]+(\.[\w-]+)*\.?")


def _text(el, tag):
    found = el.find(tag)
    return (found.text or "").strip() if found is not None else ""


def _url_problem(value):
    if not value or any(c.isspace() or ord(c) < 32 for c in value):
        return "is empty or holds spaces"
    try:
        parts = urlsplit(value)
        parts.port  # raises on a port that is not a number from 0 to 65535
    except ValueError as err:
        return f"does not parse ({err})"
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or not (HOST.fullmatch(host) or ":" in host):
        return "is not an absolute http(s) address"
    return None


def _date_problem(value):
    if not RFC822.match(value):
        return "is not an RFC 822 date"
    try:
        email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return "is not a real date"
    return None


def check(data):
    """Return a list of problems with one feed's bytes; an empty list means it passes."""
    # UTF-16 without a byte-order mark decodes as "UTF-8" full of NULs, which would hide the DOCTYPE
    # from the checks below while expat still parses it. No UTF-8 XML document contains U+0000.
    if b"\x00" in data:
        return ["encoding: not UTF-8 text (it holds NUL bytes)"]
    problems = []
    declared = DECLARED.match(data)
    if declared and declared[1].decode().lower() not in ("utf-8", "utf8"):
        problems.append(f"encoding: declared {declared[1].decode()}, must be UTF-8")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as err:
        return problems + [f"encoding: not UTF-8 at byte {err.start}"]
    # Refused before parsing: RSS 2.0 needs no DTD, and refusing one closes entity-expansion
    # and external-entity tricks without a non-stdlib parser.
    if re.search(rb"<!(?:DOCTYPE|ENTITY)", data, re.I):
        return problems + ["xml: DOCTYPE and ENTITY declarations are not allowed in a feed"]
    try:
        root = ET.fromstring(data)
    except ET.ParseError as err:
        return problems + [f"xml: {err}"]

    if root.tag != "rss" or root.get("version") != "2.0":
        problems.append('schema: the root must be <rss version="2.0">')
    channels = root.findall("channel")
    if len(channels) != 1:
        return problems + [f"schema: needs exactly one <channel>, found {len(channels)}"]
    channel = channels[0]

    for where, el in [("channel", channel)] + [(f"item {n}", i) for n, i in enumerate(channel.findall("item"), 1)]:
        if len(el.findall("link")) > 1:
            problems.append(f"schema: {where} has more than one <link>")
    for tag in ("title", "link", "description"):
        if not _text(channel, tag):
            problems.append(f"schema: channel needs <{tag}>")
    if _text(channel, "link") and _url_problem(_text(channel, "link")):
        problems.append(f"links: channel link {_url_problem(_text(channel, 'link'))}")
    for link in channel.findall(ATOM_LINK):
        if link.get("rel") == "self" and _url_problem(link.get("href", "")):
            problems.append(f"links: atom:link self {_url_problem(link.get('href', ''))}")
    for tag in ("pubDate", "lastBuildDate"):
        if channel.find(tag) is not None and _date_problem(_text(channel, tag)):
            problems.append(f"schema: channel {tag} {_date_problem(_text(channel, tag))}")

    guids = set()
    for n, item in enumerate(channel.findall("item"), 1):
        where = f"item {n}"
        if not _text(item, "title") and not _text(item, "description"):
            problems.append(f"schema: {where} needs <title> or <description>")
        if item.find("link") is not None and _url_problem(_text(item, "link")):
            problems.append(f"links: {where} link {_url_problem(_text(item, 'link'))}")
        if item.find("pubDate") is not None and _date_problem(_text(item, "pubDate")):
            problems.append(f"schema: {where} pubDate {_date_problem(_text(item, 'pubDate'))}")
        guid = item.find("guid")
        if guid is not None:
            value = _text(item, "guid")
            if not value:
                problems.append(f"schema: {where} guid is empty")
            elif guid.get("isPermaLink", "true").strip().lower() != "false" and _url_problem(value):
                problems.append(f"links: {where} guid is a permalink but {_url_problem(value)}")
            if value in guids:
                problems.append(f"schema: {where} has a duplicate guid {value}")
            guids.add(value)
        for enclosure in item.findall("enclosure"):
            if _url_problem(enclosure.get("url", "")):
                problems.append(f"links: {where} enclosure url {_url_problem(enclosure.get('url', ''))}")
            if not re.fullmatch(r"[0-9]+", enclosure.get("length", "")):
                problems.append(f"schema: {where} enclosure length must be a whole number of bytes")
            if not MEDIA_TYPE.match(enclosure.get("type", "")):
                problems.append(f"schema: {where} enclosure type must be a media type")
    return problems


def main(argv):
    failed = False
    for name in argv:
        try:
            problems = check(Path(name).read_bytes())
        except OSError as err:
            problems = [f"read: {err.strerror}"]
        failed = failed or bool(problems)
        print(f"PASS {name}" if not problems else "\n".join(f"FAIL {name}: {p}" for p in problems))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
