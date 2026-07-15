# font-map-autoresearch

This project converts old Nepali fonts (Preeti, Gorkhapatra, NayaNepal, and others) written in PDFs into proper Unicode Devanagari text. It uses an automated loop that keeps improving its own conversion rules — it runs the converter, checks for mistakes against a dictionary, and adjusts the mapping rules to make fewer mistakes next time.

The project was built as part of Rachana Labs' work on closing the gap for low-resource languages, particularly Nepali.

**License: GPL-3.0** — see [LICENSE](LICENSE). This project uses the GPL because the font-mapping file (`map.json`) is derived from a GPLv3-licensed project.

## Folder-by-folder

### `v1_preeti_baseline/` — first version, handles only Preeti

The first version worked with just one font (Preeti). Here's what each script does:

- **`scripts/pdf_parser_basic.py`** — reads a PDF and extracts text written in Nepali fonts. It uses PyMuPDF to get the raw glyph positions from the PDF and reconstructs words by looking at the spacing between characters.
- **`scripts/dict_checker_v1.py`** — checks the converted text for two kinds of problems: words that still have leftover Latin letters or symbols mixed in (a sign the conversion didn't fully work), and Devanagari words that don't appear in the Nepali dictionary.
- **`mapper.py`** — the core converter. It takes text written in Preeti's ASCII glyphs and converts each character to Unicode Devanagari using the rules in `map.json`. It also runs regex-based pre-rules and post-rules to handle things like reordering matras.
- **`evaluate.py`** — the evaluation harness. It loads `dataset.txt`, runs every sample through the mapper, and calculates the character error rate (CER) by comparing the output to the expected Unicode text.
- **`dataset_builder_v1.py`** — a simple GUI tool for adding samples to the dataset. You paste in the Preeti text and the correct Unicode text, and it appends a formatted entry to `dataset.txt`.
- **`map.json`** — the mapping rules: character-by-character substitutions plus regex rules.
- **`dataset.txt`** — the labeled dataset of Preeti text with its correct Unicode output.
- **`program.md`** — the prompt that was given to the automated research agent.
- **`progress.png`** / **`score_history.csv`** — CER tracking across 7 iterations of the automated research loop.

### `v2_multifont_scaling/` — improved version, handles several fonts

The second version handles several fonts at once (Preeti, Gorkhapatra, NayaNepal, HimalayaBoldGopa, etc.) and tracks mistakes by font name.

- **`scripts/pdf_to_txt_converter.py`** — updated PDF parser that detects which Nepali font each word is written in and converts it using that font's specific rules. Also saves a per-line font label file and a raw pre-conversion text file.
- **`scripts/mistake_checker_v2.py`** — compares the converted text against a human-verified "true value" file using fuzzy matching. It flags words that don't match and suggests the closest correct word.
- **`mapper.py`** — the multi-font converter. Loads all font rule sets from `map.json` and converts each word using the right font's rules.
- **`evaluate.py`** — updated evaluation harness that works with multiple fonts. It validates that every sample's font tag exists in `map.json` before scoring.
- **`map.json`** — contains separate rule blocks for each font (Preeti, Gorkhapatra, NayaNepal, etc.).
- **`dataset_builder_v2.py`** — GUI tool for building multi-font datasets. Has a font dropdown (defaults to GORKHAPATRA) that stays set until you change it, so you only type the font name when switching fonts.
- **`dataset.txt`** — labeled samples with font tags (e.g. `[GORKHAPATRA]` instead of just `[PREETI]`).
- **`program.md`** — the prompt for the automated research agent.
- **`progress.png`** / **`score_history.csv`** — CER tracking across 5 iterations of the automated research loop.

## How to run

### Setup

```bash
pip install -r requirements.txt
```

The scripts also expect `map.json` and `dataset.txt` to be in the same directory as the mapper. The dictionary checker optionally uses a Nepali dictionary file (`nep_dict.sqlite3`) — you can download it from [anuragregmi/nepali_dictionary](https://github.com/anuragregmi/nepali_dictionary) and place it next to the script.

### Converting a PDF

```bash
# v1 (Preeti only):
python v1_preeti_baseline/scripts/pdf_parser_basic.py -i input.pdf -o converted.txt

# v2 (multi-font):
python v2_multifont_scaling/scripts/pdf_to_txt_converter.py -i input.pdf -o converted.txt
```

### Checking for mistakes

```bash
# v1:
python v1_preeti_baseline/scripts/dict_checker_v1.py -i converted.txt -o mistakes.txt

# v2:
python v2_multifont_scaling/scripts/mistake_checker_v2.py -c converted.txt -r converted_english.txt -f converted_fonts.txt -t true_value.txt -o mistakes.txt
```

### Running the evaluation loop

```bash
# v1 (Preeti only):
cd v1_preeti_baseline
python evaluate.py

# v2 (multi-font):
cd v2_multifont_scaling
python evaluate.py
```

The evaluation prints the character error rate and writes `score_history.csv` and `progress.png` in the same folder.

## Sample data

The `sample_data/` folder contains a small sample so you can test the pipeline without the full dataset:
- **`first_page.pdf`** — one page from the original document.
- **`sample_converted_text.txt`** — a trimmed version of the converter output (~1000 words).
- **`sample_mistakes.txt`** — about 30 representative lines from the mistakes report.

## About the "true values"

The correct, human-checked text (the "true values") was produced by manually going through the mistake files, comparing flagged words against the Nepali dictionary and against the original PDF documents to determine the right conversion.

## Credits & Data Sources

- **Nepali dictionary** (`nep_dict.sqlite3`, not included in this repo — get it separately) is based on the refined database from [anuragregmi/nepali_dictionary](https://github.com/anuragregmi/nepali_dictionary), originally sourced from the Nepali Contemporary Dictionary ([ltk.org.np](https://ltk.org.np)), licensed GPL-3.0.
- **Starting font mapping rules** (`map.json`) were based on [npttf2utf](https://github.com/casualsnek/npttf2utf) by casualsnek, licensed GPL-3.0. This project extended and refined those rules through the automated research loop described in the program prompts.
- This project is part of **Rachana Labs'** work on closing the gap for low-resource languages.
