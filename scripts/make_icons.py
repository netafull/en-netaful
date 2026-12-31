#!/usr/bin/env python3
"""Netafull 英語版のアイコンと共有用画像（OGP）を static/assets/ に書き出す。

ポチシリーズと同じ押しボタンの形で、字は「N」、色は墨色（所有者が選択、2026-12-31）。
所有者のMacでだけ動く: ~/Documents/Claude/Code/pochi-branding とヘッドレスChrome、ネット接続（Googleフォント）が必要。
作り直すのは見た目を変えるときだけ。書き出したファイルはコミットし、generate_site.py が docs/assets/ へコピーする。
実行: python3 scripts/make_icons.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path.home() / "Documents/Claude/Code/pochi-branding"))
import make_branding  # noqa: E402
import ogp_html as ogp_mod  # noqa: E402
from icon_svg import shade  # noqa: E402

COLOR = "#33373D"
TITLE, TAGLINE = "Netafull", "Japanese food, reviewed and weighed"
OUT = Path(__file__).resolve().parent.parent / "static" / "assets"


def icon_n(color: str, variant: str = "large", square: bool = False) -> str:
    """pochi-branding の icon() と同じボタン。Nの大きさと位置はネタフルエディタのアイコンに合わせた。"""
    if variant == "small":
        r, top, depth, fs, ty = 30, 31, 3, 39, 31.4
        gloss, opacity, width = "M8.5 24 A25 25 0 0 1 19 10", ".7", "4.4"
    else:
        r, top, depth, fs, ty = 28, 29.5, 6, 37, 30
        gloss, opacity, width = "M13.5 22 A21 21 0 0 1 25 10.5", ".55", "3.6"
    before = (f'<rect width="64" height="64" fill="{shade(color, 1.86)}"/><g transform="translate(6.4 6.4) scale(.8)">'
              if square else "<g>")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">{before}'
        f'<circle cx="32" cy="{top + depth}" r="{r}" fill="{shade(color, .68)}"/>'
        f'<circle cx="32" cy="{top}" r="{r}" fill="{color}"/>'
        f'<path d="{gloss}" fill="none" stroke="#fff" stroke-opacity="{opacity}" stroke-width="{width}" stroke-linecap="round"/>'
        f'<text x="32.55" y="{ty}" text-anchor="middle" dominant-baseline="central" font-family="Fredoka" '
        f'font-weight="700" font-size="{fs}" fill="#fff">N</text></g></svg>'
    )


# pochi-branding の関数が使う icon() を、このスクリプトの中だけ差し替える（ファイルは書き換えない）
make_branding.icon = icon_n
ogp_mod.icon = icon_n


def main() -> None:
    icon, render = make_branding.icon_html, make_branding.render_html
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        render(icon(COLOR, "large", 132), 132, 132, tmp / "logo.png", transparent=True)
        render(icon(COLOR, "small", 96), 96, 96, tmp / "favicon.png", transparent=True)
        render(icon(COLOR, "large", 180, square=True, transparent=False), 180, 180, tmp / "apple-touch-icon.png")
        sizes = {}
        for s in (16, 32, 48):
            sizes[s] = tmp / f"f{s}.png"
            render(icon(COLOR, "small", s), s, s, sizes[s], transparent=True)
        make_branding.make_ico(sizes, OUT / "favicon.ico")
        render(ogp_mod.ogp_html(TITLE, TAGLINE, COLOR), 1200, 630, tmp / "ogp.png")
        make_branding.png_to_jpeg(tmp / "ogp.png", OUT / "ogp.jpg")
        for name in ("logo.png", "favicon.png", "apple-touch-icon.png"):
            (OUT / name).write_bytes((tmp / name).read_bytes())


if __name__ == "__main__":
    main()
