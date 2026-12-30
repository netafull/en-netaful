import copy
import json
import re
import tempfile
import unittest
from pathlib import Path

import helpers
import check_source
import generate_site as g

JA_RE = re.compile(r"[぀-ヿ一-鿿]")


def strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from strings(v)


class Validation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, cls.chains, cls.glossary = g.load_config(), g.load_chains(), g.load_glossary()
        cls.sample = g.load_json(g.ARTICLES_DIR / "220895.json")

    def check(self, a):
        g.validate_article(a, self.chains, self.glossary)

    def broken(self, **changes):
        a = copy.deepcopy(self.sample)
        for path, value in changes.items():
            obj = a
            keys = path.split("__")
            for k in keys[:-1]:
                obj = obj[int(k)] if isinstance(obj, list) else obj[k]
            obj[keys[-1]] = value
        return a

    def test_all_data_is_valid(self):
        arts = g.load_articles(self.chains, self.glossary, self.config)
        self.assertGreaterEqual(len(arts), 5)
        self.assertIn(220895, [a["id"] for a in arts])

    def test_parts_sum_must_add_up(self):
        with self.assertRaises(g.DataError):
            self.check(self.broken(weights__total__g=659))  # the 659g in the original includes containers

    def test_title_must_have_weight_and_review(self):
        with self.assertRaises(g.DataError):
            self.check(self.broken(title_en="Matsuya Dossari Gyuzara Teishoku Review"))
        with self.assertRaises(g.DataError):
            self.check(self.broken(title_en="Matsuya Dossari Gyuzara Teishoku: 642g"))

    def test_unknown_chain_and_term_rejected(self):
        with self.assertRaises(g.DataError):
            self.check(self.broken(chain="nowhere"))
        with self.assertRaises(g.DataError):
            self.check(self.broken(glossary=["nope"]))

    def test_source_url_must_match_id(self):
        with self.assertRaises(g.DataError):
            self.check(self.broken(source__url="https://netaful.jp/fast-food/0220796.html"))

    def test_long_japanese_text_rejected(self):
        with self.assertRaises(g.DataError):
            self.check(self.broken(source__item_ja="あ" * 61))

    def test_drafts_and_old_articles_are_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            draft = {"id": 220191, "status": "draft",
                     "source": {"url": "https://netaful.jp/conbini-meshi/0220191.html", "date": "2026-12-22T09:30:00",
                                "chain_ja": "ファミリーマート", "item_ja": "テスト"}}
            (d / "220191.json").write_text(json.dumps(draft), encoding="utf-8")
            old = copy.deepcopy(self.sample)
            old["source"]["date"] = "2025-12-29T23:59:59"
            (d / "220895.json").write_text(json.dumps(old), encoding="utf-8")
            self.assertEqual(g.load_articles(self.chains, self.glossary, self.config, d), [])

    def test_broken_json_stops_the_build(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "1.json").write_text("{", encoding="utf-8")
            with self.assertRaises(SystemExit):
                g.load_articles(self.chains, self.glossary, self.config, Path(d))


class RepositoryHygiene(unittest.TestCase):
    def test_no_source_dump_in_repo(self):
        for f in helpers.ROOT.rglob("*"):
            if ".git" in f.parts:
                continue
            self.assertFalse(f.name.startswith("posts-text"), f)
            self.assertNotIn(f.suffix, {".jsonl", ".gz"}, f)

    def test_japanese_in_data_is_names_only(self):
        for f in (helpers.ROOT / "data").rglob("*.json"):
            for s in strings(g.load_json(f)):
                if JA_RE.search(s):
                    self.assertLessEqual(len(s), 60, f"{f}: {s[:30]}...")


@unittest.skipUnless(helpers.SOURCE.is_file(), f"source file not found: {helpers.SOURCE}")
class AgainstOriginal(unittest.TestCase):
    """Runs only where the original articles are available (they are never stored in the repo)."""

    @classmethod
    def setUpClass(cls):
        cls.rows = check_source.load_source(helpers.SOURCE)
        cls.articles = check_source.all_article_data()

    def test_numbers_dates_and_names_are_in_the_original(self):
        for a in self.articles:
            self.assertIn(a["id"], self.rows)
            self.assertEqual(check_source.source_problems(a, self.rows[a["id"]]), [], a["id"])

    def test_checker_catches_a_wrong_number(self):
        a = copy.deepcopy(next(x for x in self.articles if x["id"] == 220895))
        a["weights"]["parts"][0]["net_g"] = 34  # 34g must not match inside 340g
        a["weights"]["total"]["g"] = 336
        probs = check_source.source_problems(a, self.rows[220895])
        self.assertTrue(any("34 g" in p for p in probs), probs)
        a = copy.deepcopy(next(x for x in self.articles if x["id"] == 220796))
        a["nutrition"]["kcal"] = 1358
        self.assertTrue(check_source.source_problems(a, self.rows[220796]))
        a["body"].append({"type": "p", "text": "Released on December 23, 2026."})
        self.assertTrue(any("December 23" in p for p in check_source.source_problems(a, self.rows[220796])))

    def test_every_source_article_is_used(self):
        # All 396 articles of the last year are in the site (owner's decision 2026-12-30).
        since = g.load_config()["record_from"]
        wanted = {i for i, r in self.rows.items() if r["date"][:10] >= since}
        have = {a["id"] for a in self.articles if a["status"] == "published"}
        self.assertEqual(sorted(wanted - have), [])

    def test_no_sentence_from_the_original_is_in_the_repo(self):
        # Any 20-character run of Japanese copied from an original sentence or title is a leak.
        sentences = set()
        for a in self.articles:
            text = self.rows[a["id"]]["text"] + "\n" + self.rows[a["id"]]["title"]
            for s in re.split(r"[。！？\n]", text):
                s = s.strip()
                if len(s) >= 20:
                    sentences.add(s[:20])
        # Product and chain names are allowed (they are the link text to the original); remove them first.
        names = set()
        for a in self.articles:
            src = a["source"]
            names |= {f'{src["chain_ja"]}「{src["item_ja"]}」', src["item_ja"], src["chain_ja"]}
        files = [f for f in helpers.ROOT.rglob("*") if f.is_file() and ".git" not in f.parts
                 and f.suffix in {".json", ".html", ".md", ".py", ".txt", ".xml", ".css"}]
        names = sorted(names, key=len, reverse=True)
        for f in files:
            body = f.read_text(encoding="utf-8")
            if not JA_RE.search(body):
                continue
            for n in names:
                body = body.replace(n, "")
            leaked = []
            for run in re.findall(r"[^\x00-\x7f]{20,}", body):
                leaked += [run[i:i + 20] for i in range(len(run) - 19) if run[i:i + 20] in sentences]
            self.assertFalse(leaked, f"{f} contains text from the original: {leaked[:3]}")


if __name__ == "__main__":
    unittest.main()
