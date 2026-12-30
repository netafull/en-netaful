#!/usr/bin/env python3
"""Turn segment-aligned English translations into data/articles/<id>.json (format 2).

  python3 scripts/import_translation.py --source /path/to/netafull-en-posts.jsonl.gz TRANSLATION.txt [...]
      [--omosa-items /path/to/omosa-pochi/data/items.json] [--dry-run]

The source file (original Japanese HTML) and the translation files are kept OUTSIDE the repository.
Only English text, extracted numbers, image URLs and the short Japanese chain/item names are written.

Translation file format (one or more articles):

  @ 219939
  chain: karayama
  slug: karayama-yurinchi-teishoku
  item: Yurinchi Teishoku
  size: Large rice                     (optional)
  title: Karayama "Yurinchi Teishoku" Review: ...
  desc: meta description
  verdict: short answer to "Is it good?"
  price: 979 list | note               (or: omosa | note, or: none; kinds: list, paid, incl_tax)
  weights: Rice 300 c9 ; Karaage 200 c10 | total 500 sum   (or: omosa | label1 ; label2 [| total ...], or: none)
                                       ({container and bones} after a label names the container)
  sponsored: FamilyMart provided the product for this review.   (optional)
  terms: teishoku, karaage             (optional, data/glossary.json keys)
  item_ja: 油淋鶏定食                    (optional override of the name taken from the title)
  1: English for segment 1
  3-5: English for segments 3 to 5, merged into one paragraph
  6-13: ul: item one ;; item two       (a bulleted list)
  17w: ... (the weight table is placed after this segment; otherwise it goes at the end)

Segments not listed are left out (images are always kept in place). Headings in the original become h2.

Number checks (the import stops for that article on an error):
  - each English segment's numbers with g / yen / kcal must appear in the same Japanese segment(s)
  - numbers in title / desc / verdict / size / notes / sponsored must appear somewhere in the original
  - weights and price must appear in the original (a parts_sum total is checked by addition)
Warnings (printed, not fatal): numbers in the Japanese segment missing from the English, and other bare
numbers in the English that are not in the Japanese segment.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_source  # noqa: E402
import generate_site as g  # noqa: E402
import segment  # noqa: E402

JA_NUM = re.compile(r"(?<![\d.,])(\d[\d,]*(?:\.\d+)?)\s*(kcal|キロカロリー|g|ｇ|グラム|円)")
EN_NUM = re.compile(r"(?<![\w.,])(\d[\d,]*(?:\.\d+)?)(?:\s|-)?(g|yen|kcal)\b")
BARE = re.compile(r"(?<![\w.,])(\d[\d,]*(?:\.\d+)?)")
BARE_JA = re.compile(r"(?<![\d.,])(\d[\d,]*(?:\.\d+)?)")
JA_UNIT = {"kcal": "kcal", "キロカロリー": "kcal", "g": "g", "ｇ": "g", "グラム": "g", "円": "yen"}


def numval(s: str):
    v = float(s.replace(",", ""))
    return int(v) if v.is_integer() else v


def ja_numbers(text: str) -> set:
    text = text.translate(str.maketrans("０１２３４５６７８９，．", "0123456789,."))
    return {(numval(v), JA_UNIT[u]) for v, u in JA_NUM.findall(text)}


def en_numbers(text: str) -> set:
    return {(numval(v), u) for v, u in EN_NUM.findall(text)}


def bare_numbers(text: str, ja: bool = False) -> set:
    text = text.translate(str.maketrans("０１２３４５６７８９，．", "0123456789,."))
    return {numval(v) for v in (BARE_JA if ja else BARE).findall(text)}


def parse_file(path: Path) -> list[dict]:
    arts, cur = [], None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^@\s*(\d+)\s*$", line)
        if m:
            cur = {"id": int(m.group(1)), "meta": {}, "segs": []}
            arts.append(cur)
            continue
        if cur is None:
            raise SystemExit(f"{path}: text before the first '@ <id>' line: {line[:40]}")
        m = re.match(r"^(\d+)(?:-(\d+))?(w?):\s*(.*)$", line)
        if m:
            a, b = int(m.group(1)), int(m.group(2) or m.group(1))
            cur["segs"].append({"from": a, "to": b, "w": bool(m.group(3)), "text": m.group(4).strip()})
            continue
        m = re.match(r"^([a-z_]+):\s*(.*)$", line)
        if m:
            cur["meta"][m.group(1)] = m.group(2).strip()
            continue
        raise SystemExit(f"{path}: cannot parse line: {line[:60]}")
    return arts


class ImportError_(ValueError):
    pass


def title_names(title: str) -> tuple[str, str]:
    chain = re.match(r"^【([^】]+)】", title)
    item = re.search(r"「([^」]+)」", title)
    return (chain.group(1) if chain else ""), (item.group(1) if item else "")


def split_container_label(text: str) -> tuple[str, str]:
    """'Biryani {container and bones}' -> ('Biryani', 'container and bones')."""
    m = re.match(r"^(.*?)\s*\{([^}]*)\}\s*(.*)$", text)
    if not m:
        return text.strip(), ""
    return (m.group(1) + (" " + m.group(3) if m.group(3) else "")).strip(), m.group(2).strip()


def parse_weights(spec: str, omosa: dict | None, aid) -> dict | None:
    if spec in ("", "none"):
        return None
    main, _, total_spec = spec.partition("| total")
    parts = []
    if main.strip().startswith("omosa"):
        if not omosa:
            raise ImportError_(f"{aid}: weights: omosa, but there is no omosa item")
        labels = [x.strip() for x in main.split("|", 1)[1].split(";")] if "|" in main else []
        if len(labels) != len(omosa["parts"]):
            raise ImportError_(f"{aid}: weights: omosa needs {len(omosa['parts'])} English labels")
        for lab, p in zip(labels, omosa["parts"]):
            lab, clab = split_container_label(lab)
            parts.append({"label_en": lab, "net_g": p["net_g"], "container_g": p.get("container_g")})
            if clab:
                parts[-1]["container_label_en"] = clab
        total = omosa.get("total")
        if not total_spec.strip():
            return {"parts": parts, "total": dict(total) if total else None}
    else:
        for chunk in main.split(";"):
            chunk, clab = split_container_label(chunk)
            m = re.match(r"^\s*(.+?)\s+([\d.]+)(?:\s+c([\d.]+))?\s*$", chunk)
            if not m:
                raise ImportError_(f"{aid}: cannot parse weight part {chunk!r}")
            parts.append({"label_en": m.group(1), "net_g": numval(m.group(2)),
                          "container_g": numval(m.group(3)) if m.group(3) else None})
            if clab:
                parts[-1]["container_label_en"] = clab
    total = None
    if total_spec.strip():
        m = re.match(r"^\s*([\d.]+)\s+(sum|net)\s*$", total_spec)
        if not m:
            raise ImportError_(f"{aid}: cannot parse total {total_spec!r}")
        total = {"g": numval(m.group(1)), "basis": "parts_sum" if m.group(2) == "sum" else "net"}
    return {"parts": parts, "total": total}


def parse_price(spec: str, omosa: dict | None, aid) -> dict | None:
    if spec in ("", "none"):
        return None
    main, _, note = spec.partition("|")
    main = main.strip()
    if main == "omosa":
        if not omosa or not omosa.get("price") or omosa["price"].get("kind") not in g.PRICE_KINDS:
            raise ImportError_(f"{aid}: price: omosa, but the omosa price is missing or not usable")
        return {"yen": omosa["price"]["yen"], "kind": omosa["price"]["kind"], "note_en": note.strip()}
    m = re.match(r"^([\d,]+)\s+(\w+)$", main)
    if not m or m.group(2) not in g.PRICE_KINDS:
        raise ImportError_(f"{aid}: cannot parse price {spec!r}")
    return {"yen": numval(m.group(1)), "kind": m.group(2), "note_en": note.strip()}


def build_article(t: dict, row: dict, omosa: dict | None, chains: dict, glossary: dict) -> tuple[dict, list[str]]:
    aid, meta, warns = t["id"], t["meta"], []
    segs = segment.segments(row["html"])
    by_n = {s["n"]: s for s in segs if "n" in s}
    full_ja = row["title"] + "\n" + segment.plain_text(row["html"])
    all_ja = ja_numbers(full_ja)
    chain_ja, item_ja = title_names(row["title"])
    if omosa:
        chain_ja = chain_ja or omosa["chain"]
    item_ja = meta.get("item_ja") or item_ja
    chain_ja = meta.get("chain_ja") or chain_ja or chains.get(meta.get("chain", ""), {}).get("name_ja", "")
    if not chain_ja or not item_ja:
        raise ImportError_(f"{aid}: chain_ja / item_ja not found in the title; give chain_ja: / item_ja:")

    # English segments
    used = set()
    blocks_for = {}  # first segment number -> block
    weights_after = None
    for s in t["segs"]:
        rng = list(range(s["from"], s["to"] + 1))
        for n in rng:
            if n not in by_n:
                raise ImportError_(f"{aid}: segment {n} does not exist")
            if n in used:
                raise ImportError_(f"{aid}: segment {n} translated twice")
            used.add(n)
        ja = "\n".join(by_n[n]["ja"] for n in rng)
        text = s["text"]
        if not text:
            raise ImportError_(f"{aid}: empty translation for segment {s['from']}")
        if text.startswith("ul:"):
            items = [x.strip() for x in text[3:].split(";;") if x.strip()]
            block = {"type": "ul", "items": items}
            en_text = " ".join(items)
        elif by_n[s["from"]]["kind"] == "h":
            block = {"type": "h2", "text": text}
            en_text = text
        else:
            block = {"type": "p", "text": text}
            en_text = text
        en, jan = en_numbers(en_text), ja_numbers(ja)
        extra = en - jan
        if extra:
            raise ImportError_(f"{aid}: segment {s['from']}: {sorted(extra)} not in the Japanese segment")
        missing = jan - en
        if missing:
            warns.append(f"{aid}: segment {s['from']}: Japanese has {sorted(missing)} not in the English")
        bare_extra = {v for v in bare_numbers(re.sub(r"7-Eleven|7 Premium|7-Premium", "", en_text)) if v not in bare_numbers(ja, ja=True)}
        bare_extra -= {y for y in (2025, 2026)}
        if bare_extra:
            warns.append(f"{aid}: segment {s['from']}: bare numbers {sorted(bare_extra)} not in the Japanese segment")
        blocks_for[s["from"]] = block
        if s["w"]:
            weights_after = s["from"]

    body, photo_i = [], 0
    n_photos = sum(1 for s in segs if s["kind"] == "img")
    nutrition = None
    nut_count = sum(1 for s in segs if s["kind"] == "nut")
    for s in segs:
        if s["kind"] == "img":
            photo_i += 1
            body.append({"type": "photo", "src": s["src"],
                         "alt_en": f"{meta.get('item', '')}: photo {photo_i} of {n_photos} from the original review"})
        elif s["kind"] == "nut":
            rows = [[segment.NUT_LABELS[l], numval(v), segment.UNIT_EN[u]] for l, v, u in s["lines"]]
            body.append({"type": "nutrition_list", "rows": rows})
            if nutrition is None and nut_count == 1:
                kcal = [v for lab, v, u in rows if u == "kcal"]
                if len(kcal) == 1:
                    nutrition = {"kcal": kcal[0]}
        elif s["n"] in blocks_for:
            body.append(blocks_for[s["n"]])
            if weights_after == s["n"]:
                body.append({"type": "weights"})

    weights = parse_weights(meta.get("weights", ""), omosa, aid)
    price = parse_price(meta.get("price", ""), omosa, aid)
    if weights and {"type": "weights"} not in body:
        # before the first nutrition list at the end, else at the end
        idx = next((i for i, b in enumerate(body) if b["type"] == "nutrition_list"), len(body))
        # step back over a heading directly before the nutrition list
        if idx < len(body) and idx > 0 and body[idx - 1]["type"] == "h2":
            idx -= 1
        body.insert(idx, {"type": "weights"})

    # whole-article number checks for the structured values
    if weights:
        for p in weights["parts"]:
            for v in (p["net_g"], p.get("container_g")):
                if v is not None and (v, "g") not in all_ja:
                    raise ImportError_(f"{aid}: weight {v}g not in the original")
        tot = weights.get("total")
        if tot and tot["basis"] == "net" and (tot["g"], "g") not in all_ja:
            raise ImportError_(f"{aid}: total {tot['g']}g not in the original")
    if price and (price["yen"], "yen") not in all_ja:
        raise ImportError_(f"{aid}: price {price['yen']} yen not in the original")

    sponsored = None
    if meta.get("sponsored"):
        sponsored = {"note_en": meta["sponsored"]}
    a = {
        "id": aid, "status": "published", "format": 2,
        "source": {"url": row["link"], "date": row["date"], "chain_ja": chain_ja, "item_ja": item_ja},
        "chain": meta.get("chain", ""), "slug": meta.get("slug", ""), "item_en": meta.get("item", ""),
        "size_en": meta.get("size", ""), "title_en": meta.get("title", ""),
        "description_en": meta.get("desc", ""), "verdict_en": meta.get("verdict", ""),
        "sponsored": sponsored, "featured_image": row.get("featured_image") or "",
        "glossary": [x.strip() for x in meta.get("terms", "").split(",") if x.strip()],
        "price": price, "weights": weights, "menu": None, "nutrition": nutrition,
        "extra_numbers": [], "body": body,
    }
    # numbers in free text outside the segments
    free = " ".join([a["title_en"], a["description_en"], a["verdict_en"], a["size_en"],
                     (price or {}).get("note_en", ""), (sponsored or {}).get("note_en", "")])
    computed = set()
    if weights and weights.get("total") and weights["total"]["basis"] == "parts_sum":
        computed.add((weights["total"]["g"], "g"))
    for v, u in sorted(en_numbers(free)):
        if (v, u) not in all_ja and (v, u) not in computed:
            raise ImportError_(f"{aid}: {v} {u} in title/desc/verdict/notes is not in the original")
    # record every number used in English text, with its Japanese form, so the page test can check it
    used_nums = set(en_numbers(free))
    for b in body:
        if b["type"] in ("p", "h2"):
            used_nums |= en_numbers(b["text"])
        elif b["type"] == "ul":
            used_nums |= en_numbers(" ".join(b["items"]))
    have = g.allowed_numbers(a)
    for v, u in sorted(used_nums, key=lambda x: (x[1], x[0])):
        if v in have[u]:
            continue
        forms = [f for f in check_source.ja_forms(v, u) if f in full_ja.replace("ｇ", "g")]
        if not forms:
            raise ImportError_(f"{aid}: {v} {u} has no Japanese form in the original")
        a["extra_numbers"].append({"value": v, "unit": u, "ja": forms[0]})
    g.validate_article(a, chains, glossary)
    return a, warns


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Import segment-aligned English translations.")
    ap.add_argument("--source", type=Path, required=True)
    ap.add_argument("--omosa-items", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("files", nargs="+", type=Path)
    args = ap.parse_args(argv)
    rows = check_source.load_source(args.source)
    omosa = {}
    if args.omosa_items:
        omosa = {int(x["post_id"]): x for x in json.loads(args.omosa_items.read_text(encoding="utf-8"))}
    chains, glossary = g.load_chains(), g.load_glossary()
    ok = bad = 0
    for f in args.files:
        for t in parse_file(f):
            try:
                if t["id"] not in rows:
                    raise ImportError_(f"{t['id']}: not in the source file")
                a, warns = build_article(t, rows[t["id"]], omosa.get(t["id"]), chains, glossary)
                probs = check_source.source_problems(a, rows[t["id"]])
                if probs:
                    raise ImportError_(f"{t['id']}: " + "; ".join(probs))
            except (ImportError_, g.DataError) as e:
                print(f"ERROR {e}")
                bad += 1
                continue
            for w in warns:
                print(f"warn  {w}")
            ok += 1
            if not args.dry_run:
                path = g.ARTICLES_DIR / f"{a['id']}.json"
                if path.exists() and g.load_json(path).get("format") != 2:
                    print(f"ERROR {a['id']}: {path.name} exists and is not format 2; not overwritten")
                    bad += 1
                    continue
                g.write(path, json.dumps(a, ensure_ascii=False, indent=1) + "\n")
    print(f"imported {ok}, errors {bad}{' (dry run)' if args.dry_run else ''}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
