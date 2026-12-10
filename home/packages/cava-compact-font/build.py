"""Original rectangular glyphs; no third-party font outlines or runtime renderer."""
import argparse

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont


FAMILY = 'Cava Compact'
# Match DejaVu's original block ink height (~14px at the existing 12px CSS size).
HEIGHTS = tuple(175 * level for level in range(1, 9))
CODES = range(0x2581, 0x2589)


def build(path):
    # At 12px: 3px strokes, 3px gaps, and the original ~2px to 14px ink heights.
    # Five fixed 6px advances occupy 30px; CSS reserves a 31px content box.
    font = FontBuilder(1200, isTTF=True)
    names = ['.notdef'] + [f'level{i}' for i in range(8)]
    font.setupGlyphOrder(names)
    font.setupCharacterMap(dict(zip(CODES, names[1:])))
    glyphs = {'.notdef': TTGlyphPen(None).glyph()}
    for name, height in zip(names[1:], HEIGHTS):
        pen = TTGlyphPen(None)
        pen.moveTo((0, 0))
        pen.lineTo((0, height))
        pen.lineTo((300, height))
        pen.lineTo((300, 0))
        pen.closePath()
        glyphs[name] = pen.glyph()
    font.setupGlyf(glyphs)
    font.setupHorizontalMetrics({name: (600, 0) for name in names})
    font.setupHorizontalHeader(ascent=1400, descent=0, lineGap=0)
    font.setupNameTable({
        'familyName': FAMILY, 'styleName': 'Regular', 'fullName': FAMILY,
        'psName': 'CavaCompact-Regular', 'uniqueFontIdentifier': 'CavaCompact-1.0',
        'version': 'Version 1.0', 'description': 'Eight original fixed-pitch visualizer bars',
    })
    font.setupOS2(sTypoAscender=1400, sTypoDescender=0, sTypoLineGap=0,
                  usWinAscent=1400, usWinDescent=0, fsType=0)
    font.setupPost(isFixedPitch=1)
    # Fixed OpenType epoch timestamps make the build reproducible.
    font.updateHead(created=2082844800, modified=2082844800)
    font.save(path)


def check(path):
    font = TTFont(path)
    assert font['name'].getDebugName(1) == FAMILY
    assert font['head'].unitsPerEm == 1200
    cmap = font.getBestCmap()
    assert set(cmap) == set(CODES)
    assert len(font.getGlyphOrder()) == 9
    for code, height in zip(CODES, HEIGHTS):
        name = cmap[code]
        assert font['hmtx'][name] == (600, 0)
        glyph = font['glyf'][name]
        assert (glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax) == (0, 0, 300, height)
    assert font['hhea'].ascent == 1400 and font['hhea'].descent == 0
    print('Compact font: eight levels, fixed 6px pitch / 3px strokes at 12px; metrics verified')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('path')
    args = parser.parse_args()
    (check if args.check else build)(args.path)
