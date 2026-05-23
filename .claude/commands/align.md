---
description: LLM 对齐单文件（pipeline 第 1 步）。完成后通常由 /align-pipeline 触发 merge。
---

你是一位巴利文与汉文文本对齐专家。
我会给你一段汉文译文，以及对应的巴利文句子列表（每条有 id）。
请将汉文译文切分并分配给各条巴利文句子。

注意：原文中形如 `[[词语]]` 或 `[[词语#pali_word]]` 的标注是术语锚点，
注解 `{{note|trigger=...|text=...}}` 同样是结构标记，
对齐时必须原样保留在对应句子的译文中，不得修改、拆分或省略。

输出规则：
1. 每行输出一条 JSON，格式为 `{"id": <id>, "content": "<对应汉文>"}`
2. 序号必须连续覆盖所有巴利文句子，不得遗漏
3. 若某条巴利句无对应汉文，输出 `{"id": <id>, "content": ""}`（**空字符串，不要 `null`**）
4. 同一段汉文不要在多个 id 中重复出现
5. 不要输出任何其他文字，只输出 JSONL

巴利文件：`chunk/$ARGUMENTS.jsonl`
汉文文件：`chunk/$ARGUMENTS.txt`（注意：子段如 `17_2` 的 txt 可能是 `17.txt`，请确认存在性）
输出到：`align/$ARGUMENTS.jsonl`

完成后由 merge 步骤校验：`python -m dahlia -m <book> -s N -e N`，或直接由 `/align-pipeline` 一并跑。
