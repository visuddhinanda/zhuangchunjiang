#!/usr/bin/env python3
"""
Locate character-level diffs between output and source txt, with
context and the containing ID so you can Edit precisely.

Usage:
    python diff_char.py <output_jsonl> <chinese_txt> [max_diffs]

Default max_diffs=10.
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
    if len(sys.argv) < 3:
        print("Usage: diff_char.py <output_jsonl> <chinese_txt> [max_diffs]")
        sys.exit(2)
    out_path, txt_path = sys.argv[1:3]
    max_diffs = int(sys.argv[3]) if len(sys.argv) > 3 else 10

    with open(out_path, encoding="utf-8") as f:
        out_lines = [l for l in f.read().splitlines() if l.strip()]
    with open(txt_path, encoding="utf-8") as f:
        cn_text = f.read()

    # Build ID→position-range map (after whitespace strip)
    boundaries = []
    all_parts = []
    cum = 0
    for l in out_lines:
        try:
            o = json.loads(l)
        except Exception:
            continue
        c = o.get("chinese", "") or ""
        ch = re.sub(r"\s+", "", c)
        boundaries.append((cum, cum + len(ch), o["id"], c))
        all_parts.append(ch)
        cum += len(ch)
    out_zh = "".join(all_parts)
    src_zh = re.sub(r"\s+", "", cn_text)

    if src_zh == out_zh:
        print(f"PERFECT MATCH  (length {len(src_zh)})")
        return

    print(f"src={len(src_zh)}, out={len(out_zh)}, delta(out-src)={len(out_zh) - len(src_zh)}")
    print()

    def find_id(j):
        for s, e, pid, _ in boundaries:
            if s <= j < e:
                return pid
        return None

    i = j = 0
    diffs = 0
    while i < min(len(src_zh), len(out_zh)) and diffs < max_diffs:
        if src_zh[i] != out_zh[j]:
            pid = find_id(j)
            print(f"diff #{diffs+1}  pos {i}:  src={src_zh[i]!r}  out={out_zh[j]!r}  in_id={pid}")
            print(f"  src: ...{src_zh[max(0,i-30):i+40]}...")
            print(f"  out: ...{out_zh[max(0,j-30):j+40]}...")
            print()
            diffs += 1
        i += 1
        j += 1

    if diffs == 0 and len(src_zh) != len(out_zh):
        # one is a prefix of the other
        longer = "out" if len(out_zh) > len(src_zh) else "src"
        common = min(len(src_zh), len(out_zh))
        extra = (out_zh if longer == "out" else src_zh)[common:]
        print(f"Strings match up to char {common}; {longer} has {len(extra)} extra chars.")
        print(f"  extra: {extra[:80]!r}")


if __name__ == "__main__":
    main()
