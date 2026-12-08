"""Create disposable Markdown fixtures; never reads or writes real book chapters."""
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "source"
SOURCE.mkdir(parents=True, exist_ok=True)

image = Image.new("RGB", (720, 250), "#F3F7F7")
draw = ImageDraw.Draw(image)
draw.rectangle((18, 18, 702, 232), outline="#167B78", width=4)
draw.line((60, 126, 660, 126), fill="#167B78", width=5)
for x in (120, 360, 600):
    draw.ellipse((x - 36, 90, x + 36, 162), fill="#FFFFFF", outline="#167B78", width=4)
draw.text((48, 42), "OFFLINE FIXTURE / VECTOR FLOW", fill="#182631")
image.save(SOURCE / "fixture.png")
icon = Image.new("RGB", (32, 32), "#167B78")
icon.save(SOURCE / "icon.png")

part1 = r"""---
title: 构建工具端到端样张
version: test-v1.0
source_date: 2026-12-09
---
# 第1篇 构建能力验证

## 排版与行内语义

这是一段**粗体**、*斜体*、~~删除线~~、`inline_code()` 和 **粗体中的 `代码`**。中文与 English 混排用于检查字体回退，反斜线转义为 \*不是斜体\*。

这是一个带行内小图 ![状态](icon.png) 的段落；图片不应侵占右侧自然留白。这里还有一个[可点击的 RFC 外部链接](https://www.rfc-editor.org/rfc/rfc1122)以及[前向内部链接](#安全章节)。

> 引用段落应当只有简洁的左侧强调线，不出现“批注区”、点阵、虚线提示框或使用说明装置。引用中的 `code` 仍使用等宽字体。

[参考式链接]: https://www.rfc-editor.org/rfc/rfc8200

## 列表与表格

1. 第一项包含有序列表与 `token`。
2. 第二项包含[参考式链接]。
   - 嵌套无序项甲。
   - 嵌套无序项乙，英文 Mapper 与中文说明混排。
3. 第三项结束后恢复正文。

- [x] 已完成事项
- [ ] 待办事项

| 层级 | 名称 | 说明 | 对齐 |
|:---|:---|:---|---:|
| 应用层 | `HTTP` | 文本与**富文本** | 1 |
| 传输层 | TCP | 含转义竖线 \| 的单元格 | 2 |
| 网络层 | IPv6 | [外部链接](https://www.rfc-editor.org/rfc/rfc8200) | 3 |

## Mermaid 离线流程图

```mermaid 图1 请求封装流程
flowchart LR
    A[应用请求] --> B[加密与标识处理]
    B --> C[版本匹配判断]
    C -->|是| D[进入候选队列]
    C -->|否| E[版本不匹配]
    D --> F[返回结果]
```

## Mermaid 判断与虚线

```mermaid 图2 风险判断
flowchart TD
    A[读取依赖声明] --> B{版本匹配}
    B -->|是| C[进入审批]
    B -->|否| D[记录风险]
    A -. 阻断普通数据 .-> E[失败队列]
    C --> F[返回]
    D --> F
    E --> F
```

## 安全章节

内部链接应落到本标题。下面的 Mermaid sequenceDiagram 也在本机生成 PNG。

```mermaid 图3 地址解析时序
sequenceDiagram
    participant App as 应用程序
    participant Cache as 本地缓存
    participant DNS as 名称服务
    App->>Cache: 查询名称
    Cache-->>App: 未命中
    App->>DNS: 发起解析
    DNS-->>App: 返回地址
    App->>App: 更新本地状态
```

![测试示意图](fixture.png "本地 PNG 图片题注")

## 引用与换行

这一行使用 HTML 换行标签<br>下一行不应出现原始标签。  
这一行是 Markdown 硬换行后的文本。

---

## 普通代码

```python 示例：语法高亮和长行换行
# 注释应当是绿色，字符串与数字使用不同颜色。
def connect(host, port=443, timeout=3):
    if not host:
        raise ValueError("host is required")
    return {"host": host, "port": port, "timeout": timeout}

very_long_url = "https://example.invalid/a/very/long/path/that/must/wrap/without/cropping/or/overflowing/the/natural/right/margin/and/continue/onto/a/new/line"
```
"""

rows = "\n".join(f"| {i:02d} | 第 {i} 行测试数据 | {'通过' if i % 2 else '复核'} | 内容 {i:02d} |" for i in range(1, 45))
code_lines = "\n".join(
    (f"    value_{i:02d} = {i}  # 跨页代码第 {i} 行" if i % 5 else
     f"    text_{i:02d} = \"long/code/path/segment/{i}/with/many/slashes/and/words/that/need/soft/wrapping/instead/of/clipping\"")
    for i in range(1, 72)
)
paragraphs = "\n\n".join(
    f"这是续页验证段落 {i}。正文应当在 A4 页面内自然跨页，右侧约 53 mm 留白不绘制任何框线；中文、English、`field_{i}` 混排用于检查换行。"
    for i in range(1, 18)
)
part2 = f"""# 第2篇 跨页与边界验证

## 重复表头长表格

| 编号 | 数据项 | 状态 | 备注 |
|:---|:---|:---|:---|
{rows}

## 长代码自然跨页

```python 示例：七十二行代码
# 这个单格代码表应允许跨页，不能出现整段被挤到下一页的情况。
def long_example():
{code_lines}
    return True
```

## 正文续页

{paragraphs}

### 末尾小节

末尾保留一段有实际内容的文字，用于识别只有一行表格或一行代码的异常尾页。构建报告应列出短页警告供人工复核。
"""
(SOURCE / "第1篇-端到端样张.md").write_text(part1, encoding="utf-8")
(SOURCE / "第2篇-跨页样张.md").write_text(part2, encoding="utf-8")
print(SOURCE)
