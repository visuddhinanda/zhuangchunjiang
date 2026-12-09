"""
extract.py
==========
第一步：从 html/{corpus}/*.html 提取中文译文，
写入 chunk/{corpus}/*.txt，并将 para_map.jsonl 复制到同一目录。
同时为每个 txt 文件输出对应的巴利文句子 chunk/{corpus}/*.jsonl。

运行后，可手工切分 chunk/{corpus}/*.txt，
再由 align.py 第二步读取并对齐。
"""

import csv
import json
import logging
import sys
from pathlib import Path

# ── 新增 ──────────────────────────────────────────────────────────────────
from sqlalchemy import text
# ─────────────────────────────────────────────────────────────────────────

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent.parent.parent


# ═════════════════════════════════════════════════════════════════════════════
# 载入术语表
# ═════════════════════════════════════════════════════════════════════════════

def load_glossary(root: Path) -> dict[int, str]:
    path = root / "jsonl" / "glossary.csv"
    glossary: dict[int, str] = {}
    if not path.exists():
        logger.warning("glossary.csv 不存在：%s", path)
        return glossary
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                gid = int(row["id"])
            except (KeyError, ValueError):
                continue
            pali = (row.get("pali_word") or "").strip()
            if pali:
                glossary[gid] = pali
    logger.info("glossary 已加载，共 %d 条", len(glossary))
    return glossary


from ..htmltext import extract_local_notes, region_text, strip_tail  # noqa: E402


def extract_text(html, div_id, glossary=None, local_notes=None):
    """取 div 文字（术语、脚注已替换）。返回 (文字, Region)。"""
    r = region_text(html, div_id, glossary=glossary, local_notes=local_notes)
    logger.info("  注释替换：note %d 处，local %d 处", r.note_count, r.local_count)
    for m in r.missing:
        logger.warning("  %s 无定义，保留文字", m)
    return r.text, r


# ═════════════════════════════════════════════════════════════════════════════
# ── 新增：从 DB 读取巴利文句子（与 align.py 逻辑相同，独立内联，不跨模块 import）
# ═════════════════════════════════════════════════════════════════════════════

def load_para_map(map_path: Path) -> dict[str, list[int]]:
    """读取 chunk/{corpus}/para_map.jsonl，返回 {txt_name: [para_id, ...]}。"""
    if not map_path.exists():
        return {}
    result: dict[str, list[int]] = {}
    with map_path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rec = json.loads(line)
                result[rec["text"]] = list(range(rec["para_start"], rec["para_end"] + 1))
    return result


def _load_pali_sentences(conn, book_id: int, paragraphs: list[int]) -> list[dict]:
    """查询指定段落的巴利文句子，按 paragraph、word_begin 排序。"""
    result = conn.execute(
        text("""
            SELECT id, paragraph, word_begin, word_end, text
            FROM pali_sentences
            WHERE book = :book AND paragraph = ANY(:paras)
            ORDER BY paragraph, word_begin
        """),
        {"book": book_id, "paras": paragraphs},
    )
    return [dict(r._mapping) for r in result.fetchall()]


def _write_pali_jsonl(
    out_path:  Path,
    book_id:   int,
    sentences: list[dict],
) -> None:
    """将巴利文句子列表写成 JSONL，每行含 id 和 content 两个字段。"""
    with out_path.open("w", encoding="utf-8") as f:
        for sent in sentences:
            record = {
                "id":      f"{book_id}-{sent['paragraph']}-{sent['word_begin']}-{sent['word_end']}",
                "content": sent["text"],
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    logger.info("  巴利文 chunk 已写入 → %s（%d 句）", out_path.name, len(sentences))


# ═════════════════════════════════════════════════════════════════════════════
# 入口
# ═════════════════════════════════════════════════════════════════════════════

def launch(db, corpus: str, start: int | None, end: int | None) -> None:
    """提取译文入口。

    - chunk/ 下已有的 txt、jsonl、para_map.jsonl 一律不覆盖（手工切段要保住）；
      要重提某页，先手工删掉对应 chunk 文件。
    - para_map 记录可带 "book"（跨卷的书），没有就用 meta.json 的 book_id。
    - 汉文删去尾段（參考/摘記/附註）与日期行。
    """
    logger.info("extract: corpus=%s start=%s end=%s", corpus, start, end)

    html_dir = ROOT / "html" / corpus
    meta_path = html_dir / "meta.json"
    map_path = html_dir / "para_map.jsonl"
    chunk_dir = ROOT / "chunk" / corpus
    chunk_dir.mkdir(parents=True, exist_ok=True)

    if not meta_path.exists():
        logger.error("找不到 %s，请先运行 download", meta_path)
        sys.exit(1)
    if not map_path.exists():
        logger.error("找不到 %s，请先运行 scan_paragraphs", map_path)
        sys.exit(1)

    with meta_path.open(encoding="utf-8") as f:
        book_id = json.load(f)["book_id"]

    # ── html 版 para_map → {txt 名: 记录} ─────────────────────────────────
    html_map: dict[str, dict] = {}
    with map_path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rec = json.loads(line)
                name = Path(rec.pop("html")).with_suffix(".txt").name
                html_map[name] = {"text": name, **rec}

    # ── chunk 版 para_map：已有就不动，只补上缺的页 ──────────────────────
    dest_map = chunk_dir / "para_map.jsonl"
    chunk_map: dict[str, dict] = {}
    if dest_map.exists():
        with dest_map.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    chunk_map[rec["text"]] = rec

    glossary = load_glossary(ROOT)

    html_files = sorted(html_dir.glob("*.html"), key=lambda p: (len(p.stem), p.stem))
    if not html_files:
        logger.error("html/%s/ 下没有 .html 文件", corpus)
        sys.exit(1)
    if start is not None or end is not None:
        def _no(p: Path) -> int:
            try:
                return int(p.stem)
            except ValueError:
                return -1
        lo, hi = start or 1, end or 999999
        html_files = [p for p in html_files if lo <= _no(p) <= hi]
    logger.info("待提取 %d 个文件（start=%s end=%s）", len(html_files), start, end)

    written = skipped = 0
    new_map: list[dict] = []
    with db.connect() as conn:
        for html_path in html_files:
            label = f"{corpus}/{html_path.name}"
            txt_path = chunk_dir / html_path.with_suffix(".txt").name
            jsonl_path = chunk_dir / html_path.with_suffix(".jsonl").name
            name = txt_path.name

            # 手工切段后原名文件可能已不存在，但 para_map 里有它的子段（如 17_1.txt）
            stem = html_path.stem
            if txt_path.exists() or jsonl_path.exists() or any(
                k == name or k.startswith(stem + "_") for k in chunk_map
            ):
                logger.info("%s：chunk 已有，跳过", label)
                skipped += 1
                continue

            html = html_path.read_text(encoding="utf-8")
            chinese, _ = extract_text(html, "center", glossary=glossary,
                                      local_notes=extract_local_notes(html))
            chinese, removed = strip_tail(chinese)
            # 新页面 <br> 后还带换行：去行首尾空白（含全角缩进），删空行
            chinese = "\n".join(x for ln in chinese.split("\n") if (x := ln.strip(" \t\r　"))) + "\n"
            for r in removed:
                logger.info("  删去 %s", r)
            if not chinese.strip():
                logger.warning("%s: #center 为空，跳过", label)
                continue

            rec = html_map.get(name)
            if not rec:
                logger.warning("%s：para_map 中没有，跳过", label)
                continue
            book = rec.get("book", book_id)
            paragraphs = list(range(rec["para_start"], rec["para_end"] + 1))
            sentences = _load_pali_sentences(conn, book, paragraphs)
            if not sentences:
                logger.warning("  pali_sentences 为空（book=%d paras=%s），跳过", book, paragraphs)
                continue

            txt_path.write_text(chinese, encoding="utf-8")
            _write_pali_jsonl(jsonl_path, book, sentences)
            new_map.append(rec)
            written += 1
            logger.info("  已写入 → %s（%d 字符）", name, len(chinese))

    if new_map:
        chunk_map.update({r["text"]: r for r in new_map})
        order = {Path(r["text"]).stem: i for i, r in enumerate(html_map.values())}

        def _key(r):
            base = r["text"].split("_")[0].removesuffix(".txt")
            return (order.get(base, 10**9), r["text"])

        with dest_map.open("w", encoding="utf-8") as f:
            for r in sorted(chunk_map.values(), key=_key):
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        logger.info("para_map.jsonl 补入 %d 条 → %s", len(new_map), dest_map)

    logger.info("提取完成：写入 %d，跳过（已有）%d", written, skipped)
