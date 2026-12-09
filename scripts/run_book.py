#!/usr/bin/env python3
"""整本书一键：映射 -sp → 提取 -ex → 切点对齐 → 合并 -m。只对齐，不上传。

用法：
    python3 -B scripts/run_book.py <书> [--jobs 3] [--model opus] [--only 名,名]

可断点续跑：
- -sp 从 html/<书>/para_map.jsonl 末条接着扫；
- -ex 跳过 chunk/ 已有的文件；
- 对齐跳过 align/<书>/<名>.jsonl 已存在的文件（失败的不写 align，下次会重跑）；
- 合并只对已有 align 的文件按 para_map 行号逐个跑，不会用 null 覆盖。

每个文件的对齐日志在 upload/log/<书>_<名>.log，结果追加到 upload/log/<书>_run.jsonl。
"""

import argparse
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = str(ROOT / "tmp/python3/bin/python")
LOG = ROOT / "upload/log"


def run(cmd, log):
    with open(log, "w", encoding="utf-8") as f:
        return subprocess.run(
            cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT
        ).returncode


def dahlia(flag, book, log, *extra):
    rc = run([PY, "-B", "-m", "dahlia", flag, book, *extra], log)
    tail = [ln for ln in open(log, encoding="utf-8") if "[E]" in ln or "[W]" in ln]
    return rc, tail


def names_of(book):
    m = ROOT / "chunk" / book / "para_map.jsonl"
    return [
        json.loads(ln)["text"].removesuffix(".txt")
        for ln in open(m, encoding="utf-8")
        if ln.strip()
    ]


def align_one(book, name, model):
    log = LOG / f"{book}_{name}.log"
    t0 = time.time()
    rc = run(
        [
            sys.executable,
            "-B",
            str(ROOT / "scripts/cut_align.py"),
            f"chunk/{book}/{name}.jsonl",
            f"chunk/{book}/{name}.txt",
            f"align/{book}/{name}.jsonl",
            "--model",
            model,
        ],
        log,
    )
    last = [ln for ln in open(log, encoding="utf-8") if ln.strip()]
    last = last[-1].strip() if last else ""
    m = re.search(r"待人工 (\d+).*'usd': ([\d.]+)", last)
    return {
        "name": name,
        "ok": rc == 0,
        "left": int(m.group(1)) if m else None,
        "usd": float(m.group(2)) if m else None,
        "sec": round(time.time() - t0),
        "last": last[:200],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("book")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--model", default="opus")
    ap.add_argument("--only", help="只做这些文件名（逗号分隔）")
    ap.add_argument("--skip-sp", action="store_true")
    a = ap.parse_args()
    book = a.book
    LOG.mkdir(parents=True, exist_ok=True)

    # 1. 映射
    if not a.skip_sp:
        rc, warn = dahlia("-sp", book, LOG / f"sp_{book}.log")
        print(f"[映射] 退出 {rc}，警告/错误 {len(warn)}", flush=True)
        for w in warn[:10]:
            print("   ", w.strip()[:160])
        if rc != 0:
            print("映射失败，停止。见", LOG / f"sp_{book}.log")
            return 1

    # 2. 提取
    rc, warn = dahlia("-ex", book, LOG / f"ex_{book}.log")
    print(f"[提取] 退出 {rc}，警告 {len(warn)}", flush=True)
    for w in warn[:10]:
        print("   ", w.strip()[:160])
    if rc != 0:
        return 1

    # 3. 对齐
    names = names_of(book)
    if a.only:
        want = set(a.only.split(","))
        names = [n for n in names if n in want]
    todo = [
        n
        for n in names
        if not (ROOT / "align" / book / f"{n}.jsonl").exists()
        and (ROOT / "chunk" / book / f"{n}.txt").exists()
    ]
    (ROOT / "align" / book).mkdir(parents=True, exist_ok=True)
    print(f"[对齐] 共 {len(names)} 个文件，待做 {len(todo)}", flush=True)
    results, usd = [], 0.0
    with (
        ThreadPoolExecutor(a.jobs) as ex,
        open(LOG / f"{book}_run.jsonl", "a", encoding="utf-8") as out,
    ):
        futs = {ex.submit(align_one, book, n, a.model): n for n in todo}
        for i, f in enumerate(as_completed(futs), 1):
            r = f.result()
            results.append(r)
            usd += r["usd"] or 0
            out.write(json.dumps(r, ensure_ascii=False) + "\n")
            out.flush()
            flag = "✓" if r["ok"] and not r["left"] else ("△" if r["ok"] else "✗")
            print(
                f"  {i}/{len(todo)} {flag} {r['name']} 待人工 {r['left']} ${r['usd']} 累计 ${usd:.2f}",
                flush=True,
            )

    # 4. 合并：按 para_map 行号逐个，只合并有 align 的
    all_names = names_of(book)
    merged = 0
    for idx, n in enumerate(all_names, 1):
        if (ROOT / "align" / book / f"{n}.jsonl").exists():
            if a.only and n not in set(a.only.split(",")):
                continue
            rc, _ = dahlia(
                "-m", book, LOG / f"merge_{book}.log", "-s", str(idx), "-e", str(idx)
            )
            merged += rc == 0
    fail = [r["name"] for r in results if not r["ok"]]
    left = [r["name"] for r in results if r["ok"] and r["left"]]
    print(f"[合并] {merged} 个文件")
    print(
        f"[小结] 本次对齐 {len(results)}，失败 {len(fail)} {fail[:20]}，待人工 {len(left)} {left[:20]}，${usd:.2f}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
