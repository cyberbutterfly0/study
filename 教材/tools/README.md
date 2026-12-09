# 电子教材 Markdown → DOCX → PDF 构建工具

## 1. 适用范围与产物

本工具把一册教材中所有符合 `第N篇-*.md` 的正文按自然数顺序合并，再追加同目录的 `编写与验证记录.md`，生成一份 DOCX 和一份 PDF。默认只读以下三个正文目录：

| `--book` 值 | 只读正文目录 | 默认产物 |
| --- | --- | --- |
| `01-计算机网络` | `教材/01-计算机网络/`（4 篇） | `教材/导出/计算机网络.docx`、`.pdf` |
| `02-智能车` | `教材/02-智能车/`（续写目标 6 篇；第 4—6 篇源稿冻结后导出） | `教材/导出/智能车.docx`、`.pdf` |
| `03-项目漏洞` | `教材/03-项目漏洞/`（3 篇） | `教材/导出/项目漏洞.docx`、`.pdf` |

正式册会硬校验上表篇数，少章、多个意外篇章或缺少验证记录都会停止构建；`sourceFiles`、预检和构建报告逐一列出实际读取的文件及 SHA-256。自定义 `--source-dir` 样张不套用正式册篇数。

源 Markdown 的 YAML front matter 可指定册级元数据；同目录多文件的显式声明必须一致，冲突会明确报错。也支持命令行覆盖：

```yaml
---
title: 计算机网络
version: v1.0
source_date: 2026-12-09
---
```

- `title`：封面标题、页眉和输出文件主名；缺省为目录名。
- `version`：封面版本；缺省 `v1.0`。
- `source_date`：资料截止日期；缺省运行当天，格式 `YYYY-MM-DD`。

工具不会改写正文 Markdown，也不会访问 `总结/`。重复构建会替换同一册已有的 DOCX、PDF 和对应报告，因此需要保留历史版本时应使用新的 `--output-dir`。

## 2. 本机依赖与离线路径

已实现的路径：

1. `python-docx`：生成 DOCX。
2. 本机 Microsoft Word COM：更新目录和页码域，重新分页，再导出带书签的 PDF；不是手写假页码。
3. `pypdf`：复制 Word 生成的 PDF，保留书签和链接，同时设置 `/PageLayout /OneColumn`。
4. `Pillow`：读取图片尺寸，并按 A4 正文区限制嵌入尺寸。
5. Mermaid：内置离线 SVG 生成器，再用本机 Chrome/Edge 的 headless 截图能力生成 PNG；不依赖 mmdc，不上传图源。
6. 隔离 PyMuPDF：默认发现 `教材/样张/页面对照/_renderer/lib` 中已有的 PyMuPDF 2.2，也可通过 `--pymupdf-dir` 指定其他已准备目录；用于验证页面文本边界、A4 尺寸并输出抽样 PNG。

默认 Python 命令是当前 PATH 中的 `python`。本机实测 `C:\Python314\python.exe` 已有 `python-docx/pypdf/Pillow`，Word COM 和 Chrome/Edge 可用；`教材/样张/页面对照/_renderer/lib` 已有隔离 PyMuPDF 2.2，无需安装。若换机器后缺 PyMuPDF，严格验证会明确失败，不会伪造“PNG 已检查”的结果。

本工具不安装软件，不执行 `npm install`，不上传文档或 Mermaid 源码。若以后已另行准备好 PyMuPDF，可以把包含 `fitz/` 与 `pymupdf/` 的隔离目录通过 `--pymupdf-dir` 传入；这不是本工具的安装步骤。

正文、列表、引用和公式在标称 53 mm 右缩进之外增加 1 mm 排版侧安全余量，以容纳 Word 导出时少量字形边界突出；图片/表格仍按 123 mm 正文宽度处理。PDF 验证器的自然留白阈值没有随之放宽。

## 3. 构建命令

以下命令均在 `E:\dsh结算\study` 下执行。示例使用 Windows CMD 的续行符 `^`；PowerShell 请改成反引号，或把命令写成一行。

### 3.1 构建一册

```bat
python 教材\tools\build_books.py --book 01-计算机网络 --version v1.0 --source-date 2026-12-09
```

逐参数说明：

- `python`：调用 PATH 中的 Python 解释器。
- `教材\tools\build_books.py`：构建入口脚本。
- `--book 01-计算机网络`：只构建这一册；可用目录名 `01-计算机网络`、册名 `计算机网络` 或数字前缀 `01`。
- `--version v1.0`：把封面版本设为 `v1.0`，覆盖 Markdown 元数据。
- `--source-date 2026-12-09`：把资料截止日期设为该日，覆盖 Markdown 元数据。

`--book` 可以重复，按顺序构建多册：

```bat
python 教材\tools\build_books.py --book 01-计算机网络 --book 03-项目漏洞
```

### 3.2 构建三册

```bat
python 教材\tools\build_books.py --all --version v1.0 --source-date 2026-12-09
```

- `--all`：构建映射表中的三册，不与 `--book` 同时使用。
- 其余参数含义同上。

### 3.3 指定输出目录

```bat
python 教材\tools\build_books.py --all --output-dir "E:\dsh结算\study\教材\导出"
```

- `--output-dir`：DOCX、PDF、构建报告、验证报告和抽样页的共同输出根目录。
- 缺省值：主工作区下的 `教材\导出`；样张测试必须显式指定 `教材\tools\_selftest` 内的输出目录。
- 路径含空格时必须加双引号。

### 3.4 只读预检

```bat
python 教材\tools\build_books.py --all --preflight-only --output-dir "E:\dsh结算\study\教材\导出\_预检"
```

- `--preflight-only`：只解析 Markdown、检查依赖、检查图片路径、检查 Mermaid 是否受支持，并写 `<册名>.preflight.json`；不启动 Word，不生成正式 DOCX/PDF。
- `--output-dir ...\_预检`：把报告与正式导出隔离。
- 任一篇出现缺失图片、不支持的 Mermaid 或解析错误，预检返回非零状态。

写作代理仍在更新正文时只应运行这一项。预检是一次只读快照，正文齐册后再做正式构建。

### 3.5 独立复核已生成 PDF

```bat
python 教材\tools\build_books.py --book 01-计算机网络 --verify-only --version v1.0 --source-date 2026-12-09 --pymupdf-dir "D:\已准备的\pymupdf-runtime"
```

- `--verify-only`：不重新打开 Word、不改正文；读取已生成的 PDF/DOCX 并重新写 `<册名>.verify.json`。
- `--pymupdf-dir`：附加的、已存在的隔离 PyMuPDF 目录；验证器在新 Python 子进程中加载，不修改主 Python 环境。可重复传入多个候选目录。
- `--version`、`--source-date`：复核沿用上次 `.build.json` 保存的封面关键文本；这两个参数不会触发重构建，也不会改写验收基线。
- 找不到目标 PDF 时明确报错，不会先隐式构建。

也可以直接调用验证器：

```bat
python 教材\tools\pdf_verify.py "教材\导出\计算机网络.pdf" --docx "教材\导出\计算机网络.docx" --report "教材\导出\计算机网络.verify.json" --samples-dir "教材\导出\计算机网络_抽样页" --expect-json "教材\导出\.build\计算机网络\expected.json" --pymupdf-dir "教材\样张\页面对照\_renderer\lib"
```

- 第一个位置参数：待验证 PDF。
- `--docx`：同时检查 DOCX 的真实 TOC 域、自动更新设置、重复表头及跨页设置。
- `--report`：JSON 验证报告路径。
- `--samples-dir`：PyMuPDF 抽样 PNG 输出目录；不指定则不渲染。
- `--expect-json`：上次构建保存的期望标题、版本、日期、全部标题、链接数、公式数及源文件哈希；自动校验“版本：…”和“资料截止：…”。
- `--pymupdf-dir`：同上，可重复。

## 4. 版式与 Markdown 行为

### 4.1 科技风和自然留白

- A4 纵向，页边距约 17 mm，正文右缩进约 53 mm，正文区宽约 123 mm。
- 留白来自排版，不生成“批注区”、点阵、虚线框或提示装置。
- 正文、表格、代码都允许自然续页；页眉、页脚和页码位于页面固有区域，不属于批注区。
- 标题、正文、表格、代码使用统一的青绿/石墨色科技风；正文中文使用宋体，标题使用黑体。
- PDF 写入 `/PageLayout /OneColumn`，供阅读器纵向连续单页阅读；阅读器自身的缩放设置仍由阅读器决定。

### 4.2 目录、页码、书签和链接

DOCX 写入真实 `TOC` 域和 `PAGE` 域。`word_export.ps1` 通过 Word COM 更新域、更新整个目录、重新分页、更新目录页码，再导出 PDF。验证器检查 TOC 非空和 PDF 页码文本；不会从 Markdown 猜测页码。

每个标题生成独立书签。常见 `[文字](#标题)` 内部链接会转为 DOCX 内部超链接；`https://`、`http://`、`mailto:` 等链接保留为可点击外链。支持行内链接、完整/折叠/shortcut 引用链接；内部锚点由标题文字归一化得到，复杂或重复标题应检查验证报告中的内部链接结果。

### 4.3 公式

支持当前稿使用的 `\\(...\\)` 行内公式和 `\\[...\\]` 块公式，也兼容单反斜线定界符。`latex_lite.py` 把常用 LaTeX 命令、希腊字母、上下标、运算符号转换为 Cambria Math 线性公式文本；分式以带括号的线性形式保留，不伪造 Word 专业堆叠分式。验证器检查 LaTeX 定界符/命令是否泄漏以及数学符号是否存在。完整 LaTeX 宏、复杂矩阵、多行对齐不是完整支持范围；新增这类语法必须先预检并人工看抽样页。

### 4.4 表格、代码和图片

- 表格为固定布局，宽度不超过 123 mm；首行设置为跨页重复表头。
- 表格行允许跨页；用 keep-with-next 做末行/末页的防孤行处理，但最终分页以 Word 实际结果为准。
- fenced code 使用 Consolas、行号、浅底和有限语法高亮；先根据最长逻辑行把字号从 8.2 pt 适度缩小到最低 6.4 pt，再对剩余长行插入软换行，绝不横向裁切。
- 图片按原始像素比例缩放，最大约 123×205 mm。图片相对路径以当前 Markdown 文件所在目录为基准。
- Mermaid 图题取 fence info 中 `mermaid` 后面的文字，例如 ```` ```mermaid 图1 请求流程 ````；没有图题时使用“Mermaid 图”。

## 5. Mermaid 离线支持与失败策略

当前没有可用的 `mmdc`，因此工具自带一个**明确受限**的离线 SVG 渲染器，并由本机 Chrome/Edge 转成 PNG。支持：

- `flowchart` / `graph`，方向 `LR`、`TD`、`TB`。
- 方框、菱形、圆角节点；普通箭头、`-- 标签 -->`、`-. 标签 .->`、`|是/否|` 标签。
- 长 LR 流程每四个节点折成下一行，保持适合 A4 的字号；请求/响应回边按确定性 BFS 层级布局，不会因图中有环而静默丢边。
- `sequenceDiagram` 的 `participant` / `actor`、普通/虚线消息、自调用和 `Note over A,B: 文本`。
- `stateDiagram-v2` 的常用状态、`[*]` 起止和 `A --> B: 条件` 转换；中文状态名会映射为内部 ASCII 节点，图中保留中文标签。

不支持或未验证：子图、复杂样式指令、click 回调、classDef、复杂循环/分支时序块、复杂状态嵌套、类图、甘特图、ER 图等。遇到这些内容会：

1. 在 `.preflight.json` 的 `errors` 写明源文件、行号和原因；
2. 正式构建停止；
3. **不把 Mermaid 当普通代码偷偷放进 PDF**。

处理方式只有两种：把图改成上述受支持语法，或由作者在本机预先生成清晰 PNG，再在 Markdown 中用普通图片和题注引用。工具不会访问第三方 Mermaid 渲染网站，也不会擅自安装 Node 包。

## 6. 验证报告与人工检查

`<册名>.verify.json` 记录 `passed / errors / warnings` 和各项实测数据。覆盖：

- `%PDF` 文件头、EOF、页数。
- 每页 MediaBox 是否为 A4 纵向。
- `/PageLayout /OneColumn`。
- 版本、资料截止日期、全部正文标题和目录关键文本。
- 目录非空、外链和内部链接数量、书签数量；公式命令/定界符是否泄漏。
- Markdown 标记是否原样泄漏。
- 若有 PyMuPDF：文本是否越过正文右边界或页边界、短尾页提示、抽样页 PNG。
- DOCX：TOC 域、自动更新域设置、重复表头、没有禁止表格跨页的错误设置。

`TOC` 自带页码右对齐区、页眉和页脚属于预期例外，不会被误判成正文侵入右侧留白。短尾页是人工复核项，不直接等同于构建失败。

PyMuPDF 可用时，抽样 PNG 位于 `<输出目录>\<册名>_抽样页\page-001.png` 等。应人工检查：封面、目录、正文与表格、代码续页、Mermaid 图题、最后短页。没有 PNG 时必须把“抽样渲染未执行”列为限制。

## 7. 临时样张测试

样张生成器和全部测试产物都限制在 `教材\tools\_selftest\`，不依赖三册正文：

```bat
python 教材\tools\build_books.py --source-dir "E:\dsh结算\study\教材\tools\_selftest\source" --output-dir "E:\dsh结算\study\教材\tools\_selftest\out-final" --title "科技风端到端测试" --version v0.5 --source-date 2026-12-09
```

- `make_fixture.py`：生成两篇临时 Markdown 和本地 PNG，覆盖标题、段落、粗斜体、行内代码、列表、表格、内外链、引用、普通图片、Mermaid、长代码和跨页内容。
- `--source-dir`：明确改为只读样张目录，绕过正式 `第N篇` 文件发现规则；该参数用于测试，不用于覆盖正式正文。
- `--output-dir`：把测试 DOCX/PDF/报告留在 `_selftest`。
- `--title`：设置测试册名和产物主名。

本次实测结果见 `教材\tools\_selftest\测试报告.md` 和 JSON 报告。若某项环境能力缺失，报告会保留原始错误，不用推测代替实测。

## 8. 已知限制

- Markdown 是有限解析器，不是完整 CommonMark：不支持脚注、复杂嵌套 HTML、引用块中的全部块级语法；原始 HTML 标签会去除并给警告，可能只保留纯文本。
- 粗斜体、删除线和链接的复杂嵌套、图片标题中的特殊字符、自动编号的 Word 显示效果需要抽样复核。
- 语法高亮是轻量关键字/字符串/注释着色，不等同于完整编译器或 IDE。
- Mermaid 仅支持第 5 节列出的子集；这不是 mmdc 的等价替代。
- Word 字体、版本和默认打印驱动可能影响分页；最终页数以 Word 实际导出和 PDF 验证为准。
- 默认环境若没有 PyMuPDF，pypdf 的结构/文本验证仍会运行，但像素边界和抽样 PNG 检查会失败；需提供已有隔离运行目录才能完成完整验收。
