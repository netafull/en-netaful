#!/usr/bin/env python3
"""Check the article data against the original Japanese articles, which are kept OUTSIDE this repository.

The source file is a JSON Lines file (optionally gzipped), one original article per line, with at least
`id`, `date`, `link`, `title`, `text` (the same shape as posts-text.jsonl.gz). It is read only; nothing
from it is written into the repository.

  python3 scripts/check_source.py --source /path/to/posts-text.jsonl.gz          # check all article data
  python3 scripts/check_source.py --source /path/to/posts-text.jsonl.gz --candidates 10
      # list the newest source articles (from config record_from) that do not have data yet; stdout only

Checks per article:
  - source.url and source.date match the original
  - every price / weight / nutrition number (and each extra_numbers `ja` form) appears in the original;
    totals with basis "parts_sum" are computed, so they are checked by arithmetic instead
  - every date written in the English body ("December 22, 2026") appears in the original as 2026年12月22日
  - the Japanese item name appears in the original
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_site as g  # noqa: E402
import segment  # noqa: E402

MONTHS = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"], 1)}
DATE_RE = re.compile(r"\b(" + "|".join(MONTHS) + r") (\d{1,2}), (\d{4})\b")


def load_source(path: Path) -> dict[int, dict]:
    opener = gzip.open if path.suffix == ".gz" else open
    rows = {}
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                r = json.loads(line)
                if "text" not in r and "html" in r:  # netafull-en-posts.jsonl.gz carries the HTML body
                    r["text"] = segment.plain_text(r["html"])
                rows[int(r["id"])] = r
    return rows


def ja_forms(value, unit: str) -> list[str]:
    s = g.fmt_num(value)          # 1,190 / 39.5
    plain = s.replace(",", "")    # 1190
    suffix = {"yen": "円", "g": "g", "kcal": "kcal"}[unit]
    forms = [s + suffix, plain + suffix]
    if "." not in s:  # 3.0g is written with a decimal in nutrition labels
        forms += [s + ".0" + suffix, plain + ".0" + suffix]
    return forms


def has_number(text: str, value, unit: str) -> bool:
    """True if the number appears as a whole number (so 9g does not match inside 189g)."""
    return any(re.search(r"(?<![\d,.])" + re.escape(f), text) for f in ja_forms(value, unit))


def normalize(text: str) -> str:
    text = text.replace("ｇ", "g").replace("－", "-")
    # "35.3 g" (a space before the unit) counts as "35.3g"
    text = re.sub(r"(\d)[ \u3000]+(g|kcal|mg|円)", r"\1\2", text)
    # "7.00g" also counts as "7.0g" and "7g" (variants appended, the original stays)
    if re.search(r"\d\.\d*0(?:g|kcal|mg)", text):
        text += "\n" + re.sub(r"(\d+\.\d)0+(?=g|kcal|mg)", r"\1", text)
        text += "\n" + re.sub(r"(\d+)\.0+(?=g|kcal|mg)", r"\1", text)
    return text


def source_problems(a: dict, row: dict) -> list[str]:
    probs = []
    src = a["source"]
    if row.get("link") != src["url"]:
        probs.append(f"source.url {src['url']} != original {row.get('link')}")
    if row.get("date") != src["date"]:
        probs.append(f"source.date {src['date']} != original {row.get('date')}")
    text = normalize((row.get("title") or "") + "\n" + (row.get("text") or ""))
    if src["item_ja"] not in text:
        probs.append(f"item_ja {src['item_ja']!r} not found in the original")
    if a["status"] != "published":
        return probs
    computed = set()
    total = (a.get("weights") or {}).get("total")
    if total and total["basis"] == "parts_sum":
        computed.add(total["g"])
    for unit, values in g.allowed_numbers(a).items():
        for v in sorted(values):
            if unit == "g" and v in computed and not has_number(text, v, unit):
                continue  # parts_sum totals are checked by arithmetic in validate_article
            if not has_number(text, v, unit):
                probs.append(f"{g.fmt_num(v)} {unit} not found in the original")
    for b in a["body"]:
        if b["type"] == "photo" and b.get("src") and b["src"] not in (row.get("html") or "") \
                and b["src"] != row.get("featured_image"):
            probs.append(f"photo {b['src']} is not an image of the original article")
        if b["type"] == "nutrition_list":
            for label, v, unit in b["rows"]:
                if unit not in g.NUMBER_UNITS and not re.search(r"(?<![\d,.])" + re.escape(g.fmt_num(v)) + re.escape(unit), text):
                    probs.append(f"nutrition {label} {v}{unit} not found in the original")
    if a.get("featured_image") and row.get("featured_image") and a["featured_image"] != row["featured_image"]:
        probs.append("featured_image differs from the original")
    for x in a.get("extra_numbers", []):
        if x["ja"] not in text:
            probs.append(f"extra_numbers ja {x['ja']!r} not found in the original")
    english = " ".join(b.get("text", "") + " " + b.get("caption_en", "") + " " + " ".join(b.get("items", []))
                       for b in a["body"]) + " " + a["description_en"] + " " + a["verdict_en"]
    for m, d, y in DATE_RE.findall(english):
        ja = f"{y}年{MONTHS[m]}月{int(d)}日"
        if ja not in text:
            probs.append(f"date {m} {d}, {y} ({ja}) not found in the original")
    return probs


def all_article_data() -> list[dict]:
    return [g.load_json(p) for p in sorted(g.ARTICLES_DIR.glob("*.json"))]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check article data against the original Japanese articles.")
    ap.add_argument("--source", type=Path, required=True, help="posts-text.jsonl(.gz), kept outside the repo")
    ap.add_argument("--candidates", type=int, default=0, help="list N newest source articles without data")
    args = ap.parse_args(argv)
    rows = load_source(args.source)
    articles = all_article_data()
    if args.candidates:
        have = {a["id"] for a in articles}
        since = g.load_config()["record_from"]
        newest = sorted((r for r in rows.values() if r["date"][:10] >= since and int(r["id"]) not in have),
                        key=lambda r: r["date"], reverse=True)
        for r in newest[: args.candidates]:
            print(f"{r['id']}\t{r['date']}\t{r['link']}\t{r['title']}")
        return 0
    bad = 0
    for a in articles:
        row = rows.get(a["id"])
        probs = [f"article {a['id']} not in the source file"] if row is None else source_problems(a, row)
        for p in probs:
            print(f"{a['id']}: {p}")
        bad += bool(probs)
    print(f"checked {len(articles)} articles, {bad} with problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
