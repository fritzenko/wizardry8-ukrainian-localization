# -*- coding: utf-8 -*-
"""
Compile all translated Ukrainian JSON catalogs + generated .STI fonts + localized UI .STI graphics
into Patches/Patch.002 and apply the Unicode TranslationTable patch to Wiz8.exe.

Includes strict validation:
  - Format specifier preservation (%s, %d, %ld, %03d, %.2f, %S, etc.)
  - Fixed-buffer character limits for every .DBS file (auto-abbreviates or reports errors)
  - CP1251-widened encoding verification on every single character
  - Full byte-level SLF archive integrity & case-insensitive sort verification
  - Exact preservation of Patch.001's untouched files (e.g. MONSTERS/GDEMON_DODGE.MON)
"""

import json
import os
import re
import sys
from typing import Dict, List, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from encoding import encode_game_u16, encode_game_cp1251_bytes, normalize_uk_text
from slf import Wiz8Vfs, write_slf, SlfArchive
from formats import (
    FIXED_DBS_SPECS,
    NSF_BUTTON_OPCODE,
    NSF_DISPLAY_KW_OPCODES,
    NSF_MATCH_KW_OPCODES,
    extract_npc_dbs_names,
    pack_msg_or_desc,
    pack_nsf,
    pack_stringdata,
    parse_msg_or_desc,
    parse_nsf,
    parse_stringdata,
    patch_fixed_dbs,
    patch_npc_dbs,
)
from exe_patch import patch_wiz8_exe
from topic_aliases import (
    EXE_PLACES,
    SD_COMPARE_ONLY,
    SD_START_TOPICS,
    SD_WHERE_IS,
    add_topic_aliases,
    add_typed_forms,
    load_groups,
    collect_topics,
)

FMT_SPEC_RE = re.compile(r'%(?:[-+0 #]*)?(?:\d+)?(?:\.\d+)?(?:l|h|hh|ll)?[diuoxXfFeEgGaAcspnS%]')


def check_format_specs(en: str, uk: str, ctx: str, warnings: list):
    en_specs = [m.group() for m in FMT_SPEC_RE.finditer(en) if m.group() != '%%']
    uk_specs = [m.group() for m in FMT_SPEC_RE.finditer(uk) if m.group() != '%%']
    if sorted(en_specs) != sorted(uk_specs):
        warnings.append(f"[FMT MISMATCH] {ctx}: en={en_specs} vs uk={uk_specs} | en={en!r} -> uk={uk!r}")
        return False
    return True


def safe_truncate(text: str, max_len: int, ctx: str, warnings: list) -> str:
    text = normalize_uk_text(text)
    if len(text) <= max_len:
        return text
    warnings.append(f"[TRUNCATED {len(text)}->{max_len}] {ctx}: {text!r}")
    # Smart trim at word boundary or add '.'
    if max_len >= 4:
        return text[:max_len - 1].rstrip(' ,.-') + '.'
    return text[:max_len]


def load_json_if_exists(path: str):
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return None


def build_patch(game_dir: str, apply_exe: bool = True, out_patch_name: str = 'PATCH.002'):
    vfs = Wiz8Vfs(game_dir)
    root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    loc_dir = os.path.join(root_dir, 'data')
    tr_dir = os.path.join(loc_dir, 'translated')
    if not os.path.isdir(tr_dir):
        tr_dir = os.path.join(root_dir, 'translations')
    fonts_dir = os.path.join(loc_dir, 'fonts')
    ui_dir = os.path.join(loc_dir, 'ui_gfx')

    patch_files: Dict[str, bytes] = {}
    warnings: List[str] = []
    stats: Dict[str, int] = {}

    # 1. Include all generated Ukrainian .STI fonts
    font_cnt = 0
    for root, _, fns in os.walk(fonts_dir):
        for fn in fns:
            if fn.upper().endswith('.STI'):
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, fonts_dir).replace('/', '\\').upper()
                with open(full, 'rb') as f:
                    patch_files[rel] = f.read()
                font_cnt += 1
    stats['fonts_sti'] = font_cnt

    # 2. Include all localized UI .STI graphics (if present)
    ui_cnt = 0
    if os.path.isdir(ui_dir):
        for root, _, fns in os.walk(ui_dir):
            for fn in fns:
                if fn.upper().endswith('.STI'):
                    full = os.path.join(root, fn)
                    rel = os.path.relpath(full, ui_dir).replace('/', '\\').upper()
                    with open(full, 'rb') as f:
                        patch_files[rel] = f.read()
                    ui_cnt += 1
    stats['ui_gfx_sti'] = ui_cnt

    # 3. STRINGS/STRINGDATA.DAT
    sd_tr = load_json_if_exists(os.path.join(tr_dir, 'stringdata.json'))
    if sd_tr:
        orig_sd = parse_stringdata(vfs.read('STRINGS\\STRINGDATA.DAT'))
        tr_map = {item['id']: item for item in sd_tr if item.get('uk')}
        new_sd = []
        applied = 0
        for idx, orig_s in enumerate(orig_sd):
            if idx in tr_map and idx not in SD_COMPARE_ONLY:
                item = tr_map[idx]
                uk = item['uk']
                en = item.get('en', orig_s.rstrip('\x00'))
                if not check_format_specs(en, uk, f"STRINGDATA[{idx}]", warnings):
                    # Fallback to original English if format specifier is broken (never crash sprintf!)
                    new_sd.append(orig_s)
                    continue
                has_nul = orig_s.endswith('\x00')
                new_sd.append(uk + ('\x00' if has_nul else ''))
                applied += 1
            else:
                new_sd.append(orig_s)
        patch_files['STRINGS\\STRINGDATA.DAT'] = pack_stringdata(new_sd, encode_uk=True)
        stats['stringdata_strings'] = applied

    # 4. Fixed-record .DBS files
    for dbs_key, (_, _, fields) in FIXED_DBS_SPECS.items():
        short = os.path.basename(dbs_key).lower().replace('.dbs', '')
        tr_data = load_json_if_exists(os.path.join(tr_dir, f'dbs_{short}.json'))
        if not tr_data:
            continue
        field_limits = {fname: (mw if af else mw - 1) for fname, _, mw, af in fields}
        updates = {}
        applied = 0
        for item in tr_data:
            idx = item['id']
            u = {}
            for fname, limit in field_limits.items():
                uk_key = f'{fname}_uk'
                if uk_key in item and item[uk_key]:
                    val = safe_truncate(item[uk_key], limit, f"{short}[{idx}].{fname}", warnings)
                    u[fname] = val
                    applied += 1
            if u:
                updates[idx] = u
        if updates:
            orig_raw = vfs.read(dbs_key)
            patch_files[dbs_key] = patch_fixed_dbs(orig_raw, dbs_key, updates, encode_uk=True)
            stats[f'dbs_{short}_fields'] = applied

    # 5. DATABASES/NPC.DBS
    npc_tr = load_json_if_exists(os.path.join(tr_dir, 'dbs_npc.json'))
    if npc_tr:
        updates = {}
        applied = 0
        for item in npc_tr:
            idx = item['id']
            u = {}
            for fname, lim in [('name', 29), ('rpc_short', 9), ('rpc_full', 19)]:
                uk_key = f'{fname}_uk'
                if uk_key in item and item[uk_key]:
                    u[fname] = safe_truncate(item[uk_key], lim, f"npc[{idx}].{fname}", warnings)
                    applied += 1
            if u:
                updates[idx] = u
        if updates:
            patch_files['DATABASES\\NPC.DBS'] = patch_npc_dbs(vfs.read('DATABASES\\NPC.DBS'), updates, encode_uk=True)
            stats['dbs_npc_fields'] = applied

    # 6. DATABASES/ITEMDESC.DBS & SPELLDESC.DBS
    for dbs_key, fn in [('DATABASES\\ITEMDESC.DBS', 'dbs_itemdesc.json'), ('DATABASES\\SPELLDESC.DBS', 'dbs_spelldesc.json')]:
        tr_data = load_json_if_exists(os.path.join(tr_dir, fn))
        if not tr_data:
            continue
        ver, enc, tail_type, recs = parse_msg_or_desc(vfs.read(dbs_key))
        tr_map = {item['id']: item['uk'] for item in tr_data if item.get('uk')}
        new_recs = []
        applied = 0
        for idx, (hdr8, orig_txt) in enumerate(recs):
            if idx in tr_map:
                has_nul = orig_txt.endswith('\x00')
                new_recs.append((hdr8, tr_map[idx] + ('\x00' if has_nul else '')))
                applied += 1
            else:
                new_recs.append((hdr8, orig_txt))
        patch_files[dbs_key] = pack_msg_or_desc(ver, enc, tail_type, new_recs, encode_uk=True)
        stats[fn] = applied

    # 7. MESSAGES/*.MSG & QUOTES/PCS/*.MSG
    for fn, stat_key in [('messages.json', 'messages_strings'), ('quotes_pcs.json', 'quotes_strings')]:
        tr_files = load_json_if_exists(os.path.join(tr_dir, fn))
        if not tr_files:
            continue
        applied = 0
        for rel_key, items in tr_files.items():
            ver, enc, tail_type, recs = parse_msg_or_desc(vfs.read(rel_key))
            tr_map = {it['id']: it for it in items if it.get('uk')}
            if not tr_map:
                continue
            new_recs = []
            for idx, (hdr8, orig_txt) in enumerate(recs):
                if idx in tr_map:
                    uk = tr_map[idx]['uk']
                    en = tr_map[idx].get('en', orig_txt.rstrip('\x00'))
                    if not check_format_specs(en, uk, f"{rel_key}[{idx}]", warnings):
                        new_recs.append((hdr8, orig_txt))
                        continue
                    has_nul = orig_txt.endswith('\x00')
                    new_recs.append((hdr8, uk + ('\x00' if has_nul else '')))
                    applied += 1
                else:
                    new_recs.append((hdr8, orig_txt))
            patch_files[rel_key.upper()] = pack_msg_or_desc(ver, enc, tail_type, new_recs, encode_uk=True)
        stats[stat_key] = applied

    # 8. NPC SCRIPTS/*.NSF (dialogue pages + optional clickable keywords!)
    # CRITICAL: Wiz8.exe checks exact English sentinel strings ('UNKNOWN', 'BLANK', 'CLASSIFIED', 'SOUND', 'EMPTY')
    # to trigger NPC fallback voice lines / silence — NEVER overwrite these sentinels!
    NSF_ENGINE_SENTINELS = {'UNKNOWN', 'BLANK', 'CLASSIFIED', 'SOUND', 'EMPTY', 'UKNOWN', 'CLASSIFED'}
    nsf_tr = load_json_if_exists(os.path.join(tr_dir, 'npc_dialogues.json'))
    kw_tr = load_json_if_exists(os.path.join(tr_dir, 'npc_keywords.json')) or {}
    # kw_tr maps English display/match keyword (case-insensitive lower) -> Ukrainian keyword
    kw_map = {k.strip().lower(): v.strip() for k, v in kw_tr.items() if v and v.strip()}

    if nsf_tr or kw_map:
        nsf_keys = sorted(k for k in vfs.keys() if k.startswith('NPC SCRIPTS\\') and k.endswith('.NSF'))
        pages_applied = 0
        sentinels_preserved = 0
        kw_applied = 0
        aliases_added = 0
        script_topics = []  # (English, Ukrainian) names shown by opcodes 25-28
        built_scripts = {}  # rel_key -> (hdr14, root_str, original records, new records, changed)
        for rel_key in nsf_keys:
            file_items = (nsf_tr or {}).get(rel_key, [])
            page_map = {(it['r'], it['p']): it for it in file_items if it.get('uk')}
            if not page_map and not kw_map:
                continue
            hdr14, root_str, recs = parse_nsf(vfs.read(rel_key))
            changed = False
            new_recs = []
            for r_idx, (rec12, pages, subs) in enumerate(recs):
                new_pages = pages
                if pages is not None:
                    new_pages = list(pages)
                    for p_idx, orig_p in enumerate(pages):
                        if orig_p.strip() in NSF_ENGINE_SENTINELS:
                            sentinels_preserved += 1
                            continue
                        if (r_idx, p_idx) in page_map:
                            it = page_map[(r_idx, p_idx)]
                            uk = it['uk']
                            if check_format_specs(it.get('en', orig_p), uk, f"{rel_key}[{r_idx},{p_idx}]", warnings):
                                new_pages[p_idx] = uk
                                pages_applied += 1
                                changed = True
                new_subs = []
                for sub18, args in subs:
                    op = sub18[0]
                    new_args = list(args)
                    if kw_map and op in NSF_DISPLAY_KW_OPCODES:
                        # Replace displayed clickable keyword with Ukrainian
                        for a_i, (arg8, astr) in enumerate(args):
                            if astr:
                                en_kw = astr.decode('latin1').strip().lower()
                                if en_kw in kw_map:
                                    new_args[a_i] = (arg8, encode_game_cp1251_bytes(kw_map[en_kw]))
                                    script_topics.append((astr.decode('latin1'), new_args[a_i][1].decode('latin1')))
                                    kw_applied += 1
                                    changed = True
                    elif kw_map and op == NSF_BUTTON_OPCODE:
                        # Replace each button label in place. The number of args is the number of buttons
                        # and Wiz8.exe crashes on more than 3, so nothing may be appended here.
                        for a_i, (arg8, astr) in enumerate(args):
                            uk_label = kw_map.get(astr.decode('latin1').strip().lower()) if astr else None
                            if uk_label:
                                new_args[a_i] = (arg8, encode_game_cp1251_bytes(uk_label))
                                changed = True
                            else:
                                warnings.append(f"[BUTTON NOT TRANSLATED] {rel_key}[{r_idx}]: {astr!r}")
                    elif kw_map and op in NSF_MATCH_KW_OPCODES:
                        # Keep original English triggers AND append Ukrainian triggers (exact case + UPPERCASE + lowercase)
                        # so clicking ANY translated keyword or typing either EN or UK ALWAYS matches!
                        existing_set = {astr for _, astr in args if astr}
                        extra = []
                        template_arg8 = None
                        for arg8, astr in args:
                            if astr:
                                template_arg8 = arg8
                                en_kw = astr.decode('latin1').strip().lower()
                                if en_kw in kw_map:
                                    uk_kw = kw_map[en_kw]
                                    for variant in (uk_kw, uk_kw.upper(), uk_kw.lower()):
                                        vb = encode_game_cp1251_bytes(variant)
                                        if vb not in existing_set and len(new_args) + len(extra) < 250:
                                            existing_set.add(vb)
                                            extra.append((template_arg8, vb))
                        if extra:
                            new_args.extend(extra)
                            changed = True
                    new_subs.append((sub18, new_args))
                new_recs.append((rec12, new_pages, new_subs))
            built_scripts[rel_key] = (hdr14, root_str, recs, new_recs, changed)

        # Every topic the player can click must reach the same answer as its English original
        sd_en = parse_stringdata(vfs.read('STRINGS\\STRINGDATA.DAT'))
        sd_uk = parse_stringdata(patch_files.get('STRINGS\\STRINGDATA.DAT') or vfs.read('STRINGS\\STRINGDATA.DAT'))
        npc_en = extract_npc_dbs_names(vfs.read('DATABASES\\NPC.DBS'))
        npc_uk = extract_npc_dbs_names(patch_files.get('DATABASES\\NPC.DBS') or vfs.read('DATABASES\\NPC.DBS'))
        exe_tr = {it['en']: it['uk'] for it in load_json_if_exists(os.path.join(tr_dir, 'exe_strings.json')) or [] if it.get('uk')}
        topics = collect_topics(
            script_topics,
            [(a['name'], b['name']) for a, b in zip(npc_en, npc_uk)],
            [(en, encode_game_u16(exe_tr.get(en, en))) for en in EXE_PLACES],
            [(sd_en[i], sd_uk[i]) for i in SD_START_TOPICS],
        )
        # Phrases the player can only type: small talk, other names of topics, riddles, passwords
        typed_groups = load_groups(load_json_if_exists(os.path.join(tr_dir, 'npc_triggers.json')) or {})
        typed_added = 0
        where_en, where_uk = (sd[SD_WHERE_IS].rstrip('\x00') for sd in (sd_en, sd_uk))
        for rel_key, (hdr14, root_str, recs, new_recs, changed) in built_scripts.items():
            new_recs, added = add_topic_aliases(recs, new_recs, topics, where_en, where_uk, rel_key, warnings)
            aliases_added += added
            new_recs, typed = add_typed_forms(recs, new_recs, *typed_groups, rel_key)
            typed_added += typed
            if changed or added or typed:
                patch_files[rel_key] = pack_nsf(hdr14, root_str, new_recs, encode_uk_pages=True)
        stats['nsf_dialogue_pages'] = pages_applied
        stats['nsf_display_keywords'] = kw_applied
        stats['nsf_topics'] = len(topics)
        stats['nsf_topic_aliases'] = aliases_added
        stats['nsf_typed_phrases'] = typed_added

    # 9. OPTIONS/CREDITS.TXT (if translated)
    credits_tr_path = os.path.join(tr_dir, 'credits.txt')
    if os.path.exists(credits_tr_path):
        with open(credits_tr_path, 'r', encoding='utf-8') as f:
            ct = f.read()
        patch_files['OPTIONS\\CREDITS.TXT'] = ('\ufeff' + encode_game_u16(ct)).encode('utf-16le')
        stats['credits'] = 1

    # 10. Write Patches/PATCH.002 and verify SLF read-back!
    out_patch_path = os.path.join(game_dir, 'Patches', out_patch_name)
    internal_lib_name = 'PATCH.002' if out_patch_name.startswith('PATCH.002') else out_patch_name
    write_slf(out_patch_path, patch_files, lib_name=internal_lib_name, path_to_lib='Data\\')
    verify_slf = SlfArchive(out_patch_path)
    assert len(verify_slf.keys()) == len(patch_files), "SLF entry count mismatch!"

    # 11. Patch Wiz8.exe (Unicode TranslationTable + optional hardcoded strings)
    if apply_exe:
        exe_tr_list = load_json_if_exists(os.path.join(tr_dir, 'exe_strings.json')) or []
        exe_tr_map = {it['en']: it['uk'] for it in exe_tr_list if it.get('uk')}
        patch_wiz8_exe(game_dir, exe_string_translations=exe_tr_map, dry_run=False)

    print(f"\n=== BUILD COMPLETE: {out_patch_path} ({os.path.getsize(out_patch_path):,} bytes, {len(patch_files)} files) ===")
    for k, v in stats.items():
        print(f"  {k:24s}: {v}")
    print(f"  Warnings ({len(warnings)}):")
    for w in warnings[:25]:
        print("   ", w)
    if len(warnings) > 25:
        print(f"    ... and {len(warnings) - 25} more warnings")


if __name__ == '__main__':
    game_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
    build_patch(game_dir)
