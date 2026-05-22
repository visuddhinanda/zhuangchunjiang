#!/bin/bash
for BOOK in "$@"; do
    for f in chunk/$BOOK/*.jsonl; do
        name=$(basename $f .jsonl)
        claude --print "/align $BOOK/$name"
    done
done