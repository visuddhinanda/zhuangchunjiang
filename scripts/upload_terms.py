"""把 jsonl/glossary.csv 上传到 WikiPali channel 的术语表。

默认只列计划；加 --write 才写。已存在的 word 跳过，不改。
同 word 多行合并成一条（note 以空行连接）；词头含 [ ] 的不传。
结果逐条追加到 upload/terms.jsonl（可续跑：以服务端现有术语为准）。

用法：python scripts/upload_terms.py [--write] [--limit N]
"""

import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = Path(
    os.environ.get("WIKIPALI_PLUGIN", ROOT.parent / "wikipali-plugins/plugins/wikipali")
)
CHANNEL = "19f53a65-81db-4b7d-8144-ac33f1217d34"
sys.path.insert(0, str(PLUGIN / "lib"))

from client import make_client  # noqa: E402
from cmd_terms import write_as_agent  # noqa: E402
from errors import WpError  # noqa: E402


def load_terms():
    terms, held = {}, []
    with (ROOT / "jsonl/glossary.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            word = r["pali_word"].strip()
            if "[" in word or "]" in word:
                held.append(word)
                continue
            body = {"word": word, "meaning": r["meaning"].strip(), "note": r["note"].strip()}
            if r["meaning2"].strip():
                body["other_meaning"] = r["meaning2"].strip()
            if word in terms:
                terms[word]["note"] += "\n\n" + body["note"]
            else:
                terms[word] = body
    return terms, held


def existing(client):
    out, page = {}, 1
    while True:
        res = client.call("GET", f"v3/channels/{CHANNEL}/terms", token=client.user_token,
                          query={"per_page": 200, "page": page}, v3=True, envelope=True, timeout=60)
        rows = res.get("data") or []
        out.update({r["word"]: r for r in rows})
        if len(rows) < 200:
            return out
        page += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--only", help="只传这些词，用 | 分隔")
    args = ap.parse_args()
    client = make_client(SimpleNamespace(api=None))
    terms, held = load_terms()
    have = existing(client)
    todo = [t for w, t in terms.items() if w not in have]
    if args.only:
        todo = [t for t in todo if t["word"] in args.only.split("|")]
    if args.limit:
        todo = todo[: args.limit]
    print(f"术语 {len(terms)}，channel 已有 {len(have)}，待传 {len(todo)}，不传（含方括号）{held}")
    if not args.write:
        return 0
    log = ROOT / "upload/terms.jsonl"
    log.parent.mkdir(exist_ok=True)
    ok = fail = 0
    with log.open("a", encoding="utf-8") as f:
        for i, body in enumerate(todo, 1):
            try:
                s = write_as_agent(client, "POST", f"v3/channels/{CHANNEL}/terms", "新建术语", CHANNEL, body)
                rec = {"word": body["word"], "id": s.get("id"), "ok": True}
                ok += 1
            except WpError as e:
                rec = {"word": body["word"], "ok": False, "error": str(e)[:300]}
                fail += 1
                print("失败", body["word"], str(e)[:200], flush=True)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            if fail >= 5 and fail > ok:
                print("失败过多，停止")
                return 1
            if i % 100 == 0:
                print(i, flush=True)
            time.sleep(0.2)
    print(f"新建 {ok}，失败 {fail}")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
