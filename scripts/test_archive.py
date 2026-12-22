#!/usr/bin/env python3
"""The Archive (/archive/): titles, dates and links from the publications' public RSS feeds, and nothing else.

Kyle 2026-12-22 16:25 ET, Ruling B: ship "strictly verified factual telemetry" and the Substack RSS feeds, and "Omit any
quote/testimonial block completely". So no post text is published here, and no count that the data does not show.
Run: python3 -B -m unittest discover -s scripts -p 'test_archive.py'
"""
import copy
import datetime as dt
import hashlib
import json
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rss_check  # noqa: E402
import test_site as site  # noqa: E402

try:
    import build_archive
except ImportError:
    build_archive = None

ARCHIVE = site.ROOT / "archive"


class Built(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(build_archive, "scripts/build_archive.py is missing")
        self.assertTrue((ARCHIVE / "archive.json").is_file(), "archive/archive.json is missing")
        self.data = json.loads((ARCHIVE / "archive.json").read_text(encoding="utf-8"))
        self.html = (ARCHIVE / "index.html").read_text(encoding="utf-8")
        self.page = site.Page(self.html)
        self.seen = site.Visible(self.html).text
        self.posts = [(p, post) for p in self.data["publications"] for post in p["posts"]]


class Data(Built):
    def test_it_holds_only_titles_dates_and_links(self):
        self.assertEqual(set(self.data), {"checked_at", "publications"})
        self.assertIsNotNone(dt.datetime.fromisoformat(self.data["checked_at"]).tzinfo)
        self.assertTrue(self.posts)
        for publication in self.data["publications"]:
            with self.subTest(publication=publication["name"]):
                self.assertEqual(set(publication), {"name", "topic", "host", "logo", "feed", "posts"})
                self.assertRegex(publication["host"], r"^[a-z0-9]+\.substack\.com$")
                self.assertEqual(publication["feed"] == "available", bool(publication["posts"]))
                self.assertLessEqual(len(publication["posts"]), 5)
        for publication, post in self.posts:
            with self.subTest(post=post["title"]):
                self.assertEqual(set(post), {"title", "date", "link"})
                url = urlsplit(post["link"])
                self.assertEqual((url.scheme, url.netloc), ("https", publication["host"]))
                self.assertRegex(url.path, r"^/p/[a-z0-9-]+$")
                self.assertEqual((url.query, url.fragment), ("", ""))
                self.assertLess(dt.datetime.fromisoformat(post["date"]),
                                dt.datetime.fromisoformat(self.data["checked_at"]))

    def test_no_publication_or_post_is_listed_twice(self):
        hosts = [p["host"] for p in self.data["publications"]]
        links = [post["link"] for _, post in self.posts]
        self.assertEqual((len(hosts), len(links)), (len(set(hosts)), len(set(links))))


class PageShowsTheData(Built):
    def test_every_post_is_one_link_with_its_title_and_date(self):
        found = re.findall(r'<a class="post" href="([^"]+)" target="_blank" rel="noopener noreferrer">'
                           r'<span>(.*?)</span> <time datetime="([^"]+)">(.*?)</time></a>', self.html)
        want = [(build_archive.escape(post["link"]), build_archive.escape(post["title"]), post["date"],
                 build_archive.day(post["date"])) for _, post in self.posts]
        self.assertEqual(found, want)
        self.assertEqual(len([1 for t, a in self.page.tags if t == "a" and site.remote(a.get("href", ""))]), len(want)
                         + sum(p["feed"] == "available" for p in self.data["publications"]))

    def test_the_counts_are_counted_from_the_data(self):
        rows = self.data["publications"]
        up = sum(p["feed"] == "available" for p in rows)
        self.assertIn(f"{len(self.posts)} recent posts. {up} of {len(rows)} publication feeds were available", self.seen)
        self.assertIn(f"{up} of {len(rows)} publication feeds were available", (ARCHIVE / "feed.xml").read_text("utf-8"))
        self.assertEqual(self.html.count('<article class="card'), len(rows))
        self.assertEqual(self.seen.count("Feed unavailable when checked"), len(rows) - up)

    def test_a_feed_that_could_not_be_read_is_not_called_empty(self):
        # A 404 shows only that the feed was unavailable, not that a publication has no public posts.
        self.assertNotIn("No public posts", self.html)

    def test_it_says_when_the_feeds_were_checked(self):
        self.assertIn(f'<time datetime="{self.data["checked_at"]}">{build_archive.moment(self.data["checked_at"])}</time>',
                      self.html)

    def test_a_publication_with_no_feed_is_not_linked(self):
        for publication in self.data["publications"]:
            with self.subTest(publication=publication["name"]):
                self.assertEqual(f'href="https://{publication["host"]}/"' in self.html, publication["feed"] == "available")

    def test_no_quote_testimonial_or_post_text(self):
        self.assertFalse({t for t, _ in self.page.tags} & {"blockquote", "q", "cite", "iframe", "form", "audio", "video"})
        self.assertNotRegex(self.seen, r"[“”\"]")
        self.assertNotRegex(self.seen.lower(), r"testimonial|review|said|says")

    def test_every_visible_word_is_a_label_or_comes_from_the_data(self):
        want = ["The Archive", f"{len(self.posts)} recent posts. {build_archive.coverage(self.data)} when checked,",
                build_archive.moment(self.data["checked_at"]), ".",
                "Search", "Topic", "All"]
        topics = {p["topic"] for p in self.data["publications"]}
        want += [t for t in build_archive.TOPICS.values() if t in topics]
        for publication in self.data["publications"]:
            want += [publication["name"], publication["topic"]]
            for post in publication["posts"]:
                want += [post["title"], build_archive.day(post["date"])]
            want += [] if publication["posts"] else ["Feed unavailable when checked"]
        self.assertEqual(self.seen, site.norm(" ".join(want + ["LICHFORGE", "RSS"])))

    def test_house_rules(self):
        # Kyle 2026-12-19: the site reads LICHFORGE, not Studio; no em or en dash; no private or suspended name.
        self.assertEqual(re.findall(r"\bstudio\b", self.seen, re.I), [])
        self.assertIsNone(site.DASHES.search(self.html))
        text = (ARCHIVE / "archive.json").read_text(encoding="utf-8") + self.html + (ARCHIVE / "feed.xml").read_text("utf-8")
        self.assertEqual((site.private_words(text), site.suspended_names(text)), ([], []))
        self.assertNotRegex(text.lower(), r"suspended|parked|localhost|/users/")


class Files(Built):
    def test_every_local_ref_resolves_and_nothing_remote_loads(self):
        index = ARCHIVE / "index.html"
        for ref in self.page.refs:
            if not site.remote(ref):
                with self.subTest(ref=ref):
                    self.assertIsNotNone(site.resolve(index, ref))
        for ref in self.page.loads:
            with self.subTest(load=ref):
                self.assertFalse(site.remote(ref))
        self.assertEqual(site.css_urls((ARCHIVE / "archive.css").read_text("utf-8")), [])
        self.assertIn("default-src 'none'", self.html)
        self.assertNotRegex(self.html, r"<script>|<style>|\son\w+=|\sstyle=")
        self.assertNotRegex((ARCHIVE / "archive.js").read_text("utf-8"), r"fetch\(|XMLHttp|innerHTML|eval\(|localStorage")

    def test_every_publication_has_its_own_small_logo(self):
        logos = {p["logo"] for p in self.data["publications"]}
        self.assertEqual(len(logos), len(self.data["publications"]))
        self.assertEqual({f"logos/{p.name}" for p in (ARCHIVE / "logos").iterdir()}, logos)
        for logo in logos:
            with self.subTest(logo=logo):
                raw = (ARCHIVE / logo).read_bytes()
                self.assertEqual((raw[:4], raw[8:12]), (b"RIFF", b"WEBP"))
                self.assertLess(len(raw), 30_000)

    def test_the_feed_is_valid_and_lists_the_same_posts(self):
        raw = (ARCHIVE / "feed.xml").read_bytes()
        self.assertEqual(rss_check.check(raw), [])
        items = [(i.findtext("title"), i.findtext("link")) for i in ET.fromstring(raw).iter("item")]
        self.assertEqual(sorted(items), sorted((f'{p["name"]}: {post["title"]}', post["link"]) for p, post in self.posts))
        self.assertEqual({child.tag for i in ET.fromstring(raw).iter("item") for child in i},
                         {"title", "link", "guid", "pubDate"})

    def test_a_rebuild_from_the_data_gives_the_same_bytes(self):
        for name, raw in build_archive.outputs(self.data).items():
            with self.subTest(name=name):
                self.assertEqual(raw, (ARCHIVE / name).read_bytes())


TWO = {"zorvex.substack.com": {"name": "Zorvex Notes", "topic": "AI"},
       "yorvex.substack.com": {"name": "Yorvex", "topic": "AI"}}
CODES = {"ZVX": "zorvex", "YVX": "yorvex", "QQQ": "qorvex", "PPP": "parvex"}
OVERRIDE = "\u202e"


def snapshot(post=None, brand=None, **change):
    """A made-up feed snapshot: one brand with a post and one whose feed gave a 404."""
    first = {"title": "A <b>Title</b> & More", "link": "https://zorvex.substack.com/p/a-title",
             "date": "2026-12-01T12:00:00+00:00", "body": [["p", "\u201cPrivate words\u201d someone said"]], **(post or {})}
    brands = [{"code": "ZVX", "name": "Zorvex Notes", "group": "ai", "subdomain": "zorvex", "logo": "logos/ZVX.png",
               "posts": [first], **(brand or {})},
              {"code": "YVX", "name": "Yorvex", "group": "ai", "subdomain": "yorvex", "logo": "logos/YVX.png", "posts": []}]
    return {"fetched_at": 1797976925, "brands": brands, "excluded": ["QQQ"],
            "parked": [{"code": "PPP", "name": "Parvex"}], "errors": {"YVX": "HTTP 404"}, **change}


class Importer(Built):
    """import_feeds() takes the hourly feed snapshot and keeps only what may be published."""

    def load(self, **change):
        return build_archive.import_feeds(snapshot(**change), CODES, TWO)

    def test_the_post_text_codes_and_excluded_list_are_dropped(self):
        data = self.load()
        self.assertEqual(data["publications"][0]["posts"], [{"title": "A <b>Title</b> & More",
                         "date": "2026-12-01T12:00:00+00:00", "link": "https://zorvex.substack.com/p/a-title"}])
        self.assertNotRegex(json.dumps(data), r"Private words|QQQ|ZVX|PPP|excluded|parked")
        self.assertIn("<span>A &lt;b&gt;Title&lt;/b&gt; &amp; More</span>", build_archive.page(data))
        self.assertEqual(rss_check.check(build_archive.feed(data).encode("utf-8")), [])

    def test_a_feed_error_leaves_no_posts_and_no_link(self):
        data = self.load()
        self.assertEqual([(p["host"], p["feed"]) for p in data["publications"]],
                         [("zorvex.substack.com", "available"), ("yorvex.substack.com", "unavailable")])
        self.assertNotIn("https://yorvex.substack.com", build_archive.page(data))

    def test_a_feed_that_was_read_and_held_nothing_says_so(self):
        html = build_archive.page(self.load(errors={}))
        self.assertEqual((html.count("No posts in the feed when checked"), html.count("Feed unavailable")), (1, 0))

    def test_dates_are_published_in_one_form(self):
        for given in ("2026-12-01 12:00:00+00:00", "2026-12-01T07:00:00-05:00", "2026-12-01x12:00:00.250000+00:00"):
            with self.subTest(given=given):
                data = self.load(post={"date": given})
                self.assertEqual(data["publications"][0]["posts"][0]["date"], "2026-12-01T12:00:00+00:00")

    def test_it_refuses_what_it_cannot_vouch_for(self):
        twice = snapshot()["brands"]
        for why, change in {
            "another site's link": {"post": {"link": "https://example.com/p/a-title"}},
            "a script link": {"post": {"link": "javascript:alert(1)"}},
            "a link with a tracking tail": {"post": {"link": "https://zorvex.substack.com/p/a-title?utm=1"}},
            "an empty title": {"post": {"title": " "}},
            "a title with a quote": {"post": {"title": "\u201cBest page ever\u201d"}},
            "a title with Studio": {"post": {"title": "Zorvex Studio News"}},
            "a title with an em dash": {"post": {"title": "Zorvex \u2014 News"}},
            "a title XML cannot hold": {"post": {"title": "Zorvex\x01News"}},
            "a title with a text-direction trick": {"post": {"title": "Zorvex" + OVERRIDE + "News"}},
            "a date with no zone": {"post": {"date": "2026-12-01T12:00:00"}},
            "a post dated after the check": {"post": {"date": "2030-01-01T00:00:00+00:00"}},
            "a snapshot from the future": {"fetched_at": 4102444800},
            "a strange host": {"brand": {"subdomain": "zorvex.evil/"}},
            "a host not on the roster": {"brand": {"subdomain": "worvex", "posts": []}},
            "a changed name": {"brand": {"name": "Zorvex <i>Notes</i>"}},
            "a changed topic": {"brand": {"group": "news"}},
            "an unknown topic": {"brand": {"group": "x"}},
            "an excluded brand": {"excluded": ["ZVX"]},
            "a parked brand": {"parked": [{"code": "ZVX", "name": "Zorvex Notes"}]},
            "a brand listed twice": {"brands": twice + twice[:1]},
            "a post listed twice": {"brand": {"posts": twice[0]["posts"] * 2}},
            "a roster brand missing": {"brands": twice[:1]},
            "posts beside a feed error": {"errors": {"ZVX": "HTTP 500"}},
            "a row under the other row's code": {"brand": {"code": "YVX", "posts": []}},
            "two rows with their codes swapped": {"brands": [{**twice[0], "code": "YVX", "posts": []},
                                                             {**twice[1], "code": "ZVX"}]},
            "a code the registry does not know": {"brand": {"code": "XXX"}},
            "an error for a brand with no row": {"errors": {"YVX": "HTTP 404", "PPP": "HTTP 404"}},
            "every feed down": {"brand": {"posts": []}, "errors": {"ZVX": "HTTP 503", "YVX": "HTTP 503"}},
        }.items():
            with self.subTest(why=why):
                with self.assertRaises(ValueError):
                    self.load(**copy.deepcopy(change))


class Render(Built):
    """archive.json and the logos pass the same checks again before anything is written."""

    def folder(self, data=None):
        """A copy of the archive's data and logos beside an old page."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        shutil.copytree(ARCHIVE / "logos", folder / "logos")
        (folder / "archive.json").write_text(json.dumps(data or self.data), encoding="utf-8")
        (folder / "index.html").write_text("the old page", encoding="utf-8")
        return folder

    def source(self, edit=lambda rows: None):
        """The committed data as a feed snapshot and a brand registry, after edit(snapshot rows): their paths."""
        rows = [{"code": f"C{n}", "name": p["name"], "group": p["topic"].lower(), "posts": p["posts"], "logo": None,
                 "subdomain": p["host"].split(".")[0]} for n, p in enumerate(self.data["publications"])]
        registry = {"brands": [{"code": row["code"], "subdomain": row["subdomain"]} for row in rows]}
        errors = {row["code"]: "HTTP 404" for row, p in zip(rows, self.data["publications"]) if p["feed"] == "unavailable"}
        edit(rows)
        snap = {"fetched_at": int(dt.datetime.fromisoformat(self.data["checked_at"]).timestamp()), "brands": rows,
                "excluded": [], "parked": [], "errors": errors}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        paths = [Path(tmp.name) / "feeds.json", Path(tmp.name) / "brands.json"]
        for path, value in zip(paths, (snap, registry)):
            path.write_text(json.dumps(value), encoding="utf-8")
        return [str(path) for path in paths]

    def test_a_404_cannot_become_available_by_a_wrong_code(self):
        def borrow(rows):  # codex 2026-12-22: the last row's feed gave a 404; it takes the code of a row that was read
            self.assertEqual((rows[-1]["posts"], bool(rows[0]["posts"])), ([], True))
            rows[-1]["code"] = rows[0]["code"]
        self.refused(self.folder(), ["import", *self.source(borrow)])

    def test_a_registry_that_repeats_a_code_or_address_is_refused(self):
        for extra in ({"code": "C0", "subdomain": "zorvex"}, {"code": "ZVX", "subdomain": None}):
            with self.subTest(extra=extra):
                source, registry = self.source()
                brands = json.loads(Path(registry).read_text(encoding="utf-8"))["brands"]
                extra["subdomain"] = extra["subdomain"] or brands[0]["subdomain"]
                Path(registry).write_text(json.dumps({"brands": brands + [extra]}), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "the registry repeats"):
                    build_archive.main(["import", source, registry], self.folder())

    def refused(self, folder, argv=("render",)):
        with self.assertRaises(ValueError):
            build_archive.main(list(argv), folder)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["archive.json", "index.html", "logos"])
        self.assertEqual((folder / "index.html").read_text(encoding="utf-8"), "the old page")

    def test_an_unedited_copy_renders_the_committed_page(self):
        folder = self.folder()
        self.assertEqual(build_archive.main(["render"], folder), 0)
        self.assertEqual((folder / "index.html").read_bytes(), (ARCHIVE / "index.html").read_bytes())

    def test_the_committed_data_is_exactly_the_roster(self):
        self.assertIs(build_archive.check(self.data), self.data)
        self.assertEqual({p["host"] for p in self.data["publications"]}, set(build_archive.ROSTER))

    def test_an_edited_archive_json_changes_nothing(self):
        def edit(path, value):
            data = copy.deepcopy(self.data)
            at = data
            for key in path[:-1]:
                at = at[key]
            at[path[-1]] = value
            return data
        first = ("publications", 0)
        for why, data in {
            "an off-host link": edit(first + ("posts", 0, "link"), "https://example.com/p/x"),
            "markup in a date": edit(first + ("posts", 0, "date"), '2026-12-01T12:00:00+00:00"><b>'),
            "a date in another form": edit(first + ("posts", 0, "date"), "2026-12-01 12:00:00+00:00"),
            "another logo path": edit(first + ("logo",), "../assets/favicon.png"),
            "markup in a topic": edit(first + ("topic",), '"><script>'),
            "markup in a name": edit(first + ("name",), "<script>"),
            "an unknown feed state": edit(first + ("feed",), "live"),
            "an added field": edit(first + ("body",), "words"),
            "a changed check time": edit(("checked_at",), "today"),
            "a check time in the future": edit(("checked_at",), "2099-01-01T00:00:00+00:00"),
            "a publication dropped": edit(("publications",), self.data["publications"][1:]),
        }.items():
            with self.subTest(why=why):
                self.refused(self.folder(data))

    def test_each_committed_logo_is_the_one_approved_for_its_host(self):
        for host, row in build_archive.ROSTER.items():
            with self.subTest(host=host):
                raw = (ARCHIVE / "logos" / f"{host.split('.')[0]}.webp").read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), row.get("logo_sha256"))
        self.assertEqual(len({row["logo_sha256"] for row in build_archive.ROSTER.values()}), len(build_archive.ROSTER))

    def test_a_wrong_logo_folder_stops_both_commands(self):
        def swap(logos):
            one, two = sorted(logos.iterdir())[:2]
            first, second = one.read_bytes(), two.read_bytes()
            one.write_bytes(second)
            two.write_bytes(first)

        def link(logos):
            one = sorted(logos.iterdir())[0]
            one.unlink()
            one.symlink_to(ARCHIVE / "logos" / one.name)

        source, registry = self.source()
        commands = (["render"], ["import", source, registry])
        for argv in commands:  # with the right logos both work, so the refusals below are about the logos
            with self.subTest(argv=argv[0]):
                folder = self.folder()
                self.assertEqual(build_archive.main(argv, folder), 0)
                self.assertEqual((folder / "index.html").read_bytes(), (ARCHIVE / "index.html").read_bytes())
        for why, spoil in {
            "two logos swapped": swap,
            "a logo missing": lambda logos: sorted(logos.iterdir())[0].unlink(),
            "no logos at all": lambda logos: [p.unlink() for p in logos.iterdir()],
            "an unusable logo": lambda logos: sorted(logos.iterdir())[0].write_bytes(b""),
            "a logo that is a link": link,
            "a logo no publication owns": lambda logos: (logos / "stale.webp").write_bytes(b"x"),
        }.items():
            for argv in commands:
                with self.subTest(why=why, argv=argv[0]):
                    folder = self.folder()
                    spoil(folder / "logos")
                    self.refused(folder, argv)


if __name__ == "__main__":
    unittest.main()
