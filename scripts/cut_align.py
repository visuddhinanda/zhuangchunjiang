"""切点对齐原型：agent 只给每个巴利句的"结束切点"，Python 从原文截取汉文。

用法：python scripts/cut_align.py <巴利.jsonl> <汉文.txt> <输出align.jsonl> [--model opus]

切点写法：k = 到第 k 片末尾；k@文字 = 到第 k 片内"文字"末尾（片内再切）；- = 源文省略。
起点就是上一句的终点，所以天然不重、不漏、不倒序；另要求回报所取文字的末 3 字作校验。
"""

import argparse
import json
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

ATOM = re.compile(r"\[\[.*?\]\]|\{\{note\|.*?\}\}(?!\})", re.S)
END = set("。！？；：，、!?;:,\n")
CLOSE = set("」』）)]〕》〉”’…")


def fragments(text):
    """切成片段；拼起来等于原文。锚点与注释不切断。"""
    out, buf, i = [], "", 0
    while i < len(text):
        m = ATOM.match(text, i)
        if m:
            buf += m.group()
            i = m.end()
            continue
        ch = text[i]
        buf += ch
        i += 1
        if ch in END:
            while i < len(text) and (text[i] in CLOSE or text[i] in END or text[i] == " "):
                if text[i] in END and text[i] == "\n" and not buf.strip():
                    pass
                buf += text[i]
                i += 1
            # 段落编号 (123) 归前片
            m = re.match(r"\s*(?:\[[^\[\]\n]{1,80}\]\s*)?\(\d+\)", text[i:])
            if m:
                buf += m.group()
                i += m.end()
            if buf.strip():
                out.append(buf)
                buf = ""
    if buf:
        if buf.strip() or not out:
            out.append(buf)
        else:
            out[-1] += buf
    return out


def prompt(pali, frags, errors=None, prev=None, last=True, after=(), note=""):
    p = "\n".join(f"{i}\t{r['content'].strip()}" for i, r in enumerate(pali, 1))
    z = "\n".join(f"{i}\t{re.sub(chr(10), '', f).strip()}" for i, f in enumerate(frags, 1))
    s = f"""你是巴利文—汉文句级对齐专家。下面是巴利句（带序号，共 {len(pali)} 句）和按原文顺序编号的汉文片段（共 {len(frags)} 片）。
请判断每个巴利句的译文在汉文中到哪里结束。不要抄写汉文。

每句输出一行，用 Tab 分隔三列：序号<Tab>切点<Tab>末3字
- 切点为 k：译文到第 k 片结尾。k@文字：译文在第 k 片中间结束，"文字"是该片里结束处之前的一小段（片内唯一，逐字照抄，不含术语标记与注释的一部分）。
- 起点自动等于上一句的终点，所以切点必须不减；{f"最后一句的切点必须是最后一片（{len(frags)}）。" if last else "片段后面还有多余的，属于后续句，最后一句切到它译文结束处即可，不要取到后续句。"}
- 该巴利句在汉文里确实没有译文：切点写 -，第三列写理由（10 字内）。不要轻易用。
- 末3字：切点处汉文的最后 3 个可见字符（含标点，不含 [[ ]] {{ }} 标记），用来校验编号没有看错。
- 汉文语序与巴利相反时按汉文位置切，不改顺序。标题、段落编号 (123) 归它所属的句子。
- 引号 」』 归它前面的文字；「『 归它后面的文字。
- 宁可多用 k@文字 在片内切开，也不要把属于邻句的分句带进来。引导语、引文按巴利句界归属。
只输出这 {len(pali)} 行，必须齐全，不要别的文字。{note}

【巴利句】
{p}

{("【后续巴利句（仅供判断边界，不要输出）】" + chr(10) + chr(10).join(after) + chr(10)) if after else ""}
【汉文片段】
{z}
"""
    if errors:
        s += "\n【上次输出】\n" + prev + "\n\n【上次的错误，请改正后重新输出全部行】\n" + "\n".join(errors[:30]) + "\n"
    return s


def call(text, model, tries=4):
    """调模型；拒答（refusal）或出错时重试，拒答多为随机误判。"""
    for k in range(tries):
        r = subprocess.run(
            ["claude", "-p", "--model", model, "--tools", "", "--output-format", "json", "--no-session-persistence"],
            input=text, capture_output=True, text=True, timeout=1500, cwd="/tmp",
        )
        if not r.returncode:
            d = json.loads(r.stdout)
            return d["result"], d
        why = (r.stderr or r.stdout)[:400]
        print(f"  模型调用失败（第 {k + 1} 次）：{'拒答' if 'refusal' in why else why[:120]}", flush=True)
        try:
            USAGE["usd"] += json.loads(r.stdout).get("total_cost_usd", 0)
        except Exception:
            pass
        time.sleep(5)
    raise RuntimeError(why)


vis = lambda s: re.sub(r"\s+", "", s)


def plain(s):
    """去掉术语标记与注释外壳，只留读者看到的字。"""
    s = re.sub(r"\{\{note\|trigger=(.*?)\|text=.*?\}\}", r"\1", s, flags=re.S)
    return vis(re.sub(r"\[\[[^\]#]*#(.*?)\]\]", r"\1", s)).replace("[[", "").replace("]]", "")


def hans(s):
    """只留汉字，末字校验不受标点影响。"""
    return "".join(re.findall(r"[\u3400-\u9fff]", unicodedata.normalize("NFKC", plain(s))))


def apply(pali, frags, reply, last=True):
    """返回 (contents, omitted, errors)。"""
    starts, pos = [], 0
    for f in frags:
        starts.append(pos)
        pos += len(f)
    full = "".join(frags)
    rows = {}
    for line in reply.splitlines():
        c = line.strip().strip("`").split("\t")
        if len(c) >= 2 and c[0].strip().isdigit():
            rows[int(c[0])] = (c[1].strip(), c[2].strip() if len(c) > 2 else "")
    errs, contents, omitted, cur = [], [], [], 0
    for i in range(1, len(pali) + 1):
        if i not in rows:
            errs.append(f"第 {i} 句没有输出")
            contents.append("")
            continue
        cut, tail = rows[i]
        if cut == "-":
            omitted.append((pali[i - 1]["id"], tail))
            contents.append("")
            continue
        m = re.match(r"^(\d+)(?:@(.+))?$", cut)
        if not m or not 1 <= int(m[1]) <= len(frags):
            errs.append(f"第 {i} 句切点无效：{cut}")
            contents.append("")
            continue
        k, sub = int(m[1]), m[2]
        if sub:
            n = frags[k - 1].count(sub)
            if n != 1:
                errs.append(f"第 {i} 句：片 {k} 中“{sub}”出现 {n} 次，须为 1 次")
                contents.append("")
                continue
            at = starts[k - 1] + frags[k - 1].index(sub) + len(sub)
            rel = frags[k - 1].index(sub) + len(sub)
            if any(a.start() < rel < a.end() for a in ATOM.finditer(frags[k - 1])):
                errs.append(f"第 {i} 句：切点落在术语标记或注释内部")
                contents.append("")
                continue
        else:
            at = starts[k - 1] + len(frags[k - 1])
        if at < cur:
            errs.append(f"第 {i} 句切点 {cut} 早于上一句")
            contents.append("")
            continue
        piece = full[cur:at]
        if not vis(piece):
            errs.append(f"第 {i} 句切点 {cut} 与上一句相同，译文为空；若源文省略请写 -")
        elif hans(tail) and not hans(piece).endswith(hans(tail)[-2:]):
            errs.append(f"第 {i} 句末字不符：切点处是“{plain(piece)[-3:]}”，你写“{tail}”")
        contents.append(piece)
        cur = at
    if last and vis(full[cur:]):
        errs.append(f"末尾还有汉文未分配：“{vis(full[cur:])[:20]}…”")
    return contents, omitted, errs, cur


USAGE = {"in": 0, "out": 0, "usd": 0.0}
UNREVIEWED = []  # 复查失败、未复查的句段


def solve(pali, text, model, retries, last=True, after=(), note=""):
    """在 text 上切 pali；返回 (contents, omitted, errs, 用掉的字符数)。"""
    frags = fragments(text)
    errs = prev = None
    for _ in range(retries + 1):
        reply, d = call(prompt(pali, frags, errs, prev, last, after, note), model)
        u = d.get("usage", {})
        USAGE["in"] += sum(u.get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        USAGE["out"] += u.get("output_tokens", 0)
        USAGE["usd"] += d.get("total_cost_usd", 0)
        contents, omitted, errs, cur = apply(pali, frags, reply, last)
        if not errs:
            break
        prev = reply
    return contents, omitted, errs, cur


def window(text, chars):
    """从 text 开头取约 chars 字的片段（按片取整）。"""
    out, n = [], 0
    for f in fragments(text):
        out.append(f)
        n += len(f)
        if n >= chars:
            break
    return "".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pali")
    ap.add_argument("txt")
    ap.add_argument("out")
    ap.add_argument("--model", default="opus")
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--batch", type=int, default=100)
    ap.add_argument("--no-review", action="store_true")
    a = ap.parse_args()
    pali = [json.loads(l) for l in open(a.pali, encoding="utf-8") if l.strip()]
    text = open(a.txt, encoding="utf-8-sig").read()
    t0, n = time.time(), len(pali)
    contents, omitted, errs, cur = [], [], [], 0
    for s in range(0, n, a.batch):
        e = n if n - s <= a.batch * 1.3 else s + a.batch
        part, last = pali[s:e], e == n
        rest = text[cur:]
        if not last:
            share = sum(len(r["content"]) for r in part) / sum(len(r["content"]) for r in pali[s:])
            rest = window(rest, len(rest) * share * 1.5 + 1500)
        c, o, er, used = solve(part, rest, a.model, a.retries, last, [r["content"].strip() for r in pali[e : e + 4]])
        print(f"句 {s + 1}-{e}：错误 {len(er)} {er[:3]}", flush=True)
        contents += c
        omitted += o
        errs += er
        cur += used
        if er:
            break
        if last:
            break
    ok = not errs and vis("".join(contents)) == vis(text)
    left = []
    if ok and not a.no_review:
        import check_align

        def review():
            rows = [{"id": r["id"], "original": r["content"], "content": c} for r, c in zip(pali, contents)]
            found = {}
            for s in range(0, n, 150):
                for k in range(3):
                    try:
                        x, usd = check_align.check(rows[max(0, s - 2) : s + 152], a.model)
                        break
                    except Exception as e:  # 复查输出无法解析或拒答：重试，仍失败则这段不复查
                        print(f"  复查失败（第 {k + 1} 次）：{str(e)[:80]}", flush=True)
                else:
                    UNREVIEWED.append(f"{s + 1}-{min(n, s + 150)}")
                    continue
                USAGE["usd"] += usd
                found.update({i["id"]: i for i in x})
            return found

        pos = {r["id"]: i for i, r in enumerate(pali)}
        for rnd in range(2):
            found = review()
            print(f"检查第 {rnd + 1} 轮：{len(found)} 处", flush=True)
            if not found:
                break
            wins = []
            for i in sorted(pos[k] for k in found):
                lo, hi = max(0, i - 3), min(n, i + 4)
                if wins and lo <= wins[-1][1]:
                    wins[-1][1] = max(hi, wins[-1][1])
                else:
                    wins.append([lo, hi])
            for lo, hi in wins:
                said = [f"第 {pos[k] - lo + 1} 句：{v['why']}" for k, v in found.items() if lo <= pos[k] < hi]
                note = "\n审核员指出上次切得不对，请重新判断：" + "；".join(said)
                c, o, er, _ = solve(pali[lo:hi], "".join(contents[lo:hi]), a.model, 1, True, (), note)
                if not er and vis("".join(c)) == vis("".join(contents[lo:hi])):
                    contents[lo:hi] = c
            left = found
        else:
            left = review()
            print(f"复查：仍有 {len(left)} 处 {[(k, v['why']) for k, v in left.items()]}", flush=True)
        if not found:
            left = {}
    ok = not errs and vis("".join(contents)) == vis(text)
    if ok:
        with open(a.out, "w", encoding="utf-8") as f:
            for r, c in zip(pali, contents):
                f.write(json.dumps({"id": r["id"], "content": c.strip()}, ensure_ascii=False) + "\n")
        rep = Path(__file__).resolve().parent.parent / "upload/report"
        rep.mkdir(parents=True, exist_ok=True)
        name = "_".join(Path(a.out).with_suffix("").parts[-2:])
        with open(rep / f"{name}.json", "w", encoding="utf-8") as f:
            json.dump({"omitted": omitted, "left": list(left.values()) if left else [], "unreviewed": UNREVIEWED}, f, ensure_ascii=False)
    print(f"句 {n} 省略 {omitted} 字符一致 {ok} 待人工 {len(left)} 未复查 {UNREVIEWED} 用时 {time.time() - t0:.0f}s {USAGE}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
