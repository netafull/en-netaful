#!/usr/bin/env python3
"""Split an original article's HTML into numbered segments (used by import_translation.py and check_source.py).

The HTML comes from the source file kept OUTSIDE this repository; nothing returned here is written into
the repo except image URLs. Segments:
  {"kind": "img", "src": url}
  {"kind": "p" | "h" | "q", "n": number, "ja": text}      (paragraph, heading, quote)
  {"kind": "nut", "lines": [[label_ja, value, unit], ...]} (a paragraph made only of nutrition lines)
Dropped: images that are not the article's own photos (shopping-link product images), everything from the "あわせて読みたい" (related articles) box on, the "美味しい？それともまずい！？"
teaser, the "◯◯ポチ」もご利用ください" promotion, embedded maps.
"""

from __future__ import annotations

import html as htmlmod
import re

NUT_LABELS = {
    "カロリー": "Calories", "エネルギー": "Calories", "熱量": "Calories",
    "たんぱく質": "Protein", "たん白質": "Protein", "タンパク質": "Protein", "蛋白質": "Protein",
    "脂質": "Fat", "炭水化物": "Carbohydrates", "糖質": "Sugars", "糖類": "Sugars (saccharides)",
    "食物繊維": "Dietary fiber", "食塩相当量": "Salt equivalent", "食塩": "Salt equivalent",
    "塩分": "Salt equivalent", "ナトリウム": "Sodium", "カリウム": "Potassium", "カルシウム": "Calcium",
    "鉄": "Iron", "ビタミンC": "Vitamin C", "プリン体": "Purines", "アルコール分": "Alcohol",
}
PHOTO_PREFIX = "https://netaful.jp/wp-content/uploads/"  # the original article's own photos
UNIT_EN = {"kcal": "kcal", "g": "g", "ｇ": "g", "mg": "mg", "%": "%"}
NUT_LINE = re.compile(r"^\s*[・]?\s*(" + "|".join(sorted(map(re.escape, NUT_LABELS), key=len, reverse=True)) +
                      r")\s*[：:]?\s*([\d.,]+)\s*(kcal|mg|g|ｇ|%)\s*$")


def strip_html(h: str) -> str:
    h = re.sub(r"<br\s*/?>", "\n", h)
    t = htmlmod.unescape(re.sub(r"<[^>]+>", "", h))
    return "\n".join(line.strip() for line in t.split("\n") if line.strip())


def plain_text(h: str) -> str:
    """Whole article as text (for number checks)."""
    return strip_html(re.sub(r"</(p|h\d|div|li)>", "\n", h))


def segments(h: str) -> list[dict]:
    cut = h.find("あわせて読みたい")
    if cut > 0:
        div = h.rfind("<div", 0, cut)
        h = h[:div] if div > 0 else h[:cut]
    toks = re.findall(r"<img[^>]*>|<h[23][^>]*>.*?</h[23]>|<p[^>]*>.*?</p>|<blockquote.*?</blockquote>"
                      r"|<iframe.*?</iframe>", h, re.S)
    out: list[dict] = []
    for t in toks:
        if t.startswith("<img"):
            src = re.search(r'src="([^"]+)"', t).group(1)
            if src.startswith(PHOTO_PREFIX):  # skip product images of shopping links (e.g. Amazon)
                out.append({"kind": "img", "src": src})
            continue
        if "<iframe" in t:
            continue
        for src in re.findall(r'<img[^>]*src="([^"]+)"', t):
            if src.startswith(PHOTO_PREFIX):
                out.append({"kind": "img", "src": src})
        kind = "h" if t.startswith("<h") else ("q" if t.startswith("<blockquote") else "p")
        ja = strip_html(t)
        if not ja:
            continue
        if len(ja) < 80 and re.search(r"美味しい？.*まずい", ja):
            continue
        if len(ja) < 80 and re.search(r"ポチ」(も|を)ご利用ください", ja):
            continue
        lines = ja.split("\n")
        if kind == "p" and all(NUT_LINE.match(x) for x in lines):
            out.append({"kind": "nut", "lines": [list(NUT_LINE.match(x).groups()) for x in lines]})
            continue
        out.append({"kind": kind, "ja": ja})
    n = 0
    for s in out:
        if s["kind"] in ("p", "h", "q"):
            n += 1
            s["n"] = n
    return out
