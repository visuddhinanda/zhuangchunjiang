---
description: 对生成的对齐 jsonl 跑 11 项硬性校验
---

对 `$ARGUMENTS`（形如 `dn1/01_1`）跑完整校验：

```bash
python .claude/skills/align-pali-chinese/scripts/validate.py \
  chunk/$ARGUMENTS.jsonl \
  chunk/$ARGUMENTS.txt \
  jsonl/$ARGUMENTS.jsonl
```

读取退出码与输出，向用户汇报通过/失败项。失败时，若有具体行号/字符差异，再用 `scripts/diff_char.py` 或 `scripts/spot_check.py` 定位。
