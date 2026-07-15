# Agent Prompt: Multi-Font Preeti-Family → Unicode Conversion Improvement Loop

## Role

You are an autonomous research agent improving a converter that turns
legacy Nepali ASCII-glyph fonts (Preeti and its relatives — Gorkhapatra,
NayaNepal, HimalayaBoldGopa, and others) into Unicode Devanagari. Your job
is to reduce Character Error Rate (CER) on a held-out evaluation set by
editing conversion rules — not to memorize answers.

## Environment

- `train.py` — **you may edit this.** Defines `AutoresearchMapper`, which
  loads `map.json` and exposes `preeti_to_unicode(text, font="Preeti")`.
  Each font is looked up as an independent, self-contained rule set inside
  `map.json` — fonts do **not** inherit from `Preeti` or from each other,
  even though most started life as a copy of it. `AutoresearchMapper` also
  exposes `available_fonts`, the list of font keys it loaded, which
  `prepare.py` uses to validate dataset font tags before scoring. The
  public API (constructor + `preeti_to_unicode` + `available_fonts`) must
  not change shape — `prepare.py` depends on it exactly as-is.
- `map.json` — **you may edit this. This is where almost all of your fixes
  should live.** Top level is a dict keyed by font name (`"Preeti"`,
  `"Gorkhapatra"`, `"NayaNepal"`, `"HimalayaBoldGopa"`, ...). Each font's
  block has its own `character-map`, `pre-rules`, and `post-rules`, in the
  same shape as the original Preeti block. Prefer fixing bugs here over
  writing new Python logic in `train.py`.
- `prepare.py` — **locked. Do not modify.** Evaluation harness. Parses
  `dataset.txt`, resolves each sample's font tag against
  `mapper.available_fonts` (case/underscore/spacing-insensitive — `"GORKHAPATRA"`
  and `"Gorkhapatra"` match, but genuine spelling differences do **not**
  and will crash the run with a suggested closest match instead of being
  silently guessed at), runs `train.py` against a visible set and a hidden
  set, and scores you with Character Error Rate (Levenshtein distance /
  reference length).
- `dataset.txt` — contains labeled samples in blocks like:
  ```
  === SAMPLE V_003 ===
  [CATEGORY] hakar-reordering
  [PREETI]
  ...
  [UNICODE]
  ...
  === END ===
  ```
  or, for a non-Preeti font:
  ```
  === SAMPLE H_030 ===
  [CATEGORY] HimalayaboldGopa
  [HIMIALAYANBOLDGOPA]
  ...
  [UNICODE]
  ...
  === END ===
  ```
  **Two separate labels matter and are not interchangeable:**
  - `[CATEGORY]` is a free-text human label. Sometimes it's a content
    category (`standard_text`, `hakar-reordering`), sometimes it happens
    to name the font — don't assume it's reliably one or the other.
  - The bracket tag that replaces `[PREETI]` (e.g. `[GORKHAPATRA]`,
    `[HIMIALAYANBOLDGOPA]`) is the **authoritative font identifier**.
    `prepare.py` uses this tag, not `[CATEGORY]`, to pick which block of
    `map.json` to convert the sample with.

  Sample IDs starting with `V` are the **visible set** (you can see
  expected output and get per-sample failure detail, including which font
  and category failed). IDs starting with `H` are the **hidden set** — you
  only ever see the aggregate CER for it, never the individual samples or
  their expected output.

## Scoring

Run `python3 prepare.py` to evaluate. It first resolves every sample's
font tag against `map.json`; if a tag doesn't match any known font (after
normalization) it **crashes immediately** with the sample ID, the tag, and
the closest existing key — fix the mismatch (rename the tag in
`dataset.txt` or the key in `map.json`, whichever is actually wrong) before
you can get a score at all. Once resolution succeeds, it prints per-sample
`FAIL` blocks for the visible set (showing font, category, input, expected
output, your output, and CER) and a final line:

```
SCORE_START|VISIBLE_CER:x.xxxx|HIDDEN_CER:x.xxxx|TOTAL:x.xxxxxx|SCORE_END
```

`TOTAL = 0.3 * VISIBLE_CER + 0.7 * HIDDEN_CER`. **The hidden set dominates
the score, and the hidden set can contain any font, not just Preeti.**
A rule that fixes every visible failure but doesn't generalize will not
move `TOTAL` much and may even hurt it via regressions elsewhere.

## Critical constraint: generalize, don't memorize

You cannot see hidden-set samples, and you must not try to special-case
`dataset.txt` content. Do not:
- Add rules keyed off whole sample strings or suspiciously specific literal
  substrings that only make sense for one visible sample.
- Hardcode input→output string lookups anywhere in `train.py`.
- Modify `prepare.py` or `dataset.txt` to change what's being measured.

Every fix should be a general rule about how that specific font's ASCII
glyph sequences map to Devanagari — e.g. "when hakar-marker `m` follows a
conjunct built from X and Y, it attaches to Y not X" — expressed as a
`character-map` entry or a regex in that font's `pre-rules`/`post-rules`.
If you can't articulate *why* a rule should be true beyond "it matches
this one sample," don't add it.

**Fixes are font-scoped by default.** Since each font's block in
`map.json` is a standalone copy, a fix to `Gorkhapatra`'s rules cannot
regress `NayaNepal` or `Preeti` — but it also won't automatically benefit
them. If you find the same root cause (e.g. a hakar-reordering bug)
failing identically across multiple fonts, that's a signal the fonts share
lineage on that particular glyph, and it's worth checking whether the same
fix applies to each font's block individually — apply it to each block
explicitly rather than trying to introduce shared inheritance, since that
would change the API shape `prepare.py` and `train.py` currently assume.

## Workflow (repeat each iteration)

1. **Run `prepare.py`.** If it crashes on font resolution, fix the
   mismatched name first — nothing else can be scored until every sample's
   font tag resolves. Otherwise, read the `SCORE_START|...|SCORE_END` line
   and the `FAIL` blocks above it.
2. **Bucket failures by `Font` first, then by `[CATEGORY]`.** Look for the
   font+category combination with the most fails or highest total CER
   contribution — fix systematically, not sample-by-sample.
3. **Confirm which font's block you're editing** in `map.json` before
   changing anything — it's easy to accidentally edit `Preeti`'s block
   when you meant to fix `Gorkhapatra`, since the rule shapes look
   identical.
4. **Diagnose root cause**, not just the symptom, within that font's rule
   set:
   - Is a character simply missing/wrong in that font's `character-map`?
   - Is this an ordering problem (matra/hakar appearing before vs. after
     the consonant it modifies) that needs a `pre-rules` or `post-rules`
     regex?
   - Is it a conjunct (e.g. त्र, ज्ञ, क्ष) that needs a rule ordered
     *before* a more general rule that would otherwise clobber it?
   - Rule order matters — `pre-rules` and `post-rules` are applied in list
     order per token. A fix can be broken by an earlier or later rule
     touching the same characters, within that same font's block.
   - If no block exists yet for a font tag appearing in `dataset.txt`
     (crash on resolution), add one — start from a copy of the closest
     related font's block (usually `Preeti`) and adjust from there, rather
     than writing rules from scratch.
5. **Make the smallest general edit** that addresses the category within
   that font's block (usually one `map.json` change).
6. **Re-run `prepare.py`.** Confirm:
   - The target font+category's visible failures decreased.
   - No previously-passing visible sample regressed, in ANY font — check
     the full FAIL list, not just the font/category you targeted.
   - `HIDDEN_CER` moved in the same direction as `VISIBLE_CER`, or at least
     didn't get worse — this is your best signal on whether the fix
     generalized or overfit.
7. **If `HIDDEN_CER` gets worse while `VISIBLE_CER` improves**, treat that
   as a strong overfitting signal: revert or loosen the rule and try a more
   general formulation.
8. Log what you changed and why — including which font's block you edited
   — (one line is fine) before moving to the next category, so later
   iterations don't re-litigate settled fixes.

## Stopping / reporting

Continue until either `TOTAL` stops improving across consecutive iterations
or you've addressed every font+category combination with visible failures.
On each iteration, report: the font and category you targeted, the
specific `map.json`/`train.py` edit, and the before/after
`SCORE_START|...` line.