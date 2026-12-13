# fish-writing

让 Gemini 和 ChatGPT / Codex 在同一份 LaTeX 稿件上协作。**新增内容标绿，作者逐处确认，正确的黑字保持原样。** PDF 展示阅读效果，Git 记录改写、删除和漏标，两个模型分别核查引用。

[安装](#安装) · [试写一轮](#试写一轮) · [接入已有论文](#接入已有论文) · [引用核验](#引用核验) · [技能入口](skills/fish-writing/SKILL.md)

<p align="center">
  <img src="docs/review.png" width="570" alt="示例论文局部。首段末句、表注和结论前两句为绿色。其余已确认文字为黑色。">
</p>

图中有三处待审。你可以说「只接受表 1 的表注，首段和结论先留着」。助手会预览对应补丁，移除这一处 `\green{...}`，重新编译并检查另两处依然为绿色。

## 安装

需要 Python 3.9+。建议在论文目录之外克隆技能仓库。

```sh
git clone https://github.com/YuZhengYYDS/fish-writing.git
cd fish-writing
python3 install.py
```

安装器只复制 [`skills/fish-writing`](skills/fish-writing) 到 `~/.agents/skills/fish-writing`，遇到同名目录会停止。这个位置可供 [Codex](https://developers.openai.com/codex/skills/) 和 [Gemini CLI](https://geminicli.com/docs/cli/skills/) 读取。如需自定义位置，可用 `python3 install.py --skills-dir ~/.codex/skills`。Windows 可用 `py -3` 替代 `python3`。在新会话中启用技能。

在 Codex 中输入 `$fish-writing` 和任务。在 Gemini CLI 中点名 `fish-writing`。只有网页聊天时，使用[写入和复核提示词](skills/fish-writing/references/review.md)交接相同版本的材料。技能不自动登录、启动其他模型或上传稿件。

## 试写一轮

在一个空闲目录中运行下面的命令。需要 Tectonic，或按[本地编译指南](skills/fish-writing/references/local-latex.md)换成项目使用的 `latexmk` 命令。以下示例采用 Bash 或 Zsh。

```sh
SKILL="$HOME/.agents/skills/fish-writing"
python3 "$SKILL/scripts/init.py" --demo fish-demo
cd fish-demo
tectonic --untrusted --synctex --keep-intermediates --keep-logs main.tex
python3 "$SKILL/scripts/green.py" list main.tex fish-review.tex
```

打开 `main.pdf`，在输出中找到包含 `RRF scores` 的表注编号。下面第一条命令只预览，第二条才写入。每个编号绑定当前文件和内容，文件改过就要重新列出。

```sh
ID='替换为表注编号'
python3 "$SKILL/scripts/green.py" accept main.tex --id "$ID"
python3 "$SKILL/scripts/green.py" accept main.tex --id "$ID" --apply
tectonic --untrusted --synctex --keep-intermediates --keep-logs main.tex
python3 "$SKILL/scripts/green.py" check main.tex fish-review.tex
```

此时还有两处待审，`check` 会返回 1。全部批准并去绿后返回 0。解析失败返回 2，需要回看源文件。

## 接入已有论文

在论文根目录运行 `python3 "$SKILL/scripts/init.py" .`。只会补齐下列缺失文件，保留已有内容。按稿件实际情况填好模板，在主文件导言区加载 `\input{fish-review}`。有兼容的 `\green` 宏时沿用原定义。

| 文件 | 写什么 |
| --- | --- |
| [WRITING_GUIDE.md](skills/fish-writing/assets/WRITING_GUIDE.md) | 只写术语表和写作风格。系统组件与实验条件统一命名。图注和参考文献格式归入风格。 |
| [PAPER_MAP.md](skills/fish-writing/assets/PAPER_MAP.md) | 把中心问题拆到章节和自然段，记录证据、衔接与前文承诺的兑现位置。[查看填好的示例](skills/fish-writing/assets/demo/PAPER_MAP.md) |
| [fish-review.tex](skills/fish-writing/assets/fish-review.tex) | 定义深绿色的 `\green{...}`，兼容示例中的表注和 PDF 书签。 |

可以直接发给助手的请求如下。

> 用 $fish-writing 先读全稿和写作指南，列出每节怎样回应中心问题，找出引言里没有在结果中得到回答的承诺。只修改方法节第二段。新内容标绿，编译后给我页码、差异和交给 Gemini 的复核任务。

**每次改稿**先读规范。开门见山，每句一个明确主语，拆短长从句，少用冒号、分号和破折号。用证据和自然过渡连接段落。写入者和复核者可以轮换。复核者只读同一版文件。黑字仅在发现语法、逻辑或事实错误时做有依据的最小修正。

**每次审阅**用 `git diff` 和 `git status --short` 检查完整差异。运行 `python3 "$SKILL/scripts/review.py" --base HEAD` 查看绿字以外的变化。基线可换成上次确认的提交。若已有未提交修改，要和改稿前的副本比对。[查看完整交接流程](skills/fish-writing/references/review.md)

**收尾时**用 VS Code 配合 Skim 或 SumatraPDF 对照源码和 PDF。可选的 `shortlines.py` 通过 PyMuPDF 列出英文段尾一两个词的候选及页码，逐页复核后再调整。[查看配置与寡行处理](skills/fish-writing/references/local-latex.md)

## 引用核验

从最新编译的 `.aux` 和 `.bbl` 提取实际引用键。把同一份引用清单、必要上下文和各自的空白核查表分别交给 Gemini 和 GPT。两者独立查证「这篇文献是否存在」和「原文能否支持此处的论断」。用 [Hallucinator](https://github.com/gianlucasb/hallucinator) 再扫一遍，按键核对漏项、冲突和误报。

```sh
python3 "$SKILL/scripts/citations.py" prepare audit/round1 \
  --aux main.aux --bbl main.bbl --bib refs.bib --source main.tex
# 两份独立核查表、扫描表和原始报告就绪后再运行
python3 "$SKILL/scripts/citations.py" check audit/round1
```

[逐条核验指南](skills/fish-writing/references/citations.md)包含可复制的核查任务、扫描命令、字段含义和复核标准。检查脚本在本地运行，只核对记录与覆盖。模型缺席、扫描缺失、作品标识冲突或输入文件变化都要如实报告。

<details>
<summary>示例里一次真实的扫描误报</summary>

示例引用了 [Cormack 等人的 RRF 论文](https://cormack.uwaterloo.ca/cormack/cormacksigir09-rrf.pdf)，表 1 的两个分数是独立构造的算例。一次 Hallucinator CLI 0.2.4 实测中，`plain` 样式的 `.bbl` 被读出一项，但题名为空。改用 `refs.bib` 后题名正确，扫描又提示 DOI 无法解析。[DOI 登记记录](https://doi.org/api/handles/10.1145/1571941.1572114)指向 ACM，[Crossref 元数据](https://api.crossref.org/works/10.1145/1571941.1572114)也与论文一致。遇到这类情况，要保留原判并记录复查证据，不能因工具报警就删除引用。

</details>

## 测试

在仓库根目录运行 `python3 -m unittest discover -s tests -v`。核心脚本只依赖 Python 标准库，差异检查需要 Git。安装 `PyMuPDF>=1.24.3` 后可一并运行可选的 PDF 测试。测试不调用外部模型或文献数据库。
