"""書き出したフォントの幅と寸法を確かめる。

LIEVRE_TERM_FONTS に、ビルドの出力（ttf/・web/・widths.json のある場所。nix build の result/share/lievre-term）を渡す。
LIEVRE_TERM_UCD を渡すと、widths.json が Unicode のデータから作り直したものと同じかも確かめる。
LIEVRE_TERM_SOURCES を渡すと、Lievre Sans が Plex Sans JP から chws と行の箱のほかを変えていないかも確かめる。
"""

import json
import os
import re
from functools import cache
from itertools import pairwise
from pathlib import Path

import pytest
import uharfbuzz as hb
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

from lievre_term import condense, jis, sans, web
from lievre_term import config as C
from lievre_term import glyphs as G
from lievre_term import keys as K
from lievre_term import widths as W

OUT = Path(os.environ.get('LIEVRE_TERM_FONTS', 'result/share/lievre-term'))
CASES = [(v, w) for v in C.VARIANTS.values() for w in C.WEIGHTS.values()]
IDS = [f'{v.id}-{w.css}' for v, w in CASES]

if not (OUT / 'ttf').is_dir():
    pytest.skip(f'{OUT}/ttf がありません（先に nix build する）', allow_module_level=True)


def ttf_path(variant: C.Variant, weight: C.Weight) -> Path:
    return OUT / 'ttf' / f'{variant.file_stem}-{weight.style}.ttf'


@cache
def font(variant: C.Variant, weight: C.Weight) -> TTFont:
    # 手元で一部だけ組んだときは、組んでいないものを飛ばす（全部そろっているかは test_everything_is_built）。
    path = ttf_path(variant, weight)
    if not path.exists():
        pytest.skip(f'{path.name} を組んでいない')
    return TTFont(path)


@pytest.mark.skipif(
    not os.environ.get('LIEVRE_TERM_ALL'), reason='LIEVRE_TERM_ALL がない（nix flake check で確かめる）'
)
def test_everything_is_built():
    missing = [ttf_path(v, w).name for v, w in CASES if not ttf_path(v, w).exists()]
    missing += [ttf_path(C.SANS, w).name for w in C.WEIGHTS.values() if not ttf_path(C.SANS, w).exists()]
    faces = [*C.VARIANTS.values(), C.SANS]
    missing += [f'{v.id}.css' for v in faces if not (OUT / 'web' / f'{v.id}.css').exists()]
    assert not missing, missing


@cache
def table() -> bytearray:
    return W.from_json(json.loads((OUT / 'widths.json').read_text()))


def advance(f: TTFont, cp: int) -> int:
    return f['hmtx'][f.getBestCmap()[cp]][0]


def bounds(f: TTFont, cp: int):
    g = f['glyf'][f.getBestCmap()[cp]]
    g.recalcBounds(f['glyf'])
    return g.xMin, g.yMin, g.xMax, g.yMax


@pytest.mark.parametrize(('variant', 'weight'), CASES, ids=IDS)
def test_every_advance_matches_width_table(variant, weight):
    f = font(variant, weight)
    w = table()
    wrong = [
        f'U+{cp:04X} は {f["hmtx"][g][0]}（表では {w[cp]} セル）'
        for cp, g in f.getBestCmap().items()
        if f['hmtx'][g][0] != w[cp] * C.CELL
    ]
    assert not wrong, '\n'.join(wrong[:20])


@pytest.mark.parametrize(('variant', 'weight'), CASES, ids=IDS)
def test_latin_is_half_of_japanese(variant, weight):
    f = font(variant, weight)
    for ch in 'Aa0@~ ':
        assert advance(f, ord(ch)) == C.UPM // 2
    if variant.cjk:
        for ch in 'あア日本語漢、。　':
            assert advance(f, ord(ch)) == C.UPM
        assert advance(f, ord('ｱ')) == C.UPM // 2  # 半角カナ


@pytest.mark.parametrize(('variant', 'weight'), CASES, ids=IDS)
def test_metrics_are_the_cell(variant, weight):
    f = font(variant, weight)
    assert (f['hhea'].ascent, f['hhea'].descent, f['hhea'].lineGap) == (C.ASCENT, C.DESCENT, 0)
    os2 = f['OS/2']
    assert (os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap) == (C.ASCENT, C.DESCENT, 0)
    assert os2.fsSelection & (1 << 7), 'USE_TYPO_METRICS'
    assert os2.usWeightClass == weight.css
    assert f['post'].isFixedPitch == 1
    assert f['head'].unitsPerEm == C.UPM


@pytest.mark.parametrize(('variant', 'weight'), CASES, ids=IDS)
def test_lievre_glyphs_fill_the_cell(variant, weight):
    f = font(variant, weight)
    lo, hi = C.DESCENT, C.ASCENT
    b = C.BLEED
    for cp in G.CODEPOINTS:
        assert advance(f, cp) == C.CELL
        x0, y0, x1, y1 = bounds(f, cp)
        assert x0 >= -b and x1 <= C.CELL + b and y0 >= lo - b and y1 <= hi + b, f'U+{cp:04X} がセルの外へ出ている'

    def reach(cp, left=False, right=False, bottom=False, top=False):
        x0, y0, x1, y1 = bounds(f, cp)
        for flag, ok in ((left, x0 <= 0), (right, x1 >= C.CELL), (bottom, y0 <= lo), (top, y1 >= hi)):
            if flag:
                assert ok, f'U+{cp:04X} がセルの端に届いていない: {(x0, y0, x1, y1)}'

    reach(0xE500, right=True, bottom=True)  # 左上の角
    reach(0xE501, left=True, bottom=True)
    reach(0xE502, right=True, top=True)
    reach(0xE503, left=True, top=True)
    reach(0xE504, left=True, right=True)  # 横の辺
    reach(0xE505, bottom=True, top=True)  # 縦の辺
    reach(0xE506, right=True, bottom=True, top=True)  # ボタンの左端
    reach(0xE507, left=True, bottom=True, top=True)
    reach(0xE508, right=True)  # フォーカスの括弧
    reach(0xE509, left=True)


@pytest.mark.parametrize(('variant', 'weight'), CASES, ids=IDS)
def test_box_drawing_connects(variant, weight):
    f = font(variant, weight)
    x0, _, x1, _ = bounds(f, 0x2500)
    assert x0 <= 0 and x1 >= C.CELL
    _, y0, _, y1 = bounds(f, 0x2502)
    assert y0 <= C.DESCENT and y1 >= C.ASCENT
    assert bounds(f, 0x2588) == (0, C.DESCENT, C.CELL, C.ASCENT)
    # 網はセルの左下の角から升目を刻み、セルの外へ出ない（隣のセルと模様がつながる）。
    # 中と濃はセルの端から端まで届く。
    for cp in G.SHADES:
        x0, y0, x1, y1 = bounds(f, cp)
        assert (x0, y0) == (0, C.DESCENT) and x1 <= C.CELL and y1 <= C.ASCENT, f'U+{cp:04X}'
    for cp in (0x2592, 0x2593):
        assert bounds(f, cp) == (0, C.DESCENT, C.CELL, C.ASCENT), f'U+{cp:04X}'


@pytest.mark.parametrize(
    ('variant', 'weight'), [c for c in CASES if c[0].cjk], ids=[i for c, i in zip(CASES, IDS) if c[0].cjk]
)
def test_kanji_sit_on_the_cell_center(variant, weight):
    f = font(variant, weight)
    centers = []
    for ch in '永国東語漢字日本田中十':
        _, y0, _, y1 = bounds(f, ord(ch))
        centers.append((y0 + y1) / 2)
    mean = sum(centers) / len(centers)
    assert abs(mean - C.CELL_CENTER) <= 12, f'漢字の中心 {mean:.1f}、セルの中心 {C.CELL_CENTER}'


@pytest.mark.parametrize(('variant', 'weight'), CASES, ids=IDS)
def test_coverage_follows_the_variant(variant, weight):
    cmap = font(variant, weight).getBestCmap()
    kanji = {cp for cp in cmap if jis.is_ideograph(cp)}
    if variant.cjk is None:
        assert not kanji and ord('あ') not in cmap
    elif variant.cjk == 'jp1':
        assert kanji <= jis.level1() and len(kanji) == len(jis.level1()) == 2965
        assert ord('亜') in cmap and ord('弌') not in cmap  # 第1水準の最初と第2水準の最初
    else:
        assert ord('弌') in cmap and len(kanji) > 10000
    nerd = {0xE0B0, 0xE0A0, 0xF015, 0xF0001}
    assert (nerd <= set(cmap)) if variant.nerd else not (nerd & set(cmap))
    # lievre の私用領域には lievre の字形しかない。
    assert {cp for cp in cmap if 0xE500 <= cp <= 0xE53F} == set(G.CODEPOINTS)


@pytest.mark.parametrize(('variant', 'weight'), CASES, ids=IDS)
def test_names_avoid_reserved_font_names(variant, weight):
    f = font(variant, weight)
    for record in f['name'].names:
        if record.nameID in (1, 3, 4, 6, 16):
            text = record.toUnicode()
            assert 'Plex' not in text and 'Pomicons' not in text, text
    assert f['name'].getDebugName(16) == variant.family
    assert f['name'].getDebugName(17) == weight.style


def test_width_table_samples():
    w = table()
    # 見えない字や私用領域の字を生で書くと整形で読めなくなるので、符号位置で書く。
    samples = {
        ord('A'): 1, 0x25CB: 1, 0x00D7: 1, 0x2212: 1, 0x2191: 1, 0x2193: 1,  # A ○ × − ↑ ↓
        0x2500: 1, 0x2502: 1, 0x256D: 1, 0x2026: 1,  # ─ │ ╭ …
        0x30FB: 2, 0x3042: 2, 0x6F22: 2, 0x3000: 2, 0xFF71: 1,  # ・ あ 漢 全角空白 半角ｱ
        0x0301: 0, 0x200B: 0, 0xE500: 1, 0xF0001: 1, 0x26A1: 2,  # 結合文字 ゼロ幅空白 lievre Nerd ⚡
    }  # fmt: skip
    wrong = {f'U+{cp:04X}': w[cp] for cp, n in samples.items() if w[cp] != n}
    assert not wrong


@pytest.mark.skipif('LIEVRE_TERM_UCD' not in os.environ, reason='LIEVRE_TERM_UCD がない')
def test_width_table_is_built_from_ucd():
    assert W.compute(Path(os.environ['LIEVRE_TERM_UCD'])) == table()


def font_faces(css: str):
    """CSS の @font-face を {'font-family': ..., ...} の並びで返す。"""
    faces = []
    for block in re.findall(r'@font-face \{(.*?)\}', css, re.DOTALL):
        decl = {}
        for line in block.strip().splitlines():
            key, _, value = line.strip().rstrip(';').partition(':')
            decl[key.strip()] = value.strip()
        faces.append(decl)
    return faces


@pytest.mark.parametrize('variant', [*C.VARIANTS.values(), C.SANS], ids=[*C.VARIANTS, C.SANS.id])
def test_web_css_covers_the_font(variant):
    path = OUT / 'web' / f'{variant.id}.css'
    if not path.exists():
        pytest.skip(f'{path.name} を組んでいない')
    css = path.read_text()
    faces = font_faces(css)
    assert {f['font-family'] for f in faces} == {f"'{variant.family}'"}
    for weight in C.WEIGHTS.values():
        if not ttf_path(variant, weight).exists():
            continue  # 組んでいない太さ
        mine = [f for f in faces if f['font-weight'] == str(weight.css)]
        assert mine, f'{weight.css} の @font-face がない'
        ttf = font(variant, weight)
        cmap = ttf.getBestCmap()
        seen = set()
        for face in mine:
            assert face['font-display'] == 'swap' and face['font-style'] == 'normal'
            ranges = web.parse_unicode_range(face['unicode-range'])
            assert not (ranges & seen), 'unicode-range が重なっている'
            seen |= ranges
            path = OUT / 'web' / re.fullmatch(r"url\('(.+)'\) format\('woff2'\)", face['src'])[1]
            part = TTFont(path)
            assert part.flavor == 'woff2'
            assert set(part.getBestCmap()) == ranges, f'{path.name} の字が unicode-range と違う'
            assert (part['hhea'].ascent, part['hhea'].descent) == (ttf['hhea'].ascent, ttf['hhea'].descent)
            for cp, g in part.getBestCmap().items():
                assert part['hmtx'][g][0] == ttf['hmtx'][cmap[cp]][0]
        assert seen == set(cmap), 'unicode-range を合わせてもフォントの字にならない'


def test_line_center_is_the_ideographic_center():
    # 表意文字の字面の枠（Plex Sans JP の BASE、-120〜880）の中央を、行の箱の中央に置く。Web の 'Lievre Sans' と同じ。
    assert (C.ASCENT + C.DESCENT) / 2 == C.CELL_CENTER == (-120 + 880) / 2


@pytest.mark.parametrize(('variant', 'weight'), CASES, ids=IDS)
def test_latin_matches_the_body_text(variant, weight):
    # 英大文字の高さは本文（Plex Sans JP）と同じ 733、ベースラインは動かさない。
    f = font(variant, weight)
    _, y0, _, y1 = bounds(f, ord('H'))
    assert (y0, y1) == (0, C.LATIN_CAP)
    # 英大文字の中央は、本文と同じく行の中央の少し下（0.38 − 0.733 / 2 ≒ 0.013em）。
    assert abs((y0 + y1) / 2 - C.CELL_CENTER) <= 15


@pytest.mark.parametrize(('variant', 'weight'), CASES, ids=IDS)
def test_latin_strokes_follow_the_body_text(variant, weight):
    # 縦の線も横の線も、本文の同じ太さの線の STROKE_RATIO 倍（丸めの分だけ許す）。
    v, h = condense.stems(font(variant, weight), font(variant, weight).getBestCmap()[ord('H')])
    sans_v, sans_h = C.SANS_STEMS[weight.css]
    assert abs(v - sans_v * C.STROKE_RATIO) <= 2, f'縦の線 {v}'
    assert abs(h - sans_h * C.STROKE_RATIO) <= 2, f'横の線 {h}'


# キーの記号（⌘ ⇧ ⌥ など）。
KEY = {name: cp for cp, name in K.CODEPOINTS.items()}


class Edges(BasePen):
    """輪郭を短い線分にばらす。"""

    def __init__(self, glyph_set):
        super().__init__(glyph_set)
        self.edges = []

    def _moveTo(self, pt):
        self.start = pt

    def _lineTo(self, pt):
        self.edges.append((self._getCurrentPoint(), pt))

    def _curveToOne(self, a, b, c):
        prev = p = self._getCurrentPoint()
        for i in range(1, 17):
            t = i / 16
            k = ((1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t**3)
            q = tuple(sum(w * pt[n] for w, pt in zip(k, (p, a, b, c))) for n in (0, 1))
            self.edges.append((prev, q))
            prev = q

    def _closePath(self):
        self.edges.append((self._getCurrentPoint(), self.start))


def runs(f: TTFont, cp: int, *, y=None, x=None) -> list[tuple[float, float]]:
    """字を横（y を渡す）か縦（x を渡す）の直線で切ったときの、墨のある区間。"""
    glyph_set = f.getGlyphSet()
    pen = Edges(glyph_set)
    glyph_set[f.getBestCmap()[cp]].draw(pen)
    axis, at = (1, y) if x is None else (0, x)
    hits = []
    for a, b in pen.edges:
        if (a[axis] <= at) != (b[axis] <= at):
            t = (at - a[axis]) / (b[axis] - a[axis])
            hits.append((a[1 - axis] + t * (b[1 - axis] - a[1 - axis]), 1 if b[axis] > a[axis] else -1))
    out, wind = [], 0
    for pos, step in sorted(hits):
        if wind == 0:
            start = pos
        wind += step
        if wind == 0:
            out.append((start, pos))
    return out


def widths_of(spans):
    return [b - a for a, b in spans]


@pytest.mark.parametrize(('variant', 'weight'), CASES, ids=IDS)
def test_keys_stay_inside_the_cell(variant, weight):
    # 左右に余白が残るので、どの順に続けても隣の字と付かない。上下は英大文字の高さの中で、中央がそろう。
    f = font(variant, weight)
    for name, cp in KEY.items():
        assert advance(f, cp) == C.CELL, name
        x0, y0, x1, y1 = bounds(f, cp)
        margin = C.KEY_DENSE_BEARING if name == 'command' else C.KEY_BEARING
        assert x0 >= margin and x1 <= C.CELL - margin, f'{name} の左右 {x0}〜{x1}'
        assert y0 >= 0 and y1 <= C.LATIN_CAP, f'{name} の上下 {y0}〜{y1}'
        assert abs((y0 + y1) / 2 - C.LATIN_CAP / 2) <= 1, f'{name} の中央 {(y0 + y1) / 2}'
        assert abs((x0 + x1) / 2 - C.CELL / 2) <= 1, f'{name} の左右の中央 {(x0 + x1) / 2}'
    for name in ('command', 'shift', 'option', 'escape', 'capsLock', 'return'):
        _, y0, _, y1 = bounds(f, KEY[name])
        assert (y0, y1) == (0, C.LATIN_CAP), f'{name} の高さが英大文字と違う'


@pytest.mark.parametrize(('variant', 'weight'), CASES, ids=IDS)
def test_key_strokes_follow_the_weight(variant, weight):
    f = font(variant, weight)
    v, h = condense.stems(f, f.getBestCmap()[ord('H')])
    dv, dh = C.KEY_DENSE[weight.css]
    mid = C.LATIN_CAP / 2
    left, right = C.KEY_BEARING + 5, C.CELL - C.KEY_BEARING - 5
    # 英数字の 'H' と同じ太さ。
    got = {
        'option の横線': (widths_of(runs(f, KEY['option'], x=right))[-1], h),
        'tab の縦線': (widths_of(runs(f, KEY['tab'], y=mid + 270))[-1], v),
        'tab の軸': (widths_of(runs(f, KEY['tab'], x=left))[0], h),
        'return の縦線': (widths_of(runs(f, KEY['return'], y=C.LATIN_CAP - 5))[0], v),
    }
    # ⌃ は斜めの線なので、横に切った幅を線に垂直な太さに直し、縦と横の線の間にあるかを見る。
    x0, y0, x1, y1 = bounds(f, KEY['control'])
    slope = (x1 - x0) / 2 / (y1 - y0)
    diagonal = widths_of(runs(f, KEY['control'], y=y0 + 20))[0] / (1 + slope**2) ** 0.5
    assert h - 3 <= diagonal <= v + 3, f'control の線 {diagonal:.1f}'
    # 混んだ記号は KEY_DENSE の太さ。
    got |= {
        'shift の軸': (widths_of(runs(f, KEY['shift'], y=150))[0], dv),
        'capsLock の横線': (widths_of(runs(f, KEY['capsLock'], x=C.CELL / 2))[0], dh),
        'eject の横線': (widths_of(runs(f, KEY['eject'], x=C.CELL / 2))[0], dh),
        'deleteLeft の右の辺': (widths_of(runs(f, KEY['deleteLeft'], y=mid - 180))[-1], dv),
        'deleteRight の左の辺': (widths_of(runs(f, KEY['deleteRight'], y=mid - 180))[0], dv),
        'escape の輪の右': (widths_of(runs(f, KEY['escape'], y=C.LATIN_CAP * K.ESC_RING / 2))[-1], dv),
        'escape の輪の下': (widths_of(runs(f, KEY['escape'], x=C.CELL / 2))[0], dh),
    }
    wrong = {k: (round(a, 1), b) for k, (a, b) in got.items() if abs(a - b) > 2}
    assert not wrong, wrong


@pytest.mark.parametrize(('variant', 'weight'), CASES, ids=IDS)
def test_command_loops_stay_open(variant, weight):
    # 4つの輪とまん中の四角が、どれも開いている。輪のまん中を横にも縦にも切ると、線が4本とすきまが3つ。
    f = font(variant, weight)
    assert f['glyf'][f.getBestCmap()[KEY['command']]].numberOfContours == 6
    dv, dh = C.KEY_DENSE[weight.css]
    loops_y = [sum(s) / 2 for s in pairwise_gaps(runs(f, KEY['command'], x=C.KEY_DENSE_BEARING + dv + 20))]
    loops_x = [sum(s) / 2 for s in pairwise_gaps(runs(f, KEY['command'], y=loops_y[0]))]
    for i in (0, -1):
        across, down = runs(f, KEY['command'], y=loops_y[i]), runs(f, KEY['command'], x=loops_x[i])
        for spans, stroke, gap in ((across, dv, 40), (down, dh, 90)):
            assert len(spans) == 4
            assert all(abs(w - stroke) <= 2 for w in widths_of(spans)), widths_of(spans)
            assert all(b - a >= gap for a, b in pairwise_gaps(spans)), spans


def pairwise_gaps(spans):
    """墨の区間のあいだのすきま。"""
    return [(a[1], b[0]) for a, b in pairwise(spans)]


SANS_CASES = list(C.WEIGHTS.values())
SANS_IDS = [f'{C.SANS.id}-{w.css}' for w in SANS_CASES]


@pytest.mark.parametrize('weight', SANS_CASES, ids=SANS_IDS)
def test_sans_line_box(weight):
    # 行の箱は 1.5em のまま、中央をベースラインの 0.38em 上（Lievre Term と同じ）に。
    f = font(C.SANS, weight)
    assert (f['hhea'].ascent, f['hhea'].descent, f['hhea'].lineGap) == (C.SANS_ASCENT, C.SANS_DESCENT, 0)
    os2 = f['OS/2']
    assert (os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap) == (C.SANS_ASCENT, C.SANS_DESCENT, 0)
    assert os2.fsSelection & (1 << 7), 'USE_TYPO_METRICS'
    assert C.SANS_ASCENT - C.SANS_DESCENT == 1500
    assert (C.SANS_ASCENT + C.SANS_DESCENT) / 2 == C.CELL_CENTER


@pytest.mark.parametrize('weight', SANS_CASES, ids=SANS_IDS)
def test_sans_keeps_plex_sans_jp(weight):
    # 字形・送り幅・OpenType の機能は Plex Sans JP のまま（カーニングなどを失わない）。
    f = font(C.SANS, weight)
    assert {'GSUB', 'GPOS', 'BASE'} <= set(f.keys())
    assert len(f.getBestCmap()) > 15000
    assert advance(f, ord('あ')) == C.UPM
    _, y0, _, y1 = bounds(f, ord('H'))
    assert (y0, y1) == (0, C.LATIN_CAP)  # Lievre Term の英大文字と同じ高さ


@pytest.mark.parametrize('weight', SANS_CASES, ids=SANS_IDS)
def test_sans_names_avoid_reserved_font_names(weight):
    f = font(C.SANS, weight)
    # 書体名（ID 1・3・4・6・16・17）に予約された名前を使わない。版の説明（ID 5）の出どころの表示はよい。
    for record in f['name'].names:
        if record.nameID in (1, 3, 4, 6, 16, 17):
            assert 'Plex' not in record.toUnicode(), record.toUnicode()
    assert f['name'].getDebugName(16) == C.SANS.family
    assert f['name'].getDebugName(17) == weight.style


# chws。lievre の GPUI 版の kinsoku::trim_pairs と同じ組を、書体の halt の値で詰める。
PUNCT = sans.OPENING + sans.CLOSING + sans.COMMAS
SOURCES = Path(os.environ['LIEVRE_TERM_SOURCES']) if os.environ.get('LIEVRE_TERM_SOURCES') else None


def trim_pairs(text: str) -> set[int]:
    # kinsoku::trim_pairs を写したもの（字の位置で返す）。
    out = set()
    for i, (a, b) in enumerate(pairwise(text)):
        if a not in PUNCT or b not in PUNCT:
            continue
        if a in sans.CLOSING or a in sans.COMMAS:
            out.add(i)
        elif b in sans.OPENING:
            out.add(i + 1)
    return out


@cache
def hb_font(path: Path):
    return hb.Font(hb.Face(path.read_bytes()))


def shape(path: Path, text: str, features: dict[str, bool] | None = None) -> list[tuple[int, int, int]]:
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hb_font(path), buf, features or {})
    return [(i.codepoint, p.x_offset, p.x_advance) for i, p in zip(buf.glyph_infos, buf.glyph_positions)]


# 約物の2つと3つの並びをすべて。前後に字を置いたものも。
CHWS_TEXTS = [a + b for a in PUNCT for b in PUNCT]
CHWS_TEXTS += [a + b + c for a in PUNCT for b in PUNCT for c in PUNCT]
CHWS_TEXTS += ['「かっこ」、読点。', '（「引用」）と『本』。', '言った。」「次', '【注】〔一〕、〈二〉。']


@pytest.mark.parametrize('weight', SANS_CASES, ids=SANS_IDS)
def test_sans_has_chws(weight):
    f = font(C.SANS, weight)
    gpos = f['GPOS'].table
    tags = [r.FeatureTag for r in gpos.FeatureList.FeatureRecord]
    assert tags == sorted(tags)
    for script in gpos.ScriptList.ScriptRecord:
        langs = [script.Script.DefaultLangSys, *(r.LangSys for r in script.Script.LangSysRecord)]
        for ls in filter(None, langs):
            assert 'chws' in {tags[i] for i in ls.FeatureIndex}, script.ScriptTag


@pytest.mark.parametrize('weight', SANS_CASES, ids=SANS_IDS)
def test_sans_chws_is_trim_pairs_with_halt(weight):
    # chws で詰めた字の位置が、trim_pairs の組を書体の halt の値で詰めたものと同じ。
    f = font(C.SANS, weight)
    path = ttf_path(C.SANS, weight)
    cmap, halt = f.getBestCmap(), sans.halt_values(f)
    order = f.getGlyphOrder()
    assert {c for c in PUNCT if cmap[ord(c)] not in halt} == set('〘〙〖〗．')  # Plex Sans JP に halt の無いもの
    trimmed = 0
    for text in CHWS_TEXTS:
        plain = shape(path, text)
        assert len(plain) == len(text)
        pairs, want = trim_pairs(text), []
        for i, (gid, x, adv) in enumerate(plain):
            v = halt.get(order[gid]) if i in pairs else None
            if v is not None:
                trimmed += 1
                x, adv = x + getattr(v, 'XPlacement', 0), adv + getattr(v, 'XAdvance', 0)
            want.append((gid, x, adv))
        assert shape(path, text, {'chws': True}) == want, text
    assert trimmed > 1000


@pytest.mark.parametrize('weight', SANS_CASES, ids=SANS_IDS)
def test_sans_halt_is_half(weight):
    # 詰めるのは全角の約物の半分（開き括弧は左、閉じ括弧・読点は右を詰める）。
    f = font(C.SANS, weight)
    cmap, halt = f.getBestCmap(), sans.halt_values(f)
    for c in PUNCT:
        v = halt.get(cmap[ord(c)])
        if v is None:
            continue
        assert getattr(v, 'XAdvance', 0) == -C.UPM // 2, c
        assert getattr(v, 'XPlacement', 0) == (-C.UPM // 2 if c in sans.OPENING else 0), c


@pytest.mark.skipif(SOURCES is None, reason='LIEVRE_TERM_SOURCES がない（nix flake check で確かめる）')
@pytest.mark.parametrize('weight', SANS_CASES, ids=SANS_IDS)
def test_sans_changes_only_chws(weight):
    # 字形・送り幅・GSUB・もとの GPOS の lookup と機能は Plex Sans JP のまま。足すのは chws の機能と lookup だけ。
    f = font(C.SANS, weight)
    path, src_path = ttf_path(C.SANS, weight), SOURCES / f'jp/IBMPlexSansJP-{weight.jp}.ttf'
    src = TTFont(src_path)
    assert f.getGlyphOrder() == src.getGlyphOrder()
    assert f['hmtx'].metrics == src['hmtx'].metrics
    assert f.getBestCmap() == src.getBestCmap()
    for tag in ('glyf', 'GSUB', 'BASE', 'vmtx'):
        assert f.getTableData(tag) == src.getTableData(tag), tag
    new, old = f['GPOS'].table, src['GPOS'].table
    new.ensureDecompiled(recurse=True)
    old.ensureDecompiled(recurse=True)
    n = len(old.LookupList.Lookup)
    assert new.LookupList.Lookup[:n] == old.LookupList.Lookup
    assert len(new.LookupList.Lookup) == n + 2

    def features(g):
        return sorted((r.FeatureTag, tuple(r.Feature.LookupListIndex)) for r in g.FeatureList.FeatureRecord)

    assert features(new) == sorted([*features(old), ('chws', (n + 1,))])
    # chws を付けない組（Web の既定など）は、Plex Sans JP と同じ。
    for text in [*CHWS_TEXTS[:200], 'Lievre Sans の本文、「かっこ」と（括弧）。AVAWAY To 1,234.']:
        for feats in (None, {'halt': True}, {'palt': True}, {'kern': False}):
            assert shape(path, text, feats) == shape(src_path, text, feats), (text, feats)


def test_sans_web_drops_chws():
    # Web 用の woff2 には chws を入れない（Chrome が text-spacing-trim で使い、Web の組が変わるため）。ほかの機能は残す。
    path = OUT / 'web' / f'{C.SANS.id}.css'
    if not path.exists():
        pytest.skip(f'{path.name} を組んでいない')
    seen = set()
    for face in font_faces(path.read_text()):
        part = TTFont(OUT / 'web' / re.fullmatch(r"url\('(.+)'\) format\('woff2'\)", face['src'])[1])
        if 'GPOS' in part:
            seen |= {r.FeatureTag for r in part['GPOS'].table.FeatureList.FeatureRecord}
    assert 'chws' not in seen
    assert {'halt', 'palt', 'kern'} <= seen
