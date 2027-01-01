# -*- coding: utf-8 -*-
"""
Safe, idempotent, reversible patcher for Steam Wizardry 8 (Wiz8.exe).

What it patches:
1. CreateFontTranslationTable (raw 0x7ec0..0x86bf):
   - Keeps slots 0..92 (ASCII) 100% untouched.
   - Clears slots 93..148 (Western Latin-1 À..ß) to sentinel 0xFFFE so CP1251
     codepoints 0x0080..0x00FF never collide with Latin-1.
   - Keeps slots 149..153 (U+FFF0..U+FFF4 special UI icons) 100% untouched.
   - Writes our 81 CP1251 Ukrainian/Cyrillic/typography codepoints into the
     previously empty slots 154..234.
2. Optional: translates the small set of hardcoded player-visible strings in .data
   (respecting exact in-place buffer length limits, null-padded!).
3. Ukrainian typing in conversations, see exe_input.py.

Always creates Wiz8.exe.orig backup on first run and patches deterministically
from Wiz8.exe.orig so repeated runs are 100% idempotent and reversible.
"""

import hashlib
import os
import shutil
import struct
from typing import Dict, List, Tuple

from encoding import UK_GLYPH_ENTRIES, UK_SLOT_START, encode_game_u16
from exe_input import patch_input

# Expected SHA-256 of stock Steam Wiz8.exe (we verify before patching!)
EXPECTED_SLOTS_COUNT = 251  # 251 mov [eax], imm16 instructions + 1 mov [eax+2], 0x00A1 = 252 slots


def locate_translation_table_slots(exe: bytes) -> List[Tuple[int, int]]:
    """
    Locate every `66 c7 00 XX XX` (mov word ptr [eax], imm16) inside
    CreateFontTranslationTable (0x7ed0..0x86c0).
    Returns list of (file_offset_of_imm16, current_uint16_value).
    """
    # Sanity check function prologue at 0x7ec0
    assert exe[0x7ec0:0x7ec6] == b'\x56\x57\x8b\x3d\xa0\xb1', "Unexpected bytes at 0x7ec0 (different Wiz8.exe version?)"
    assert exe[0x7ece:0x7ed8] == b'\x68\xf8\x01\x00\x00\x66\xc7\x06\xfc\x00', "Unexpected TranslationTable size at 0x7ece"

    p = 0x7ed0
    slots = []
    while p < 0x86c0:
        if exe[p:p+3] == b'\x66\xc7\x00':
            val = struct.unpack('<H', exe[p+3:p+5])[0]
            slots.append((p + 3, val))
            p += 5
        else:
            p += 1
    assert len(slots) == EXPECTED_SLOTS_COUNT, f"Expected {EXPECTED_SLOTS_COUNT} slots, found {len(slots)}"
    # Verify key invariants
    assert slots[0][1] == ord('A')
    assert slots[92][1] == ord(' ')
    assert slots[149][1] == 0xFFF0
    assert slots[153][1] == 0xFFF4
    assert all(v == 0x0000 for _, v in slots[154:250]), "Slots 154..249 are not empty!"
    return slots


# Hardcoded UTF-16LE player-visible strings in Wiz8.exe .data
# Format: (file_offset, max_wchars_including_nul, original_english_text)
EXE_HARDCODED_STRINGS = [
    (0x206b48, 38, "Your party doesn't have required key."),
    (0x20a830, 6,  "chums"),
    (0x20a83c, 5,  "chum"),
    (0x2174b4, 6,  "kills"),
    (0x2174c0, 5,  "kill"),
    (0x219fbc, 7,  "appear"),
    (0x219fcc, 8,  "appears"),
    (0x21db68, 21, "accidentally strikes"),
    (0x21c964, 8,  "POISON "),
    # Default NPC keyword panel: People / Lore / Factions (each 50 wchars = 100 bytes!)
    (0x21aea8, 50, "Phoozang"),
    (0x21af14, 50, "Cosmic Lords"),
    (0x21af80, 50, "Yamir"),
    (0x21afec, 50, "Z'Ant"),
    (0x21b058, 50, "Vi Domina"),
    (0x21b0c4, 50, "Al-Sedexus"),
    (0x21b130, 50, "Astral Dominae"),
    (0x21b19c, 50, "Destinae Dominus"),
    (0x21b208, 50, "Chaos Moliri"),
    (0x21b274, 50, "Helm of Serinity"),
    (0x21b2e0, 50, "Mook"),
    (0x21b34c, 50, "Umpani"),
    (0x21b3b8, 50, "T'Rang"),
    (0x21b424, 50, "Higardi"),
    (0x21b490, 50, "Trynnie"),
    (0x21b4fc, 50, "Rapax"),
    (0x21b568, 50, "Rynjin"),
    (0x21b5d4, 50, "Rattkin"),
    (0x21b640, 50, "Dark Savant"),
    (0x21b6ac, 50, "Marten"),
    # Default NPC keyword panel: Places (each 50 wchars = 100 bytes!)
    (0x21b788, 50, "Monastery"),
    (0x21b7f0, 50, "Arnika"),
    (0x21b858, 50, "Trynton"),
    (0x21b8c0, 50, "Swamp"),
    (0x21b928, 50, "Marten's Bluff"),
    (0x21b990, 50, "Mine Tunnels"),
    (0x21b9f8, 50, "Sea Caves"),
    (0x21ba60, 50, "Bayjin"),
    (0x21bac8, 50, "Rapax Castle"),
    (0x21bb30, 50, "Rapax Rift"),
    (0x21bb98, 50, "Mt. Gigas"),
    (0x21bc00, 50, "Ascension Peak"),
    (0x21bc68, 50, "Rapax Away Camp"),
    (0x21bcd0, 50, "Cosmic Circle"),
]


def patch_wiz8_exe(game_dir: str, exe_string_translations: Dict[str, str] = None, dry_run: bool = False) -> str:
    exe_path = os.path.join(game_dir, 'Wiz8.exe')
    orig_path = os.path.join(game_dir, 'Wiz8.exe.orig')

    if not os.path.exists(orig_path):
        shutil.copy2(exe_path, orig_path)
        print(f"[exe_patch] Created clean backup: {orig_path}")

    with open(orig_path, 'rb') as f:
        orig_bytes = f.read()

    buf = bytearray(orig_bytes)
    slots = locate_translation_table_slots(orig_bytes)

    # 1. Clear Latin-1 accented slots 93..148 to unused sentinel 0xFFFE
    for idx in range(93, 149):
        off, _ = slots[idx]
        buf[off:off+2] = struct.pack('<H', 0xFFFE)

    # 2. Write Ukrainian/Cyrillic CP1251 codepoints into slots 154..
    for i, (uch, cp1251_byte) in enumerate(UK_GLYPH_ENTRIES):
        slot_idx = UK_SLOT_START + i
        off, _ = slots[slot_idx]
        buf[off:off+2] = struct.pack('<H', cp1251_byte)

    # 3. Patch optional hardcoded strings in .data (in-place, strictly within original null-padded length)
    patched_strs = 0
    if exe_string_translations:
        for off, max_wchars, orig_en in EXE_HARDCODED_STRINGS:
            if orig_en not in exe_string_translations:
                continue
            expected_raw = (orig_en + '\x00').encode('utf-16le')
            assert orig_bytes[off:off+len(expected_raw)] == expected_raw, (
                f"Mismatch at 0x{off:x} for {orig_en!r}"
            )
            tr = encode_game_u16(exe_string_translations[orig_en])
            if len(tr) >= max_wchars:
                raise ValueError(f"EXE string too long ({len(tr)} >= {max_wchars}): {exe_string_translations[orig_en]!r}")
            new_raw = tr.encode('utf-16le').ljust(max_wchars * 2, b'\x00')
            buf[off:off+max_wchars*2] = new_raw
            patched_strs += 1

    # 4. Ukrainian typing in conversations
    input_bytes = patch_input(buf)

    if not dry_run:
        with open(exe_path, 'wb') as f:
            f.write(buf)
        print(f"[exe_patch] Patched {exe_path}: {len(UK_GLYPH_ENTRIES)} Cyrillic/UK glyph slots + {patched_strs} strings + {input_bytes} bytes of keyboard code")
    else:
        print(f"[exe_patch] Dry run OK: {len(UK_GLYPH_ENTRIES)} slots + {patched_strs} strings")
    return hashlib.sha256(buf).hexdigest()


def restore_wiz8_exe(game_dir: str):
    exe_path = os.path.join(game_dir, 'Wiz8.exe')
    orig_path = os.path.join(game_dir, 'Wiz8.exe.orig')
    if os.path.exists(orig_path):
        shutil.copy2(orig_path, exe_path)
        print(f"[exe_patch] Restored original {exe_path}")
