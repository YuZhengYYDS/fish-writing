# 逐条核验引用

核对两件事。先找到与书目完全对应的作品，再查原文能否支持稿件中每一个引用位置的论断。一次查到 DOI 只能解决前一项的一部分。

## 默认使用自动核查

在 [Antigravity 与 Codex 自动协作](automation.md) 中运行 `auto.py audit`，自动建表、并行盲查、扫描和汇总。以下建表命令、提示词及手工录入流程只用于单独操作或复核。请勿在同一轮重复建表。

## 锁定本轮范围

在论文根目录运行。`SKILL` 指向包含 `SKILL.md` 的目录。先完整编译，关闭 `\includeonly`，把主文、附录和补充材料都纳入。检查日志中的未定义引用、重复键和缺失条目。用实际的编译输出路径替换下面的文件名。

```sh
python3 "$SKILL/scripts/citations.py" prepare audit/round1 \
  --aux main.aux --bbl main.bbl --bib refs.bib --source main.tex
```

- 所有文件参数都可重复。每个独立编译的文档都要纳入。为章节追加 `--source`。脚本只记录 `--bib` 与 `--source` 文件的哈希，不会把库中闲置条目当成正文引用。
- `.aux` 提供请求的键，脚本跟随同一输出目录树内的 `\@input`。`.bbl` 提供书目键。两者同时提供时，脚本会报告 `.aux` 已引用但 `.bbl` 缺失的键。`.bbl` 多出的条目也要查。`\nocite{*}` 需要 `.bbl`。仅有 `.bbl` 时另查丢失引用，仅有 `.aux` 时另查印出的额外条目。
- 脚本识别常见 UTF-8 BibTeX 与 biblatex 构建记录，如 `\citation`、`\bibcite`、`\abx@aux@cite`、`\bibitem` 和 `\entry`。它不展开任意 TeX 宏。逐页核对 PDF 末尾、正文和 `keys.txt`。自定义格式、键别名或重名异文献需单独核对，必要时分卷建表。覆盖范围不清时保留未完成状态。
- 新目录包含 `manifest.json`、`keys.txt` 和三份空白 TSV。已有目录不会被覆盖。审查材料只保存在本地，避免把审稿内容提交到公开仓库。

## 两个互不可见的审查任务

将同一清单、书目信息和各处必要的引文上下文分别提供给 Gemini 和 ChatGPT。各用全新会话，只给对应的空表 `gemini.tsv` 或 `gpt.tsv`。不要让任何一方看到另一方的结论或扫描报告。外发未公开内容要符合用户授权和保密约定。没有可用模型或不能外发时，保留该表为 `pending`，交付可单独使用的任务单，不得让同一模型冒充另一方。

两份任务都可以直接采用下文。

> 请按清单逐键独立核验，保持 TSV 表头和键不变。查出版社、会议论文集、DOI 登记页或正式预印本记录，核对题名、作者顺序、年份、刊会、卷页、标识符、版本和撤稿信息。打开原文，对照每个引用点的主张、条件和数值，写明匹配或冲突的页码、节号、表号。记录查询日期和可复查来源。只核到摘要、查不到全文或不能确定版本时，标明限制并保留待查。逐键返回完整表格，不改稿件。

| TSV 列 | 填写约定 |
| --- | --- |
| `key` | 保留原始引用键，区分大小写，每键一行。 |
| `status` | 两项均核实填 `verified`。其余可填 `pending`、`not_found`、`mismatch`、`unsupported`、`retracted` 或 `uncertain`。 |
| `work_id` | 统一用小写 `doi:` 加小写 DOI。没有 DOI 时用 `arxiv:` 加对应版本号完整的标识符，或用出版方稳定链接。 |
| `evidence` | 填实际打开的原始来源链接，必要时附本地原文路径。 |
| `notes` | 填模型、查询日期、核实的元数据、各引用位置与原文证据位置，写明尚未解决的问题。 |

## 独立运行开源扫描

从 [Hallucinator 发布页](https://github.com/gianlucasb/hallucinator/releases) 选择适合平台的 `hallucinator-cli`。按[上游使用说明](https://github.com/gianlucasb/hallucinator/blob/main/docs/user-guide/getting-started.md)检查提取覆盖。优先用 `.bib` 提取元数据，再按 `.aux` 和 `.bbl` 生成的 `keys.txt` 核对实际覆盖。

```sh
hallucinator-cli --version
hallucinator-cli check --help
hallucinator-cli check --dry-run refs.bib
```

`--dry-run` 只测试提取。逐条看题名、作者和跳过原因，不能只比总数。若缺少 `.bib`，可尝试 `.bbl` 或在本地读取 PDF。排版后的书目有时会丢失题名。出现 `no title` 时，回到原始条目补足信息，换输入再测。

正式检查会向外部数据库查询书目信息。仅在**整个库**都可外发时照用下面的 `refs.bib`。否则将其换为只含已获授权条目的临时 `.bib`，保留原键和所需的交叉引用。未获授权的键保留待查。启用某一个离线库不能保证全程离线。每轮保留原始报告，避免复用同名文件。

```sh
hallucinator-cli check -o audit/round1/hallucinator.txt refs.bib
```

若本机 `check --help` 列出 [`--json`](https://github.com/gianlucasb/hallucinator/blob/main/hallucinator-rs/crates/hallucinator-cli/src/main.rs)，可在正式检查命令中加入 `--json audit/round1/details.json` 保存逐条结果。多份书目可分别运行并把各份原始输出连同文件名汇总到 `hallucinator.txt`。

排除库中未使用的条目，按题名和作者对回清单中的每个键，**人工**填写 `scan.tsv`。`work_id` 写对应作品标识，`evidence` 指向原始报告位置，`notes` 记工具版本、日期、原判与处理。仅有汇总数时查逐条输出，切勿按顺序猜键或批量填通过。

按[项目说明](https://github.com/gianlucasb/hallucinator#understanding-results)，未命中、作者不符、弱匹配、短标题跳过和超时都需复核。实际命中并核对一致填 `verified`。确有扫描记录且已借原始来源排除误报或补查跳过项，才可在扫描表填 `resolved`，同时保留原判、解释和证据链接。漏提取要换输入重扫，不能靠改状态补齐。

## 汇合与交付

```sh
python3 "$SKILL/scripts/citations.py" check audit/round1
```

脚本离线核对三表覆盖、状态、必填项、作品标识与可识别的证据位置冲突、原始报告存在性和输入文件哈希。退出码 `0` 表示表格检查通过，`1` 表示有待处理项目，`2` 表示输入或格式错误。仍需逐行比较两份证据、查阅原报告，并复核相同标识下的内容分歧。脚本无法鉴别证据真实性和审查者身份。

返回总键数、两方各自核实数、扫描命中及跳过数、待核键和具体原因。分歧回到原文裁定。需改文时按绿字审阅流程走，保留旧轮，重新编译后在新目录复查。只有所有待核项解决且三路均有真实记录，才能报告本轮完成。
