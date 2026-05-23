# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

巴利三藏（DN.1、DN.2、Milinda、Patisambhidamagga 等）与莊春江汉译的句级对齐工具，输出为 jsonl。
Python 3.13+ 包名 `dahlia`，CLI 入口 `python -m dahlia` 或 `dahlia`。

## Layout

- `chunk/<book>/*.jsonl` — 巴利文分句（每行带 id），**源文，神圣**
- `chunk/<book>/*.txt` — 莊春江汉译原文（可能省略子段后缀，例如 `17.txt` 同时覆盖 `17_1` 与 `17_2`），**源文，神圣**
- `chunk/<book>/para_map.jsonl` — 文件顺序与映射
- `align/<book>/*.jsonl` — LLM 对齐中间产物，schema `{id, content}`
- `jsonl/<book>/*.jsonl` — merge 后的最终产物，schema `{id, original, content}`
- `jsonl/<book>/*.md` — 每文件 merge 质量报告（含残差 hunks）
- `jsonl/<book>/<book>_merge_summary.csv` — 全本总表
- `html/` — 原始网页下载中间产物
- `src/dahlia/` — Python 源码（subpackages: `align`、`merge`、`download`、`scan_paragraphs`、`extract`、`glossary`、`scan_content`）
- `.claude/skills/align-pali-chinese/` — 对齐 skill（pipeline 文档、scripts、knowledge、templates）
- `.claude/commands/` — `/align`、`/align-fix`、`/align-pipeline`、`/validate-alignment`

## Workflow

3 阶段全自动 pipeline（不需要人工逐句复核；残差由 LLM 自我修复，最多 2 轮）：

1. **LLM align** — `/align <book>/<name>` 写 `align/<book>/<name>.jsonl`
2. **Merge** — `python -m dahlia -m <book> [-s N -e M]` 合并 + diff + 自动修正简单差异，写 `jsonl/` 与 `.md` 报告
3. **LLM fix** — `/align-fix <book>/<name>` 读 `.md` 报告中残差 hunks，改 `align/`，重跑 merge

一条龙：`/align-pipeline <book>` 或 `/align-pipeline <book>/<name>`（递增模式，已清零的文件跳过）。

Python CLI 子命令（见 `src/dahlia/__init__.py`）：`-dl` 下载 / `-sp` 切段 / `-a` Python 端 LLM 对齐（走 DashScope）/ `-m` merge / `-ex` extract / `-g` glossary / `-sc` scan_content。批量 shell：`bash align.sh <book>` 仅跑第 1 步。

## 对齐输出硬约束

涉及对齐输出（`align/<book>/<name>.jsonl` 与 merge 后的 `jsonl/<book>/<name>.jsonl`）必须遵守（详见 `.claude/skills/align-pali-chinese/knowledge/rules.md`）：

1. 合法 JSONL；`align/` schema 为 `{id, content}`，merge 后 `jsonl/` 为 `{id, original, content}`
2. id 数与顺序与源 `chunk/<book>/<name>.jsonl` 完全一致
3. 拼接所有 `content` 去空白 = 源 `.txt` 去空白（**字符级一致**，不得改字、不得半角替全角）
4. 术语锚点 `[[词语]]` / `[[词语#pali_word]]` 与注解 `{{note|...}}` 原样保留
5. 源文有意省略：对应巴利句输出空字符串 `""`，**禁止 `null`**
6. 同一段汉文不得在多个 id 中重复
7. 修复残差时只能改 `align/`，**禁止修改 `chunk/` 任何文件**

## 配置与机密

- `config.toml` 含 LLM API keys，已在 `.gitignore`，不要 cat 出完整内容到对话或提交
- 数据库为 PostgreSQL（`psycopg`），相关配置同样在 `config.toml`
