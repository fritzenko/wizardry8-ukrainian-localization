# -*- coding: utf-8 -*-
"""
Extract ALL translatable text from Wizardry 8 (Data/DATA.SLF + Patches/PATCH.001 + Wiz8.exe.orig)
into clean, structured JSON catalogs under uk_loc/data/extracted/.

Every extracted item carries exact source coordinates & byte/char limits so
build_patch.py can repack every binary format 100% losslessly and validate
every length limit before writing Patches/Patch.002.
"""

import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(__file__))
from slf import Wiz8Vfs
from formats import (
    FIXED_DBS_SPECS,
    NSF_DISPLAY_KW_OPCODES,
    NSF_BUTTON_OPCODE,
    NSF_MATCH_KW_OPCODES,
    extract_npc_dbs_names,
    parse_fixed_dbs,
    parse_msg_or_desc,
    parse_nsf,
    parse_stringdata,
)
from exe_patch import EXE_HARDCODED_STRINGS


def clean_monster_display(raw_name: str):
    """
    In MONSTERS.DBS, '#' begins an internal Sir-Tech comment/tag stripped at runtime
    (e.g. 'Pustulant Slime# $ 5' -> displayed 'Pustulant Slime', tag '# $ 5').
    Returns (display_text, tag_suffix).
    """
    idx = raw_name.find('#')
    if idx != -1:
        return raw_name[:idx].rstrip(), raw_name[idx:]
    return raw_name, ''


def extract_all(game_dir: str):
    vfs = Wiz8Vfs(game_dir)
    out_dir = os.path.join(game_dir, 'uk_loc', 'data', 'extracted')
    os.makedirs(out_dir, exist_ok=True)

    stats = {}

    # 1. STRINGS/STRINGDATA.DAT
    sd_raw = vfs.read('STRINGS\\STRINGDATA.DAT')
    sd_list = parse_stringdata(sd_raw)
    sd_items = []
    for idx, s in enumerate(sd_list):
        has_nul = s.endswith('\x00')
        core = s[:-1] if has_nul else s
        if core.strip():
            sd_items.append({'id': idx, 'en': core, 'has_nul': has_nul})
    with open(os.path.join(out_dir, 'stringdata.json'), 'w', encoding='utf-8') as f:
        json.dump(sd_items, f, ensure_ascii=False, indent=2)
    stats['stringdata.json'] = (len(sd_items), sum(len(x['en'].split()) for x in sd_items))

    # 2. Fixed-record .DBS files
    dbs_out = {}
    for dbs_key, (_, _, fields) in FIXED_DBS_SPECS.items():
        short = os.path.basename(dbs_key).lower().replace('.dbs', '')
        raw = vfs.read(dbs_key)
        recs = parse_fixed_dbs(raw, dbs_key)
        entries = []
        for r in recs:
            entry = {'id': r['id']}
            if 'code' in r:
                entry['code'] = r['code']
            has_any = False
            for fname, _, max_wchars, allow_full in fields:
                val = r[fname]
                if dbs_key == 'DATABASES\\MONSTERS.DBS':
                    disp, tag = clean_monster_display(val)
                    if disp.strip():
                        entry[fname] = disp
                        entry[f'{fname}_max'] = max_wchars - 1
                        has_any = True
                else:
                    if val.strip():
                        entry[fname] = val
                        entry[f'{fname}_max'] = max_wchars if allow_full else (max_wchars - 1)
                        has_any = True
            if has_any:
                entries.append(entry)
        dbs_out[short] = entries
        with open(os.path.join(out_dir, f'dbs_{short}.json'), 'w', encoding='utf-8') as f:
            json.dump(entries, f, ensure_ascii=False, indent=2)
        wcnt = sum(
            len(str(v).split())
            for e in entries
            for k, v in e.items()
            if k not in ('id', 'code') and not k.endswith('_max')
        )
        stats[f'dbs_{short}.json'] = (len(entries), wcnt)

    # 3. DATABASES/NPC.DBS
    npc_recs = extract_npc_dbs_names(vfs.read('DATABASES\\NPC.DBS'))
    npc_entries = []
    for r in npc_recs:
        e = {'id': r['id']}
        if r['name'].strip():
            e['name'] = r['name']; e['name_max'] = 29
        if r['rpc_short'].strip():
            e['rpc_short'] = r['rpc_short']; e['rpc_short_max'] = 9
        if r['rpc_full'].strip():
            e['rpc_full'] = r['rpc_full']; e['rpc_full_max'] = 19
        if len(e) > 1:
            npc_entries.append(e)
    with open(os.path.join(out_dir, 'dbs_npc.json'), 'w', encoding='utf-8') as f:
        json.dump(npc_entries, f, ensure_ascii=False, indent=2)
    stats['dbs_npc.json'] = (len(npc_entries), sum(len(e.get('name', '').split()) for e in npc_entries))

    # 4. DATABASES/ITEMDESC.DBS & SPELLDESC.DBS
    for dbs_key, out_name in [('DATABASES\\ITEMDESC.DBS', 'dbs_itemdesc.json'), ('DATABASES\\SPELLDESC.DBS', 'dbs_spelldesc.json')]:
        _, _, _, recs = parse_msg_or_desc(vfs.read(dbs_key))
        entries = []
        for idx, (_, txt) in enumerate(recs):
            has_nul = txt.endswith('\x00')
            core = txt[:-1] if has_nul else txt
            if core.strip():
                entries.append({'id': idx, 'en': core, 'has_nul': has_nul})
        with open(os.path.join(out_dir, out_name), 'w', encoding='utf-8') as f:
            json.dump(entries, f, ensure_ascii=False, indent=2)
        stats[out_name] = (len(entries), sum(len(x['en'].split()) for x in entries))

    # 5. MESSAGES/*.MSG (15 level message files)
    msg_files = {}
    msg_total_s = msg_total_w = 0
    for k in sorted(vfs.keys()):
        if k.startswith('MESSAGES\\') and k.endswith('.MSG'):
            _, _, _, recs = parse_msg_or_desc(vfs.read(k))
            items = []
            for idx, (_, txt) in enumerate(recs):
                has_nul = txt.endswith('\x00')
                core = txt[:-1] if has_nul else txt
                # Skip placeholder editor messages like "This is message 12 "
                if core.strip() and not core.strip().startswith('This is message '):
                    items.append({'id': idx, 'en': core, 'has_nul': has_nul})
            if items:
                msg_files[k] = items
                msg_total_s += len(items)
                msg_total_w += sum(len(x['en'].split()) for x in items)
    with open(os.path.join(out_dir, 'messages.json'), 'w', encoding='utf-8') as f:
        json.dump(msg_files, f, ensure_ascii=False, indent=2)
    stats['messages.json'] = (msg_total_s, msg_total_w)

    # 6. QUOTES/PCS/*.MSG (36 PC personality voice-quote files)
    quote_files = {}
    q_total_s = q_total_w = 0
    for k in sorted(vfs.keys()):
        if k.startswith('QUOTES\\') and k.endswith('.MSG'):
            _, _, _, recs = parse_msg_or_desc(vfs.read(k))
            items = []
            for idx, (_, txt) in enumerate(recs):
                has_nul = txt.endswith('\x00')
                core = txt[:-1] if has_nul else txt
                if core.strip() and core.strip() not in ('EMPTY', 'BLANK', 'NONE'):
                    items.append({'id': idx, 'en': core, 'has_nul': has_nul})
            if items:
                quote_files[k] = items
                q_total_s += len(items)
                q_total_w += sum(len(x['en'].split()) for x in items)
    with open(os.path.join(out_dir, 'quotes_pcs.json'), 'w', encoding='utf-8') as f:
        json.dump(quote_files, f, ensure_ascii=False, indent=2)
    stats['quotes_pcs.json'] = (q_total_s, q_total_w)

    # 7. NPC SCRIPTS/*.NSF (165 files -> dialogue pages + clickable keywords + keyword triggers!)
    nsf_dialogues = {}
    display_kws = Counter()
    match_kws = Counter()
    nsf_total_s = nsf_total_w = 0
    for k in sorted(vfs.keys()):
        if k.startswith('NPC SCRIPTS\\') and k.endswith('.NSF'):
            _, _, recs = parse_nsf(vfs.read(k))
            file_items = []
            for r_idx, (_, pages, subs) in enumerate(recs):
                if pages:
                    for p_idx, ptxt in enumerate(pages):
                        if ptxt.strip() and ptxt.strip() != 'EMPTY':
                            file_items.append({'r': r_idx, 'p': p_idx, 'en': ptxt})
                            nsf_total_s += 1
                            nsf_total_w += len(ptxt.split())
                for sub18, args in subs:
                    op = sub18[0]
                    if op in NSF_DISPLAY_KW_OPCODES:
                        for _, astr in args:
                            if astr:
                                display_kws[astr.decode('latin1')] += 1
                    elif op in NSF_MATCH_KW_OPCODES or op == NSF_BUTTON_OPCODE:
                        for _, astr in args:
                            if astr:
                                match_kws[astr.decode('latin1')] += 1
            if file_items:
                nsf_dialogues[k] = file_items
    with open(os.path.join(out_dir, 'npc_dialogues.json'), 'w', encoding='utf-8') as f:
        json.dump(nsf_dialogues, f, ensure_ascii=False, indent=2)
    stats['npc_dialogues.json'] = (nsf_total_s, nsf_total_w)

    # Save unique clickable display keywords & unique match keywords for glossary/keyword translation
    kw_data = {
        'display_keywords': sorted(display_kws.keys()),
        'match_keywords_top': [k for k, _ in match_kws.most_common()],
    }
    with open(os.path.join(out_dir, 'npc_keywords.json'), 'w', encoding='utf-8') as f:
        json.dump(kw_data, f, ensure_ascii=False, indent=2)
    stats['npc_keywords.json'] = (len(display_kws), len(match_kws))

    # 8. OPTIONS/CREDITS.TXT & Wiz8.exe hardcoded strings
    credits_txt = vfs.read('OPTIONS\\CREDITS.TXT').decode('utf-16')
    with open(os.path.join(out_dir, 'credits.txt'), 'w', encoding='utf-8') as f:
        f.write(credits_txt)
    exe_items = [{'en': en, 'max': mw - 1} for _, mw, en in EXE_HARDCODED_STRINGS]
    with open(os.path.join(out_dir, 'exe_strings.json'), 'w', encoding='utf-8') as f:
        json.dump(exe_items, f, ensure_ascii=False, indent=2)

    print("=== EXTRACTION SUMMARY ===")
    tot_s = tot_w = 0
    for fn, (cnt, wc) in stats.items():
        print(f"  {fn:24s}: {cnt:6d} entries, {wc:7d} words")
        if fn != 'npc_keywords.json':
            tot_s += cnt
            tot_w += wc
    print(f"  {'TOTAL':24s}: {tot_s:6d} entries, {tot_w:7d} words")


if __name__ == '__main__':
    game_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
    extract_all(game_dir)
