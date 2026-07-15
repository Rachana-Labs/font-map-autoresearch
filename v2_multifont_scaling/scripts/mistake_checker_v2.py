#!/usr/bin/env python3
"""
Nepali Text QC Script v2
========================
Builds on the original nepali_qc.py, changed as follows:

  1. Single scattered single-character tokens are no longer checked/flagged
     at all (they're almost always stray punctuation/artifacts, not real
     conversion mistakes).

  2. Every flagged mistake is reported with FOUR fields:
       font          -- Nepali font name(s) used on that PDF line
                         (from the "_fonts.txt" file written by
                         pdf_to_text_v2.py)
       parsed text   -- the raw, pre-conversion glyph text for that word
                         (from the "_english.txt" file)
       converted text-- the auto-converted Unicode word (from the main
                         converted .txt file)
       true word     -- the closest match found in the true-value file,
                         or "(no match found)" if nothing close enough
                         exists in it

  3. Instead of a general Nepali dictionary, this version treats a
     TRUE-VALUE file (a human-verified correct version of the text, or
     just a big correct word list) as the dictionary. It does NOT rely on
     the true-value file and the converted file being aligned line-by-line
     or word-by-word -- lookups are done with fuzzy string matching against
     the whole word set, so word order/position differences don't matter.

  4. The report shows ONLY the mistakes -- no summary stats block, no
     NOT_IN_DICTIONARY-vs-MIXED_SCRIPT categorization, just one line per
     real mistake.

Inputs are three line-aligned files (all produced together by
pdf_to_text_v2.py, so line N in one corresponds to line N in the others):

    --converted   the main auto-converted Unicode .txt file
    --raw         the "_english.txt" raw pre-conversion file
    --fonts       the "_fonts.txt" per-line font-label file (optional)

Plus:

    --true        the true-value file: one correct word per line, OR
                   full correct sentences/paragraphs (all words in it are
                   pooled into one dictionary set either way)
    --output      where to write the mistake report

Usage:
    python nepali_qc_v2.py --converted out.txt --raw out_english.txt \\
        --fonts out_fonts.txt --true correct.txt --output mistakes.txt
"""

import re
import argparse
import unicodedata
import difflib
from pathlib import Path

# ---------------------------------------------------------------------------
# Character classification (unchanged from v1)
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
# Line file loading / alignment
# ---------------------------------------------------------------------------

def load_lines(path: str):
    with open(path, encoding='utf-8') as f:
        return [line.rstrip('\n') for line in f]


# ---------------------------------------------------------------------------
# Main scan
# ---------------------------------------------------------------------------

def scan(converted_path, raw_path, fonts_path, true_path):
    converted_lines = load_lines(converted_path)
    raw_lines = load_lines(raw_path)
    fonts_lines = load_lines(fonts_path) if fonts_path else None

    n_lines = min(len(converted_lines), len(raw_lines))
    if len(converted_lines) != len(raw_lines):
        print(f"Warning: converted file has {len(converted_lines)} lines but "
              f"raw file has {len(raw_lines)} lines -- comparing the first "
              f"{n_lines} lines only.")

    dictionary = load_true_dictionary(true_path)
    dict_list = list(dictionary)

    mistakes = []  # each: (line_no, font, parsed, converted, true_word)

    for line_no in range(n_lines):
        conv_tokens = WORD_SPLIT_RE.findall(converted_lines[line_no])
        raw_tokens = WORD_SPLIT_RE.findall(raw_lines[line_no])

        font_label = "unknown"
        if fonts_lines is not None and line_no < len(fonts_lines):
            font_label = fonts_lines[line_no].strip() or "unknown"

        # Positional pairing WITHIN the line only -- raw/converted come from
        # the same word list in the same pipeline run, so they line up here.
        # (This is separate from the true-value lookup below, which is
        # fuzzy/order-independent as requested.)
        pair_count = min(len(conv_tokens), len(raw_tokens))
        if len(conv_tokens) != len(raw_tokens):
            print(f"Warning: line {line_no + 1} has {len(conv_tokens)} converted "
                  f"word(s) but {len(raw_tokens)} raw word(s) -- pairing the "
                  f"first {pair_count} only.")

        for i in range(pair_count):
            conv_token = strip_boundary_punct(conv_tokens[i])
            raw_token = raw_tokens[i]

            if not conv_token:
                continue

            # Rule 1: ignore lone scattered single characters entirely.
            if len(conv_token) <= 1:
                continue

            conv_norm = normalize_word(conv_token)

            # Mixed-script check (kept from v1): Devanagari word with stray
            # Latin/digit/symbol glued in is always a mistake, regardless of
            # what the true-value dictionary says.
            counts = {'latin': 0, 'digit': 0, 'other_symbol': 0, 'devanagari': 0}
            for ch in conv_norm:
                cat = classify_char(ch)
                if cat in counts:
                    counts[cat] += 1

            has_dev = counts['devanagari'] > 0
            is_mixed = has_dev and (counts['latin'] or counts['digit'] or counts['other_symbol'])

            if is_mixed:
                mistakes.append((line_no + 1, font_label, raw_token, conv_token, "(mixed script)"))
                continue

            # Skip words with no Devanagari at all (pure English/numbers in
            # the middle of the line -- nothing to check against a Nepali
            # true-value dictionary).
            if not has_dev:
                continue

            matched, suggestion = best_dictionary_match(conv_norm, dictionary, dict_list)
            if not matched:
                true_word = suggestion if suggestion else "(no match found)"
                mistakes.append((line_no + 1, font_label, raw_token, conv_token, true_word))

    return mistakes


def write_report(mistakes, output_path):
    with open(output_path, 'w', encoding='utf-8') as f:
        if not mistakes:
            f.write("No mistakes found.\n")
            return
        for line_no, font, parsed, converted, true_word in mistakes:
            f.write(
                f"line {line_no} | font: {font} | parsed: '{parsed}' | "
                f"converted: '{converted}' | true: '{true_word}'\n"
            )


def main():
    parser = argparse.ArgumentParser(
        description="QC checker v2: compares converted Nepali text against a "
                    "true-value word file, fuzzy-matched, mistakes only."
    )
    parser.add_argument('--converted', '-c', required=True,
                        help="Path to the auto-converted Unicode .txt file")
    parser.add_argument('--raw', '-r', required=True,
                        help="Path to the raw pre-conversion '_english.txt' file")
    parser.add_argument('--fonts', '-f', default=None,
                        help="Path to the per-line '_fonts.txt' file (optional)")
    parser.add_argument('--true', '-t', required=True,
                        help="Path to the true-value file (correct words/sentences)")
    parser.add_argument('--output', '-o', required=True,
                        help="Path to write the mistake report")
    args = parser.parse_args()

    mistakes = scan(args.converted, args.raw, args.fonts, args.true)
    write_report(mistakes, args.output)

    print(f"Found {len(mistakes)} mistake(s).")
    print(f"Report written to '{args.output}'.")


if __name__ == '__main__':
    main()