#!/usr/bin/env python3
"""Generate the static site for en.netaful.jp (Netafull: the English edition of the Japanese blog ネタフル, mainly its food reviews) into docs/.

Inputs (all in data/, see README.md for the schema):
  - data/articles/<id>.json : one English review per original Japanese article
  - data/chains.json        : chain slug -> English name, Japanese name, short description
  - data/glossary.json      : food terms explained for English readers
  - config.json             : site URL, name, tagline, date range

Outputs (docs/): top page, one page per review, chain index and chain pages, the weight ranking,
404.html, sitemap.xml, robots.txt, CNAME, .nojekyll, assets/ (style.css, icons, share card).

Standard library only. The Japanese article text is never read here; numbers come from the
structured fields of each article JSON and are checked against the source by the tests.
"""

from __future__ import annotations

import argparse
import html
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
ARTICLES_DIR = DATA / "articles"
STATIC = ROOT / "static"
DEFAULT_DOCS = ROOT / "docs"

BLOCK_TYPES = {"p", "h2", "photo", "ul", "weights", "menu", "nutrition", "nutrition_list"}
IMAGE_PREFIX = "https://netaful.jp/wp-content/uploads/"  # photos are linked from the original articles
TOTAL_BASES = {"parts_sum", "net"}
PRICE_KINDS = {"list", "paid", "incl_tax"}
NUTRITION_KEYS = [  # (key, English label, unit)
    ("kcal", "Calories", "kcal"),
    ("protein_g", "Protein", "g"),
    ("fat_g", "Fat", "g"),
    ("carbs_g", "Carbohydrates", "g"),
    ("sugar_g", "Sugars", "g"),
    ("fiber_g", "Dietary fiber", "g"),
    ("salt_g", "Salt equivalent", "g"),
]
NUMBER_UNITS = {"g", "yen", "kcal"}


# ---------------------------------------------------------------- loading and validation

def load_json(path: Path):
    """Read JSON; a broken file stops the build instead of being treated as empty."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise SystemExit(f"broken JSON: {path}: {e}")


def load_config() -> dict:
    return load_json(ROOT / "config.json")


def load_chains() -> dict:
    return load_json(DATA / "chains.json")


def load_glossary() -> dict:
    return load_json(DATA / "glossary.json")


class DataError(ValueError):
    pass


def _req(cond: bool, aid, msg: str):
    if not cond:
        raise DataError(f"article {aid}: {msg}")


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_article(a: dict, chains: dict, glossary: dict) -> None:
    aid = a.get("id")
    _req(isinstance(aid, int), aid, "id must be an integer (the WordPress post ID)")
    _req(a.get("status") in ("published", "draft"), aid, "status must be 'published' or 'draft'")
    src = a.get("source") or {}
    _req(isinstance(src.get("url"), str) and src["url"].startswith("https://netaful.jp/"), aid,
         "source.url must be a https://netaful.jp/ URL")
    _req(str(aid).zfill(7) in src["url"], aid, "source.url must contain the zero-padded post ID")
    try:
        datetime.fromisoformat(src.get("date", ""))
    except ValueError:
        raise DataError(f"article {aid}: source.date must be ISO 8601 (e.g. 2026-12-29T17:30:00)")
    for k in ("chain_ja", "item_ja"):
        _req(isinstance(src.get(k), str) and src[k], aid, f"source.{k} is required")
        _req(len(src[k]) <= 60, aid, f"source.{k} must be a short name, not article text")
    if a["status"] == "draft":
        return  # drafts only need to identify the source article
    _req(a.get("chain") in chains, aid, f"unknown chain {a.get('chain')!r} (add it to data/chains.json)")
    for k in ("slug", "item_en", "title_en", "description_en", "verdict_en"):
        _req(isinstance(a.get(k), str) and a[k].strip(), aid, f"{k} is required")
    _req(all(c.isalnum() and c.isascii() or c == "-" for c in a["slug"]), aid, "slug must be ASCII letters, digits, hyphens")
    _req("review" in a["title_en"].lower(), aid, "title_en must say it is a review")
    sp = a.get("sponsored")
    if sp is not None:
        _req(isinstance(sp.get("note_en"), str) and sp["note_en"], aid, "sponsored.note_en is required")
        _req("sponsored" in a["title_en"].lower(), aid, "a sponsored review must say (Sponsored) in title_en")
    if a.get("featured_image"):
        _req(a["featured_image"].startswith(IMAGE_PREFIX), aid, f"featured_image must start with {IMAGE_PREFIX}")
    for t in a.get("glossary", []):
        _req(t in glossary, aid, f"unknown glossary term {t!r}")

    price = a.get("price")
    v2 = a.get("format") == 2  # format 2: price and weights are optional (not every article weighs or prices)
    if price is not None or not v2:
        _req(isinstance(price, dict) and _is_num(price.get("yen")), aid, "price.yen is required")
        _req(price.get("kind") in PRICE_KINDS, aid, "price.kind must be 'list', 'paid' or 'incl_tax'")

    w = a.get("weights") or {}
    parts = w.get("parts") or []
    _req(parts or (v2 and a.get("weights") is None), aid, "weights.parts must have at least one weighed part")
    for p in parts:
        _req(isinstance(p.get("label_en"), str) and p["label_en"], aid, "each part needs label_en")
        _req(_is_num(p.get("net_g")) and p["net_g"] > 0, aid, "each part needs net_g > 0")
        _req(p.get("container_g") is None or _is_num(p["container_g"]), aid, "container_g must be a number or null")
    total = w.get("total")
    if not parts:
        pass  # format 2 without weights
    elif total is None:
        _req(len(parts) == 1, aid, "weights.total is required when more than one part is weighed")
    else:
        _req(_is_num(total.get("g")) and total["g"] > 0, aid, "weights.total.g must be a positive number")
        _req(total.get("basis") in TOTAL_BASES, aid, "weights.total.basis must be 'parts_sum' or 'net'")
        if total["basis"] == "parts_sum":
            _req(total["g"] == sum(p["net_g"] for p in parts), aid,
                 "weights.total.g with basis parts_sum must equal the sum of net_g")
    if parts:
        _req(str(ranking_weight(a)) + "g" in a["title_en"].replace(",", ""), aid,
             "title_en must contain the ranking weight (e.g. 642g)")

    menu = a.get("menu")
    if menu is not None:
        _req(isinstance(menu.get("items"), list) and menu["items"], aid, "menu.items must be a non-empty list")
        for m in menu["items"]:
            _req(isinstance(m.get("name_en"), str) and _is_num(m.get("yen")), aid, "menu items need name_en and yen")
    nut = a.get("nutrition")
    if nut is not None:
        _req(_is_num(nut.get("kcal")), aid, "nutrition.kcal is required when nutrition is given")
        for k in nut:
            _req(k == "label_en" or k in dict((x[0], 1) for x in NUTRITION_KEYS), aid, f"unknown nutrition key {k!r}")
    for x in a.get("extra_numbers", []):
        _req(_is_num(x.get("value")) and x.get("unit") in NUMBER_UNITS and x.get("ja"), aid,
             "extra_numbers need value, unit (g/yen/kcal) and ja (the form found in the original)")

    body = a.get("body") or []
    _req(body, aid, "body is required")
    for b in body:
        _req(b.get("type") in BLOCK_TYPES, aid, f"unknown body block type {b.get('type')!r}")
        if b["type"] in ("p", "h2"):
            _req(isinstance(b.get("text"), str) and b["text"], aid, f"{b['type']} block needs text")
        if b["type"] == "photo":
            if "src" in b:
                _req(isinstance(b["src"], str) and b["src"].startswith(IMAGE_PREFIX), aid,
                     f"photo src must start with {IMAGE_PREFIX}")
                _req(isinstance(b.get("alt_en"), str) and b["alt_en"], aid, "photo with src needs alt_en")
            else:
                _req(isinstance(b.get("caption_en"), str), aid, "photo block needs caption_en")
        if b["type"] == "nutrition_list":
            rows = b.get("rows") or []
            _req(rows and all(isinstance(r, list) and len(r) == 3 and _is_num(r[1]) for r in rows), aid,
                 "nutrition_list needs rows of [label_en, value, unit]")
        if b["type"] == "ul":
            _req(isinstance(b.get("items"), list), aid, "ul block needs items")
    types = [b["type"] for b in body]
    _req(types.count("weights") == (1 if parts else 0), aid, "body must contain exactly one weights block (none without weights)")
    _req(("menu" in types) == (menu is not None), aid, "menu block and menu data must go together")
    if v2:  # format 2: nutrition holds the card summary (kcal); the lists are nutrition_list blocks
        _req("nutrition" not in types or nut is not None, aid, "nutrition block needs nutrition data")
    else:
        _req(("nutrition" in types) == (nut is not None), aid, "nutrition block and nutrition data must go together")


def load_articles(chains: dict, glossary: dict, config: dict, articles_dir: Path = ARTICLES_DIR) -> list[dict]:
    """Published articles from record_from onward, newest first. Invalid data stops the build."""
    out, slugs = [], {}
    for path in sorted(articles_dir.glob("*.json")):
        a = load_json(path)
        validate_article(a, chains, glossary)
        if path.stem != str(a["id"]):
            raise DataError(f"{path.name}: file name must be <id>.json")
        if a["status"] != "published":
            continue
        if a["source"]["date"][:10] < config["record_from"]:
            continue
        if a["slug"] in slugs:
            raise DataError(f"duplicate slug {a['slug']!r} ({slugs[a['slug']]} and {a['id']})")
        slugs[a["slug"]] = a["id"]
        out.append(a)
    out.sort(key=lambda a: (a["source"]["date"], a["id"]), reverse=True)
    return out


# ---------------------------------------------------------------- numbers

def ranking_weight(a: dict):
    """The weight used for the ranking: the total, or the only weighed part."""
    if not a.get("weights") or not a["weights"].get("parts"):
        return None
    total = a["weights"].get("total")
    if total:
        return total["g"]
    return a["weights"]["parts"][0]["net_g"]


def has_weight(a: dict) -> bool:
    return ranking_weight(a) is not None


def allowed_numbers(a: dict) -> dict[str, set]:
    """Every number (by unit) that may appear on the article page. Tests check the page against this."""
    nums: dict[str, set] = {u: set() for u in NUMBER_UNITS}
    w = a.get("weights") or {}
    for p in w.get("parts") or []:
        nums["g"].add(p["net_g"])
        if p.get("container_g") is not None:
            nums["g"].add(p["container_g"])
    if w.get("total"):
        nums["g"].add(w["total"]["g"])
    if a.get("price"):
        nums["yen"].add(a["price"]["yen"])
    for b in a.get("body") or []:
        if b.get("type") == "nutrition_list":
            for _label, v, unit in b["rows"]:
                if unit in nums:
                    nums[unit].add(v)
    for m in (a.get("menu") or {}).get("items", []):
        nums["yen"].add(m["yen"])
        if m.get("regular_yen") is not None:
            nums["yen"].add(m["regular_yen"])
    nut = a.get("nutrition") or {}
    for key, _label, unit in NUTRITION_KEYS:
        if key in nut:
            nums[unit].add(nut[key])
    for x in a.get("extra_numbers", []):
        nums[x["unit"]].add(x["value"])
    return nums


def fmt_num(v) -> str:
    if isinstance(v, float) and not v.is_integer():
        return f"{v:,}"
    return f"{int(v):,}"


def fmt_g(v) -> str:
    return f"{fmt_num(v)}g"


def fmt_yen(v) -> str:
    return f"{fmt_num(v)} yen"


def fmt_date(iso: str) -> str:
    d = datetime.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.day}, {d.year}"


# ---------------------------------------------------------------- HTML

def esc(s) -> str:
    return html.escape(str(s), quote=True)


def ga_tag(config: dict) -> str:
    """GA4 tag, or nothing while ga_measurement_id is empty. The footer disclosure follows the same setting."""
    ga_id = config.get("ga_measurement_id")
    if not ga_id:
        return ""
    return (f'<script async src="https://www.googletagmanager.com/gtag/js?id={esc(ga_id)}"></script>\n'
            "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
            f"gtag('js',new Date());gtag('config','{esc(ga_id)}');</script>\n")


# AdSense: one manual display unit, the same one as the other sites under netaful.jp. Nothing is output while either ID is empty.
ADS_EVERY = 12
ADS_MAX_PER_LIST = 3

AD_JS = """<script>
document.querySelectorAll("ins.adsbygoogle").forEach(function () {
  (window.adsbygoogle = window.adsbygoogle || []).push({});
});
</script>
"""


def has_ads(config: dict) -> bool:
    return bool(config.get("adsense_client_id") and config.get("adsense_ad_slot"))


def ad_slot(config: dict, tag: str = "div") -> str:
    if not has_ads(config):
        return ""
    return (f'<{tag} class="ad-slot"><ins class="adsbygoogle" style="display:block" '
            f'data-ad-client="{esc(config["adsense_client_id"])}" data-ad-slot="{esc(config["adsense_ad_slot"])}" '
            f'data-ad-format="rectangle" data-full-width-responsive="true"></ins></{tag}>\n')


def ads_tag(config: dict) -> str:
    if not has_ads(config):
        return ""
    return ('<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js'
            f'?client={esc(config["adsense_client_id"])}" crossorigin="anonymous"></script>\n')


def disclosure(config: dict, ads: bool) -> str:
    """Footer line: only what the page really uses."""
    ga = bool(config.get("ga_measurement_id"))
    if ads and ga:
        return "<p>This site shows Google AdSense ads and uses Google Analytics. Both may use cookies.</p>\n"
    if ads:
        return "<p>This site shows Google AdSense ads, which may use cookies.</p>\n"
    if ga:
        return "<p>This site uses Google Analytics, which uses cookies.</p>\n"
    return ""


def page(config: dict, *, path: str, title: str, description: str, body: str, og_type: str = "website",
         image: str = "", ads: bool = True) -> str:
    ads = ads and has_ads(config)
    url = config["site_url"].rstrip("/") + path
    # Pages without a photo share the site's own card (static/assets/ogp.jpg).
    og_image = (f'<meta property="og:image" content="{esc(image)}">\n' if image else
                f'<meta property="og:image" content="{esc(config["site_url"].rstrip("/") + "/assets/ogp.jpg")}">\n'
                '<meta property="og:image:width" content="1200">\n<meta property="og:image:height" content="630">\n')
    site = config["site_name"]
    full_title = title if title == site else f"{title} | {site}"
    out = f"""<!DOCTYPE html>
<html lang="{esc(config['lang'])}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(url)}">
<link rel="icon" type="image/png" sizes="96x96" href="/assets/favicon.png">
<link rel="icon" href="/assets/favicon.ico" sizes="any">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<meta property="og:type" content="{esc(og_type)}">
<meta property="og:site_name" content="{esc(site)}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(url)}">
<meta property="og:locale" content="en_US">
{og_image}<meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="/assets/style.css">
{ga_tag(config)}{ads_tag(config) if ads else ""}</head>
<body>
<header class="site">
<a class="brand" href="/">{esc(site)}</a>
<p class="tagline">{esc(config['tagline'])}</p>
<nav class="main"><a href="/">Latest reviews</a> <a href="/chains/">Chains</a> <a href="/ranking/">Weight ranking</a></nav>
</header>
{ad_slot(config) if ads else ""}<main>
{body}
</main>
<footer class="site">
<p>{esc(site)} is the English edition of the Japanese blog <a href="{esc(config['netaful_url'])}" lang="ja">ネタフル</a>, running since 2003, featuring its food reviews. Each review is an English version of an article originally published in Japanese, with a link to the original.</p>
<p>Prices are in Japanese yen as stated in the original articles and may have changed since. Weights were measured for the original articles.</p>
<p>More measured food weights (in Japanese): <a href="{esc(config['omosa_url'])}">{esc(config['omosa_name'])}</a></p>
{disclosure(config, ads)}</footer>
{AD_JS if ads else ""}</body>
</html>
"""
    if ads:  # opt every link out of full-screen (vignette) ads, as on the other sites
        out = out.replace("<a ", '<a data-google-vignette="false" ')
    return out


def chain_link(a: dict, chains: dict) -> str:
    c = chains[a["chain"]]
    return f'<a href="/chains/{esc(a["chain"])}/">{esc(c["name_en"])}</a>'


def review_card(a: dict, chains: dict) -> str:
    facts = []
    if has_weight(a):
        facts.append(f"Weight: {fmt_g(ranking_weight(a))}")
    if a.get("price"):
        facts.append(f"Price: {fmt_yen(a['price']['yen'])}")
    if a.get("sponsored"):
        facts.append("Sponsored")
    if a.get("nutrition"):
        facts.append(f"{fmt_num(a['nutrition']['kcal'])} kcal")
    return (f'<li class="card" data-id="{a["id"]}"><a class="t" href="/reviews/{esc(a["slug"])}/">{esc(a["title_en"])}</a>'
            f'<span class="meta">{chain_link(a, chains)} · {esc(fmt_date(a["source"]["date"]))}</span>'
            + (f'<span class="facts">{esc(" · ".join(facts))}</span>' if facts else "") + '</li>')


def review_list(articles: list[dict], chains: dict, config: dict) -> str:
    if not articles:
        return "<p>No reviews yet.</p>"
    parts = []
    for i, a in enumerate(articles):
        if i and i % ADS_EVERY == 0 and i // ADS_EVERY <= ADS_MAX_PER_LIST:
            parts.append(ad_slot(config, "li"))
        parts.append(review_card(a, chains))
    return '<ul class="cards">\n' + "\n".join(p for p in parts if p) + "\n</ul>"


def weights_table(a: dict) -> str:
    rows = []
    for p in a["weights"]["parts"]:
        cont = ""
        if p.get("container_g") is not None:
            cont = f"{p.get('container_label_en') or 'container'} {fmt_g(p['container_g'])}"
        rows.append(f'<tr class="part" data-net="{p["net_g"]}" data-container="{p.get("container_g") if p.get("container_g") is not None else ""}">'
                    f'<th scope="row">{esc(p["label_en"])}</th><td class="num">{fmt_g(p["net_g"])}</td><td>{esc(cont)}</td></tr>')
    total = a["weights"].get("total")
    note = "Weights are the contents only; container weights are listed separately and not included."
    if total:
        rows.append(f'<tr class="total" data-total="{total["g"]}"><th scope="row">Total</th>'
                    f'<td class="num">{fmt_g(total["g"])}</td><td></td></tr>')
        if total["basis"] == "parts_sum":
            note += " The total is the sum of the parts above."
    return ('<table class="weights"><thead><tr><th scope="col">Part</th><th scope="col">Weight</th>'
            '<th scope="col">Container</th></tr></thead><tbody>\n' + "\n".join(rows) +
            f'\n</tbody></table>\n<p class="note">{esc(note)}</p>')


def menu_table(a: dict) -> str:
    menu = a["menu"]
    rows = []
    for m in menu["items"]:
        if m.get("regular_yen") is not None:
            price = f'<s>{fmt_yen(m["regular_yen"])}</s> → {fmt_yen(m["yen"])}'
        else:
            price = fmt_yen(m["yen"])
        rows.append(f'<tr data-yen="{m["yen"]}"><th scope="row">{esc(m["name_en"])}</th><td class="num">{price}</td></tr>')
    intro = f'<p>{esc(menu["intro_en"])}</p>\n' if menu.get("intro_en") else ""
    return intro + '<table class="menu"><tbody>\n' + "\n".join(rows) + "\n</tbody></table>"


def nutrition_table(a: dict) -> str:
    nut = a["nutrition"]
    rows = []
    for key, label, unit in NUTRITION_KEYS:
        if key in nut:
            val = f"{fmt_num(nut[key])} kcal" if unit == "kcal" else fmt_g(nut[key])
            rows.append(f'<tr data-key="{key}" data-value="{nut[key]}"><th scope="row">{label}</th><td class="num">{val}</td></tr>')
    cap = f'<caption>{esc(nut["label_en"])}</caption>' if nut.get("label_en") else ""
    return f'<table class="nutrition">{cap}<tbody>\n' + "\n".join(rows) + "\n</tbody></table>"


def render_block(b: dict, a: dict) -> str:
    t = b["type"]
    if t == "p":
        return f"<p>{esc(b['text'])}</p>"
    if t == "h2":
        return f"<h2>{esc(b['text'])}</h2>"
    if t == "photo" and b.get("src"):
        return (f'<figure class="photo"><img src="{esc(b["src"])}" alt="{esc(b["alt_en"])}" loading="lazy" decoding="async">'
                + (f'<figcaption>{esc(b["caption_en"])}</figcaption>' if b.get("caption_en") else "") + '</figure>')
    if t == "nutrition_list":
        rows = "".join(f'<tr data-label="{esc(lab)}" data-value="{v}"><th scope="row">{esc(lab)}</th>'
                       f'<td class="num">{fmt_num(v)}{"" if u in ("g", "mg", "%") else " "}{esc(u)}</td></tr>' for lab, v, u in b["rows"])
        return f'<table class="nutrition nutrition-list"><tbody>{rows}</tbody></table>'
    if t == "photo":
        return f'<figure class="photo-placeholder"><div class="ph" aria-hidden="true">Photo</div><figcaption>{esc(b["caption_en"])}</figcaption></figure>'
    if t == "ul":
        return "<ul>" + "".join(f"<li>{esc(i)}</li>" for i in b["items"]) + "</ul>"
    if t == "weights":
        return weights_table(a)
    if t == "menu":
        return menu_table(a)
    if t == "nutrition":
        return nutrition_table(a)
    raise DataError(f"unknown block {t}")


def article_page(a: dict, chains: dict, glossary: dict, config: dict) -> str:
    c = chains[a["chain"]]
    src = a["source"]
    facts = []
    if has_weight(a):
        facts.append(("Weight", fmt_g(ranking_weight(a))))
    if a.get("price"):
        facts.append(("Price", fmt_yen(a["price"]["yen"]) + (f" ({a['price']['note_en']})" if a["price"].get("note_en") else "")))
    if a.get("size_en"):
        facts.append(("Size", a["size_en"]))
    if a.get("nutrition"):
        facts.append(("Calories", f"{fmt_num(a['nutrition']['kcal'])} kcal"))
    sponsored = ""
    if a.get("sponsored"):
        sponsored = f'<p class="sponsored"><strong>Sponsored.</strong> {esc(a["sponsored"]["note_en"])}</p>\n'
    photos = {b.get("src") for b in a["body"] if b["type"] == "photo"}
    hero = ""
    if a.get("featured_image") and a["featured_image"] not in photos:
        hero = (f'<figure class="photo hero"><img src="{esc(a["featured_image"])}" alt="{esc(a["item_en"])}" '
                f'decoding="async"></figure>\n')
    glance = "".join(f"<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>" for k, v in facts)
    body = "\n".join(render_block(b, a) for b in a["body"])
    terms = ""
    if a.get("glossary"):
        items = "".join(
            f'<dt>{esc(glossary[t]["term"])} <span lang="ja">({esc(glossary[t]["ja"])})</span></dt><dd>{esc(glossary[t]["definition_en"])}</dd>'
            for t in a["glossary"])
        terms = f'<section class="terms"><h2>Terms used in this review</h2><dl>{items}</dl></section>'
    about_chain = (f'<section class="about-chain"><h2>About {esc(c["name_en"])}</h2><p>{esc(c["description_en"])}</p>'
                   f'<p><a href="/chains/{esc(a["chain"])}/">All {esc(c["name_en"])} reviews</a></p></section>')
    source_name = f'{src["chain_ja"]}「{src["item_ja"]}」'
    sources = (f'<section class="sources"><h2>Original article and more weights</h2>'
               f'<p>Original Japanese review: <a class="source-link" href="{esc(src["url"])}" lang="ja">{esc(source_name)}</a> '
               f'on <span lang="ja">ネタフル</span> ({esc(fmt_date(src["date"]))})</p>'
               f'<p>More measured food weights (in Japanese): <a class="omosa-link" href="{esc(config["omosa_url"])}">{esc(config["omosa_name"])}</a></p>'
               f'</section>')
    content = (f'<article class="review" data-id="{a["id"]}">\n<h1>{esc(a["title_en"])}</h1>\n'
               f'<p class="meta">{chain_link(a, chains)} · Originally published in Japanese on {esc(fmt_date(src["date"]))}</p>\n'
               f'{sponsored}{hero}' + (f'<dl class="glance">{glance}</dl>\n' if glance else "") +
               f'<p class="verdict"><strong>Is it good?</strong> {esc(a["verdict_en"])}</p>\n'
               f'{body}\n{ad_slot(config)}{terms}\n{about_chain}\n{sources}\n</article>')
    return page(config, path=f"/reviews/{a['slug']}/", title=a["title_en"], description=a["description_en"],
                body=content, og_type="article", image=a.get("featured_image", ""))


def index_page(articles: list[dict], chains: dict, config: dict) -> str:
    body = (f'<h1>{esc(config["site_name"])}</h1>\n'
            f'<p class="lead">The English edition of the Japanese blog <span lang="ja">ネタフル</span>, running since 2003, featuring its food reviews. Every item is eaten and reviewed, '
            f'and many are weighed, so you can see how much food you actually get at Japanese chain restaurants and konbini '
            f'(convenience stores).</p>\n'
            f'<p><a href="/ranking/">See the weight ranking</a> · <a href="/chains/">Browse by chain</a></p>\n'
            f'<h2>Latest reviews</h2>\n{review_list(articles, chains, config)}')
    return page(config, path="/", title=config["site_name"], description=config["tagline"], body=body)


def chains_with_articles(articles: list[dict], chains: dict) -> list[str]:
    used = {a["chain"] for a in articles}
    return [slug for slug in chains if slug in used]


def chains_index_page(articles: list[dict], chains: dict, glossary: dict, config: dict) -> str:
    items = []
    for slug in chains_with_articles(articles, chains):
        c = chains[slug]
        n = sum(1 for a in articles if a["chain"] == slug)
        items.append(f'<li data-chain="{esc(slug)}"><a href="/chains/{esc(slug)}/">{esc(c["name_en"])}</a> '
                     f'<span lang="ja">({esc(c["name_ja"])})</span>: {n} review{"s" if n != 1 else ""}'
                     f'<p>{esc(c["description_en"])}</p></li>')
    terms = "".join(f'<dt>{esc(g["term"])} <span lang="ja">({esc(g["ja"])})</span></dt><dd>{esc(g["definition_en"])}</dd>'
                    for g in glossary.values())
    body = (f'<h1>Reviews by chain</h1>\n<ul class="chains">\n' + "\n".join(items) + "\n</ul>\n"
            f'<section class="terms"><h2>Glossary</h2><dl>{terms}</dl></section>')
    return page(config, path="/chains/", title="Reviews by chain",
                description="Food reviews grouped by Japanese restaurant and convenience-store chain, with a glossary of common terms.",
                body=body)


def chain_page(slug: str, articles: list[dict], chains: dict, config: dict) -> str:
    c = chains[slug]
    mine = [a for a in articles if a["chain"] == slug]
    body = (f'<h1>{esc(c["name_en"])} reviews <span lang="ja">({esc(c["name_ja"])})</span></h1>\n'
            f'<p class="lead">{esc(c["description_en"])}</p>\n{review_list(mine, chains, config)}')
    return page(config, path=f"/chains/{slug}/", title=f"{c['name_en']} reviews",
                description=f"{c['name_en']} food reviews with measured weights, prices, and nutrition facts.", body=body)


def ranking_sorted(articles: list[dict]) -> list[dict]:
    """Heaviest first; ties broken by newer article first."""
    newest_first = sorted(articles, key=lambda a: (a["source"]["date"], a["id"]), reverse=True)
    return sorted(newest_first, key=lambda a: -ranking_weight(a))  # stable sort keeps newest first on ties


def ranking_page(articles: list[dict], chains: dict, config: dict) -> str:
    rows = []
    for i, a in enumerate(ranking_sorted([x for x in articles if has_weight(x)]), 1):
        basis = "total" if a["weights"].get("total") else "single item"
        rows.append(f'<tr data-id="{a["id"]}" data-weight="{ranking_weight(a)}"><td class="num">{i}</td>'
                    f'<td><a href="/reviews/{esc(a["slug"])}/">{esc(a["item_en"])}</a>'
                    f'{" <small>· " + esc(a["size_en"]) + "</small>" if a.get("size_en") else ""}</td>'
                    f'<td>{chain_link(a, chains)}</td><td class="num">{fmt_g(ranking_weight(a))}</td>'
                    f'<td class="num">{fmt_yen(a["price"]["yen"]) if a.get("price") else "—"}</td><td>{basis}</td></tr>')
    body = ('<h1>Weight ranking</h1>\n'
            '<p class="lead">Every weighed item, heaviest first (reviews without a measured weight are not listed). Weights are the food only, without containers. '
            'For set meals, the weight is the total of the weighed parts (for example, the main dish plus the rice), '
            'so the rice size chosen changes the result.</p>\n'
            '<table class="ranking"><thead><tr><th scope="col">#</th><th scope="col">Item</th><th scope="col">Chain</th>'
            '<th scope="col">Weight</th><th scope="col">Price</th><th scope="col">Basis</th></tr></thead><tbody>\n'
            + "\n".join(rows) + "\n</tbody></table>")
    return page(config, path="/ranking/", title="Weight ranking: Japanese chain food, heaviest first",
                description="Measured weights of Japanese chain-restaurant and convenience-store food, heaviest first.", body=body)


def not_found_page(config: dict) -> str:
    body = '<h1>Page not found</h1>\n<p><a href="/">Back to the latest reviews</a></p>'
    return page(config, path="/404.html", title="Page not found", description="Page not found.", body=body, ads=False)


def sitemap(paths: list[tuple[str, str]], config: dict) -> str:
    base = config["site_url"].rstrip("/")
    urls = "\n".join(f"<url><loc>{esc(base + p)}</loc>{f'<lastmod>{d}</lastmod>' if d else ''}</url>" for p, d in paths)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}\n</urlset>\n'


# ---------------------------------------------------------------- build

def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# The site's own icon and share card, made by scripts/make_icons.py. logo.png is used by the site list at pochi.netaful.jp.
SITE_IMAGES = ("apple-touch-icon.png", "favicon.ico", "favicon.png", "logo.png", "ogp.jpg")


def build(docs: Path, articles_dir: Path = ARTICLES_DIR) -> dict:
    config, chains, glossary = load_config(), load_chains(), load_glossary()
    articles = load_articles(chains, glossary, config, articles_dir)
    if docs.exists():
        shutil.rmtree(docs)  # docs/ is fully generated; nothing in it is edited by hand
    docs.mkdir(parents=True)
    pages: list[tuple[str, str]] = []

    def out(rel: str, text: str, lastmod: str = "", in_sitemap: bool = True):
        write(docs / rel, text)
        if in_sitemap:
            url = "/" + rel[: -len("index.html")] if rel.endswith("index.html") else "/" + rel
            pages.append((url, lastmod))

    latest = articles[0]["source"]["date"][:10] if articles else ""
    out("index.html", index_page(articles, chains, config), latest)
    for a in articles:
        out(f"reviews/{a['slug']}/index.html", article_page(a, chains, glossary, config), a["source"]["date"][:10])
    out("chains/index.html", chains_index_page(articles, chains, glossary, config), latest)
    for slug in chains_with_articles(articles, chains):
        out(f"chains/{slug}/index.html", chain_page(slug, articles, chains, config), latest)
    out("ranking/index.html", ranking_page(articles, chains, config), latest)
    out("404.html", not_found_page(config), in_sitemap=False)
    write(docs / "sitemap.xml", sitemap(pages, config))
    write(docs / "robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {config['site_url'].rstrip('/')}/sitemap.xml\n")
    write(docs / "CNAME", config["site_url"].split("//", 1)[1].strip("/") + "\n")
    write(docs / ".nojekyll", "")
    (docs / "assets").mkdir(exist_ok=True)
    shutil.copy(STATIC / "style.css", docs / "assets" / "style.css")
    for name in SITE_IMAGES:
        shutil.copy(STATIC / "assets" / name, docs / "assets" / name)
    return {"articles": len(articles), "chains": len(chains_with_articles(articles, chains)),
            "html_pages": len(pages) + 1, "sitemap_urls": len(pages)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--docs-dir", type=Path, default=DEFAULT_DOCS, help="output directory (default: docs/)")
    args = ap.parse_args(argv)
    try:
        stats = build(args.docs_dir)
    except DataError as e:
        print(f"data error: {e}", file=sys.stderr)
        return 1
    print(json.dumps(stats))
    return 0


if __name__ == "__main__":
    sys.exit(main())
