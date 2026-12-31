# en.netaful.jp — Netafull (English food reviews)

ネタフルの「PICKUP」食べ物レビュー（チェーン店・コンビニ）を英語化して載せる静的サイト。各記事に実測の重さ・価格・栄養成分を出し、チェーン別一覧と重さランキングを持つ。

**状態: 公開中。** 2026-12-31 に https://en.netaful.jp/ で公開した（GitHub Pages、main の `/docs`）。公開後の変更はブランチで作業し、マサトの確認後にマージする。

- 生成: `scripts/generate_site.py` が `data/` から `docs/` 一式を作る（標準ライブラリのみ）。GitHub Pages（main /docs）想定。
- 写真: 元記事の画像（アイキャッチと本文画像）を直リンクで出す（所有者承認、2026-12-30）。画像ファイルは同梱しない。
- アイコンと共有用画像: `static/assets/`（墨色の「N」ボタン、所有者が選択、2026-12-31）。写真の無いページは共有用画像 `ogp.jpg` を og:image に出す。見た目を変えるときだけ `scripts/make_icons.py` で作り直す（所有者のMacでだけ動く）。`logo.png` はポチフルの一覧で使う。
- 載せないもの: Substack への導線、RSS。
- ポチフル（一覧のみ。新着には出さない）とネタフルのローテーターから、このサイトへリンクする（所有者が決定、2026-12-31）。設定はそれぞれの側にある。
- **日本語記事の全文・タイトル・posts-text.jsonl.gz はリポジトリに入れない。** 入れてよいのは英語化した本文、抽出した数値、元記事の ID・URL・日付、日本語の店名・商品名（元記事へのリンク文に使う）だけ。元記事との照合はリポジトリ外のファイルで行う。

## 使い方

```bash
python3 scripts/generate_site.py                 # docs/ を作り直す（docs/ は全部生成物。手で直さない）
python3 scripts/generate_site.py --docs-dir /tmp/x   # 出力先を変える
python3 -m unittest discover -s tests            # テスト
python3 -m http.server -d docs 8000              # ローカルで確認 → http://localhost:8000/

# 元記事（リポジトリ外）との照合。数字・日付・商品名が原文にあるかを見る
python3 scripts/check_source.py --source /path/to/posts-text.jsonl.gz
# まだデータが無い新しい記事の候補（config の record_from 以降、新しい順）。標準出力のみ
python3 scripts/check_source.py --source /path/to/posts-text.jsonl.gz --candidates 10
# 英語訳ファイル（段落番号つき、リポジトリ外）から data/articles/<id>.json を作る。数字は段落ごとに原文と照合し、合わなければ止まる
python3 scripts/import_translation.py --source /path/to/netafull-en-posts.jsonl.gz --omosa-items /path/to/omosa-pochi/data/items.json TRANSLATION.txt
# 下書きを作る（数値は重さポチの items.json から入れられる）
python3 scripts/make_stub.py --source /path/to/posts-text.jsonl.gz --id 220191 --omosa-items /path/to/omosa-pochi/data/items.json
```

テストのうち元記事との照合（`tests/test_data.py` の `AgainstOriginal`）は、元記事ファイルがあるときだけ動く。場所は環境変数 `EN_NETAFUL_SOURCE`、なければ `../netafull-weights/posts-text.jsonl.gz`。無ければ skip される（CI では skip）。

## ページ

| URL | 中身 |
|---|---|
| `/` | 新しい順のレビュー一覧 |
| `/reviews/<slug>/` | 記事ページ（英語本文・重さ表・メニュー価格・栄養成分・用語解説・チェーン解説・元記事と重さポチへのリンク） |
| `/chains/` | チェーン一覧（記事のあるチェーンだけ）と用語集 |
| `/chains/<chain>/` | チェーン別の記事一覧 |
| `/ranking/` | 重さランキング（重い順。同じ重さは新しい記事が先） |
| `/404.html`・`sitemap.xml`・`robots.txt`・`CNAME`・`.nojekyll` | |

## データ差し替えの手順

1. 元記事の JSON Lines（`posts-text.jsonl.gz` と同じ形。1行1記事で `id`・`date`・`link`・`title`・`text` を持つ）をリポジトリの**外**に置く。
2. `check_source.py --candidates N` で候補を見て、英語化する記事を選ぶ（食べ物以外の記事も出るので目で選ぶ）。
3. `make_stub.py --id <ID>` で `data/articles/<ID>.json` の下書き（`status: "draft"`）を作る。`--omosa-items` を付けると重さポチの値（部位・容器・合計・価格）が入る。
4. 英語の各項目と `body` を書き、数値を原文で確かめて `status` を `"published"` にする。
5. `check_source.py --source ...` と `python3 -m unittest discover -s tests` を通し、`generate_site.py` で `docs/` を作り直す。

`config.json` の `record_from`（いまは `2025-12-30`＝直近1年）より古い記事は、データがあっても出さない。

## 入力スキーマ

### `data/articles/<id>.json`（1記事1ファイル。ファイル名は投稿 ID）

| キー | 型 | 説明 |
|---|---|---|
| `id` | int | 元記事の WordPress 投稿 ID |
| `status` | `"published"` / `"draft"` | draft は生成しない（source だけ検査） |
| `source.url` | str | 元記事 URL（`https://netaful.jp/` で始まり、7桁0埋めの ID を含む） |
| `source.date` | str | 元記事の公開日時（ISO 8601、元データの `date` そのまま） |
| `source.chain_ja` / `source.item_ja` | str | 日本語の店名・商品名（60字以内。元記事へのリンク文に使う） |
| `chain` | str | `data/chains.json` のキー |
| `slug` | str | URL `/reviews/<slug>/`（英数字とハイフン、全記事で一意） |
| `item_en` / `size_en` | str | 英語の商品名 / サイズ（例 `Extra-large rice`。無ければ空文字） |
| `title_en` | str | 英語タイトル。`Review` とランキング用の重さ（例 `642g`）を必ず含む |
| `description_en` / `verdict_en` | str | meta description / 「美味しい？」への短い答え |
| `glossary` | list[str] | `data/glossary.json` のキー。記事末に用語解説を出す |
| `price` | `{yen, kind, note_en}` | 一覧・ランキングに出す価格。`kind` は `list`（通常価格）か `paid`（支払額） |
| `weights.parts` | list | 量った部位。`label_en`・`label_ja`・`net_g`（中身）・`container_g`（容器、無ければ null）・任意で `container_label_en`（例 `cup`） |
| `weights.total` | `{g, basis}` / null | 合計。`basis: parts_sum` は部位の中身の合計（一致しないと生成が止まる）、`net` は記事に書かれた中身の合計。部位が1つなら null でよく、その値がランキングに使われる |
| `menu` | `{intro_en, items:[{name_en, yen, regular_yen?}]}` / null | 記事に載っているメニューと価格 |
| `nutrition` | `{label_en, kcal, protein_g, fat_g, carbs_g, sugar_g?, fiber_g?, salt_g?}` / null | 記事に載っている栄養成分（載っていなければ null。推測で埋めない） |
| `extra_numbers` | list[`{value, unit, ja, why}`] | 上記以外で本文に出す数字（割引額など）。`unit` は `g`/`yen`/`kcal`、`ja` は原文での表記 |
| `body` | list | 本文ブロック。`{"type":"p","text"}`・`{"type":"h2","text"}`・`{"type":"photo","src","alt_en"}`（元記事の画像。旧形式は `caption_en` のプレースホルダー）・`{"type":"nutrition_list","rows"}`・`{"type":"ul","items"}`・`{"type":"weights"}`（1回だけ）・`{"type":"menu"}`・`{"type":"nutrition"}` |

数字の約束（テストで固定）:
- 本文・表・一覧に出る「数字＋g/yen/kcal」は、すべてその記事の `weights`・`price`・`menu`・`nutrition`・`extra_numbers` のどれかにある値でなければならない。
- それらの値は、`basis: parts_sum` の合計（足し算で検査）を除き、すべて元記事の本文に出てくること（`check_source.py`）。英語本文に書いた日付（`December 22, 2026`）も原文に `2026年12月22日` としてあること。
- 円をドルに換算した額など、元記事に無い数字は書かない。

### `data/chains.json`

`{"<slug>": {"name_en", "name_ja", "kind": "restaurant"|"konbini", "description_en", "aliases_ja": [...]}}`。`aliases_ja` は元記事タイトルの【】内の表記（例 `セブン`）から slug を引くのに使う。

### `data/glossary.json`

`{"<key>": {"term", "ja", "definition_en"}}`。チェーン一覧ページに全件、記事ページには `glossary` に挙げたものだけ出る。

### `config.json`

`site_url`・`site_name`・`tagline`・`lang`・`record_from`（これより前の記事は出さない）・`omosa_url`・`omosa_name`・`netaful_url`・`ga_measurement_id`（GA4の測定ID。空にするとタグもフッターの開示文も出ない）・`adsense_client_id`・`adsense_ad_slot`（ほかのポチと同じ手動の広告枠。どちらかを空にすると広告は出ない。404ページには出さない）・`published`（公開済みなので true。生成には影響しない目印）。
