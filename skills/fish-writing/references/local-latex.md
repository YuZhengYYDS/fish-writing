# 本地 LaTeX 与 PDF 审阅

在 VS Code 中打开论文根目录，配合 [LaTeX Workshop](https://marketplace.visualstudio.com/items?itemName=James-Yu.latex-workshop) 和支持 SyncTeX 的轻量阅读器。优先沿用投稿模板的编译链。下列命令以 `main.tex` 为主文件，按实际项目替换。先阅读项目的构建脚本，只编译可信输入。

## 接入标绿

将 `assets/fish-review.tex` 放在主文件旁，在 `\documentclass` 后、`\begin{document}` 前加入一行。已有同名宏时检查其用途和颜色，复用兼容定义，避免覆盖。已有 `xcolor` 选项应由模板先加载。

```tex
\input{fish-review}
```

[宏文件](../assets/fish-review.tex)使用深绿色。标题与图注中的文字也可以标记。使用 `hyperref` 时单独检查书签和链接。带彩色链接的模板可能覆盖引文颜色，此时保留标记并结合差异核实。

## 选择一条可用的构建命令

```sh
# TeX Live、MacTeX 或装好 latexmk 的环境
latexmk -pdf -synctex=1 -interaction=nonstopmode -halt-on-error main.tex
# 模板指定 XeLaTeX 时使用这一条
latexmk -xelatex -synctex=1 -interaction=nonstopmode -halt-on-error main.tex
# 兼容 Tectonic 的稿件或本技能的示例
tectonic --untrusted --synctex --keep-intermediates --keep-logs main.tex
```

Tectonic 首次运行可能需要下载宏包。使用 Biber 或指定编译引擎的模板应先验证其工具链。确认编译成功，打开这一次输出的 PDF。查看 `.log`、`.blg`、未定义引用、重复标签、字体缺失和越界盒子。让 PDF 与 `.synctex.gz` 位于同一输出目录。保留 `.aux`、`.bbl` 供[逐条核验引用](citations.md)。

## 外部阅读器

以下配置任选一组，合并到论文的 `.vscode/settings.json`，保留其他设置。使用 LaTeX Workshop 的查看 PDF 和 SyncTeX 命令，分别测试源文件跳页与 PDF 返回源文件。

**macOS · [Skim](https://skim-app.sourceforge.io/)**

在 Skim 的同步偏好中选择 Visual Studio Code 预设。以下命令使用 [LaTeX Workshop 的 Skim 配置](https://github.com/James-Yu/LaTeX-Workshop/wiki/View#skim)。

```json
{
  "latex-workshop.view.pdf.viewer": "external",
  "latex-workshop.view.pdf.external.viewer.command": "/Applications/Skim.app/Contents/SharedSupport/displayline",
  "latex-workshop.view.pdf.external.viewer.args": ["0", "%PDF%"],
  "latex-workshop.view.pdf.external.synctex.command": "/Applications/Skim.app/Contents/SharedSupport/displayline",
  "latex-workshop.view.pdf.external.synctex.args": ["-r", "-b", "%LINE%", "%PDF%", "%TEX%"]
}
```

**Windows · [SumatraPDF](https://www.sumatrapdfreader.org/docs/LaTeX-integration)**

将两个可执行文件路径换为实际安装位置，按[官方命令行说明](https://www.sumatrapdfreader.org/docs/Command-line-arguments)设置正向检索。在 SumatraPDF 的反向检索设置中填入类似 `"C:\Program Files\Microsoft VS Code\Code.exe" --reuse-window --goto "%f:%l"` 的命令。

```json
{
  "latex-workshop.view.pdf.viewer": "external",
  "latex-workshop.view.pdf.external.viewer.command": "C:/Program Files/SumatraPDF/SumatraPDF.exe",
  "latex-workshop.view.pdf.external.viewer.args": ["%PDF%"],
  "latex-workshop.view.pdf.external.synctex.command": "C:/Program Files/SumatraPDF/SumatraPDF.exe",
  "latex-workshop.view.pdf.external.synctex.args": ["-forward-search", "%TEX%", "%LINE%", "%PDF%"]
}
```

没有外部阅读器时可先用 VS Code 内置预览或直接渲染 PDF 逐页查看。记录哪些页已检查，哪些还需复核。

## 收尾时修剪寡行

1. 在最终纸型、栏宽和字体下逐页查看。检查段末仅余一两个英文词、中文孤字、断栏与孤立标题。可选脚本只读含文本层的 PDF，输出页码、坐标和上下文。

   ```sh
   python3 -m pip install 'PyMuPDF>=1.24.3'
   python3 "$SKILL/scripts/shortlines.py" main.pdf
   ```

2. 逐条回看 PDF。脚本依赖英文句末标点和文字块，可能漏掉跨页、中文和复杂分栏，也可能误报。已标绿的段落优先删去冗余词，保留主张和限定。黑字先尝试不改变文字的局部断行，例如把 `Table 1` 改为 `Table~1` 并单列该排版差异。无合适办法时保留原文并说明位置。
3. 不为省一行更改全局字号、页边距或塞入负间距。每次调整后重编译，比较所在页及相邻页。复查图表、脚注、链接、页数和日志。再回到[审阅清单](review.md)。
