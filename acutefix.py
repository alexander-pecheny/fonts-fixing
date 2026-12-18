"""Add missing combining-acute (U+0301) anchors for Cyrillic vowels.

Fonts routinely anchor only Latin bases in their GPOS mark-to-base lookup, so a
Russian stress mark lands after the letter instead of over it. This adds the
missing anchors, reusing the font's own Latin anchor heights so the result
matches its precomposed Á/á exactly.
"""

import unicodedata

from fontTools.otlLib import builder as ob
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib.tables import otTables as ot

ACUTE = 0x0301
UPPER = [0x0410, 0x0415, 0x0401, 0x0418, 0x041E, 0x0423, 0x042B, 0x042D, 0x042E, 0x042F]
LOWER = [c + (0x50 if c == 0x0401 else 0x20) for c in UPPER]
BOWL = {0x042E, 0x044E}  # Ю ю: over the round bowl on the right, not the whole bbox
DOTS = {0x0401: 0x0415, 0x0451: 0x0435}  # Ё ё and the plain letter under their diaeresis
CASE = dict(zip(UPPER, LOWER)) | dict(zip(LOWER, UPPER))
REF_UPPER = (0x041E, 0x004F)  # О, O — anchor height donors for uppercase
REF_LOWER = (0x043E, 0x006F)  # о, o


def contours(glyphset, name):
    pen = DecomposingRecordingPen(glyphset)
    glyphset[name].draw(pen)
    out, cur = [], None
    for op, args in pen.value:
        pts = [a for a in args if isinstance(a, tuple) and len(a) == 2]
        if op == "moveTo":
            if cur:
                out.append(cur)
            cur = list(pts)
        elif cur is not None:
            cur.extend(pts)
    if cur:
        out.append(cur)
    return out


def bbox(glyphset, name):
    pen = BoundsPen(glyphset)
    glyphset[name].draw(pen)
    return pen.bounds


def bbox_center(glyphset, name):
    b = bbox(glyphset, name)
    return None if not b else round((b[0] + b[2]) / 2)


def mirrored_x(glyphset, donor, target, x):
    """Where x sits in donor, proportionally, inside target.

    Cyrillic vowels keep their shape across cases, so a font that anchors only
    one of the pair still says where it wants the mark on the other.
    """
    d, t = bbox(glyphset, donor), bbox(glyphset, target)
    if not d or not t or d[2] == d[0]:
        return None
    return round(t[0] + (x - d[0]) / (d[2] - d[0]) * (t[2] - t[0]))


def bowl_center(glyphset, name):
    """Center of the rightmost counter — Ю's bowl rather than its whole width.

    The crossbar usually joins Ю's stem and bowl into one contour, so the bowl
    is only findable as the hole inside it. Where a font does anchor ю itself,
    this reproduces its anchor to within a unit.
    """
    boxes = [
        (min(x for x, _ in c), min(y for _, y in c), max(x for x, _ in c), max(y for _, y in c))
        for c in contours(glyphset, name)
    ]
    holes = [
        b
        for b in boxes
        if any(o[0] < b[0] and o[1] < b[1] and o[2] > b[2] and o[3] > b[3] for o in boxes)
    ]
    if not holes:
        return bbox_center(glyphset, name)
    b = max(holes, key=lambda b: b[2])
    return round((b[0] + b[2]) / 2)


def diaeresis_height(glyphset, cmap, cp):
    """How far Ё's dots reach above plain Е — the acute has to clear them."""
    dotted, plain = bbox(glyphset, cmap[cp]), bbox(glyphset, cmap[DOTS[cp]])
    return round(max(0, dotted[3] - plain[3]))


def pointing_tip(glyphset, name):
    """X of the acute's lower edge — the end it visually points with.

    A steeply slanted acute centered by its bounding box reads as pointing at
    the left half of the letter; centering this instead fixes that.
    """
    pts = [p for c in contours(glyphset, name) for p in c]
    low = sorted(pts, key=lambda p: p[1])[:2]
    return round(sum(x for x, _ in low) / 2)


def langsyses(script_record):
    for ls in [script_record.Script.DefaultLangSys] + [
        r.LangSys for r in script_record.Script.LangSysRecord
    ]:
        if ls is not None:
            yield ls


def enable_features(font, script, tags=("mark", "mkmk"), table="GPOS"):
    """Register `tags` under `script`, copying the feature indices from DFLT.

    A shaper that finds the script tag stops looking, so a script listed with an
    incomplete feature set gets no DFLT fallback: the lookups are in the font but
    never run. Returns the tags added.
    """
    t = font[table].table
    feats = t.FeatureList.FeatureRecord
    scripts = {r.ScriptTag: r for r in t.ScriptList.ScriptRecord}
    target = scripts.get(script)
    if target is None:
        return []  # a missing script falls back to DFLT, which already has them
    donor = scripts.get("DFLT") or scripts["latn"]
    wanted = [i for i in donor.Script.DefaultLangSys.FeatureIndex if feats[i].FeatureTag in tags]
    added = set()
    for ls in langsyses(target):
        for i in wanted:
            if i not in ls.FeatureIndex:
                ls.FeatureIndex.append(i)
                ls.FeatureIndex.sort()
                ls.FeatureCount = len(ls.FeatureIndex)
                added.add(feats[i].FeatureTag)
    return sorted(added)


def find_mark_bases(font, mark_glyph):
    """Every mark-to-base subtable that positions mark_glyph, in feature order."""
    gpos = font["GPOS"].table
    found = []
    for fr in gpos.FeatureList.FeatureRecord:
        if fr.FeatureTag != "mark":
            continue
        for i in fr.Feature.LookupListIndex:
            lk = gpos.LookupList.Lookup[i]
            st = lk.SubTable[0].ExtSubTable if lk.LookupType == 9 else lk.SubTable[0]
            if st.__class__.__name__ != "MarkBasePos":
                continue  # the mark feature also carries mark-to-ligature subtables
            if mark_glyph in st.MarkCoverage.glyphs:
                found.append(st)
    return found


def case_acute_after_capitals(font, case_mark):
    """Swap the combining acute for the font's case-height one after a capital.

    A font that draws a flatter acute for capitals often uses it only inside its
    precomposed Á, leaving a typed U+0301 to sit as far above a capital as it
    would above a lowercase letter. This adds the missing rule to `ccmp`, which
    every shaper runs. Returns the capitals it fires after.
    """
    cmap = font.getBestCmap()
    mark = cmap[ACUTE]
    anchored = {g for sub in find_mark_bases(font, mark) for g in sub.BaseCoverage.glyphs}
    capitals = sorted(
        anchored & {g for cp, g in cmap.items() if unicodedata.category(chr(cp)) == "Lu"}
    )
    gmap = font.getReverseGlyphMap()
    st = ot.ChainContextSubst()
    st.Format = 3
    st.BacktrackGlyphCount, st.BacktrackCoverage = 1, [ob.buildCoverage(capitals, gmap)]
    st.InputGlyphCount, st.InputCoverage = 1, [ob.buildCoverage([mark], gmap)]
    st.LookAheadGlyphCount, st.LookAheadCoverage = 0, []
    st.SubstCount, st.SubstLookupRecord = 1, [ot.SubstLookupRecord()]
    st.SubstLookupRecord[0].SequenceIndex = 0

    lookups = font["GSUB"].table.LookupList
    st.SubstLookupRecord[0].LookupListIndex = len(lookups.Lookup)
    lookups.Lookup.append(
        ob.buildLookup([ob.buildSingleSubstSubtable({mark: case_mark})], table="GSUB")
    )
    lookups.Lookup.append(ob.buildLookup([st], table="GSUB"))
    lookups.LookupCount = len(lookups.Lookup)
    for fr in font["GSUB"].table.FeatureList.FeatureRecord:
        if fr.FeatureTag == "ccmp":
            fr.Feature.LookupListIndex.append(len(lookups.Lookup) - 1)
            fr.Feature.LookupCount = len(fr.Feature.LookupListIndex)
    return capitals


def capital_anchor_y(font):
    """The capitals' acute anchor height, read off Ó and ó.

    Nebula Sans anchors U+0301 over no capital at all, yet draws Ó with its acute
    lifted clear of the O. Both precomposed glyphs top out at their acute, so the
    difference of their tops is that lift, and ó's anchor raised by it is where
    the capitals' anchors belong.
    """
    gs, cmap = font.getGlyphSet(), font.getBestCmap()
    mark, o = cmap[ACUTE], cmap[0x006F]
    for sub in find_mark_bases(font, mark):
        if o in sub.BaseCoverage.glyphs:
            cls = sub.MarkArray.MarkRecord[sub.MarkCoverage.glyphs.index(mark)].Class
            anchor = sub.BaseArray.BaseRecord[sub.BaseCoverage.glyphs.index(o)].BaseAnchor[cls]
            return anchor.YCoordinate + bbox(gs, cmap[0x00D3])[3] - bbox(gs, cmap[0x00F3])[3]
    raise SystemExit("no anchor over o to raise")


def match_latin_twins(font, codepoints):
    """Give each glyph among `codepoints` that is drawn as a Latin letter but anchored
    apart from it that letter's acute anchor x. Returns the glyphs moved.

    Nebula Sans draws а е о у (and in its italic и) as a e o y u, yet anchors the
    acute over them a few units off in the roman and at x=-29 in the italic, which
    sets the mark over the letter before. The Latin anchor is the one the font's
    own precomposed á is built on.
    """
    cmap, gs = font.getBestCmap(), font.getGlyphSet()

    def outline(name):
        pen = DecomposingRecordingPen(gs)
        gs[name].draw(pen)
        return repr(pen.value)

    latin = {outline(cmap[cp]): cmap[cp] for cp in range(ord("a"), ord("z") + 1)}
    anchors = {}
    for sub in find_mark_bases(font, cmap[ACUTE]):
        cls = sub.MarkArray.MarkRecord[sub.MarkCoverage.glyphs.index(cmap[ACUTE])].Class
        for name, record in zip(sub.BaseCoverage.glyphs, sub.BaseArray.BaseRecord):
            if record.BaseAnchor[cls]:
                anchors.setdefault(name, record.BaseAnchor[cls].XCoordinate)
    wrong = {}
    for cp in codepoints:
        name = cmap.get(cp)
        twin = latin.get(outline(name)) if name else None
        if name in anchors and twin in anchors and anchors[name] != anchors[twin]:
            wrong[name] = anchors[twin]
    recenter_acute(font, codepoints, center=lambda glyphs, name: wrong.get(name))
    return sorted(wrong)


def recenter_acute(font, codepoints, center=bbox_center):
    """Move the font's own acute anchors onto `center` of the glyph.

    Geist hangs the mark over ы's right stroke; Russian sets it over the letter.
    """
    cmap = font.getBestCmap()
    gs = font.getGlyphSet()
    subtables = find_mark_bases(font, cmap[ACUTE])
    st = subtables[0]
    cls = st.MarkArray.MarkRecord[st.MarkCoverage.glyphs.index(cmap[ACUTE])].Class
    moved = []
    for cp in codepoints:
        g = cmap.get(cp)
        x = center(gs, g) if g else None
        for sub in subtables if x is not None else []:
            if g not in sub.BaseCoverage.glyphs:
                continue
            rec = sub.BaseArray.BaseRecord[sub.BaseCoverage.glyphs.index(g)]
            a = rec.BaseAnchor[cls]
            if a and a.XCoordinate != x:
                moved.append((g, a.XCoordinate, x))
                rec.BaseAnchor[cls] = ob.buildAnchor(x, a.YCoordinate)
    return moved


def add_acute_anchors(
    font, point_at_center=True, uppercase=UPPER, lowercase=LOWER, bowl=BOWL, extra_marks=(),
    upper_y=None,
):
    """Anchor U+0301 over the Cyrillic vowels the font left out. Returns added glyph names.

    `extra_marks` names other acutes — a case-height one, say — that the new
    bases should carry too, each keeping the anchor the font gives it. `upper_y`
    is the capitals' anchor height, for a font that anchors no capital to read it
    from (see `capital_anchor_y`).
    """
    cmap = font.getBestCmap()
    gs = font.getGlyphSet()
    mark = cmap[ACUTE]
    subtables = find_mark_bases(font, mark)
    if not subtables:
        raise SystemExit("font has no mark-to-base lookup covering U+0301")

    st = subtables[0]
    rec = st.MarkArray.MarkRecord[st.MarkCoverage.glyphs.index(mark)]
    cls = rec.Class
    anchored = {g for sub in subtables for g in sub.BaseCoverage.glyphs}

    def anchor_of(cp):
        g = cmap.get(cp)
        for sub in subtables:
            if g in sub.BaseCoverage.glyphs:
                a = sub.BaseArray.BaseRecord[sub.BaseCoverage.glyphs.index(g)].BaseAnchor[cls]
                if a:
                    return g, a
        return None

    def donor_y(codepoints):
        for cp in codepoints:
            hit = anchor_of(cp)
            if hit:
                return hit[1].YCoordinate
        raise SystemExit(f"no anchored donor glyph among {[hex(c) for c in codepoints]}")

    def anchor_x(cp, g):
        twin = anchor_of(CASE.get(cp))
        x = twin and mirrored_x(gs, twin[0], g, twin[1].XCoordinate)
        if x is not None:
            return x
        return bowl_center(gs, g) if cp in bowl else bbox_center(gs, g)

    bases = {}
    for cps, y in ((uppercase, upper_y or donor_y(REF_UPPER)), (lowercase, donor_y(REF_LOWER))):
        for cp in cps:
            g = cmap.get(cp)
            if not g or g in anchored or g in bases:
                continue
            x = anchor_x(cp, g)
            if x is not None:
                rise = diaeresis_height(gs, cmap, cp) if cp in DOTS else 0
                bases[g] = {cls: ob.buildAnchor(x, y + rise)}
    if not bases:
        return []

    mx = pointing_tip(gs, mark) if point_at_center else rec.MarkAnchor.XCoordinate
    marks = {mark: (cls, ob.buildAnchor(mx, rec.MarkAnchor.YCoordinate))}
    marks.update(_extra_marks(st, cls, extra_marks))
    _append_mark_lookup(font, marks, bases)
    return sorted(bases)


def _extra_marks(subtable, cls, names):
    """Other acutes the new bases carry too, each at the anchor the font gives it."""
    marks = {}
    for name in names:
        other = subtable.MarkArray.MarkRecord[subtable.MarkCoverage.glyphs.index(name)]
        if other.Class != cls:
            raise SystemExit(f"{name} is in mark class {other.Class}, not {cls}")
        marks[name] = (cls, ob.buildAnchor(other.MarkAnchor.XCoordinate, other.MarkAnchor.YCoordinate))
    return marks


def _append_mark_lookup(font, marks, bases):
    """A mark-to-base lookup for `marks` over `bases`, added to the `mark` feature, with
    the bases classed as base glyphs."""
    lookup = ob.buildLookup(
        [ob.buildMarkBasePosSubtable(marks, bases, font.getReverseGlyphMap())],
        flags=0,
        table="GPOS",
    )
    gpos = font["GPOS"].table
    idx = len(gpos.LookupList.Lookup)
    gpos.LookupList.Lookup.append(lookup)
    gpos.LookupList.LookupCount += 1
    for fr in gpos.FeatureList.FeatureRecord:
        if fr.FeatureTag == "mark":
            fr.Feature.LookupListIndex.append(idx)
    classdefs = font["GDEF"].table.GlyphClassDef.classDefs
    for g in bases:
        classdefs[g] = 1
