#!/usr/bin/env python3
"""
Nepali Text QC Script v3
========================
Simplified from v2: only needs the converted Unicode text and a true-value
file. No raw/pre-conversion file, no font-label file, no line-alignment
requirements between inputs.

  1. Single scattered single-character tokens are not checked/flagged at
     all (almost always stray punctuation/artifacts, not real mistakes).

  2. Each flagged mistake is reported with THREE fields:
       line          -- line number in the converted file
       converted text-- the word as it appears in the converted file
       true word     -- the closest match found in the true-value file,
                         or "(no match found)" if nothing close enough
                         exists, or "(mixed script)" for Devanagari words
                         with stray Latin/digit/symbol characters glued in

  3. The true-value file is treated as the dictionary (a human-verified
     correct version of the text, or just a big correct word list).
     Lookups are fuzzy-matched against the whole word set, so word
     order/position differences between the two files don't matter.

  4. The report shows ONLY the mistakes -- no summary stats block.

Usage:
    python nepali_qc_v3.py --converted out.txt --true correct.txt \\
        --output mistakes.txt
"""

import re
import argparse
import unicodedata
import difflib

# ---------------------------------------------------------------------------
# Character classification
# ---------------------------------------------------------------------------

DEVANAGARI_RANGES = [
    (0x0900, 0x097F),
    (0xA8E0, 0xA8FF),
    (0x1CD0, 0x1CFF),
]

DEVANAGARI_DIGITS = set('०१२३४५६७८९')

ALLOWED_PUNCTUATION = set(
    '‍।॥॰…,.;:!?"\'()[]{}<>-–—/\\|_+=*&^%$#@~` \t\n\r'
    '\u2018\u2019\u201C\u201D'
)


def normalize_word(word: str) -> str:
    word = unicodedata.normalize('NFC', word)
    for zw in ('\u200b', '\u200c', '\u200d', '\ufeff'):
        word = word.replace(zw, '')
    return word


def is_devanagari(ch: str) -> bool:
    cp = ord(ch)
    return any(start <= cp <= end for start, end in DEVANAGARI_RANGES)


def classify_char(ch: str) -> str:
    if ch.isspace():
        return 'space'
    if ch in ALLOWED_PUNCTUATION:
        return 'punct'
    if is_devanagari(ch) or ch in DEVANAGARI_DIGITS:
        return 'devanagari'
    if ch.isascii() and ch.isalpha():
        return 'latin'
    if ch.isascii() and ch.isdigit():
        return 'digit'
    return 'other_symbol'


WORD_SPLIT_RE = re.compile(r'\S+')


def strip_boundary_punct(token: str) -> str:
    start, end = 0, len(token)
    while start < end and classify_char(token[start]) == 'punct':
        start += 1
    while end > start and classify_char(token[end - 1]) == 'punct':
        end -= 1
    return token[start:end]


# Common Nepali postpositions / case markers -- stripped before dictionary
# lookup so inflected forms (घरमा, केटाले, etc.) match their headword.
COMMON_SUFFIXES = sorted(
    ['लाई', 'बाट', 'हरू', 'को', 'का', 'की', 'ले', 'मा', 'सम्म', 'सँग', 'देखि', 'द्वारा'],
    key=len, reverse=True
)


def strip_common_suffix(word: str):
    for suf in COMMON_SUFFIXES:
        if word.endswith(suf) and len(word) - len(suf) >= 2:
            return word[:-len(suf)]
    return None


# ---------------------------------------------------------------------------
# True-value dictionary loading
# ---------------------------------------------------------------------------

def load_true_dictionary(path: str):
    """
    Loads the true-value file and pools every word found in it (whether it's
    a one-word-per-line list or full sentences) into a normalized set.
    """
    words = set()
    with open(path, encoding='utf-8') as f:
        for line in f:
            for token in WORD_SPLIT_RE.findall(line):
                core = strip_boundary_punct(token)
                if core:
                    words.add(normalize_word(core))
    return words


def best_dictionary_match(word: str, dictionary: set, dict_list: list, cutoff: float = 0.72):
    """
    Returns (matched, suggestion) where:
      matched    -- True if `word` (or its de-suffixed stem) is an exact
                    dictionary hit
      suggestion -- the closest dictionary word found (exact match itself,
                    fuzzy match, or None if nothing close enough exists)
    """
    if word in dictionary:
        return True, word

    stem = strip_common_suffix(word)
    if stem is not None and stem in dictionary:
        return True, word  # correctly-inflected form of a real headword

    # Fuzzy fallback -- position/order independent, just closest by spelling.
    candidates = difflib.get_close_matches(word, dict_list, n=1, cutoff=cutoff)
    if not candidates:
        # try the stem too, in case the suffix is throwing off the match
        if stem is not None:
            candidates = difflib.get_close_matches(stem, dict_list, n=1, cutoff=cutoff)
    if candidates:
        return False, candidates[0]
    return False, None


# ---------------------------------------------------------------------------
# Line file loading
# ---------------------------------------------------------------------------

def load_lines(path: str):
    with open(path, encoding='utf-8') as f:
        return [line.rstrip('\n') for line in f]


# ---------------------------------------------------------------------------
# Main scan
# ---------------------------------------------------------------------------

def scan(converted_path, true_path):
    converted_lines = load_lines(converted_path)

    dictionary = load_true_dictionary(true_path)
    dict_list = list(dictionary)

    mistakes = []  # each: (line_no, converted, true_word)

    for line_no, line in enumerate(converted_lines, start=1):
        for raw_token in WORD_SPLIT_RE.findall(line):
            conv_token = strip_boundary_punct(raw_token)

            if not conv_token:
                continue

            # Rule 1: ignore lone scattered single characters entirely.
            if len(conv_token) <= 1:
                continue

            conv_norm = normalize_word(conv_token)

            # Mixed-script check: Devanagari word with stray Latin/digit/
            # symbol glued in is always a mistake, regardless of what the
            # true-value dictionary says.
            counts = {'latin': 0, 'digit': 0, 'other_symbol': 0, 'devanagari': 0}
            for ch in conv_norm:
                cat = classify_char(ch)
                if cat in counts:
                    counts[cat] += 1

            has_dev = counts['devanagari'] > 0
            is_mixed = has_dev and (counts['latin'] or counts['digit'] or counts['other_symbol'])

            if is_mixed:
                mistakes.append((line_no, conv_token, "(mixed script)"))
                continue

            # Skip words with no Devanagari at all (pure English/numbers --
            # nothing to check against a Nepali true-value dictionary).
            if not has_dev:
                continue

            matched, suggestion = best_dictionary_match(conv_norm, dictionary, dict_list)
            if not matched:
                true_word = suggestion if suggestion else "(no match found)"
                mistakes.append((line_no, conv_token, true_word))

    return mistakes


def write_report(mistakes, output_path):
    with open(output_path, 'w', encoding='utf-8') as f:
        if not mistakes:
            f.write("No mistakes found.\n")
            return
        for line_no, converted, true_word in mistakes:
            f.write(
                f"line {line_no} | converted: '{converted}' | true: '{true_word}'\n"
            )


def main():
    parser = argparse.ArgumentParser(
        description="QC checker v3: compares converted Nepali text against a "
                    "true-value word file, fuzzy-matched, mistakes only."
    )
    parser.add_argument('--converted', '-c', required=True,
                        help="Path to the auto-converted Unicode .txt file")
    parser.add_argument('--true', '-t', required=True,
                        help="Path to the true-value file (correct words/sentences)")
    parser.add_argument('--output', '-o', required=True,
                        help="Path to write the mistake report")
    args = parser.parse_args()

    mistakes = scan(args.converted, args.true)
    write_report(mistakes, args.output)

    print(f"Found {len(mistakes)} mistake(s).")
    print(f"Report written to '{args.output}'.")


if __name__ == '__main__':
    main()