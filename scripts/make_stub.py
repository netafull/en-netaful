#!/usr/bin/env python3
"""Create a draft article file (data/articles/<id>.json) to be translated.

  python3 scripts/make_stub.py --source /path/to/posts-text.jsonl.gz --id 220191 [--omosa-items /path/to/items.json]

- From the source file (kept outside the repo) it copies only the post ID, URL and date, the Japanese
  chain name and item name (taken from the title's 【chain】「item」 pattern). No article text is copied.
- With --omosa-items (data/items.json of 食べ物の重さポチ), the measured parts, containers, total and price are
  filled in from that record, so the numbers match omosa.netaful.jp. Otherwise they are left empty.
- The file is written with status "draft", which the generator skips. Fill in the English fields and the
  body, set status to "published", then run the tests and scripts/check_source.py.
- An existing file is never overwritten.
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

TITLE_RE = re.compile(r"^【([^】]+)】[^「]*「([^」]+)」")


def chain_slug(chain_ja: str, chains: dict) -> str:
    for slug, c in chains.items():
        if chain_ja in c.get("aliases_ja", []) or chain_ja == c["name_ja"]:
            return slug
    return ""


def omosa_record(path: Path, post_id: int) -> dict | None:
    data = g.load_json(path)
    items = data if isinstance(data, list) else data.get("items", [])
    recs = [r for r in items if r.get("post_id") == post_id]
    return recs[0] if recs else None


def make_stub(row: dict, chains: dict, omosa: dict | None) -> dict:
    m = TITLE_RE.match(row["title"])
    chain_ja, item_ja = (m.group(1), m.group(2)) if m else ("", "")
    slug = chain_slug(chain_ja, chains)
    if slug:
        chain_ja = chains[slug]["name_ja"]
    stub = {
        "id": int(row["id"]),
        "status": "draft",
        "source": {"url": row["link"], "date": row["date"], "chain_ja": chain_ja, "item_ja": item_ja},
        "chain": slug,
        "slug": "",
        "item_en": "",
        "size_en": "",
        "title_en": "",
        "description_en": "",
        "verdict_en": "",
        "glossary": [],
        "price": {"yen": None, "kind": "list", "note_en": ""},
        "weights": {"parts": [], "total": None},
        "menu": None,
        "nutrition": None,
        "extra_numbers": [],
        "body": [],
    }
    if omosa:
        if omosa.get("product"):
            stub["source"]["item_ja"] = omosa["product"]
        stub["weights"]["parts"] = [
            {"label_en": "", "label_ja": p.get("label", ""), "net_g": p["net_g"], "container_g": p.get("container_g")}
            for p in omosa.get("parts", []) if p.get("net_g") is not None]
        if omosa.get("total"):
            stub["weights"]["total"] = {"g": omosa["total"]["g"], "basis": omosa["total"]["basis"]}
        if omosa.get("price"):
            stub["price"]["yen"] = omosa["price"].get("yen")
            stub["price"]["kind"] = omosa["price"].get("kind", "list")
    return stub


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Create a draft article file to translate.")
    ap.add_argument("--source", type=Path, required=True)
    ap.add_argument("--id", type=int, required=True)
    ap.add_argument("--omosa-items", type=Path)
    ap.add_argument("--out-dir", type=Path, default=g.ARTICLES_DIR)
    args = ap.parse_args(argv)
    rows = check_source.load_source(args.source)
    if args.id not in rows:
        print(f"{args.id} not in {args.source}", file=sys.stderr)
        return 1
    out = args.out_dir / f"{args.id}.json"
    if out.exists():
        print(f"{out} already exists; not overwriting", file=sys.stderr)
        return 1
    omosa = omosa_record(args.omosa_items, args.id) if args.omosa_items else None
    stub = make_stub(rows[args.id], g.load_chains(), omosa)
    g.write(out, json.dumps(stub, ensure_ascii=False, indent=2) + "\n")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
