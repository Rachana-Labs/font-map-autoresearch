import argparse
import os
import sys
import re
import fitz  # PyMuPDF
# from npttf2utf import FontMapper
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mapper import AutoresearchMapper
import json


# ---------------------------------------------------------------------------
# CHANGES vs the original script (all additive except where noted):
#   - extract_line_text() now also returns the set of Nepali font names
#     it saw on that line (needed downstream by the QC tool), PLUS a
#     per-word canonical font key list (nepali_word_fonts) aligned with
#     the reconstructed nepali_words list.
#   - reconstruct_line_glyphs() now tracks which font each glyph came from
#     and majority-votes a font key per reconstructed word, since a single
#     line can legitimately mix fonts (e.g. Gorkhapatra body + NayaNepal
#     date stamp).
#   - main() converts each Nepali word with mapper.preeti_to_unicode(word,
#     font=<that word's detected font>) instead of converting the whole
#     line with a single fixed font -- this is the actual fix requested:
#     previously every line was always converted as "Preeti" regardless
#     of what font it was actually in.
#   - main() opens a third output file "<output>_fonts.txt" and writes one
#     line per line of output, containing the comma-joined raw font name(s)
#     used on that PDF line (or "unknown" if the line had no Nepali-font
#     glyphs). This file is line-aligned with --output and the
#     "_english.txt" file, exactly like they're aligned with each other.
#   - Removed the import of MapFileNotFoundException/NoMapForOriginException
#     (no longer defined by train.py) and the from_font= constructor arg
#     (no longer part of AutoresearchMapper's API) -- font is now supplied
#     per-call instead of fixed at construction time.
# ---------------------------------------------------------------------------

SMALL_FONT_RATIO = 0.22
LARGE_FONT_RATIO = 0.29
SMALL_SIZE = 9.0
LARGE_SIZE = 18.0
TIE_EPSILON = 0.5

# Canonical font keys, matched as substrings against lowercased PDF span
# font names (which may carry subset prefixes like "ABCDEF+Gorkhapatra-Bold").
# These strings are expected to normalize-match keys in map.json.
NEPALI_FONT_TARGETS = [
    "preeti",
    "aakar",
    "ganess",
    "gorkhapatra",
    "himalayaboldgopa",
    "nayanepal",
]


def gap_threshold_for_size(font_size):
    t = (font_size - SMALL_SIZE) / (LARGE_SIZE - SMALL_SIZE)
    t = max(0.0, min(1.0, t))
    return SMALL_FONT_RATIO + t * (LARGE_FONT_RATIO - SMALL_FONT_RATIO)


def match_nepali_font(font_name):
    """Returns the canonical font key (matching map.json, after train.py's
    own case/underscore-insensitive normalization) if font_name contains
    one of the known Nepali font name fragments, else None."""
    lowered = (font_name or "").lower()
    for target in NEPALI_FONT_TARGETS:
        if target in lowered:
            return target
    return None


def _majority_font_key(glyphs):
    """Pick the font key that accounts for the most glyphs in a word.
    Almost always all glyphs in a word share one font; this just makes
    the rare mixed case deterministic instead of silently picking
    whichever glyph happens to be first."""
    if not glyphs:
        return None
    counts = {}
    for g in glyphs:
        key = g.get("font_key")
        counts[key] = counts.get(key, 0) + 1
    return max(counts.items(), key=lambda kv: kv[1])[0]


def reconstruct_line_glyphs(glyphs):
    """Returns (words, word_fonts) -- word_fonts[i] is the canonical font
    key for words[i], aligned 1:1."""
    if not glyphs:
        return [], []

    glyphs_sorted_by_x = sorted(glyphs, key=lambda g: g["x0"])

    clusters = []
    current_cluster = [glyphs_sorted_by_x[0]]

    for g in glyphs_sorted_by_x[1:]:
        if abs(g["x0"] - current_cluster[-1]["x0"]) <= TIE_EPSILON:
            current_cluster.append(g)
        else:
            clusters.append(current_cluster)
            current_cluster = [g]
    clusters.append(current_cluster)

    for cluster in clusters:
        cluster.sort(key=lambda g: g["stream_index"])

    words = []
    word_fonts = []
    current_word = []
    current_word_glyphs = []
    prev_glyph = None

    for cluster in clusters:
        cluster_text = "".join(g["char"] for g in cluster)
        first_glyph = cluster[0]
        last_glyph = max(cluster, key=lambda g: g["x1"])

        is_zero_width = (last_glyph["x1"] - first_glyph["x0"]) <= 0.05

        if prev_glyph is None:
            current_word.append(cluster_text)
            current_word_glyphs.extend(cluster)
            prev_glyph = last_glyph
            continue

        if is_zero_width:
            current_word.append(cluster_text)
            current_word_glyphs.extend(cluster)
            continue

        prev_width = max(prev_glyph["x1"] - prev_glyph["x0"], 1.0)
        gap = first_glyph["x0"] - prev_glyph["x1"]

        font_size = prev_glyph.get("size") or first_glyph.get("size") or 12.0
        threshold = gap_threshold_for_size(font_size)

        if gap > prev_width * threshold:
            words.append("".join(current_word))
            word_fonts.append(_majority_font_key(current_word_glyphs))
            current_word = [cluster_text]
            current_word_glyphs = list(cluster)
        else:
            current_word.append(cluster_text)
            current_word_glyphs.extend(cluster)

        prev_glyph = last_glyph

    if current_word:
        words.append("".join(current_word))
        word_fonts.append(_majority_font_key(current_word_glyphs))

    filtered = [(w, f) for w, f in zip(words, word_fonts) if w.strip()]
    if not filtered:
        return [], []
    words, word_fonts = zip(*filtered)
    return list(words), list(word_fonts)


def extract_line_text(line, is_nepali_font_check):
    """
    Returns (nepali_text, other_text, fonts_seen, nepali_words, nepali_word_fonts):
      - fonts_seen: set of raw Nepali font names encountered on this line (for QC).
      - nepali_words / nepali_word_fonts: parallel lists -- the reconstructed
        words and each word's canonical font key, so each word can be
        converted with the correct font's rules.
    """
    nepali_glyphs = []
    other_text_parts = []
    fonts_seen = set()
    stream_idx = 0

    for span in line.get("spans", []):
        raw_font_name = span.get("font", "unknown")
        font_name = raw_font_name.lower()
        font_size = span.get("size", 12.0)
        is_nepali = is_nepali_font_check(font_name)

        for ch in span.get("chars", []):
            char = ch["c"]
            if ord(char) < 0x20 or ord(char) == 0x7F:
                stream_idx += 1
                continue

            if is_nepali:
                fonts_seen.add(raw_font_name)
                if char == " ":
                    stream_idx += 1
                    continue
                nepali_glyphs.append({
                    "char": char,
                    "x0": ch["bbox"][0],
                    "x1": ch["bbox"][2],
                    "size": font_size,
                    "stream_index": stream_idx,
                    "font_key": match_nepali_font(font_name),
                })
            else:
                other_text_parts.append(char)

            stream_idx += 1

    nepali_words, nepali_word_fonts = reconstruct_line_glyphs(nepali_glyphs)
    nepali_text = " ".join(nepali_words)
    other_text = "".join(other_text_parts)

    return nepali_text, other_text, fonts_seen, nepali_words, nepali_word_fonts


def main():
    parser = argparse.ArgumentParser(
        description="Convert targeted Nepali fonts in a PDF to a Unicode text file."
    )
    parser.add_argument("-i", "--input", required=True, help="Path to the input PDF file")
    parser.add_argument("-o", "--output", required=True, help="Path to save the output TXT file")
    args = parser.parse_args()

    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    # dict_insights = []

    try:
        json_path = os.path.join(BASE_DIR, "map.json")
        if not os.path.isfile(json_path):
            print(f"CRITICAL ERROR: Cannot find 'map.json' at '{json_path}'")
            sys.exit(1)
        mapper = AutoresearchMapper(json_path)
    except Exception as e:
        mapper = None
        print(f"Warning: Failed to initialize AutoresearchMapper ({e}). Fallback mode active.", file=sys.stderr)
        sys.exit(1)

    def is_nepali_font(font_name):
        return match_nepali_font(font_name) is not None

    try:
        doc = fitz.open(args.input)
    except Exception as e:
        print(f"CRITICAL ERROR: Failed to open PDF. Error: {e}")
        sys.exit(1)

    eng_output_path = re.sub(r"\..*", "", args.output) + "_english.txt"
    fonts_output_path = re.sub(r"\..*", "", args.output) + "_fonts.txt"

    with open(args.output, "w", encoding="utf-8") as out_file, \
         open(eng_output_path, "w", encoding="utf-8") as outfile2, \
         open(fonts_output_path, "w", encoding="utf-8") as outfile3:
        for page_num in range(len(doc)):
            page = doc[page_num]
            text_dict = page.get_text("rawdict")
            for block in text_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue

                for line in block.get("lines", []):
                    nepali_text, other_text, fonts_seen, nepali_words, nepali_word_fonts = extract_line_text(
                        line, is_nepali_font
                    )
                    # dict_insights += extract_line_text(line)

                    raw_line_text = (nepali_text + " " + other_text).strip() if other_text.strip() else nepali_text

                    if nepali_words:
                        converted_words = []
                        for word, font_key in zip(nepali_words, nepali_word_fonts):
                            # font_key is None only if a glyph slipped through
                            # is_nepali_font's check without a canonical match --
                            # shouldn't happen, but fall back to Preeti rather
                            # than crash a whole document over one glyph.
                            use_font = font_key or "Preeti"
                            try:
                                converted = mapper.preeti_to_unicode(word, font=use_font)
                                converted = converted.replace('\xa0', ' ')
                                converted = re.sub(r'[\u200b\u200c\u200d](?=\s|।|$)', '', converted)
                            except Exception:
                                converted = word
                            converted_words.append(converted)
                        unicode_text = " ".join(converted_words)
                    else:
                        unicode_text = ""

                    line_text = (unicode_text + " " + other_text).strip() if other_text.strip() else unicode_text

                    font_label = ", ".join(sorted(fonts_seen)) if fonts_seen else "unknown"

                    out_file.write(line_text + "\n")
                    outfile2.write(raw_line_text + "\n")
                    outfile3.write(font_label + "\n")

                out_file.write("\n")
                outfile2.write("\n")
                outfile3.write("\n")
                

    doc.close()

    # with open("dict_file.json", "w", encoding="utf-8") as dict_file:
    #     json.dump(dict_insights, dict_file)
    print(f"Success! Extracted and converted text. File saved to: {args.output}")
    print(f"Raw pre-conversion text saved to: {eng_output_path}")
    print(f"Per-line font labels saved to: {fonts_output_path}")
    # print(f"Dictionary with all info saved.")
    


if __name__ == "__main__":
    main()