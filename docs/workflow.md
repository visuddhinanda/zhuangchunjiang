# 全项目流程记录（讨论依据）

- 基线：提交 `a4ca848`，记录于 2026-12-02。之后若代码有变，先看 `git diff a4ca848 -- src .claude align.sh`，只需补读变动部分并更新本文。
- 范围：`src/`、`.claude/`、`align.sh`、README、CLAUDE.md、配置模板已全部读过。`config.toml` 只看了键名。
- 标记：**[实测]** 运行或查数据确认过；**[读码]** 由代码推断，未运行；**[未明]** 原因未查明。
- 工作计划表见 [plan.md](plan.md)。
- 本文描述现状，不是规范；规范以 `CLAUDE.md` 为准。第 12 节为待讨论建议，尚未决定。

## 1. 总图

```
网站 ─-dl→ html/<书>/*.html + meta.json
              │           └─ html/note ─-g→ notes.csv ─(无脚本)→ jsonl/glossary.csv
              ├─-sp(查 pali_texts)→ html/<书>/para_map.jsonl
              └─-ex(查 pali_sentences + glossary)→ chunk/<书>/{*.txt, *.jsonl, para_map.jsonl}
                                  │ 手工切段（无代码）
      ┌───────────────────────────┴──────────────────────┐
  旧路线 -a                                          新路线 /align
  Python 调 LLM，查库                                Claude Code 写 align/
  直接写 jsonl/ + md + _summary.csv                      │ -m
  残差手工改                                      jsonl/ + md + _merge_summary.csv
                                                        │ /align-fix（改 align/，重跑 -m）
      └───────────────────────────┬──────────────────────┘
                      -sc 统计句末字符；手工 cp 到 clove
```

原计划是手工逐步运行脚本、手工处理残差；现在考虑改为 agent 自动流程。

## 2. 数据格式

| 路径 | 内容 |
|---|---|
| `html/<书>/meta.json` | corpus、book_id、章范围、n_digits、段范围 |
| `html/<书>/para_map.jsonl` | `{html, para_start, para_end}` |
| `chunk/<书>/para_map.jsonl` | `{text, para_start, para_end}`，行序即 `-a/-m` 的处理顺序 |
| `chunk/<书>/*.txt` | 汉译，含 `[[巴利词#汉词]]`、`{{note\|trigger=…\|text=…}}` |
| `chunk/<书>/*.jsonl` | `{id, content}`，content 为巴利文 |
| `align/<书>/*.jsonl` | `{id, content}`，content 为汉文 |
| `jsonl/<书>/*.jsonl` | `{id, original, content}` |

id = `book-paragraph-word_begin-word_end`。数据库 PostgreSQL，用 `pali_texts`（段）和 `pali_sentences`（句）两表。

## 3. 入口与配置

`src/dahlia/__main__.py` → `__init__.py:main()`；`pyproject.toml` 另注册命令 `dahlia`。依赖环境在 `tmp/python3/bin/python`。

- 参数：`-c` 配置、`-s/-e` 起止、`-dl -sp -sc -a -m -ex -g`、`-d` 调试、`-v` 版本。
- 读 `config.toml` → `open_db()` 建引擎（不立即连库）→ `llm_align.init(config["llm"])` → 按 dl → sp → sc → a → m → ex → g 固定顺序执行。
- `config.toml` 有 `postgresql`、`llm`、`llm1`、`llm2`；代码只读 `llm`。
- [读码] `-ex`、`-g` 排在 `-a`、`-m` 之后，与业务顺序相反。
- [读码] `-s/-e` 含义不一：`-dl` 章号；`-sp/-ex` 文件名数字；`-a/-m` 为 para_map 行序。
- [读码] `-m` 也要求 postgresql 与 llm 配置存在。
- [读码] `requests` 未列入依赖；`mysql-connector-python`、`langchain` 列入但未用。

## 4. 准备阶段

### 4.1 下载 `-dl`：`download/__init__.py`
- `CORPUS_CONFIG`（dn、mn、sn、an、milinda、nidesa、suttanipata、khuddakapatha、patisambhidamagga、note）：网址模板、book_id、补零位数。
- `format_chapter_num()`、`build_url()`、`get_filename()`：编号、网址、文件名。
- `fetch_page()`：30 秒超时，UTF-8，每页停 1 秒。`save_html()` 保存。
- `write_meta()`：写 `meta.json`。`launch()`：逐章下载，失败记录后继续，最后写 meta；有失败则退出码 1。
- `parse_args()`：旧脚本遗留，未用。
- [读码] 必须给 `-s/-e`；patisambhidamagga 的 `end: 30` 未被读取。
- [实测] dn、dn3、mn、sn、note 无 `meta.json`，只有旧 `meta.toml`，故 `-sp`/`-ex` 会退出。
- [读码] 配置无 dn1/dn2/dn3；每书只有一个 book_id，多卷书（mn、sn、an）不支持；an 与 sn 同为 167。

### 4.2 术语表 `-g`：`glossary/__init__.py`
- `extract_fields()`：依次用 A（南傳作）、C（另譯）、B（无另译）正则取 pali_word、meaning、meaning2。
- `parse_html_file()`：按 `<div id=divN>` 拆条，缺字段记失败。
- `write_csv()`（带 BOM）、`write_jsonl()`、`write_report()`、`launch()`：写 `html/note/notes.csv|jsonl`、`report.md`。
- [实测] `jsonl/glossary.csv` 多 `redirect_from` 列且无 BOM，从 notes.csv 到它没有脚本。
- [读码] `-ex` 按 utf-8 读，notes.csv 直接改名会因 BOM 读不到 `id`，全表失效。

### 4.3 段落映射 `-sp`：`scan_paragraphs/__init__.py`
- `DivExtractor`、`extract_pali()`：取 `#east`。`strip_whitespace()`、`normalize_for_head()`：归一化。
- `load_one_row()`：查 `pali_texts` 一段。
- `match_pali_texts()`：比对开头最多 30 字，再逐段累加长度逼近网页长度，在少一段/当前/多一段中取最近。
- `launch()`：断点续扫，从最大 para_end+1 开始，追加写 `html/<书>/para_map.jsonl`；开头不符退出，`#east` 为空跳过。
- [实测] 只读试跑：网站经题带前缀（如 `DN.2/(2)`），与库的 `2.` 不符，dn、mn、sn 从第 2 页起开头验证失败；khuddakapatha 全过，nidesa 37/39、suttanipata 59/73 直接通过。
- [读码] 只比长度不比正文；单独重扫前章时游标仍在末尾；匹配为空会报错。

### 4.4 提取 `-ex`：`extract/__init__.py`
- `load_glossary()`：id → 巴利词。`extract_local_notes()`：`<span id="noteN">`。
- `DivExtractor`、`extract_text()`：取 `#center`；`note(this,N)` → `[[巴利词#文字]]`（无条目保留文字）；`local(this,N)` → `{{note|…}}`（找不到保留文字并警告）。
- `load_para_map()`、`_load_pali_sentences()`、`_write_pali_jsonl()`：查句，写巴利 jsonl。
- `launch()`：转写 para_map（html → text），逐章写 txt 与巴利 jsonl。
- [读码] **会覆盖同名 chunk 文件和整个 chunk/para_map.jsonl，抹掉手工切段映射；`-s/-e` 不限制 para_map 的覆盖。**
- [实测] 未闭合的 `<br>` 或 `<a>` 会使深度计数偏移，把后面的巴利区读进汉文。本地 HTML 已把 `<br>` 换成换行所以没事，但网站现行页面用 `<br>`，重新下载后直接提取会混入巴利文。

### 4.5 手工切段（无代码）
切 txt、巴利 jsonl，并同步 para_map 段范围。无校验。

## 5. 旧对齐 `-a`

`align/llm_align.py`：
- `init()`、`LlmUsage`；`SYSTEM_PROMPT` 与 `_build_user_prompt()`：要求返回 `{seq, chinese}`，缺译 `null`；未提 `{{note}}`。
- `_stream_chat()`：流式，120 秒超时，不重试；`_try_parse_jsonl_line()`：去围栏，只收含 seq 的 JSON。
- `llm_split()`：按 seq 排回，缺号补 None，重复 seq 取后者。

`align/__init__.py`：
- `load_para_map()`、`load_pali_sentences()`；`normalize_for_diff()`、`DiffHunk`、`compute_diff()`：去空白逐字比对。
- `apply_auto_corrections()`：只修 replace 且两侧均 < 4 字。
- `write_report()`、`load_summary_csv()`、`write_summary_csv()`；`ChapterResult`、`process_chapter()`：读 txt → 查句 → LLM → 比对 → 自动修 → 再比对 → 报告。
- `launch()`：逐文件写 `jsonl/`，失败跳过，回填 meta 段范围。
- [读码] 整文件一次发送，无补跑；每次覆盖 jsonl，无增量；局部重跑会把 meta 段范围改成局部值。

## 6. 新对齐（Claude Code）

- `align.sh`：对 `chunk/<书>/*.jsonl` 逐个 `claude --print "/align …"`。[读码] 会把 para_map 也当文件，已有结果也重跑。
- `/align`：读巴利 jsonl 与 txt，写 `align/`，缺译 `""`。
- `/align-pipeline`：列文件 → 跳过"align 存在且残差 0" → 缺者 `/align` → `-m` → 最多 2 轮 `/align-fix` → 待人工清单。
- `/align-fix`：读 md 残差 → 用上下文定位 → 改 `align/` → 重跑该行 `-m`。
- `/validate-alignment`：跑 validate.py。
- `SKILL.md`：三步流程与约束；`settings.json`：改 .py 后自动 black。
- **现行**：`scripts/cut_align.py`（切点方案：Python 切片、Opus 只出切点、校验回切、另起检查；拒答/异常重试 4 次，检查失败记 `unreviewed` 不判失败；报告 `upload/report/<书>_<名>.json`）。整书用 `scripts/run_book.py <书> --jobs 4`：`-sp` → `-ex` → 并行对齐（跳过已有 align）→ 按 para_map 行号逐个 `-m`；日志 `upload/log/`。

## 7. 合并 `-m`：`merge/__init__.py`

- `load_para_map()`、`load_jsonl()`（坏行跳过）、`index_by_id()`（重复 id 取后者）。
- `normalize_for_diff()`、`DiffHunk`、`compute_diff()`、`apply_auto_corrections()`：与旧对齐基本重复。
- `MergeResult`、`process_file()`：以巴利句为准；缺 id 写 null，多余 id 只进报告；比对 → 自动修 → 再比对。
- `write_report()`、`load_summary_csv()`、`write_summary_csv()`、`launch()`。
- [读码] 自动修只写 jsonl，不回写 align；content 为 null 也算匹配；残差是差异块数，不看语义；txt 不存在时残差为空。
- [读码] **巴利 jsonl 存在而 align 缺失时，会用全 null 覆盖旧 jsonl。旧三本补出巴利 jsonl 后，须先建 align 再跑 `-m`。**（现在缺巴利 jsonl 会跳过）

## 8. 检查工具与知识文件

- `scan_content`（`-sc`）：`launch()` 统计 jsonl 句末字符。
- `inventory.py`：句数、段范围、大段统计。
- `validate.py`：实际 9 项（合法性、行数、字段、null、id 顺序、锚点数、注释数、字符一致、半角标点），文档写 11 项。**[实测] 读旧字段 `chinese`，对 dn2/14_1 误报 5 项失败。**
- `diff_char.py`、`spot_check.py`：同样读 `chinese` [读码]；diff_char 遇增删字会连续误报 [读码]。
- `rules.md`、`templates/report.md`：旧字段。`pitfalls.md`：12 类错误。
- `source_risks_dn2.md`：dn2 源文问题；"17_2 对应 17.txt"已过时（已改名 17_2.txt）。

## 9. 发布与其他

- 发布：手工 `cp -r ./jsonl/* ../clove/corpus/zhuangchunjiang`，会带上报告、CSV 和旧的未切分文件。
- `jsonl/meta.json`（来源、版权）、`output/milinda/aligned.jsonl`（5,970 行）：现有代码不读写。
- README 大部分为旧脚本说明，比例切分算法已不存在。

## 10. 各书状态 [实测，2026-12-02]

| 书 | 文件 | 句数（与库一致） | 字符一致 | 残差总数 | null 句 | chunk 巴利 jsonl | align |
|---|---|---|---|---|---|---|---|
| dn2 | 19 | 5,447 | 19/19 | 0 | 0 | 有 | 有 |
| dn1 | 18 | 4,064 | 6/18 | 105 | 11 | 无 | 无 |
| milinda | 36 | 5,970 | 13/36 | 324（缺 022） | 993 | 无 | 无 |
| patisambhidamagga | 42 | 10,221 | 14/42 | 101 | 93 | 无 | 无 |

- patisambhidamagga 另有 `01`–`04.jsonl`（5,729 句，2,120 null），chunk 无对应 txt，疑为旧未切分文件，未计入。
- 仅有 HTML：sn 1806、mn 152、suttanipata 73、nidesa 39、dn 34、dn3 11、khuddakapatha 9；note 10（术语）。
- 单文件最大：milinda/026 共 34,203 字；patisambhidamagga/05 共 758 句。
- "字符一致"只证明没丢字，不证明语义对得准；四本均未做语义验收。

- **2026-12-09**：第二批 18 部 5,065 文件、165,676 句全部对齐，字符一致 5,065/5,065；详见 plan.md 第 3 节。

## 11. 已知数据问题

1. **dn2**：`chunk/dn2/para_map.jsonl` 第 10 行 `16_5` 应为 `16_6`（585–662）。16_6 未进总表，报告是旧格式；内容字符一致。[实测]
2. **patisambhidamagga/10**：源 txt 末尾混入大段巴利文，所以残差 1、差 8,252 字；不是漏译。原因：源页 Ps10 有一个 `<a>` 未闭合，`-ex` 深度计数偏移而读进 `#east`。其他 chunk txt 未扫到连续 200 字以上的同类巴利文。[实测]
3. **milinda/019**：只对齐到第 55 句，573 句中 526 句 null，差 19,159 字；残差却只有 5。[实测]
4. **milinda/016**：残差 130，差 1,003 字。**022**：CSV 为空，报告是 grok-3 旧结果，4 句 null。[实测]
5. **dn1/13**：抽看的残差都是多加 `「`。[实测，只看了报告开头]
6. **dn2**：空句 8 条；长度比例异常 15 条（含部分空句），可作语义抽查起点。[实测]
7. 旧三本有 null，违反现行 `""` 规则。[实测]
8. 旧三本 jsonl 的 id 无重复、original 无空缺、段范围与 para_map 相符，可直接还原巴利 jsonl 而不跑 `-ex`。[实测]

## 12. 待讨论（Claude 的建议，用户尚未决定）

1. 对齐方式：agent 只输出切点（句 id → 汉文片段范围），脚本切原文，字符一致由程序保证。建议先拿 dn1/13 与现方式比较。
2. 旧三本已字符一致的 33 个文件：建议转入 align/ 保留，只做语义抽查。
3. 语义检查：建议可疑句全查，另随机抽 5%，由不看前次结论的 agent 做。
4. 运行位置：建议 Python 管流程与状态，LLM 只管切点和复核。
5. chunk 修改权限：建议 txt 只由用户批准后改，para_map 错误允许修。（`CLAUDE.md` 现禁止改 chunk 任何文件）

建议先定第 1、4 项，它们决定架构。

## 13. 决定记录

- 2026-12-02 用户确定目标：20 部书下载、对齐，译文与术语表上传 channel `19f53a65-81db-4b7d-8144-ac33f1217d34`，保留脚注，术语用 `[[词头#文字]]`。逐个完成，见 plan.md。
- 2026-12-02 已有句子覆盖；按 AI 模型签名；先做已对齐的，检查无误先上传；未下载的先下载并扫描缺陷；book 165 暂不上传。对齐方案见 plan.md 第 5 节，待用户看过。
- 2026-12-02 对齐用切点方案，模型 Opus（Sonnet 试过，错误较多）；上传固定 Opus 署名（脚本自取身份，不写共用凭据）；已上传部分的署名不改。
- 2026-12-03 Ps10 源 txt 末尾混入的巴利文经用户同意删去（汉文不动），已对齐上传。
- 2026-12-03 汉文尾段「參考：」「摘記：」「附註：」（译者研读笔记，巴利无对应）及日期行直接删掉，在提取脚本里处理。
- 2026-12-06 提取与映射改用共用解析器 `src/dahlia/htmltext.py`（只按 div 计深度；修 `<aonmouseover`；`<a>` 不配对不影响）。旧书 364 页回归：除删去的尾段外逐字相同；Ps10 旧解析器把两个术语并成一个（已上传版本的标记有误，汉字无误）。
- 2026-12-06 `-ex` 不再覆盖 chunk 下已有的 txt/jsonl/para_map；`-sp` 去网站经题前缀、开头比对忽略数字、用下一页开头校正终点、跨卷（download 配置 book_ids）。
- 2026-12-03 此后各书只对齐、不上传，全部做完再定；其余工作自主完成，难处理的跳过，最后统一报告。
- 2026-12-09 第二批对齐完成（约 $570）。待定：是否上传、待人工 99 句、Ps10 标记、3 个方括号词头、原有 4 条术语。
