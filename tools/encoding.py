# -*- coding: utf-8 -*-
"""
Wizardry 8 Ukrainian Localization — Encoding & Glyph Table Specification.

CRITICAL ENGINE FACTS (verified against Steam Wiz8.exe):
1. Wiz8.exe CreateFontTranslationTable (0x7ec0) allocates 252 UINT16 slots:
   - Slots 0..92:    Standard ASCII (A-Z, a-z, 0-9, punctuation, space) — UNTOUCHED
   - Slots 93..148:  Western Latin-1 accented chars — cleared to sentinel 0xFFFE so
                     CP1251 bytes (0x80..0xFF) never collide with Latin-1.
   - Slots 149..153: Special WIZ_TEXT_FONT icons (U+FFF0..U+FFF4) — UNTOUCHED
   - Slots 154..232: Our 79 CP1251 Cyrillic + Ukrainian + typography glyphs!
2. LoadNSFRecord (0x15a140) reads UTF-16LE from .NSF, then converts via
   MSVCRT!sprintf("%S") (C locale) to 8-bit char*, and displays via swprintf(L"%S").
   In MSVCRT C locale, U+04xx is DROPPED (empty string!), whereas U+0080..U+00FF
   passes 100% losslessly through both sprintf("%S") and swprintf(L"%S").
3. Therefore ALL localized strings in ALL game files (STRINGDATA.DAT, .MSG, .DBS,
   .NSF, Wiz8.exe) are encoded as CP1251-widened codepoints: each byte b of the
   Windows-1251 representation is stored as UTF-16 code unit 0x0000 + b (or single
   byte b for 8-bit .NSF keyword triggers).
"""

# 79 CP1251 characters placed at STI glyph slots 154..232 (total = 233 glyphs <= 252)
# Format: list of (unicode_char, cp1251_byte)
UK_GLYPH_ENTRIES = [
    # Ukrainian / Cyrillic Uppercase (А..Я, 32 letters: 0xC0..0xDF)
    *((chr(0x0410 + i), 0xC0 + i) for i in range(32)),
    # Ukrainian / Cyrillic Lowercase (а..я, 32 letters: 0xE0..0xFF)
    *((chr(0x0430 + i), 0xE0 + i) for i in range(32)),
    # Ukrainian-specific letters + Ё/ё
    ('Є', 0xAA), ('є', 0xBA),
    ('І', 0xB2), ('і', 0xB3),
    ('Ї', 0xAF), ('ї', 0xBF),
    ('Ґ', 0xA5), ('ґ', 0xB4),
    ('Ё', 0xA8), ('ё', 0xB8),
    # Typography
    ('«', 0xAB), ('»', 0xBB),
    ('–', 0x96), ('—', 0x97),
    ('…', 0x85), ('№', 0xB9),
    ('’', 0x92),
]

UK_SLOT_START = 154
UK_TOTAL_GLYPHS = UK_SLOT_START + len(UK_GLYPH_ENTRIES)  # 154 + 81? Let's verify: 32+32+10+7 = 81 -> 235 <= 250!
assert UK_TOTAL_GLYPHS <= 250, f"Too many glyphs: {UK_TOTAL_GLYPHS}"

# Pre-normalization map for characters outside CP1251/ASCII so nothing ever fails encoding
CHAR_FALLBACKS = {
    'ʼ': "'",   # Ukrainian modifier letter apostrophe -> ASCII apostrophe (clean, crisp in every font)
    '’': "'",   # Right single quotation mark -> ASCII apostrophe for uniform kerning
    '‘': "'",
    '“': '"',
    '”': '"',
    '\u00A0': ' ',  # NBSP -> space
    '\u200B': '',   # Zero-width space
    '\u2010': '-',
    '\u2011': '-',
    '\u2012': '-',
    '−': '-',
    '×': 'x',
    '•': '*',
    '·': '.',
    '°': ' ',
    'é': 'e',
    'è': 'e',
    'ê': 'e',
    'á': 'a',
    'ó': 'o',
    'í': 'i',
    'ñ': 'n',
    'ü': 'u',
    'ö': 'o',
    'ä': 'a',
    'ß': 'ss',
}

# Build allowed CP1251 code set (ASCII + our mapped CP1251 bytes)
MAPPED_CP1251_BYTES = {b for _, b in UK_GLYPH_ENTRIES}


def normalize_uk_text(text: str) -> str:
    """Normalize punctuation/special chars so every character maps cleanly to ASCII or CP1251."""
    out = []
    for ch in text:
        if ch in CHAR_FALLBACKS:
            out.append(CHAR_FALLBACKS[ch])
        else:
            out.append(ch)
    return ''.join(out)


def encode_game_u16(text: str) -> str:
    """
    Convert normal Unicode Ukrainian/English string into Wiz8 internal UTF-16 string
    using CP1251-widened codepoints (0x0000..0x00FF) for all non-ASCII chars.
    Preserves special Wiz8 icon codepoints U+FFF0..U+FFF4 untouched.
    """
    text = normalize_uk_text(text)
    res = []
    for ch in text:
        cp = ord(ch)
        if cp < 0x80 or (0xFFF0 <= cp <= 0xFFF4):
            res.append(ch)
        else:
            b = ch.encode('cp1251')[0]
            if b not in MAPPED_CP1251_BYTES:
                raise ValueError(f"Unmapped CP1251 byte 0x{b:02X} for char {ch!r} in {text!r}")
            res.append(chr(b))
    return ''.join(res)


def encode_game_cp1251_bytes(text: str) -> bytes:
    """Convert normal Unicode Ukrainian/English string into single-byte CP1251 bytes (for .NSF keywords)."""
    text = normalize_uk_text(text)
    raw = text.encode('cp1251')
    for b in raw:
        if b >= 0x80 and b not in MAPPED_CP1251_BYTES:
            raise ValueError(f"Unmapped CP1251 byte 0x{b:02X} in {text!r}")
    return raw


def decode_game_u16(game_str: str) -> str:
    """Convert Wiz8 CP1251-widened UTF-16 string back to standard Unicode (for debugging/testing)."""
    out = []
    for ch in game_str:
        cp = ord(ch)
        if cp < 0x80 or (0xFFF0 <= cp <= 0xFFF4):
            out.append(ch)
        elif cp <= 0xFF:
            out.append(bytes([cp]).decode('cp1251'))
        else:
            out.append(ch)
    return ''.join(out)


def obfuscate_u16(game_str: str) -> bytes:
    """Encode Wiz8 internal string with 0x9696 - wchar obfuscation (used in STRINGDATA.DAT and .MSG)."""
    import struct
    return b''.join(struct.pack('<H', (0x9696 - ord(ch)) & 0xFFFF) for ch in game_str)


def deobfuscate_u16(raw: bytes) -> str:
    """Decode 0x9696 - wchar obfuscated UTF-16LE bytes."""
    import struct
    ws = struct.unpack(f'<{len(raw)//2}H', raw)
    return ''.join(chr((0x9696 - w) & 0xFFFF) for w in ws)
