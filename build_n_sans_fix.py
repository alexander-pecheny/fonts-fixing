# /// script
# dependencies = ["fonttools", "uharfbuzz", "numpy", "joblib", "scikit-learn>=1.9"]
# ///
"""Build 'N Sans Fix': Nebula Sans with its stress mark over every Russian vowel, respaced.

Nebula Sans anchors U+0301 over no capital at all, Latin or Cyrillic, so a stress
mark after А or Я lands past the letter at lowercase height. The capitals take the
height the font's own Ó lifts its acute to (`capital_anchor_y`). Its italic also
anchors а е и о у at x=-29, which sets the mark over the letter before; those take
the anchor of the Latin letter they are drawn as (`match_latin_twins`), which
corrects the roman's few-unit disagreements on the way.

Then the three spacing passes, as for Geist Fix. The licence reserves the names
Nebula and Source, so a modified face may carry neither. The italics also come
flagged as regular (fsSelection, macStyle and subfamily name alike), so an
application that pairs styles by those took each for a second copy of its roman.

    uv run build_n_sans_fix.py
"""

import hashlib
import io
import os
import urllib.request
import zipfile

from fontTools.ttLib import TTFont

from acutefix import LOWER, add_acute_anchors, capital_anchor_y, match_latin_twins
from naming import SUBFAMILY, rename_family, set_names
from respacing import models, space, summary

URL = "https://nebulasans.com/download/NebulaSans-1.010.zip"
SHA256 = "a9b56ef15e24b6e8195af7457cc75f714ecf5501fc3c20a69f546c8f589e7bdb"

# OS/2 fsSelection and head macStyle bits.
FS_ITALIC, FS_REGULAR, MAC_ITALIC = 1 << 0, 1 << 6, 1 << 1

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "scratchpad", "NebulaSans-1.010.zip")
DST = os.path.join(HERE, "fonts", "NSansFix")


def archive():
    if not os.path.exists(CACHE):
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        # nebulasans.com answers 403 to Python's own User-Agent.
        request = urllib.request.Request(URL, headers={"User-Agent": "curl/8"})
        with open(CACHE, "wb") as out:
            out.write(urllib.request.urlopen(request).read())
    data = open(CACHE, "rb").read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit(f"{CACHE}: checksum mismatch, delete it if the release moved")
    return zipfile.ZipFile(io.BytesIO(data))


def flag_italic(font):
    font["OS/2"].fsSelection = (font["OS/2"].fsSelection | FS_ITALIC) & ~FS_REGULAR
    font["head"].macStyle |= MAC_ITALIC
    set_names(font, {SUBFAMILY: "Italic"})


def main():
    os.makedirs(DST, exist_ok=True)
    zf = archive()
    with open(os.path.join(DST, "OFL.txt"), "wb") as out:
        out.write(zf.read("license.txt"))
    model, pairs = models()
    for member in sorted(n for n in zf.namelist() if n.startswith("TTF/") and n.endswith(".ttf")):
        font = TTFont(io.BytesIO(zf.read(member)))
        moved = match_latin_twins(font, LOWER)
        anchors = add_acute_anchors(font, point_at_center=False, upper_y=capital_anchor_y(font))
        stats = space(font, model, pairs)
        rename_family(font, "Nebula Sans", "N Sans Fix")
        if member.endswith("Italic.ttf"):
            flag_italic(font)
        out = os.path.join(DST, os.path.basename(member).replace("NebulaSans-", "NSansFix-"))
        font.save(out)
        print(f"{os.path.basename(out):30s} moved {' '.join(moved) or '0'}  "
              f"anchors +{len(anchors)}  {summary(stats)}", flush=True)


if __name__ == "__main__":
    main()
