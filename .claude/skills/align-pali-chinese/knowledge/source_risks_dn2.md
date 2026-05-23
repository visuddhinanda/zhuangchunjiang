# Source-text risks catalog (DN.2, files 14_1 → 18)

Running list of confirmed source-text quirks found during alignment. These are
**source** issues (莊春江译), not Claude's writing errors. For human reviewer.

Update this file as new issues are found in subsequent files.

## A. Anchor key vs Pali content mismatch

| File | ID | Source anchor | Actual Pali |
|---|---|---|---|
| 16_2 | `94-379-79-129` | `[[kāmataṇhā#有的渴愛]]` | `bhavataṇhā` |
| 17_1 | various | (some terms have outdated keys) | — |
| 18 | `94-771-2-18` etc. (6 places) | `[[brahmā sahampati#梵王常童子]]` | `sanaṅkumāro` |

## B. Cross-paragraph quote unbalance

| File | ID | Symptom |
|---|---|---|
| 18 | `94-744-105-119` | Source has `」` where `』` expected (inner quote ended with outer mark) |
| 18 | `94-752-227-238` | Para 752 ends without closing outer `』` (unclosed across line 20) |
| 16_X | various | Multi-paragraph speeches sometimes don't close at expected boundary |

## C. Pali word not translated in Chinese

| File | ID | Pali term omitted in Chinese |
|---|---|---|
| 16_5 | `94-616-139-145` | "vāseṭṭhā" (襪謝德們) elided in second occurrence |
| 16_5 | `94-572-36-42` | "Atha kho" (那時) not translated |
| 18 | `94-744-287-295` | "bhante" (大德) omitted |

## D. Source汉文 typos / odd phrasings

| File | ID | Phrasing | Note |
|---|---|---|---|
| 16_5 | `94-721-61-73` | "我們將為了為了大善見王..." | "為了" duplicated |
| 16_5 | `94-721-108-129` | same | same |
| 17_1 | `94-664-86-101` | {{note|}} trigger="遺體供養" but text content is about "需要女子者的女子" | trigger/text mismatch |
| 17_2 | various | "三十三天天神" inconsistent: sometimes "們" suffix, sometimes not | |
| 17_1 | 形色 vs 容色 | Same Pali word `vaṇṇena` rendered differently in different contexts | |
| 17_1 | "辣麼村" vs "羅摩村" | Same place name written 2 ways in adjacent IDs | |

## E. Sub-section txt filename quirk

| jsonl | Expected txt | Actual txt |
|---|---|---|
| `dn2/17_2.jsonl` | `dn2/17_2.txt` (missing) | `dn2/17.txt` |

(no other instances yet confirmed)

## F. Word-order inversion (Pali order vs Chinese order)

| File | ID range | Inversion |
|---|---|---|
| 16_5 | `94-564-45-51` ↔ `94-564-52-58` | Pali: "assembly unsatisfied; king silent" → Chinese: "king silent, assembly unsatisfied" |
| 16_5 | `94-564-143-149` ↔ `94-564-150-155` | same pattern (3 occurrences in 564) |
| 16_5 | `94-577-2-5` ↔ `94-578-2-6` | verse half-lines inverted |

## G. Source omissions (`""` empty entries)

| File | ID | Pali content |
|---|---|---|
| 14_3 | 3 places | "Ettāvatā kho ānanda..." formula |
| 15 | 3 places | same formula |
| 17_2 | `94-731-189-194` | residual fragment "Tesaṃ kho panānanda, vā." |

## H. Source duplication

| File | Paragraph | Duplication |
|---|---|---|
| 17_1 | para 708 (Dhamma lotus pond railings) | Source writes "有二種欄杆..." + "被兩道欄杆圍繞..." (same content twice). Pali has only 3 sentences |

## I. Pali variant readings ([SI., PĪ., KA., SYĀ. etc.])

Pali jsonl often contains square-bracketed variant readings (`[ ekantato (syā.)]`).
These are not translated and shouldn't appear in Chinese output. Always present.

## J. Inconsistent punctuation translation

Pali `;` → sometimes Chinese `；`, sometimes `。`, sometimes `，`. No clear rule;
follow source verbatim.

Pali `–` (em-dash, introducing direct speech) → typically Chinese `：` colon.

---

## How to add new entries

When you discover a new source issue during alignment:

1. Verify it's a source issue, not your writing error (compare to `chunk/<path>.txt`).
2. Add a row to the relevant table (or create a new category).
3. Include: file, ID, symptom, brief explanation.

This file accumulates institutional knowledge across the project. Keep it current.
