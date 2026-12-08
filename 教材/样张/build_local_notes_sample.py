from pathlib import Path
import re

import fitz
from PIL import Image
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(r"E:\dsh结算\study\教材\样张")
ROOT.mkdir(parents=True, exist_ok=True)
PDF = ROOT / "就近批注样张.pdf"
PAGE1 = ROOT / "就近批注样张-第1页.png"
PAGE2 = ROOT / "就近批注样张-第2页.png"
CONTACT = ROOT / "就近批注样张-双页预览.png"

W, H = A4
MM = 72 / 25.4
FONT = "MicrosoftYaHei"
FONT_BOLD = "MicrosoftYaHeiBold"
MONO = "Consolas"
pdfmetrics.registerFont(TTFont(FONT, r"C:\Windows\Fonts\msyh.ttc"))
pdfmetrics.registerFont(TTFont(FONT_BOLD, r"C:\Windows\Fonts\msyhbd.ttc"))
pdfmetrics.registerFont(TTFont(MONO, r"C:\Windows\Fonts\consola.ttf"))

NAVY = HexColor("#244E68")
TEXT = HexColor("#252B33")
MUTED = HexColor("#667482")
LIGHT = HexColor("#E3E9ED")
DOT = HexColor("#CED8DE")
PALE = HexColor("#F4F7F9")
GREEN = HexColor("#41745A")
BLUE = HexColor("#315F86")

LEFT = 16 * MM
MAIN_W = 119 * MM
GAP = 7 * MM
SIDE_X = LEFT + MAIN_W + GAP
SIDE_W = W - 16 * MM - SIDE_X
FULL_W = W - 32 * MM


def X(mm):
    return mm * MM


def Y(top_mm):
    return H - top_mm * MM


def text_width(text, font, size):
    return pdfmetrics.stringWidth(text, font, size)


def tokenize(text):
    return re.findall(r"[A-Za-z0-9_./%+-]+|\s+|.", text)


def wrap(text, width, font=FONT, size=10.5):
    lines, current = [], ""
    for token in tokenize(text):
        if token == "\n":
            lines.append(current.rstrip())
            current = ""
            continue
        candidate = current + token
        if current and text_width(candidate, font, size) > width:
            lines.append(current.rstrip())
            current = token.lstrip()
        else:
            current = candidate
    if current or not lines:
        lines.append(current.rstrip())
    return lines


def draw_text(c, text, x, top, font=FONT, size=10.5, color=TEXT):
    c.setFont(font, size)
    c.setFillColor(color)
    c.drawString(x, Y(top), text)


def draw_wrapped(c, text, x, top, width, font=FONT, size=10.5,
                 color=TEXT, leading_mm=6.2):
    lines = wrap(text, width, font, size)
    for line in lines:
        draw_text(c, line, x, top, font, size, color)
        top += leading_mm
    return top, lines


def dot_grid(c, x, top_mm, width, height_mm, spacing_mm=4.5):
    c.setFillColor(DOT)
    y = top_mm + 3 * MM
    bottom = Y(top_mm + height_mm)
    while y >= bottom + 2 * MM:
        xx = x + 2 * MM
        while xx <= x + width - 2 * MM:
            c.circle(xx, y, 0.42, fill=1, stroke=0)
            xx += spacing_mm * MM
        y -= spacing_mm * MM


def side_note(c, top_mm, height_mm, label, prompt=""):
    note_top = top_mm - 4.0
    label_h = 5.5
    draw_text(c, label, SIDE_X, note_top, FONT_BOLD, 8.2, NAVY)
    line_y = Y(note_top + 2.0)
    c.setStrokeColor(LIGHT)
    c.setLineWidth(0.6)
    c.line(LEFT + MAIN_W + 1.5 * MM, line_y, SIDE_X - 2 * MM, line_y)
    c.setFillColor(NAVY)
    c.circle(LEFT + MAIN_W + 1.5 * MM, line_y, 0.9, fill=1, stroke=0)
    cursor = note_top + 6.8
    if prompt:
        next_top, lines = draw_wrapped(c, prompt, SIDE_X, cursor, SIDE_W,
                                       FONT, 7.7, MUTED, 4.4)
        cursor = next_top + 0.8
    grid_top = cursor - 2.5
    grid_h = max(8, top_mm + height_mm - grid_top + 2)
    dot_grid(c, SIDE_X, grid_top, SIDE_W, grid_h)


def paragraph_with_note(c, text, top, label, prompt=""):
    start = top
    top, lines = draw_wrapped(c, text, LEFT, top, MAIN_W, FONT, 10.5, TEXT, 6.5)
    height = len(lines) * 6.5
    side_note(c, start, height, label, prompt)
    return top + 3.0


def heading(c, number, title, top):
    c.setFillColor(NAVY)
    c.rect(LEFT, Y(top + 0.8), 1.3 * MM, 5.3 * MM, fill=1, stroke=0)
    draw_text(c, f"{number}  {title}", LEFT + 4 * MM, top + 4.2,
              FONT_BOLD, 14.5, NAVY)
    return top + 11


def note_strip(c, top, title, prompt, height=29):
    c.setStrokeColor(NAVY)
    c.setLineWidth(1.2)
    c.line(LEFT, Y(top), LEFT, Y(top + height))
    draw_text(c, title, LEFT + 4 * MM, top + 4.5, FONT_BOLD, 9, NAVY)
    draw_wrapped(c, prompt, LEFT + 4 * MM, top + 11, 39 * MM,
                 FONT, 8, MUTED, 4.8)
    grid_x = LEFT + 49 * MM
    dot_grid(c, grid_x, top + 1, FULL_W - 49 * MM, height - 2)
    return top + height + 5


def table(c, top, rows, widths_mm):
    x_positions = [LEFT]
    for width in widths_mm[:-1]:
        x_positions.append(x_positions[-1] + width * MM)
    col_widths = [w * MM for w in widths_mm]
    row_metrics = []
    for r, row in enumerate(rows):
        font = FONT_BOLD if r == 0 else FONT
        size = 9.2 if r == 0 else 9
        wrapped = [wrap(value, col_widths[i] - 6 * MM, font, size)
                   for i, value in enumerate(row)]
        lines = max(len(v) for v in wrapped)
        height = max(10, lines * 5.2 + 5)
        row_metrics.append((wrapped, height, font, size))
    c.setStrokeColor(NAVY)
    c.setLineWidth(1.2)
    c.line(LEFT, Y(top), LEFT + FULL_W, Y(top))
    cursor = top
    for r, (wrapped, height, font, size) in enumerate(row_metrics):
        baseline = cursor + 6.6
        for i, lines in enumerate(wrapped):
            for j, line in enumerate(lines):
                draw_text(c, line, x_positions[i] + 3 * MM,
                          baseline + j * 5.2, font, size,
                          NAVY if r == 0 else TEXT)
        cursor += height
        c.setStrokeColor(NAVY if r in (0, len(rows) - 1) else LIGHT)
        c.setLineWidth(0.8 if r in (0, len(rows) - 1) else 0.45)
        c.line(LEFT, Y(cursor), LEFT + FULL_W, Y(cursor))
    return cursor


def header_footer(c, page_no, total=2):
    draw_text(c, "个人电子教材 · 就近批注版式 B（样张）", LEFT, 11,
              FONT, 7.8, MUTED)
    c.setStrokeColor(LIGHT)
    c.setLineWidth(0.45)
    c.line(LEFT, Y(14), LEFT + FULL_W, Y(14))
    draw_text(c, f"智能车 PID 控制  ·  {page_no} / {total}",
              LEFT + FULL_W - 47 * MM, 287, FONT, 7.8, MUTED)


def page_one(c):
    header_footer(c, 1)
    draw_text(c, "智能车 PID 控制", LEFT, 28, FONT_BOLD, 22, NAVY)
    draw_text(c, "就近批注样张｜正文、表格与手写区保持同一视线范围", LEFT, 37,
              FONT, 9.2, MUTED)
    c.setFillColor(PALE)
    c.roundRect(LEFT, Y(53), FULL_W, 10 * MM, 1.5 * MM, fill=1, stroke=0)
    draw_text(c, "批注不再集中堆到页底：段落对应右侧，表格对应表格正下方。",
              LEFT + 4 * MM, 48.5, FONT, 9, NAVY)

    top = heading(c, "1", "从开环到闭环", 63)
    top = paragraph_with_note(
        c,
        "开环（Open-loop，开环控制）就是认定“占空比 40% 对应 2 m/s”，于是写死 40%。但电池电压、地面摩擦、车重和坡度都会变化，同一个占空比不可能始终得到同一个速度。",
        top, "批注 01 · 开环", "可写：生活中的例子")
    top = paragraph_with_note(
        c,
        "闭环（Closed-loop，闭环控制）不再猜固定答案，而是周期性测量实际速度，用目标值减去实测值得到误差，再根据误差调整输出。闭环利用反馈减小扰动造成的影响。",
        top, "批注 02 · 闭环", "可画：目标 → 误差 → 输出")

    top = heading(c, "2", "PID 三项分别补什么", top + 2)
    rows = [
        ("环节", "主要作用", "典型副作用"),
        ("P：比例", "响应当前误差；误差越大，修正越强", "过大可能引起过冲或振荡"),
        ("I：积分", "累计历史误差，用于消除稳态误差", "堵转或限幅时可能积分饱和"),
        ("D：微分", "响应误差变化趋势，抑制过快逼近", "可能放大测量噪声"),
    ]
    top = table(c, top, rows, [27, 78, 73])
    top = note_strip(c, top + 4, "表格旁注 · 紧跟本表",
                     "可记录：我的车上出现了哪种现象？", 27)

    top = heading(c, "3", "一个需要先建立的边界", top + 1)
    paragraph_with_note(
        c,
        "PID 能根据反馈纠偏，但不能预知赛道，也不能修复错误的传感器数据。若编码器计数本身不可靠，先把测量链路查清楚，再调整控制参数。",
        top, "批注 03 · 边界", "可写：先排除什么？")


def draw_code_line(c, line, number, top):
    draw_text(c, f"{number:02d}", LEFT + 4 * MM, top, MONO, 7.5, MUTED)
    x = LEFT + 13 * MM
    comment = ""
    code = line
    if "/*" in line:
        pos = line.index("/*")
        code, comment = line[:pos], line[pos:]
    keywords = {"float", "void", "static", "if", "return", "uint32_t"}
    for part in re.split(r"(\b\w+\b)", code):
        if not part:
            continue
        font = MONO
        color = BLUE if part in keywords else TEXT
        draw_text(c, part, x, top, font, 7.5, color)
        x += text_width(part, font, 7.5)
    if comment:
        draw_text(c, comment, x, top, FONT, 7.1, GREEN)


def page_two(c):
    header_footer(c, 2)
    top = heading(c, "4", "代码页：批注贴着代码，而不是贴着页底", 25)
    draw_text(c, "C / 10 ms 控制中断｜示例仅用于版式检查", LEFT, top,
              FONT, 8.4, MUTED)
    code_top = top + 5
    code_lines = [
        "float Kp = 3.0f, Ki = 0.6f, Kd = 0.0f;",
        "void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim) {",
        "    static float sum = 0, last = 0;",
        "    float e = target - actual;  /* actual 由编码器算出 */",
        "    sum += e;",
        "    float u = Kp * e + Ki * sum + Kd * (e - last);",
        "    last = e;",
        "    if (u > 1000) u = 1000;  /* 输出限幅 */",
        "    if (u < 0) { u = 0; sum -= e; }  /* 反向积分 */",
        "    __HAL_TIM_SET_COMPARE(&htim1, TIM_CHANNEL_1, (uint32_t)u);",
        "}",
    ]
    code_h = len(code_lines) * 5.5 + 8
    c.setFillColor(PALE)
    c.roundRect(LEFT, Y(code_top + code_h), FULL_W, code_h * MM,
                1.5 * MM, fill=1, stroke=0)
    line_top = code_top + 7
    for i, line in enumerate(code_lines, 1):
        draw_code_line(c, line, i, line_top)
        line_top += 5.5
    top = code_top + code_h + 4
    top = note_strip(c, top, "代码旁注 · 紧跟本段代码",
                     "可标记：控制周期、历史状态、输出限幅", 31)

    top = heading(c, "5", "读代码时先看什么", top + 1)
    top = paragraph_with_note(
        c,
        "控制周期：代码多久执行一次，Ki、Kd 是否已经包含采样周期。历史状态：sum 和 last 何时清零，模式切换时会不会保留旧状态。输出边界：限幅之后，积分是否仍继续向饱和方向增长。",
        top, "批注 04 · 阅读记录", "可写：我卡在哪一句？")

    top = heading(c, "6", "排错时把观察写在现象旁边", top + 1)
    rows = [
        ("观察到的现象", "优先怀疑", "先做什么"),
        ("速度始终低于目标", "供电、死区、稳态误差", "记录目标、实测和输出"),
        ("堵转后突然冲出", "积分饱和", "检查限幅期间的积分处理"),
    ]
    top = table(c, top, rows, [48, 58, 72])
    note_strip(c, top + 4, "本次观察 · 只记录这一组现象",
               "条件：________  结果：________", 27)


def build():
    c = canvas.Canvas(str(PDF), pagesize=A4, pageCompression=1)
    c.setTitle("就近批注样张（非正式教材）")
    c.setAuthor("个人教材版式测试")
    c.setSubject("段落右侧旁注 + 表格和代码后的局部批注带；标准 A4，无页底集中批注区")
    c.bookmarkPage("paragraphs")
    c.addOutlineEntry("段落右侧旁注", "paragraphs", level=0)
    page_one(c)
    c.showPage()
    c.bookmarkPage("code")
    c.addOutlineEntry("代码与表格的就近批注", "code", level=0)
    page_two(c)
    c.showPage()
    c.save()


def render():
    doc = fitz.open(PDF)
    images = []
    for index, path in enumerate((PAGE1, PAGE2)):
        pix = doc[index].get_pixmap(matrix=fitz.Matrix(1.7, 1.7), alpha=False)
        pix.save(path)
        images.append(Image.open(path).convert("RGB"))
    gap = 24
    sheet = Image.new("RGB", (sum(im.width for im in images) + gap,
                              max(im.height for im in images)), "#D9DEE2")
    x = 0
    for im in images:
        sheet.paste(im, (x, 0))
        x += im.width + gap
    sheet.save(CONTACT)
    return doc


def verify(doc):
    assert len(doc) == 2
    for page in doc:
        rect = page.rect
        assert abs(rect.width - W) < 0.1 and abs(rect.height - H) < 0.1
        for block in page.get_text("blocks"):
            x0, y0, x1, y1, text = block[:5]
            assert x0 >= -0.5 and y0 >= -0.5 and x1 <= rect.width + 0.5 and y1 <= rect.height + 0.5, (page.number, block)
        text = page.get_text()
        assert "手写批注区 · 约 42 mm" not in text
    all_text = "\n".join(p.get_text() for p in doc)
    for required in ("批注 01 · 开环", "表格旁注 · 紧跟本表", "代码旁注 · 紧跟本段代码", "本次观察 · 只记录这一组现象"):
        assert required in all_text, required
    print(f"PDF: {PDF} ({PDF.stat().st_size} bytes, 2 standard A4 pages)")
    print(f"PREVIEW: {CONTACT}")
    print("Verified: page bounds, key local-note labels, no 42 mm footer note area, PNG rendering.")


if __name__ == "__main__":
    build()
    verify(render())
