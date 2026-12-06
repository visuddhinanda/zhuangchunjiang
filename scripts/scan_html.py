#!/usr/bin/env python3
"""扫描已下载的 html/<书>/*.html，找出会影响提取、映射、对齐的文本缺陷。

用法：
    python3 -B scripts/scan_html.py <书> [<书> ...]   # 书 = html/ 下的目录名
    python3 -B scripts/scan_html.py --all

产出：report/scan/<书>.json（逐页明细）与 report/scan/<书>.md（汇总 + 问题页清单）。
只读 html/ 与 jsonl/glossary.csv，不改任何文件。

逐页检查：
  struct   缺 #center / #east，或其中没有文字
  tags     #center 内 <a> 开闭不平衡、<div> 开闭不平衡、出现意外标签
  leak     #center 文字里出现成行的巴利文（拉丁字母为主）
  note     note(this,N) 的 N 不在术语表；local(this,N) 找不到 <span id="noteN">
  number   汉文与巴利的段号/偈号序列不一致（漏译、多译、编号错）
  punct    汉文行里有半角标点 , ; : ? ! ( )（经文出处方括号内的不算）
  chars    替换字符 U+FFFD、私用区字符、零宽字符、控制字符
  short    汉字少于 30 个（多半是空译页）
  ratio    汉文行数与巴利行数相差悬殊
"""

import csv
import json
import re
import sys
import unicodedata
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "report" / "scan"

VOID = {
    "br",
    "img",
    "hr",
    "meta",
    "input",
    "link",
    "wbr",
    "col",
    "area",
    "base",
    "source",
}
KNOWN_TAGS = {
    "a",
    "br",
    "div",
    "span",
    "b",
    "i",
    "font",
    "p",
    "sup",
    "sub",
    "u",
    "strong",
    "em",
}
NOTE_RE = re.compile(r"note\(this\s*,\s*(\d+)\s*\)")
LOCAL_RE = re.compile(r"local\(this\s*,\s*(\d+)\s*\)")
SPAN_NOTE_RE = re.compile(r'<span\s+id="note(\d+)"', re.I)
HAN = re.compile(r"[㐀-鿿\U00020000-\U0002ffff]")
LATIN = re.compile(r"[A-Za-zāīūṃṁṅñṭḍṇḷĀĪŪṂṄÑṬḌṆḶ]")
NUM_HEAD = re.compile(r"^[\s　「『‘“]*(\d+)\s*(?:\.|$)")
REF_HEAD = re.compile(r"^(?:(?:參考|摘記)[：:]$|附註[：:])")
DATE_LINE = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}(?:\s+\d{1,2}:\d{2})?$")
BARE_NUM = re.compile(r"^[\s　]*\d+[\s　]*$")
HALF_PUNCT = re.compile(r"[,;:?!]")
BRACKET = re.compile(r"\[[^\[\]]*\]")


class Region(HTMLParser):
    """按 id 取出一个 div 的文字，空元素不计深度；顺便统计标签。"""

    def __init__(self, target):
        super().__init__(convert_charrefs=True)
        self.target = target
        self.depth = 0
        self.inside = False
        self.done = False
        self.found = False
        self.parts = []
        self.tags = Counter()
        self.a_open = 0
        self.a_close = 0
        self.mouse = Counter()  # onmouseover 里的函数名

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        d = dict(attrs)
        if not self.inside:
            if tag == "div" and d.get("id") == self.target:
                self.inside = self.found = True
                self.depth = 1
            return
        self.tags[tag] += 1
        if tag == "br":
            self.parts.append("\n")
        if tag == "a":
            self.a_open += 1
            mo = d.get("onmouseover") or ""
            m = re.match(r"\s*(\w+)\(", mo)
            if m:
                self.mouse[m.group(1)] += 1
        if tag == "div":
            self.depth += 1

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if not self.inside or self.done:
            return
        if tag == "a":
            self.a_close += 1
        if tag == "div":
            self.depth -= 1
            if self.depth == 0:
                self.inside = False
                self.done = True

    def handle_data(self, data):
        if self.inside and not self.done:
            self.parts.append(data)

    def text(self):
        return "".join(self.parts)


def lines_of(text):
    out = []
    for ln in text.replace("\r", "").split("\n"):
        s = ln.strip(" \t　")
        if s:
            out.append(s)
    return out


def raw_region(html, target):
    """原样截取 div 的 HTML（只用于数 <a>、<div> 的开闭）。"""
    m = re.search(r'<div\s+id="%s"' % target, html)
    if not m:
        return ""
    i = m.start()
    depth = 0
    for t in re.finditer(r"<(/?)div\b[^>]*>", html[i:], re.I):
        depth += -1 if t.group(1) else 1
        if depth == 0:
            return html[i : i + t.end()]
    return html[i:]


def load_glossary():
    ids = set()
    p = ROOT / "jsonl" / "glossary.csv"
    with p.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                ids.add(int(row["id"]))
            except (KeyError, ValueError):
                pass
    return ids


def odd_chars(text):
    bad = Counter()
    for ch in text:
        cp = ord(ch)
        if ch == "�":
            bad["U+FFFD"] += 1
        elif 0xE000 <= cp <= 0xF8FF:
            bad["私用区 U+%04X" % cp] += 1
        elif ch in "​‌‍⁠﻿":
            bad["零宽 U+%04X" % cp] += 1
        elif unicodedata.category(ch) == "Cc" and ch not in "\n\t\r":
            bad["控制 U+%04X" % cp] += 1
    return dict(bad)


def numbers(lines):
    return [int(m.group(1)) for ln in lines if (m := NUM_HEAD.match(ln))]


def seq_diff(zh, pa):
    """两边编号序列的差异：只在一边出现的编号。"""
    cz, cp = Counter(zh), Counter(pa)
    only_zh = sorted((cz - cp).elements())
    only_pa = sorted((cp - cz).elements())
    return only_zh, only_pa


def scan_page(path, gloss):
    html = path.read_text(encoding="utf-8", errors="replace")
    issues = {}
    info = {}

    c = Region("center")
    c.feed(html)
    e = Region("east")
    e.feed(html)
    zh_text, pa_text = c.text(), e.text()
    zh, pa = lines_of(zh_text), lines_of(pa_text)
    # 译者的研读笔记「參考：」与末尾日期行不是经文，截去后再检查
    tail = []
    for i, ln in enumerate(zh):
        if REF_HEAD.match(ln):
            tail.append(f"參考段 {len(zh) - i} 行")
            zh = zh[:i]
            break
    dates = [ln for ln in zh if DATE_LINE.match(ln)]
    if dates:
        tail.append(f"日期行 {dates[:3]}")
        zh = [ln for ln in zh if not DATE_LINE.match(ln)]
    zh_text = "\n".join(zh)
    han = len(HAN.findall(zh_text))
    info.update(
        han=han,
        zh_lines=len(zh),
        pa_lines=len(pa),
        pa_latin=len(LATIN.findall(pa_text)),
    )
    info["head"] = zh[:4]

    if tail:
        issues["tail"] = tail
    # struct
    s = []
    if not c.found:
        s.append("缺 #center")
    if not e.found:
        s.append("缺 #east")
    if c.found and han == 0:
        s.append("#center 无汉字")
    if e.found and info["pa_latin"] == 0:
        s.append("#east 无巴利文")
    if s:
        issues["struct"] = s

    # tags
    t = []
    raw_c = raw_region(html, "center")
    a_o = len(re.findall(r"<a\b", raw_c, re.I))
    a_c = len(re.findall(r"</a\s*>", raw_c, re.I))
    if a_o != a_c:
        t.append(f"<a> 开 {a_o} 闭 {a_c}")
    raw_e = raw_region(html, "east")
    if raw_c and raw_e and raw_e in raw_c:
        t.append("#east 被包进 #center（div 未闭合）")
    extra = sorted(set(c.tags) - KNOWN_TAGS)
    if extra:
        t.append("意外标签 " + ",".join(extra))
    fn = sorted(set(c.mouse) - {"note", "local"})
    if fn:
        t.append("其他鼠标函数 " + ",".join(fn))
    if t:
        issues["tags"] = t
    info["br"] = c.tags.get("br", 0)

    # leak
    leak = [
        ln
        for ln in zh
        if len(LATIN.findall(BRACKET.sub("", ln))) > 30
        and len(HAN.findall(ln)) < 5
    ]
    if leak:
        issues["leak"] = [f"{len(leak)} 行", leak[0][:80]]

    # note
    n = []
    note_ids = [int(x) for x in NOTE_RE.findall(raw_c)]
    miss = sorted(set(i for i in note_ids if i not in gloss))
    if miss:
        n.append("术语不在表 " + ",".join(map(str, miss)))
    spans = set(int(x) for x in SPAN_NOTE_RE.findall(html))
    local_ids = [int(x) for x in LOCAL_RE.findall(raw_c)]
    lmiss = sorted(set(i for i in local_ids if i not in spans))
    if lmiss:
        n.append("脚注无定义 " + ",".join(map(str, lmiss)))
    unused = sorted(spans - set(local_ids))
    info["unused_defs"] = len(unused)
    if n:
        issues["note"] = n
    info.update(terms=len(note_ids), locals=len(local_ids))

    # number
    zn, pn = numbers(zh), numbers(pa)
    oz, op = seq_diff(zn, pn)
    if len(zn) < max(3, len(pn) / 2):
        op = []  # 汉文正文不带段号（只有品名等带编号），巴利那侧不比
    if zn and (oz or op):
        issues["number"] = [f"只在汉文 {oz[:15]}", f"只在巴利 {op[:15]}"]
    info.update(zh_nums=len(zn), pa_nums=len(pn))
    bare = [ln for ln in zh if BARE_NUM.match(ln)]
    if bare:
        issues.setdefault("number", []).append(f"编号缺点号 {len(bare)} 处：{bare[:10]}")
    info["paren_lines"] = sum(1 for ln in zh if "(" in ln and HAN.search(ln))

    # punct
    p = [ln for ln in zh if HALF_PUNCT.search(BRACKET.sub("", ln)) and HAN.search(ln)]
    if p:
        hits = Counter(ch for ln in p for ch in HALF_PUNCT.findall(BRACKET.sub("", ln)))
        issues["punct"] = [f"{len(p)} 行 {dict(hits)}", p[0][:80]]

    # chars
    oc = odd_chars(zh_text)
    if oc:
        issues["chars"] = [str(oc)]

    # short
    if c.found and 0 < han < 30:
        issues["short"] = [f"汉字 {han}"]

    # ratio 在 scan_book 里按全书中位数判断

    return info, issues


def page_key(p):
    m = re.match(r"(\d+)", p.stem)
    return (int(m.group(1)) if m else 10**9, p.stem)


KINDS = ["tail", "struct", "tags", "leak", "note", "number", "punct", "chars", "short", "ratio"]


def scan_book(book, gloss):
    d = ROOT / "html" / book
    pages = sorted(d.glob("*.html"), key=page_key)
    rows = []
    for p in pages:
        info, issues = scan_page(p, gloss)
        rows.append({"page": p.name, **info, "issues": issues})
    # 汉字数 ÷ 巴利字母数，低于全书中位数一半或高于两倍的页
    rs = sorted(r["han"] / r["pa_latin"] for r in rows if r["han"] >= 30 and r["pa_latin"] >= 100)
    if rs:
        med = rs[len(rs) // 2]
        for r in rows:
            if r["han"] >= 30 and r["pa_latin"] >= 100:
                x = r["han"] / r["pa_latin"]
                if x < med / 2 or x > med * 2:
                    r["issues"]["ratio"] = [f"汉字/巴利字母 {x:.2f}，全书中位数 {med:.2f}"]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{book}.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    cnt = Counter(k for r in rows for k in r["issues"])
    br_pages = sum(1 for r in rows if r["br"])
    md = [
        f"# 缺陷扫描：{book}",
        "",
        f"页数 {len(rows)}；汉字 {sum(r['han'] for r in rows):,}；术语标记 {sum(r['terms'] for r in rows):,}；"
        f"脚注 {sum(r['locals'] for r in rows):,}；含 `<br>` 的页 {br_pages}。",
        "",
        "| 类别 | 问题页数 |",
        "|---|---|",
    ]
    for k in KINDS:
        md.append(f"| {k} | {cnt.get(k, 0)} |")
    md += ["", "## 问题页", ""]
    for r in rows:
        if not r["issues"]:
            continue
        md.append(f"- **{r['page']}**")
        for k in KINDS:
            if k in r["issues"]:
                md.append(f"  - {k}：" + "；".join(r["issues"][k]))
    heads = Counter(r["head"][0] if r["head"] else "" for r in rows)
    md += ["", "## 汉文首行（看页头格式）", ""]
    for h, n in heads.most_common(8):
        md.append(f"- {n} 页：`{h[:60]}`")
    (OUT / f"{book}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return len(rows), cnt


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        sys.exit(1)
    if args == ["--all"]:
        args = sorted(
            p.name
            for p in (ROOT / "html").iterdir()
            if p.is_dir() and any(p.glob("*.html"))
        )
    gloss = load_glossary()
    for b in args:
        n, cnt = scan_book(b, gloss)
        print(
            f"{b:20s} {n:5d} 页  "
            + "  ".join(f"{k}={cnt[k]}" for k in KINDS if cnt.get(k))
        )


if __name__ == "__main__":
    main()
