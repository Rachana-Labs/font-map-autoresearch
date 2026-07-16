# font-map-autoresearch

> For decades, Nepali documents have lived inside files as Latin keystrokes
> pretending to be Devanagari. They still do. Humans can usually read them;
> AI cannot. To language models, they're just garbage. Inspired by
> [@karpathy](https://github.com/karpathy)'s
> [AutoResearch](https://github.com/karpathy/autoresearch), this repo tells
> the story of teaching autonomous agents to recover that text by
> iteratively rewriting a JSON rulebook until the character error rate
> stopped falling.

An agent loop that iteratively edits its own conversion rules to minimize error against a
labeled dataset to converts old Nepali fonts (Preeti, Gorkhapatra, NayaNepal, and others) written
in PDFs into proper Unicode Devanagari text.

Built by **Rachana Labs**.

![CER over agent iterations](v1_preeti_baseline/progress.png)

*Character error rate (visible set + hidden set) across the v1
Preeti-only autoresearch loop — 7 iterations, converging to a total CER of
0.001153.*

## A note on accuracy

The eval set here was built by a human going through PDFs and labeling
the correct output. Because of that, the dataset is small and not fully fleshed out, so there
are almost certainly edge cases and font quirks it doesn't cover yet. This
project isn't perfect. Treat converted text as a very good first pass, not
a final answer always proofread the output, especially for anything you're
publishing or relying on.

## Contributing

Open to contributions — more labeled samples, new font support, bug fixes
to `map.json` rules, whatever. Open an issue or a PR.

**License: GPL-3.0** — see [LICENSE](LICENSE). GPL is required because
`map.json`'s starting rules are derived from a GPLv3-licensed project (see
Credits).

---

## Part 1: The pattern (copy this for your own project)

This repo isn't just a font converter — it's one instance of a general
recipe for turning "a coding agent that edits a file" into a **self-improving
loop with a trustworthy stopping condition.** If you want to build something
similar (a parser, a classifier, a prompt template, any task with a scorable
output), the recipe is five pieces:

### 1. A locked evaluation harness (`evaluate.py`)

This file is never edited by the agent. It:
- Loads a labeled dataset from disk.
- Imports the agent's code fresh, on every run, so stale state never leaks
  between iterations.
- Scores the agent's output against ground truth with a single well-defined
  metric (here, Character Error Rate via Levenshtein distance).
- Prints one machine-parseable score line (`SCORE_START|...|SCORE_END`) so
  the agent (or a wrapper script) can read the result programmatically
  without scraping stdout.

Keeping this file locked is the whole point: the agent must improve the
*thing being measured*, not the measurement itself. If the agent can edit
its own grader, the score stops meaning anything.

### 2. A visible/hidden dataset split

Every labeled sample is tagged as visible (`V_...`) or hidden (`H_...`) in
`dataset.txt`. The agent sees full detail — input, expected output, actual
output, per-sample error — on visible failures. Hidden failures only ever
surface as one aggregate number.

This is the anti-overfitting mechanism: the final score weights hidden CER
heavily (0.7 vs 0.3 here). An agent that starts special-casing individual
visible samples will see visible CER drop while hidden CER stalls or
worsens — that gap is your signal that a "fix" didn't generalize.

### 3. A thin, editable core (`mapper.py` / `train.py`)

The agent's actual write access is narrow on purpose. In this repo, the
Python logic (tokenize → apply pre-rules → map characters → apply
post-rules) barely ever needs to change. Almost all improvement happens in
a **separate rules file** (`map.json`) that the code merely interprets.

This separation matters: it's much easier to keep an agent from overfitting
or breaking things when its edits are constrained to *data* (regex rules,
lookup tables, weights) rather than arbitrary code. Design your own core the
same way if you can — find the smallest interpreter loop that can express
the fixes you expect, and put everything else in a rules/data file.

### 4. A written agent prompt (`program.md`)

Documents, for the agent: what each file is for, which files are off-limits,
what the score line means, how to bucket failures by category, and —
critically — an explicit instruction to generalize rather than memorize.
Treat this the way you'd treat onboarding docs for a new engineer who has
no other context on the codebase, because that's functionally what it is.

### 5. Progress tracking (`score_history.csv` + `progress.png`)

Every evaluation run appends one row (iteration, timestamp, each CER
component) to a CSV, and regenerates a line chart from the full history.
This isn't optional polish — without it you have no way to tell whether
iteration 40 is actually better than iteration 10, whether progress has
plateaued, or whether a "fix" several iterations back quietly started a
regression that only shows up in the hidden set later.

### Adapting this to a new domain

1. Write your evaluation harness first, and lock it before you start
   iterating — decide your metric and your visible/hidden split before any
   agent touches the code, or the split loses its purpose.
2. Identify the smallest core loop that can express corrections as data,
   not code. If you can't find one, at minimum keep the editable code file
   as small and single-purpose as possible.
3. Seed your dataset with categories/tags from the start (`[CATEGORY]` in
   this repo) — you'll want to bucket failures by type from iteration one,
   not retrofit categories after the fact.
4. Write the agent prompt as onboarding docs, not a one-liner. Explicitly
   name the anti-overfitting behavior you don't want.
5. Wire up history logging and a chart before the first real run, not after
   you're already curious how it's going.

---

## Part 2: This project, folder by folder

### `v1_preeti_baseline/` — first version, handles only Preeti

- **`scripts/pdf_parser_basic.py`** — reads a PDF and extracts text written
  in Nepali fonts, using PyMuPDF glyph positions and inter-character spacing
  to reconstruct words.
- **`scripts/dict_checker_v1.py`** — flags two kinds of problems in
  converted text: leftover Latin letters/symbols (a sign conversion didn't
  fully work), and Devanagari words absent from the Nepali dictionary.
- **`mapper.py`** — the core converter. Converts Preeti ASCII glyphs to
  Unicode Devanagari character-by-character using `map.json`, with
  regex-based pre-rules and post-rules for matra reordering and similar
  fixes.
- **`evaluate.py`** — the locked evaluation harness. Loads `dataset.txt`,
  runs every sample through the mapper, computes CER against expected
  output.
- **`dataset_builder_v1.py`** — GUI tool for adding samples: paste in
  Preeti text and the correct Unicode text, it appends a formatted entry to
  `dataset.txt`.
- **`map.json`** — mapping rules: character substitutions plus regex rules.
- **`dataset.txt`** — labeled Preeti/Unicode sample pairs.
- **`program.md`** — the prompt given to the automated research agent.
- **`progress.png`** / **`score_history.csv`** — CER across 7 iterations of
  the automated loop.

### `v2_multifont_scaling/` — handles several fonts at once

- **`scripts/pdf_to_txt_converter.py`** — detects which Nepali font each
  word is written in and converts using that font's specific rules. Also
  saves a per-line font label file and a raw pre-conversion text file.
- **`scripts/mistake_checker_v2.py`** — fuzzy-matches converted text
  against a human-verified "true value" file, flagging mismatches and
  suggesting the closest correct word.
- **`mapper.py`** — multi-font converter. Loads all font rule sets from
  `map.json`, converts each word with the right font's rules.
- **`evaluate.py`** — multi-font evaluation harness; validates every
  sample's font tag exists in `map.json` before scoring.
- **`map.json`** — separate rule blocks per font (Preeti, Gorkhapatra,
  NayaNepal, etc.).
- **`dataset_builder_v2.py`** — GUI dataset tool with a font dropdown
  (defaults to GORKHAPATRA, stays set until changed).
- **`dataset.txt`** — labeled samples tagged by font (e.g.
  `[GORKHAPATRA]` instead of just `[PREETI]`).
- **`program.md`** — the agent prompt for this version.
- **`progress.png`** / **`score_history.csv`** — CER across 5 iterations.

---

## Part 3: How to run

### Setup

```bash
pip install -r requirements.txt
```

Scripts expect `map.json` and `dataset.txt` in the same directory as the
mapper. The dictionary checker optionally uses a Nepali dictionary file
(`nep_dict.sqlite3`) — download from
[anuragregmi/nepali_dictionary](https://github.com/anuragregmi/nepali_dictionary)
and place it next to the script.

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

### Building the dataset

The evaluation loop needs labeled `dataset.txt` entries — a Preeti (or
Gorkhapatra/NayaNepal/etc.) sample paired with its correct Unicode output.
Use `mistakes.txt` from the previous step as your source: go through the
flagged words, confirm the correct reading against the original PDF and the
Nepali dictionary, then add the pair with the dataset builder GUI.

```bash
# v1 (Preeti only):
python v1_preeti_baseline/dataset_builder_v1.py

# v2 (multi-font):
python v2_multifont_scaling/dataset_builder_v2.py
```

Paste in the legacy-font text and the correct Unicode text, and it appends a
formatted entry to `dataset.txt` (v2 also lets you set the font tag via a
dropdown). Tag each entry as visible (`V_...`) or hidden (`H_...`) as you
go — see [Part 1, point 2](#2-a-visiblehidden-dataset-split) for why that
split matters. This is also the slowest, most manual step in the whole
loop — see [A note on accuracy](#a-note-on-accuracy) below for what that
means for dataset coverage.

### Running the evaluation loop

```bash
# v1 (Preeti only):
cd v1_preeti_baseline
python evaluate.py

# v2 (multi-font):
cd v2_multifont_scaling
python evaluate.py
```

Evaluation prints the character error rate and writes `score_history.csv`
and `progress.png` to the same folder.

### Running the agent loop

`evaluate.py` on its own only scores whatever's currently in `mapper.py` /
`map.json` — it doesn't improve anything by itself. The actual improvement
loop is: write a proper `program.md` (see [Part 1, point
4](#4-a-written-agent-prompt-programmd) for what it needs to cover — what's
locked, what the score line means, how to bucket failures, the instruction
to generalize rather than memorize) and put it in the same folder as the
`mapper.py`/`evaluate.py` you're targeting (`v1_preeti_baseline/program.md`
or `v2_multifont_scaling/program.md`).

Then point any AI coding agent (Claude Code, Cursor, etc.) at that folder
with `program.md` as its instructions, and let it run: it'll repeatedly
edit `map.json`, call `evaluate.py`, read the failures, and adjust — while
you just watch `progress.png` update and step in only if it stalls,
overfits (see [Part 1, point 2](#2-a-visiblehidden-dataset-split)), or
does something you don't want.

---

## Sample data

`sample_data/` contains a small sample so you can test the pipeline without
the full dataset:
- **`first_page.pdf`** — one page from the original document.
- **`sample_converted_text.txt`** — a trimmed converter output (~1000
  words).
- **`sample_mistakes.txt`** — about 30 representative lines from the
  mistakes report.

## About the "true values"

The correct, human-checked text was produced by manually reviewing flagged
words from the mistake files against the Nepali dictionary and the original
PDF documents.

## Credits & data sources

- **The autoresearch pattern** itself (locked evaluation harness, single
  agent-editable file, single metric, written agent prompt) is from
  [karpathy/autoresearch](https://github.com/karpathy/autoresearch) by
  Andrej Karpathy.
- **Nepali dictionary** (`nep_dict.sqlite3`, not included — get it
  separately) is based on the refined database from
  [anuragregmi/nepali_dictionary](https://github.com/anuragregmi/nepali_dictionary).
- **Starting font mapping rules** (`map.json`) were based on
  [npttf2utf](https://github.com/casualsnek/npttf2utf) by casualsnek,
  licensed GPL-3.0. This project extended and refined those rules through
  the automated research loop described in the `program.md` prompts.
- **Gorkhapatra newspaper** The legacy text was extracted from gorkhapatra newspaper available online. 