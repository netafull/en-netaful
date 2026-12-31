import html
import json
import re
import tempfile
import unittest
from pathlib import Path

import helpers
import generate_site as g

NUM_RE = re.compile(r"(?<![\w.,])(\d[\d,]*(?:\.\d+)?)(?:\s|-)?(g|yen|kcal)\b")


def main_text(page: str) -> str:
    m = page[page.index("<main>"):page.index("</main>")]
    return html.unescape(re.sub(r"<[^>]+>", " ", m))


def num(s: str):
    v = float(s.replace(",", ""))
    return int(v) if v.is_integer() else v


class GeneratedSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.docs = Path(cls.tmp.name) / "docs"
        cls.stats = g.build(cls.docs)
        cls.config, cls.chains, cls.glossary = g.load_config(), g.load_chains(), g.load_glossary()
        cls.articles = g.load_articles(cls.chains, cls.glossary, cls.config)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, rel: str) -> str:
        return (self.docs / rel).read_text(encoding="utf-8")

    def article_rel(self, a):
        return f"reviews/{a['slug']}/index.html"

    # --- pages exist
    def test_pages_exist(self):
        self.assertGreaterEqual(len(self.articles), 5)
        expected = ["index.html", "ranking/index.html", "chains/index.html", "404.html", "sitemap.xml",
                    "robots.txt", "CNAME", ".nojekyll", "assets/style.css"]
        expected += [self.article_rel(a) for a in self.articles]
        expected += [f"chains/{c}/index.html" for c in {a["chain"] for a in self.articles}]
        for rel in expected:
            self.assertTrue((self.docs / rel).is_file(), rel)
        html_files = list(self.docs.rglob("*.html"))
        self.assertEqual(len(html_files), self.stats["html_pages"])
        self.assertEqual(self.read("CNAME").strip(), "en.netaful.jp")

    def test_site_name_is_netafull(self):
        # Site name is "Netafull" (two l's, owner's instruction 2026-12-30); the domain stays en.netaful.jp.
        self.assertEqual(self.config["site_name"], "Netafull")
        for p in self.docs.rglob("*.html"):
            page = p.read_text(encoding="utf-8")
            self.assertRegex(page, r'<a [^>]*class="brand" href="/">Netafull</a>', p)
            self.assertIn('<meta property="og:site_name" content="Netafull">', page, p)
            self.assertNotIn("Eats", page, p)
            self.assertIsNone(re.search(r"Netaful(?!l|\.jp)", page), p)

    def test_no_photo_placeholder_is_published(self):
        # 写真の無い仮の枠(caption_en だけの photo)を公開しない
        for f in sorted((Path(g.__file__).resolve().parent.parent / "data" / "articles").glob("*.json")):
            a = json.loads(f.read_text(encoding="utf-8"))
            if a["status"] == "published":
                self.assertTrue(all(b.get("src") for b in a["body"] if b["type"] == "photo"), f.name)

    def test_photos_fit_the_page_width(self):
        # 元記事の写真は幅1200pxなので、幅の制限が無いと本文からはみ出す
        css = (Path(g.__file__).resolve().parent.parent / "static" / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"figure\.photo img \{[^}]*max-width: 100%")

    def test_only_published_articles_are_generated(self):
        on_disk = {p.parent.name for p in (self.docs / "reviews").glob("*/index.html")}
        self.assertEqual(on_disk, {a["slug"] for a in self.articles})

    # --- links
    def test_article_links_to_original_and_omosa(self):
        for a in self.articles:
            page = self.read(self.article_rel(a))
            self.assertIn(f'href="{a["source"]["url"]}"', page, a["id"])
            self.assertIn('href="https://omosa.netaful.jp/"', page, a["id"])
            self.assertIn('class="source-link"', page)

    def test_internal_links_resolve(self):
        for p in self.docs.rglob("*.html"):
            for href in re.findall(r'href="(/[^"]*)"', p.read_text(encoding="utf-8")):
                target = self.docs / href.lstrip("/")
                if href.endswith("/"):
                    target = target / "index.html"
                self.assertTrue(target.is_file(), f"{p}: {href}")

    def test_canonical_and_og_use_en_netaful(self):
        for p in self.docs.rglob("*.html"):
            page = p.read_text(encoding="utf-8")
            canon = re.search(r'<link rel="canonical" href="([^"]+)"', page).group(1)
            og = re.search(r'<meta property="og:url" content="([^"]+)"', page).group(1)
            self.assertTrue(canon.startswith("https://en.netaful.jp/"), canon)
            self.assertEqual(canon, og)
            rel = p.relative_to(self.docs).as_posix()
            if rel.endswith("index.html"):
                self.assertEqual(canon, "https://en.netaful.jp/" + rel[: -len("index.html")])
        for loc in re.findall(r"<loc>([^<]+)</loc>", self.read("sitemap.xml")):
            self.assertTrue(loc.startswith("https://en.netaful.jp/"), loc)

    # --- banned content
    def test_intro_says_running_since_2003(self):
        # The blog has been running since 2003 (owner's instruction 2026-12-30): in the top lead and the footer.
        self.assertIn("ネタフル</span>, running since 2003, featuring its food reviews.", self.read("index.html"))
        for p in self.docs.rglob("*.html"):
            footer = p.read_text(encoding="utf-8").split('<footer class="site">', 1)[1]
            self.assertIn("ネタフル</a>, running since 2003, featuring its food reviews.", footer, p)

    def test_no_substack_anywhere(self):
        roots = [self.docs, helpers.ROOT / "data", helpers.ROOT / "static", helpers.ROOT / "scripts"]
        files = [f for r in roots for f in r.rglob("*") if f.is_file() and f.suffix not in {".pyc", ".png", ".jpg", ".ico"}]
        files.append(helpers.ROOT / "config.json")
        for f in files:
            self.assertNotIn("substack", f.read_text(encoding="utf-8").lower(), f)

    def test_icons_on_every_page(self):
        for p in self.docs.rglob("*.html"):
            page = p.read_text(encoding="utf-8")
            for href in re.findall(r'<link rel="(?:icon|apple-touch-icon)"[^>]* href="/([^"]+)"', page):
                self.assertTrue((self.docs / href).is_file(), f"{p}: {href}")
            self.assertEqual(len(re.findall(r'<link rel="(?:icon|apple-touch-icon)"', page)), 3, p)

    def test_ads(self):
        # Same AdSense unit as the other sites (owner's decision 2026-12-31).
        for p in self.docs.rglob("*.html"):
            page = p.read_text(encoding="utf-8")
            if p.name == "404.html":
                self.assertNotIn("adsbygoogle", page)
                continue
            self.assertEqual(page.count("pagead/js/adsbygoogle.js?client=ca-pub-2195959398357532"), 1, p)
            slots = page.count('data-ad-slot="1215675017"')
            rel = p.relative_to(self.docs).as_posix()
            if rel.startswith("reviews/"):
                self.assertEqual(slots, 2, p)
            else:
                self.assertTrue(1 <= slots <= 1 + g.ADS_MAX_PER_LIST, p)
            self.assertNotRegex(page, r'<a (?!data-google-vignette="false")', p)
        self.assertEqual(self.read("index.html").count('data-ad-slot="1215675017"'), 1 + g.ADS_MAX_PER_LIST)

    def test_no_ads_when_ids_are_empty(self):
        for key in ("adsense_client_id", "adsense_ad_slot"):
            page = g.page({**self.config, key: ""}, path="/", title="t", description="d", body='<a href="/">x</a>')
            for banned in ("adsbygoogle", "googlesyndication", "AdSense", "vignette", "ad-slot"):
                self.assertNotIn(banned, page, key)
            self.assertIn("This site uses Google Analytics, which uses cookies.", page)

    def test_analytics_tag_and_disclosure_on_every_page(self):
        self.assertEqual(self.config["ga_measurement_id"], "G-7WD86H5RDZ")
        for p in self.docs.rglob("*.html"):
            head, rest = p.read_text(encoding="utf-8").split("</head>", 1)
            self.assertEqual(head.count("googletagmanager.com/gtag/js?id=G-7WD86H5RDZ"), 1, p)
            self.assertEqual(head.count("gtag('config','G-7WD86H5RDZ')"), 1, p)
            self.assertIn("This site uses Google Analytics, which uses cookies." if p.name == "404.html" else
                          "This site shows Google AdSense ads and uses Google Analytics. Both may use cookies.", rest, p)

    def test_no_analytics_when_id_is_empty(self):
        page = g.page({**self.config, "ga_measurement_id": ""}, path="/", title="t", description="d", body="")
        self.assertNotIn("gtag", page)
        self.assertNotIn("Google Analytics", page)

    def test_images_are_the_original_articles_photos(self):
        # Photos are linked from the original articles (owner's approval 2026-12-30), never copied into the repo.
        # The only image files are the site's own icon and share card.
        self.assertEqual({f.relative_to(self.docs).as_posix() for f in self.docs.rglob("*")
                          if f.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".ico"}},
                         {f"assets/{name}" for name in g.SITE_IMAGES})
        card = "https://en.netaful.jp/assets/ogp.jpg"
        by_slug = {a["slug"]: a for a in self.articles}
        for p in self.docs.rglob("*.html"):
            page = p.read_text(encoding="utf-8")
            srcs = re.findall(r'<img src="([^"]+)"', page)
            og = re.findall(r'<meta property="og:image" content="([^"]+)"', page)
            self.assertEqual(len(og), 1, p)
            for u in srcs + [u for u in og if u != card]:
                self.assertTrue(u.startswith(g.IMAGE_PREFIX), f"{p}: {u}")
            rel = p.relative_to(self.docs).parts
            if rel[0] != "reviews":
                self.assertEqual(srcs + og, [card], p)
                continue
            a = by_slug[rel[1]]
            allowed = {b["src"] for b in a["body"] if b["type"] == "photo" and b.get("src")} | {a.get("featured_image") or ""}
            self.assertTrue(set(srcs) <= allowed, p)
            self.assertEqual(og, [a.get("featured_image") or card], p)
            for alt in re.findall(r'<img src="[^"]+" alt="([^"]*)"', page):
                self.assertTrue(alt.strip(), p)

    def test_sponsored_reviews_are_labeled(self):
        sponsored = [a for a in self.articles if a.get("sponsored")]
        self.assertEqual(len(sponsored), 5)
        for a in sponsored:
            page = self.read(self.article_rel(a))
            self.assertIn("(Sponsored)", html.unescape(re.search(r"<h1>([^<]+)</h1>", page).group(1)))
            self.assertIn('<p class="sponsored"><strong>Sponsored.</strong>', page)
        top = self.read("index.html")
        for a in sponsored:
            card = re.search(rf'<li class="card" data-id="{a["id"]}">.*?</li>', top).group(0)
            self.assertIn("Sponsored", card)

    # --- ranking
    def test_ranking_is_heaviest_first(self):
        page = self.read("ranking/index.html")
        rows = re.findall(r'<tr data-id="(\d+)" data-weight="([\d.]+)">', page)
        self.assertEqual(len(rows), sum(1 for a in self.articles if g.has_weight(a)))
        weights = [num(w) for _, w in rows]
        self.assertEqual(weights, sorted(weights, reverse=True))
        by_id = {a["id"]: a for a in self.articles}
        for aid, w in rows:
            self.assertEqual(num(w), g.ranking_weight(by_id[int(aid)]))
            self.assertIn(g.fmt_g(num(w)), page)

    def test_ranking_ties_keep_newest_first(self):
        a = {"id": 1, "source": {"date": "2026-01-01T00:00:00"}, "weights": {"parts": [{"net_g": 100}], "total": None}}
        b = {"id": 2, "source": {"date": "2026-02-01T00:00:00"}, "weights": {"parts": [{"net_g": 100}], "total": None}}
        c = {"id": 3, "source": {"date": "2025-12-31T00:00:00"}, "weights": {"parts": [{"net_g": 300}], "total": None}}
        self.assertEqual([x["id"] for x in g.ranking_sorted([a, b, c])], [3, 2, 1])

    # --- numbers
    def test_weight_tables_match_data(self):
        for a in self.articles:
            page = self.read(self.article_rel(a))
            rows = re.findall(r'<tr class="part" data-net="([\d.]+)" data-container="([\d.]*)">', page)
            expected = [(p["net_g"], p.get("container_g")) for p in (a.get("weights") or {}).get("parts") or []]
            self.assertEqual([(num(n), num(c) if c else None) for n, c in rows], expected, a["id"])
            total = (a.get("weights") or {}).get("total")
            m = re.search(r'<tr class="total" data-total="([\d.]+)">', page)
            if total:
                self.assertEqual(num(m.group(1)), total["g"])
            else:
                self.assertIsNone(m)

    def test_menu_and_nutrition_tables_match_data(self):
        for a in self.articles:
            page = self.read(self.article_rel(a))
            yens = [num(v) for v in re.findall(r'<tr data-yen="([\d.]+)">', page)]
            self.assertEqual(yens, [m["yen"] for m in (a.get("menu") or {}).get("items", [])], a["id"])
            nut = dict((k, num(v)) for k, v in re.findall(r'<tr data-key="(\w+)" data-value="([\d.]+)">', page))
            has_block = any(b["type"] == "nutrition" for b in a["body"])
            expected = {k: v for k, v in (a.get("nutrition") or {}).items() if k != "label_en"} if has_block else {}
            self.assertEqual(nut, expected, a["id"])
            listed = [(lab, num(v)) for lab, v in re.findall(r'<tr data-label="([^"]+)" data-value="([\d.]+)">', page)]
            data = [(r[0], r[1]) for b in a["body"] if b["type"] == "nutrition_list" for r in b["rows"]]
            self.assertEqual(listed, data, a["id"])

    def test_every_number_on_article_pages_is_in_the_data(self):
        for a in self.articles:
            allowed = g.allowed_numbers(a)
            text = main_text(self.read(self.article_rel(a)))
            found = NUM_RE.findall(text)
            for value, unit in found:
                self.assertIn(num(value), allowed[unit], f"{a['id']}: {value} {unit} is not in the data")

    def test_every_number_on_list_pages_is_in_the_data(self):
        allowed = {u: set() for u in g.NUMBER_UNITS}
        for a in self.articles:
            for u, vs in g.allowed_numbers(a).items():
                allowed[u] |= vs
        lists = ["index.html", "ranking/index.html", "chains/index.html"]
        lists += [f"chains/{c}/index.html" for c in {a["chain"] for a in self.articles}]
        for rel in lists:
            for value, unit in NUM_RE.findall(main_text(self.read(rel))):
                self.assertIn(num(value), allowed[unit], f"{rel}: {value} {unit}")

    def test_title_shows_weight_and_review(self):
        for a in self.articles:
            page = self.read(self.article_rel(a))
            title = html.unescape(re.search(r"<title>([^<]+)</title>", page).group(1))
            h1 = html.unescape(re.search(r"<h1>([^<]+)</h1>", page).group(1))
            for t in (title, h1):
                self.assertIn("Review", t)
                if g.has_weight(a):
                    self.assertIn(g.fmt_g(g.ranking_weight(a)).replace(",", ""), t.replace(",", ""))

    def test_chain_and_term_explanations_present(self):
        for a in self.articles:
            page = self.read(self.article_rel(a))
            self.assertIn(html.escape(f"About {self.chains[a['chain']]['name_en']}"), page)
            for t in a.get("glossary", []):
                self.assertIn(html.escape(self.glossary[t]["definition_en"]), page)

    def test_chain_pages_list_their_articles(self):
        for c in {a["chain"] for a in self.articles}:
            page = self.read(f"chains/{c}/index.html")
            ids = [int(x) for x in re.findall(r'<li class="card" data-id="(\d+)"', page)]
            self.assertEqual(ids, [a["id"] for a in self.articles if a["chain"] == c])


if __name__ == "__main__":
    unittest.main()
