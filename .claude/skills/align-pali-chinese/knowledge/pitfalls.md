# Common pitfalls catalog

Sources of error and how to detect/fix them. Each entry: **detection** (how the
validator catches it or what to look for) and **fix** (what to do).

These are the actual patterns of mistakes made over 13 DN.2 alignments (14_1 → 18).
Read this carefully before starting any new file. **Most failures are repeats of
these patterns.**

---

## 1. Half-width punctuation between Chinese characters

**Examples**:
- `法與律,那是` (should be `法與律，那是`)
- `我是這樣淨信者:『` (should be `我是這樣淨信者：『`)
- `對你的教說之他處;` (should be `對你的教說之他處；`)

**Why it happens**: When typing fast or using a non-CJK keyboard, half-width
`,` `:` `;` slip in.

**Detection**: `validate.py` check #9 — flags any half-width `,` `:` `;` between
two Chinese characters.

**Fix**: `Edit` the specific entry, swap to full-width `，` `：` `；`.

---

## 2. Missing paragraph numbers `(NNN)`

**Examples**:
- `94-504-166-171` missing trailing `(191)`
- `94-506-310-319` missing trailing `(192)`
- `94-791-116-126` missing trailing `(287)`
- `94-795-191-209` missing trailing `(288)`
- `94-797-158-168` missing trailing `(289)`

**Why it happens**: Paragraph number `(NNN)` is always at the very end of the last
ID of paragraph N's content. It's easy to overlook when the last ID is a transition
phrase like `召喚三十三天天神們：` (which doesn't "feel" like an ending).

**Detection**: Char-level diff in `validate.py` check #8 will reveal it.

**Fix**: Identify which ID owns the (NNN) marker by reading the source txt line by line,
then `Edit` to append `(NNN)`.

**Prevention**: Before writing, scan the source txt for all `(NNN)` markers and note
which ID they belong to.

---

## 3. Cross-paragraph quote nesting

**Examples**:
- Buddha's speech `「...」` may span 3–10 paragraphs. Don't add new `「` at each paragraph start.
- Inside Buddha's speech, the Buddha may quote someone with `『...』`. If that quote spans
  multiple IDs, treat `『...』` as outer for those IDs.
- When an outer `「」` contains an inner `『』`, the inner may have its own `「」` (rare but exists in DN.18).

**Rule**: Read the source txt carefully to determine where each quote starts and ends.
Don't infer quote layers from Pali.

**Fix when mismatched**: Track the quote layer in your head paragraph by paragraph.
If validator shows a diff at a quote boundary, the cause is usually an extra or
missing `「` / `『`.

---

## 4. Word-order inversion between Pali and Chinese

**Examples**:
- `94-564-45-51` (Pali: assembly unsatisfied) ↔ `94-564-52-58` (Pali: king silent).
  Chinese source has these inverted: "轉輪王沈默，剎帝利眾就成為不滿足的".
- `94-577-2-5` / `94-578-2-6` — verse half-lines inverted.

**Rule**: Output concatenation must equal source txt verbatim. ID order cannot change.
So when Chinese inverts Pali order, **split the Chinese text by position** (not by semantic
match to Pali) so that concatenation matches source.

**Example mapping for 564**:
- `94-564-45-51`: "比丘們！有時，轉輪王沈默，"  (semantic match was "assembly unsatisfied", but we put "king silent" here)
- `94-564-52-58`: "剎帝利眾就成為不滿足的。"

Acknowledge in the report's 源文本风险 section that semantic alignment is reversed.

---

## 5. `pe` (Pali) vs 中略 (Chinese) inconsistency

**Examples**:
- DN.16 16_4 para 488: Pali uses `pe`, but Chinese source has the **full** unabridged
  text — no 中略.
- DN.16 16_4 para 489: Pali has full text, but Chinese **does** use 中略.

**Rule**: **Never** infer from Pali whether Chinese should use 中略. Always read
the source txt and follow it verbatim.

**Detection**: Char-level diff at the point where Chinese diverges from your assumption.

**Fix**: Re-read source paragraph carefully; restructure entries to match actual Chinese.

---

## 6. Source duplication

**Example**: DN.17 17_1 para 708. Chinese source writes the same content twice
(once as "有二種欄杆..." then again as "被兩道欄杆圍繞..."), but Pali has only 3
sentences for para 708.

**Rule**: Concatenate the duplicate content into one of the IDs (typically the last)
to preserve char-level identity. Note in 源文本风险 section.

---

## 7. Source omission (no Chinese for a Pali sentence)

**Examples**:
- DN.16 14_3 / 15: Pali "Ettāvatā kho ānanda..." closing formula missing in 3 places.
- DN.17 17_2 `94-731-189-194`: Pali residual fragment "Tesaṃ kho panānanda, vā." with
  no Chinese counterpart.

**Rule**: Use empty string `""` (not `null`, not a guessed translation).

**Detection**: After writing, check that `Empty` count in validate output matches the
number of confirmed source omissions you noted while reading.

**Note**: If you encounter a `null` value (deprecated from earlier versions), convert to
`""`.

---

## 8. Anchor key typos in source

**Examples**:
- `94-379-79-129` (DN.16 16_2): anchor `[[kāmataṇhā#有的渴愛]]` but Pali is `bhavataṇhā`.
- `94-771-2-18` (DN.18): anchor `[[brahmā sahampati#梵王常童子]]` but Pali is `sanaṅkumāro`.

**Rule**: Preserve the source anchor key verbatim, even if it's wrong. Note in
源文本风险 for human review.

**Why preserve**: Per the project rule "源汉文笔误...按原样保留". The validator only
checks anchor count, not key correctness.

---

## 9. Source-internal punctuation inconsistency

**Examples**:
- DN.18 source uses `。` (period) in places where Pali has `;` (semicolon).
- Sometimes the same template appears with `。` in one occurrence and `，` in another.
- Spacing: source may have "產生 ，" (with space) which gets stripped to "產生，".

**Rule**: Always defer to source txt. Don't try to "normalize" — preserve exactly.

---

## 10. {{note}} trigger ≠ text mismatch

**Example**: DN.17 17_1 `94-664-86-101`: trigger="遺體供養" but text actually quotes
content about "需要女子者的女子" (an unrelated annotation that got pasted into wrong place).

**Rule**: Preserve the {{note}} block verbatim, even if trigger and text don't match.
Note in 源文本风险 for human review.

---

## 11. Source typos in Chinese characters

**Examples**:
- DN.17 17_2 `94-721-61-73`: "我們將為了為了大善見王的看見前往" — "為了" repeated twice.
- DN.18 source has "三十三天天神" sometimes with `們` and sometimes without (inconsistent
  pluralization).
- Words sometimes appear in different forms across para 718 (with 們) vs para 754 (without).

**Rule**: Preserve verbatim. Note in 源文本风险 if confusing for human reader.

---

## 12. Source txt filename quirk

**Example**: DN.17 17_2 corresponds to `chunk/17.txt`, not `chunk/17_2.txt`.

**Rule**: When `/align <X_Y>` is invoked, first check whether `chunk/<X_Y>.txt` exists.
If not, try `chunk/<X>.txt` (the parent name). Document the source path in the report.

---

## Iteration loop

Detection → fix → re-validate. Run `validate.py` after each fix until it passes.
Then run `spot_check.py` to confirm semantic plausibility.

**Don't write all fixes in one batch and skip re-validation**: each fix may expose
the next problem (multiple latent issues are common — DN.18 needed 8 fix rounds).
