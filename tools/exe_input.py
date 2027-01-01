# -*- coding: utf-8 -*-
"""
Ukrainian typing in conversations for the Steam Wiz8.exe.

The game does not use Windows to turn keys into characters: 0x402780 looks the virtual key up in two
Latin tables (0x5FFC3C, and 0x5FFE3C with Shift), and the input field accepts only ASCII. This patch:

  - marks two fields as "conversation" with the unused flag 0x200: the topic field (created at 0x56BAC0)
    and the field for typed answers (created at 0x5DA8B0). Every other field (save and character names,
    which become file names) keeps the original Latin-only behaviour;
  - in a marked field, while the Windows layout of the game thread is Ukrainian (language 0x0422),
    takes the letter from KEYS below. With any other layout nothing changes;
  - lets the field accept CP1251 letters (0x402840);
  - makes the two string comparisons ignore the case of Cyrillic letters as they do for A-Z
    (0x402920 and 0x4028C0), so a phrase can be typed in any case;
  - accepts a phrase that starts with RECRUIT_UK as the typed command "recruit". The English word stays
    in STRINGDATA[1900], because 0x5744E8 compares it by a fixed length.

The code lives in the zero padding after the end of .text, 0x5EA39A..0x5EAFFF: the last page of the
section is mapped as a whole, so the exe does not grow and its headers stay the same.
"""

import struct

IMAGE_BASE = 0x400000
CAVE, CAVE_END = 0x5EA3A0, 0x5EB000

# Virtual key -> characters without and with Shift, as in the Windows "Ukrainian" layout.
# 0xDC is the key with "ґ" in "Ukrainian (Enhanced)", 0xE2 is the extra key of ISO keyboards.
KEYS = {
    0x51: 'йЙ', 0x57: 'цЦ', 0x45: 'уУ', 0x52: 'кК', 0x54: 'еЕ', 0x59: 'нН', 0x55: 'гГ', 0x49: 'шШ',
    0x4F: 'щЩ', 0x50: 'зЗ', 0xDB: 'хХ', 0xDD: 'їЇ', 0x41: 'фФ', 0x53: 'іІ', 0x44: 'вВ', 0x46: 'аА',
    0x47: 'пП', 0x48: 'рР', 0x4A: 'оО', 0x4B: 'лЛ', 0x4C: 'дД', 0xBA: 'жЖ', 0xDE: 'єЄ', 0x5A: 'яЯ',
    0x58: 'чЧ', 0x43: 'сС', 0x56: 'мМ', 0x42: 'иИ', 0x4E: 'тТ', 0x4D: 'ьЬ', 0xBC: 'бБ', 0xBE: 'юЮ',
    0xDC: 'ґҐ', 0xE2: 'ґҐ', 0xC0: "''", 0xBF: '.,', 0x32: '2"', 0x33: '3№', 0x34: '4;', 0x36: '6:', 0x37: '7?',
}

# mov edx,[69C7FC] / test byte [edx+3],2 / jz orig / test byte [esp+8],6 (Ctrl, Alt) / jnz orig
# GetProcAddress(GetModuleHandleA("USER32.dll"), "GetKeyboardLayout")(0) / cmp ax,422h / jne orig
# eax = KEYS table [vk + (Shift ? 256 : 0)] / ret if not 0 / orig: jmp 402780
KEY_TO_CHAR = ('8b15fcc76900 f6420302 7449 f644240806 7542 68{user32} ff151cb05e00 68{getlayout} 50 ff1598b05e00'
               '85c0 7427 6a00 ffd0 663d2204 751d 0fb6442404 f644240801 7405 0500010000 0fb680{keys} 85c0 7401 c3'
               'b880274000 ffe0')
# 402840(char): return 1 for A1h..FFh, otherwise continue the original ASCII punctuation check
IS_ALLOWED = '668b442404 663da100 7209 663dff00 7703 b001 c3 6683f821 6849284000 c3'
# or word [esp+20h],200h (the "flags" argument) / jmp 5D39B0 (create field)
CREATE_FIELD = '66814c24200002 b8b0395d00 ffe0'
# wcsicmp(a, b) and wcsnicmp(a, b, n) with FOLD[c] for c < 256
WCSICMP = ('8b542408 56 8b742408 0fb706 83c602 3d00010000 7307 0fb680{fold} 0fb70a 83c202 81f900010000 7307'
           '0fb689{fold} 85c0 7404 3bc1 74cf 2bc1 5e c3')
WCSNICMP = ('57 8b7c2410 33c0 85ff 7440 8b54240c 56 8b74240c 0fb706 83c602 3d00010000 7307 0fb680{fold} 0fb70a'
            '83c202 81f900010000 7307 0fb689{fold} 4f 7408 85c0 7404 3bc1 74cc 2bc1 5e 5f c3')

# wcsnicmp(typed, "recruit", 7), then wcsnicmp(typed, RECRUIT_UK, len) if it does not match
RECRUIT_UK = 'приєдна'
RECRUIT = ('ff74240c ff74240c ff74240c b8{nicmp} ffd0 83c40c 85c0 7415'
           '6a{recruit_len} 68{recruit_uk} ff74240c b8{nicmp} ffd0 83c40c c3')

# address, original bytes, code to reach, 'call' or 'jmp'
HOOKS = (
    (0x5D470A, 'e871e0e2ff', 'key', 'call'),
    (0x56BAFF, 'e8ac7e0600', 'field', 'call'),
    (0x5DAA94, 'e8178fffff', 'field', 'call'),
    (0x402840, '668b442404', 'allowed', 'jmp'),
    (0x402920, '8b54240856', 'icmp', 'jmp'),
    (0x4028C0, '578b7c2410', 'nicmp', 'jmp'),
    (0x5744E8, 'e8d3e3e8ff', 'recruit', 'call'),
)


def key_table() -> bytes:
    t = bytearray(512)
    for vk, chars in KEYS.items():
        t[vk], t[256 + vk] = chars.encode('cp1251')
    return bytes(t)


def fold_table() -> bytes:
    t = bytearray(range(256))
    for c in range(ord('A'), ord('Z') + 1):
        t[c] = c + 32
    for c in range(0xC0, 0xE0):
        t[c] = c + 32
    for up, low in ('Єє', 'Іі', 'Її', 'Ґґ', 'Ёё'):
        t[up.encode('cp1251')[0]] = low.encode('cp1251')[0]
    return bytes(t)


def patch_input(buf: bytearray) -> int:
    """Patch the exe image in place. Returns the number of cave bytes used."""
    blob = bytearray()
    at = {}

    def put(name: str, data: bytes):
        while len(blob) % 16:
            blob.append(0)
        at[name] = CAVE + len(blob)
        blob.extend(data)

    put('keys', key_table())
    put('fold', fold_table())
    put('user32', b'USER32.dll\0')
    put('getlayout', b'GetKeyboardLayout\0')
    put('recruit_uk', b''.join(struct.pack('<H', c) for c in RECRUIT_UK.encode('cp1251') + b'\0'))
    for name, code in (('key', KEY_TO_CHAR), ('allowed', IS_ALLOWED), ('field', CREATE_FIELD),
                       ('icmp', WCSICMP), ('nicmp', WCSNICMP), ('recruit', RECRUIT)):
        refs = {k: struct.pack('<I', v).hex() for k, v in at.items()}
        put(name, bytes.fromhex(code.format(**refs, recruit_len=f'{len(RECRUIT_UK):02x}')))

    start = CAVE - IMAGE_BASE
    if CAVE + len(blob) > CAVE_END or any(buf[start:CAVE_END - IMAGE_BASE]):
        raise ValueError("No free space for the keyboard code (different Wiz8.exe version?)")
    buf[start:start + len(blob)] = blob
    for addr, orig, name, kind in HOOKS:
        off = addr - IMAGE_BASE
        if bytes(buf[off:off + 5]) != bytes.fromhex(orig):
            raise ValueError(f"Unexpected code at 0x{addr:X} (different Wiz8.exe version?)")
        buf[off:off + 5] = (b'\xE8' if kind == 'call' else b'\xE9') + struct.pack('<i', at[name] - addr - 5)
    return len(blob)
