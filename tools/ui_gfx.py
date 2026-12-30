# -*- coding: utf-8 -*-
"""
Localize Wizardry 8 baked-text UI .STI graphics into Ukrainian:
  - OPTIONS\INTROTEXT_NORMAL.STI      (6 main menu buttons, 346x44)
  - OPTIONS\INTROTEXT_HIGHLIGHT.STI   (6 main menu buttons, 346x44, glowing hover)
  - OPTIONS\INTROTEXT_DEPRESSED.STI   (6 main menu buttons, 346x44, pressed +1,+1)
  - OPTIONS\INTROTEXT_UNAVAILABLE.STI (6 main menu buttons, 346x44, disabled dark)
  - OPTIONS\OPTIONS_BUTTONS.STI       (26 options/pause menu buttons)
  - OPTIONS\SAVE_LOAD_BUTTONS.STI     (12 save/load dialog buttons)

Uses clean background crops from OPTIONS\INTRO_BG.STI (for INTROTEXT_*) and clean
frame/stone background reconstruction (for OPTIONS_BUTTONS / SAVE_LOAD_BUTTONS),
then renders Ukrainian lettering matched to the original medieval serif look,
quantized cleanly back into each .STI file's exact 256-color palette & ETRLE format!
"""

import os
import struct
import sys
from typing import List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
from slf import Wiz8Vfs
from sti_font import decode_sti_font, encode_sti_font, build_palette_lut, quantize_rgb_to_pal

WIN_FONTS = r"C:\Windows\Fonts"


def decode_rgb16_sti(raw: bytes) -> np.ndarray:
    """Decode 16-bit RGB565 STCI (flags=0x04) into (H, W, 3) uint8 RGB array."""
    _, _, _, flags, h, w = struct.unpack('<IIIIHH', raw[4:24])
    assert flags & 0x04, f"Not RGB16 STI (flags=0x{flags:x})"
    data = np.frombuffer(raw[64 : 64 + w * h * 2], dtype='<u2').reshape((h, w))
    r = ((data >> 11) & 0x1F) * 255 // 31
    g = ((data >> 5) & 0x3F) * 255 // 63
    b = (data & 0x1F) * 255 // 31
    return np.stack([r, g, b], axis=-1).astype(np.uint8)


def find_slice_in_bg(bg_rgb: np.ndarray, frame_rgb: np.ndarray) -> Tuple[int, int]:
    """Locate exact (x, y) position of a 346x44 INTROTEXT slice inside 640x480 INTRO_BG using edge strips."""
    fh, fw, _ = frame_rgb.shape
    bh, bw, _ = bg_rgb.shape
    # Use the clean left & right 30px edges (which have no text!) for fast exact correlation
    left_tpl = frame_rgb[:, :28, :].astype(np.int32)
    right_tpl = frame_rgb[:, -28:, :].astype(np.int32)
    bg_i = bg_rgb.astype(np.int32)

    best_err = 1e18
    best_xy = (0, 0)
    # Coarse search step 4, then refine +-4
    for y in range(0, bh - fh + 1, 4):
        for x in range(0, bw - fw + 1, 4):
            err = int(np.abs(bg_i[y:y+fh, x:x+28] - left_tpl).sum()) + int(np.abs(bg_i[y:y+fh, x+fw-28:x+fw] - right_tpl).sum())
            if err < best_err:
                best_err = err
                best_xy = (x, y)
    bx, by = best_xy
    for y in range(max(0, by - 4), min(bh - fh + 1, by + 5)):
        for x in range(max(0, bx - 4), min(bw - fw + 1, bx + 5)):
            err = int(np.abs(bg_i[y:y+fh, x:x+28] - left_tpl).sum()) + int(np.abs(bg_i[y:y+fh, x+fw-28:x+fw] - right_tpl).sum())
            if err < best_err:
                best_err = err
                best_xy = (x, y)
    return best_xy


def render_centered_text_rgba(w: int, h: int, text: str, ttf_name: str, max_px_h: int, max_px_w: int,
                              fill_rgb: Tuple[int, int, int], outline_rgb: Tuple[int, int, int],
                              glow_rgb: Tuple[int, int, int] = None, glow_radius: float = 0.0,
                              outline_px: int = 2, offset_xy: Tuple[int, int] = (0, 0)) -> Image.Image:
    """Render crisp, high-craft medieval serif text with outline and optional luminous glow."""
    ttf_path = os.path.join(WIN_FONTS, ttf_name)
    # Pick largest font size that fits within (max_px_w, max_px_h)
    best_font = ImageFont.truetype(ttf_path, 12)
    for sz in range(max_px_h + 12, 9, -1):
        fnt = ImageFont.truetype(ttf_path, sz)
        bb = fnt.getbbox(text)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        if tw <= max_px_w and th <= max_px_h:
            best_font = fnt
            break

    bb = best_font.getbbox(text)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    tx = (w - tw) // 2 - bb[0] + offset_xy[0]
    ty = (h - th) // 2 - bb[1] + offset_xy[1]

    layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))

    # Optional luminous glow (for HIGHLIGHT / DEPRESSED states)
    if glow_rgb is not None and glow_radius > 0:
        gl = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        gdr = ImageDraw.Draw(gl)
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                gdr.text((tx + dx, ty + dy), text, fill=(*glow_rgb, 175), font=best_font)
        gl = gl.filter(ImageFilter.GaussianBlur(radius=glow_radius))
        layer = Image.alpha_composite(layer, gl)

    # Crisp outline + drop shadow
    od = ImageDraw.Draw(layer)
    if outline_px > 0:
        for dx in range(-outline_px, outline_px + 1):
            for dy in range(-outline_px, outline_px + 1):
                if dx == 0 and dy == 0:
                    continue
                if dx * dx + dy * dy <= outline_px * outline_px + 1:
                    od.text((tx + dx, ty + dy), text, fill=(*outline_rgb, 255), font=best_font)
        # Extra 1px bottom-right shadow
        od.text((tx + outline_px, ty + outline_px), text, fill=(*outline_rgb, 220), font=best_font)

    # Main letter fill
    od.text((tx, ty), text, fill=(*fill_rgb, 255), font=best_font)
    return layer


def localize_intro_buttons(vfs: Wiz8Vfs, out_dir: str):
    bg_rgb = decode_rgb16_sti(vfs.read('OPTIONS\\INTRO_BG.STI'))
    labels = [
        "ВСТУП",
        "НОВА ГРА",
        "ЗАВАНТАЖИТИ",
        "ТИТРИ",
        "НАЛАШТУВАННЯ",
        "ВИХІД",
    ]

    # Locate exact (x, y) slices from INTROTEXT_NORMAL.STI
    _, norm_pal, norm_glyphs = decode_sti_font(vfs.read('OPTIONS\\INTROTEXT_NORMAL.STI'))
    pal_arr = np.array(norm_pal, dtype=np.uint8)
    slice_coords = []
    for idx, (sw, sh, xo, yo, arr) in enumerate(norm_glyphs):
        rgb = pal_arr[arr]
        xy = find_slice_in_bg(bg_rgb, rgb)
        slice_coords.append(xy)
        print(f"  INTROTEXT slice #{idx} ({labels[idx]}): bg offset = {xy}")

    states = {
        'OPTIONS\\INTROTEXT_NORMAL.STI': dict(
            fill=(248, 248, 244), outline=(12, 12, 14), glow=None, glow_r=0.0, off=(0, 0)
        ),
        'OPTIONS\\INTROTEXT_HIGHLIGHT.STI': dict(
            fill=(255, 255, 252), outline=(18, 20, 26), glow=(215, 230, 255), glow_r=3.2, off=(0, 0)
        ),
        'OPTIONS\\INTROTEXT_DEPRESSED.STI': dict(
            fill=(250, 252, 255), outline=(16, 18, 24), glow=(200, 220, 255), glow_r=2.8, off=(1, 1)
        ),
        'OPTIONS\\INTROTEXT_UNAVAILABLE.STI': dict(
            fill=(30, 30, 32), outline=(120, 120, 118), glow=None, glow_r=0.0, off=(0, 0)
        ),
    }

    preview_rows = []
    for sti_key, st in states.items():
        orig_raw = vfs.read(sti_key)
        hdr, pal, glyphs = decode_sti_font(orig_raw)
        pal_idxs, pal_rgbs = build_palette_lut(pal)
        new_glyphs = []
        row_imgs = []
        for idx, (sw, sh, xo, yo, orig_arr) in enumerate(glyphs):
            bx, by = slice_coords[idx]
            clean_bg = Image.fromarray(bg_rgb[by:by+sh, bx:bx+sw]).convert('RGBA')
            txt_layer = render_centered_text_rgba(
                sw, sh, labels[idx], 'constanb.ttf',
                max_px_h=26, max_px_w=sw - 34,
                fill_rgb=st['fill'], outline_rgb=st['outline'],
                glow_rgb=st['glow'], glow_radius=st['glow_r'],
                outline_px=2, offset_xy=st['off']
            )
            comp = Image.alpha_composite(clean_bg, txt_layer).convert('RGB')
            comp_arr = np.array(comp, dtype=np.uint8)
            vis = np.ones((sh, sw), dtype=bool)
            q = quantize_rgb_to_pal(comp_arr, vis, pal_idxs, pal_rgbs)
            new_glyphs.append((sw, sh, xo, yo, q))
            if idx < 3:
                row_imgs.append(Image.fromarray(np.array(pal, dtype=np.uint8)[q]))
        packed = encode_sti_font(hdr, pal, new_glyphs)
        out_path = os.path.join(out_dir, sti_key)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, 'wb') as f:
            f.write(packed)
        print(f"  Wrote {sti_key} ({len(packed):,} B)")
        preview_rows.append((os.path.basename(sti_key), row_imgs))

    # Save visual preview
    prev = Image.new('RGB', (346 * 3 + 40, 68 * len(preview_rows) + 20), (20, 20, 28))
    dr = ImageDraw.Draw(prev)
    for r, (name, imgs) in enumerate(preview_rows):
        y = 10 + r * 68
        dr.text((8, y), name, fill=(190, 220, 255))
        for c, im in enumerate(imgs):
            prev.paste(im, (8 + c * 354, y + 16))
    prev.save(os.path.join(out_dir, 'previews', 'uk_introtext_preview.png'))


def clean_framed_button_bg(orig_rgb: np.ndarray, border_x: int, border_y: int, stone_tile: bool = False) -> Image.Image:
    """Erase original text inside a framed button while keeping the exact border + interior texture."""
    sh, sw, _ = orig_rgb.shape
    cleaned = orig_rgb.copy()
    if not stone_tile:
        # Flat/gradient dark interior: copy clean vertical column right inside the left/right border!
        ref_col_l = orig_rgb[border_y:sh-border_y, border_x + 4, :]
        ref_col_r = orig_rgb[border_y:sh-border_y, sw - border_x - 5, :]
        ref_col = ((ref_col_l.astype(np.int32) + ref_col_r.astype(np.int32)) // 2).astype(np.uint8)
        cleaned[border_y:sh-border_y, border_x:sw-border_x, :] = ref_col[:, None, :]
    else:
        # Dark stone button (250x37): sample clean stone from left 42px and right 42px strips!
        strip_l = orig_rgb[border_y:sh-border_y, border_x : border_x + 36, :]
        strip_r = orig_rgb[border_y:sh-border_y, sw - border_x - 36 : sw - border_x, :]
        tile = np.concatenate([strip_l, strip_r[:, ::-1, :]], axis=1)
        inner_w = sw - 2 * border_x
        reps = (inner_w + tile.shape[1] - 1) // tile.shape[1]
        tiled = np.tile(tile, (1, reps, 1))[:, :inner_w, :]
        cleaned[border_y:sh-border_y, border_x:sw-border_x, :] = tiled
    return Image.fromarray(cleaned).convert('RGBA')


def localize_options_and_saveload_buttons(vfs: Wiz8Vfs, out_dir: str):
    # Style palette matching Wizardry 8 Options buttons:
    # state 0 (normal): warm copper-gold text
    # state 1 (hover):  bright ivory-gold with subtle glow
    # state 2 (active/pressed): bright ivory-gold with crisp glow
    # state 3 (disabled): dark charcoal text with faint bevel
    btn_styles = {
        'normal':   dict(fill=(212, 152, 92),  outline=(12, 8, 5),   glow=None,           glow_r=0.0, off=(0, 0)),
        'hover':    dict(fill=(242, 234, 194), outline=(14, 12, 8),  glow=(210, 195, 130), glow_r=1.8, off=(0, 0)),
        'active':   dict(fill=(248, 242, 206), outline=(14, 12, 8),  glow=(225, 215, 160), glow_r=2.0, off=(0, 0)),
        'disabled': dict(fill=(22, 22, 20),    outline=(58, 56, 52), glow=None,           glow_r=0.0, off=(0, 0)),
    }

    # 1. OPTIONS\OPTIONS_BUTTONS.STI (26 frames)
    opt_spec = [
        # 0..11: 231x24 small tab buttons (flat dark interior)
        ("ЗАГАЛЬНІ",    'normal',   False), ("ЗАГАЛЬНІ",    'hover', False), ("ЗАГАЛЬНІ",    'active', False),
        ("ЗВУК",        'normal',   False), ("ЗВУК",        'hover', False), ("ЗВУК",        'active', False),
        ("ВІДЕО",       'normal',   False), ("ВІДЕО",       'hover', False), ("ВІДЕО",       'active', False),
        ("КЕРУВАННЯ",   'normal',   False), ("КЕРУВАННЯ",   'hover', False), ("КЕРУВАННЯ",   'active', False),
        # 12..25: 250x37 large stone buttons
        ("ЗАВАНТАЖИТИ", 'normal',   True),  ("ЗАВАНТАЖИТИ", 'hover', True),  ("ЗАВАНТАЖИТИ", 'active', True),
        ("ЗБЕРЕГТИ",    'normal',   True),  ("ЗБЕРЕГТИ",    'hover', True),  ("ЗБЕРЕГТИ",    'active', True),
        ("ВИЙТИ",       'normal',   True),  ("ВИЙТИ",       'hover', True),  ("ВИЙТИ",       'active', True),
        ("НАЗАД",       'normal',   True),  ("НАЗАД",       'hover', True),  ("НАЗАД",       'active', True),
        ("ЗБЕРЕГТИ",    'disabled', True),
        ("ЗАВАНТАЖИТИ", 'disabled', True),
    ]

    # 2. OPTIONS\SAVE_LOAD_BUTTONS.STI (12 frames, 114x26)
    sl_spec = [
        ("ЗБЕРЕГТИ",  'normal', False), ("ЗБЕРЕГТИ",  'hover', False), ("ЗБЕРЕГТИ",  'active', False),
        ("ЗАВАНТАЖ.", 'normal', False), ("ЗАВАНТАЖ.", 'hover', False), ("ЗАВАНТАЖ.", 'active', False),
        ("ВИДАЛИТИ",  'normal', False), ("ВИДАЛИТИ",  'hover', False), ("ВИДАЛИТИ",  'active', False),
        ("СКАСУВАТИ", 'normal', False), ("СКАСУВАТИ", 'hover', False), ("СКАСУВАТИ", 'active', False),
    ]

    for sti_key, spec, prev_name in [
        ('OPTIONS\\OPTIONS_BUTTONS.STI', opt_spec, 'uk_opt_buttons_preview.png'),
        ('OPTIONS\\SAVE_LOAD_BUTTONS.STI', sl_spec, 'uk_saveload_buttons_preview.png'),
    ]:
        raw = vfs.read(sti_key)
        hdr, pal, glyphs = decode_sti_font(raw)
        assert len(glyphs) == len(spec), f"{sti_key}: expected {len(spec)} frames, got {len(glyphs)}"
        pal_arr = np.array(pal, dtype=np.uint8)
        pal_idxs, pal_rgbs = build_palette_lut(pal)
        new_glyphs = []
        prev_imgs = []
        for idx, ((sw, sh, xo, yo, orig_arr), (label, st_name, is_stone)) in enumerate(zip(glyphs, spec)):
            orig_rgb = pal_arr[orig_arr]
            bx = 5 if not is_stone else 7
            by = 4 if not is_stone else 5
            clean_bg = clean_framed_button_bg(orig_rgb, bx, by, stone_tile=is_stone)
            st = btn_styles[st_name]
            max_h = 16 if sh <= 26 else 20
            max_w = sw - (14 if sw <= 120 else 28)
            txt = render_centered_text_rgba(
                sw, sh, label, 'constanb.ttf',
                max_px_h=max_h, max_px_w=max_w,
                fill_rgb=st['fill'], outline_rgb=st['outline'],
                glow_rgb=st['glow'], glow_radius=st['glow_r'],
                outline_px=1, offset_xy=st['off']
            )
            comp = Image.alpha_composite(clean_bg, txt).convert('RGB')
            comp_arr = np.array(comp, dtype=np.uint8)
            vis = orig_arr != 0  # preserve exact transparency mask!
            q = quantize_rgb_to_pal(comp_arr, vis, pal_idxs, pal_rgbs)
            new_glyphs.append((sw, sh, xo, yo, q))
            prev_imgs.append(Image.fromarray(pal_arr[q]))

        packed = encode_sti_font(hdr, pal, new_glyphs)
        out_path = os.path.join(out_dir, sti_key)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, 'wb') as f:
            f.write(packed)
        print(f"  Wrote {sti_key} ({len(packed):,} B)")

        # Save preview sheet
        cols = 3
        rows = (len(prev_imgs) + cols - 1) // cols
        cw = max(im.width for im in prev_imgs) + 16
        ch = max(im.height for im in prev_imgs) + 12
        sheet = Image.new('RGB', (cw * cols + 16, ch * rows + 16), (20, 20, 28))
        for i, im in enumerate(prev_imgs):
            r, c = divmod(i, cols)
            sheet.paste(im, (8 + c * cw, 8 + r * ch))
        sheet.save(os.path.join(out_dir, 'previews', prev_name))


if __name__ == '__main__':
    game_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
    vfs = Wiz8Vfs(game_dir)
    out_dir = os.path.join(game_dir, 'uk_loc', 'data', 'ui_gfx')
    os.makedirs(os.path.join(out_dir, 'previews'), exist_ok=True)
    print("Localizing Main Menu INTROTEXT_*.STI...")
    localize_intro_buttons(vfs, out_dir)
    print("Localizing OPTIONS_BUTTONS.STI & SAVE_LOAD_BUTTONS.STI...")
    localize_options_and_saveload_buttons(vfs, out_dir)
    print("UI graphics localization complete!")
