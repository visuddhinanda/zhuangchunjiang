"""
merge.py
========
合并步骤：将 chunk/{corpus}/*.jsonl（巴利原文）与
align/{corpus}/*.jsonl（中文译文）按 id 对应合并，
输出到 jsonl/{corpus}/*.jsonl。

文件顺序由 chunk/{corpus}/para_map.jsonl 决定（取 text 字段，
将 .txt 后缀替换为 .jsonl 得到对应的 jsonl 文件名）。

合并规则：
- 以巴利原文为基准，id 可在中文文件中找到 → original + content
- 巴利原文中的 id 无对应中文            → content = null
- 中文文件中有多余 id（无对应巴利文）   → 记录到报告，不写入结果

文本比对（参照 align.py）：
- 读取 chunk/{corpus}/{stem}.txt 的纯文本内容
- 将中文 JSONL 的全部 content 拼接后与 txt 做 diff
- 发现差异时尝试自动修正一次，再输出修正后剩余差异

同时生成：
- jsonl/{corpus}/{stem}.md                 每文件质量报告（Markdown）
- jsonl/{corpus}/{corpus}_merge_summary.csv 全语料库总表
"""

import csv
import difflib
import json
import logging
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent.parent.parent

SUMMARY_FIELDS = [
    "序号", "文件名",
    "巴利句子总数", "成功匹配", "中文缺失（null）", "中文多余（孤立）",
    "原始差异", "修正后剩余差异",
    "生成时间",
]


# ═════════════════════════════════════════════════════════════════════════════
# para_map 加载
# ═════════════════════════════════════════════════════════════════════════════

def load_para_map(map_path: Path) -> list[str]:
    """
    读取 para_map.jsonl，按行顺序返回 jsonl 文件名列表。
    e.g. "14_1.txt" → "14_1.jsonl"
    """
    if not map_path.exists():
        return []
    stems: list[str] = []
    with map_path.open(encoding="utf-8") as f:
        for lineno, raw in enumerate(f, start=1):
            raw = raw.strip()
            if not raw:
                continue
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError as exc:
                logger.warning("para_map.jsonl 第 %d 行解析失败：%s", lineno, exc)
                continue
            txt_name = rec.get("text", "")
            if txt_name:
                stems.append(Path(txt_name).stem + ".jsonl")
    return stems


# ═════════════════════════════════════════════════════════════════════════════
# JSONL I/O
# ═════════════════════════════════════════════════════════════════════════════

def load_jsonl(path: Path) -> list[dict]:
    """按行读取 JSONL，忽略空行，解析失败时记录警告并跳过。"""
    records: list[dict] = []
    with path.open(encoding="utf-8") as f:
        for lineno, raw in enumerate(f, start=1):
            raw = raw.strip()
            if not raw:
                continue
            try:
                records.append(json.loads(raw))
            except json.JSONDecodeError as exc:
                logger.warning("  %s 第 %d 行解析失败：%s", path.name, lineno, exc)
    return records


def index_by_id(records: list[dict]) -> dict[str, str | None]:
    """以 id 为 key，content 为 value 建立查找字典。重复 id 取最后一条并警告。"""
    result: dict[str, str | None] = {}
    for rec in records:
        rec_id = rec.get("id")
        if rec_id is None:
            logger.warning("  记录缺少 id 字段，已跳过：%s", rec)
            continue
        if rec_id in result:
            logger.warning("  重复 id：%s，取最后一条", rec_id)
        result[rec_id] = rec.get("content")
    return result


# ═════════════════════════════════════════════════════════════════════════════
# 文本比对（参照 align.py）
# ═════════════════════════════════════════════════════════════════════════════

def normalize_for_diff(t: str) -> str:
    return re.sub(r"[\s\u3000]+", "", t)


@dataclass
class DiffHunk:
    """一处差异的结构化表示。"""
    tag:           str
    orig_start:    int
    orig_end:      int
    aligned_start: int
    aligned_end:   int
    orig_chunk:    str
    aligned_chunk: str


def compute_diff(original: str, aligned: str) -> tuple[list[DiffHunk], list[str]]:
    """
    返回 (hunks, log_lines)。
    hunks     — 结构化差异列表，供自动修正使用。
    log_lines — 人类可读的 diff 行，供报告使用。

    original — txt 文件的原始中文文本
    aligned  — JSONL 中全部 content 拼接后的文本
    """
    orig_norm    = normalize_for_diff(original)
    aligned_norm = normalize_for_diff(aligned)

    if orig_norm == aligned_norm:
        return [], []

    matcher = difflib.SequenceMatcher(
        None,
        orig_norm,
        aligned_norm,
        autojunk=False,
    )

    hunks:     list[DiffHunk] = []
    log_lines: list[str]      = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue

        orig_chunk    = orig_norm[i1:i2]
        aligned_chunk = aligned_norm[j1:j2]

        hunks.append(DiffHunk(
            tag           = tag,
            orig_start    = i1,
            orig_end      = i2,
            aligned_start = j1,
            aligned_end   = j2,
            orig_chunk    = orig_chunk,
            aligned_chunk = aligned_chunk,
        ))

        log_lines.append(f"@@ 原文[{i1}:{i2}] 对齐[{j1}:{j2}] tag={tag}")

        if tag == "replace":
            log_lines.append(f"- 原文: `{orig_chunk}`")
            log_lines.append(f"+ 对齐: `{aligned_chunk}`")
        elif tag == "delete":
            log_lines.append(f"- 原文多出: `{orig_chunk}`")
        elif tag == "insert":
            log_lines.append(f"+ 对齐多出: `{aligned_chunk}`")

        context_before_orig = orig_norm[max(0, i1 - 20):i1]
        context_after_orig  = orig_norm[i2:i2 + 20]
        log_lines.append(
            f"  原文上下文: ...{context_before_orig}"
            f"[{orig_chunk}]"
            f"{context_after_orig}..."
        )

        context_before_aligned = aligned_norm[max(0, j1 - 20):j1]
        context_after_aligned  = aligned_norm[j2:j2 + 20]
        log_lines.append(
            f"  对齐上下文: ...{context_before_aligned}"
            f"[{aligned_chunk}]"
            f"{context_after_aligned}..."
        )

        if orig_chunk and aligned_chunk:
            for k, (a, b) in enumerate(zip(orig_chunk, aligned_chunk)):
                if a != b:
                    log_lines.append(
                        f"  ℹ️ 首个不同字符位置 {k}: "
                        f"原文 U+{ord(a):04X}({a!r}) "
                        f"vs "
                        f"对齐 U+{ord(b):04X}({b!r})"
                    )
                    break

    return hunks, log_lines


def apply_auto_corrections(
    results: list[dict],
    hunks:   list[DiffHunk],
) -> tuple[list[dict], list[str], list[str]]:
    """
    对 results 中的 content 做定点修正。

    处理 replace 且原文/对齐片段均小于 4 个字符的差异：
    - 在归一化对齐文中按偏移量定位到对应的 content 条目；
    - 在原始 content 字符串中找到该归一化位置对应的真实位置，执行替换。

    返回 (corrected_results, fixed_log, skipped_log)。
    """
    def is_fixable(h: DiffHunk) -> bool:
        return h.tag == "replace" and len(h.orig_chunk) < 4 and len(h.aligned_chunk) < 4

    fixable   = [h for h in hunks if is_fixable(h)]
    unfixable = [h for h in hunks if not is_fixable(h)]

    fixed_log   = [f"自动修正 {len(fixable)} 处差异："]
    skipped_log = [f"跳过 {len(unfixable)} 处复杂差异（需人工检查）："]

    for h in unfixable:
        skipped_log.append(
            f"  tag={h.tag} 对齐[{h.aligned_start}:{h.aligned_end}] "
            f"原文片段=`{h.orig_chunk}` 对齐片段=`{h.aligned_chunk}`"
        )

    if not fixable:
        return results, fixed_log, skipped_log

    fixable_sorted = sorted(fixable, key=lambda h: h.aligned_start)

    norm_cursor = 0
    fix_idx     = 0
    contents    = [rec.get("content") or "" for rec in results]

    for rec_idx, content in enumerate(contents):
        if fix_idx >= len(fixable_sorted):
            break
        if not content:
            continue

        content_norm_len = len(normalize_for_diff(content))
        norm_end         = norm_cursor + content_norm_len

        while fix_idx < len(fixable_sorted):
            h = fixable_sorted[fix_idx]
            if h.aligned_start >= norm_end:
                break

            offset_in_norm = h.aligned_start - norm_cursor
            chunk_len      = len(h.aligned_chunk)

            real_positions: list[int] = [
                i for i, ch in enumerate(content)
                if not re.match(r"[\s\u3000]", ch)
            ]

            target_positions = real_positions[offset_in_norm: offset_in_norm + chunk_len]

            if len(target_positions) != chunk_len:
                fixed_log.append(
                    f"  record[{rec_idx}]: 归一化偏移越界，跳过"
                )
                fix_idx += 1
                continue

            mismatch = False
            for k, real_pos in enumerate(target_positions):
                if content[real_pos] != h.aligned_chunk[k]:
                    fixed_log.append(
                        f"  record[{rec_idx}]: 位置 {real_pos} 预期 `{h.aligned_chunk[k]}`"
                        f" 实际 `{content[real_pos]}`，整处跳过"
                    )
                    mismatch = True
                    break

            if not mismatch:
                content_list = list(content)
                for real_pos in reversed(target_positions):
                    del content_list[real_pos]
                insert_at = target_positions[0]
                content_list[insert_at:insert_at] = list(h.orig_chunk)
                content           = "".join(content_list)
                contents[rec_idx] = content
                fixed_log.append(
                    f"  record[{rec_idx}] 位置 {target_positions}: "
                    f"`{h.aligned_chunk}` → `{h.orig_chunk}`"
                )

            fix_idx += 1

        norm_cursor = norm_end

    for rec_idx, content in enumerate(contents):
        if results[rec_idx].get("content") is not None:
            results[rec_idx]["content"] = content

    return results, fixed_log, skipped_log


# ═════════════════════════════════════════════════════════════════════════════
# Markdown 报告
# ═════════════════════════════════════════════════════════════════════════════

def write_report(
    report_path:    Path,
    source_name:    str,
    generated_at:   str,
    total:          int,
    matched:        int,
    null_count:     int,
    orphan_records: list[dict],
    # diff 相关（txt 文件不存在时均为 None）
    has_txt:        bool,
    hunks:          list[DiffHunk]  | None,
    log_lines:      list[str]       | None,
    fixed_log:      list[str]       | None,
    skipped_log:    list[str]       | None,
    log_lines_fixed: list[str]      | None,
) -> None:
    lines: list[str] = []
    lines.append(f"# 合并报告：{source_name}\n")

    lines.append("## 基本信息\n")
    lines.append("| 项目 | 值 |")
    lines.append("|------|----|")
    lines.append(f"| 源文件 | `{source_name}` |")
    lines.append(f"| 生成时间 | {generated_at} |")
    lines.append("")

    lines.append("## id 匹配统计\n")
    lines.append("| 项目 | 数量 |")
    lines.append("|------|------|")
    lines.append(f"| 巴利句子总数 | {total} |")
    lines.append(f"| 成功匹配 | {matched} |")
    lines.append(f"| 中文缺失（content=null）| {null_count} |")
    lines.append(f"| 中文多余（孤立 id）| {len(orphan_records)} |")
    lines.append("")

    if null_count == 0 and not orphan_records:
        lines.append("✅ id 完全匹配，无异常。\n")
    else:
        if null_count > 0:
            lines.append(f"⚠️ {null_count} 条巴利文句子未找到对应中文译文（已写入 null）。\n")
        if orphan_records:
            lines.append(
                f"⚠️ {len(orphan_records)} 条中文译文无对应巴利文句子（未写入输出文件）：\n"
            )

    if orphan_records:
        lines.append("### 孤立的中文记录\n")
        lines.append("| id | content |")
        lines.append("|----|---------|")
        for rec in orphan_records:
            oid     = rec.get("id", "")
            content = rec.get("content") or ""
            display = content[:60] + "…" if len(content) > 60 else content
            lines.append(f"| `{oid}` | {display} |")
        lines.append("")

    # ── 文本比对部分 ──────────────────────────────────────────────────────
    lines.append("## 文本比对\n")

    if not has_txt:
        lines.append("⏭️ 未找到对应 .txt 文件，跳过文本比对。\n")
        report_path.write_text("\n".join(lines), encoding="utf-8")
        logger.info("  报告已写入 → %s", report_path.name)
        return

    lines.append("### 原始差异\n")
    if not log_lines:
        lines.append("✅ 无差异：中文 content 拼接结果与 txt 原文完全一致（忽略空白）。\n")
    else:
        lines.append(f"发现 {len(hunks)} 处差异（已忽略空白）：\n")
        lines.append("```diff")
        lines.extend(log_lines)
        lines.append("```")
    lines.append("")

    lines.append("### 自动修正\n")
    if fixed_log:
        lines.extend(fixed_log)
    lines.append("")
    if skipped_log and skipped_log[1:]:
        lines.extend(skipped_log)
    lines.append("")

    lines.append("### 修正后剩余差异\n")
    if not log_lines_fixed:
        lines.append("✅ 无剩余差异。\n")
    else:
        remaining = sum(1 for l in log_lines_fixed if l.startswith("@@"))
        lines.append(f"剩余 {remaining} 处差异（需人工检查）：\n")
        lines.append("```diff")
        lines.extend(log_lines_fixed)
        lines.append("```")
    lines.append("")

    report_path.write_text("\n".join(lines), encoding="utf-8")
    logger.info("  报告已写入 → %s", report_path.name)


# ═════════════════════════════════════════════════════════════════════════════
# 总表 CSV
# ═════════════════════════════════════════════════════════════════════════════

def load_summary_csv(csv_path: Path) -> dict[str, dict]:
    row_data: dict[str, dict] = {}
    if not csv_path.exists():
        return row_data
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            name = row.get("文件名", "")
            if name:
                row_data[name] = dict(row)
    return row_data


def write_summary_csv(
    csv_path:  Path,
    all_stems: list[str],
    row_data:  dict[str, dict],
) -> None:
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SUMMARY_FIELDS)
        writer.writeheader()
        for idx, stem in enumerate(all_stems, start=1):
            if stem in row_data:
                row = dict(row_data[stem])
                row["序号"]  = idx
                row["文件名"] = stem
                writer.writerow(row)
            else:
                writer.writerow({"序号": idx, "文件名": stem})


# ═════════════════════════════════════════════════════════════════════════════
# 核心处理
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class MergeResult:
    records:         list[dict]
    total:           int
    matched:         int
    null_count:      int
    orphan_records:  list[dict]
    orig_diff_count: int          # -1 表示无 txt 文件，跳过比对
    fixed_diff_count: int
    generated_at:    str


def process_file(
    pali_path:  Path,
    zh_path:    Path | None,
    txt_path:   Path | None,
    report_dir: Path,
) -> MergeResult:
    """
    pali_path — chunk/{corpus}/{stem}.jsonl（巴利原文）
    zh_path   — align/{corpus}/{stem}.jsonl（中文译文）
    txt_path  — chunk/{corpus}/{stem}.txt  （中文原始文本，用于 diff）
    """
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    # ── 1. 加载巴利原文 ───────────────────────────────────────────────────
    pali_records = load_jsonl(pali_path)

    # ── 2. 加载中文译文索引 ───────────────────────────────────────────────
    zh_index: dict[str, str | None] = {}
    if zh_path is not None and zh_path.exists():
        zh_records = load_jsonl(zh_path)
        zh_index   = index_by_id(zh_records)
    else:
        if zh_path is not None:
            logger.warning("  中文译文文件不存在：%s", zh_path)
        else:
            logger.warning("  align 目录中无对应中文文件，全部 content=null")

    # ── 3. 合并 ──────────────────────────────────────────────────────────
    merged:     list[dict] = []
    matched:    int        = 0
    null_count: int        = 0
    seen_ids:   set[str]   = set()

    for rec in pali_records:
        rec_id   = rec.get("id")
        original = rec.get("content")   # chunk jsonl 中 content 即巴利原文

        if rec_id is None:
            logger.warning("  巴利记录缺少 id，已跳过：%s", rec)
            continue

        seen_ids.add(rec_id)

        if rec_id in zh_index:
            zh_content = zh_index[rec_id]
            matched   += 1
        else:
            zh_content = None
            null_count += 1

        merged.append({
            "id":       rec_id,
            "original": original,
            "content":  zh_content,
        })

    # ── 4. 孤立中文记录 ───────────────────────────────────────────────────
    orphan_records: list[dict] = []
    if zh_path is not None and zh_path.exists():
        for rec in load_jsonl(zh_path):
            rid = rec.get("id")
            if rid and rid not in seen_ids:
                orphan_records.append(rec)

    # ── 5. 文本比对 ───────────────────────────────────────────────────────
    has_txt         = txt_path is not None and txt_path.exists()
    hunks:           list[DiffHunk] | None = None
    log_lines:       list[str]      | None = None
    fixed_log:       list[str]      | None = None
    skipped_log:     list[str]      | None = None
    log_lines_fixed: list[str]      | None = None
    orig_diff_count  = -1
    fixed_diff_count = -1

    if has_txt:
        txt_content  = txt_path.read_text(encoding="utf-8")
        aligned_text = "".join(r["content"] for r in merged if r["content"])

        hunks, log_lines = compute_diff(txt_content, aligned_text)
        orig_diff_count  = len(hunks)

        if hunks:
            logger.warning("  文本比对：发现 %d 处差异", orig_diff_count)
        else:
            logger.info("  文本比对：无差异 ✅")

        # 自动修正（仅修正 merged 中有 content 的条目）
        merged, fixed_log, skipped_log = apply_auto_corrections(merged, hunks)

        # 修正后再次比对
        aligned_text_fixed = "".join(r["content"] for r in merged if r["content"])
        _, log_lines_fixed = compute_diff(txt_content, aligned_text_fixed)
        fixed_diff_count   = sum(1 for l in log_lines_fixed if l.startswith("@@"))

        if log_lines_fixed:
            logger.warning("  修正后剩余 %d 处差异", fixed_diff_count)
        else:
            logger.info("  修正后：无剩余差异 ✅")
    else:
        if txt_path is not None:
            logger.warning("  txt 文件不存在，跳过文本比对：%s", txt_path)
        else:
            logger.info("  未传入 txt_path，跳过文本比对")

    # ── 6. 报告 ───────────────────────────────────────────────────────────
    report_path = report_dir / pali_path.with_suffix(".md").name
    write_report(
        report_path      = report_path,
        source_name      = pali_path.name,
        generated_at     = generated_at,
        total            = len(merged),
        matched          = matched,
        null_count       = null_count,
        orphan_records   = orphan_records,
        has_txt          = has_txt,
        hunks            = hunks,
        log_lines        = log_lines,
        fixed_log        = fixed_log,
        skipped_log      = skipped_log,
        log_lines_fixed  = log_lines_fixed,
    )

    return MergeResult(
        records          = merged,
        total            = len(merged),
        matched          = matched,
        null_count       = null_count,
        orphan_records   = orphan_records,
        orig_diff_count  = orig_diff_count,
        fixed_diff_count = fixed_diff_count,
        generated_at     = generated_at,
    )


# ═════════════════════════════════════════════════════════════════════════════
# 入口
# ═════════════════════════════════════════════════════════════════════════════

def launch(corpus: str, start: int | None = None, end: int | None = None) -> None:
    """
    corpus — 语料库标识，如 "dn"、"mn"
    start  — para_map 行序的起始序号（1-based，含）
    end    — para_map 行序的结束序号（1-based，含）
    """
    logger.info("merge: corpus=%s start=%s end=%s", corpus, start, end)

    chunk_dir = ROOT / "chunk" / corpus
    align_dir = ROOT / "align" / corpus
    out_dir   = ROOT / "jsonl" / corpus
    out_dir.mkdir(parents=True, exist_ok=True)

    if not chunk_dir.exists():
        logger.error("找不到 chunk 目录 %s，请先运行 extract", chunk_dir)
        sys.exit(1)

    # ── 读取 para_map.jsonl 确定文件顺序 ──────────────────────────────────
    map_path  = chunk_dir / "para_map.jsonl"
    all_stems = load_para_map(map_path)

    if not all_stems:
        logger.error(
            "chunk/%s/para_map.jsonl 不存在或为空，无法确定文件顺序", corpus
        )
        sys.exit(1)

    logger.info("para_map.jsonl 共 %d 条", len(all_stems))

    lo       = (start or 1) - 1
    hi       = (end or len(all_stems)) - 1
    selected = all_stems[lo : hi + 1]

    logger.info(
        "本次处理 %d 个文件（start=%s end=%s）",
        len(selected), start, end,
    )

    # ── 读取已有总表 ───────────────────────────────────────────────────────
    csv_path = out_dir / f"{corpus}_merge_summary.csv"
    row_data = load_summary_csv(csv_path)

    total_written = 0

    for stem in selected:          # e.g. "14_1.jsonl"
        txt_stem  = Path(stem).stem + ".txt"   # "14_1.txt"
        pali_path = chunk_dir / stem
        zh_path   = align_dir / stem
        txt_path  = chunk_dir / txt_stem

        logger.info("══════ 处理 %s ══════", stem)

        if not pali_path.exists():
            logger.warning("  巴利 jsonl 不存在，跳过：%s", pali_path)
            continue

        try:
            mr = process_file(
                pali_path  = pali_path,
                zh_path    = zh_path,
                txt_path   = txt_path,
                report_dir = out_dir,
            )
        except Exception:
            logger.exception("%s 处理失败，跳过", stem)
            continue

        # ── 写入 JSONL ────────────────────────────────────────────────────
        out_path = out_dir / stem
        with out_path.open("w", encoding="utf-8") as out_f:
            for record in mr.records:
                out_f.write(json.dumps(record, ensure_ascii=False) + "\n")

        total_written += mr.total
        logger.info(
            "  写入 %d 条 → %s（匹配 %d，null %d，孤立 %d，"
            "原始差异 %s，修正后剩余 %s），累计 %d 条",
            mr.total, out_path.name,
            mr.matched, mr.null_count, len(mr.orphan_records),
            mr.orig_diff_count if mr.orig_diff_count >= 0 else "N/A",
            mr.fixed_diff_count if mr.fixed_diff_count >= 0 else "N/A",
            total_written,
        )

        # ── 更新总表 ──────────────────────────────────────────────────────
        row_data[stem] = {
            "序号":               0,
            "文件名":             stem,
            "巴利句子总数":       mr.total,
            "成功匹配":           mr.matched,
            "中文缺失（null）":   mr.null_count,
            "中文多余（孤立）":   len(mr.orphan_records),
            "原始差异":           mr.orig_diff_count  if mr.orig_diff_count  >= 0 else "",
            "修正后剩余差异":     mr.fixed_diff_count if mr.fixed_diff_count >= 0 else "",
            "生成时间":           mr.generated_at,
        }
        write_summary_csv(csv_path, all_stems, row_data)
        logger.info("  总表已更新 → %s", csv_path.name)

    logger.info("完成，共写入 %d 条", total_written)