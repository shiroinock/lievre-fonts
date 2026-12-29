"""キーの記号（⌘ ⇧ ⌥ など）。半角のセル専用に描き起こしたもの。

どれも送り幅 CELL の中に収まり、左右に KEY_BEARING（⌘ は KEY_DENSE_BEARING）以上の余白を残すので、⌘⇧P のように続けても付かない。
上下は英大文字と同じ（0〜LATIN_CAP）か、その中央にそろえる。線の太さは英数字の 'H' と同じにする。
縦の線がいくつも並ぶ ⌘ などは、Plex Mono の M や # と同じように、そのままでは字の中の空きがなくなる
ので、config.KEY_DENSE の太さまで細くする。

輪郭はどれもここの式で描いていて、ほかの書体から写したものはない。
"""

import math
from dataclasses import dataclass

from fontTools.pens.ttGlyphPen import TTGlyphPen

from . import config as C
from .glyphs import draw, reverse

CODEPOINTS = {
    0x2318: 'command',  # ⌘
    0x21E7: 'shift',  # ⇧
    0x2325: 'option',  # ⌥
    0x2303: 'control',  # ⌃
    0x238B: 'escape',  # ⎋
    0x232B: 'deleteLeft',  # ⌫
    0x2326: 'deleteRight',  # ⌦
    0x21E5: 'tab',  # ⇥
    0x21EA: 'capsLock',  # ⇪
    0x21B5: 'return',  # ↵
    0x23CF: 'eject',  # ⏏
}


@dataclass(frozen=True)
class Style:
    """形の案。height は ⌘ などの高さ、corner は輪の角の丸み（1 で楕円、小さいほど角ばる）。"""

    height: float = C.LATIN_CAP
    corner: float = 0.85


# 見本（docs/images/key-symbols.png）で比べた案。フォントに入れるのは config.KEY_STYLE の1つ。
# A は英大文字と同じ高さ、B は高さをおさえて輪を正円に近く、C は A の輪を角ばらせたもの。
STYLES = {
    'A': Style(),
    'B': Style(height=540, corner=1.0),
    'C': Style(corner=0.5),
}

# 形の寸法（どの太さでも同じ）。
GAP = 52  # 離して置く線どうしのすきま
# ⌘ の線のほかの空きのうち、輪の中1つに配る割合（残りがまん中）。横は、14px と 16px の等倍で
# 輪の中と両どなりの線の濃さの差がいちばん大きくなるあたり。まん中を広く取るほうが輪が分かれて見える。
LOOP_X, LOOP_Y = 0.28, 0.37
ARROW_HEAD = 0.53  # ⇧ の三角の部分の割合
STEM_IN = 84  # ⇧ の軸の中の空き
CONTROL_HEIGHT = 330  # ⌃ の高さ
WIDE_HEIGHT = 560  # 横向きの記号（⌫ ⌦ ⇥ ⏏）の高さ
HEAD_BACK, HEAD_HALF = 185, 222  # ⇥・↵ の矢じりの奥行きと、高さの半分
ESC_HEAD_X, ESC_HEAD_Y = 200, 230  # ⎋ の矢じりの2本の長さ
ESC_RING = 0.84  # ⎋ の輪の高さの割合。矢じりはその上へ出る
TAG_POINT = 120  # ⌫ のとがった部分の奥行き
CROSS_X, CROSS_Y = 118, 190  # ⌫ の × の大きさ（線の中心どうし）

X0, X1 = C.KEY_BEARING, C.CELL - C.KEY_BEARING
MX, MY = C.CELL / 2, C.LATIN_CAP / 2


@dataclass(frozen=True)
class Pen:
    """線の太さ。v は縦の線、h は横の線。斜めの線は、向きに応じてその間の太さになる。"""

    v: float
    h: float

    def across(self, dx, dy):
        """(dx, dy) の向きに引いた線の太さ。"""
        n = math.hypot(dx, dy)
        return math.hypot(dy / n * self.v, dx / n * self.h)


def _offset(a, b, d):
    """a から b へ進む直線を、進む向きの右へ d だけずらす。"""
    n = math.hypot(b[0] - a[0], b[1] - a[1])
    ox, oy = (b[1] - a[1]) / n * d, -(b[0] - a[0]) / n * d
    return (a[0] + ox, a[1] + oy), (b[0] + ox, b[1] + oy)


def _cross(l1, l2):
    """2本の直線の交点。"""
    (x1, y1), (x2, y2) = l1
    (x3, y3), (x4, y4) = l2
    d = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    p, q = x1 * y2 - y1 * x2, x3 * y4 - y3 * x4
    return (p * (x3 - x4) - (x1 - x2) * q) / d, (p * (y3 - y4) - (y1 - y2) * q) / d


def _lines(points):
    return [('line', p) for p in points]


def _inset(points, pen):
    """時計回りの多角形を、線の太さだけ内へ縮めた多角形（白抜きの内側）。"""
    n = len(points)
    edges = []
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        edges.append(_offset(a, b, pen.across(b[0] - a[0], b[1] - a[1])))
    return [_cross(edges[i - 1], edges[i]) for i in range(n)]


def _hollow(points, pen):
    """時計回りの多角形の、内側に線を引いた白抜き。"""
    return [_lines(points)], [_lines(_inset(points, pen))]


def _rect(x0, y0, x1, y1):
    return _lines([(x0, y0), (x0, y1), (x1, y1), (x1, y0)])


def _arc(cx, cy, rx, ry, start, end):
    """楕円の弧を、45 度以下の2次曲線に分けて。始点は含まない。"""
    n = math.ceil(abs(end - start) / 45)
    step = math.radians(end - start) / n
    k = 1 / math.cos(step / 2)
    out = []
    for i in range(n):
        a = math.radians(start) + step * i
        m, b = a + step / 2, a + step
        ctrl = (cx + rx * k * math.cos(m), cy + ry * k * math.sin(m))
        out.append(('q', ctrl, (cx + rx * math.cos(b), cy + ry * math.sin(b))))
    return out


def _command(pen, st):
    """⌘。四隅の輪と、まん中の四角。輪の内側の線はそのまま四角の辺になる。"""
    top, bottom = MY + st.height / 2, MY - st.height / 2
    v, h = pen.v, pen.h
    x0, x1 = C.KEY_DENSE_BEARING, C.CELL - C.KEY_DENSE_BEARING
    # 縦の線4本の残りを、輪の中2つとまん中に分ける。
    gx = (x1 - x0 - 4 * v) * LOOP_X
    gy = (top - bottom - 4 * h) * LOOP_Y
    w, t = 2 * v + gx, 2 * h + gy  # 輪の外側の大きさ
    rx, ry = w / 2 * st.corner, t / 2 * st.corner
    ix, iy = max(rx - v, gx / 2 * st.corner), max(ry - h, gy / 2 * st.corner)
    # 左上の輪の外側。左の辺の切れこみから、上の辺の切れこみまで時計回りに。
    corner = [('line', (x0 + w - v, top - t)), ('line', (x0 + rx, top - t))]
    corner += _arc(x0 + rx, top - t + ry, rx, ry, 270, 180) + [('line', (x0, top - ry))]
    corner += _arc(x0 + rx, top - ry, rx, ry, 180, 90) + [('line', (x0 + w - rx, top))]
    corner += _arc(x0 + w - rx, top - ry, rx, ry, 90, 0) + [('line', (x0 + w, top - t + h))]
    # 輪の中。まん中の四角に向いた角だけ丸めない。
    hx0, hy0, hx1, hy1 = x0 + v, top - h - gy, x0 + v + gx, top - h
    hole = [('line', (hx1, hy0)), ('line', (hx0 + ix, hy0))]
    hole += _arc(hx0 + ix, hy0 + iy, ix, iy, 270, 180) + [('line', (hx0, hy1 - iy))]
    hole += _arc(hx0 + ix, hy1 - iy, ix, iy, 180, 90) + [('line', (hx1 - ix, hy1))]
    hole += _arc(hx1 - ix, hy1 - iy, ix, iy, 90, 0)

    def mirror(path, sx, sy):
        return [(s[0], *((MX + (x - MX) * sx, MY + (y - MY) * sy) for x, y in s[1:])) for s in path]

    outer = corner + reverse(mirror(corner, -1, 1)) + mirror(corner, -1, -1) + reverse(mirror(corner, 1, -1))
    center = _rect(x0 + w, bottom + t, x1 - w, top - t)
    return [outer], [center, *(mirror(hole, sx, sy) for sx in (1, -1) for sy in (1, -1))]


def _up_arrow(top, bottom, stem):
    """上向きの白抜き矢印の外側（時計回り）。stem は軸の外側の幅。"""
    s, shoulder = stem / 2, top - (top - bottom) * ARROW_HEAD
    return [
        (MX, top), (X1, shoulder), (MX + s, shoulder), (MX + s, bottom),
        (MX - s, bottom), (MX - s, shoulder), (X0, shoulder),
    ]  # fmt: skip


def _shift(pen, st):
    top, bottom = MY + st.height / 2, MY - st.height / 2
    return _hollow(_up_arrow(top, bottom, STEM_IN + 2 * pen.v), pen)


def _caps_lock(pen, st):
    """⇪。⇧ の下に横の線。"""
    top, bottom = MY + st.height / 2, MY - st.height / 2
    stem = STEM_IN + 2 * pen.v
    solid, hole = _hollow(_up_arrow(top, bottom + pen.h + GAP, stem), pen)
    return [*solid, _rect(MX - stem / 2, bottom, MX + stem / 2, bottom + pen.h)], hole


def _option(pen, st):
    """⌥。左上の横線から右下の横線へ斜めに下りる線と、右上の横線。"""
    top, bottom = MY + st.height / 2, MY - st.height / 2
    h = pen.h
    xa, xb = X0 + 0.26 * (X1 - X0), X1 - 0.32 * (X1 - X0)  # 斜めの線の中心の上と下の端
    d = pen.across(xb - xa, bottom - top + h) / 2
    a, b = (xa, top - h / 2), (xb, bottom + h / 2)
    right, left = _offset(a, b, -d), _offset(a, b, d)

    def at(line, y):
        return _cross(line, ((0, y), (1, y)))

    slash = [(X0, top - h), (X0, top), at(right, top), at(right, bottom + h)]
    slash += [(X1, bottom + h), (X1, bottom), at(left, bottom), at(left, top - h)]
    bar = max(at(right, top)[0] + GAP, X1 - 0.38 * (X1 - X0))
    return [_lines(slash), _rect(bar, top - h, X1, top)], []


def _control(pen, st):
    """⌃。上向きのくさび。英大文字の中央に置く（^ は上、∧ は下に寄る）。"""
    half, high = (X1 - X0) / 2 - 8, CONTROL_HEIGHT
    top, bottom = MY + high / 2, MY - high / 2
    a, tip = (MX - half, bottom), (MX, top)
    line = _offset(a, tip, pen.across(half, high))
    apex = _cross(line, ((MX, 0), (MX, 1)))
    foot = _cross(line, ((0, bottom), (1, bottom)))
    return [_lines([a, tip, (MX + half, bottom), (2 * MX - foot[0], bottom), apex, foot])], []


def _arrow_right(tip, back, half, tail, pen):
    """右向きの矢印の、上の腕の外側から下の腕の外側まで（先端は含まない）を反時計回りに。tail は軸の左の端。"""
    x, y = tip
    end = (x - back, y + half)
    inner = _offset(end, tip, pen.across(back, half))
    d = pen.h / 2
    joint = _cross(inner, ((0, y + d), (1, y + d)))
    upper = [end, inner[0], joint, (tail, y + d)]
    return upper + [(px, 2 * y - py) for px, py in reversed(upper)]


def _tab(pen, st):
    """⇥。右向きの矢印が縦の線に突き当たる。"""
    half = WIDE_HEIGHT / 2
    bar = X1 - pen.v
    tip = (bar + pen.v / 2, MY)
    back, arm = HEAD_BACK + pen.v / 2, HEAD_HALF
    arrow = _arrow_right(tip, back, arm, X0, pen)
    # 矢印の外側の線が縦の線の左の端に届く高さ。
    hit = MY + arm * (tip[0] - bar) / back
    points = [(bar, hit), *arrow, (bar, 2 * MY - hit), (bar, MY - half), (X1, MY - half), (X1, MY + half)]
    return [_lines([*points, (bar, MY + half)])], []


def _return(pen, st):
    """↵。右上から下り、左へ折れる矢印。"""
    arm = HEAD_HALF
    top, bottom = MY + st.height / 2, MY - st.height / 2
    y, d = bottom + arm, pen.h / 2
    arrow = [(C.CELL - px, py) for px, py in _arrow_right((X1, y), HEAD_BACK, arm, X0 + pen.v, pen)]
    upper, lower = arrow[:3], arrow[5:]
    return [_lines([(X0, y), *upper, (X1 - pen.v, y + d), (X1 - pen.v, top), (X1, top), (X1, y - d), *lower])], []


def _escape(pen, st):
    """⎋。左上が開いた輪と、中から左上へ出る矢印。"""
    top, bottom = MY + st.height / 2, MY - st.height / 2
    v, h = pen.v, pen.h
    # 輪。上はまん中で、左は矢じりから GAP だけ下で、まっすぐ切る。
    rim = bottom + (top - bottom) * ESC_RING
    rx, ry = (X1 - X0) / 2 * st.corner, (rim - bottom) / 2 * st.corner
    ix, iy = rx - v, ry - h
    right, high, low, left = X1 - rx, rim - ry, bottom + ry, X0 + rx
    cut_x, cut_y = min(X0 + ESC_HEAD_X + GAP, right), max(top - ESC_HEAD_Y - GAP, low)
    ring = [('line', (cut_x, rim)), ('line', (right, rim)), *_arc(right, high, rx, ry, 90, 0)]
    ring += [('line', (X1, low)), *_arc(right, low, rx, ry, 0, -90)]
    ring += [('line', (left, bottom)), *_arc(left, low, rx, ry, 270, 180), ('line', (X0, cut_y))]
    ring += [('line', (X0 + v, cut_y)), ('line', (X0 + v, low)), *_arc(left, low, ix, iy, 180, 270)]
    ring += [('line', (right, bottom + h)), *_arc(right, low, ix, iy, 270, 360)]
    ring += [('line', (X1 - v, high)), *_arc(right, high, ix, iy, 0, 90), ('line', (cut_x, rim - h))]
    # 矢印。矢じりは左上の角で直角に折れる2本の線、軸はその角から輪の中央へ斜めに下りる。
    corner, end = (X0, top), (MX + 20, (rim + bottom) / 2 - 20)
    d = pen.across(end[0] - corner[0], end[1] - corner[1]) / 2
    a, b = _offset(corner, end, -d), _offset(corner, end, d)
    x_in, y_in = X0 + v, top - h
    arrow = [
        (X0, top - ESC_HEAD_Y), corner, (X0 + ESC_HEAD_X, top), (X0 + ESC_HEAD_X, y_in),
        _cross(a, ((0, y_in), (1, y_in))), a[1], b[1], _cross(b, ((x_in, 0), (x_in, 1))),
        (x_in, top - ESC_HEAD_Y),
    ]  # fmt: skip
    return [ring, _lines(arrow)], []


def _delete_left(pen, st):
    """⌫。左がとがった白抜きの札と、中の ×。"""
    half = WIDE_HEIGHT / 2
    point = X0 + TAG_POINT
    tag = [(X0, MY), (point, MY + half), (X1, MY + half), (X1, MY - half), (point, MY - half)]
    inner = _inset(tag, pen)
    # × は中の空きの中央に。
    cx = (inner[1][0] + inner[2][0]) / 2 - TAG_POINT / 10
    w, t = CROSS_X / 2, CROSS_Y / 2
    n, d = math.hypot(w, t), pen.across(w, t) / 2
    ex, ey = d * t / n, d * w / n  # 線の端の角
    kx, ky = d * n / t, d * n / w  # 線が交わる所の角
    cross = [
        (0, ky), (w - ex, t + ey), (w + ex, t - ey), (kx, 0), (w + ex, ey - t), (w - ex, -t - ey),
        (0, -ky), (ex - w, -t - ey), (-w - ex, ey - t), (-kx, 0), (-w - ex, t - ey), (ex - w, t + ey),
    ]  # fmt: skip
    return [_lines(tag), _lines([(cx + x, MY + y) for x, y in cross])], [_lines(inner)]


def _delete_right(pen, st):
    """⌦。⌫ を左右に返したもの。"""
    return tuple(
        [[(s[0], *((C.CELL - x, y) for x, y in s[1:])) for s in path] for path in paths]
        for paths in _delete_left(pen, st)
    )


def _eject(pen, st):
    """⏏。白抜きの三角と、その下の横線。"""
    half = WIDE_HEIGHT / 2
    top, bottom = MY + half, MY - half
    base = bottom + pen.h + GAP
    solid, hole = _hollow([(MX, top), (X1, base), (X0, base)], pen)
    return [*solid, _rect(X0, bottom, X1, bottom + pen.h)], hole


DRAW = {
    'command': _command,
    'shift': _shift,
    'option': _option,
    'control': _control,
    'escape': _escape,
    'deleteLeft': _delete_left,
    'deleteRight': _delete_right,
    'tab': _tab,
    'capsLock': _caps_lock,
    'return': _return,
    'eject': _eject,
}


# 縦の線がいくつも並んで混むもの。KEY_DENSE の太さまで細くする。
DENSE = {'command', 'shift', 'capsLock', 'eject', 'escape', 'deleteLeft', 'deleteRight'}


def pen_for(name, weight):
    v, h = (stem * C.STROKE_RATIO for stem in C.SANS_STEMS[weight])
    if name in DENSE:
        v, h = min(v, C.KEY_DENSE[weight][0]), min(h, C.KEY_DENSE[weight][1])
    return Pen(v, h)


def _clockwise(path):
    pts = [s[-1] for s in path]
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1])) < 0


def glyph(name, weight, style=None):
    """名前の字形を、太さ weight（400・500・600）で、TrueType の字形として返す。"""
    solids, holes = DRAW[name](pen_for(name, weight), STYLES[style or C.KEY_STYLE])
    pen = TTGlyphPen(None)
    for paths, clockwise in ((solids, True), (holes, False)):
        for path in paths:
            draw(pen, path if _clockwise(path) == clockwise else reverse(path))
    return pen.glyph()
