# Antigravity 与 Codex 自动协作

从 Antigravity 输入 `/fish-writing`，或在 Codex 输入 `$fish-writing`。由收到任务的助手在论文根目录执行下面的命令。`SKILL` 指向加载的技能目录。用户只需指定目的、论文和范围，无须复制模型回复或填写交接表。

## 首次准备

使用 [Google 官方 Antigravity CLI](https://antigravity.google/docs/getting-started/?tab=cli) 的 `agy` 和 [Codex CLI](https://developers.openai.com/codex/cli/) 的 `codex`。引用扫描另用 [Hallucinator CLI](https://github.com/gianlucasb/hallucinator/releases)。桌面端和 CLI 可使用[同一个全局技能目录](https://antigravity.google/docs/skills/)。已登录时不必重复授权。

```sh
SKILL="$HOME/.gemini/config/skills/fish-writing"
python3 "$SKILL/scripts/auto.py" doctor
```

`doctor` 检查程序版本和登录状态。缺少扫描器不影响 `review`。需要登录时分别使用 `agy login` 或 `codex login`，由账户持有人完成授权。找不到程序时先检查 PATH。脚本也查找 `~/.local/bin`、macOS ChatGPT 附带的 Codex 和 Windows 的用户级 Antigravity CLI。

## 确定可发送范围

从用户指定的论文和任务中选择相关文件。检查未公开材料的分享权限，去掉无关评论、作者信息和未授权书目。只发起用户要求的外部协作。已明确要求两边审阅指定稿件时，不要逐轮索要确认。单模型编辑、查看差异和去绿无需调用双模型。

- `--source` 只接受明确列出的 UTF-8 `.tex`，不自动展开 `\input`。运行者从主文件和编译记录识别章节，重复添加 `--source`。补充材料和独立编译的附录也要纳入核查。
- 审稿发送选定文件的全文，包括注释、书目、指南和论证图。引用核查按批选取材料，两方各自收到相同正文片段、书目、当前批次引用键、行号和全部指定的原文摘录。`.aux` 与 `.bbl` 仅在本地提取清单。
- 遇到不明确的语法会保留更完整的输入。只选取允许提供给两方的文件，必要时提前移除不相关的注释或私有书目。Hallucinator 会查询外部数据库。`--no-scan` 只关闭扫描器，两方仍会查询公开来源。
- 在命令末尾加 `--dry-run` 可离线预览。核查模式还显示批次数、模型请求数、两方提示文本总字节数和最大单次请求。字节数不能直接换算成费用。每次使用新目录。本地结果含原文片段和模型意见，默认创建目录级 `.gitignore`。模型服务和 CLI 可能保留会话记录。

## 自动往返审稿

```sh
python3 "$SKILL/scripts/auto.py" review audit/review-01 --until-clear \
  --source main.tex --bib refs.bib --rounds 2 \
  --focus "核对表 1 与结论中的差值，检查术语与前后衔接"
```

默认读取 `WRITING_GUIDE.md` 和 `PAPER_MAP.md`，可用 `--guide` 与 `--map` 调整位置。`--bib` 在审稿时可省略。每轮先由 Gemini 对同一份稿件和上一轮修订提案提出意见，再由 GPT 结合意见生成累计修订方案。默认两轮，可选一至五轮。完整两轮即四次请求。`--until-clear` 将轮数作为上限，只有双方在同一轮分别确认无修改、分歧或待查项时才停止。保留上一轮有效的累计提案。省略此选项则跑满指定轮数。各轮对应 `round-01-gemini.md`、`round-01-gpt.md` 等文件，最终方案见 `REPORT.md`。报告按源文件逐字匹配提案中的原文短引。核对缺失、重复或无法定位的短引。最后一次 GPT 新增的建议尚未再经复核。

**原稿保持只读。** 若用户同时要求改稿，收到任务的助手核实提案后，在指定范围内标绿写入、重新编译、对照 Git 差异，再按[审稿流程](review.md)交给作者确认。检查报告里的命令、链接与改动依据，勿直接执行模型输出。审稿脚本读取文本，版面仍按[本地 PDF 流程](local-latex.md)复核。

## 独立核查引用

先重新编译完整稿件，再执行以下命令。不要事先在同一目录运行 `citations.py prepare`，自动流程已包含这一步。

```sh
python3 "$SKILL/scripts/auto.py" audit audit/refs-01 \
  --source main.tex --bib refs.bib --aux main.aux --bbl main.bbl
```

- **三路并行。** 每批默认五个键。Gemini 和 GPT 分别依次处理自己的批次。每次请求都使用独立进程和临时目录，双方看不到对方的结论或扫描报告。Hallucinator 同时处理本轮快照。26 条引用默认需要 12 次模型请求，另有书目扫描。用 `--batch-size` 调整每次核查的键数。
- **上下文。** 多批核查发送本批所有引用位置的段落、相邻段落、标题及对应书目，保留重复出现的引用和书目依赖。只有一批时保留正文全文。遇到动态引文、缺少定位等情况会退回全文。书目无法可靠拆分时保留整库。涉及跨章节推理或需要完整语境时，追加 `--full-context`，每批发送所有指定材料，扫描器也查整库。
- **先核对输入。** 正文有编译清单中缺少的显式引用键时，重新完整编译并补齐 `.aux` 和 `.bbl`。同一引用键出现多条书目时先消除歧义。没有直接正文定位的条目（如单独使用 `\nocite`）需要单独复查。若宏可能隐藏其他引用位置，即使已找到一处直接引用，受影响的条目仍会保留待核。
- **逐键核对。** 模型需在说明中覆盖每一处 `文件:行号`。有明确 DOI 时要与书目吻合。每条证据 URL 要能对应本方工具返回的链接或所附原文中的 URL、DOI。同一来源链接被用于不同作品标识时，所有相关项均保留待核。工具未提供可追溯 URL、只看到摘要、缺 DOI 映射、扫描异常或证据不足时，保留待查。
- **处理分歧。** 先看 `REPORT.md` 和待核原因，再查 `gemini.tsv`、`gpt.tsv`、`scan.tsv`、`model-responses/` 与原始扫描记录。程序比较可识别的章节层级和页码范围。位置不同可能源自分页体系，回到同一版本原文裁定。链接与位置一致也不能自动证明论断正确。
- 若只查到摘要，主动找到授权范围内的原始论文。在私有 `.txt` 或 `.md` 里标明原文 URL 或 DOI、必要段落和页码，新目录重跑时追加 `--evidence 原文摘录.txt`，可重复。给双方的材料只含原文，不含之前的核查意见。证据要求详见[引用核验](citations.md)。

## 运行和故障处理

使用 [Antigravity 非交互模式](https://antigravity.google/docs/cli/headless/) 和 [Codex 非交互模式](https://developers.openai.com/codex/noninteractive/)。材料走标准输入。每次请求都从空的临时目录启动。Antigravity 开启沙箱并限制文件、命令和 MCP 工具。Codex 使用临时只读会话，关闭 shell 和插件。核查时启用公开检索。脚本不修改全局审批策略。

默认选择 `agy models` 列出的首个带数字版本号的 Gemini 型号和 Codex 默认模型。用 `--gemini-model` 和 `--gpt-model` 指定实际可用的型号。单次调用默认超时 600 秒，可用 `--timeout` 调整。实测版本为 Antigravity CLI 1.5.30、Codex CLI 0.177.4 和 Hallucinator CLI 0.2.4。

退出码 0 表示审稿流程完成或核查记录符合要求。1 表示核查仍有待处理项，或 `doctor` 发现依赖问题。2 表示输入、模型调用或版本检查出错。审稿中断时保留先前输出。引用核查一方失败时保留另一方结果。稿件中途变化会标记报告过期。排除问题后换新目录重跑，不要将旧记录合并到新版本。
