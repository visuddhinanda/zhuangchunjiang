"""
htmltext.py
===========
从 agama.buddhason.org 页面取 #center（汉文）与 #east（巴利）文字。
extract 与 scan_paragraphs 共用。

与旧解析器的区别：
- 只按 <div> 计深度。<br> 等空元素、开闭不配对的 <a> 都不影响深度，
  所以不会读过 #center 而混入 #east 的巴利文。
- 修正源页面粘连的 `<aonmouseover=` 为 `<a onmouseover=`。
- <a> 未闭合就遇到下一个 <a>、或多出的 </a>，都不会打乱术语与脚注。
- 汉文末尾的译者尾段（參考：/摘記：/附註：）与日期行可删去，见 strip_tail()。
"""

import logging
import re
from html.parser import HTMLParser

logger = logging.getLogger(__name__)

SKIP_IDS = {"east", "center"}
NOTE_RE = re.compile(r"note\(this\s*,\s*(\d+)\s*\)")
LOCAL_RE = re.compile(r"local\(this\s*,\s*(\d+)\s*\)")
LOCAL_SPAN_RE = re.compile(r'<span\s+id="note(\d+)">(.*?)</span>', re.I | re.S)

# 尾段：从标题行起到 #center 结束全部删去（用户 2026-12-03 决定）
# 「漢巴經文比對」平时在 #center 外，只有 div 未闭合的页（SN 0605）会被读进来
TAIL_HEAD_RE = re.compile(r"^[\s　]*(?:(?:參考|摘記)[：:][\s　]*$|附註[：:]|漢巴經文比對)")
DATE_LINE_RE = re.compile(r"^[\s　]*\d{1,2}/\d{1,2}/\d{4}(?:\s+\d{1,2}:\d{2})?[\s　]*$")


def fix_html(html: str) -> str:
    """修正已知的源页面标签错误（不改文字）。"""
    return re.sub(r"<a(on[a-z]+=)", r"<a \1", html, flags=re.I)


def extract_local_notes(html: str) -> dict[int, str]:
    return {int(m.group(1)): m.group(2).strip() for m in LOCAL_SPAN_RE.finditer(html)}


class Region(HTMLParser):
    """取出 id=target 的 div 的文字。

    glossary 给出时，note(this,N) 换成 [[巴利词#文字]]（查不到则保留文字）；
    local_notes 给出时，local(this,N) 换成 {{note|trigger=..|text=..}}。
    """

    def __init__(self, target, glossary=None, local_notes=None):
        super().__init__(convert_charrefs=True)
        self.target = target
        self.glossary = glossary
        self.local_notes = local_notes
        self.depth = 0
        self.inside = False
        self.done = False
        self.parts: list[str] = []
        self._kind = None  # "note" / "local" / None
        self._id = None
        self._buf: list[str] = []
        self.note_count = 0
        self.local_count = 0
        self.missing: list[str] = []
        self.skip_depth = None

    # ── 术语与脚注 ────────────────────────────────────────────────────────
    def _close_anchor(self):
        if self._kind is None:
            return
        inner = "".join(self._buf)
        if self._kind == "note":
            pali = self.glossary.get(self._id) if self.glossary is not None else None
            if pali:
                self.parts.append(f"[[{pali}#{inner}]]")
                self.note_count += 1
            else:
                self.parts.append(inner)
                if self.glossary is not None:
                    self.missing.append(f"术语 {self._id}：{inner}")
        else:
            text = (
                self.local_notes.get(self._id) if self.local_notes is not None else None
            )
            if text is not None:
                self.parts.append(f"{{{{note|trigger={inner}|text={text}}}}}")
                self.local_count += 1
            else:
                self.parts.append(inner)
                if self.local_notes is not None:
                    self.missing.append(f"脚注 {self._id}：{inner}")
        self._kind, self._id, self._buf = None, None, []

    # ── HTMLParser ───────────────────────────────────────────────────────
    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        d = {k.lower(): (v or "") for k, v in attrs}
        if not self.inside:
            if tag == "div" and d.get("id") == self.target:
                self.inside = True
                self.depth = 1
            return
        if tag == "div":
            self.depth += 1
            # 源页面 div 未闭合时 #east 会被包进 #center（如 SN 0605）：跳过它
            if self.skip_depth is None and d.get("id") in SKIP_IDS and d.get("id") != self.target:
                self.skip_depth = self.depth
        elif self.skip_depth is not None:
            return
        elif tag == "br":
            self._close_anchor()  # <a> 不会跨行；未闭合的在行尾收口
            self.parts.append("\n")
        elif tag == "a":
            self._close_anchor()
            mo = d.get("onmouseover", "")
            if self.glossary is not None and (m := NOTE_RE.search(mo)):
                self._kind, self._id = "note", int(m.group(1))
            elif self.local_notes is not None and (m := LOCAL_RE.search(mo)):
                self._kind, self._id = "local", int(m.group(1))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if not self.inside or self.done:
            return
        if tag == "div" and self.skip_depth is not None and self.depth == self.skip_depth:
            self.skip_depth = None
            self.depth -= 1
            return
        if self.skip_depth is not None:
            if tag == "div":
                self.depth -= 1
            return
        if tag == "a":
            self._close_anchor()
        elif tag == "div":
            self.depth -= 1
            if self.depth == 0:
                self._close_anchor()
                self.inside = False
                self.done = True

    def handle_data(self, data):
        if not self.inside or self.done or self.skip_depth is not None:
            return
        (self._buf if self._kind else self.parts).append(data)

    @property
    def text(self) -> str:
        return "".join(self.parts)


def region_text(html, target, glossary=None, local_notes=None) -> Region:
    r = Region(target, glossary, local_notes)
    r.feed(fix_html(html))
    r.close()
    return r


def strip_tail(text: str) -> tuple[str, list[str]]:
    """删去尾段（參考/摘記/附註 起到结尾）与日期行，返回 (新文字, 删去说明)。"""
    lines = text.split("\n")
    removed = []
    for i, ln in enumerate(lines):
        if TAIL_HEAD_RE.match(ln):
            kept = [x for x in lines[i:] if x.strip(" \t　")]
            removed.append(f"尾段「{ln.strip(' 　')[:4]}」{len(kept)} 行")
            lines = lines[:i]
            break
    dates = [ln.strip() for ln in lines if DATE_LINE_RE.match(ln)]
    if dates:
        removed.append(f"日期行 {dates}")
        lines = [ln for ln in lines if not DATE_LINE_RE.match(ln)]
    return "\n".join(lines), removed
