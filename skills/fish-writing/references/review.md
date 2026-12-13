# 一轮审稿怎样交接

## 锁定版本

先读论文的 `WRITING_GUIDE.md` 和 `PAPER_MAP.md`。确认分工、当前版本、要改的文件与段落。用同一份 PDF 和对应源文件审阅。两边可以同时分析不同问题，同一时间每个文件只交给一个写入者。不要把未经允许的私稿上传给外部模型。

```sh
git status --short
git rev-parse HEAD
git diff --cached
git diff
```

以作者确认的提交为基线。如果当前工作区已有编辑，另存受影响文件的本地副本，记录原有差异，保留暂存状态。没有提交时也可以用 `git diff --no-index -- 旧文件 新文件` 比对私有快照，退出码 1 表示有差异。不要为了制造干净基线清空或提交作者的改动。

## 单轮提示词

**写入者，可以是 GPT 或 Gemini**

> 阅读指南和论证图。只在指定段落写入。指出本轮要解决的读者疑问，核实每条证据。保留正确黑字。新增与改写处标绿，删除另列。编译后交付变更理由、PDF 页码、源文件行号、Git 差异和待审编号。不要自行接受改动。

**复核者，用另一模型**

> 请只读检查同一版 PDF、源文件差异、写作规范和论证图。每条意见给出文件与行号、PDF 页码、具体问题、证据和最小建议。检查术语、图注、引用、前后照应、未标绿新增和误改黑字。区分事实错误与可选润色。不要回写文件，也不要批准任何绿字。

收到意见后回到源文件核实。仅合并有证据且符合范围的修改，说明保留或拒绝意见的理由。新一轮替换旧版本信息，交接时记录「基线提交、当前文件和编号、待审 PDF、未决问题、下一位写入者」。若只使用聊天界面，将已获授权的片段与上述任务单交给另一模型。引用终审另开两个独立会话，详见[核验协议](citations.md)。

## 让颜色与差异互相补全

- 正文用 `\green{We average the scores.}`。保留黑字前缀时只标新增部分。图注可写 `\caption{\green{Mean score across five runs.}}`。标注引用可写 `\green{Prior work defines this score~\cite{key}.}`。示例中的数字须换为稿件实际记录。
- 逐段标注。保持 `\label`、环境边界、表格分隔符和对齐符号在外。公式可用 `\[\green{a=b}\]`，表格逐格处理。避免跨段、嵌套或改写宏定义。用 `\green{\textbf{term}}`，带作用域的声明要保留独立分组，如 `\green{{\bfseries term}}`。
- 记录黑字纠错的原文、问题类型、依据与替换文案。删除无法在新 PDF 中显色，单列删除内容和原因。图像替换、参考文献库、样式和宏也逐项复核。

```sh
BASE=HEAD  # 换成约定基线
git status --short
git diff --check "$BASE" -- .
git diff "$BASE" -- .
git ls-files --others --exclude-standard -- .
python3 "$SKILL/scripts/review.py" --base "$BASE"
python3 "$SKILL/scripts/green.py" list main.tex fish-review.tex
```

新文件不会自动出现在常规 `git diff` 中，逐个打开。补上实际参与编译的所有章节与附录路径。检查被 Git 忽略但参与构建的文件。跨周修订用固定提交号，避免 `HEAD` 移动造成漏查。

`review.py` 将当前目录下已跟踪和未忽略的新增 `.tex` 文件与基线比较。它先从两侧移除绿字、空行和行尾空白，再显示剩余差异，能发现工作区中漏标、删除和旧文被替换的痕迹。行号属于过滤后的文本。宏、结构与批准去绿也可能触发。退出码 0 表示未发现此类差异，1 表示需复查，2 表示不能完成。另用 `git diff --cached` 比对暂存区，结合完整 diff 检查分段与空白。

## 作者确认后按编号去绿

例子中作者只批准本轮表注。核对编号、文字和文件版本后，先看补丁。

```sh
python3 "$SKILL/scripts/green.py" list main.tex
# 把示例值换为刚才输出中对应表注的编号
ID='0123456789abcdef-2'
python3 "$SKILL/scripts/green.py" accept main.tex --id "$ID"
# 确认该版本已获作者批准且补丁只移除了目标包裹后执行
python3 "$SKILL/scripts/green.py" accept main.tex --id "$ID" --apply
python3 "$SKILL/scripts/green.py" check main.tex fish-review.tex
```

同一文件可在一次命令中重复 `--id`。编号由文件绝对路径、文件内容和顺序生成，任何修改后都要重新列出。跨机交接通过版本、原文和上下文定位，不能沿用另一台机器的编号。对于拒绝项，按作者意见还原被替换的原文或删除本轮新增，避免把拒绝项转成黑字。

`check` 的退出码为 0 时没有检出的待审标记，1 时仍有待审项，2 时读取或解析失败。脚本只处理普通 UTF-8 LaTeX 中的精确 `\green{...}`。遇到特殊字符类别、动态宏、复杂逐字环境或不平衡括号时，回到源码和 PDF 人工确认。最后重编译，对比去绿前后的内容、链接、公式、分页与完整差异。确认所有新增都已经审阅后，方可按投稿模板需要清理闲置宏。
