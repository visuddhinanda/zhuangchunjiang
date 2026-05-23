# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

巴利三藏（DN.1、DN.2、Milinda、Patisambhidamagga 等）与莊春江汉译的句级对齐工具，输出为 jsonl。
Python 3.13+ 包名 `dahlia`，CLI 入口 `python -m dahlia` 或 `dahlia`。

## Layout

- `chunk/<book>/*.jsonl` — 巴利文分句（每行带 id）
- `chunk/<book>/*.txt` — 对应汉译原文（可能省略子段后缀，例如 `17.txt` 同时覆盖 `17_1.jsonl` 和 `17_2.jsonl`）
- `jsonl/<book>/*.jsonl` — 对齐输出（目标产物）
- `html/` — 原始网页下载中间产物
- `src/dahlia/` — Python 源码
- `.claude/skills/align-pali-chinese/` — 对齐 skill，含 `knowledge/`（pitfalls.md、rules.md、source_risks_dn2.md）、`scripts/`（校验脚本）、`templates/`
- `.claude/commands/align.md` — `/align <book>/<name>` 斜杠命令

## Workflow

对齐是**全自动 LLM 流程**，不需要人工逐句复核；但生成后应跑硬性校验。

- 批量：`bash align.sh <book>`（遍历 `chunk/<book>/*.jsonl` 调 `/align`）
- 单段：在 Claude Code 中 `/align <book>/<name>`
- 子命令：`python -m dahlia -dl`（下载 html）/ `-sp`（切段）/ `-a`（对齐）

## 对齐输出硬约束

涉及对齐输出时必须遵守（详见 `.claude/skills/align-pali-chinese/knowledge/rules.md`）：

1. 输出合法 JSONL，每行 `{"id": <int>, "chinese": "<str>"}`，id 连续覆盖所有巴利句
2. 汉文与原文必须**字符级一致**（不得改字、不得引入半角标点替换全角）
3. 术语锚点 `[[词语]]` / `[[词语#pali_word]]` 与注解 `{{note|...}}` 原样保留，不得修改、拆分、省略
4. 原文存在的有意省略：对应巴利句输出空字符串 `""`，**禁止用 `null`**（与 align.md 中早期描述不同，以 rules.md 为准）
5. 同一段汉文不得在多个 id 中重复出现
6. 只输出 JSONL，无前后缀文字

## 配置与机密

- `config.toml` 含 LLM API keys，已在 `.gitignore`，不要 cat 出完整内容到对话或提交
- 数据库为 PostgreSQL（`psycopg`），相关配置同样在 `config.toml`
