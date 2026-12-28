#!/usr/bin/env python3
"""Offline checks for the static pages: every local link and asset resolves, and /guild loads nothing remote.

Run: python3 -B -m unittest discover -s scripts -p 'test_site.py'   (standard library only)
"""
import hashlib
import re
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
PAGES = sorted(ROOT.glob("*.html"))
BASE = "b9020c5"  # the live main these preview branches start from (frozen 2026-12-19)
# Kyle's per-page ruling (2026-12-18): the home page invites to the general hub (no WoW rank);
# the guild pages use the guild invite, which grants the WoW guild role.
HUB = "https://discord.gg/7vEH8VWEWU"
GUILD = "https://discord.gg/MRqhZrdRw6"
INVITES = {"index.html": HUB, "guild.html": GUILD, "guide.html": GUILD}
# Words that must never be published (private names), kept only as salted SHA-256 prefixes so this
# public file does not print them. To add a word: hashlib.sha256(SALT + word.lower().encode()).hexdigest()[:24].
SALT = b"lichforge-landing/private-terms/v1:"
PRIVATE = {"05db127153fb85140fe1a460",
           "137e58883774e8da4f9fddff",
           "13e58a00a221921cde30decc",
           "2b2ee2cf8bc077633f263970",
           "458ff473939712d09299eb6a",
           "5c3bf0500b190efe209ef7d1",
           "8926e563bd6cad902fd2c56f",
           "89457577c24bbb3882e08afc",
           "e975aebcc105f5c737530859"}
# Kyle 2026-12-19 ~01:09 ET: the two suspended brands (active=false in ForgeCast's brand registry) are named nowhere
# in the tree. Their codes, names and hosts, lower-cased and run together, are kept only as salted prefixes, as
# PRIVATE is, so this file names neither brand.
SUSPENDED = {"039523b82bd5fe44963d1a1a",
             "215e293a114dacd553e7618b",
             "6495fefbdf0ab9307de386a2",
             "73a6fc584f16809709322eb7",
             "7a2f6ce30052a8a9610ddd39",
             "db471a0f366a40ffed243c8c"}
# Files that predate these branches and are published as they are. r2 rewrites guide.html, so it is checked like a
# new file.
LIVE = {"styles.css", "particles.js", "CNAME", "index.html"}
# Kyle 2026-12-19 ~00:28 ET: "update `/guide` (preserving the `3125ee8` private-name scrub) with the verbatim 9-Rule
# Lichforge Charter below." CHARTER is his charter text, byte for byte, with the promotion words of Rules 2 and 6 changed
# to his 2026-12-26 rule: "7 days if they've chatted, 14 days if quiet, nobody offline 14+ days."
CHARTER = ROOT / "scripts" / "fixtures" / "CHARTER-VERBATIM.txt"
CHARTER_SHA256 = "20b4d5a9535f296508fae93be8c17d427a7fbf41df61c707a33a27a73984b00a"
CHARTER_OPEN = '<section id="charter" class="charter" aria-labelledby="charter-title">'
# Kyle 2026-12-19 ~01:09 ET: "/guide = Charter-Only Public Guild Guide (remove Studio ops dump)". The page shows only
# the charter, with a viewport meta tag and no em dash in its title and heading.
GUIDE_TITLE = "Lichforge WoW guild"  # the old title and heading, less the dash and "Studio operations guide"
VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1">'
GUIDE_DISCORD = f'<p class="sub">Guild Discord: <a href="{GUILD}" target="_blank" rel="noopener noreferrer">discord.gg/MRqhZrdRw6</a></p>'
# Kyle 2026-12-19 ~01:09 ET: /guild's promotions must match Charter Rule 2. Its body is taken from the charter file.
RULE_2 = next(line.strip() for line in CHARTER.read_text(encoding="utf-8").splitlines() if line.startswith("2. "))
RULE_2_BODY = RULE_2.split(". ", 2)[2]  # the words after "2. Respect the ranks. "
# Kyle 2026-12-27: "Fix the website so it shows all six guild ranks." The names and the order are the game's own.
SIX_RANKS = ("      <p>Lichforge has six ranks, from the top: Guild Master, Officer, Ambassador, Veteran, Member and Initiate. "
             "Everyone starts as an Initiate.</p>")
SCRUB = "3125ee8"  # guide.html: the daily recap job described without naming its two characters
NOV23 = "efcd156"  # "Lichforge landing page (built from 3cfaf55)", 2026-11-23 16:38 ET: the one Nov 23 commit
DASHES = re.compile(r"[–—]|&[mn]dash;|&#(8211|8212|x201[34]);", re.I)
UNPUBLISHED = re.compile(r"DEPLOY_READY_MANIFEST_[0-9-]+\.md")  # kept out of the deploy commit


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.refs, self.ids, self.tags, self.loads = [], set(), [], []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append((tag, a))
        if a.get("id"):
            self.ids.add(a["id"])
        for key in ("href", "src"):
            if a.get(key) and not (tag == "meta"):
                self.refs.append(a[key])
        for part in (a.get("srcset") or "").split(","):
            if part.strip():
                self.refs.append(part.split()[0])
        if tag in ("script", "img", "iframe", "source", "audio", "video") and a.get("src"):
            self.loads.append(a["src"])
        if tag == "link" and a.get("href") and a.get("rel") != "canonical":
            self.loads.append(a["href"])


def norm(text):
    return re.sub(r"\s+", " ", text).strip()


class Visible(HTMLParser):
    """A page's visible text, whitespace-normalised: everything outside head, script, style and template."""
    SKIP = {"head", "script", "style", "template", "noscript"}

    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.depth, self.parts = 0, []
        self.feed(text)
        self.close()
        self.text = norm(" ".join(self.parts))

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if not self.depth:
            self.parts.append(data)


class Lists(HTMLParser):
    """Every <ol> on a page, each as the whitespace-normalised text of its <li> items."""

    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.ols, self.item = [], None
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "ol":
            self.ols.append([])
        elif tag == "li" and self.ols:
            self.item = []

    def handle_endtag(self, tag):
        if tag == "li" and self.item is not None:
            self.ols[-1].append(norm("".join(self.item)))
            self.item = None

    def handle_data(self, data):
        if self.item is not None:
            self.item.append(data)


def remote(ref):
    return ref.startswith("//") or urlsplit(ref).scheme not in ("", "file")


def resolve(page, ref):
    """The file GitHub Pages would serve for a local ref, or None."""
    path = unquote(urlsplit(ref).path)
    if not path:
        return page
    target = (ROOT / path.lstrip("/")) if path.startswith("/") else (page.parent / path)
    for candidate in (target, target.with_name(target.name + ".html"), target / "index.html"):
        if candidate.is_file() and ROOT in candidate.resolve().parents:
            return candidate
    return None


def css_urls(css):
    return re.findall(r"""url\(\s*['"]?([^'")]+)""", css) + re.findall(r"""@import\s+['"]([^'"]+)""", css)


def at(rev, name):
    try:
        return subprocess.run(["git", "show", f"{rev}:{name}"], cwd=ROOT, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None


def at_base(name):
    return at(BASE, name)


class Links(unittest.TestCase):
    def test_every_local_link_and_asset_resolves(self):
        self.assertIn(ROOT / "guild.html", PAGES)
        for page in PAGES:
            parsed = Page(page.read_text(encoding="utf-8"))
            for ref in parsed.refs:
                if remote(ref) or ref.startswith(("mailto:", "tel:")):
                    continue
                with self.subTest(page=page.name, ref=ref):
                    target = resolve(page, ref)
                    self.assertIsNotNone(target, f"{ref} does not resolve")
                    fragment = urlsplit(ref).fragment
                    if fragment and target.suffix == ".html":
                        self.assertIn(fragment, Page(target.read_text(encoding="utf-8")).ids)

    def test_stylesheet_urls_resolve(self):
        for sheet in ROOT.glob("*.css"):
            for ref in css_urls(sheet.read_text(encoding="utf-8")):
                if not ref.startswith("data:"):
                    with self.subTest(sheet=sheet.name, ref=ref):
                        self.assertFalse(remote(ref), "stylesheets load nothing remote")
                        self.assertIsNotNone(resolve(sheet, ref))

    def test_the_resolver_refuses_missing_and_escaping_paths(self):
        page = ROOT / "index.html"
        for ref in ("missing.png", "../outside.html", "/nope", "assets/projects/none.jpg"):
            with self.subTest(ref=ref):
                self.assertIsNone(resolve(page, ref))
        self.assertEqual(resolve(page, "guild"), ROOT / "guild.html")
        self.assertEqual(resolve(page, "/guild"), ROOT / "guild.html")


class Guild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = (ROOT / "guild.html").read_text(encoding="utf-8")
        cls.page = Page(cls.text)
        cls.words = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", cls.text))

    def test_loads_nothing_remote(self):
        self.assertTrue(self.page.loads)
        for ref in self.page.loads:
            with self.subTest(ref=ref):
                self.assertFalse(remote(ref), f"{ref} is an external load")
        self.assertNotRegex(self.text, r"@import|fonts\.googleapis|cdn\.|unpkg|jsdelivr")
        for tag, a in self.page.tags:
            if tag == "a" and remote(a.get("href", "")):
                with self.subTest(href=a["href"]):
                    self.assertEqual(a["href"], GUILD)
                    self.assertIn("noopener", a.get("rel", ""))

    def test_matches_the_site_and_is_responsive(self):
        self.assertIn('<html lang="en">', self.text)
        self.assertRegex(self.text, r'<meta name="viewport" content="width=device-width, initial-scale=1(\.0)?"')
        sheets = [a["href"] for t, a in self.page.tags if t == "link" and a.get("rel") == "stylesheet"]
        self.assertEqual(sheets, ["styles.css", "guild.css"])
        self.assertRegex((ROOT / "guild.css").read_text(encoding="utf-8"), r"@media \(max-width: \d+px\)")
        self.assertEqual(sum(1 for t, _ in self.page.tags if t == "h1"), 1)

    def test_covers_groups_promotions_and_add_ons(self):
        self.assertTrue({"groups", "promotions", "add-ons", "discord"} <= self.page.ids)
        for anchor in ("#groups", "#promotions", "#add-ons"):
            self.assertIn(f'href="{anchor}"', self.text)

    def test_promotions_are_charter_rule_two_and_promise_only_its_day_counts(self):
        # Kyle 2026-12-26: "7 days if they've chatted, 14 days if quiet, nobody offline 14+ days." Rule 2 says it, once.
        self.assertTrue(RULE_2_BODY.startswith("Initiates become Members after 7 days in the guild if they have spoken in "
                                               "guild chat, or after 14 days if they are quiet. Nobody who has been offline "
                                               "for 14 days or more is promoted"))
        self.assertEqual(Visible(self.text).text.count(RULE_2_BODY), 1)
        self.assertEqual(re.findall(r"\b\d+\s*(?:days?|weeks?)\b", self.text, re.I), ["7 days", "14 days", "14 days"])
        for old in ("time served", "Silent members", "required for promotion"):
            self.assertNotIn(old, self.words + CHARTER.read_text(encoding="utf-8"))
        self.assertNotIn("toward the wait", self.words)
        for fact in ("Initiate", "Member", "Veteran", "Officer", "Friday", "7 PM ET"):
            with self.subTest(fact=fact):
                self.assertIn(fact, self.words)

    def test_promotions_name_all_six_ranks(self):
        self.assertEqual(self.text.splitlines().count(SIX_RANKS), 1)
        self.assertNotIn("five default WoW ranks", self.words)

    def test_the_friday_list_keeps_a_gap_under_rule_two(self):
        # The rank table used to space the Friday list from the words above it. With the table gone, a list right
        # after a paragraph is spaced the way a paragraph after a paragraph is.
        promotions = self.text[self.text.index('id="promotions"'):self.text.index('id="add-ons"')]
        self.assertRegex(promotions, rf'<p>{re.escape(RULE_2_BODY)}</p>\s*<ul class="rules">')
        sheet = (ROOT / "guild.css").read_text(encoding="utf-8")
        css = dict(re.findall(r"(?m)^([.\w][^{}\n]*?) \{ ([^{}\n]*) \}$", sheet))  # one-line rules outside @media
        self.assertEqual(css[".panel p + p"], "margin-top: .8rem;")
        self.assertEqual(css.get(".panel p + .rules"), css[".panel p + p"])

    def test_dispatch_one_lists_the_ambassadors_and_holds_the_bank_tiers(self):
        part = self.text[self.text.index('id="dispatch"'):self.text.index('id="groups"')]
        self.assertIn("Meet Our First &lt;Lichforge&gt; Guild Ambassadors: Friendly Faces, Real Life First.", part)
        for name in ("Vacant Heals", "Vacant Shadow", "Vacant Tanks", "Johnny Toobad", "Ribeye Riddim", "Mikhaeus Unhallowed",
                     "Frost Galestrike", "Frost Nightwind", "Frost Blacksling"):
            self.assertEqual(part.count(name), 1, name)
        self.assertEqual(part.count("Active Ambassador"), 1)
        self.assertEqual(part.count("Invited - Opt-in as IRL schedule allows"), 3)
        # The tiers disagree with Charter Rules 2 and 3, so they wait for Kyle.
        self.assertNotRegex(part, r"stacks/day|14d|Bank")

    def test_add_ons_are_the_ones_in_the_recommend_post(self):
        for name in ("OneForAll", "QuestTogether", "Social Diary", "Spoken"):
            with self.subTest(name=name):
                self.assertIn(name, self.words)

    def test_the_casual_guild_page_has_no_raid_words(self):
        # Kyle 2026-12-19 ~00:28 ET: Option B is the "current `b9020c5` splash without `/guild` raid words".
        section = self.text[self.text.index('id="groups"'):self.text.index('id="promotions"')]
        self.assertNotRegex(section, r"\b\d{1,2}(:\d{2})?\s?(AM|PM)\b")
        self.assertIn("Lichforge is a casual guild for questing, dungeons and crafting. Guild news goes up in", self.words)
        self.assertEqual(re.findall(r"\braid(?:s|ing)?\b", self.text, re.I), [])  # the whole file: text, meta, alt
        self.assertNotIn("raid", self.text.lower())


class Home(unittest.TestCase):
    """Kyle 2026-12-19 ~00:28 ET: Option A is the "restored Nov 23 two-element snow-and-smoke splash"."""

    @classmethod
    def setUpClass(cls):
        cls.text = (ROOT / "index.html").read_text(encoding="utf-8")
        cls.page = Page(cls.text)

    def test_two_elements_the_logo_and_join_our_discord(self):
        tags = self.page.tags
        self.assertEqual([a["href"] for t, a in tags if t == "a"], [HUB])
        self.assertEqual([(a["src"], a.get("alt")) for t, a in tags if t == "img"],
                         [("assets/lichforge-logo.png", "Lichforge")])
        self.assertEqual(Visible(self.text).text, "JOIN OUR DISCORD")
        self.assertFalse({t for t, _ in tags} & {"section", "footer", "nav", "header", "h1", "h2", "h3", "p", "ul", "ol"})

    def test_the_snow_and_smoke_layers_and_their_script(self):
        tags = self.page.tags
        self.assertEqual([a.get("class") for t, a in tags if t == "div"], ["backdrop", "mist", "mist mist--two"])
        self.assertEqual([a.get("id") for t, a in tags if t == "canvas"], ["atmosphere"])
        self.assertEqual([a.get("src") for t, a in tags if t == "script"], ["particles.js"])

    def test_keeps_the_link_preview_logo_and_names_no_raid_dash_or_inactive_brand(self):
        self.assertIn('<meta property="og:image" content="https://lichforge.studio/assets/lichforge-og.png" />', self.text)
        self.assertNotIn("\u2014", self.text)
        self.assertNotIn("raid", self.text.lower())
        self.assertNotRegex(self.text.lower(), r"worlds|project")
        self.assertEqual(suspended_names(self.text), [])


class Invites(unittest.TestCase):
    def test_each_page_links_its_own_invite_and_never_the_other(self):
        self.assertEqual(sorted(p.name for p in PAGES), sorted(INVITES))
        for name, mine in INVITES.items():
            text = (ROOT / name).read_text(encoding="utf-8")
            links = [a["href"] for t, a in Page(text).tags if t == "a" and "discord.gg/" in a.get("href", "")]
            other = ({HUB, GUILD} - {mine}).pop()
            with self.subTest(page=name):
                self.assertEqual(links, [mine])
                self.assertNotIn(other.rsplit("/", 1)[1], text)


class Charter(unittest.TestCase):
    """Kyle 2026-12-19 ~00:28 ET: /guide carries the verbatim 9-Rule Lichforge Charter. ~01:09 ET: and nothing else."""

    @classmethod
    def setUpClass(cls):
        cls.raw = CHARTER.read_bytes()
        cls.lines = [norm(line) for line in cls.raw.decode("utf-8").splitlines() if line.strip()]
        cls.rules = [line for line in cls.lines if re.match(r"[1-9]\. ", line)]
        cls.html = (ROOT / "guide.html").read_text(encoding="utf-8")
        cls.seen = Visible(cls.html).text

    def test_the_copy_is_kyles_text_byte_for_byte(self):
        self.assertEqual(hashlib.sha256(self.raw).hexdigest(), CHARTER_SHA256)
        self.assertEqual([rule.split(".")[0] for rule in self.rules], [str(n) for n in range(1, 10)])
        self.assertEqual(len(self.lines), 14)  # the title, two lines, the heading, nine rules, the closing line
        self.assertIsNone(DASHES.search(self.raw.decode("utf-8")))

    def test_guide_shows_every_charter_line_verbatim_in_order(self):
        at = -1
        for line in self.lines:
            with self.subTest(line=line[:48]):
                self.assertIn(line, self.seen)
                found = self.seen.find(line, at + 1)
                self.assertGreater(found, at, "out of order")
                at = found

    def test_the_nine_rules_are_the_pages_one_ordered_list(self):
        self.assertEqual(Lists(self.html).ols, [self.rules])

    def test_the_charter_is_one_section_holding_only_the_charter(self):
        self.assertEqual(self.html.count(CHARTER_OPEN), 1)
        block = self.html[self.html.index(CHARTER_OPEN):]
        block = block[:block.index("</section>") + len("</section>")]
        self.assertEqual(Visible(block).text, " ".join(self.lines))  # Kyle's words and no others
        self.assertIsNone(DASHES.search(block), "no em or en dash in the new copy")

    def test_guide_shows_the_charter_and_its_chrome_and_nothing_else(self):
        # Kyle 2026-12-19 ~01:09 ET: "/guide displays ONLY the 9-Rule Lichforge Charter cleanly."
        self.assertEqual(self.seen, " ".join([GUIDE_TITLE, "Guild Discord: discord.gg/MRqhZrdRw6"] + self.lines))
        for old in ("build_guide", "scheduled jobs", "Verified documentation", "Source verification", "Source manifest"):
            with self.subTest(old=old):
                self.assertNotIn(old, self.html)  # the Studio operations guide is gone, markup and all

    def test_guide_has_a_viewport_and_no_dash_in_its_title_or_heading(self):
        self.assertIn(VIEWPORT, self.html)
        self.assertEqual(re.findall(r"<title>(.*?)</title>", self.html), [GUIDE_TITLE])
        self.assertEqual(re.findall(r"<h1>(.*?)</h1>", self.html), [GUIDE_TITLE])
        self.assertIsNone(DASHES.search(self.html), "no em or en dash anywhere on /guide")


def mark(word):
    return hashlib.sha256(SALT + word.lower().encode()).hexdigest()[:24]


def private_words(text, hashes=PRIVATE):
    words = {w.lower() for w in re.findall(r"[A-Za-z0-9]+", text)}
    return sorted(w for w in words if mark(w) in hashes)


def suspended_names(text, hashes=SUSPENDED):
    """Each word, or run of two or three words written together, that is a suspended brand's code, name or host."""
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9]+", text)]
    runs = set(words) | {"".join(words[i:i + n]) for n in (2, 3) for i in range(len(words) - n + 1)}
    return sorted(run for run in runs if mark(run) in hashes)


class NothingPrivate(unittest.TestCase):
    def files(self):
        return [p for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts
                and p.relative_to(ROOT).as_posix() not in LIVE and not UNPUBLISHED.fullmatch(p.name) and p.suffix not in (".png", ".jpg", ".webp", ".ico")]

    def test_no_new_file_holds_a_private_name_path_or_id(self):
        self.assertIn(ROOT / "guild.html", self.files())
        for path in self.files():
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                self.assertEqual(len(private_words(text)), 0, "private words (a count; the words are never printed)")
                if path.is_relative_to(ROOT / "pubs"):  # Steam's public news addresses hold an 18-digit number
                    text = re.sub(r"https://store\.steampowered\.com/news/app/\d+/view/\d+", "", text)
                if path != Path(__file__).resolve():  # this file spells out the pattern itself
                    self.assertNotRegex(text, r"/Users/|/home/|WTF/Account|\b\d{17,20}\b")

    def test_no_page_holds_a_private_word(self):
        # LIVE spares the published pages the path and id check above, never this one.
        self.assertIn(ROOT / "guide.html", PAGES)
        for page in PAGES:
            with self.subTest(page=page.name):
                text = page.read_text(encoding="utf-8")
                self.assertEqual(len(private_words(text)), 0, "private words (a count; the words are never printed)")

    def test_the_word_check_catches_its_words(self):
        # A made-up sentinel stands in for a private word, so this public file names none.
        self.assertEqual(mark("Zorvexquill"), "34a4ea5d73cee28205c189e2")  # salted, as PRIVATE is
        hashes = PRIVATE | {mark("Zorvexquill")}
        self.assertEqual(private_words("Raid lead: ZORVEXQUILL.", hashes), ["zorvexquill"])
        self.assertEqual(private_words("Raid lead: Zorvexquill.", PRIVATE), [])
        self.assertEqual(private_words("Initiate Member Veteran Officer", hashes), [])
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{24}", h) for h in PRIVATE) and len(PRIVATE) == 9)


class NoSuspendedBrand(unittest.TestCase):
    """Kyle 2026-12-19 ~01:09 ET: delete the unused card art and give the test fixtures active brands."""

    def test_no_file_name_or_text_in_the_tree_names_a_suspended_brand(self):
        files = [p for p in ROOT.rglob("*") if p.is_file() and not {".git", "__pycache__"} & set(p.parts)]
        self.assertIn(ROOT / "scripts" / "fixtures" / "brands.json", files)
        for path in files:
            rel = path.relative_to(ROOT).as_posix()
            with self.subTest(path=rel):
                self.assertEqual(suspended_names(rel), [], "in the file's path")
                if path.suffix not in (".png", ".jpg", ".webp", ".ico"):
                    self.assertEqual(suspended_names(path.read_text(encoding="utf-8")), [], "in the file's text")

    def test_the_name_check_catches_codes_names_and_hosts(self):
        # A made-up brand stands in, so this file names neither suspended one.
        self.assertEqual(mark("zorvexquillgazette"), "d022676f76f754dd974ad54e")  # salted, as SUSPENDED is
        hashes = {mark("zqg"), mark("zorvexquillgazette")}
        self.assertEqual(suspended_names("The Zorvex Quill Gazette (ZQG): zorvex-quill-gazette.example", hashes),
                         ["zorvexquillgazette", "zqg"])
        self.assertEqual(suspended_names("assets/projects/zorvex-quill-gazette.png", hashes), ["zorvexquillgazette"])
        self.assertEqual(suspended_names("Zorvex alone, a quill, zqgx", hashes), [])
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{24}", h) for h in SUSPENDED) and len(SUSPENDED) == 6)


class NoStudio(unittest.TestCase):
    """Kyle 2026-12-19 ~01:09 ET: "On Option A (restored Nov 23 two-element snow-and-smoke splash), keep the logo and
    footer reading `LICHFORGE` (without `STUDIO`); keep Option B alongside it for visual comparison in the morning." """

    def test_option_a_reads_lichforge_with_no_studio(self):
        for page in PAGES:
            text = page.read_text(encoding="utf-8")
            with self.subTest(page=page.name):
                self.assertEqual(re.findall(r"\bstudio\b", Visible(text).text, re.I), [])  # the domain is not text
                alts = [a.get("alt", "") for t, a in Page(text).tags if t == "img"]
                self.assertEqual([alt for alt in alts if "studio" in alt.lower()], [])
        guild = (ROOT / "guild.html").read_text(encoding="utf-8")
        self.assertEqual([Visible(f).text for f in re.findall(r"<footer>(.*?)</footer>", guild, re.S)], ["LICHFORGE"])
        logo = [a["alt"] for t, a in Page(guild).tags if t == "img" and a.get("class") == "guild-logo"]
        self.assertEqual(logo, ["Lichforge home"])  # the logo links home


@unittest.skipIf(at_base("index.html") is None, "needs git and the base commit")
class ExistingPages(unittest.TestCase):
    def diff(self, name):
        before = at_base(name).decode("utf-8").splitlines()
        after = (ROOT / name).read_text(encoding="utf-8").splitlines()
        return [l for l in before if l not in after], [l for l in after if l not in before], len(after) - len(before)

    def test_index_drops_only_the_hub_section(self):
        removed, added, grew = self.diff("index.html")
        base = at_base("index.html").decode("utf-8").splitlines()
        start = base.index('  <section class="worlds" aria-labelledby="worlds-title">')
        end = base.index("  </section>", start) + 1
        self.assertEqual((added, removed), ([], base[start:end]))
        self.assertEqual(grew, start - end - 1)  # the section and the blank line after it

    def test_index_is_nov_23s_but_for_the_hub_invite_and_the_link_preview_logo(self):
        nov23 = at(NOV23, "index.html").decode("utf-8").splitlines()
        now = (ROOT / "index.html").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(now), len(nov23))
        self.assertEqual([(old, new) for old, new in zip(nov23, now) if old != new], [
            ('  <meta property="og:image" content="https://lichforge.studio/assets/lichforge-logo.png" />',
             '  <meta property="og:image" content="https://lichforge.studio/assets/lichforge-og.png" />'),
            (f'      href="{GUILD}"', f'      href="{HUB}"')])
        self.assertEqual((ROOT / "particles.js").read_bytes(), at(NOV23, "particles.js"))

    def test_guild_drops_its_raid_words_its_day_count_promotions_and_studio(self):
        base = at_base("guild.html").decode("utf-8").splitlines()
        # Guild Dispatch #1 (KYLE-SOURCE-20261223-0045 #2) is one whole section of its own; the rest of the page is compared.
        now = (ROOT / "guild.html").read_text(encoding="utf-8")
        rest, sections = re.subn(r'    <section id="dispatch".*?</section>\n\n', "", now, flags=re.S)
        self.assertEqual(sections, 1)
        after = rest.splitlines()
        removed, added, grew = [l for l in base if l not in after], [l for l in after if l not in base], len(after) - len(base)
        start = base.index('      <div class="table-wrap">')
        table = base[start:base.index("      </div>", start) + 1]  # the rank table and its 7, 14 and 28 days
        raid = [line for line in base if ", with no endgame raiding" in line]
        wait = [line for line in base if "counts toward the wait" in line]
        logo = [line for line in base if 'alt="Lichforge Studio home"' in line]
        five = [line for line in base if "five default WoW ranks" in line]
        footer = [line for line in base if line.strip().startswith("<footer>")]
        self.assertEqual((len(raid), len(table), len(wait), len(logo), len(five), len(footer)), (1, 12, 1, 1, 1, 1))
        self.assertEqual(removed, logo + raid + five + table + wait + footer)
        self.assertEqual(added, [logo[0].replace("Lichforge Studio home", "Lichforge home"),
                                 raid[0].replace(", with no endgame raiding", ""), SIX_RANKS, f"      <p>{RULE_2_BODY}</p>",
                                 "    <footer>LICHFORGE</footer>"])
        self.assertEqual(grew, len(added) - len(removed))

    def test_guide_keeps_only_its_frame_and_discord_line_and_adds_only_the_charter(self):
        base = at_base("guide.html").decode("utf-8").splitlines()
        now = (ROOT / "guide.html").read_text(encoding="utf-8").splitlines()
        start = now.index(CHARTER_OPEN)
        block = now[start:now.index("</section>", start) + 1]
        css = [line for line in now if line.startswith(".charter")]
        self.assertEqual(len(css), 3)
        self.assertEqual([line for line in now if line not in base],
                         [VIEWPORT, f"<title>{GUIDE_TITLE}</title>"] + css + [f"<h1>{GUIDE_TITLE}</h1>"] + block)
        kept_css = [line for line in base if line.startswith(("body {", "h1 {", "h2 {", "h3 {", ".sub {"))]
        self.assertEqual(len(kept_css), 5)
        self.assertEqual([line for line in now if line in base],
                         ["<!DOCTYPE html>", '<html lang="en">', "<head>", '<meta charset="utf-8">', "<style>"]
                         + kept_css + ["</style>", "</head>", "<body>", GUIDE_DISCORD, "</body>", "</html>"])

    def test_the_3125ee8_private_name_scrub_stands(self):
        # Kyle 2026-12-19 ~01:09 ET took the Studio operations guide off /guide, and with it the 3 lines 3125ee8 wrote
        # there. The 3 lines it removed must stay gone.
        diff = subprocess.run(["git", "diff", "--unified=0", f"{SCRUB}^", SCRUB, "--", "guide.html"], cwd=ROOT,
                              capture_output=True, text=True, check=True).stdout.splitlines()
        wrote = [line[1:] for line in diff if line.startswith("+") and not line.startswith("+++")]
        dropped = [line[1:] for line in diff if line.startswith("-") and not line.startswith("---")]
        self.assertEqual((len(wrote), len(dropped)), (3, 3))
        lines = (ROOT / "guide.html").read_text(encoding="utf-8").splitlines()
        self.assertFalse(any(line in lines for line in dropped), "a line the scrub removed is back (never printed)")

    def test_styles_scripts_and_cname_are_untouched(self):
        for name in ("styles.css", "particles.js", "CNAME"):
            with self.subTest(name=name):
                self.assertEqual((ROOT / name).read_bytes(), at_base(name))

    def test_guild_css_gains_only_the_gap_under_rule_two(self):
        now = (ROOT / "guild.css").read_text(encoding="utf-8")
        gap = ".panel p + .rules { margin-top: .8rem; }\n"
        self.assertEqual(now.count(gap), 1)
        self.assertIn(".rules { padding-left: 1.2rem; display: grid; gap: .5rem; }\n" + gap, now)
        self.assertEqual(now.replace(gap, "").encode("utf-8"), at_base("guild.css"))


if __name__ == "__main__":
    unittest.main()
