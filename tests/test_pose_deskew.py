"""Deterministic deskew / missing-EXIF orientation (2026-11-21).

Phone photos frequently arrive with NO EXIF Orientation tag (flat-sheet
scans, apps that strip metadata) so the PIXELS are rotated.  ``app.pose``
estimates the corrective rotation from the pixels alone (mod-180 line
alignment + 0°/180° hampes/majuscules baseline asymmetry);
``app.media._normalize_orientation`` applies it at upload when confidence
is high enough, and returns the ORIGINAL BYTES when nothing needed
correcting (no re-encode, no quality loss).

Unit-level: no DB, no server, no LLM.  Run:
    /home/tibo/.hermes/hermes-agent/venv/bin/python tests/test_pose_deskew.py
"""
import io
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# throwaway DB path so any import-time db access is harmless
import os
_tmp = Path(tempfile.mkdtemp(prefix="bg_pose_"))
os.environ.setdefault("BABELGRADE_DB_PATH", str(_tmp / "test.db"))

from PIL import Image, ImageDraw, ImageFont

from app.pose import estimate_orientation
from app.media import _normalize_orientation

ok = True
def check(name, cond, extra=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    return cond


def make_clean(size=1400):
    """A realistic upright 'French composition' page (text + ruled lines)."""
    words = ["de l'ete passe au bord de la mer", "ou nous jouions pendant des heures",
             "entieres sous le ciel bleu et doux.", "La vague roulait sous nos pieds,",
             "froide et douce, le sable etait chaud", "et s'etendait jusqu'a l'horizon bleu.",
             "Nous courions le long du rivage", "en riant fort, les cheveux pleins",
             "de sable et de sel, l'ete etait", "magnifique et je n'oublierai jamais."]
    img = Image.new("RGB", (size, size), (252, 251, 248))
    d = ImageDraw.Draw(img)
    f_big = ImageFont.truetype("/usr/share/fonts/truetype/dejaVu/DejaVuSerif-Bold.ttf", 44)
    f_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejaVu/DejaVuSerif.ttf", 34)
    d.text((size // 2 - 360, size // 2 - 470), "French composition", font=f_big, fill=(20, 20, 90))
    y = size // 2 - 350
    for ln in words:
        d.line([(size // 2 - 430, y - 9), (size // 2 + 430, y - 9)], fill=(218, 226, 236), width=2)
        d.text((size // 2 - 420, y), ln, font=f_sm, fill=(12, 12, 12))
        y += 106
    return img


def norm(a):
    a = a % 360
    return a - 360 if a > 180 else a


def to_jpeg(im, q=90):
    b = io.BytesIO()
    im.save(b, "JPEG", quality=q)
    return b.getvalue()


up = make_clean()

# --- 1. estimator: all common phone angles exact (angle error < 0.5°) --------
print("--- estimator on pixel-rotated photos (no EXIF tag) ---")
for tilt in [0, 90, 180, -90, 270]:
    P = up.rotate(tilt, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255)) \
        if tilt else up
    r = estimate_orientation(to_jpeg(P))
    err = abs(norm(r["angle_ccw"]) - norm(-tilt))
    err = min(err, 360 - err)
    check(f"tilt {tilt:+4}: angle within 0.5°", err < 0.5,
          f"est={r['angle_ccw']:.2f} err={err:.2f} conf={r['confidence']:.2f}")

# --- 2. small deskews (handheld tilt 8° / -12°) -----------------------------
for tilt in [8, -12]:
    P = up.rotate(tilt, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))
    r = estimate_orientation(to_jpeg(P))
    err = abs(norm(r["angle_ccw"]) - norm(-tilt))
    err = min(err, 360 - err)
    check(f"tilt {tilt:+4}: angle within 0.5°", err < 0.5,
          f"est={r['angle_ccw']:.2f} err={err:.2f} conf={r['confidence']:.2f}")

# --- 3. _normalize_orientation end-to-end (EXIF-only contract, 2026-12-13) --
# The deterministic pixel deskew was REMOVED: the human (lightbox ↻/✂) is the
# orientation authority.  _normalize_orientation now only bakes a real EXIF
# Orientation tag into the pixels (deterministic) and otherwise returns the
# ORIGINAL BYTES untouched.
print("--- _normalize_orientation (EXIF-only) ---")
# 3a. upright photo, no tag -> byte-identical (no re-encode)
data_up = to_jpeg(up)
check("upright no-tag: byte-identical passthrough",
      _normalize_orientation(data_up, "jpg") == data_up)

# 3b. 180°-rotated pixels, no tag -> NOT auto-corrected anymore (kept as-is;
#     the teacher rotates in the lightbox).  This is the documented behavior
#     that replaced the oscillating deskew.
P180 = up.rotate(180, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))
data180 = to_jpeg(P180)
out180 = _normalize_orientation(data180, "jpg")
check("180° pixels no-tag: kept as-is (no auto deskew)", out180 == data180)

# 3c. 90° CW-rotated pixels, no tag -> kept as-is
P90 = up.rotate(-90, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))
check("90° CW pixels no-tag: kept as-is",
      _normalize_orientation(to_jpeg(P90), "jpg") == to_jpeg(P90))

# 3d. 180°-rotated pixels WITH an EXIF tag 3 -> baked (deterministic), upright
P180e = up.rotate(180, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))
b180e = io.BytesIO()
ex = P180e.getexif()
ex[0x0112] = 3
P180e.save(b180e, "JPEG", quality=90, exif=ex.tobytes())
out180e = _normalize_orientation(b180e.getvalue(), "jpg")
check("180° pixels + EXIF 3: corrected (bytes differ)", out180e != b180e.getvalue())
im180e = Image.open(io.BytesIO(out180e))
check("180° pixels + EXIF 3: tag baked", im180e.getexif().get(0x0112, 1) == 1,
      str(im180e.getexif().get(0x0112)))
check("180° pixels + EXIF 3: size unchanged", im180e.size == P180e.size, str(im180e.size))

# 3e. blank page (no ink, no tag) -> byte-identical, never rotated
blank = to_jpeg(Image.new("RGB", (800, 1000), (250, 250, 250)))
check("blank page: byte-identical", _normalize_orientation(blank, "jpg") == blank)

# 3f. garbage / non-image -> no raise, original bytes back
check("garbage bytes: no raise, original returned",
      _normalize_orientation(b"not an image at all", "jpg") == b"not an image at all")

print()
print("ALL GREEN" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
