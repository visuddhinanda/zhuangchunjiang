#!/usr/bin/env python3
"""
Full 9-point validation for Pali-Chinese alignment output.

Usage:
    python validate.py <pali_jsonl> <chinese_txt> <output_jsonl>

Exit code:
    0  = all checks pass
    1  = one or more checks failed
    2  = bad arguments
"""
import json
import re
import sys

# Ensure UTF-8 stdout on Windows (Pali diacritics like ṃ ñ ā break cp936)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, OSError):
    pass


def main():
    if len(sys.argv) != 4:
        print("Usage: validate.py <pali_jsonl> <chinese_txt> <output_jsonl>")
        sys.exit(2)

    pali_path, txt_path, out_path = sys.argv[1:4]

    with open(out_path, encoding="utf-8") as f:
        out_lines = [l for l in f.read().splitlines() if l.strip()]
    with open(pali_path, encoding="utf-8") as f:
        in_lines = [l for l in f.read().splitlines() if l.strip()]
    with open(txt_path, encoding="utf-8") as f:
        cn_text = f.read()

    issues = []

    # Parse output entries
    errs = []
    extra_keys = []
    ids_out = []
    nulls = empty = 0
    non_str = 0
    for i, l in enumerate(out_lines, 1):
        try:
            o = json.loads(l)
            ids_out.append(o["id"])
            if set(o.keys()) not in ({"id", "content"}, {"id", "original", "content"}):
                extra_keys.append((i, o["id"]))
            c = o.get("content")
            if c is None:
                nulls += 1
            elif c == "":
                empty += 1
            elif not isinstance(c, str):
                non_str += 1
        except Exception as e:
            errs.append((i, str(e)[:100]))
    ids_in = [json.loads(l)["id"] for l in in_lines]

    # Concatenated Chinese text
    all_zh = "".join(
        (json.loads(l).get("content") or "") for l in out_lines
    )

    # Check 1: legal JSONL
    if not errs:
        print(f"1. JSONL legal:      PASS")
    else:
        print(f"1. JSONL legal:      FAIL  ({len(errs)} parse errors)")
        for i, msg in errs[:5]:
            print(f"   line {i}: {msg}")
        issues.append("JSONL parse errors")

    # Check 2: line count
    line_ok = len(out_lines) == len(in_lines)
    print(
        f"2. Line count:       out={len(out_lines)}, in={len(in_lines)}  "
        f"{'PASS' if line_ok else 'FAIL'}"
    )
    if not line_ok:
        issues.append(f"Line count mismatch (out={len(out_lines)}, in={len(in_lines)})")

    # Check 3: field schema
    if not extra_keys:
        print(f"3. Field schema:     PASS  (only {{id, content}} or {{id, original, content}})")
    else:
        print(f"3. Field schema:     FAIL  ({len(extra_keys)} entries with extra/missing keys)")
        for i, pid in extra_keys[:5]:
            print(f"   line {i}: {pid}")
        issues.append("Field schema violation")

    # Check 4: no null, all str
    if nulls == 0 and non_str == 0:
        print(f"4. No nulls / all str:  PASS  (empty strings: {empty})")
    else:
        print(f"4. No nulls / all str:  FAIL  (nulls={nulls}, non-str={non_str})")
        if nulls:
            issues.append(f"{nulls} null values")
        if non_str:
            issues.append(f"{non_str} non-string values")

    # Check 5: ID order
    order_ok = ids_in == ids_out
    print(f"5. ID order:         {'PASS' if order_ok else 'FAIL'}")
    if not order_ok:
        # show first mismatch
        for k in range(min(len(ids_in), len(ids_out))):
            if ids_in[k] != ids_out[k]:
                print(f"   first mismatch at line {k+1}: in={ids_in[k]} out={ids_out[k]}")
                break
        issues.append("ID order mismatch")

    # Check 6: anchor count
    anchors_src = len(re.findall(r"\[\[[^\]]+\]\]", cn_text))
    anchors_out = len(re.findall(r"\[\[[^\]]+\]\]", all_zh))
    anchor_ok = anchors_src == anchors_out
    print(
        f"6. Anchors [[...]]:  src={anchors_src}, out={anchors_out}  "
        f"{'PASS' if anchor_ok else 'FAIL'}"
    )
    if not anchor_ok:
        issues.append(f"Anchor count mismatch (src={anchors_src}, out={anchors_out})")

    # Check 7: note count
    notes_src = cn_text.count("{{note|")
    notes_out = all_zh.count("{{note|")
    note_ok = notes_src == notes_out
    print(
        f"7. Notes {{{{note|}}}}:    src={notes_src}, out={notes_out}  "
        f"{'PASS' if note_ok else 'FAIL'}"
    )
    if not note_ok:
        issues.append(f"Note count mismatch (src={notes_src}, out={notes_out})")

    # Check 8: char-level identity
    src_zh = re.sub(r"\s+", "", cn_text)
    out_zh = re.sub(r"\s+", "", all_zh)
    char_ok = src_zh == out_zh
    print(
        f"8. Char-level:       src={len(src_zh)}, out={len(out_zh)}  "
        f"{'PASS' if char_ok else 'FAIL'}"
    )
    if not char_ok:
        # find first diff
        i = j = 0
        while i < min(len(src_zh), len(out_zh)):
            if src_zh[i] != out_zh[j]:
                print(f"   first diff at pos {i}: src={src_zh[i]!r}  out={out_zh[j]!r}")
                print(f"   src ctx: ...{src_zh[max(0, i-25):i+30]}...")
                print(f"   out ctx: ...{out_zh[max(0, j-25):j+30]}...")
                break
            i += 1
            j += 1
        else:
            # equal up to min length, one is longer
            longer = "out" if len(out_zh) > len(src_zh) else "src"
            extra = (out_zh if longer == "out" else src_zh)[min(len(src_zh), len(out_zh)):]
            print(f"   {longer} has {len(extra)} extra chars: {extra[:60]!r}...")
        issues.append(
            f"Character diff (out - src = {len(out_zh) - len(src_zh)})"
        )

    # Check 9: half-width punct between Chinese
    flagged = []
    for l in out_lines:
        try:
            o = json.loads(l)
        except Exception:
            continue
        c = o.get("content", "") or ""
        if not c:
            continue
        if re.search(r"[一-鿿]:[一-鿿、-〿「『]", c):
            flagged.append((o["id"], "colon"))
        if re.search(r"[一-鿿],[一-鿿]", c):
            flagged.append((o["id"], "comma"))
        if re.search(r"[一-鿿];[一-鿿]", c):
            flagged.append((o["id"], "semicolon"))
    if not flagged:
        print(f"9. Half-width punct: PASS  (no `,` `:` `;` between Chinese chars)")
    else:
        print(f"9. Half-width punct: FAIL  ({len(flagged)} flagged)")
        for pid, t in flagged[:10]:
            print(f"   {pid}: half-width {t}")
        issues.append(f"Half-width punctuation in {len(flagged)} entries")

    print()
    if issues:
        print(f"==== RESULT: FAILED — {len(issues)} issue(s) ====")
        for iss in issues:
            print(f"  - {iss}")
        sys.exit(1)
    else:
        print("==== RESULT: ALL CHECKS PASSED ====")
        sys.exit(0)


if __name__ == "__main__":
    main()
