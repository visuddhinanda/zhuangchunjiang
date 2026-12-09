"""
scan_paragraphs.py
==================
扫描 html/{corpus}/ 下的 HTML 文件，逐一与 WikiPali pali_texts 表做单步逼近匹配，
生成每个 HTML 文件对应的巴利文段落范围，保存至 html/{corpus}/para_map.jsonl。

para_map.jsonl 每行格式：
    {
        "html": "001.html",
        "para_start": 1,
        "para_end": 17
    }
"""

import json
import logging
import re
import sys
from pathlib import Path

from sqlalchemy import text

from ..htmltext import region_text

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent.parent.parent


# ═════════════════════════════════════════════════════════════════════════════
# HTML 解析
# ═════════════════════════════════════════════════════════════════════════════

# 网站给经题加的前缀：DN.2/(2)、SN.1.40/(10).、AN.4.277-303/、Ud.1/1.、It.1/1.
# 也有 "AN.1.2" 单独成行、"SN.5.2. Somāsuttaṃ" 无斜杠的写法
SITE_PREFIX_RE = re.compile(r"^([\s　]*)(?:AN|SN|MN|DN|Ud|It)\.\d[\d.\-]*(?:/|(?=[\s　]|$))[\s　]*", re.M)


def extract_pali(html: str) -> str:
    """取 #east 文字，去掉网站加的经题前缀。"""
    return SITE_PREFIX_RE.sub(r"\1", region_text(html, "east").text)


# ═════════════════════════════════════════════════════════════════════════════
# 文本工具
# ═════════════════════════════════════════════════════════════════════════════

def strip_whitespace(text: str) -> str:
    return re.sub(r"[\s\u3000]+", "", text)


def normalize_for_head(text: str) -> str:
    text = re.sub(r"\[[^\[\]]*\]", "", text)  # 异读注 [idāhaṃ (sī.)]、出处 [dī. ni. 2.173]
    text = strip_whitespace(text)
    text = re.sub(r"[^\w]|\d", "", text, flags=re.UNICODE)  # 编号写法两边常不同，不比数字
    return text.lower()


# ═════════════════════════════════════════════════════════════════════════════
# 数据库
# ═════════════════════════════════════════════════════════════════════════════

def load_one_row(conn, book_id: int, paragraph: int) -> dict | None:
    result = conn.execute(
        text("SELECT paragraph, text FROM pali_texts WHERE book = :book AND paragraph = :para"),
        {"book": book_id, "para": paragraph},
    )
    row = result.mappings().fetchone()
    return dict(row) if row else None


# ═════════════════════════════════════════════════════════════════════════════
# 核心：以页开头定位，长度只作参考
# ═════════════════════════════════════════════════════════════════════════════

HEAD_LINES = 3      # 用页面前几行作开头候选（网站可能多出品名等行）
HEAD_LEN = 60       # 开头比对最多几个字母
MIN_HEAD = 8        # 开头比对至少几个字母
START_SEARCH = 400  # 本页开头从游标往后最多找几段
END_WINDOW = 60     # 下一页开头在长度估计附近 ± 的最少段数


class Volume:
    """一卷的全部段落，载入内存。"""

    def __init__(self, conn, book):
        rows = conn.execute(
            text("SELECT paragraph, text FROM pali_texts WHERE book = :b ORDER BY paragraph"), {"b": book}
        ).fetchall()
        self.book = book
        self.paras = [r[0] for r in rows]
        self.norm = [normalize_for_head(r[1]) for r in rows]
        self.length = [len(strip_whitespace(r[1])) for r in rows]
        self.index = {p: i for i, p in enumerate(self.paras)}

    def __len__(self):
        return len(self.paras)


def page_heads(pali_text: str) -> list[str]:
    heads = []
    for ln in pali_text.split("\n"):
        n = normalize_for_head(ln)
        if len(n) >= MIN_HEAD:
            heads.append(n[:HEAD_LEN])
        if len(heads) >= HEAD_LINES:
            break
    return heads


def head_hit(vol: Volume, i: int, heads: list[str]) -> bool:
    n = vol.norm[i]
    for h in heads:
        k = min(len(h), len(n))
        if k >= MIN_HEAD and h[:k] == n[:k]:
            return True
    return False


def find_start(vol: Volume, cur: int, heads: list[str], limit: int) -> int | None:
    """从下标 cur 往后找对上开头的段；先只用第一行，找不到再依次用后面几行。"""
    for h in heads:
        for i in range(cur, min(len(vol), cur + limit)):
            if head_hit(vol, i, [h]):
                return i
    return None


def find_next_start(vol: Volume, start: int, est: int, heads: list[str], span: int) -> int | None:
    """在长度估计 est 附近找下一页开头，取离 est 最近的；先只用第一行。"""
    w = max(END_WINDOW, span // 2)
    for h in heads:
        hits = [i for i in range(max(start + 1, est - w), min(len(vol), est + w + 1)) if head_hit(vol, i, [h])]
        if hits:
            return min(hits, key=lambda i: abs(i - est))
    return None


def estimate_end(vol: Volume, start: int, page_len: int) -> int:
    """累加段长，最接近网页长度处的下标（含）。"""
    acc, best, best_d = 0, start, None
    for i in range(start, len(vol)):
        acc += vol.length[i]
        d = abs(acc - page_len)
        if best_d is None or d <= best_d:
            best, best_d = i, d
        if acc > page_len * 1.5 + 200:
            break
    return best


# ═════════════════════════════════════════════════════════════════════════════
# 入口
# ═════════════════════════════════════════════════════════════════════════════

def launch(db, corpus: str, start: int | None, end: int | None) -> None:
    """逐页映射巴利段落，写 html/<书>/para_map.jsonl（重写整份）。

    每页：在游标后找本页开头（前 3 行任一行），找不到则看下一卷开头；
    终点 = 下一页开头的前一段（在长度估计附近找），找不到下一页开头才用长度估计。
    仍找不到开头的页跳过，记入 html/<书>/para_map_skipped.jsonl。
    """
    from ..download import CORPUS_CONFIG

    logger.info("scan_paragraphs: corpus=%s", corpus)
    html_dir = ROOT / "html" / corpus
    meta_path = html_dir / "meta.json"
    map_path = html_dir / "para_map.jsonl"
    skip_path = html_dir / "para_map_skipped.jsonl"
    if not meta_path.exists():
        logger.error("找不到 %s，请先运行 download", meta_path)
        sys.exit(1)
    with meta_path.open(encoding="utf-8") as f:
        meta = json.load(f)
    books = CORPUS_CONFIG.get(corpus, {}).get("book_ids") or [meta["book_id"]]

    html_files = sorted(html_dir.glob("*.html"), key=lambda p: (len(p.stem), p.stem))
    pages = []
    for p in html_files:
        t = extract_pali(p.read_text(encoding="utf-8"))
        if t.strip():
            pages.append((p.name, t, page_heads(t), len(strip_whitespace(t))))
        else:
            logger.warning("%s: #east 为空，跳过", p.name)
    logger.info("共 %d 页，卷 %s", len(pages), books)

    records, skipped = [], []
    with db.connect() as conn:
        vols = {}

        def vol(b):
            if b not in vols:
                vols[b] = Volume(conn, b)
            return vols[b]

        bi, cur = 0, 0
        starts = {}  # 页序 → (卷序, 起点下标)，下一页开头已在上一页找到时直接用
        for k, (name, ptext, heads, plen) in enumerate(pages):
            if k in starts:
                bi, s = starts.pop(k)
            else:
                v = vol(books[bi])
                s = find_start(v, cur, heads, START_SEARCH) if cur < len(v) else None
                if s is None and bi + 1 < len(books):
                    nv = vol(books[bi + 1])
                    s2 = find_start(nv, 0, heads, 40)
                    if s2 is not None:
                        if cur < len(v):
                            logger.warning("  %s：卷 %d 剩 p%d..p%d 未映射，转到卷 %d", name, v.book,
                                           v.paras[cur], v.paras[-1], nv.book)
                        bi, s, cur = bi + 1, s2, 0
                if s is None:
                    logger.error("  %s：开头找不到，跳过（游标 卷 %d 下标 %d，开头 %s）", name, books[bi], cur, heads[:1])
                    skipped.append({"html": name, "book": books[bi], "cursor_index": cur, "heads": heads})
                    continue
                if s != cur:
                    v = vol(books[bi])
                    if cur < len(v):
                        logger.warning("  %s：开头在 p%d，跳过 p%d..p%d", name, v.paras[s], v.paras[cur], v.paras[s - 1])
            v = vol(books[bi])
            est = estimate_end(v, s, plen)
            e = est
            if k + 1 < len(pages):
                nh = pages[k + 1][2]
                nxt = find_next_start(v, s, est + 1, nh, est - s)
                if nxt is not None:
                    e = nxt - 1
                    starts[k + 1] = (bi, nxt)
                    if nxt != est + 1:
                        logger.info("  按下一页开头校正终点 p%d → p%d", v.paras[est], v.paras[e])
                else:
                    logger.warning("  %s：下一页开头在 p%d 附近未找到，用长度估计", name, v.paras[est])
            rec = {"html": name, "book": v.book, "para_start": v.paras[s], "para_end": v.paras[e]}
            records.append(rec)
            cur = e + 1
            logger.info("  %s → 卷 %d p%d..p%d", name, v.book, rec["para_start"], rec["para_end"])
        # 末卷剩余
        v = vol(books[bi])
        if cur < len(v):
            logger.warning("末尾：卷 %d 剩 p%d..p%d 未映射", v.book, v.paras[cur], v.paras[-1])

    with map_path.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with skip_path.open("w", encoding="utf-8") as f:
        for r in skipped:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    logger.info("扫描完成 → %s（%d 页，跳过 %d）", map_path, len(records), len(skipped))
