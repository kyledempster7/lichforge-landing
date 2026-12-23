"""Click through the live /pubs site from outside, signed in to nothing.
  pubs_e2e.py --run ID [--site URL] [--writes] [--shots DIR]
Without --writes the poll, like and subscribe steps are reported as SKIPPED, never as passed."""
import argparse
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument("--run", required=True)
ap.add_argument("--site", default="https://lichforge.studio")
ap.add_argument("--writes", action="store_true")
ap.add_argument("--shots", type=Path, default=Path("shots"))
ap.add_argument("--browser")
a = ap.parse_args()
assert re.fullmatch(r"[0-9]{1,12}", a.run)
a.shots.mkdir(exist_ok=True)
ARTICLE = "/pubs/wowforever/hats-hair-and-a-winterspring-whiteout"
results = []


def step(name, fn):
    try:
        note = fn()
        results.append((name, "PASS", note or ""))
    except Exception as e:  # each step reports on its own; one failure does not hide the next
        results.append((name, "FAIL", str(e).splitlines()[0][:200]))
    print(*results[-1], sep=" | ", flush=True)


def fetch(url, **headers):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "pubs-e2e", **headers}), timeout=40) as r:
        return r.status, r.headers, r.read()


with sync_playwright() as p:
    b = p.chromium.launch(headless=True, executable_path=a.browser)
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    ctx.add_init_script(f"localStorage.setItem('pubs-voter', 'e2e00000-0000-4000-8000-{a.run.zfill(12)}')")
    g = ctx.new_page()
    expect.set_options(timeout=15000)

    def until(expression):
        # Not wait_for_function: it needs eval, which the site's own policy blocks, and that policy stays on here.
        end = time.time() + 20
        while not g.evaluate(expression):
            assert time.time() < end, "timed out: " + expression[:80]
            g.wait_for_timeout(200)

    def home():
        assert g.goto(a.site + "/pubs/").status == 200
        expect(g.locator(".grid .card[href^='/pubs/']")).to_have_count(26)
        g.screenshot(path=a.shots / "desktop-home.png")

    def category():
        g.get_by_role("button", name="Nature & Sanctuary").click()
        expect(g.locator(".grid .card:visible")).to_have_count(3)
        g.get_by_role("button", name="All", exact=True).click()

    def search():
        g.get_by_label("Search every issue").fill("winterspring")
        hit = g.locator(".hits a", has_text="Hats, Hair and a Winterspring Whiteout")
        expect(hit).to_be_visible()

    def brand():
        g.goto(a.site + "/pubs/")
        g.locator(".card[href='/pubs/wowforever/']").click()
        expect(g.locator("h1")).to_have_text("WoW Forever Explorer")
        n = g.locator(".entry").count()
        assert n >= 10, n
        return f"{n} issues"

    def article():
        g.goto(a.site + "/pubs/wowforever/")
        g.locator(f".entry h3 a[href='{ARTICLE}']").click()
        expect(g.locator("h1")).to_have_text("Hats, Hair and a Winterspring Whiteout")
        expect(g.locator(".video iframe")).to_have_attribute("src", re.compile("youtube-nocookie.com/embed/"))
        g.screenshot(path=a.shots / "desktop-article.png")

    def lightbox():
        g.locator("[data-zoom]").first.click()
        expect(g.locator("#lightbox")).to_be_visible()
        until("document.querySelector('#lightbox img').naturalWidth >= 1456")
        g.get_by_role("button", name="Close").click()
        expect(g.locator("#lightbox")).to_be_hidden()

    def audio():
        src = g.locator("audio").get_attribute("src")
        src = src if src.startswith("http") else a.site + src
        with g.expect_response(lambda r: r.url == src and r.status == 206):
            g.get_by_label("Position").evaluate("e => { e.value = 200; e.dispatchEvent(new Event('input', {bubbles: true})); }")
        until("(() => { const x = document.querySelector('audio'); return !x.seeking && x.readyState >= 2 && Math.abs(x.currentTime - 200) < 1; })()")
        g.get_by_label("Playback speed 1x").click()
        assert g.evaluate("document.querySelector('audio').playbackRate") == 1.25
        code, h, body = fetch(src, Range="bytes=100000-100999")
        assert code == 206 and len(body) == 1000 and h["Content-Range"].startswith("bytes 100000-100999/"), (code, len(body))
        return h["Content-Range"]

    def poll():
        before = g.locator(".poll .total").inner_text()
        g.locator("[data-option='0']").click()
        expect(g.locator("[data-option='0'] b")).to_have_text(re.compile(r"^\d+%$"))
        expect(g.locator(".poll .total")).not_to_have_text(before)
        return before + ' -> ' + g.locator('.poll .total').inner_text()

    def like():
        n = int(g.locator(".like b").inner_text())
        g.locator(".like").click()
        expect(g.locator(".like b")).to_have_text(str(n + 1))
        g.reload()
        expect(g.locator(".like b")).to_have_text(str(n + 1))
        return f"{n} -> {n + 1}, kept after reload"

    def subscribe():
        g.get_by_label("Email address").fill(f"e2e+{a.run}@example.com")
        with g.expect_response(lambda r: r.url.endswith("/api/pubs/subscribe") and r.request.method == "POST") as r:
            g.get_by_role("button", name="Subscribe").click()
        assert r.value.status == 200
        expect(g.locator(".signup .note")).to_have_text("You are on the list.")

    def feeds():
        g.goto(a.site + "/pubs/")
        ids = g.eval_on_selector_all(".grid .card[href^='/pubs/']", "els => els.map(e => e.getAttribute('href'))")
        it, eps = "{http://www.itunes.com/dtds/podcast-1.0.dtd}", 0
        for path in ids:
            code, h, raw = fetch(a.site + path + "feed.xml")
            ch = ET.fromstring(raw).find("channel")
            assert code == 200 and all(ch.find(it + t) is not None for t in ("author", "image", "explicit")), path
            for i in ch.iter("item"):
                e = i.find("enclosure")
                if e is not None:
                    assert e.get("type") == "audio/mpeg" and i.find(it + "duration") is not None, path
                    eps += 1
            first = ch.find("item/enclosure")
            if first is not None:
                code, h, _ = fetch(first.get("url"), Range="bytes=0-99")
                assert code == 206 and h["Content-Range"].endswith("/" + first.get("length")), path
        assert len(ids) == 26
        return f"26 feeds, {eps} episodes, the newest in each has its exact length"

    def pages_kept():
        for path, words in (("/", "discord-btn"), ("/guide", "Play your way"), ("/guild", "Guild portal")):
            code, _, raw = fetch(a.site + path)
            assert code == 200 and words in raw.decode(), path

    def phone():
        m = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True).new_page()
        for name, path in (("home", "/pubs/"), ("article", ARTICLE)):
            assert m.goto(a.site + path).status == 200
            m.wait_for_timeout(800)
            assert m.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"{name} scrolls sideways"
            m.screenshot(path=a.shots / f"mobile-{name}.png")

    for name, fn, writes in (("home lists 26 publications", home, 0), ("category filter", category, 0), ("full-text search", search, 0), ("brand page", brand, 0),
                             ("article page", article, 0), ("picture lightbox", lightbox, 0), ("audio scrub, HTTP 206", audio, 0), ("poll vote, live %", poll, 1),
                             ("like", like, 1), ("email subscribe", subscribe, 1), ("RSS feeds", feeds, 0), ("/, /guide and /guild answer", pages_kept, 0), ("phone layout", phone, 0)):
        if writes and not a.writes:
            results.append((name, "SKIPPED", "writes are closed"))
            print(*results[-1], sep=" | ", flush=True)
        else:
            step(name, fn)
    b.close()
count = {k: sum(r[1] == k for r in results) for k in ("PASS", "FAIL", "SKIPPED")}
print(count)
sys.exit(1 if count["FAIL"] else 0)
