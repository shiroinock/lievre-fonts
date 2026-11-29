"""Lievre Sans：本文の書体。IBM Plex Sans JP の行の箱を変え、chws を足したもの。

字形・送り幅・カーニング・もとからある OpenType の機能（GSUB・GPOS・BASE・縦組みの寸法）は変えない。変えるのは次だけ。

  行の箱  ascent 1130・descent 370・line gap 0（hhea と OS/2 の typo）。高さ 1.5em は Plex Sans JP と同じで、
          中心はベースラインの 0.38em 上（表意文字の字面の枠の中央）。Lievre Term と同じ行の中央になる
  chws    約物が続くところで片方を半分に詰める機能（contextual half-width spacing）を足す。Plex Sans JP には
          halt（約物をいつも半分にする）はあるが chws が無い。値は書体自身の halt から取り、組は lievre の
          GPUI 版の kinsoku::trim_pairs と同じにする（add_chws）。横組みだけで、縦組みの vchw は足さない。
          Web 用に分けた woff2 には入れない（WEB_DROP_FEATURES）
  名前    Lievre Sans。Plex は OFL の予約された名前なので使わない
"""

import copy
from pathlib import Path

from fontTools.otlLib import builder as otl
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables as ot

from . import config as C

# chws で詰める約物。lievre の GPUI 版の kinsoku.rs（OPENING・CLOSING・COMMAS）と同じ。
OPENING = '「『（【〔〈《［｛〘〖'
CLOSING = '」』）】〕〉》］｝〙〗'
COMMAS = '、。，．'

# Web 用に分けた woff2 には入れない機能。Chrome は text-spacing-trim（既定は normal）で、書体に chws があれば
# halt で詰める代わりにそれを使う。chws は lievre の GPUI 版のためのもので、Web の組は Plex Sans JP と同じに保つ。
WEB_DROP_FEATURES = frozenset({'chws'})


def set_names(font: TTFont, family: str, style: str, copyright_: str):
    ps = f'{family.replace(" ", "")}-{style}'
    legacy_family = family if style == 'Regular' else f'{family} {style}'
    names = {
        0: copyright_,
        1: legacy_family,
        2: 'Regular',
        3: f'{C.VERSION};LVRE;{ps}',
        4: f'{family} {style}',
        5: f'Version {C.VERSION}; from IBM Plex Sans JP 3.0.0',
        6: ps,
        13: 'This Font Software is licensed under the SIL Open Font License, Version 1.1.',
        14: 'https://openfontlicense.org',
        16: family,
        17: style,
    }
    table = font['name']
    table.names = []
    for nid, value in names.items():
        table.setName(value, nid, 3, 1, 0x409)


def halt_values(font: TTFont) -> dict[str, ot.ValueRecord]:
    """書体の halt の値（字の名前から、半分に詰める ValueRecord へ）。"""
    gpos = font['GPOS'].table
    out = {}
    for record in gpos.FeatureList.FeatureRecord:
        if record.FeatureTag != 'halt':
            continue
        for index in record.Feature.LookupListIndex:
            lookup = gpos.LookupList.Lookup[index]
            for st in lookup.SubTable:
                if lookup.LookupType == 9:
                    st = st.ExtSubTable
                if not isinstance(st, ot.SinglePos):
                    raise TypeError(f'halt の lookup {index} が SinglePos でない')
                for i, glyph in enumerate(st.Coverage.glyphs):
                    value = st.Value if st.Format == 1 else st.Value[i]
                    # 用字や言語で値の違う halt は、どれを chws に使うか決まらないので組まない。
                    if out.setdefault(glyph, value) != value:
                        raise ValueError(f'halt の値が lookup ごとに違う: {glyph}')
    return out


def add_chws(font: TTFont):
    """halt の値で chws を足す。組は kinsoku::trim_pairs と同じ。

    - 閉じ括弧・読点の後ろに約物が続けば、前（閉じ括弧・読点）を半分に（」、 」「 。」）
    - 開き括弧の後ろに開き括弧が続けば、後ろを半分に（（「）
    """
    cmap = font.getBestCmap()
    halt = halt_values(font)

    def glyphs(chars: str) -> list[str]:
        return [cmap[ord(c)] for c in chars if ord(c) in cmap]

    # 前後に見るのはすべての約物。詰めるのは halt の値のあるものだけ（Plex Sans JP では 〘〙〖〗． に無い）。
    # halt の値の無い約物は halt でも詰まらないので、trim_pairs の組と halt で詰めたときと字の位置は同じになる。
    punct = glyphs(OPENING + CLOSING + COMMAS)
    opening = glyphs(OPENING)
    trim_opening = [g for g in opening if g in halt]
    trim_closing = [g for g in glyphs(CLOSING + COMMAS) if g in halt]

    gpos = font['GPOS'].table
    lookups = gpos.LookupList.Lookup
    glyph_map = font.getReverseGlyphMap()

    half = otl.buildLookup(
        [otl.buildSinglePosSubtable({g: copy.deepcopy(halt[g]) for g in trim_opening + trim_closing}, glyph_map)]
    )
    half_index = len(lookups)
    lookups.append(half)

    def chain(back: list[list[str]], inp: list[list[str]], ahead: list[list[str]]) -> ot.ChainContextPos:
        st = ot.ChainContextPos()
        st.Format = 3
        st.BacktrackGlyphCount, st.InputGlyphCount, st.LookAheadGlyphCount = len(back), len(inp), len(ahead)
        st.BacktrackCoverage = [otl.buildCoverage(c, glyph_map) for c in back]
        st.InputCoverage = [otl.buildCoverage(c, glyph_map) for c in inp]
        st.LookAheadCoverage = [otl.buildCoverage(c, glyph_map) for c in ahead]
        record = ot.PosLookupRecord()
        record.SequenceIndex, record.LookupListIndex = 0, half_index
        st.PosCount, st.PosLookupRecord = 1, [record]
        return st

    context = otl.buildLookup([chain([], [trim_closing], [punct]), chain([opening], [trim_opening], [])])
    context_index = len(lookups)
    lookups.append(context)
    gpos.LookupList.LookupCount = len(lookups)

    # feaLib は GPOS を組み直してもとの lookup を失うので、機能は手で足す。機能の一覧は名前の順に保ち、どの言語の系からも chws を引けるようにする。
    feature = ot.Feature()
    feature.FeatureParams = None
    feature.LookupListIndex, feature.LookupCount = [context_index], 1
    chws = ot.FeatureRecord()
    chws.FeatureTag, chws.Feature = 'chws', feature
    records = [*gpos.FeatureList.FeatureRecord, chws]
    order = sorted(range(len(records)), key=lambda i: (records[i].FeatureTag, i))
    remap = {old: new for new, old in enumerate(order)}
    gpos.FeatureList.FeatureRecord = [records[i] for i in order]
    gpos.FeatureList.FeatureCount = len(records)
    for script in gpos.ScriptList.ScriptRecord:
        for langsys in [script.Script.DefaultLangSys, *(r.LangSys for r in script.Script.LangSysRecord)]:
            if langsys is None:
                continue
            langsys.FeatureIndex = sorted([remap[i] for i in langsys.FeatureIndex] + [remap[len(records) - 1]])
            langsys.FeatureCount = len(langsys.FeatureIndex)
            if langsys.ReqFeatureIndex != 0xFFFF:
                langsys.ReqFeatureIndex = remap[langsys.ReqFeatureIndex]


def build_sans(sources: Path, weight: C.Weight, epoch: int) -> TTFont:
    font = TTFont(sources / f'jp/IBMPlexSansJP-{weight.jp}.ttf')
    for tag in ('DSIG',):  # 書き換えると署名は無効になる
        if tag in font:
            del font[tag]
    hhea = font['hhea']
    hhea.ascent, hhea.descent, hhea.lineGap = C.SANS_ASCENT, C.SANS_DESCENT, 0
    os2 = font['OS/2']
    os2.version = max(os2.version, 4)
    os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap = C.SANS_ASCENT, C.SANS_DESCENT, 0
    os2.usWinAscent = max(os2.usWinAscent, C.SANS_ASCENT)
    os2.usWinDescent = max(os2.usWinDescent, -C.SANS_DESCENT)
    os2.fsSelection |= 1 << 7  # USE_TYPO_METRICS
    os2.achVendID = 'LVRE'
    add_chws(font)
    set_names(
        font,
        C.SANS.family,
        weight.style,
        'Copyright 2017 IBM Corp. Lievre Sans: line metrics changed and chws added 2026 by shiroinock.',
    )
    head = font['head']
    head.fontRevision = float(C.VERSION.rsplit('.', 1)[0])
    head.created = head.modified = epoch + 2082844800
    font.recalcTimestamp = False
    return font
