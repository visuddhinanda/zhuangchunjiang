# Alignment rules

Detailed rules for sentence-level Pali ↔ Chinese alignment in zhuangchunjiang DN.

## Output schema

Every line of `jsonl/<path>.jsonl`:

```json
{"id": "94-N-A-B", "chinese": "..."}
```

- Exactly two keys: `id` and `chinese`.
- `id` matches input's id verbatim.
- `chinese` is a string (possibly empty). Never `null`. Never other types.

## ID semantics

- ID format: `94-<paragraph>-<start_word>-<end_word>`.
- The book number `94` corresponds to DN (Digha Nikāya).
- Paragraph numbers are monotonically increasing across files.
- Within a paragraph, word ranges are non-overlapping and cover the paragraph.

## Character-level fidelity

The single hardest rule. Operational definition:

```
strip_whitespace(concat(out[i].chinese for i in 0..N)) ==
strip_whitespace(read("chunk/<path>.txt"))
```

Where `strip_whitespace` removes ALL whitespace (spaces, tabs, newlines). This
allows variation in line breaks and indentation between the JSONL and the source
txt while requiring all visible characters (including punctuation, numbers,
anchors, notes) to match.

## Anchors `[[...]]`

Source uses two anchor formats:
- `[[chinese_word]]` — just the term.
- `[[pali_key#chinese_word]]` — pali_key (latin/diacritic) + `#` + chinese_word.

**Rules**:
1. Anchors must appear in output exactly as in source — same text, same position relative
   to surrounding Chinese.
2. Anchor count (`re.findall(r"\[\[[^\]]+\]\]", text)`) must be equal.
3. An anchor cannot be split across IDs. The entire `[[...]]` lives within one ID's
   `chinese` field.
4. Wrong anchor keys are preserved as-is (see pitfalls #8).

## Notes `{{note|...}}`

Source uses:

```
{{note|trigger=<chinese_word>|text=<annotation>}}
```

**Rules**:
1. The entire `{{note|...}}` block lives within one ID's `chinese` field; cannot split.
2. Note count must be equal between source and output.
3. The `trigger` should typically match a Chinese word right before the note, but
   sometimes doesn't (see pitfalls #10). Preserve as-is.

## Empty strings

Used when the source txt has no Chinese translation corresponding to a Pali ID. Examples:
- Pali residual fragments / variant readings without translation
- Pali closing formulas (`Ettāvatā kho...`) the translator chose to omit

**Never** use empty string to:
- Avoid writing content
- Replace content that exists but is hard to align
- Skip an ID you're unsure how to split

Empty string is **only** for confirmed source omissions.

## Concatenation order

Output IDs concatenate in the order they appear in the file. This must match the
source txt's reading order. When source Chinese inverts Pali order (rare but real),
you split Chinese by **position** (not semantic correspondence) so concatenation
remains correct.

## Quote layers

The source uses Chinese quotes in three layers:

| Layer | Mark | Use |
|---|---|---|
| Outer | `「」` | Direct speech: Buddha says "X" |
| Inner | `『』` | Quote within speech: Buddha says "I heard Y said: 'Z'" |
| Innermost | `「」` (reused) | Rare, third layer |

Some quotes span multiple paragraphs/IDs. Don't open a new outer `「` at the start
of a sub-paragraph when the speech continues — the source txt won't have it either.

## Paragraph numbers `(NNN)`

Source has `(NNN)` markers at the end of certain paragraphs (paragraph boundaries
in the larger work). They're NOT in every paragraph.

When present, they always sit at the end of the last ID of that paragraph's content,
right before the next paragraph (or section heading).

## Section headings

Some paragraphs are titles, formatted as a short Pali line. Pali ID for a heading
typically has range like `2-2`, `2-3`, `2-5`, `2-4` — short.

In the source txt, headings appear as standalone short lines. They're typically
the only content of their paragraph (single-ID paragraph).

## Sub-section name quirks

Sub-section file naming may not be uniform. Examples:
- `chunk/dn2/14_1.jsonl` → `chunk/dn2/14_1.txt`
- `chunk/dn2/16_1.jsonl` → `chunk/dn2/16_1.txt`
- `chunk/dn2/17_2.jsonl` → `chunk/dn2/17.txt`  (not 17_2.txt!)

Always verify the txt path before validation. Document the actual path in the report.

## What to do when stuck

If the validator shows a char-level diff and you can't see why:

1. Run `diff_char.py` to find the exact position and which ID contains it.
2. Read the source txt around that position character-by-character.
3. Compare to your written content character-by-character (don't trust paraphrase
   from memory).
4. If still stuck, dump your ID range to a file and `cat` it for side-by-side
   visual comparison.

If you can't decide how to split a paragraph that has multiple Pali IDs but a
single Chinese passage:

1. Split at obvious boundaries first (sentence-final punctuation, quote
   transitions).
2. If Pali splits more finely than Chinese, look for sub-clause boundaries.
3. If still ambiguous, prefer to keep semantically related content together
   (don't split mid-phrase).
4. If a Pali ID has no clear Chinese counterpart, check whether it's a
   confirmed source omission (use `""`) or whether you missed where the Chinese
   maps.

## What NOT to do

- Don't run validate.py against `chunk/<path>.txt` if no such file exists; first
  verify the path (cf. 17_2 → 17.txt).
- Don't "improve" the source (no fixing typos, no normalizing punctuation, no
  re-translating).
- Don't write to `jsonl/<path>.jsonl` if it already exists and is verified —
  only the current task's target file.
- Don't commit, push, or delete files. Don't update `git` config.
