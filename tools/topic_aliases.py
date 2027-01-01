# -*- coding: utf-8 -*-
"""
Makes every Ukrainian conversation topic reach the same NPC answer as its English original.

How Wiz8.exe (Steam) resolves a topic, from the disassembly:
  - 0x528F60 strips the characters ! ? @ # $ , . " : from the phrase (NOT from the script triggers).
  - 0x525E80 returns the FIRST record that has an opcode-4 trigger equal to the phrase.
    0x402920 compares without case: A-Z in the original, Cyrillic too after exe_input.py.
  - 0x5743B0 tries the whole phrase, then adjacent word pairs, then single words.
    Three or more matching single words give record 32 ("too many parameters").
  - The "Where" button builds the phrase with STRINGDATA[1898] ("Where is %s") and only the
    whole phrase is looked up in the script.

English topics often match by one word only ("Sgt. Balbrak" -> BALBRAK). Ukrainian words are
inflected, so that fallback does not work for them. Instead, the exact Ukrainian phrase is added
to the trigger that the English topic reaches.

A topic gets into the list from four places:
  - script opcodes 25-28                    - NPC names (NPC.DBS)
  - place names stored in Wiz8.exe          - the two starting topics, STRINGDATA[2023] and [2024]

The player can also type a phrase (Cyrillic typing is added by exe_input.py). npc_triggers.json gives
Ukrainian forms for the English phrases the scripts understand:
  - "topics"  - forms added to the opcode-4 trigger that the English phrase reaches, and to "where is" triggers;
  - "answers" - forms only for typed answers (opcode 19 and its opcode-6 branches): riddles, passwords.
    "topics" are used there as well.
Keys and values are lists separated by "|". The first English phrase known to a script decides the record.

All strings here are in the game's own form: CP1251 bytes widened to U+0000..U+00FF.
"""

import struct
from typing import Dict, Iterable, List, Optional, Tuple

from exe_input import fold_table

OP_TRIGGER, OP_BUTTONS, OP_BRANCH, OP_TYPED = 4, 5, 6, 19
FOLD = {c: low for c, low in enumerate(fold_table())}
STRIPPED_CHARS = '!?@#$,.":'
TOO_MANY_WORDS = -2
MAX_ARGS = 250  # the argument count is one byte

SD_WHERE_IS = 1898
SD_START_TOPICS = (2023, 2024)
# Only compared with what the player typed, with the English lengths hard-coded at 0x5744B0..0x5747B8
# (join, recruit, where is, where are, where's, talk about). A translation makes the commands dead.
SD_COMPARE_ONLY = range(1899, 1905)

# Table at 0x61B788: entering a level adds its name as a topic (0x5777C0)
EXE_PLACES = ('Monastery', 'Arnika', 'Trynton', 'Swamp', "Marten's Bluff", 'Mine Tunnels', 'Sea Caves',
              'Bayjin', 'Rapax Castle', 'Rapax Rift', 'Mt. Gigas', 'Ascension Peak', 'Rapax Away Camp',
              'Cosmic Circle')

# "Where is X" triggers of the scripts and the Ukrainian questions that replace them
EN_WHERE = ("where is ", "where is the ", "where are ", "where are the ", "where's ", "where's the ")
UK_WHERE = ('де ', 'де знаходиться ', 'де знайти ')

Trigger = Tuple[int, int]  # record index, sub-op index
Groups = List[Tuple[List[str], List[str]]]  # English phrases, Ukrainian forms


def strip_phrase(s: str) -> str:
    return ''.join(c for c in s if c not in STRIPPED_CHARS)


def fold(s: str) -> str:
    return s.translate(FOLD)


def first_triggers(recs) -> Dict[str, Trigger]:
    out: Dict[str, Trigger] = {}
    for r_idx, (_, _, subs) in enumerate(recs):
        for s_idx, (sub18, args) in enumerate(subs):
            if sub18[0] == OP_TRIGGER:
                for _, astr in args:
                    if astr:
                        out.setdefault(fold(astr.decode('latin1')), (r_idx, s_idx))
    return out


def find_phrase(trigs: Dict[str, Trigger], phrase: str) -> Optional[Trigger]:
    return trigs.get(fold(strip_phrase(phrase)))


def find_topic(trigs: Dict[str, Trigger], topic: str):
    """Trigger, None (no answer) or TOO_MANY_WORDS, in the order used by 0x5743B0."""
    hit = find_phrase(trigs, topic)
    if hit:
        return hit
    words = [fold(w) for w in strip_phrase(topic).split(' ') if w]
    for a, b in zip(words, words[1:]):
        if f'{a} {b}' in trigs:
            return trigs[f'{a} {b}']
    hits = [trigs[w] for w in words if w in trigs]
    if len(hits) > 2:
        return TOO_MANY_WORDS
    return hits[0] if hits else None


def collect_topics(script_pairs: Iterable[Tuple[str, str]], npc_pairs: Iterable[Tuple[str, str]],
                   place_pairs: Iterable[Tuple[str, str]], start_pairs: Iterable[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """Unique (English, Ukrainian) topic names. Names left in English need no alias."""
    seen = {}
    for pairs in (script_pairs, npc_pairs, place_pairs, start_pairs):
        for en, uk in pairs:
            en, uk = en.rstrip('\0'), uk.rstrip('\0')
            if strip_phrase(en).strip() and strip_phrase(uk).strip() and en != uk:
                seen[(en, uk)] = None
    return list(seen)


def add_topic_aliases(en_recs, recs, topics, where_en: str, where_uk: str, ctx: str, warnings: list):
    """Return (new records, number of aliases added). `recs` must have the same layout as `en_recs`."""
    en_trigs = first_triggers(en_recs)
    uk_trigs = first_triggers(recs)
    extra: Dict[Trigger, List[bytes]] = {}

    def bind(phrase: str, target: Trigger):
        key = fold(strip_phrase(phrase))
        present = uk_trigs.get(key)
        if present is None or present[0] > target[0]:
            extra.setdefault(target, []).append(strip_phrase(phrase).encode('latin1'))
            uk_trigs[key] = target
        elif present[0] != target[0]:
            warnings.append(f"[TOPIC CLASH] {ctx}: {phrase!r} is taken by record {present[0]}, English uses {target[0]}")

    for en, uk in topics:
        target = find_topic(en_trigs, en)
        if target and target != TOO_MANY_WORDS:
            bind(uk, target)
        target = find_phrase(en_trigs, where_en.replace('%s', en))
        if target:
            bind(where_uk.replace('%s', uk), target)

    return append_args(recs, extra, ctx)


def append_args(recs, extra: Dict[Trigger, List[bytes]], ctx: str):
    """Return (new records, number of added arguments)."""
    if not extra:
        return recs, 0
    out = []
    for r_idx, (rec12, pages, subs) in enumerate(recs):
        new_subs = []
        for s_idx, (sub18, args) in enumerate(subs):
            add = extra.get((r_idx, s_idx))
            if add:
                assert len(args) + len(add) <= MAX_ARGS, f"{ctx}[{r_idx}]: too many phrases"
                template = next(arg8 for arg8, astr in args if astr)
                args = list(args) + [(template, a) for a in add]
            new_subs.append((sub18, args))
        out.append((rec12, pages, new_subs))
    return out, sum(map(len, extra.values()))


def load_groups(data: dict) -> Tuple[Groups, Groups]:
    """npc_triggers.json -> (groups for topics, groups for typed answers)."""
    def parse(section):
        return [([k.strip().lower() for k in en.split('|')],
                 [f.strip().encode('cp1251').decode('latin1') for f in uk.split('|')])
                for en, uk in data.get(section, {}).items()]
    topics = parse('topics')
    return topics, parse('answers') + topics


def topic_targets(en_trigs: Dict[str, Trigger], groups: Groups) -> Iterable[Tuple[str, Trigger]]:
    """(Ukrainian phrase, trigger of its English original), the most important first."""
    for keys, forms in groups:
        target = next((en_trigs[k] for k in keys if k in en_trigs), None)
        if target:
            for form in forms:
                yield fold(strip_phrase(form)), target
        target = next((en_trigs[w + k] for k in keys for w in EN_WHERE if w + k in en_trigs), None)
        if target:
            for form in forms:
                for w in UK_WHERE:
                    yield fold(strip_phrase(w.encode('cp1251').decode('latin1') + form)), target


def typed_question(subs) -> Optional[int]:
    """Index of the sub-op whose arguments 0x529300 compares with the answer: the first 5 or 19."""
    return next((i for i, (s, _) in enumerate(subs) if s[0] in (OP_BUTTONS, OP_TYPED)), None)


def answer_branch(subs, answer: str) -> Optional[int]:
    """Sub-op chosen for an answer, as in 0x529300. Branch type: 1 - any right answer, 2 - wrong, 3 - listed."""
    question = typed_question(subs)
    kind = lambda s: struct.unpack_from('<I', s, 9)[0]
    has = lambda args: any(a and fold(a.decode('latin1')) == fold(answer) for _, a in args)
    branches = [(i, kind(s), args) for i, (s, args) in enumerate(subs) if s[0] == OP_BRANCH]
    if has(subs[question][1]):
        return next((i for i, k, args in branches if k == 3 and has(args)),
                    next((i for i, k, _ in branches if k == 1), None))
    return next((i for i, k, _ in branches if k == 2), None)


def answer_targets(en_subs, groups: Groups) -> Iterable[Tuple[str, str]]:
    """(Ukrainian answer, English answer it stands for) for a record with a typed question."""
    question = typed_question(en_subs)
    if question is None or en_subs[question][0][0] != OP_TYPED:
        return
    # A few English answers have no branch ("Sparkle" as an EWAXX login): the popup closes and nothing
    # happens. Ukrainian forms are not added for them, so the player gets the "wrong answer" reply.
    known = {fold(a.decode('latin1')) for _, a in en_subs[question][1]
             if a and answer_branch(en_subs, a.decode('latin1')) is not None}
    seen = set()
    for keys, forms in groups:
        key = next((k for k in keys if k in known), None)
        for form in forms if key else ():
            if fold(form) not in seen:
                seen.add(fold(form))
                yield form, key


def add_typed_forms(en_recs, recs, topic_groups: Groups, answer_groups: Groups, ctx: str):
    """Add the forms from npc_triggers.json. Phrases that already have an answer keep it."""
    extra: Dict[Trigger, List[bytes]] = {}
    trigs = first_triggers(recs)
    for phrase, target in topic_targets(first_triggers(en_recs), topic_groups):
        if phrase not in trigs:
            trigs[phrase] = target
            extra.setdefault(target, []).append(phrase.encode('latin1'))
    for r_idx, ((_, _, en_subs), (_, _, subs)) in enumerate(zip(en_recs, recs)):
        question = typed_question(subs)
        for form, key in answer_targets(en_subs, answer_groups):
            has = lambda args, s: any(a and fold(a.decode('latin1')) == fold(s) for _, a in args)
            if has(subs[question][1], form):
                continue
            extra.setdefault((r_idx, question), []).append(form.encode('latin1'))
            branch = answer_branch(en_subs, key)
            if has(en_subs[branch][1], key):
                extra.setdefault((r_idx, branch), []).append(form.encode('latin1'))
    return append_args(recs, extra, ctx)


def check_typed(en_recs, recs, topics, topic_groups: Groups, answer_groups: Groups, ctx: str) -> List[str]:
    """Every Ukrainian phrase from npc_triggers.json must do what one of its English originals does.
    If the phrase is also a clickable topic, the topic decides ("Savant Henchman" gives the SAVANT answer)."""
    errors = []
    en_trigs, trigs = first_triggers(en_recs), first_triggers(recs)
    want: Dict[str, set] = {}
    for phrase, target in topic_targets(en_trigs, topic_groups):
        want.setdefault(phrase, set()).add(target[0])
    for en, uk in topics:
        target = find_topic(en_trigs, en)
        if target and target != TOO_MANY_WORDS and fold(strip_phrase(uk)) in want:
            want[fold(strip_phrase(uk))].add(target[0])
    for phrase, records in want.items():
        got = trigs.get(phrase)
        if not got or got[0] not in records:
            errors.append(f"[LOST PHRASE] {ctx}: {phrase!r} -> {got and got[0]}, expected one of {sorted(records)}")
    for phrase, target in en_trigs.items():
        if trigs.get(phrase, (None,))[0] != target[0]:
            errors.append(f"[LOST ENGLISH] {ctx}: {phrase!r} -> {trigs.get(phrase)}, expected record {target[0]}")
    for r_idx, ((_, _, en_subs), (_, _, subs)) in enumerate(zip(en_recs, recs)):
        question = typed_question(en_subs)
        if question is None or en_subs[question][0][0] != OP_TYPED:
            continue
        for _, a in en_subs[question][1]:
            if a and answer_branch(en_subs, a.decode('latin1')) != answer_branch(subs, a.decode('latin1')):
                errors.append(f"[LOST ANSWER] {ctx}[{r_idx}]: {a!r}")
        forms = list(answer_targets(en_subs, answer_groups))
        codes = [a.decode('latin1') for _, a in en_subs[question][1] if a]
        if not forms and not all(any(c.isdigit() for c in a) for a in codes):  # HPI0U1 is the same in both languages
            errors.append(f"[NO UKRAINIAN ANSWER] {ctx}[{r_idx}]: {codes}")
        for form, key in forms:
            if answer_branch(subs, form) != answer_branch(en_subs, key):
                errors.append(f"[LOST ANSWER] {ctx}[{r_idx}]: {form!r} is not accepted as {key!r}")
    return errors


def check_script(en_recs, recs, topics, where_en: str, where_uk: str, ctx: str) -> List[str]:
    """Problems in one built script: topics that lost their answer and broken answer buttons."""
    errors = []
    en_trigs, trigs = first_triggers(en_recs), first_triggers(recs)
    rec_of = lambda t: t[0] if isinstance(t, tuple) else t
    for en, uk in topics:
        want, got = find_topic(en_trigs, en), find_topic(trigs, uk)
        if want and want != TOO_MANY_WORDS and rec_of(want) != rec_of(got):
            errors.append(f"[LOST TOPIC] {ctx}: {en!r} -> record {rec_of(want)}, Ukrainian -> {rec_of(got)}")
        want, got = (find_phrase(en_trigs, where_en.replace('%s', en)),
                     find_phrase(trigs, where_uk.replace('%s', uk)))
        if want and rec_of(want) != rec_of(got):
            errors.append(f"[LOST WHERE] {ctx}: {en!r} -> record {rec_of(want)}, Ukrainian -> {rec_of(got)}")
    for r_idx, ((_, _, en_subs), (_, _, subs)) in enumerate(zip(en_recs, recs)):
        for s_idx, ((en_sub, en_args), (sub18, args)) in enumerate(zip(en_subs, subs)):
            if sub18[0] != 5:
                continue
            # 0x5DA8B0 keeps button ids in a 3-element array: more buttons crash the game
            if len(args) != len(en_args) or len(args) > 3:
                errors.append(f"[BUTTONS] {ctx}[{r_idx}]: {len(args)} buttons, English has {len(en_args)}, limit is 3")
                continue
            # A button answers with its label, so the label must lead to the same branch as in English
            branch = lambda rs, label: [i for i, (s, a) in enumerate(rs) if s[0] == 6 and any(
                x and fold(x.decode('latin1')) == fold(label.decode('latin1')) for _, x in a)]
            for (_, en_label), (_, label) in zip(en_args, args):
                if branch(en_subs, en_label) != branch(subs, label):
                    errors.append(f"[BUTTONS] {ctx}[{r_idx}]: label {label!r} does not select the branch of {en_label!r}")
                if label == en_label:
                    errors.append(f"[BUTTONS] {ctx}[{r_idx}]: label {label!r} is not translated")
    return errors
