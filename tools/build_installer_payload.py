# -*- coding: utf-8 -*-
"""
Build compact GZip-compressed payload (installer/uk_patch_payload.dat) and
multi-size Windows icon (installer/wiz8_uk.ico) for Wizardry8_UK_Installer.

Payload format (inside GZip stream):
  - 8B  magic: b"WIZ8UK01"
  - 2B  uint16 version_len + UTF-8 version string (e.g. "1.0.0")
  - 4B  uint32 total_translated_entries
  - Section 1 (Wiz8.exe binary delta patch — 0 original EXE redistributed):
      32B orig_exe_sha256
      32B patched_exe_sha256
       4B uint32 num_hunks
      For each hunk:
         4B uint32 file_offset
         2B uint16 length
        [length] expected_orig_bytes
        [length] patched_bytes
  - Section 2 (Patches/PATCH.002 Sir-Tech SLF patch archive):
       4B uint32 patch_len
      32B patch_sha256
      [patch_len] patch_bytes
"""

import gzip
import hashlib
import os
import struct
import sys

from PIL import Image, ImageDraw, ImageFont

VERSION = "1.1.0"
TOTAL_ENTRIES = 16781

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
GAME_DIR = os.path.abspath(os.path.join(ROOT_DIR, ".."))
INST_DIR = os.path.join(ROOT_DIR, "installer")
WIN_FONTS = r"C:\Windows\Fonts"


def compute_exe_diff_hunks(orig: bytes, patched: bytes, merge_gap: int = 8):
    """Compute minimal contiguous (offset, orig_chunk, patched_chunk) byte diff hunks."""
    assert len(orig) == len(patched), f"EXE length mismatch: {len(orig)} vs {len(patched)}"
    hunks = []
    n = len(orig)
    i = 0
    while i < n:
        if orig[i] != patched[i]:
            start = i
            end = i + 1
            while end < n:
                if orig[end] != patched[end]:
                    end += 1
                else:
                    # Merge nearby diffs separated by <= merge_gap identical bytes (capped at 4096B)
                    nxt = end
                    while nxt < n and nxt - end <= merge_gap and orig[nxt] == patched[nxt]:
                        nxt += 1
                    if nxt < n and orig[nxt] != patched[nxt] and (nxt - start) < 4096:
                        end = nxt + 1
                    else:
                        break
            hunks.append((start, orig[start:end], patched[start:end]))
            i = end
        else:
            i += 1
    return hunks


def build_icon(out_ico: str):
    """Generate a crisp multi-size dark-gold & Ukrainian-accented Wizardry 8 icon."""
    sizes = [256, 128, 64, 48, 32, 16]
    base = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    dr = ImageDraw.Draw(base)

    # Rounded dark-stone arcane shield background
    dr.rounded_rectangle([8, 8, 247, 247], radius=38, fill=(20, 22, 32, 255), outline=(218, 178, 86, 255), width=8)
    dr.rounded_rectangle([20, 20, 235, 235], radius=28, fill=(26, 29, 42, 255), outline=(120, 96, 46, 255), width=3)

    # Subtle Ukrainian blue & gold ribbon across bottom inside frame
    dr.rectangle([24, 198, 128, 214], fill=(0, 91, 187, 255))
    dr.rectangle([128, 198, 231, 214], fill=(255, 213, 0, 255))

    # Stylized arcane gold "W8" monogram
    try:
        fnt_big = ImageFont.truetype(os.path.join(WIN_FONTS, "georgiab.ttf"), 118)
        fnt_sub = ImageFont.truetype(os.path.join(WIN_FONTS, "georgiab.ttf"), 32)
    except Exception:
        fnt_big = ImageFont.load_default()
        fnt_sub = ImageFont.load_default()

    txt = "W8"
    bb = dr.textbbox((0, 0), txt, font=fnt_big)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    tx = (256 - tw) // 2 - bb[0]
    ty = 42 - bb[1]
    # Drop shadow + gold foreground
    dr.text((tx + 5, ty + 5), txt, fill=(8, 8, 12, 255), font=fnt_big)
    dr.text((tx, ty), txt, fill=(242, 208, 118, 255), font=fnt_big)

    sub = "УКР"
    sbb = dr.textbbox((0, 0), sub, font=fnt_sub)
    sw = sbb[2] - sbb[0]
    sx = (256 - sw) // 2 - sbb[0]
    sy = 160 - sbb[1]
    dr.text((sx + 2, sy + 2), sub, fill=(8, 8, 12, 255), font=fnt_sub)
    dr.text((sx, sy), sub, fill=(235, 232, 220, 255), font=fnt_sub)

    os.makedirs(os.path.dirname(out_ico), exist_ok=True)
    imgs = [base.resize((s, s), Image.Resampling.LANCZOS) for s in sizes]
    imgs[0].save(out_ico, format="ICO", sizes=[(s, s) for s in sizes], append_images=imgs[1:])
    print(f"[icon] Generated {out_ico} ({os.path.getsize(out_ico):,} bytes, sizes={sizes})")


def build_payload():
    os.makedirs(INST_DIR, exist_ok=True)
    build_icon(os.path.join(INST_DIR, "wiz8_uk.ico"))

    orig_exe_path = os.path.join(GAME_DIR, "Wiz8.exe.orig")
    patched_exe_path = os.path.join(GAME_DIR, "Wiz8.exe")
    patch002_path = os.path.join(GAME_DIR, "Patches", "PATCH.002")

    for p in (orig_exe_path, patched_exe_path, patch002_path):
        if not os.path.exists(p):
            raise FileNotFoundError(f"Required build input missing: {p}")

    with open(orig_exe_path, "rb") as f:
        orig_exe = f.read()
    with open(patched_exe_path, "rb") as f:
        patched_exe = f.read()
    with open(patch002_path, "rb") as f:
        patch002 = f.read()

    hunks = compute_exe_diff_hunks(orig_exe, patched_exe)
    assert len(hunks) > 0, "Wiz8.exe is identical to Wiz8.exe.orig! Run build_patch.py first."

    # Verify hunks apply cleanly to orig_exe -> patched_exe byte-for-byte
    test_buf = bytearray(orig_exe)
    for off, exp, rep in hunks:
        assert test_buf[off:off + len(exp)] == exp
        test_buf[off:off + len(rep)] = rep
    assert bytes(test_buf) == patched_exe, "EXE diff round-trip failed!"

    orig_sha = hashlib.sha256(orig_exe).digest()
    patched_sha = hashlib.sha256(patched_exe).digest()
    patch002_sha = hashlib.sha256(patch002).digest()

    out = bytearray()
    out += b"WIZ8UK01"
    v_bytes = VERSION.encode("utf-8")
    out += struct.pack("<H", len(v_bytes)) + v_bytes
    out += struct.pack("<I", TOTAL_ENTRIES)

    # Section 1: Wiz8.exe binary delta
    out += orig_sha
    out += patched_sha
    out += struct.pack("<I", len(hunks))
    total_hunk_bytes = 0
    for off, exp, rep in hunks:
        assert len(exp) == len(rep) <= 65535
        out += struct.pack("<IH", off, len(exp))
        out += exp
        out += rep
        total_hunk_bytes += len(exp)

    # Section 2: Patches/PATCH.002 archive
    out += struct.pack("<I", len(patch002))
    out += patch002_sha
    out += patch002

    out_path = os.path.join(INST_DIR, "uk_patch_payload.dat")
    gz_data = gzip.compress(bytes(out), compresslevel=9)
    with open(out_path, "wb") as f:
        f.write(gz_data)

    print(
        f"[payload] Built {out_path}\n"
        f"  Version         : {VERSION}\n"
        f"  EXE diff hunks  : {len(hunks)} ({total_hunk_bytes:,} bytes total)\n"
        f"  PATCH.002 raw   : {len(patch002):,} bytes (SHA256={patch002_sha.hex()[:16]}...)\n"
        f"  Payload gzipped : {len(gz_data):,} bytes ({len(gz_data) / 1048576:.2f} MB)"
    )


if __name__ == "__main__":
    build_payload()
