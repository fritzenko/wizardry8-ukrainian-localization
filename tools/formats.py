# -*- coding: utf-8 -*-
"""
Byte-exact binary parsers and packers for ALL Wizardry 8 text-bearing formats:
  1. STRINGS/STRINGDATA.DAT (2,412 UI/system strings, 0x9696-obfuscated UTF-16LE)
  2. MESSAGES/*.MSG & QUOTES/PCS/*.MSG (51 files, 0x9696-obfuscated UTF-16LE)
  3. DATABASES/ITEMDESC.DBS & DATABASES/SPELLDESC.DBS (plain UTF-16LE desc DBs)
  4. DATABASES/ITEMS.DBS (819 x 269B, 30-wchar name)
  5. DATABASES/MONSTERS.DBS (595 x 663B, 4 x 24-wchar names, '#' strips editor tags)
  6. DATABASES/LEVELS.DBS (60 x 216B, 30-wchar name)
  7. DATABASES/FACT.DBS (807 x 472B, 2 x 100-wchar journal strings)
  8. DATABASES/SPELLTABLES.DBS (150 x 704B, 30-wchar display name at offset 412)
  9. DATABASES/MISSILETABLES.DBS (36 x 742B, 30-wchar display name at offset 257)
 10. DATABASES/NPC.DBS (146 variable-size records, name at 0, RPC names at 192 & 212)
 11. NPC SCRIPTS/*.NSF (165 files, dialogue UTF-16LE pages + 8-bit keyword/action args)
 12. OPTIONS/CREDITS.TXT (UTF-16LE with BOM)
"""

import struct
from typing import Any, Dict, List, Optional, Tuple
from encoding import deobfuscate_u16, obfuscate_u16, encode_game_u16, encode_game_cp1251_bytes


# ==============================================================================
# 1. STRINGS\STRINGDATA.DAT
# ==============================================================================
def parse_stringdata(raw: bytes) -> List[str]:
    """Returns list of raw strings (including trailing null stripped; trailing NUL restored on pack)."""
    count = struct.unpack('<I', raw[:4])[0]
    pos = 4
    strings = []
    for _ in range(count):
        blen = struct.unpack('<I', raw[pos:pos+4])[0]
        pos += 4
        s = deobfuscate_u16(raw[pos:pos+blen])
        pos += blen
        strings.append(s)
    assert pos == len(raw), f"STRINGDATA trailing bytes: {pos} != {len(raw)}"
    return strings


def pack_stringdata(strings: List[str], encode_uk: bool = False) -> bytes:
    out = bytearray(struct.pack('<I', len(strings)))
    for s in strings:
        if encode_uk:
            # Preserve exact null terminator presence
            has_nul = s.endswith('\x00')
            core = s[:-1] if has_nul else s
            gs = encode_game_u16(core) + ('\x00' if has_nul else '')
        else:
            gs = s
        enc = obfuscate_u16(gs)
        out += struct.pack('<I', len(enc)) + enc
    return bytes(out)


# ==============================================================================
# 2 & 3. .MSG (MESSAGES/*.MSG, QUOTES/PCS/*.MSG) & ITEMDESC.DBS / SPELLDESC.DBS
# ==============================================================================
def parse_msg_or_desc(raw: bytes) -> Tuple[int, int, str, List[Tuple[bytes, str]]]:
    ver, enc = struct.unpack('<IB', raw[:5])
    last_u32 = struct.unpack('<I', raw[-4:])[0]
    if last_u32 != 0:
        table_off = last_u32
        count = struct.unpack('<I', raw[-8:-4])[0]
        marker = struct.unpack('<I', raw[table_off:table_off+4])[0]
        assert marker == 0xFFFFFFFF
        offsets = list(struct.unpack(f'<{count}I', raw[table_off+4:len(raw)-8]))
        tail_type = 'msg'
    else:
        count = struct.unpack('<I', raw[-8:-4])[0]
        table_off = len(raw) - 8 - count * 4
        offsets = list(struct.unpack(f'<{count}I', raw[table_off:len(raw)-8]))
        tail_type = 'desc'

    records = []
    pos = 5
    for i in range(count):
        assert pos == offsets[i], f"rec {i} pos {pos} != {offsets[i]}"
        hdr8 = raw[pos:pos+8]
        clen = struct.unpack('<I', raw[pos+8:pos+12])[0]
        pos += 12
        sraw = raw[pos:pos+clen*2]
        pos += clen*2
        text = deobfuscate_u16(sraw) if enc else sraw.decode('utf-16le')
        records.append((hdr8, text))
    assert pos == table_off
    return ver, enc, tail_type, records


def pack_msg_or_desc(ver: int, enc: int, tail_type: str, records: List[Tuple[bytes, str]], encode_uk: bool = False) -> bytes:
    out = bytearray(struct.pack('<IB', ver, enc))
    offsets = []
    for hdr8, text in records:
        offsets.append(len(out))
        if encode_uk and text:
            has_nul = text.endswith('\x00')
            core = text[:-1] if has_nul else text
            gs = encode_game_u16(core) + ('\x00' if has_nul else '')
        else:
            gs = text
        out += hdr8 + struct.pack('<I', len(gs))
        if gs:
            out += obfuscate_u16(gs) if enc else gs.encode('utf-16le')
    table_off = len(out)
    if tail_type == 'msg':
        out += struct.pack('<I', 0xFFFFFFFF)
        out += struct.pack(f'<{len(offsets)}I', *offsets)
        out += struct.pack('<II', len(offsets), table_off)
    else:
        out += struct.pack(f'<{len(offsets)}I', *offsets)
        out += struct.pack('<II', len(offsets), 0)
    return bytes(out)


# ==============================================================================
# 4..9. FIXED-RECORD .DBS HELPERS
# ==============================================================================
def read_fixed_u16(buf: bytes, offset: int, max_wchars: int) -> str:
    raw = buf[offset : offset + max_wchars * 2]
    s = raw.decode('utf-16le', errors='replace')
    nul = s.find('\x00')
    return s[:nul] if nul != -1 else s


def write_fixed_u16(buf: bytearray, offset: int, max_wchars: int, text: str, encode_uk: bool = True, allow_full: bool = False):
    """
    Write null-padded UTF-16LE string into fixed buffer.
    By default enforces max length = max_wchars - 1 to guarantee null termination,
    unless allow_full=True (some original ITEMS.DBS entries fill all 30 wchars!).
    """
    gs = encode_game_u16(text) if encode_uk else text
    limit = max_wchars if allow_full else (max_wchars - 1)
    if len(gs) > limit:
        raise ValueError(f"Fixed-field overflow ({len(gs)} > {limit}): {text!r}")
    encoded = gs.encode('utf-16le').ljust(max_wchars * 2, b'\x00')
    buf[offset : offset + max_wchars * 2] = encoded


# Field specifications for fixed-record DBS files:
# (hdr_size, rec_size, [(field_name, byte_offset, max_wchars, allow_full)])
FIXED_DBS_SPECS = {
    'DATABASES\\ITEMS.DBS': (4, 269, [
        ('name', 0, 30, True),
    ]),
    'DATABASES\\MONSTERS.DBS': (4, 663, [
        ('singular', 0, 24, False),
        ('plural', 48, 24, False),
        ('unid_singular', 96, 24, False),
        ('unid_plural', 144, 24, False),
    ]),
    'DATABASES\\LEVELS.DBS': (4, 216, [
        ('name', 0, 30, False),
    ]),
    'DATABASES\\FACT.DBS': (4, 472, [
        ('active_log', 56, 100, False),
        ('done_log', 256, 100, False),
    ]),
    'DATABASES\\SPELLTABLES.DBS': (8, 704, [
        ('name', 412, 30, False),
    ]),
    'DATABASES\\MISSILETABLES.DBS': (8, 742, [
        ('name', 257, 30, False),
    ]),
}


def parse_fixed_dbs(raw: bytes, dbs_key: str) -> List[Dict[str, str]]:
    hdr_sz, rec_sz, fields = FIXED_DBS_SPECS[dbs_key.upper()]
    count = struct.unpack('<I', raw[:4])[0]
    assert hdr_sz + count * rec_sz == len(raw), f"{dbs_key}: size mismatch"
    out = []
    for i in range(count):
        rec = raw[hdr_sz + i * rec_sz : hdr_sz + (i + 1) * rec_sz]
        item = {'id': i}
        if dbs_key.upper() == 'DATABASES\\FACT.DBS':
            item['code'] = rec[4:56].split(b'\0')[0].decode('latin1')
        for fname, off, mw, _ in fields:
            item[fname] = read_fixed_u16(rec, off, mw)
        out.append(item)
    return out


def patch_fixed_dbs(raw: bytes, dbs_key: str, updates: Dict[int, Dict[str, str]], encode_uk: bool = True) -> bytes:
    hdr_sz, rec_sz, fields = FIXED_DBS_SPECS[dbs_key.upper()]
    count = struct.unpack('<I', raw[:4])[0]
    assert hdr_sz + count * rec_sz == len(raw)
    out = bytearray(raw)
    field_map = {fname: (off, mw, af) for fname, off, mw, af in fields}
    for idx, fdict in updates.items():
        base = hdr_sz + idx * rec_sz
        for fname, val in fdict.items():
            off, mw, af = field_map[fname]
            write_fixed_u16(out, base + off, mw, val, encode_uk=encode_uk, allow_full=af)
    return bytes(out)


# ==============================================================================
# 10. DATABASES\NPC.DBS
# ==============================================================================
# Let's note RPC field widths in 773-byte record:
#  - name: offset 0, 30 wchars (60 bytes)
#  - rpc_short: offset 192, 10 wchars (20 bytes)
#  - rpc_full: offset 212, 20 wchars (40 bytes) — verified below!
def parse_npc_dbs(raw: bytes) -> List[Tuple[bytes, bytes, int, bytes]]:
    count = struct.unpack('<I', raw[:4])[0]
    pos = 4
    recs = []
    for _ in range(count):
        hdr4 = raw[pos:pos+4]
        rec773 = raw[pos+4:pos+777]
        num_items = struct.unpack('<I', raw[pos+777:pos+781])[0]
        items_b = raw[pos+781:pos+781+num_items*6]
        pos += 781 + num_items * 6
        recs.append((hdr4, rec773, num_items, items_b))
    assert pos == len(raw), f"NPC.DBS size mismatch: {pos} != {len(raw)}"
    return recs


def extract_npc_dbs_names(raw: bytes) -> List[Dict[str, Any]]:
    recs = parse_npc_dbs(raw)
    out = []
    for i, (_, rec, _, _) in enumerate(recs):
        out.append({
            'id': i,
            'name': read_fixed_u16(rec, 0, 30),
            'rpc_short': read_fixed_u16(rec, 192, 10),
            'rpc_full': read_fixed_u16(rec, 212, 20),
        })
    return out


def patch_npc_dbs(raw: bytes, updates: Dict[int, Dict[str, str]], encode_uk: bool = True) -> bytes:
    recs = parse_npc_dbs(raw)
    out = bytearray(struct.pack('<I', len(recs)))
    for i, (hdr4, rec773, num_items, items_b) in enumerate(recs):
        rb = bytearray(rec773)
        if i in updates:
            u = updates[i]
            if 'name' in u:
                write_fixed_u16(rb, 0, 30, u['name'], encode_uk=encode_uk)
            if 'rpc_short' in u:
                write_fixed_u16(rb, 192, 10, u['rpc_short'], encode_uk=encode_uk)
            if 'rpc_full' in u:
                write_fixed_u16(rb, 212, 20, u['rpc_full'], encode_uk=encode_uk)
        out += hdr4 + rb + struct.pack('<I', num_items) + items_b
    return bytes(out)


# ==============================================================================
# 11. NPC SCRIPTS\*.NSF
# ==============================================================================
# Action/Condition opcodes (sub18[0]):
#   4  = Keyword match trigger (8-bit CP1251/ASCII)
#   5  = Popup with one answer BUTTON PER ARG (the exe has room for 3: never append args!)
#   6  = Prompt choice / answer trigger
#   19 = Special quest keyword trigger
#   25 = Add clickable People/NPC keyword (displayed in UI!)
#   26 = Add clickable Item keyword (displayed in UI!)
#   27 = Add clickable Place keyword (displayed in UI!)
#   28 = Add clickable Misc keyword (displayed in UI!)
NSF_DISPLAY_KW_OPCODES = {25, 26, 27, 28}
NSF_BUTTON_OPCODE = 5
NSF_MATCH_KW_OPCODES = {4, 6, 19}


def parse_nsf(raw: bytes):
    pos = 0
    hdr14 = raw[pos:pos+14]; pos += 14
    root_id, num_recs, root_str_ptr, recs_ptr = struct.unpack('<iHII', hdr14)
    root_str = None
    if root_str_ptr != 0:
        slen = struct.unpack('<H', raw[pos:pos+2])[0]; pos += 2
        root_str = raw[pos:pos+slen]; pos += slen
    recs = []
    for _ in range(num_recs):
        rec12 = raw[pos:pos+12]; pos += 12
        _, ptr1, _, num_sub, _ = struct.unpack('<BIIHB', rec12)
        pages = None
        if ptr1 != 0:
            num_pages = raw[pos]; pos += 1
            pages = []
            for _ in range(num_pages):
                clen = struct.unpack('<H', raw[pos:pos+2])[0]; pos += 2
                s = raw[pos:pos+clen*2].decode('utf-16le') if clen > 0 else ''
                pos += clen * 2
                pages.append(s)
        subs = []
        for _ in range(num_sub):
            sub18 = raw[pos:pos+18]; pos += 18
            num_args = sub18[13]
            args = []
            for _ in range(num_args):
                arg8 = raw[pos:pos+8]; pos += 8
                arg_str_ptr = struct.unpack('<I', arg8[4:8])[0]
                arg_str = None
                if arg_str_ptr != 0:
                    alen = struct.unpack('<H', raw[pos:pos+2])[0]; pos += 2
                    arg_str = raw[pos:pos+alen]; pos += alen
                args.append((arg8, arg_str))
            subs.append((sub18, args))
        recs.append((rec12, pages, subs))
    assert pos == len(raw), f"NSF trailing bytes: {pos} != {len(raw)}"
    return hdr14, root_str, recs


def pack_nsf(hdr14: bytes, root_str: Optional[bytes], recs, encode_uk_pages: bool = False) -> bytes:
    out = bytearray(hdr14)
    if root_str is not None:
        out += struct.pack('<H', len(root_str)) + root_str
    for rec12, pages, subs in recs:
        out += rec12
        if pages is not None:
            out.append(len(pages))
            for s in pages:
                gs = encode_game_u16(s) if (encode_uk_pages and s and s != 'EMPTY') else s
                out += struct.pack('<H', len(gs))
                if gs:
                    out += gs.encode('utf-16le')
        for sub18, args in subs:
            # Update num_args byte in sub18[13] in case we appended Ukrainian keyword aliases!
            s18 = bytearray(sub18)
            s18[13] = len(args)
            out += s18
            for arg8, arg_str in args:
                out += arg8
                if arg_str is not None:
                    out += struct.pack('<H', len(arg_str)) + arg_str
    return bytes(out)
