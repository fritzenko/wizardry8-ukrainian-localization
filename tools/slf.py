# -*- coding: utf-8 -*-
"""
Sir-Tech Library File (.SLF / Patch.00x) Reader & Writer.

Verified against Wiz8.exe (0x12870 & 0x13220):
- Wiz8 uses bsearch() with case-insensitive string comparison (stricmp) on the
  SLF directory table when sort == 0xFFFF (65535), so entries MUST be sorted
  case-insensitively by ASCII lowercase/uppercase path!
- Header (532 bytes):
    char sLibName[256]
    char sPathToLibrary[256]  (e.g., "Data\\")
    int32 iEntries
    int32 iUsed
    uint16 iSort              (0xFFFF = sorted)
    uint16 iVersion           (0x0200 = 512)
    int32 fContainsSubDirectories (1)
    int32 iReserved           (0)
- File payloads follow immediately at offset 532.
- Directory table at end of file (iEntries * 280 bytes):
    char sFileName[256]       (relative to Data\, e.g. "STRINGS\\STRINGDATA.DAT")
    uint32 uiOffset
    uint32 uiLength
    uint8 ubState             (0 = FILE_OK)
    uint8 ubReserved[3]
    uint64 sFileTime          (Windows FILETIME)
    uint16 usReserved2
    uint16 usReserved3
"""

import os
import struct
from typing import Dict, List, Tuple


class SlfArchive:
    def __init__(self, path: str):
        self.path = path
        self.entries: Dict[str, Tuple[str, int, int]] = {}
        with open(path, 'rb') as f:
            hdr = f.read(532)
            self.lib_name = hdr[:256].split(b'\0')[0].decode('latin1')
            self.path_to_lib = hdr[256:512].split(b'\0')[0].decode('latin1')
            num_entries, used, sort, version, subdirs, _ = struct.unpack('<iiHHii', hdr[512:532])
            self.version = version
            f.seek(-num_entries * 280, os.SEEK_END)
            for _ in range(num_entries):
                e = f.read(280)
                name = e[:256].split(b'\0')[0].decode('latin1')
                offset, length, state = struct.unpack('<IIB', e[256:265])
                if state == 0:
                    self.entries[name.upper()] = (name, offset, length)

    def has(self, rel_path: str) -> bool:
        return rel_path.replace('/', '\\').upper() in self.entries

    def read(self, rel_path: str) -> bytes:
        key = rel_path.replace('/', '\\').upper()
        _, offset, length = self.entries[key]
        with open(self.path, 'rb') as f:
            f.seek(offset)
            return f.read(length)

    def keys(self) -> List[str]:
        return sorted(self.entries.keys())


def write_slf(output_path: str, files: Dict[str, bytes], lib_name: str = None, path_to_lib: str = 'Data\\'):
    """
    Create a valid, bsearch-compatible Wizardry 8 .SLF / Patch.00x archive.
    `files`: dict mapping relative path (e.g. 'STRINGS\\STRINGDATA.DAT') -> bytes.
    """
    if lib_name is None:
        lib_name = os.path.basename(output_path).upper()

    # Normalize paths to backslashes and sort in exact ASCII case-insensitive order (matching MSVC stricmp)
    # Note: MSVC _stricmp converts A-Z -> a-z (lowercase) before comparing unsigned bytes!
    norm_items: List[Tuple[str, bytes]] = []
    seen = set()
    for rel_path, content in files.items():
        p = rel_path.replace('/', '\\').lstrip('\\')
        k = p.lower()
        if k in seen:
            raise ValueError(f"Duplicate SLF entry (case-insensitive): {p}")
        seen.add(k)
        norm_items.append((p, content))

    norm_items.sort(key=lambda item: item[0].lower().encode('latin1'))

    num_entries = len(norm_items)
    lib_name_b = lib_name.encode('latin1')[:255].ljust(256, b'\0')
    path_to_b = path_to_lib.encode('latin1')[:255].ljust(256, b'\0')
    header = lib_name_b + path_to_b + struct.pack('<iiHHii', num_entries, num_entries, 0xFFFF, 0x0200, 1, 0)
    assert len(header) == 532

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    dir_entries = bytearray()
    # Fixed valid Windows FILETIME (matches PATCH.001 style)
    filetime = 0x01C1816CE2867C00

    with open(output_path, 'wb') as f:
        f.write(header)
        offset = 532
        for rel_path, content in norm_items:
            f.write(content)
            length = len(content)
            name_b = rel_path.encode('latin1')
            if len(name_b) >= 256:
                raise ValueError(f"SLF path too long: {rel_path}")
            name_padded = name_b.ljust(256, b'\0')
            entry = name_padded + struct.pack('<IIBBBBQI', offset, length, 0, 0, 0, 0, filetime, 0)
            assert len(entry) == 280
            dir_entries += entry
            offset += length
        f.write(dir_entries)


class Wiz8Vfs:
    """Virtual filesystem reading Patches/PATCH.001 over Data/DATA.SLF (original vanilla baseline)."""
    def __init__(self, game_dir: str):
        self.game_dir = game_dir
        self.data_slf = SlfArchive(os.path.join(game_dir, 'Data', 'DATA.SLF'))
        self.patch1_path = os.path.join(game_dir, 'Patches', 'PATCH.001')
        self.patch1 = SlfArchive(self.patch1_path) if os.path.exists(self.patch1_path) else None

    def read(self, rel_path: str) -> bytes:
        if self.patch1 and self.patch1.has(rel_path):
            return self.patch1.read(rel_path)
        return self.data_slf.read(rel_path)

    def keys(self) -> List[str]:
        ks = set(self.data_slf.keys())
        if self.patch1:
            ks.update(self.patch1.keys())
        return sorted(ks)
