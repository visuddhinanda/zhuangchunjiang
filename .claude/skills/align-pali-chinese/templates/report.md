# Acceptance report template

Fill in each `{{ }}` placeholder. Copy this template at the end of an alignment run.

---

## ✅ {{ path }} 对齐报告

### 是否生成成功
**成功** / **失败**。{{ n }} 句巴利 1:1 对齐输出。本轮共立即修复 {{ k }} 处自引入笔误后通过全部 11 项验收。

### 输出文件 & 行数
- 文件：`jsonl/{{ path }}.jsonl`，**{{ n }} 行**（{{ bytes }} B）
- 源 txt 路径：`chunk/{{ path }}.txt`（如果文件名不同步，注明实际路径，例如 `chunk/17.txt` 对应 `17_2.jsonl`）
- 内容：{{ one-line content summary — 经文结构 + 关键主题 }}

### 验证结果（全部通过）

| # | 检查项 | 结果 | 数据 |
|---|---|---|---|
| 1 | JSONL 合法 | ✅ / ❌ | {{ 0 errors }} |
| 2 | 行数与 chunk 一致 | ✅ / ❌ | out={{ n }}, in={{ n_in }} |
| 3 | 每行字段 = `{id, chinese}` | ✅ / ❌ | 0 extra-key |
| 4 | 所有 chinese 字符串、无 null | ✅ / ❌ | nulls=0, empty={{ k_empty }} |
| 5 | ID 顺序与输入一致 | ✅ / ❌ | True |
| 6 | `[[anchors]]`：{{ src }} = {{ out }} | ✅ / ❌ | 完全一致 |
| 7 | `{{note\|}}`：{{ src }} = {{ out }} | ✅ / ❌ | 完全一致 |
| 8 | 字符级 vs 源 txt | ✅ / ❌ | {{ chars }} = {{ chars }}，0 diff |
| 9 | 中文字符之间无半角 `:` `,` `;` | ✅ / ❌ | 0 |
| 10 | 抽查全部通过 | ✅ / ❌ | 见下 |
| 11 | git status 仅 `jsonl/{{ path_root }}/` untracked | ✅ / ❌ | 单一untracked |

**关于 Empty={{ k }}**：（如果 k>0）说明哪些 ID 对应源汉文缺译，已用 `""`。

### 写入过程修复

**{{ k }} 处自引入笔误**已立即修复：

| # | ID | 现象 | 修复 |
|---|---|---|---|
| 1 | `94-N-A-B` | 半角 `,` / 漏 `(NNN)` / 跨段引号错位 / 其他 | → 全角 `，` / 补编号 / 修正引号 |

修复后字符级 diff = 0。

### 抽查结论

- **段落标题**全部正确（列出每个标题及其 ID）
- **重复公式**（如 "陛下！在這裡，請你在生命上..." 出现 N 次）顺序正确
- **偈颂结构**（para X-Y 共 N 行）独立成行
- **跨段引号嵌套**（`「」`/`『』` 层级）正确
- **{{note|}}**（{{ N }} 处）锚点完整保留
- **{{ k }} 条随机抽查**位置全部正确

### 源文本风险 / 人工复核建议

| # | 类型 | ID | 现象 |
|---|---|---|---|
| 1 | **锚点 key 与内容不符** | `94-N-A-B` | source 用 anchor `xxx#yyy`，但 Pali 实际词是 zzz。源译者笔误，已按源原样保留 |
| 2 | **跨段引号不平衡** | `94-N-A-B` | 末尾应为 `』』` 但源用 `」』`。源笔误，已按源 |
| 3 | **源汉文 vs Pali 句序倒置** | `94-N-A-B` ↔ `94-N-C-D` | Pali 顺序为 A then B，源汉文译为 B then A。已按 ID 顺序切分，语义反向 |
| 4 | **源 Pali 词未译** | `94-N-A-B` | Pali 含 "bhante"（大德），源汉文略去 |
| 5 | **段落编号 (NNN) 位置** | `94-N-A-B` | (NNN) 末尾紧贴 ID 末段，无误 |
| 6 | **其他笔误** | `94-N-A-B` | 比如 "為了為了" 重复、"。" vs "，" 不一致等。已按源 |

### 当前 changed files

```
?? jsonl/{{ path_root }}/                  ← untracked
   jsonl/{{ path_root }}/(已验收文件列表)  (未触碰)
   jsonl/{{ path }}.jsonl   {{ HH:MM }}, {{ bytes }} B  (本次新增)
```
仓库其他文件 100% 未触碰，未 commit、未 push、未删除。

### 整体进度

**{{ k }}/{{ total }} 已完成（{{ pct }}%），{{ remain }} 篇待处理**（列出待处理文件）。

请确认是否继续 `{{ next_path }}.jsonl`。
