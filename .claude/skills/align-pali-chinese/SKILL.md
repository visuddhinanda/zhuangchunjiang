---
name: align-pali-chinese
description: 巴利—汉文逐句对齐 + 合并 + 残差修复的端到端流程。LLM 将 chunk/X/Y.txt 的莊春江汉译分配到 chunk/X/Y.jsonl 的每条巴利句，输出到 align/X/Y.jsonl；随后 `python -m dahlia -m <book>` 做 merge+diff+自动修正，写入 jsonl/X/Y.jsonl 与 .md 报告；残差由 LLM 读报告定位并修正 align/，再重跑 merge。
---

# align-pali-chinese

## When to use

- `/align <book>/<name>` — 单文件 LLM 对齐（只跑第 1 步）
- `/align-fix <book>/<name>` — 读取 merge 报告，修正 align/ 中残差（只跑第 3 步并重跑 merge）
- `/align-pipeline <book>[/<name>]` — 端到端：1 → 2 → 3 循环至残差清零或第 2 轮仍未收敛

## 3-step pipeline

### Step 1：LLM 对齐 → `align/<book>/<name>.jsonl`

输入：
- `chunk/<book>/<name>.jsonl` — 巴利句，schema `{"id": "94-N-A-B", "content": "..."}`
- `chunk/<book>/<name>.txt` — 汉译原文（含 `[[anchor]]` 和 `{{note|...}}`）

⚠ **txt 文件名陷阱**：子段（如 `17_2.jsonl`）的 txt 可能不带 `_N` 后缀（`17.txt` 同时覆盖 `17_1` 与 `17_2`）。开始前先确认。

输出：`align/<book>/<name>.jsonl`，schema 严格 `{"id", "content"}`，每条对应一个巴利 id；源文无对应汉文时 `content = ""`（**不用 `null`**）。

### Step 2：Merge → `jsonl/<book>/<name>.jsonl` + `.md` 报告

```bash
python -m dahlia -m <book>                # 整本
python -m dahlia -m <book> -s N -e M      # 按 para_map.jsonl 行序范围
```

产物：
- `jsonl/<book>/<name>.jsonl` — schema `{id, original, content}`，合并后的最终物
- `jsonl/<book>/<name>.md` — 每文件报告（id 匹配、原始差异、自动修正、**修正后剩余差异**）
- `jsonl/<book>/<book>_merge_summary.csv` — 全本总表

merge 内部已自动修正长度 < 4 的简单 replace 类差异；剩余差异是真正需要 LLM 介入的部分。

### Step 3：LLM 修复残差 → 改 `align/`，回到 Step 2

读 `jsonl/<book>/<name>.md` 的「### 修正后剩余差异」段。每个 hunk 含：
- `tag`（replace / delete / insert）
- 原文/对齐上下文（前后各 20 字符）
- 首个不同字符位置与码点

定位策略：
1. 用 hunk 的上下文文本在 `align/<book>/<name>.jsonl` 各条 `content` 中搜索
2. 命中某条记录后，按 hunk 给出的方向编辑 `content`（**原文是准**，对齐要向原文看齐）
3. 严禁修改 `chunk/<book>/<name>.txt` 或 `chunk/<book>/<name>.jsonl`（源文神圣）
4. 严禁改字源里没有的字符；锚点 `[[...]]`、`{{note|...}}` 原样保留

改完后立即重跑 `python -m dahlia -m <book> -s N -e N`（仅该文件所在行），读新的 `.md` 报告确认。

## Pipeline 行为（/align-pipeline）

- **递增**：跳过已满足「`align/<book>/<name>.jsonl` 存在 且 `<book>_merge_summary.csv` 中该行『修正后剩余差异』= 0」的文件
- **修复轮数上限：2 轮**。第 2 轮后仍有残差，写入待人工列表并报告给用户，不再重试

## Hard constraints（最终 `jsonl/<book>/<name>.jsonl` 必须满足）

详见 `knowledge/rules.md`。要点：
1. 合法 JSONL，行数 = 输入巴利 jsonl 行数
2. id 顺序与输入一致
3. `[[anchor]]` 与 `{{note|...}}` 计数与源 txt 一致
4. 拼接所有 `content` 去空白后 = 源 txt 去空白
5. 相邻汉字间无半角 `: , ;`（需用 `： ， ；`）

## Resources

| Path | Purpose |
|---|---|
| `scripts/validate.py` | 单文件 11 项校验（也可在 pipeline 外手动用） |
| `scripts/diff_char.py` | 定位首个字符级差异及上下文 |
| `scripts/spot_check.py` | 抽查标题/偈颂/随机记录 |
| `scripts/inventory.py` | Pre-flight：句数、段落统计 |
| `templates/report.md` | 验收报告模板 |
| `knowledge/pitfalls.md` | 常见陷阱目录 |
| `knowledge/rules.md` | 详细对齐规则 |
| `knowledge/source_risks_dn2.md` | 已知源文本问题（DN.2） |

## What NOT to do

- 不修改 `chunk/` 任何文件（源文神圣）
- 不修改已通过的 `jsonl/<book>/<name>.jsonl`（除非该文件正在被修复）
- 不自译；源缺则 `""`
- 不"修"源 typo / 锚点错 key；只记入报告
- 不提交、推送、删除
