#!/usr/bin/env python3
"""
Nepali Text QC Script
======================
Checks a Preeti -> Unicode converted Nepali text file for:

  1. MIXED_SCRIPT errors: a Devanagari (Nepali) word that has stray Latin
     letters, ASCII digits, or leftover symbols glued into it. This is the
     single most common artifact of Preeti->Unicode conversion, because
     Preeti is a font hack (it maps Nepali glyphs onto Latin keyboard
     positions), not a real Unicode encoding -- so any character the
     converter didn't recognize gets left behind as-is: an English letter,
     a digit, a smart-quote/em-dash type symbol, a private-use-area glyph,
     a Wingdings-style icon, or any other odd character (like the ones
     found under Insert > Symbol > More Symbols in MS Word).

  2. NOT_IN_DICTIONARY (optional): a pure-Devanagari word that isn't found
     in a supplied Nepali word list -- a secondary, weaker signal for
     possible spelling / conversion mistakes.

Usage:
    python nepali_qc.py --input converted.txt --output mistakes.txt
    (looks for nep_dict.sqlite3 next to the script automatically, if present)

    python nepali_qc.py --input converted.txt --output mistakes.txt --dictionary nep_dict.sqlite3
    python nepali_qc.py --input converted.txt --output mistakes.txt --dictionary nepali_words.txt
    python nepali_qc.py --input converted.txt --output mistakes.txt --no-dictionary
"""

import re
import sqlite3
import argparse
import unicodedata
from pathlib import Path

# ---------------------------------------------------------------------------
# Character classification
# ---------------------------------------------------------------------------

# Core Devanagari block (covers Nepali) + Devanagari Extended + Vedic Extensions
DEVANAGARI_RANGES = [
    (0x0900, 0x097F),   # Devanagari
    (0xA8E0, 0xA8FF),   # Devanagari Extended
    (0x1CD0, 0x1CFF),   # Vedic Extensions (rare, but harmless to include)
]

# Devanagari digits (०-९) -- legitimate Nepali numerals, not an error
DEVANAGARI_DIGITS = set('०१२३४५६७८९')

# Punctuation/whitespace that's fine touching a Nepali word and should NOT
# be flagged (danda, common punctuation, brackets, dashes, curly quotes, etc.)
ALLOWED_PUNCTUATION = set(
    '‍।॥॰…,.;:!?"\'()[]{}<>-–—/\\|_+=*&^%$#@~` \t\n\r'
    '\u2018\u2019\u201C\u201D'  # ‘ ’ “ ” -- smart/curly quotes
)


def normalize_word(word: str) -> str:
    """
    NFC-normalize and strip zero-width characters (ZWJ/ZWNJ/ZWSP/BOM).
    The nep_dict.sqlite3 word list has a few entries with stray zero-width
    joiners baked in (e.g. 'अं\u200dग्रेज'), and Preeti->Unicode converters
    can leave similar artifacts in the source text, so both sides need the
    same normalization or lookups will silently fail to match.
    """
    word = unicodedata.normalize('NFC', word)
    for zw in ('\u200b', '\u200c', '\u200d', '\ufeff'):
        word = word.replace(zw, '')
    return word


def is_devanagari(ch: str) -> bool:
    cp = ord(ch)
    return any(start <= cp <= end for start, end in DEVANAGARI_RANGES)


def classify_char(ch: str) -> str:
    """Classify a single character into a coarse bucket."""
    if ch.isspace():
        return 'space'
    # NOTE: check punctuation before the Devanagari range test -- the danda
    # (।, U+0964) and double danda (॥, U+0965) technically fall inside the
    # Devanagari Unicode block but function as punctuation, not letters.
    if ch in ALLOWED_PUNCTUATION:
        return 'punct'
    if is_devanagari(ch) or ch in DEVANAGARI_DIGITS:
        return 'devanagari'
    if ch.isascii() and ch.isalpha():
        return 'latin'
    if ch.isascii() and ch.isdigit():
        return 'digit'
    # Anything else: stray symbols left over from a bad Preeti conversion
    # (symbol-font glyphs, curly quotes mapped wrong, private-use-area
    # codepoints, emoji, MS-Word "more symbols" characters, etc.)
    return 'other_symbol'


# ---------------------------------------------------------------------------
# Word extraction & analysis
# ---------------------------------------------------------------------------

WORD_SPLIT_RE = re.compile(r'\S+')


def strip_boundary_punct(token: str) -> str:
    """Strip leading/trailing punctuation from a token, keep the core."""
    start, end = 0, len(token)
    while start < end and classify_char(token[start]) == 'punct':
        start += 1
    while end > start and classify_char(token[end - 1]) == 'punct':
        end -= 1
    return token[start:end]


def analyze_word(core: str):
    counts = {'devanagari': 0, 'latin': 0, 'digit': 0, 'other_symbol': 0, 'punct': 0}
    for ch in core:
        cat = classify_char(ch)
        if cat in counts:
            counts[cat] += 1
    return counts


# Common Nepali postpositions / case markers (विभक्ति). These attach
# directly onto a noun (कोठा+मा, राम+ले, केटा+को, घर+बाट, केटी+लाई) and are
# not part of the dictionary headword, so a correctly-spelled word carrying
# one of these will otherwise show up as a spurious NOT_IN_DICTIONARY hit.
# Sorted longest-first so 'लाई' is tried before a shorter false match.
COMMON_SUFFIXES = sorted(
    ['लाई', 'बाट', 'हरू', 'को', 'का', 'की', 'ले', 'मा', 'सम्म', 'सँग', 'देखि', 'द्वारा'],
    key=len, reverse=True
)


def strip_common_suffix(word: str):
    """
    If `word` ends with a common postposition/case-marker suffix, return the
    stem (word with the suffix removed). Otherwise return None.
    Requires at least 2 characters left in the stem to avoid over-stripping
    very short words.
    """
    for suf in COMMON_SUFFIXES:
        if word.endswith(suf) and len(word) - len(suf) >= 2:
            return word[:-len(suf)]
    return None


def in_dictionary(word: str, dictionary: set) -> bool:
    """
    Check `word` against the dictionary, falling back to a common-suffix-
    stripped form so inflected words (घरमा, केटाले, स्कूलबाट, etc.) aren't
    flagged just because the dictionary only has the bare headword.
    """
    if word in dictionary:
        return True
    stem = strip_common_suffix(word)
    if stem is not None and stem in dictionary:
        return True
    return False


def load_dictionary(path: str):
    """
    Load a Nepali word set for the dictionary check.

    - .sqlite3 / .db files: assumed to be in the anuragregmi/nepali_dictionary
      `nep_dict.sqlite3` format, i.e. a `word` table with a `value` column
      holding each headword.
    - anything else: treated as a plain text file, one word per line.
    """
    words = set()
    suffix = Path(path).suffix.lower()

    if suffix in ('.sqlite3', '.db', '.sqlite'):
        conn = sqlite3.connect(path)
        try:
            cur = conn.execute("SELECT value FROM word")
            for (value,) in cur.fetchall():
                if value:
                    words.add(normalize_word(value.strip()))
        finally:
            conn.close()
    else:
        with open(path, encoding='utf-8') as f:
            for line in f:
                w = line.strip()
                if w:
                    words.add(normalize_word(w))

    return words


# ---------------------------------------------------------------------------
# Main scan
# ---------------------------------------------------------------------------

def group_key_for(word: str) -> str:
    """
    The key used to group a flagged word with other surface forms that share
    the same root -- e.g. केटाले / केटाको / केटालाई should all collapse
    under केटा. Falls back to the word itself if no common suffix applies.
    """
    stem = strip_common_suffix(word)
    return stem if stem is not None else word


def scan_file(input_path: str, dictionary_path: str = None):
    dictionary = load_dictionary(dictionary_path) if dictionary_path else None
    # key: (issue_type, group_key) -> {
    #     'variants': { surface_word: {'detail': str, 'lines': [line_no, ...]} }
    # }
    groups = {}

    def record(word, issue_type, detail, line_no):
        key = (issue_type, group_key_for(word))
        group = groups.setdefault(key, {'variants': {}})
        variant = group['variants'].setdefault(word, {'detail': detail, 'lines': []})
        variant['lines'].append(line_no)

    with open(input_path, encoding='utf-8') as f:
        for line_no, line in enumerate(f, start=1):
            for token in WORD_SPLIT_RE.findall(line):
                core = strip_boundary_punct(token)
                if not core:
                    continue

                counts = analyze_word(core)
                has_dev = counts['devanagari'] > 0
                has_latin = counts['latin'] > 0
                has_digit = counts['digit'] > 0
                has_symbol = counts['other_symbol'] > 0

                if has_dev and (has_latin or has_digit or has_symbol):
                    bad_chars = sorted(set(
                        ch for ch in core
                        if classify_char(ch) in ('latin', 'digit', 'other_symbol')
                    ))
                    detail = "mixed with: " + ' '.join(
                        f"'{c}'(U+{ord(c):04X})" for c in bad_chars
                    )
                    record(core, 'MIXED_SCRIPT', detail, line_no)
                    continue  # a broken word -- skip the dictionary check

                if has_dev and not has_latin and not has_digit and not has_symbol:
                    if dictionary is not None and not in_dictionary(normalize_word(core), dictionary):
                        record(core, 'NOT_IN_DICTIONARY', '', line_no)

    return groups


def _format_positions(lines):
    return f"line {lines[0]}" if len(lines) == 1 else \
        "lines " + ', '.join(str(n) for n in lines)


def write_report(groups, output_path: str, input_path: str):
    # Sort: MIXED_SCRIPT first (more reliable signal), then NOT_IN_DICTIONARY;
    # within each type, sort by the earliest line number the group appears on.
    type_order = {'MIXED_SCRIPT': 0, 'NOT_IN_DICTIONARY': 1}

    def earliest_line(group):
        return min(v['lines'][0] for v in group['variants'].values())

    def sort_key(item):
        (issue_type, group_key), group = item
        return (type_order.get(issue_type, 99), earliest_line(group), group_key)

    ordered = sorted(groups.items(), key=sort_key)

    total_variants = sum(len(g['variants']) for _, g in ordered)
    total_occurrences = sum(
        len(v['lines']) for _, g in ordered for v in g['variants'].values()
    )

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write("Nepali Text QC Report\n")
        f.write(f"Source file: {input_path}\n")
        f.write(f"Grouped word roots flagged: {len(ordered)}\n")
        f.write(f"Distinct surface forms: {total_variants}\n")
        f.write(f"Total occurrences: {total_occurrences}\n")
        f.write("=" * 60 + "\n\n")

        for (issue_type, group_key), group in ordered:
            variants = group['variants']

            if len(variants) == 1:
                # Only one surface form -- no need for a nested list.
                word, data = next(iter(variants.items()))
                positions = _format_positions(data['lines'])
                f.write(f"'{word}'  [{issue_type}]  ({positions})")
                if data['detail']:
                    f.write(f"  -> {data['detail']}")
                f.write("\n")
            else:
                # Multiple surface forms sharing the same root -- group them
                # under one header so repeated variants aren't read one by one.
                f.write(f"'{group_key}...'  [{issue_type}]  ({len(variants)} forms)\n")
                for word, data in sorted(variants.items(), key=lambda kv: kv[1]['lines'][0]):
                    positions = _format_positions(data['lines'])
                    f.write(f"    - '{word}'  ({positions})")
                    if data['detail']:
                        f.write(f"  -> {data['detail']}")
                    f.write("\n")
            f.write("\n" if len(variants) > 1 else "")


def main():
    parser = argparse.ArgumentParser(
        description="QC checker for Preeti->Unicode converted Nepali text."
    )
    parser.add_argument('--input', '-i', required=True, help="Path to the converted .txt file")
    parser.add_argument('--output', '-o', required=True, help="Path to write the mistake report")
    parser.add_argument('--dictionary', '-d', default=None,
                         help="Path to a Nepali dictionary: either nep_dict.sqlite3 "
                              "(anuragregmi/nepali_dictionary format) or a plain text "
                              "word list, one word per line. If omitted, the script "
                              "looks for 'nep_dict.sqlite3' next to this script and "
                              "uses it automatically if found.")
    parser.add_argument('--no-dictionary', action='store_true',
                         help="Skip the dictionary check entirely, even if "
                              "nep_dict.sqlite3 is found automatically.")
    args = parser.parse_args()

    dictionary_path = args.dictionary
    if dictionary_path is None and not args.no_dictionary:
        auto_path = Path(__file__).resolve().parent / 'nep_dict.sqlite3'
        if auto_path.exists():
            dictionary_path = str(auto_path)
            print(f"Using dictionary: {dictionary_path}")

    groups = scan_file(args.input, dictionary_path)
    write_report(groups, args.output, args.input)

    total_variants = sum(len(g['variants']) for g in groups.values())
    total_occurrences = sum(
        len(v['lines']) for g in groups.values() for v in g['variants'].values()
    )
    print(f"Scanned '{args.input}'.")
    print(f"Found {len(groups)} grouped root(s), {total_variants} surface form(s), "
          f"{total_occurrences} total occurrence(s).")
    print(f"Report written to '{args.output}'.")


if __name__ == '__main__':
    main()