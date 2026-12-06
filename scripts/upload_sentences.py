"""把 jsonl/<书>/<文件>.jsonl 上传到 WikiPali channel，并逐句读回核对。

默认只列计划（含 channel 已有句子数）；加 --write 才写。空译句写空串，用来清掉旧句。
旧 chunk 的术语词头若已在术语表中改名，上传时换成现词头（本地文件不动）。

署名固定为 MODEL（claude-opus-5-5）：向服务端取该模型的 token，只放内存，
不写共用凭据文件，因此不影响本机别的任务，也不受它们切换模型影响。

用法：python scripts/upload_sentences.py dn2/14_1 [dn2/14_2 ...] [--write]
"""

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT.parent / "wikipali-plugins/plugins/wikipali"
WIKIPALI = PLUGIN / "bin/wikipali"
MODEL = ("claude-opus-5-5", "24f30508-db90-4f86-acb1-701347515393")
BATCH = 50
sys.path.insert(0, str(PLUGIN / "lib"))

from client import WRITE_TIMEOUT, make_client  # noqa: E402
from cmd_write import grant_access_token  # noqa: E402

CHANNEL = "19f53a65-81db-4b7d-8144-ac33f1217d34"
HOLD_BOOKS = {165}  # 用户要求暂不上传
RENAMED = {
    "natthikavādo/natthikavādā": "natthikavādo",
    "pāṇabhūta, pāṇabhūtesu": "pāṇabhūta",
    "seṭṭho sajitā/sañjitā/sajjitā": "seṭṭho sajitā",
    "vipariṇāmadhammaṃ/vipariṇāmadhammatā": "vipariṇāmadhammaṃ",
}


def load(stem):
    out = []
    for line in (ROOT / f"jsonl/{stem}.jsonl").open(encoding="utf-8"):
        if not line.strip():
            continue
        r = json.loads(line)
        if r["content"] is None:
            raise SystemExit(f"{stem} {r['id']} content 为 null，先重跑 merge")
        b, p, s, e = map(int, r["id"].split("-"))
        if b in HOLD_BOOKS:
            raise SystemExit(f"book {b} 暂不上传")
        c = r["content"].strip()
        for old, new in RENAMED.items():
            c = c.replace(f"[[{old}#", f"[[{new}#")
        out.append({"book_id": b, "paragraph": p, "word_start": s, "word_end": e, "content": c})
    return out


def fetch(paras, channel=True):
    """返回 {(book, para, start, end): (content, editor 名)}。"""
    got = {}
    for i in range(0, len(paras), 20):
        cmd = [str(WIKIPALI), "get", *[f"{b}:{p}" for b, p in paras[i : i + 20]], "--json"]
        if channel:
            cmd += ["--channel", CHANNEL]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f"读取失败：{r.stderr[:300]}")
        for x in json.loads(r.stdout or "[]"):
            got[(x["book"], x["paragraph"], x["word_start"], x["word_end"])] = (
                x.get("content") or "",
                (x.get("editor") or {}).get("nickName"),
            )
    return got


def signer():
    """独立身份：凭据只读，改动不落盘。"""
    client = make_client(SimpleNamespace(api=None))
    client.save = lambda: None
    issued = client.call("GET", f"v2/ai-model-token/{MODEL[1]}", token=client.user_token)
    if issued["uid"] != MODEL[1] or issued["name"] != MODEL[0]:
        raise SystemExit(f"取到的模型身份不是 {MODEL[0]}：{issued['name']}，停止")
    client.bucket["model"] = {"uid": issued["uid"], "name": issued["name"], "token": issued["token"]}
    return client, issued["token"]


def write(client, token, sents):
    """写入；返回 (确认条数, 署名不符的键)。"""
    books = {s["book_id"] for s in sents}
    access = grant_access_token(client, CHANNEL, None, books.pop() if len(books) == 1 else 0)["token"]
    done, wrong = 0, []
    for i in range(0, len(sents), BATCH):
        body = [{**s, "channel_uid": CHANNEL, "content_type": "markdown", "access_token": access} for s in sents[i : i + BATCH]]
        rows = (client.call("POST", "v2/sentence", token=token, body={"sentences": body}, timeout=WRITE_TIMEOUT) or {}).get("rows") or []
        done += len(rows)
        wrong += [r.get("paragraph") for r in rows if (r.get("editor") or {}).get("nickName") != MODEL[0]]
        if wrong:
            break
    return done, wrong


key = lambda s: (s["book_id"], s["paragraph"], s["word_start"], s["word_end"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stems", nargs="+")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    bad_total = 0
    client = token = None
    if a.write:
        client, token = signer()
    for stem in a.stems:
        sents = load(stem)
        paras = sorted({(s["book_id"], s["paragraph"]) for s in sents})
        keys = {key(s) for s in sents}
        online = set(fetch(paras, channel=False))
        if online != keys:
            print(f"{stem}：坐标与线上不符（本地多 {len(keys - online)}，线上多 {len(online - keys)}），不上传")
            bad_total += 1
            continue
        old = fetch(paras)
        extra = [k for k in old if k not in keys]
        clears = sum(1 for s in sents if not s["content"] and old.get(key(s), ("",))[0])
        print(f"{stem}：{len(sents)} 句，空 {sum(not s['content'] for s in sents)}（清空旧句 {clears}），channel 已有 {len(old)}，坐标外旧句 {len(extra)}", flush=True)
        if not a.write:
            continue
        up = ROOT / "upload/sentences"
        up.mkdir(parents=True, exist_ok=True)
        name = stem.replace("/", "_")
        # 留存被覆盖的旧句，便于恢复
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        (up / f"{name}.{stamp}.before.json").write_text(json.dumps([[*k, *v] for k, v in sorted(old.items())], ensure_ascii=False, indent=0), encoding="utf-8")
        (up / f"{name}.json").write_text(json.dumps({"channel_uid": CHANNEL, "sentences": sents}, ensure_ascii=False), encoding="utf-8")
        done, wrong = write(client, token, sents)
        now = fetch(paras)
        diff = [key(s) for s in sents if now.get(key(s), ("",))[0].strip() != s["content"]]
        unsigned = [key(s) for s in sents if now.get(key(s), ("", None))[1] != MODEL[0]]
        print(f"  写入确认 {done}/{len(sents)}，读回不符 {len(diff)} {diff[:5]}，署名非 {MODEL[0]} {len(unsigned)}", flush=True)
        if wrong or diff or unsigned or done != len(sents):
            print("停止")
            return 1
    return 1 if bad_total else 0


if __name__ == "__main__":
    sys.exit(main())
