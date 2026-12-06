"""独立语义检查：让另一个 agent 逐句看巴利与汉文归属是否一致，只报问题句。

用法：python scripts/check_align.py <merged.jsonl 或 名称> ... [--model sonnet] [--out 目录]
输入行须有 id, original, content；align 输出可用 --pali 配对。
"""

import argparse
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROMPT = """你是巴利文—汉文对齐的审核员。下面每行是：序号<Tab>巴利句<Tab>被分配给它的汉文（「∅」表示空）。
汉文是按原文顺序切开的莊春江译本，译文本身不评价，只判断**归属**：这段汉文是不是这一句巴利的译文。
报告以下情况：
- shift：汉文属于邻句，或含有邻句的实质内容（整个分句以上），或本句的实质内容落在邻句
- empty：汉文为空，但邻句汉文里其实含有本句的译文
以下**不报**：译文省略（中略、……）、源译漏译、汉语语序使词序与巴利不同、引导语归前后句的细微差别、句末标点引号、标题编号、异读方括号、巴利残句无译。
按行输出 JSON，每行一个：{"n":序号,"type":"shift|empty","why":"20字内"}。没有问题就输出 {"ok":true}。不要别的文字。

"""


def load(path):
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]


def check(rows, model):
    body = "\n".join(
        f"{i}\t{re.sub(chr(10), ' ', r['original']).strip()}\t"
        + (re.sub(r"\[\[[^\]#]*#(.*?)\]\]", r"\1", re.sub(r"\{\{note\|trigger=(.*?)\|text=.*?\}\}", r"\1", r["content"] or "", flags=re.S)).replace("\n", " ").strip() or "∅")
        for i, r in enumerate(rows, 1)
    )
    p = subprocess.run(
        ["claude", "-p", "--model", model, "--tools", "", "--output-format", "json", "--no-session-persistence"],
        input=PROMPT + body, capture_output=True, text=True, timeout=1500, cwd="/tmp",
    )
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout)[:300])
    d = json.loads(p.stdout)
    found, seen_ok = [], False
    for line in d["result"].splitlines():
        line = line.strip().strip("`")
        if not line.startswith("{"):
            continue
        o = json.loads(line)
        seen_ok |= bool(o.get("ok"))
        if "n" in o:
            r = rows[int(o["n"]) - 1]
            found.append({"id": r["id"], "type": o.get("type"), "why": o.get("why")})
    if not found and not seen_ok:
        raise RuntimeError("没有可解析的结论")
    return found, d.get("total_cost_usd", 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--pali")
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--out", default="upload/check")
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=True)

    def one(f):
        path = f if f.endswith(".jsonl") else f"jsonl/{f}.jsonl"
        rows = load(path)
        if a.pali:
            src = {r["id"]: r["content"] for r in load(a.pali)}
            rows = [{"id": r["id"], "original": src[r["id"]], "content": r["content"]} for r in rows]
        found, usd, errs = [], 0, []
        size = 150
        for s in range(0, len(rows), size):
            part = rows[max(0, s - 2) : s + size + 2]  # 批次边界多看两句
            for attempt in (1, 2):
                try:
                    x, c = check(part, a.model)
                    found += x
                    usd += c
                    break
                except Exception as e:
                    if attempt == 2:
                        errs.append(f"{s}: {e}")
        uniq = {x["id"]: x for x in found}
        res = {"file": f, "n": len(rows), "issues": list(uniq.values()), "errors": errs, "usd": round(usd, 4)}
        name = re.sub(r"[^\w.]+", "_", f.removesuffix(".jsonl"))
        Path(a.out, name + ".json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        return res

    tot = 0
    with ThreadPoolExecutor(a.jobs) as ex:
        for r in ex.map(one, a.files):
            tot += r["usd"]
            print(f"{r['file']}：{r['n']} 句，问题 {len(r['issues'])}，错误 {len(r['errors'])}，${r['usd']}", flush=True)
    print(f"合计 ${tot:.2f}")


if __name__ == "__main__":
    sys.exit(main())
