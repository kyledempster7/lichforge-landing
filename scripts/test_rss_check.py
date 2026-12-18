#!/usr/bin/env python3
"""RSS 2.0 checker: schema, links and encoding, run against one synthetic fixture per brand.

Run: python3 -B -m unittest discover -s scripts -p 'test_rss*.py'   (standard library only)
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rss_check  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
BRANDS = json.loads((FIXTURES / "brands.json").read_text(encoding="utf-8"))
GOOD = (FIXTURES / "rss" / "twe.xml").read_bytes()


def swap(old, new, data=GOOD):
    assert data.count(old) >= 1, old
    return data.replace(old, new, 1)


class BrandFixtures(unittest.TestCase):
    def test_one_fixture_per_brand_and_no_others(self):
        ids = [b["id"] for b in BRANDS["brands"]]
        self.assertEqual(len(ids), 21)
        self.assertEqual(sorted(p.stem for p in (FIXTURES / "rss").glob("*.xml")), sorted(ids))

    def test_every_brand_fixture_passes(self):
        for brand in BRANDS["brands"]:
            with self.subTest(brand=brand["id"]):
                data = (FIXTURES / "rss" / f"{brand['id']}.xml").read_bytes()
                self.assertEqual(rss_check.check(data), [])
                self.assertIn(brand["name"].encode("utf-8"), data)

    def test_fixtures_say_they_are_synthetic(self):
        for path in (FIXTURES / "rss").glob("*.xml"):
            with self.subTest(path=path.name):
                self.assertIn(b"Synthetic fixture", path.read_bytes())


class Encoding(unittest.TestCase):
    def test_declared_encoding_must_be_utf8(self):
        bad = swap(b'encoding="UTF-8"', b'encoding="ISO-8859-1"')
        self.assertIn("encoding", " ".join(rss_check.check(bad)))
        self.assertEqual(rss_check.check(swap(b'encoding="UTF-8"', b'encoding="utf-8"')), [])

    def test_bytes_must_be_utf8(self):
        problems = rss_check.check(swap("é".encode("utf-8"), b"\xe9"))
        self.assertTrue(any(p.startswith("encoding") for p in problems), problems)

    def test_no_declaration_means_utf8_and_passes(self):
        self.assertEqual(rss_check.check(GOOD.split(b"?>", 1)[1].lstrip()), [])

    def test_doctype_and_entities_are_refused_before_parsing(self):
        laughs = (b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE rss [<!ENTITY a "aaaaaaaaaa">'
                  b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>')
        problems = rss_check.check(laughs + GOOD.split(b"?>", 1)[1].replace(b"Second post", b"&b;"))
        self.assertEqual(problems, ["xml: DOCTYPE and ENTITY declarations are not allowed in a feed"])
        external = swap(b"<rss ", b'<!DOCTYPE rss SYSTEM "file:///etc/passwd"><rss ')
        self.assertEqual(rss_check.check(external), ["xml: DOCTYPE and ENTITY declarations are not allowed in a feed"])

    def test_utf16_without_a_bom_is_refused_before_parsing(self):
        doc = ('<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE rss [<!ENTITY e "expanded">]>\n'
               '<rss version="2.0"><channel><title>&e;</title><link>https://example.com/twe/</link>'
               '<description>D</description></channel></rss>')
        for codec in ("utf-16-le", "utf-16-be"):
            for data in (doc.encode(codec), GOOD.decode("utf-8").encode(codec)):
                with self.subTest(codec=codec, dtd=b"E\x00N" in data or b"\x00E\x00N" in data):
                    self.assertEqual(rss_check.check(data), ["encoding: not UTF-8 text (it holds NUL bytes)"])

    def test_not_well_formed(self):
        problems = rss_check.check(swap(b"</channel>", b""))
        self.assertTrue(problems and problems[0].startswith("xml"), problems)


class Schema(unittest.TestCase):
    def says(self, data, text):
        problems = rss_check.check(data)
        self.assertTrue(any(text in p for p in problems), problems)

    def test_root_and_version(self):
        self.says(swap(b'version="2.0"', b'version="0.91"'), 'rss version="2.0"')
        self.says(swap(b"<rss ", b"<feed ").replace(b"</rss>", b"</feed>"), 'rss version="2.0"')

    def test_exactly_one_channel(self):
        self.says(swap(b"</channel>", b"</channel><channel><title>x</title></channel>"), "one <channel>")

    def test_channel_needs_title_link_and_description(self):
        start = GOOD.index(b"<channel>")
        for tag in (b"title", b"link", b"description"):
            with self.subTest(tag=tag):
                at = GOOD.index(b"<" + tag + b">", start)
                end = GOOD.index(b"</" + tag + b">", at) + len(tag) + 3
                self.says(GOOD[:at] + GOOD[end:], f"channel needs <{tag.decode()}>")

    def test_item_needs_title_or_description(self):
        item = b"<item><link>https://example.com/twe/x</link></item>"
        self.says(swap(b"</channel>", item + b"</channel>"), "needs <title> or <description>")
        self.assertEqual(rss_check.check(swap(b"</channel>", b"<item><title>Only a title</title></item></channel>")), [])

    def test_dates_are_rfc822(self):
        self.says(swap(b"<lastBuildDate>", b"<lastBuildDate>2026-12-18 "), "lastBuildDate")
        self.says(swap(b"<pubDate>", b"<pubDate>yesterday "), "pubDate")
        # Shapes email.utils accepts but RFC 822 does not: no zone, long names, a colon in the offset.
        for loose in (b"17 Dec 2026 15:30:00", b"Thursday, 17 Dec 2026 15:30:00 -0500",
                      b"Thu, 17 December 2026 15:30:00 -0500", b"Thu, 17 Dec 2026 15:30:00 +05:00"):
            with self.subTest(date=loose):
                self.says(swap(b"Thu, 17 Dec 2026 15:30:00 -0500", loose), "pubDate")

    def test_guids_are_unique_and_permalinks_are_urls(self):
        item = GOOD[GOOD.index(b"<item>"):GOOD.index(b"</item>") + 7]
        self.says(swap(b"</channel>", item + b"</channel>"), "duplicate guid")
        self.says(swap(b'<guid isPermaLink="true">https://', b"<guid>not a url "), "guid")
        self.assertEqual(rss_check.check(swap(b'<guid isPermaLink="true">https://', b'<guid isPermaLink="false">tag:')), [])
        self.says(swap(b'<guid isPermaLink="true">https://', b'<guid isPermaLink="TRUE">not a url '), "guid")

    def test_enclosure_needs_url_length_and_type(self):
        self.says(swap(b' length="', b' length="big'), "enclosure length")
        self.says(swap(b' length="1048576"', ' length="²"'.encode("utf-8")), "enclosure length")
        self.says(swap(b'type="audio/mpeg"', 'type="audio/mpég"'.encode("utf-8")), "enclosure type")
        self.says(swap(b' type="audio/mpeg"', b''), "enclosure type")
        self.says(swap(b'<enclosure url="https://', b'<enclosure url="ftp://'), "enclosure url")


class Links(unittest.TestCase):
    def test_links_must_be_absolute_http_urls(self):
        start = GOOD.index(b"<item>")
        old = GOOD[GOOD.index(b"<link>", start):GOOD.index(b"</link>", start) + 7]
        for bad in (b"/posts/relative", b"javascript:alert(1)", b"https://example.com/has space",
                    b"https://", b"mailto:someone@example.com", b"http://[::1",
                    b"http://example.com:99a/", b"http://./x", b"https://.example.com/"):
            with self.subTest(bad=bad):
                problems = rss_check.check(swap(old, b"<link>" + bad + b"</link>"))
                self.assertTrue(any("item 1 link" in p for p in problems), problems)

    def test_one_link_per_channel_and_item(self):
        for data in (swap(b"<link>https://example.com/twe/</link>",
                          b"<link>https://example.com/twe/</link><link>javascript:alert(1)</link>"),
                     swap(b"<guid isPermaLink", b"<link>https://example.com/twe/again</link><guid isPermaLink")):
            problems = rss_check.check(data)
            self.assertTrue(any("one <link>" in p for p in problems), problems)

    def test_channel_and_self_links_are_checked(self):
        self.assertTrue(rss_check.check(swap(b"<link>https://example.com/twe/</link>", b"<link>twe</link>")))
        problems = rss_check.check(swap(b'href="https://example.com/twe/feed.xml"', b'href="//example.com/twe/feed.xml"'))
        self.assertTrue(any("atom:link" in p for p in problems), problems)

    def test_escaped_ampersands_in_query_strings_pass(self):
        self.assertIn(b"&amp;", GOOD)
        self.assertEqual(rss_check.check(GOOD), [])


class CommandLine(unittest.TestCase):
    def run_cli(self, *paths):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = rss_check.main([str(p) for p in paths])
        return code, out.getvalue()

    def test_all_fixtures_pass_from_the_command_line(self):
        code, out = self.run_cli(*sorted((FIXTURES / "rss").glob("*.xml")))
        self.assertEqual(code, 0)
        self.assertEqual(out.count("PASS"), 21)

    def test_one_bad_feed_fails_the_run_and_names_the_problem(self):
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "bad.xml"
            bad.write_bytes(swap(b'version="2.0"', b'version="1.0"'))
            code, out = self.run_cli(FIXTURES / "rss" / "twe.xml", bad)
            self.assertEqual(code, 1)
            self.assertIn("FAIL", out)
            self.assertIn("bad.xml", out)
            code, out = self.run_cli(Path(folder) / "missing.xml")
            self.assertEqual(code, 1)
            self.assertIn("missing.xml", out)


if __name__ == "__main__":
    unittest.main()
