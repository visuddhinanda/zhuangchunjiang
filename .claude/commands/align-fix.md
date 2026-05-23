---
description: 读取 jsonl/<book>/<name>.md 的「修正后剩余差异」，定位到 align/ 并修复，然后重跑该文件的 merge。
---

参数 `$ARGUMENTS` 形如 `dn1/01_1`。

执行步骤：

1. 读 `jsonl/$ARGUMENTS.md`，定位 `### 修正后剩余差异` 段。若不存在或无差异，直接报告"无需修复"退出。

2. 解析每个 hunk：
   - `tag`：replace / delete / insert
   - `原文上下文 ...XXX[YYY]ZZZ...`：方括号内是原文片段（目标），方括号外是定位用上下文
   - `对齐上下文 ...AAA[BBB]CCC...`：方括号内是当前对齐里的错值

3. 读 `align/$ARGUMENTS.jsonl`，对每个 hunk：
   - 用「对齐上下文」的方括号外字符串作为搜索锚，在各条 `content` 中匹配
   - 命中后按「原文片段」替换该处错值
   - 锚点 `[[...]]`、`{{note|...}}` 必须保留；不得改 id；不得改 `chunk/` 任何文件

4. 用 Write 一次性写回修复后的 `align/$ARGUMENTS.jsonl`。

5. 找到 `$ARGUMENTS` 在 `chunk/<book>/para_map.jsonl` 中的行号 N（1-based，按 `.text` 字段匹配 stem），重跑：
   ```bash
   python -m dahlia -m <book> -s N -e N
   ```

6. 读新的 `jsonl/$ARGUMENTS.md`，报告：剩余差异数量、本轮修复了多少 hunk、未能定位/修复的 hunk 列表。
