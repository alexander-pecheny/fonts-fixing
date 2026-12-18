# /// script
# dependencies = ["fonttools", "uharfbuzz", "numpy", "joblib", "scikit-learn>=1.9"]
# ///
"""Build 'Commissioner Fix': Commissioner respaced and kerned for Russian.

Commissioner's stress mark already works: it anchors U+0301 over every Cyrillic
vowel and runs `mark` under `cyrl`. What it gets here is the three spacing passes,
as for Geist Fix, and those read a static face, so the family ships as the nine
weights of its plain cut (no flare, no volume), each upright and at its -12 slant.
The slant is Commissioner's only italic.

    uv run build_commissioner_fix.py
"""

import hashlib
import os
import urllib.request

from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

from naming import rename_family
from respacing import models, space, summary

REF = "3b1480ea4b6e15fed70a42f4cb29216476a044ed"  # google/fonts main, 2026-08
URL = f"https://raw.githubusercontent.com/google/fonts/{REF}/ofl/commissioner/"
FONT = "Commissioner[FLAR,VOLM,slnt,wght].ttf"
SHA256 = "db01279a6eb8676ee62675a4d7e5edbfe5f08fbc109358e2f49760b70c0447d3"

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "scratchpad", "commissioner")
DST = os.path.join(HERE, "fonts", "CommissionerFix")


def source(name):
    path = os.path.join(CACHE, name)
    if not os.path.exists(path):
        os.makedirs(CACHE, exist_ok=True)
        url = URL + name.replace("[", "%5B").replace("]", "%5D")
        urllib.request.urlretrieve(url, path)
    return path


def main():
    path = source(FONT)
    if hashlib.sha256(open(path, "rb").read()).hexdigest() != SHA256:
        raise SystemExit(f"{path}: checksum mismatch, delete it if the pin moved")
    os.makedirs(DST, exist_ok=True)
    with open(os.path.join(DST, "OFL.txt"), "wb") as out:
        out.write(open(source("OFL.txt"), "rb").read())
    model, pairs = models()
    varfont = TTFont(path)
    for instance in varfont["fvar"].instances:
        if instance.coordinates["FLAR"] or instance.coordinates["VOLM"]:
            continue
        font = instancer.instantiateVariableFont(TTFont(path), instance.coordinates, updateFontNames=True)
        stats = space(font, model, pairs)
        rename_family(font, "Commissioner", "Commissioner Fix")
        style = font["name"].getDebugName(6).split("-")[-1]
        out = os.path.join(DST, f"CommissionerFix-{style}.ttf")
        font.save(out)
        print(f"{os.path.basename(out):38s} {summary(stats)}", flush=True)


if __name__ == "__main__":
    main()
