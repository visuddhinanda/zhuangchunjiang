---
description: 端到端：LLM 对齐 → merge → LLM 修复残差（最多 2 轮）。递增模式跳过已完成文件。
---

参数 `$ARGUMENTS`：
- `<book>`（如 `dn1`）— 处理整本
- `<book>/<name>`（如 `dn1/01_1`）— 处理单文件

## 流程

### 1. 列出待处理文件

读 `chunk/<book>/para_map.jsonl`，得到所有 stem 列表（按 `.text` 字段去 `.txt` 后缀）。
- 单文件参数：列表只含该文件
- 整本参数：全部 stem

### 2. 递增过滤

读 `jsonl/<book>/<book>_merge_summary.csv`。对每个 stem，若满足全部：
- `align/<book>/<stem>.jsonl` 存在
- CSV 中该文件「修正后剩余差异」字段为 `0`

则跳过该文件。

待处理清单为剩余文件。报告待处理数 / 跳过数。

### 3. LLM 对齐（Step 1）

对清单中每个 stem，若 `align/<book>/<stem>.jsonl` 不存在，调用 `/align <book>/<stem>` 生成。

### 4. Merge（Step 2）

```bash
python -m dahlia -m <book>
```

（若只处理单文件，可用 `-s N -e N` 范围限定为该 stem 在 para_map 中的行号。）

### 5. 残差修复循环（Step 3，最多 2 轮）

读 `jsonl/<book>/<book>_merge_summary.csv`。对「修正后剩余差异」> 0 的每个文件：

- 调用 `/align-fix <book>/<stem>`

完成第 1 轮后，再读 CSV：若仍有残差文件，再跑第 2 轮 `/align-fix`。

**第 2 轮后仍有残差的文件，列入"待人工"清单，不再尝试**。

### 6. 汇总报告

- 本次处理文件数 / 跳过数
- 清零文件数
- 待人工清单（含文件名 + 残差数）

不要提交、推送、删除任何文件。
