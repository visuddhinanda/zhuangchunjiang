#!/usr/bin/env python3
"""
Pre-flight inventory: sentence count, paragraph range, single-line paragraphs,
paragraphs with > N sentences.

Usage:
    python inventory.py <pali_jsonl> [threshold]

  threshold: paragraphs with sentence count > threshold are listed (default 5)
"""
import json
import sys
from collections import Counter

# Ensure UTF-8 stdout on Windows (Pali diacritics like ṃ ñ ā break cp936)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, OSError):
    pass


def main():
    if len(sys.argv) < 2:
        print("Usage: inventory.py <pali_jsonl> [threshold]")
        sys.exit(2)
    path = sys.argv[1]
    threshold = int(sys.argv[2]) if len(sys.argv) > 2 else 5

    with open(path, encoding="utf-8") as f:
        ids = [json.loads(l)["id"] for l in f.read().splitlines() if l.strip()]

    paras = [int(i.split("-")[1]) for i in ids]
    c = Counter(paras)

    print(f"=== Inventory: {path} ===")
    print(f"Total Pali sentences: {len(ids)}")
    print(f"First ID: {ids[0]}")
    print(f"Last  ID: {ids[-1]}")
    print(f"Paragraph range: {min(paras)} → {max(paras)}  ({len(c)} paragraphs)")
    print(f"Single-sentence paragraphs: {sum(1 for p in c if c[p] == 1)}")
    print()
    print(f"Paragraphs with > {threshold} sentences:")
    big = [(p, n) for p, n in sorted(c.items()) if n > threshold]
    for p, n in big:
        print(f"  para {p}: {n}")
    print()
    print(f"Largest 5 paragraphs:")
    for p, n in sorted(c.items(), key=lambda kv: -kv[1])[:5]:
        print(f"  para {p}: {n} sentences")


if __name__ == "__main__":
    main()
