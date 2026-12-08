from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import RectangleObject
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(r"E:\dsh结算\study\教材\样张")
ROOT.mkdir(parents=True, exist_ok=True)
DOCX = ROOT / "批注留白样张-基础.docx"
BASE_PDF = ROOT / "批注留白样张-基础.pdf"
HTML = ROOT / "批注留白样张.html"
OUTPUT = ROOT / "批注留白样张.pdf"

BLUE = "24557A"
LIGHT_BLUE = "EAF2F8"
LIGHT_GRAY = "F5F7F9"
TEXT = RGBColor(0x25, 0x2B, 0x33)
MUTED = RGBColor(0x66, 0x72, 0x80)


def set_cell_shading(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=100, start=120, bottom=100, end=120):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{name}"))
        if node is None:
            node = OxmlElement(f"w:{name}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_font(run, name="Microsoft YaHei", size=10.5, bold=False, color=TEXT):
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color


def add_text(p, text, **kwargs):
    run = p.add_run(text)
    set_font(run, **kwargs)
    return run


def add_body(doc, text, bold_lead=None):
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.35
    p.paragraph_format.space_after = Pt(7)
    if bold_lead and text.startswith(bold_lead):
        add_text(p, bold_lead, bold=True)
        add_text(p, text[len(bold_lead):])
    else:
        add_text(p, text)
    return p


def add_heading(doc, text, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.space_before = Pt(10 if level == 1 else 7)
    p.paragraph_format.space_after = Pt(6)
    add_text(p, text, size=16 if level == 1 else 12.5, bold=True,
             color=RGBColor(0x24, 0x55, 0x7A))
    return p


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    add_text(paragraph, "版式样张  ·  ", size=8, color=MUTED)
    run = paragraph.add_run()
    fld_char1 = OxmlElement("w:fldChar")
    fld_char1.set(qn("w:fldCharType"), "begin")
    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = "PAGE"
    fld_char2 = OxmlElement("w:fldChar")
    fld_char2.set(qn("w:fldCharType"), "end")
    run._r.extend([fld_char1, instr_text, fld_char2])
    set_font(run, size=8, color=MUTED)


def style_table(table, widths=None):
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    for r_idx, row in enumerate(table.rows):
        for c_idx, cell in enumerate(row.cells):
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)
            if r_idx == 0:
                set_cell_shading(cell, BLUE)
            elif r_idx % 2 == 0:
                set_cell_shading(cell, LIGHT_GRAY)
            for p in cell.paragraphs:
                p.paragraph_format.space_after = Pt(2)
                for run in p.runs:
                    set_font(run, size=9, bold=(r_idx == 0),
                             color=RGBColor(0xFF, 0xFF, 0xFF) if r_idx == 0 else TEXT)


def add_code_block(doc, code):
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = table.cell(0, 0)
    set_cell_shading(cell, "F3F5F7")
    set_cell_margins(cell, top=100, start=100, bottom=100, end=100)
    cell.text = ""
    keywords = {"float", "void", "static", "if", "return", "uint32_t"}
    for idx, line in enumerate(code.splitlines(), 1):
        p = cell.add_paragraph() if idx > 1 else cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        add_text(p, f"{idx:02d}  ", name="Consolas", size=8.2, color=MUTED)
        comment = ""
        code_part = line
        if "/*" in line:
            pos = line.index("/*")
            code_part, comment = line[:pos], line[pos:]
        parts = re.split(r"(\b\w+\b)", code_part)
        for part in parts:
            if not part:
                continue
            color = RGBColor(0x1F, 0x4E, 0x79) if part in keywords else TEXT
            add_text(p, part, name="Consolas", size=8.2,
                     bold=part in keywords, color=color)
        if comment:
            add_text(p, comment, name="Microsoft YaHei", size=7.8,
                     color=RGBColor(0x3D, 0x75, 0x50))
    return table


def build_docx():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Mm(210)
    sec.page_height = Mm(297)
    sec.top_margin = Mm(17)
    sec.bottom_margin = Mm(16)
    sec.left_margin = Mm(19)
    sec.right_margin = Mm(19)
    sec.header_distance = Mm(8)
    sec.footer_distance = Mm(8)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)

    header = sec.header.paragraphs[0]
    add_text(header, "个人电子教材 · 批注留白样张", size=8, color=MUTED)
    add_page_number(sec.footer.paragraphs[0])

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    add_text(p, "智能车 PID 控制", size=23, bold=True,
             color=RGBColor(0x24, 0x55, 0x7A))
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(12)
    add_text(p, "批注留白样张｜非正式教材", size=11, color=MUTED)

    info = doc.add_table(rows=1, cols=1)
    cell = info.cell(0, 0)
    set_cell_shading(cell, LIGHT_BLUE)
    set_cell_margins(cell, top=140, start=180, bottom=140, end=180)
    p = cell.paragraphs[0]
    add_text(p, "用途：", bold=True, size=9.5)
    add_text(p, "检查正文、表格、代码与底部手写区。内容摘自现有笔记，未作最终技术审校。", size=9.5)

    add_heading(doc, "1. 从开环到闭环", 1)
    add_body(doc, "开环（Open-loop，开环控制）就是认定“占空比 40% 对应 2 m/s”，于是写死 40%。但电池电压、地面摩擦、车重和坡度都会变化，同一个占空比不可能始终得到同一个速度。")
    add_body(doc, "闭环（Closed-loop，闭环控制）不再猜固定答案，而是周期性测量实际速度，用目标值减去实测值得到误差，再根据误差调整输出。闭环并不消除扰动本身，而是利用反馈减小扰动造成的影响。")

    add_heading(doc, "2. PID 三项分别补什么", 1)
    rows = [
        ("环节", "主要作用", "典型副作用"),
        ("P：比例", "响应当前误差；误差越大，修正越强", "过大会引起过冲或振荡"),
        ("I：积分", "累计历史误差，用于消除稳态误差", "堵转或限幅时可能出现积分饱和"),
        ("D：微分", "响应误差变化趋势，抑制过快逼近", "会放大测量噪声，目标突变时需谨慎"),
    ]
    table = doc.add_table(rows=len(rows), cols=3)
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            table.cell(r, c).text = value
    style_table(table)

    add_heading(doc, "3. 一个需要先建立的边界", 1)
    add_body(doc, "PID 能根据反馈纠偏，但不能预知赛道，也不能修复错误的传感器数据。若编码器计数本身不可靠，先把测量链路查清楚，再调整控制参数。")

    doc.add_page_break()
    add_heading(doc, "4. 代码页的版式测试", 1)
    add_body(doc, "下面的 C 代码用于测试等宽字体、关键字着色、中文注释和长行换行。正式教材还会逐行解释，并标明平台、定时周期和适用范围。")
    code = """/* TIM3 更新中断 10 ms：72MHz / 7200 / 100 = 100 Hz */
float Kp = 3.0f, Ki = 0.6f, Kd = 0.0f;

void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim) {
    static float sum = 0, last = 0;
    float e = target - actual;                /* actual 由编码器算出 */
    sum += e;
    float u = Kp * e + Ki * sum + Kd * (e - last);
    last = e;
    if (u > 1000) u = 1000;                   /* 输出限幅：占空比 0~1000 */
    if (u < 0) { u = 0; sum -= e; }           /* 反向积分：饱和了别再攒 */
    __HAL_TIM_SET_COMPARE(&htim1, TIM_CHANNEL_1, (uint32_t)u);
}"""
    add_code_block(doc, code)

    add_heading(doc, "读代码时先看什么", 2)
    for text in [
        "控制周期：代码多久执行一次，Ki、Kd 是否已经包含采样周期。",
        "历史状态：sum 和 last 何时清零，模式切换时会不会保留旧状态。",
        "输出边界：限幅之后，积分是否仍继续向饱和方向增长。",
    ]:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(4)
        add_text(p, text)

    doc.add_page_break()
    add_heading(doc, "5. 排错清单与手写区", 1)
    add_body(doc, "排错表采用“先观察、再定位、后改参数”的顺序。不要把所有异常都归结为 PID 参数不合适。")
    rows = [
        ("观察到的现象", "优先怀疑", "先做什么"),
        ("速度始终低于目标", "供电、死区、纯 P 的稳态误差", "记录目标/实测/输出，再检查最小有效占空比"),
        ("车在目标附近高频抖动", "Kp 过大或 D 放大测量噪声", "暂时降低相关增益，检查原始测速是否跳动"),
        ("堵转后突然冲出", "积分饱和", "检查限幅期间的积分处理和状态清零"),
        ("改定时周期后表现突变", "参数仍按旧周期折算", "先换算 Ki、Kd，再比较相同输入下的输出"),
    ]
    table = doc.add_table(rows=len(rows), cols=3)
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            table.cell(r, c).text = value
    style_table(table)

    add_heading(doc, "底部区域怎样使用", 2)
    add_body(doc, "基础页仍按普通 A4 正文排版。导出后，页面底部额外增加约 42 mm 点阵区，正文不缩小。你可以在 Goodnotes 等笔记软件中写推导、画箭头或记录自己的调参现象。")

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    add_text(p, "样张检查项：", bold=True, size=9.5)
    add_text(p, "正文是否易读；代码是否过密；表格是否清楚；底部空间是否够用；整页适配屏幕后文字是否偏小。", size=9.5)

    doc.save(DOCX)


def export_pdf_with_word():
    ps = ROOT / "export_word_pdf.ps1"
    ps.write_text(r'''param([Parameter(Mandatory=$true)][string]$InputPath,
      [Parameter(Mandatory=$true)][string]$OutputPath)
$ErrorActionPreference = "Stop"
$word = $null
$doc = $null
try {
  $word = New-Object -ComObject Word.Application
  $word.Visible = $false
  $word.DisplayAlerts = 0
  $doc = $word.Documents.Open($InputPath, $false, $true)
  $doc.ExportAsFixedFormat($OutputPath, 17)
} finally {
  if ($doc -ne $null) { $doc.Close($false) }
  if ($word -ne $null) { $word.Quit() }
  if ($doc -ne $null) { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($doc) }
  if ($word -ne $null) { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) }
  [GC]::Collect()
  [GC]::WaitForPendingFinalizers()
}
''', encoding="utf-8-sig")
    shell = "pwsh.exe" if subprocess.run(["where.exe", "pwsh"], capture_output=True).returncode == 0 else "powershell.exe"
    subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps),
                    "-InputPath", str(DOCX), "-OutputPath", str(BASE_PDF)], check=True)


def export_pdf_with_browser():
    candidates = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    ]
    browser = next((path for path in candidates if path.exists()), None)
    if browser is None:
        raise RuntimeError("未找到 Edge 或 Chrome")
    with tempfile.TemporaryDirectory(prefix="_browser_", dir=ROOT) as temp_name:
        temp = Path(temp_name)
        html = temp / "sample.html"
        pdf = temp / "sample.pdf"
        shutil.copyfile(HTML, html)
        command = [
            str(browser), "--headless=new", "--disable-gpu", "--disable-extensions",
            "--disable-background-networking", "--disable-dev-shm-usage", "--no-first-run",
            f"--user-data-dir={temp / 'profile'}", "--no-pdf-header-footer",
            "--print-to-pdf-no-header", f"--print-to-pdf={pdf}", html.as_uri(),
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=90)
        if result.returncode != 0 or not pdf.exists() or pdf.stat().st_size == 0:
            raise RuntimeError(f"浏览器导出失败：{result.returncode}\n{result.stdout}\n{result.stderr}")
        shutil.copyfile(pdf, BASE_PDF)


def annotation_background(width, height, margin, index, total):
    # 72 px per PDF point makes Pillow's saved page dimensions match the target.
    scale = 1
    image = Image.new("RGB", (round(width * scale), round(height * scale)), "white")
    draw = ImageDraw.Draw(image)
    original_height = height - margin
    top = original_height
    draw.line([(0, top), (width, top)], fill=(207, 216, 224), width=1)
    font_path = Path(r"C:\Windows\Fonts\msyh.ttc")
    font = ImageFont.truetype(str(font_path), 10) if font_path.exists() else ImageFont.load_default()
    draw.text((24, top + 10), "手写批注区 · 约 42 mm · 点阵间距 5 mm", font=font, fill=(115, 130, 143))
    page_label = f"版式样张  ·  第 {index + 1} / {total} 页"
    label_box = draw.textbbox((0, 0), page_label, font=font)
    draw.text((width - 24 - (label_box[2] - label_box[0]), height - 17),
              page_label, font=font, fill=(115, 130, 143))
    spacing = 5 / 25.4 * 72
    y = top + 29
    while y < height - 12:
        x = 24.0
        while x < width - 20:
            draw.ellipse((x - 0.65, y - 0.65, x + 0.65, y + 0.65), fill=(190, 201, 210))
            x += spacing
        y += spacing
    target = ROOT / f"_annotation-background-{index}.pdf"
    image.save(target, "PDF", resolution=72.0)
    return target


def add_annotation_area():
    reader = PdfReader(BASE_PDF)
    writer = PdfWriter()
    margin = 42 / 25.4 * 72
    for index, source_page in enumerate(reader.pages):
        width = float(source_page.mediabox.width)
        original_height = float(source_page.mediabox.height)
        height = original_height + margin
        bg_path = annotation_background(width, height, margin, index, len(reader.pages))
        bg_reader = PdfReader(bg_path)
        page = bg_reader.pages[0]
        page.mediabox = RectangleObject((0, 0, width, height))
        page.merge_transformed_page(source_page, Transformation().translate(tx=0, ty=margin), over=True)
        writer.add_page(page)
    writer.add_metadata({
        "/Title": "批注留白样张（非正式教材）",
        "/Subject": "A4 正文不缩放，底部增加约 42 mm 点阵批注区",
        "/Author": "个人教材版式测试",
    })
    writer.add_outline_item("正文与表格", 0)
    writer.add_outline_item("代码版式", 1)
    writer.add_outline_item("排错清单", 2)
    with OUTPUT.open("wb") as f:
        writer.write(f)


def verify():
    base = PdfReader(BASE_PDF)
    output = PdfReader(OUTPUT)
    assert len(output.pages) == 3, len(output.pages)
    assert OUTPUT.read_bytes().startswith(b"%PDF-")
    expected_margin = 42 / 25.4 * 72
    for i, page in enumerate(output.pages):
        assert abs(float(page.mediabox.width) - float(base.pages[i].mediabox.width)) < 1
        assert abs((float(page.mediabox.height) - float(base.pages[i].mediabox.height)) - expected_margin) < 1
    text = "\n".join(page.extract_text() or "" for page in output.pages)
    for required in ("智能车 PID 控制", "批注留白样张", "HAL_TIM_PeriodElapsedCallback", "排错清单"):
        assert required in text, required
    print(f"DOCX: {DOCX}")
    print(f"BASE: {BASE_PDF} ({len(base.pages)} pages)")
    print(f"OUTPUT: {OUTPUT} ({len(output.pages)} pages, {OUTPUT.stat().st_size} bytes)")
    print("Verified: PDF signature, 3 pages, original page width, +42 mm height, key text retained.")


if __name__ == "__main__":
    if not BASE_PDF.exists():
        export_pdf_with_browser()
    add_annotation_area()
    verify()
