from pathlib import Path
from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

ROOT = Path(r"E:\dsh结算\study\教材\样张\科技风自然留白版")
ROOT.mkdir(parents=True, exist_ok=True)

INK = "182631"
MUTED = "637482"
ACCENT = "167B78"
HAIRLINE = "D8E1E4"
SOFT = "F3F7F7"


def rgb(value):
    return RGBColor.from_string(value)


def set_font(run, east="微软雅黑", size=10, color=INK, bold=False, latin=None):
    run.font.name = latin or east
    rpr = run._element.get_or_add_rPr()
    rpr.rFonts.set(qn("w:eastAsia"), east)
    rpr.rFonts.set(qn("w:ascii"), latin or east)
    rpr.rFonts.set(qn("w:hAnsi"), latin or east)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = rgb(color)


def set_run(p, text, east="微软雅黑", size=10, color=INK, bold=False, latin=None):
    set_font(p.add_run(text), east, size, color, bold, latin)


def clear(cell):
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    return p


def para(doc, text="", size=10.5, color=INK, bold=False, before=0, after=0,
         line=1.45, east="微软雅黑", latin=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = line
    if text:
        set_run(p, text, east, size, color, bold, latin)
    return p


def margins(cell, top=80, start=80, bottom=80, end=80):
    tcpr = cell._tc.get_or_add_tcPr()
    node = tcpr.first_child_found_in("w:tcMar")
    if node is None:
        node = OxmlElement("w:tcMar")
        tcpr.append(node)
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        e = node.find(qn(f"w:{name}"))
        if e is None:
            e = OxmlElement(f"w:{name}")
            node.append(e)
        e.set(qn("w:w"), str(value))
        e.set(qn("w:type"), "dxa")


def no_borders(table):
    tblpr = table._tbl.tblPr
    node = tblpr.first_child_found_in("w:tblBorders")
    if node is None:
        node = OxmlElement("w:tblBorders")
        tblpr.append(node)
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{side}")
        e.set(qn("w:val"), "nil")
        node.append(e)


def fixed_table(table, widths_mm):
    table.autofit = False
    table.allow_autofit = False
    tblpr = table._tbl.tblPr
    layout = tblpr.first_child_found_in("w:tblLayout")
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tblpr.append(layout)
    layout.set(qn("w:type"), "fixed")
    grid = table._tbl.tblGrid
    for i, width in enumerate(widths_mm):
        if i < len(grid.gridCol_lst):
            grid.gridCol_lst[i].set(qn("w:w"), str(int(width * 56.6929)))
    for row in table.rows:
        for i, width in enumerate(widths_mm):
            row.cells[i].width = Mm(width)
    return table


def borders(cell, **sides):
    tcpr = cell._tc.get_or_add_tcPr()
    node = tcpr.first_child_found_in("w:tcBorders")
    if node is None:
        node = OxmlElement("w:tcBorders")
        tcpr.append(node)
    for side, attrs in sides.items():
        e = node.find(qn(f"w:{side}"))
        if e is None:
            e = OxmlElement(f"w:{side}")
            node.append(e)
        for key, value in attrs.items():
            e.set(qn(f"w:{key}"), str(value))


def shade(cell, fill):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = tcpr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tcpr.append(shd)
    shd.set(qn("w:fill"), fill)


def keep_with_next(p):
    p.paragraph_format.keep_with_next = True


def page_base():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Mm(210)
    sec.page_height = Mm(297)
    sec.top_margin = Mm(14)
    sec.bottom_margin = Mm(14)
    sec.left_margin = Mm(17)
    sec.right_margin = Mm(17)
    sec.header_distance = Mm(6)
    sec.footer_distance = Mm(7)
    normal = doc.styles["Normal"]
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = 1.45
    header = sec.header.paragraphs[0]
    header.paragraph_format.space_after = Pt(0)
    set_run(header, "CONTROL NOTES", "等线", 7.5, MUTED, latin="Consolas")
    set_run(header, " " * 31 + "智能车控制基础 / 反馈系统", "等线", 7.5, MUTED)
    ppr = header._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for k, v in (("val", "single"), ("sz", "4"), ("space", "5"), ("color", HAIRLINE)):
        bottom.set(qn(f"w:{k}"), v)
    pbdr.append(bottom)
    ppr.append(pbdr)
    footer = sec.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run(footer, "智能车 · PID 控制     ", "等线", 7.5, MUTED)
    run = footer.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    text = OxmlElement("w:instrText")
    text.set(qn("xml:space"), "preserve")
    text.text = "PAGE"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, text, end])
    set_font(run, "Consolas", 7.5, MUTED, latin="Consolas")
    return doc


def title_block(doc):
    p = para(doc, before=4, after=3, line=1.0)
    set_run(p, "智能车控制基础 / 反馈系统", "等线", 8, ACCENT)
    p = para(doc, after=2, line=1.0)
    set_run(p, "从开环到闭环", size=24, bold=True)
    p = para(doc, after=7, line=1.0, east="等线")
    set_run(p, "反馈如何改变一辆车的行为", "等线", 10.5, MUTED)
    ppr = p._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for k, v in (("val", "single"), ("sz", "12"), ("space", "7"), ("color", ACCENT)):
        bottom.set(qn(f"w:{k}"), v)
    pbdr.append(bottom)
    ppr.append(pbdr)


def body_with_space(doc, text):
    # A fixed right indent leaves usable white space without creating an
    # unbreakable table row. The paragraph can therefore continue across pages.
    p = para(doc, text, size=10.5, after=4, line=1.45)
    p.paragraph_format.right_indent = Mm(53)
    return p


def section(doc, number, text):
    p = para(doc, "", before=5, after=5, line=1.0)
    set_run(p, number, "Consolas", 12, ACCENT, latin="Consolas")
    set_run(p, "   " + text, size=14, bold=True)
    keep_with_next(p)


def comparison_table(doc):
    rows = [
        ("环节", "主要作用", "需要警惕"),
        ("P  比例", "响应当前误差，误差越大修正越强", "过冲、振荡"),
        ("I  积分", "累计历史误差，消除稳态误差", "积分饱和"),
        ("D  微分", "响应误差变化趋势，抑制过快逼近", "放大测量噪声"),
    ]
    table = fixed_table(doc.add_table(rows=4, cols=3), [26, 95, 51])
    no_borders(table)
    for r, values in enumerate(rows):
        for c, value in enumerate(values):
            cell = table.cell(r, c)
            margins(cell, top=105, start=110, bottom=105, end=110)
            p = clear(cell)
            p.paragraph_format.line_spacing = 1.25
            set_run(p, value, size=8.8 if r == 0 else 9.2,
                    color=MUTED if r == 0 else INK)
            borders(cell, bottom={"val": "single", "sz": "5" if r in (0, 3) else "3",
                                  "color": "8CA4AA" if r in (0, 3) else HAIRLINE})
            if r == 0:
                shade(cell, SOFT)
    para(doc, "", size=3, after=2, line=1.0)


def flow_diagram(doc):
    table = fixed_table(doc.add_table(rows=1, cols=7), [26, 7, 24, 7, 25, 7, 28])
    no_borders(table)
    labels = ["目标速度", "→", "计算误差", "→", "PID 控制器", "→", "调整输出"]
    for i, label in enumerate(labels):
        cell = table.cell(0, i)
        margins(cell, top=120, start=40, bottom=120, end=40)
        p = clear(cell)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if label == "→":
            set_run(p, label, "Consolas", 12, ACCENT, latin="Consolas")
        else:
            set_run(p, label, size=9.2, bold=True)
            borders(cell,
                    top={"val": "single", "sz": "5", "color": HAIRLINE},
                    bottom={"val": "single", "sz": "5", "color": HAIRLINE})
    p = para(doc, "", before=3, after=1, line=1.0)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run(p, "← 编码器测量实际速度，再送回误差计算                         ", "等线", 8.5, MUTED)


def code_block(doc, code):
    table = fixed_table(doc.add_table(rows=1, cols=1), [124])
    no_borders(table)
    cell = table.cell(0, 0)
    shade(cell, "F5F7F8")
    margins(cell, top=110, start=140, bottom=100, end=120)
    clear(cell)
    for idx, line in enumerate(code.splitlines(), 1):
        p = cell.paragraphs[0] if idx == 1 else cell.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.08
        set_run(p, f"{idx:02d}  ", "Consolas", 8.2, MUTED, latin="Consolas")
        if line.strip().startswith("/*") or line.strip().startswith("//"):
            set_run(p, line, "等线", 8.2, "527461", latin="Consolas")
            continue
        for token in __import__("re").split(r"(\b\w+\b)", line):
            if not token:
                continue
            keyword = token in {"float", "static", "if", "return", "void"}
            set_run(p, token, "Consolas", 8.2,
                    "1F4E79" if keyword else INK, keyword, latin="Consolas")


def build():
    doc = page_base()
    title_block(doc)
    body_with_space(doc, "开环（Open-loop，开环控制）是认定“占空比 40% 对应 2 m/s”，于是写死 40%。但电池电压、地面摩擦、车重和坡度都会变化，同一个占空比不可能始终得到同一个速度。")
    body_with_space(doc, "闭环（Closed-loop，闭环控制）则周期性测量实际速度，用目标值减去实测值得到误差，再根据误差调整输出。它不是提前猜中答案，而是持续根据反馈纠偏。")
    section(doc, "02", "PID 三项分别补什么")
    comparison_table(doc)
    body_with_space(doc, "P（Proportional，比例）响应当前误差；I（Integral，积分）累计历史误差；D（Derivative，微分）响应误差的变化趋势。三项共同决定输出，但每项也带来自己的风险。调整前先确认采样周期、测量单位和输出限幅，否则参数之间无法比较。")

    section(doc, "03", "反馈链怎样闭合")
    flow_diagram(doc)
    body_with_space(doc, "编码器（Encoder，测量车轮转动）提供实际速度。控制器读取目标速度与实际速度之差，计算新的 PWM（Pulse Width Modulation，脉宽调制）占空比。执行器改变车轮速度后，编码器再次测量，反馈链因此不断重复。")
    body_with_space(doc, "这里要区分两件事：控制器负责根据误差纠偏，测量链负责提供可信数据。若编码器计数错误、采样周期不稳定或速度换算有误，再精细的 PID 参数也只是在放大错误。")

    section(doc, "04", "用一段代码看输入、状态和输出")
    body_with_space(doc, "下面的示例只展示离散 PID（比例—积分—微分控制）的基本结构。正式使用时还要确认控制周期、积分清零条件、微分滤波和输出限幅。")
    code_block(doc, """float Kp = 3.0f, Ki = 0.6f, Kd = 0.0f;
float update_pid(float target, float actual) {
    static float sum = 0.0f, last = 0.0f;
    float error = target - actual;
    sum += error;
    float derivative = error - last;
    last = error;
    float output = Kp * error + Ki * sum + Kd * derivative;
    if (output > 1000.0f) output = 1000.0f;
    if (output < 0.0f) output = 0.0f;
    return output;
}""")
    body_with_space(doc, "error（误差）是当前输入之差；sum（累计误差）和 last（上一次误差）是历史状态；output（控制输出）还要经过限幅。换到别的车上时，不能直接照搬这三个增益，因为电机、负载、采样周期和输出范围都可能不同。")

    section(doc, "05", "调参前先排除测量问题")
    body_with_space(doc, "先看原始数据，再决定改哪一项：目标值是否稳定，实际速度是否跳动，输出是否触及上下限，控制周期是否符合设计。把这四类信息放在一起，才能判断问题来自测量、执行器还是控制参数。")
    body_with_space(doc, "例如，低速不转可能是输出未越过静摩擦死区，并不等于比例增益太小。堵转后突然冲出则应检查积分饱和：输出虽被限幅，积分仍在同向累计。")

    path = ROOT / "科技风自然留白版.docx"
    doc.save(path)
    print(path)


if __name__ == "__main__":
    build()
