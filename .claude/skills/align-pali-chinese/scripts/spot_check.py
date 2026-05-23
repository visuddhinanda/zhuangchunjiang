#!/usr/bin/env python3
"""
Spot-check the output by inspecting section headings, suspected verses
(short entries), repeated entries, and random samples.

Usage:
    python spot_check.py <output_jsonl> [pali_jsonl] [--seed N] [--n N]

  --seed N     RNG seed for random selection (default 1)
  --n N        Number of random samples (default 8)
"""
import json
import random
import re
import sys
from collections import Counter

# Ensure UTF-8 stdout on Windows (Pali diacritics like ṃ ñ ā break cp936)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, OSError):
    pass


def parse_args(argv):
    out_path = None
    pali_path = None
    seed = 1
    n = 8
    positional = []
    i = 1
    while i < len(argv):
        a = argv[i]
        if a == "--seed":
            seed = int(argv[i + 1])
            i += 2
        elif a == "--n":
            n = int(argv[i + 1])
            i += 2
        else:
            positional.append(a)
            i += 1
    if not positional:
        print("Usage: spot_check.py <output_jsonl> [pali_jsonl] [--seed N] [--n N]")
        sys.exit(2)
    out_path = positional[0]
    pali_path = positional[1] if len(positional) > 1 else None
    return out_path, pali_path, seed, n


def main():
    out_path, pali_path, seed, n = parse_args(sys.argv)

    with open(out_path, encoding="utf-8") as f:
        out = {}
        order = []
        for l in f.read().splitlines():
            if not l.strip():
                continue
            o = json.loads(l)
            out[o["id"]] = o.get("chinese") or ""
            order.append(o["id"])

    pali = {}
    if pali_path:
        with open(pali_path, encoding="utf-8") as f:
            for l in f.read().splitlines():
                if not l.strip():
                    continue
                o = json.loads(l)
                pali[o["id"]] = o.get("content", "").strip()

    # Section headings: very short entries (≤12 Chinese chars), often paragraph 2-2 or 2-3
    print("=== Suspected section headings (≤ 12 chars) ===")
    for pid in order:
        c = out[pid]
        if 0 < len(c) <= 12:
            print(f"  {pid}: {c}")

    # Empty entries (source omissions)
    empties = [pid for pid in order if out[pid] == ""]
    if empties:
        print()
        print(f"=== Empty entries ({len(empties)} — source omissions) ===")
        for pid in empties:
            print(f"  {pid}")

    # Long entries (likely contain notes, verses, or composite content)
    print()
    print("=== Longest 5 entries (potential note/composite content) ===")
    longest = sorted(out.items(), key=lambda kv: -len(kv[1]))[:5]
    for pid, c in longest:
        print(f"  {pid}  len={len(c)}")
        print(f"    head: {c[:50]}...")
        print(f"    tail: ...{c[-50:]}")

    # Repeated entries (likely formulas)
    print()
    print("=== Most repeated content (≥3 occurrences) ===")
    cnt = Counter(c for c in out.values() if 0 < len(c) <= 50)
    for c, k in cnt.most_common(8):
        if k < 3:
            break
        print(f"  ×{k}  {c}")

    # Paragraph-number markers (NNN) per ID
    pn_re = re.compile(r"\(\d{2,4}\)")
    pn_count = 0
    for c in out.values():
        pn_count += len(pn_re.findall(c))
    print()
    print(f"=== Paragraph numbers (NNN) found in output: {pn_count} ===")

    # Random spot checks
    print()
    print(f"=== Random spot checks (seed={seed}, n={n}) ===")
    random.seed(seed)
    picks = random.sample(order, min(n, len(order)))
    for pid in sorted(picks, key=lambda x: tuple(int(p) for p in x.split("-")[1:])):
        print(f"  {pid}")
        if pid in pali:
            print(f"    PALI: {pali[pid][:70]}")
        print(f"    ZH  : {out[pid][:70]}")


if __name__ == "__main__":
    main()
