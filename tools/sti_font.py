# -*- coding: utf-8 -*-
"""
Sir-Tech Image (.STI) Font Decoder & Ukrainian Cyrillic Glyph Generator.

For each Wizardry 8 .STI font:
- Preserves ALL original glyphs at indices 0..orig_N-1 completely intact (ASCII 0..92,
  and special WIZ_TEXT_FONT icon glyphs 149..153!).
- Pads any gap between orig_N and UK_SLOT_START (154) with 1x1 transparent stubs.
- Renders all 81 Ukrainian/Cyrillic/typography glyphs (slots 154..234) using
  Windows TTF fonts with full Ukrainian support, matched to each original font's:
    * exact height & baseline alignment (measured from original 'A', 'a', 'g')
    * exact palette indices (critical for runtime palette-swapped fonts!)
    * authentic drop shadow / outline / bevel / emboss / engrave / antialiasing
- Encodes valid Sir-Tech STCI ETRLE (flags=0x28, 256-color indexed) .STI files.
"""

import os
import struct
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from encoding import UK_GLYPH_ENTRIES, UK_SLOT_START

WIN_FONTS = r"C:\Windows\Fonts"


# ==============================================================================
# STCI (.STI) DECODER & ENCODER (Indexed 8-bit ETRLE, flags=0x28)
# ==============================================================================
def decode_sti_font(raw: bytes):
    """Returns (header64, palette_rgb_list[256], list of (sw, sh, xo, yo, np_uint8_array))."""
    assert raw[:4] == b'STCI', "Not an STCI file"
    hdr = raw[:64]
    orig_sz, stored_sz, transp, flags, h, w = struct.unpack('<IIIIHH', hdr[4:24])
    assert (flags & 0x28) == 0x28, f"Expected indexed ETRLE STI, got flags=0x{flags:x}"
    num_col, num_img = struct.unpack('<IH', hdr[24:30])
    pal = [struct.unpack('BBB', raw[64 + i * 3 : 64 + (i + 1) * 3]) for i in range(num_col)]
    sub_off = 64 + num_col * 3
    img_base = sub_off + num_img * 16

    glyphs = []
    for idx in range(num_img):
        doff, dlen, xo, yo, sh, sw = struct.unpack('<IIhhHH', raw[sub_off + idx * 16 : sub_off + (idx + 1) * 16])
        buf = raw[img_base + doff : img_base + doff + dlen]
        arr = np.zeros((sh, sw), dtype=np.uint8)
        y = 0
        x = 0
        p = 0
        blen = len(buf)
        while p < blen and y < sh:
            b = buf[p]
            p += 1
            if b == 0:
                y += 1
                x = 0
            elif b & 0x80:
                x += (b & 0x7F)
            else:
                for _ in range(b):
                    if p < blen:
                        if x < sw:
                            arr[y, x] = buf[p]
                        p += 1
                        x += 1
        glyphs.append((sw, sh, xo, yo, arr))
    return hdr, pal, glyphs


def encode_etrle(arr: np.ndarray) -> bytes:
    """
    Encode 2D uint8 palette-index array (0 = transparent) into Sir-Tech ETRLE bytes.

    CRITICAL (verified in Wiz8.exe 16-bit ETRLE blitter at 0x111a0..0x11370):
    The Sir-Tech ETRLE blitter decrements remaining_width by each run length and
    DOES NOT break on 0x00 while remaining_width > 0! Therefore EVERY row (including
    completely blank rows and trailing transparent pixels) MUST encode runs totaling
    EXACTLY `sw` pixels BEFORE the terminating 0x00 byte!
    """
    sh, sw = arr.shape
    out = bytearray()
    for y in range(sh):
        row = arr[y]
        x = 0
        while x < sw:
            if row[x] == 0:
                # Count transparent run (max 127 per control byte) — NEVER omit trailing runs!
                start = x
                while x < sw and row[x] == 0 and (x - start) < 127:
                    x += 1
                out.append(0x80 | (x - start))
            else:
                # Count opaque run (max 127 per control byte)
                start = x
                while x < sw and row[x] != 0 and (x - start) < 127:
                    x += 1
                out.append(x - start)
                out.extend(row[start:x].tobytes())
        out.append(0)  # End-of-row marker (consumed after sw pixels decoded)
    return bytes(out)


def encode_sti_font(orig_hdr: bytes, pal: List[Tuple[int, int, int]], glyphs: List[Tuple[int, int, int, int, np.ndarray]]) -> bytes:
    """Pack glyphs into a valid Sir-Tech STCI indexed ETRLE .STI file."""
    num_col = len(pal)
    num_img = len(glyphs)
    sub_hdrs = bytearray()
    img_data = bytearray()
    orig_pixel_total = 0

    for sw, sh, xo, yo, arr in glyphs:
        assert arr.shape == (sh, sw), f"Shape mismatch {arr.shape} vs ({sh},{sw})"
        enc = encode_etrle(arr)
        doff = len(img_data)
        dlen = len(enc)
        img_data += enc
        sub_hdrs += struct.pack('<IIhhHH', doff, dlen, xo, yo, sh, sw)
        orig_pixel_total += sw * sh

    # Update header fields: preserve uiOriginalSize if larger (Sir-Tech sets 640*480), update uiStoredSize & usNumberOfImages
    hdr = bytearray(orig_hdr)
    orig_hdr_sz = struct.unpack_from('<I', hdr, 4)[0]
    struct.pack_into('<II', hdr, 4, max(orig_hdr_sz, orig_pixel_total), len(img_data))
    struct.pack_into('<H', hdr, 28, num_img)

    pal_bytes = b''.join(struct.pack('BBB', r, g, b) for r, g, b in pal)
    return bytes(hdr) + pal_bytes + bytes(sub_hdrs) + bytes(img_data)


# ==============================================================================
# FONT STYLING PROFILES (matched to each Wiz8 font's exact style & palette!)
# ==============================================================================
# Styles:
#   'shadow2':  crisp 1-bit pixel-hinted (fontmode='1') fg + 1px drop-shadow (exact fg_idx, sh_idx)
#   'mono1':    crisp 1-bit pixel-hinted fg only (no shadow)
#   'vgrad4':   crisp 1-bit pixel-hinted fg colored with vertical 4-level gradient [bottom..top]
#   'ramp4':    4-level antialiased/shaded using exact 4 palette indices [dark, mid1, mid2, bright]
#   'button':   crisp 1-bit pixel-hinted gold-bevel button font (bright=1, mid=2, body=3, shadow=5)
#   'aa_pal':   4x supersampled antialiased/shaded quantized to font's actual RGB palette
#               with optional drop shadow / emboss / engrave lighting (ZERO horizontal squishing!)
FONT_RECIPES: Dict[str, dict] = {
    # --- Core palette-swapped UI / Dialogue / Hero Quote / Log fonts (TRUE 1-bit pixel-hinted!) ---
    'WIZ_TEXT_FONT.STI': dict(
        ttf='verdana.ttf', ttf_size=10, mono_1bit=True, mode='shadow2',
        fg=1, sh=5, shadow_dx=1, shadow_dy=1, lpad=0, rpad=0, all_caps=False,
    ),
    'WIZ_TEXT_FONT_BOLD.STI': dict(
        ttf='verdanab.ttf', ttf_size=10, mono_1bit=True, mode='shadow2',
        fg=4, sh=5, shadow_dx=1, shadow_dy=1, lpad=0, rpad=0, all_caps=False,
    ),
    'WIZ_TEXT_FONT_MONOPALETTE.STI': dict(
        ttf='verdana.ttf', ttf_size=10, mono_1bit=True, mode='shadow2',
        fg=254, sh=1, shadow_dx=1, shadow_dy=1, lpad=0, rpad=0, all_caps=False,
    ),
    'FONT10ARIAL.STI': dict(
        ttf='tahoma.ttf', ttf_size=10, mono_1bit=True, mode='shadow2',
        fg=254, sh=1, shadow_dx=1, shadow_dy=1, lpad=0, rpad=0, all_caps=False,
    ),
    'FONT10ARIALBOLD.STI': dict(
        ttf='tahomabd.ttf', ttf_size=10, mono_1bit=True, mode='shadow2',
        fg=254, sh=1, shadow_dx=1, shadow_dy=1, lpad=0, rpad=0, all_caps=False,
    ),
    'FONT12POINT1.STI': dict(
        ttf='tahoma.ttf', ttf_size=10, mono_1bit=True, mode='shadow2',
        fg=209, sh=1, shadow_dx=1, shadow_dy=1, lpad=0, rpad=0, all_caps=False,
    ),
    'BUTTONFONT.STI': dict(
        ttf='timesbd.ttf', ttf_size=12, mono_1bit=True, mode='button',
        hi=1, mid=2, body=3, sh=5, lpad=0, rpad=0, all_caps=False,
    ),
    # OPT_DETAIL_FONT is a delicate light ITALIC serif (4-level AA ramp [1,2,3,4], NO squishing!)
    'OPT_DETAIL_FONT.STI': dict(
        ttf='constani.ttf', mode='ramp4', levels=[1, 2, 3, 4], shadow_idx=None,
        ramp_t=(145, 92, 50, 25), scale_adj=0.92, width_scale=1.0, base_shift=-0.5, rpad=1, all_caps=False,
    ),
    # CALLIGRAPHYFONT* use vertical gold gradient [1..4] on crisp 1-bit font with lpad=1 (gap=0 safe!)
    'CALLIGRAPHYFONT.STI': dict(
        ttf='tahoma.ttf', ttf_size=10, mono_1bit=True, mode='vgrad4',
        levels=[1, 2, 3, 4], shadow_idx=None, lpad=1, rpad=0, all_caps=False,
    ),
    'CALLIGRAPHYFONTFULLSHADOW.STI': dict(
        ttf='tahoma.ttf', ttf_size=10, mono_1bit=True, mode='vgrad4',
        levels=[1, 2, 3, 4], shadow_idx=None, lpad=1, rpad=0, all_caps=False,
    ),
    'CALLIGRAPHYFONTSHADOWED.STI': dict(
        ttf='tahoma.ttf', ttf_size=10, mono_1bit=True, mode='vgrad4',
        levels=[1, 2, 3, 4], shadow_idx=None, lpad=1, rpad=0, all_caps=False,
    ),
    # WIZFONT* are compact ALL-CAPS gold vertical-gradient fonts with lpad=1 (gap=0 safe!)
    'WIZFONTA.STI': dict(
        ttf='tahoma.ttf', ttf_size=9, mono_1bit=True, mode='vgrad4',
        levels=[1, 2, 3, 4], shadow_idx=None, lpad=1, rpad=0, all_caps=True,
    ),
    'WIZFONTD.STI': dict(
        ttf='tahoma.ttf', ttf_size=9, mono_1bit=True, mode='vgrad4',
        levels=[1, 2, 3, 4], shadow_idx=None, lpad=1, rpad=0, all_caps=True,
    ),
    'WIZFONTDSHADOWED.STI': dict(
        ttf='tahoma.ttf', ttf_size=9, mono_1bit=True, mode='vgrad4',
        levels=[1, 2, 3, 4], shadow_idx=None, lpad=1, rpad=0, all_caps=True,
    ),
    'BANTICA.STI': dict(
        ttf='times.ttf', ttf_size=13, mono_1bit=True, mode='mono1', fg=174,
        lpad=1, rpad=0, all_caps=False,
    ),
    'SMFNT.STI': dict(
        mode='pixel5x5', fg=2, sh=None, lpad=1, rpad=0, all_caps=True,
    ),
    'TINYMONOFONT.STI': dict(
        mode='pixel5x5', fg=1, sh=3, shadow_dx=1, shadow_dy=1, lpad=0, rpad=0, all_caps=True,
    ),

    # --- Full-color shaded / serif / decorative fonts (100% natural proportions, width_scale=1.0!) ---
    'DIALOG_FONT.STI': dict(
        ttf='palabi.ttf', mode='aa_pal', style='shadow', fg_rgb=(245, 243, 224), sh_rgb=(16, 16, 16),
        scale_adj=0.92, width_scale=1.0, base_shift=-1, rpad=1, all_caps=False,
    ),
    'PROFESSION.STI': dict(
        ttf='palabi.ttf', mode='aa_pal', style='shadow', fg_rgb=(238, 238, 213), sh_rgb=(20, 18, 12),
        scale_adj=0.90, width_scale=1.0, base_shift=-1, rpad=1, all_caps=False,
    ),
    'EMBOSSED.STI': dict(
        ttf='palabi.ttf', mode='aa_pal', style='emboss', fg_rgb=(250, 246, 222), sh_rgb=(50, 46, 32),
        scale_adj=0.95, width_scale=1.0, base_shift=-1, rpad=1, all_caps=False,
    ),
    'ENGRAVED.STI': dict(
        ttf='palabi.ttf', mode='aa_pal', style='engrave', fg_rgb=(150, 146, 118), sh_rgb=(240, 236, 206),
        scale_adj=0.95, width_scale=1.0, base_shift=-1, rpad=1, all_caps=False,
    ),
    # OPT_TITLE_FONT is ALL-CAPS (EN U=11.2, L=11.2)
    'OPT_TITLE_FONT.STI': dict(
        ttf='timesbd.ttf', mode='aa_pal', style='shadow', fg_rgb=(235, 230, 212), sh_rgb=(24, 26, 18),
        scale_adj=0.92, width_scale=1.0, base_shift=-1, rpad=1, all_caps=True,
    ),
    'LARGEFONT.STI': dict(
        ttf='times.ttf', mode='aa_pal', style='gold', fg_rgb=(236, 152, 0), sh_rgb=(24, 14, 0),
        scale_adj=0.92, width_scale=1.0, base_shift=-1, rpad=1, all_caps=False,
    ),
    'SMALLFONT.STI': dict(
        ttf='times.ttf', mode='aa_pal', style='gold', fg_rgb=(218, 140, 0), sh_rgb=(16, 10, 0),
        scale_adj=0.92, width_scale=1.0, base_shift=-1, rpad=1, all_caps=False,
    ),
    'BFONT3.STI': dict(
        ttf='times.ttf', mode='aa_pal', style='gold', fg_rgb=(240, 172, 32), sh_rgb=(24, 14, 0),
        scale_adj=0.88, width_scale=1.0, base_shift=-3, rpad=1, all_caps=False,
    ),
    'SFONT3.STI': dict(
        ttf='times.ttf', mode='aa_pal', style='gold', fg_rgb=(235, 168, 30), sh_rgb=(24, 14, 0),
        scale_adj=0.82, width_scale=1.0, base_shift=-2, rpad=1, all_caps=False,
    ),
    'FONT1A.STI': dict(
        ttf='tahoma.ttf', mode='aa_pal', style='gold', fg_rgb=(239, 156, 0), sh_rgb=(120, 72, 0),
        scale_adj=0.92, width_scale=1.0, rpad=1, all_caps=False,
    ),
    'FORMALSCRIPT.STI': dict(
        ttf='tahoma.ttf', mode='aa_pal', style='gold', fg_rgb=(235, 153, 9), sh_rgb=(140, 90, 9),
        scale_adj=0.92, width_scale=1.0, rpad=1, all_caps=False,
    ),
    'JOURNAL_FONT.STI': dict(
        ttf='palai.ttf', mode='aa_pal', style='ink', fg_rgb=(20, 14, 8), sh_rgb=(180, 148, 98),
        scale_adj=1.00, width_scale=1.0, rpad=1, all_caps=False,
    ),
    'LEVELLOAD_FONT.STI': dict(
        ttf='palai.ttf', mode='aa_pal', style='shadow', fg_rgb=(250, 248, 215), sh_rgb=(32, 30, 24),
        scale_adj=0.98, width_scale=1.0, base_shift=-1, rpad=1, all_caps=False,
    ),
}


def measure_orig_metrics(glyphs) -> Tuple[int, int, int, int]:
    """Measure (target_height, cap_top, baseline_y, cap_height) from original 'A', 'H', 'M', 'a'."""
    sh = glyphs[0][1]
    tops, bots = [], []
    for idx in (0, 4, 7, 12):  # A, E, H, M
        if idx < len(glyphs):
            arr = glyphs[idx][4]
            ys = np.where(arr > 0)[0]
            if len(ys):
                tops.append(int(ys.min()))
                bots.append(int(ys.max()))
    cap_top = int(np.median(tops)) if tops else 1
    baseline = int(np.median(bots)) if bots else sh - 2
    cap_h = max(4, baseline - cap_top + 1)
    return sh, cap_top, baseline, cap_h


def fit_ttf_size(ttf_path: str, target_cap_h: float, ss: int = 1) -> ImageFont.FreeTypeFont:
    """Find exact TTF pixel size whose uppercase 'Н'/'П' height matches target_cap_h * ss."""
    goal = target_cap_h * ss
    best_font = None
    best_err = 1e9
    lo = max(5, int(goal * 0.7))
    hi = max(lo + 4, int(goal * 2.2))
    for sz in range(lo, hi + 1):
        fnt = ImageFont.truetype(ttf_path, sz)
        bbox = fnt.getbbox('П')
        h = bbox[3] - bbox[1]
        err = abs(h - goal)
        if err < best_err:
            best_err = err
            best_font = fnt
            if err == 0:
                break
    return best_font


def build_palette_lut(pal: List[Tuple[int, int, int]], used_indices: List[int] = None) -> Tuple[np.ndarray, np.ndarray]:
    """Return (valid_indices, rgb_array[M, 3]) excluding index 0 (transparent)."""
    if used_indices:
        idxs = np.array(sorted(set(i for i in used_indices if i > 0)), dtype=np.uint8)
    else:
        idxs = np.arange(1, len(pal), dtype=np.uint8)
    rgbs = np.array([pal[i] for i in idxs], dtype=np.float32)
    return idxs, rgbs


def quantize_rgb_to_pal(rgb_img: np.ndarray, alpha_mask: np.ndarray, pal_idxs: np.ndarray, pal_rgbs: np.ndarray) -> np.ndarray:
    """Map RGBA pixels (where alpha_mask True) to nearest color in pal_rgbs; 0 where transparent."""
    sh, sw = alpha_mask.shape
    out = np.zeros((sh, sw), dtype=np.uint8)
    ys, xs = np.where(alpha_mask)
    if len(ys) == 0:
        return out
    pts = rgb_img[ys, xs].astype(np.float32)  # (K, 3)
    # Weighted Euclidean distance (human perceptual RGB weights)
    diff = pts[:, None, :] - pal_rgbs[None, :, :]
    dist = (diff[:, :, 0] ** 2) * 0.30 + (diff[:, :, 1] ** 2) * 0.59 + (diff[:, :, 2] ** 2) * 0.11
    nearest = np.argmin(dist, axis=1)
    out[ys, xs] = pal_idxs[nearest]
    return out


def _trim_h(out: np.ndarray, lpad: int = 0, rpad: int = 0) -> np.ndarray:
    """Trim empty leading and trailing columns, then apply exact lpad/rpad sidebearings."""
    nz = np.where(out.max(axis=0) > 0)[0]
    if len(nz):
        core = out[:, int(nz.min()):int(nz.max()) + 1]
    else:
        core = out[:, :max(1, min(3, out.shape[1]))]
    if lpad > 0 or rpad > 0:
        core = np.pad(core, ((0, 0), (lpad, rpad)))
    return core


def _raster_1bit(fnt: ImageFont.FreeTypeFont, ch: str) -> np.ndarray:
    """Rasterize character using FreeType's true 1-bit pixel-hinted monochrome mode (fontmode='1')."""
    canvas = Image.new('1', (48, 48), 0)
    dr = ImageDraw.Draw(canvas)
    dr.fontmode = '1'
    dr.text((10, 14), ch, fill=1, font=fnt)
    return np.array(canvas, dtype=bool)


# Hand-crafted 5px-tall pixel-art uppercase Cyrillic glyphs matching Sir-Tech's SMFNT.STI (A..Z)!
# Format: tuple of strings; 5 rows = y=[2..6] (core), 6 rows = y=[1..6], 7 rows = y=[0..6] (with top diacritics).
PIXEL_ART_5X5: Dict[str, Tuple[str, ...]] = {
    'А': ('.###.', '#...#', '#####', '#...#', '#...#'),
    'Б': ('#####', '#....', '####.', '#...#', '####.'),
    'В': ('####.', '#...#', '####.', '#...#', '####.'),
    'Г': ('#####', '#....', '#....', '#....', '#....'),
    'Ґ': ('....#', '#####', '#....', '#....', '#....', '#....'),
    'Д': ('.###.', '.#.#.', '.#.#.', '#####', '#...#'),
    'Е': ('#####', '#....', '####.', '#....', '#####'),
    'Ё': ('.#.#.', '.....', '#####', '#....', '####.', '#....', '#####'),
    'Є': ('.####', '#....', '####.', '#....', '.####'),
    'Ж': ('#.#.#', '.###.', '..#..', '.###.', '#.#.#'),
    'З': ('####.', '....#', '.###.', '....#', '####.'),
    'И': ('#...#', '#..##', '#.#.#', '##..#', '#...#'),
    'Й': ('.###.', '.....', '#...#', '#..##', '#.#.#', '##..#', '#...#'),
    'І': ('###', '.#.', '.#.', '.#.', '###'),
    'Ї': ('#.#', '...', '###', '.#.', '.#.', '.#.', '###'),
    'К': ('#..#', '#.#.', '##..', '#.#.', '#..#'),
    'Л': ('.####', '.#..#', '.#..#', '.#..#', '#...#'),
    'М': ('#...#', '##.##', '#.#.#', '#...#', '#...#'),
    'Н': ('#...#', '#...#', '#####', '#...#', '#...#'),
    'О': ('.###.', '#...#', '#...#', '#...#', '.###.'),
    'П': ('#####', '#...#', '#...#', '#...#', '#...#'),
    'Р': ('####.', '#...#', '####.', '#....', '#....'),
    'С': ('.####', '#....', '#....', '#....', '.####'),
    'Т': ('#####', '..#..', '..#..', '..#..', '..#..'),
    'У': ('#...#', '#...#', '.####', '....#', '####.'),
    'Ф': ('..#..', '.###.', '#.#.#', '.###.', '..#..'),
    'Х': ('#...#', '.#.#.', '..#..', '.#.#.', '#...#'),
    'Ц': ('#..#.', '#..#.', '#..#.', '#####', '....#'),
    'Ч': ('#...#', '#...#', '.####', '....#', '....#'),
    'Ш': ('#.#.#', '#.#.#', '#.#.#', '#.#.#', '#####'),
    'Щ': ('#.#.#.', '#.#.#.', '#.#.#.', '######', '.....#'),
    'Ъ': ('##...', '.#...', '.####', '.#..#', '.####'),
    'Ы': ('#...#', '#...#', '###.#', '#.#.#', '###.#'),
    'Ь': ('#....', '#....', '####.', '#...#', '####.'),
    'Э': ('####.', '....#', '.####', '....#', '####.'),
    'Ю': ('#..##.', '#.#..#', '###..#', '#.#..#', '#..##.'),
    'Я': ('.####', '#...#', '.####', '..#.#', '#...#'),
    '«': ('.....', '.#.#.', '#.#..', '.#.#.', '.....'),
    '»': ('.....', '.#.#.', '..#.#', '.#.#.', '.....'),
    '–': ('.....', '.....', '####.', '.....', '.....'),
    '—': ('.....', '.....', '#####', '.....', '.....'),
    '…': ('.....', '.....', '.....', '.....', '#.#.#'),
    '№': ('#.#..', '###.#', '#.#..', '#.#.#', '#.#..'),
    '’': ('.#', '.#', '#.', '..', '..'),
}


def render_uk_glyph(ch: str, recipe: dict, target_h: int, baseline_y: int, cap_h: int,
                    pal: List[Tuple[int, int, int]], pal_idxs: np.ndarray, pal_rgbs: np.ndarray,
                    font_cache: dict) -> Tuple[int, int, int, int, np.ndarray]:
    """Render a single Ukrainian character into a palette-indexed (sw, sh, xo, yo, arr) glyph."""
    draw_ch = ch.upper() if recipe.get('all_caps') else ch
    mode = recipe['mode']
    lpad = recipe.get('lpad', 0)
    rpad = recipe.get('rpad', 0)
    base_shift = recipe.get('base_shift', 0)

    # ------------------------------------------------------------------
    # PATH 0: Hand-crafted 5px pixel-art bitmap glyphs (SMFNT, TINYMONOFONT)
    # Matches Sir-Tech's exact 5x5 uppercase pixel font with zero distortion!
    # ------------------------------------------------------------------
    if mode == 'pixel5x5':
        rows = PIXEL_ART_5X5.get(draw_ch, PIXEL_ART_5X5['О'])
        gh = len(rows)
        gw = len(rows[0])
        sh = target_h
        has_sh = recipe.get('sh') is not None
        fg_base = baseline_y + base_shift - (1 if has_sh else 0)
        y_start = fg_base - gh + 1
        mask = np.zeros((sh, gw), dtype=bool)
        for ri, rstr in enumerate(rows):
            ny = y_start + ri
            if ny < 0:
                ny = 0
            if 0 <= ny < sh:
                for ci, c in enumerate(rstr):
                    if c == '#':
                        mask[ny, ci] = True
        if has_sh:
            dx = recipe.get('shadow_dx', 1)
            sdy = recipe.get('shadow_dy', 1)
            out = np.zeros((sh, gw + dx), dtype=np.uint8)
            out[sdy:sh, dx:gw + dx] = np.where(mask[:sh - sdy, :], recipe['sh'], 0)
            out[:, :gw] = np.where(mask, recipe['fg'], out[:, :gw])
        else:
            out = np.where(mask, recipe['fg'], 0).astype(np.uint8)
        out = _trim_h(out, lpad=lpad, rpad=rpad)
        return out.shape[1], sh, 0, 0, out

    ttf_path = os.path.join(WIN_FONTS, recipe['ttf'])

    # ------------------------------------------------------------------
    # PATH A: True 1-bit pixel-hinted monochrome rendering (fontmode='1')
    # Gives razor-sharp, 100% flat-baseline Windows bitmap glyphs for all
    # small UI / quote / button / calligraphy fonts!
    # ------------------------------------------------------------------
    if recipe.get('mono_1bit'):
        ttf_size = recipe['ttf_size']
        cache_key = ('mono1bit', ttf_path, ttf_size)
        if cache_key not in font_cache:
            fnt = ImageFont.truetype(ttf_path, ttf_size)
            ref = _raster_1bit(fnt, 'П')
            ref_ys = np.where(ref.any(axis=1))[0]
            ref_bot = int(ref_ys.max()) if len(ref_ys) else 20
            font_cache[cache_key] = (fnt, ref_bot)
        fnt, ref_bot = font_cache[cache_key]

        raw = _raster_1bit(fnt, draw_ch)
        ys, xs = np.where(raw)
        if len(xs) == 0:
            arr = np.zeros((target_h, max(3, target_h // 3)), dtype=np.uint8)
            return arr.shape[1], target_h, 0, 0, arr

        x0, x1 = int(xs.min()), int(xs.max()) + 1
        gw = x1 - x0
        # Exact foreground baseline: for drop-shadow fonts, original baseline_y is the shadow row,
        # so foreground bottom lands on baseline_y - 1 (and shadow on baseline_y)!
        has_sh = mode in ('shadow2', 'button') or (mode == 'vgrad4' and recipe.get('shadow_idx') is not None)
        fg_base = baseline_y + base_shift - (1 if has_sh else 0)
        # Snap rare 1-bit strike outliers (e.g. 'А' in tahoma 10, 'Ю' in tahomabd 10, 'О' in verdanab 10)
        # onto the exact baseline so 100% of non-descender letters sit dead-level!
        non_desc_alpha = (
            draw_ch.isalpha()
            and draw_ch not in ('Д', 'д', 'Ц', 'ц', 'Щ', 'щ', 'р', 'у', 'ф', 'Ё', 'ё')
        )
        cur_bot = int(ys.max())
        if non_desc_alpha and abs(cur_bot - ref_bot) == 1:
            dy = fg_base - cur_bot
        else:
            dy = fg_base - ref_bot

        mask = np.zeros((target_h, gw), dtype=bool)
        # On tiny H<=8 all-caps fonts (WIZFONT*, SMFNT, TINYMONOFONT), ensure Ї/Й diacritics
        # have a visible 1px gap above the stem (row 0 = dots/breve, row 1 = blank, rows 2..fg_base = body)!
        if target_h <= 8 and draw_ch in ('Ї', 'Й') and fg_base >= 5:
            base_c = 'І' if draw_ch == 'Ї' else 'И'
            b_raw = _raster_1bit(fnt, base_c)
            bys, bxs = np.where(b_raw)
            if len(bxs):
                bx0, bx1 = int(bxs.min()), int(bxs.max()) + 1
                bw = bx1 - bx0
                # Ensure min width 3 for Ї so two dots have 1px gap between them
                gw = max(bw, 3 if draw_ch == 'Ї' else bw)
                mask = np.zeros((target_h, gw), dtype=bool)
                x_off = (gw - bw) // 2
                # Compress body cleanly into rows [2..fg_base]
                by_min, by_max = int(bys.min()), int(bys.max())
                b_span = max(1, by_max - by_min)
                t_span = max(1, fg_base - 2)
                for py, px in zip(bys, bxs):
                    ny = 2 + int(round((int(py) - by_min) * t_span / b_span))
                    mask[ny, x_off + int(px) - bx0] = True
                if draw_ch == 'Ї':
                    mask[0, 0] = True
                    mask[0, gw - 1] = True
                else:  # Й breve centered on row 0
                    mid = gw // 2
                    for dx_b in range(max(0, mid - 1), min(gw, mid + 2)):
                        mask[0, dx_b] = True
        else:
            for py, px in zip(ys, xs):
                ny = int(py) + dy
                nx = int(px) - x0
                # Keep tall diacritics (Ї, Й) visible on row 0 without EVER shifting the letter's baseline!
                if ny < 0:
                    ny = 0
                if 0 <= ny < target_h:
                    mask[ny, nx] = True

        sh = target_h
        if mode == 'mono1':
            out = np.where(mask, recipe['fg'], 0).astype(np.uint8)
            out = _trim_h(out, lpad=lpad, rpad=rpad)
            return out.shape[1], sh, 0, 0, out

        elif mode == 'shadow2':
            dx = recipe.get('shadow_dx', 1)
            sdy = recipe.get('shadow_dy', 1)
            out = np.zeros((sh, gw + dx), dtype=np.uint8)
            out[sdy:sh, dx:gw + dx] = np.where(mask[:sh - sdy, :], recipe['sh'], 0)
            out[:, :gw] = np.where(mask, recipe['fg'], out[:, :gw])
            out = _trim_h(out, lpad=lpad, rpad=rpad)
            return out.shape[1], sh, 0, 0, out

        elif mode == 'button':
            out = np.zeros((sh, gw + 1), dtype=np.uint8)
            out[1:sh, 1:gw + 1] = np.where(mask[:sh - 1, :], recipe['sh'], 0)
            y_top = max(0, fg_base - cap_h + 2)
            span = max(1, fg_base - y_top)
            for y in range(sh):
                t = min(1.0, max(0.0, (y - y_top) / span))
                c = recipe['hi'] if t < 0.32 else (recipe['mid'] if t < 0.68 else recipe['body'])
                out[y, :gw] = np.where(mask[y], c, out[y, :gw])
            out = _trim_h(out, lpad=lpad, rpad=rpad)
            return out.shape[1], sh, 0, 0, out

        elif mode == 'vgrad4':
            levels = recipe['levels']
            sh_idx = recipe.get('shadow_idx')
            extra_w = 1 if sh_idx is not None else 0
            out = np.zeros((sh, gw + extra_w), dtype=np.uint8)
            if sh_idx is not None:
                out[1:sh, 1:gw + 1] = np.where(mask[:sh - 1, :], sh_idx, 0)
            y_top = max(0, fg_base - cap_h + 1)
            span = max(1, fg_base - y_top)
            for y in range(sh):
                t = min(1.0, max(0.0, (y - y_top) / span))
                c = levels[3] if t < 0.22 else (levels[2] if t < 0.50 else (levels[1] if t < 0.78 else levels[0]))
                out[y, :gw] = np.where(mask[y], c, out[y, :gw])
            out = _trim_h(out, lpad=lpad, rpad=rpad)
            return out.shape[1], sh, 0, 0, out

    # ------------------------------------------------------------------
    # PATH B: 4x supersampled antialiased / shaded rendering (ramp4, aa_pal)
    # ------------------------------------------------------------------
    scale_adj = recipe.get('scale_adj', 1.0)
    width_scale = recipe.get('width_scale', 1.0)
    eff_cap_h = max(4.0, (cap_h - (1.0 if mode in ('shadow2', 'button') and cap_h <= 11 else 0.0)) * scale_adj)

    ss = 4 if mode in ('aa_pal', 'ramp4') else 1
    cache_key = (ttf_path, round(eff_cap_h, 2), ss)
    if cache_key not in font_cache:
        fnt = fit_ttf_size(ttf_path, eff_cap_h, ss=ss)
        # Measure actual rendered bottom of 'П' for exact baseline alignment!
        pb = fnt.getbbox('П')
        font_cache[cache_key] = (fnt, pb[3])
    fnt, ref_base = font_cache[cache_key]

    pad = 12 * ss
    bbox = fnt.getbbox(draw_ch)
    if bbox is None:
        arr = np.zeros((target_h, max(3, target_h // 3)), dtype=np.uint8)
        return arr.shape[1], target_h, 0, 0, arr

    gw_ss = max(1, bbox[2] - bbox[0])
    gh_ss = max(1, bbox[3] - bbox[1])
    cw = gw_ss + pad * 2
    ch_h = max(target_h * ss, gh_ss + pad * 2) + pad

    img_g = Image.new('L', (cw, ch_h), 0)
    dr = ImageDraw.Draw(img_g)
    fg_base_target = baseline_y + base_shift - (1 if mode in ('shadow2', 'button') and target_h <= 14 else 0)
    draw_x = pad - bbox[0]
    # Note: ref_base is exclusive bottom in Pillow, so add +1*ss to land inclusive bottom cleanly on fg_base_target!
    draw_y = int(round((fg_base_target + 1) * ss - ref_base))
    if draw_y + bbox[1] < 0:
        draw_y = -bbox[1]
    dr.text((draw_x, draw_y), draw_ch, fill=255, font=fnt)

    g_arr = np.array(img_g, dtype=np.uint8)
    if ss > 1:
        if g_arr.shape[0] < target_h * ss:
            g_arr = np.pad(g_arr, ((0, target_h * ss - g_arr.shape[0]), (0, 0)))
        else:
            g_arr = g_arr[:target_h * ss, :]
        nz_x = np.where(g_arr.max(axis=0) > 8)[0]
        if len(nz_x) == 0:
            arr = np.zeros((target_h, max(3, target_h // 3)), dtype=np.uint8)
            return arr.shape[1], target_h, 0, 0, arr
        x0 = max(0, (int(nz_x.min()) // ss) * ss)
        x1 = min(g_arr.shape[1], ((int(nz_x.max()) // ss) + 1) * ss)
        crop = Image.fromarray(g_arr[:, x0:x1])
        sw_raw = (x1 - x0) / ss
        sw = max(2, int(round(sw_raw * width_scale)))
        resample = Image.Resampling.LANCZOS if abs(width_scale - 1.0) > 0.01 else Image.Resampling.BOX
        gray = np.array(crop.resize((sw, target_h), resample), dtype=np.uint8)
    else:
        if g_arr.shape[0] < target_h:
            g_arr = np.pad(g_arr, ((0, target_h - g_arr.shape[0]), (0, 0)))
        else:
            g_arr = g_arr[:target_h, :]
        nz_x = np.where(g_arr.max(axis=0) > 20)[0]
        if len(nz_x) == 0:
            arr = np.zeros((target_h, max(3, target_h // 3)), dtype=np.uint8)
            return arr.shape[1], target_h, 0, 0, arr
        x0 = max(0, int(nz_x.min()))
        x1 = min(g_arr.shape[1], int(nz_x.max()) + 1)
        gray = g_arr[:, x0:x1]

    sh, sw = gray.shape

    if mode == 'mono1':
        mask = gray >= recipe.get('thresh', 115)
        out = np.where(mask, recipe['fg'], 0).astype(np.uint8)
        out = _trim_h(out, lpad=lpad, rpad=rpad)
        return out.shape[1], sh, 0, 0, out

    elif mode == 'shadow2':
        dx = recipe.get('shadow_dx', 1)
        dy = recipe.get('shadow_dy', 1)
        mask = gray >= recipe.get('thresh', 115)
        out = np.zeros((sh, sw + dx), dtype=np.uint8)
        out[dy:sh, dx:sw + dx] = np.where(mask[:sh - dy, :], recipe['sh'], 0)
        out[:, :sw] = np.where(mask, recipe['fg'], out[:, :sw])
        out = _trim_h(out, lpad=lpad, rpad=rpad)
        return out.shape[1], sh, 0, 0, out

    elif mode == 'vgrad4':
        levels = recipe['levels']
        mask = gray >= recipe.get('thresh', 88)
        sh_idx = recipe.get('shadow_idx')
        extra_w = 1 if sh_idx is not None else 0
        out = np.zeros((sh, sw + extra_w), dtype=np.uint8)
        if sh_idx is not None:
            out[1:sh, 1:sw + 1] = np.where(mask[:sh - 1, :], sh_idx, 0)
        y_top = max(0, baseline_y - cap_h + 1)
        span = max(1, baseline_y - y_top)
        for y in range(sh):
            t = min(1.0, max(0.0, (y - y_top) / span))
            c = levels[3] if t < 0.22 else (levels[2] if t < 0.50 else (levels[1] if t < 0.78 else levels[0]))
            out[y, :sw] = np.where(mask[y], c, out[y, :sw])
        out = _trim_h(out, lpad=lpad, rpad=rpad)
        return out.shape[1], sh, 0, 0, out

    elif mode == 'button':
        mask = gray >= recipe.get('thresh', 110)
        out = np.zeros((sh, sw + 1), dtype=np.uint8)
        out[1:sh, 1:sw + 1] = np.where(mask[:sh - 1, :], recipe['sh'], 0)
        ys = np.where(mask)[0]
        y_min = int(ys.min()) if len(ys) else 0
        y_max = int(ys.max()) if len(ys) else sh - 1
        span = max(1, y_max - y_min)
        for y in range(sh):
            t = (y - y_min) / span
            c = recipe['hi'] if t < 0.30 else (recipe['mid'] if t < 0.65 else recipe['body'])
            out[y, :sw] = np.where(mask[y], c, out[y, :sw])
        out = _trim_h(out, lpad=lpad, rpad=rpad)
        return out.shape[1], sh, 0, 0, out

    elif mode == 'ramp4':
        levels = recipe['levels']
        sh_idx = recipe.get('shadow_idx')
        t3, t2, t1, t0 = recipe.get('ramp_t', (195, 135, 80, 45))
        extra_w = 1 if sh_idx is not None else 0
        out = np.zeros((sh, sw + extra_w), dtype=np.uint8)
        if sh_idx is not None:
            sh_mask = gray >= 90
            out[1:sh, 1:sw + 1] = np.where(sh_mask[:sh - 1, :], sh_idx, 0)
        for y in range(sh):
            for x in range(sw):
                v = int(gray[y, x])
                if v >= t3:
                    out[y, x] = levels[3]
                elif v >= t2:
                    out[y, x] = levels[2]
                elif v >= t1:
                    out[y, x] = levels[1]
                elif v >= t0:
                    if out[y, x] == 0:
                        out[y, x] = levels[0]
        out = _trim_h(out, lpad=lpad, rpad=rpad)
        return out.shape[1], sh, 0, 0, out

    elif mode == 'aa_pal':
        style = recipe.get('style', 'shadow')
        fg = np.array(recipe['fg_rgb'], dtype=np.float32)
        sh_c = np.array(recipe['sh_rgb'], dtype=np.float32)
        alpha = gray.astype(np.float32) / 255.0

        pad_r = 2 if target_h >= 20 else 1
        a_pad = np.pad(alpha, ((0, 0), (0, pad_r)))
        sh2, sw2 = a_pad.shape
        rgb = np.zeros((sh2, sw2, 3), dtype=np.float32)
        vis = np.zeros((sh2, sw2), dtype=bool)

        if style == 'emboss':
            sh_a = np.zeros_like(a_pad)
            sh_a[2:, 2:] = a_pad[:-2, :-2]
            hi_a = np.zeros_like(a_pad)
            hi_a[:-1, :-1] = a_pad[1:, 1:]
            grad_y = np.linspace(1.06, 0.78, sh2)[:, None, None]
            base_rgb = np.clip(fg[None, None, :] * grad_y, 0, 255)
            rgb = sh_c[None, None, :] * (1.0 - a_pad[:, :, None]) + base_rgb * a_pad[:, :, None]
            bevel = (a_pad - hi_a) * 45.0
            rgb = np.clip(rgb + bevel[:, :, None], 0, 255)
            vis = (a_pad > 0.22) | (sh_a > 0.35)
        elif style == 'engrave':
            hi_a = np.zeros_like(a_pad)
            hi_a[1:, 1:] = a_pad[:-1, :-1]
            dark_inner = fg * 0.58
            rgb = sh_c[None, None, :] * (1.0 - a_pad[:, :, None]) + dark_inner[None, None, :] * a_pad[:, :, None]
            vis = (a_pad > 0.22) | (hi_a > 0.35)
        elif style == 'ink':
            rgb = sh_c[None, None, :] * (1.0 - a_pad[:, :, None]) + fg[None, None, :] * a_pad[:, :, None]
            vis = a_pad > 0.20
        elif style == 'gold':
            sh_a = np.zeros_like(a_pad)
            sh_a[1:, 1:] = a_pad[:-1, :-1]
            grad_y = np.linspace(1.12, 0.62, sh2)[:, None, None]
            gold_rgb = np.clip(fg[None, None, :] * grad_y, 0, 255)
            rgb = sh_c[None, None, :] * (1.0 - a_pad[:, :, None]) + gold_rgb * a_pad[:, :, None]
            vis = (a_pad > 0.20) | (sh_a > 0.35)
        else:  # 'shadow'
            sh_a = np.zeros_like(a_pad)
            sh_a[1:, 1:] = a_pad[:-1, :-1]
            rgb = sh_c[None, None, :] * (1.0 - a_pad[:, :, None]) + fg[None, None, :] * a_pad[:, :, None]
            vis = (a_pad > 0.22) | (sh_a > 0.38)

        out = quantize_rgb_to_pal(rgb, vis, pal_idxs, pal_rgbs)
        out = _trim_h(out, lpad=lpad, rpad=rpad)
        return out.shape[1], sh2, 0, 0, out

    raise ValueError(f"Unknown mode: {mode}")


def build_uk_sti_font(orig_raw: bytes, font_filename: str) -> bytes:
    """Take original Wiz8 font .STI bytes and return extended .STI bytes with Ukrainian glyphs at 154..234."""
    base_name = os.path.basename(font_filename).upper()
    hdr, pal, glyphs = decode_sti_font(orig_raw)
    target_h, cap_top, baseline_y, cap_h = measure_orig_metrics(glyphs)

    # Determine recipe (or smart fallback for secondary/unused fonts)
    if base_name in FONT_RECIPES:
        recipe = FONT_RECIPES[base_name]
    else:
        # Auto-fallback: use palette colors actually used in original ASCII glyphs
        used = set()
        for g in glyphs[:26]:
            used.update(int(x) for x in np.unique(g[4]) if x != 0)
        brightest = max(used, key=lambda i: sum(pal[i])) if used else 1
        darkest = min(used, key=lambda i: sum(pal[i])) if used else 1
        if len(used) <= 2:
            recipe = dict(ttf='tahoma.ttf', mode='shadow2' if len(used) == 2 else 'mono1',
                          fg=brightest, sh=darkest, shadow_dx=1, shadow_dy=1, thresh=115, scale_adj=1.0)
        else:
            recipe = dict(ttf='pala.ttf', mode='aa_pal', style='shadow',
                          fg_rgb=pal[brightest], sh_rgb=pal[darkest], scale_adj=1.04)

    # Collect actually used palette indices from original ASCII glyphs for authentic quantization!
    used_indices = set()
    for g in glyphs[:min(62, len(glyphs))]:
        used_indices.update(int(x) for x in np.unique(g[4]) if x != 0)
    pal_idxs, pal_rgbs = build_palette_lut(pal, list(used_indices) if len(used_indices) >= 8 else None)

    # Build extended glyph list:
    # 0..153: preserve original glyphs (pad with 1x1 transparent if orig had < 154 glyphs, e.g. 93)
    new_glyphs = list(glyphs[:UK_SLOT_START])
    stub = (1, target_h, 0, 0, np.zeros((target_h, 1), dtype=np.uint8))
    while len(new_glyphs) < UK_SLOT_START:
        new_glyphs.append(stub)

    font_cache = {}
    for uch, _cp1251 in UK_GLYPH_ENTRIES:
        g = render_uk_glyph(uch, recipe, target_h, baseline_y, cap_h, pal, pal_idxs, pal_rgbs, font_cache)
        new_glyphs.append(g)

    assert len(new_glyphs) == UK_SLOT_START + len(UK_GLYPH_ENTRIES)
    return encode_sti_font(hdr, pal, new_glyphs)


def render_uk_preview_sheet(sti_dict: Dict[str, bytes], out_png: str):
    """Render a visual QA sheet of Ukrainian text using our actual encoded .STI fonts."""
    from encoding import encode_game_u16, UK_GLYPH_ENTRIES, UK_SLOT_START
    # Build lookup: game_u16_char -> glyph_index (matching patched Wiz8.exe!)
    ascii_order = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$%^&*()-_+=|\\{}[]:;\"'<>,.?/ "
    char_to_idx = {ch: i for i, ch in enumerate(ascii_order)}
    for i, (_uch, cp_b) in enumerate(UK_GLYPH_ENTRIES):
        char_to_idx[chr(cp_b)] = UK_SLOT_START + i

    sample_uk = "Вітаємо у Wizardry 8! Їжак, ґанок, єдність, щит і меч — 123"
    sample_game = encode_game_u16(sample_uk)

    keys = sorted(sti_dict.keys())
    row_h = 38
    canvas = Image.new('RGB', (1350, row_h * len(keys) + 20), (30, 30, 40))
    draw = ImageDraw.Draw(canvas)

    for r_i, fk in enumerate(keys):
        _, pal, glyphs = decode_sti_font(sti_dict[fk])
        y0 = 10 + r_i * row_h
        draw.text((8, y0 + 10), f"{os.path.basename(fk)} (H={glyphs[0][1]})", fill=(180, 210, 255))
        x = 300
        for gc in sample_game:
            gi = char_to_idx.get(gc, 92)
            if gi >= len(glyphs):
                gi = 92
            sw, sh, xo, yo, arr = glyphs[gi]
            if x + sw < canvas.width - 10:
                # Blit non-zero pixels
                ys, xs = np.where(arr > 0)
                for py, px in zip(ys, xs):
                    canvas.putpixel((x + int(px), y0 + 4 + int(py)), pal[int(arr[py, px])])
            x += sw
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    canvas.save(out_png)


if __name__ == '__main__':
    import sys
    sys.path.insert(0, os.path.dirname(__file__))
    from slf import Wiz8Vfs

    game_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
    vfs = Wiz8Vfs(game_dir)
    out_dir = os.path.join(game_dir, 'uk_loc', 'data', 'fonts')
    os.makedirs(out_dir, exist_ok=True)

    font_keys = [
        k for k in vfs.keys()
        if k.endswith('.STI') and not os.path.basename(k).upper().startswith('PALETTE')
        and ('FONT' in k or k.startswith('FONTS\\'))
        and 'MONSTERDAMAGE_FONT' not in k
    ]
    built = {}
    for fk in font_keys:
        orig_raw = vfs.read(fk)
        uk_raw = build_uk_sti_font(orig_raw, fk)
        # Verify round-trip decode!
        _, _, gs = decode_sti_font(uk_raw)
        assert len(gs) == UK_SLOT_START + len(UK_GLYPH_ENTRIES)
        built[fk] = uk_raw
        out_path = os.path.join(out_dir, fk)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, 'wb') as f:
            f.write(uk_raw)
        print(f"  Built {fk:42s} ({len(orig_raw):6d} -> {len(uk_raw):6d} B, {len(gs)} glyphs)")

    preview_png = os.path.join(out_dir, 'uk_fonts_preview.png')
    render_uk_preview_sheet(built, preview_png)
    print(f"Generated {len(built)} Ukrainian .STI fonts! Preview: {preview_png}")
