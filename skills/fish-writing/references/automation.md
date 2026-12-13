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
- 模型收到所选文件的**全文**，包括 LaTeX 注释。审稿还发送指南、论证图、关注点及往返意见。引用核查只共享源文件、指定书目、可选原文和当前批次引用键。`.aux` 与 `.bbl` 只在本地提取清单。
- 每份指定的 `.bib` 整库都会发给两边，核查时也会由 Hallucinator 查询外部数据库。若只允许发送部分条目，先在私有目录导出对应条目和依赖。`--no-scan` 只关闭扫描器，两边依然收到指定书目并可能查询公有来源。
- 在任一命令末尾加 `--dry-run` 可离线查看输入范围。每次选择全新的结果目录。结果包含原文片段和模型意见，默认创建目录级 `.gitignore`，仍应避免发布。模型服务和 CLI 可能保留会话记录。

## 自动往返审稿

```sh
python3 "$SKILL/scripts/auto.py" review audit/review-01 \
  --source main.tex --bib refs.bib --rounds 2 \
  --focus "核对表 1 与结论中的差值，检查术语与前后衔接"
```

默认读取 `WRITING_GUIDE.md` 和 `PAPER_MAP.md`，可用 `--guide` 与 `--map` 调整位置。`--bib` 在审稿时可省略。每轮先由 Gemini 对同一份稿件和上一轮修订提案提出意见，再由 GPT 结合意见生成累计修订方案。默认两轮，可选一至五轮。两轮即四次模型请求。各轮对应 `round-01-gemini.md`、`round-01-gpt.md` 等文件，最终方案见 `REPORT.md`。最后一次 GPT 新增的建议尚未再经复核。

**原稿保持只读。** 若用户同时要求改稿，收到任务的助手核实提案后，在指定范围内标绿写入、重新编译、对照 Git 差异，再按[审稿流程](review.md)交给作者确认。检查报告里的命令、链接与改动依据，勿直接执行模型输出。审稿脚本读取文本，版面仍按[本地 PDF 流程](local-latex.md)复核。

## 独立核查引用

先重新编译完整稿件，再执行以下命令。不要事先在同一目录运行 `citations.py prepare`，自动流程已包含这一步。

```sh
python3 "$SKILL/scripts/auto.py" audit audit/refs-01 \
  --source main.tex --bib refs.bib --aux main.aux --bbl main.bbl
```

- 每批默认五个键。Gemini 和 GPT 在不同临时目录并行启动新进程，使用相同提示和材料，互相看不到结论。每批发送一次完整材料给每方。核查 26 条引用默认需要 12 次模型请求，另有书目扫描。大稿件按实际上下文限制拆分，`--batch-size` 只调整键数。
- 两边完成后，Hallucinator 用本轮开始时的书目快照扫描。只自动匹配书目和扫描结果中均唯一的 DOI。缺少 DOI、映射不清、原文没有支持或扫描异常时保留待查，不自动裁定误报。
- 先看 `REPORT.md`，再查看 `gemini.tsv`、`gpt.tsv`、`scan.tsv`、`model-responses/` 和扫描原始记录。自动检查作品标识，标出可识别的原文节号或页码冲突。页码体系可能不同，回到同一版本的原文裁定。报告通过仍需检查每处论断的证据。
- 若模型只有摘要，运行者应主动查找可用的原始论文，提取必要段落、页码和来源链接至私有 `.txt` 或 `.md`。在新目录重跑时追加 `--evidence 原文摘录.txt`，可重复。两边只收原文，不包含上次审查结论。无法取得原文时保留 `pending`，不要用模型记忆补全。
- 没有提供原文时，若该批没有观察到完成的检索事件，程序会将声称已核实的记录降为待查。这个信号只能说明该批发生过检索。程序无法证明每条文献都被打开，也不能代替原文。详见[证据标准和异常处理](citations.md)。

## 运行和故障处理

使用 [Antigravity 非交互模式](https://antigravity.google/docs/cli/headless/) 和 [Codex 非交互模式](https://developers.openai.com/codex/noninteractive/)。材料走标准输入。每次请求都从空的临时目录启动。Antigravity 开启沙箱并限制文件、命令和 MCP 工具。Codex 使用临时只读会话，关闭 shell 和插件。核查时启用公开检索。脚本不修改全局审批策略。

默认选择 `agy models` 列出的首个带数字版本号的 Gemini 型号和 Codex 默认模型。用 `--gemini-model` 和 `--gpt-model` 指定实际可用的型号。单次调用默认超时 600 秒，可用 `--timeout` 调整。实测版本为 Antigravity CLI 1.5.30、Codex CLI 0.177.4 和 Hallucinator CLI 0.2.4。

退出码 0 表示审稿流程完成或核查记录符合要求。1 表示核查仍有待处理项，或 `doctor` 发现依赖问题。2 表示输入、模型调用或版本检查出错。审稿中断时保留先前输出。引用核查一方失败时保留另一方结果。稿件中途变化会标记报告过期。排除问题后换新目录重跑，不要将旧记录合并到新版本。
