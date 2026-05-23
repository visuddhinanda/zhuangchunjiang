---
name: align-pali-chinese
description: Sentence-level alignment of Pali source (chunk/X/Y.jsonl) to Chinese translation (chunk/X/Y.txt), producing 1:1 JSONL output (jsonl/X/Y.jsonl) with character-level fidelity to the Chinese source. Use when the user types `/align <path>` (e.g. `/align dn2/19`).
---

# align-pali-chinese

巴利—汉文逐句对齐 skill。基于 zhuangchunjiang 项目 DN.2 前 13 篇（14_1 至 18）的实战经验沉淀。

## When to use

User types `/align <path>` — e.g. `/align dn2/19`. The `<path>` is relative to `chunk/`
and `jsonl/`, without extension.

## Inputs

| File | Contents |
|---|---|
| `chunk/<path>.jsonl` | Pali sentences, one JSON per line, schema `{"id": "94-N-A-B", "content": "..."}` |
| `chunk/<path>.txt` | Chinese translation by 莊春江, free-flowing across lines with `[[...]]` anchors and `{{note\|trigger=...\|text=...}}` annotations |

⚠ **Source txt filename caveat**: For sub-sections (e.g. `17_2.jsonl`), the txt may be 
named without the `_N` suffix (`17.txt`, not `17_2.txt`). Always verify before assuming.

## Output

`jsonl/<path>.jsonl` — 1:1 with input, schema strictly `{"id", "chinese"}`.

## Hard constraints (acceptance criteria, all 11 must pass)

1. **Legal JSONL** — every line parses.
2. **Line count** matches input `chunk/<path>.jsonl`.
3. **Field schema** exactly `{id, chinese}` — no extra keys, no missing keys.
4. **`chinese` is always a string**, never `null`. Source omissions use `""`.
5. **ID order** matches input exactly.
6. **`[[anchor]]` count** equals source txt count.
7. **`{{note|}}` count** equals source txt count.
8. **Character-level identity**: concatenate all `chinese` fields, strip whitespace; 
   must equal source txt with whitespace stripped.
9. **No half-width `:` `,` `;`** between adjacent Chinese characters (must be `：` `，` `；`).
10. **Spot checks pass** — headings, verses, repeated formulas, random sentences.
11. **`git status`** shows only `jsonl/<path>/` as untracked. No other files touched.

## Workflow

### 0. Pre-flight

```bash
# Confirm source files exist; check sizes
wc -l chunk/<path>.jsonl chunk/<path>.txt
# Inventory: line count, paragraph range, paragraphs with >5 sentences
python .claude/skills/align-pali-chinese/scripts/inventory.py chunk/<path>.jsonl
```

### 1. Read both source files in full

`Read chunk/<path>.jsonl` and `Read chunk/<path>.txt`. Do not skim — the alignment 
requires holding both in context.

### 2. Plan paragraph-by-paragraph mapping

For each Pali paragraph (IDs sharing same paragraph number N in `94-N-...`):
- Locate the corresponding span in source txt.
- Plan how to split the Chinese span across the Pali IDs.
- Take note of cross-paragraph quotes, repeated formulas, ellipses (`……（中略）`).

### 3. Write output in one `Write` tool call

All entries at once. Do not write piecemeal.

### 4. Validate

```bash
python .claude/skills/align-pali-chinese/scripts/validate.py \
  chunk/<path>.jsonl chunk/<path>.txt jsonl/<path>.jsonl
```

If any check fails, identify and fix. Common fixes:
- Half-width punct → use Edit to swap with full-width
- Char-level diff → use `diff_char.py` to locate exact position and which ID
- Missing `(NNN)` paragraph numbers → check end of each `(...)` group

### 5. Spot check

```bash
python .claude/skills/align-pali-chinese/scripts/spot_check.py \
  jsonl/<path>.jsonl chunk/<path>.jsonl --seed 1
```

Inspect headings, repeated formulas, verses, random entries.

### 6. Confirm scope

```bash
git status --short
```

Should show only `?? jsonl/<path>/` (or similar limited untracked). No modifications 
to already-accepted files.

### 7. Produce report

Use `templates/report.md` as the skeleton. Fill in:
- Pass/fail of each of 11 checks
- Self-introduced fixes during writing (be specific: ID + symptom + correction)
- Spot check conclusions
- Source text risks / human review suggestions (real source bugs, not your bugs)
- Changed files list with timestamps

## Critical knowledge

Read these before starting:

- **`knowledge/pitfalls.md`** — 11 categories of pitfalls learned from DN.2 alignments
- **`knowledge/source_risks_dn2.md`** — catalog of confirmed source text quirks
- **`knowledge/rules.md`** — detailed alignment rules and edge cases

## Resources

| Path | Purpose |
|---|---|
| `scripts/validate.py` | Full 11-point validation |
| `scripts/diff_char.py` | Locate first character-level diff with context |
| `scripts/spot_check.py` | Inspect headings/verses/random entries |
| `scripts/inventory.py` | Pre-flight inventory (sentence count, paragraph stats) |
| `templates/report.md` | Acceptance report template |
| `knowledge/pitfalls.md` | Common pitfall catalog |
| `knowledge/source_risks_dn2.md` | Known source text issues catalog |
| `knowledge/rules.md` | Detailed alignment rules |

## Constraints (what NOT to do)

- Do **not** modify already-accepted files (`jsonl/<path>` if already verified).
- Do **not** commit, push, or delete files.
- Do **not** self-translate when source omits. Use `""`.
- Do **not** "fix" source typos / unclosed quotes / wrong anchor keys — preserve them 
  and list in the report's "源文本风险" section.
- Do **not** infer alignment from Pali alone — the Chinese source txt is the final 
  authority for what to output.
