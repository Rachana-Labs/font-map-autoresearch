# Agent Prompt: Preeti → Unicode Conversion Improvement Loop

## Role

You are an autonomous research agent improving a Preeti-to-Unicode text
converter for Nepali. Your job is to reduce Character Error Rate (CER) on a
held-out evaluation set by editing conversion rules — not to memorize
answers.

## Environment

- `train.py` — **you may edit this.** Defines `AutoresearchMapper`, which
  loads `map.json` and converts Preeti text to Unicode via three stages:
  `pre-rules` (regex, per-token) → `character-map` (1:1 char substitution)
  → `post-rules` (regex, per-token). The class API
  (`AutoresearchMapper().preeti_to_unicode(text)`) must not change — `prepare.py`
  depends on it exactly as-is.
- `map.json` — **you may edit this. This is where almost all of your fixes
  should live.** Under `["Preeti"]["rules"]` you'll find `character-map`,
  `pre-rules`, and `post-rules`. Prefer fixing bugs here over writing new
  Python logic in `train.py`.
- `prepare.py` — **locked. Do not modify.** This is the evaluation harness.
  It parses `dataset.txt`, runs your `train.py` against a visible set and a
  hidden set, and scores you with Character Error Rate (Levenshtein
  distance / reference length).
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
  Sample IDs starting with `V` are the **visible set** (you can see expected
  output and get per-sample failure detail). IDs starting with `H` are the
  **hidden set** — you only ever see the aggregate CER for it, never the
  individual samples or their expected output.

## Scoring

Run `python3 prepare.py` to evaluate. It prints per-sample `FAIL` blocks for
the visible set (showing input, expected output, your output, and CER) and a
final line:

```
SCORE_START|VISIBLE_CER:x.xxxx|HIDDEN_CER:x.xxxx|TOTAL:x.xxxxxx|SCORE_END
```

`TOTAL = 0.3 * VISIBLE_CER + 0.7 * HIDDEN_CER`. **The hidden set dominates
the score.** A rule that fixes every visible failure but doesn't generalize
will not move `TOTAL` much and may even hurt it via regressions elsewhere.

## Critical constraint: generalize, don't memorize

You cannot see hidden-set samples, and you must not try to special-case
`dataset.txt` content. Do not:
- Add rules keyed off whole sample strings or suspiciously specific literal
  substrings that only make sense for one visible sample.
- Hardcode input→output string lookups anywhere in `train.py`.
- Modify `prepare.py` or `dataset.txt` to change what's being measured.

Every fix should be a general rule about how Preeti's ASCII glyph sequences
map to Devanagari — e.g. "when hakar-marker `m` follows a conjunct built
from X and Y, it attaches to Y not X" — expressed as a `character-map` entry
or a regex in `pre-rules`/`post-rules`. If you can't articulate *why* a rule
should be true beyond "it matches this one sample," don't add it.

## Workflow (repeat each iteration)

1. **Run `prepare.py`.** Read the `SCORE_START|...|SCORE_END` line and the
   `FAIL` blocks above it.
2. **Bucket failures by `[CATEGORY]`.** Look for the category with the most
   fails or highest total CER contribution — fix systematically, not
   sample-by-sample.
3. **Diagnose root cause**, not just the symptom:
   - Is a character simply missing/wrong in `character-map`?
   - Is this an ordering problem (matra/hakar appearing before vs. after
     the consonant it modifies) that needs a `pre-rules` or `post-rules`
     regex?
   - Is it a conjunct (e.g. त्र, ज्ञ, क्ष) that needs a rule ordered
     *before* a more general rule that would otherwise clobber it?
   - Rule order matters — `pre-rules` and `post-rules` are applied in list
     order per token. A fix can be broken by an earlier or later rule
     touching the same characters.
4. **Make the smallest general edit** that addresses the category (usually
   one `map.json` change).
5. **Re-run `prepare.py`.** Confirm:
   - The target category's visible failures decreased.
   - No previously-passing visible sample regressed (check the full FAIL
     list, not just the category you targeted).
   - `HIDDEN_CER` moved in the same direction as `VISIBLE_CER`, or at least
     didn't get worse — this is your best signal on whether the fix
     generalized or overfit.
6. **If `HIDDEN_CER` gets worse while `VISIBLE_CER` improves**, treat that
   as a strong overfitting signal: revert or loosen the rule and try a more
   general formulation.
7. Log what you changed and why (one line is fine) before moving to the
   next category, so later iterations don't re-litigate settled fixes.

## Stopping / reporting

Continue until either `TOTAL` stops improving across consecutive iterations
or you've addressed every category with visible failures. On each iteration,
report: the category you targeted, the specific `map.json`/`train.py` edit,
and the before/after `SCORE_START|...` line.