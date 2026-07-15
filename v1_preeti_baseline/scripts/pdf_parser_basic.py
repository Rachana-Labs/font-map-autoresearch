import argparse
import os
import sys
import re
import fitz  # PyMuPDF
# from npttf2utf import FontMapper
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mapper import AutoresearchMapper, MapFileNotFoundException, NoMapForOriginException


# GAP_RATIO_THRESHOLD is no longer a single global value -- it now
# scales with font size automatically (see gap_threshold_for_size()).
# These two values define the scaling curve:
#
#   SMALL_FONT_RATIO  -- threshold at small font sizes (<=8pt)
#                        lower = splits words more aggressively,
#                        which is what cramped/small-font lines need.
#   LARGE_FONT_RATIO  -- threshold at large font sizes (>=24pt)
#                        higher = more tolerant of gaps before calling
#                        a word boundary, correct for headlines.
#
# Between 8pt and 24pt the value interpolates linearly.
# Tune SMALL_FONT_RATIO first (your problem is cramped small text).
SMALL_FONT_RATIO = 0.20   # try 0.15 if words still merge at small sizes
LARGE_FONT_RATIO = 0.35   # try 0.40 if headlines split too aggressively

SMALL_SIZE = 9.0
LARGE_SIZE = 24.0

# How close two glyphs x0 positions need to be to be considered a
# tie (i.e. likely stacked/combining glyphs where stream order is
# more trustworthy than x-position order). This is in PDF points.
TIE_EPSILON = 0.5


def gap_threshold_for_size(font_size):
    """
    Returns a gap ratio threshold that scales linearly between
    SMALL_FONT_RATIO and LARGE_FONT_RATIO depending on font_size.
    Small fonts get a tighter threshold (more aggressive word splitting).
    Large fonts get a looser threshold since glyphs are further apart
    naturally even within one word.
    """
    t = (font_size - SMALL_SIZE) / (LARGE_SIZE - SMALL_SIZE)
    t = max(0.0, min(1.0, t))  # clamp to [0, 1]
    return SMALL_FONT_RATIO + t * (LARGE_FONT_RATIO - SMALL_FONT_RATIO)


def reconstruct_line_glyphs(glyphs):
    """
    glyphs: list of dicts with 'char', 'x0', 'x1', 'size', 'stream_index'
    (stream_index = original order they appeared in the PDF content
    stream, BEFORE any sorting -- this is our tie-breaker).
    (size = font size in pt, used to compute adaptive gap threshold)

    Returns: list of word strings, each word built by gluing glyphs
    together using position + adaptive gap detection, with a
    tie-break rule for near-identical x0 positions.
    """
    if not glyphs:
        return []

    # Group glyphs into "clusters" first: any glyphs whose x0 positions
    # are within TIE_EPSILON of each other are considered part of the
    # same visual cluster (e.g. a consonant + stacked matra/combining
    # mark) and are ordered by STREAM order within that cluster, not
    # by x-position, since combining marks often share or nearly share
    # the base glyph's x0.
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

    # Within each cluster, restore original stream order (fixes
    # ordering swaps where x-position alone cannot disambiguate).
    for cluster in clusters:
        cluster.sort(key=lambda g: g["stream_index"])

    # Walk cluster-by-cluster (in x-position order) and apply
    # word-gluing logic using the adaptive per-font-size threshold.
    words = []
    current_word = []
    prev_glyph = None

    for cluster in clusters:
        cluster_text = "".join(g["char"] for g in cluster)
        first_glyph = cluster[0]
        last_glyph = max(cluster, key=lambda g: g["x1"])

        is_zero_width = (last_glyph["x1"] - first_glyph["x0"]) <= 0.05

        if prev_glyph is None:
            current_word.append(cluster_text)
            prev_glyph = last_glyph
            continue

        if is_zero_width:
            current_word.append(cluster_text)
            continue

        prev_width = max(prev_glyph["x1"] - prev_glyph["x0"], 1.0)
        gap = first_glyph["x0"] - prev_glyph["x1"]

        # Use the font size of the PREVIOUS glyph for threshold since
        # we are measuring the gap that comes AFTER it. If the previous
        # glyph has no size info, fall back to the current glyph's size.
        font_size = prev_glyph.get("size") or first_glyph.get("size") or 12.0
        threshold = gap_threshold_for_size(font_size)

        if gap > prev_width * threshold:
            words.append("".join(current_word))
            current_word = [cluster_text]
        else:
            current_word.append(cluster_text)

        prev_glyph = last_glyph

    if current_word:
        words.append("".join(current_word))

    words = [w for w in words if w.strip()]
    return words


def extract_line_text(line, is_nepali_font_check):
    """
    Pulls glyphs from a rawdict line, separating into Nepali-font
    glyphs and other (English/numeral) glyphs by span, then
    reconstructs each Nepali-font run using position + stream order.
    Non-Nepali spans pass through unchanged.
    """
    nepali_glyphs = []
    other_text_parts = []
    stream_idx = 0

    for span in line.get("spans", []):
        font_name = span.get("font", "").lower()
        font_size = span.get("size", 12.0)  # rawdict exposes size per span
        is_nepali = is_nepali_font_check(font_name)

        for ch in span.get("chars", []):
            char = ch["c"]
            # Strip control characters
            if ord(char) < 0x20 or ord(char) == 0x7F:
                stream_idx += 1
                continue

            if is_nepali:
                if char == " ":
                    # Discard PyMuPDF's own space guess; we rebuild spacing
                    stream_idx += 1
                    continue
                nepali_glyphs.append({
                    "char": char,
                    "x0": ch["bbox"][0],
                    "x1": ch["bbox"][2],
                    "size": font_size,
                    "stream_index": stream_idx,
                })
            else:
                other_text_parts.append(char)

            stream_idx += 1

    nepali_words = reconstruct_line_glyphs(nepali_glyphs)
    nepali_text = " ".join(nepali_words)
    other_text = "".join(other_text_parts)

    return nepali_text, other_text


def main():
    parser = argparse.ArgumentParser(
        description="Convert targeted Nepali fonts in a PDF to a Unicode text file."
    )
    parser.add_argument("-i", "--input", required=True, help="Path to the input PDF file")
    parser.add_argument("-o", "--output", required=True, help="Path to save the output TXT file")
    args = parser.parse_args()

    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

    # Setup FontMapper and validate map.json
    try:
        json_path = os.path.join(BASE_DIR, "map.json") 
        
        if not os.path.isfile(json_path):
            print(f"CRITICAL ERROR: Cannot find 'map.json' at '{json_path}'")
            sys.exit(1)
            
        mapper = AutoresearchMapper(json_path, from_font="Preeti")
    except ImportError:
        mapper = None
        print(f"Warning: 'map.json' not found at {json_path}. Fallback mode active.", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        mapper = None
        print(f"Warning: Failed to initialize AutoresearchMapper ({e}). Fallback mode active.", file=sys.stderr)
        sys.exit(1)


    nepali_font_targets = [
        "aakar",
        "ganess",
        "gorkhapatra",
        "himalayaboldgopa",
        "nayanepal",
    ]

    def is_nepali_font(font_name):
        return any(nf in font_name for nf in nepali_font_targets)

    try:
        doc = fitz.open(args.input)
    except Exception as e:
        print(f"CRITICAL ERROR: Failed to open PDF. Error: {e}")
        sys.exit(1)

    eng_output_path = re.sub(r"\..*", "", args.output) + "_english.txt"

    with open(args.output, "w", encoding="utf-8") as out_file, \
         open(eng_output_path, "w", encoding="utf-8") as outfile2:

        for page_num in range(len(doc)):
            page = doc[page_num]
            text_dict = page.get_text("rawdict")

            for block in text_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue

                for line in block.get("lines", []):
                    nepali_text, other_text = extract_line_text(line, is_nepali_font)

                    # raw_line_text = reconstructed legacy-encoded text
                    # BEFORE unicode conversion (goes in the _english file).
                    raw_line_text = (nepali_text + " " + other_text).strip() if other_text.strip() else nepali_text

                    if nepali_text.strip():
                        try:
                            unicode_text = mapper.preeti_to_unicode(nepali_text)
                            unicode_text = unicode_text.replace('\xa0', ' ')
                            unicode_text = re.sub(r'[\u200b\u200c\u200d](?=\s|।|$)', '', unicode_text)
                        except Exception:
                            unicode_text = nepali_text
                    else:
                        unicode_text = ""

                    line_text = (unicode_text + " " + other_text).strip() if other_text.strip() else unicode_text

                    out_file.write(line_text + "\n")
                    outfile2.write(raw_line_text + "\n")

                out_file.write("\n")
                outfile2.write("\n")

    doc.close()
    print(f"Success! Extracted and converted text. File saved to: {args.output}")


if __name__ == "__main__":
    main()