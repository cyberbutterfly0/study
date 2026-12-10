"""Render parsed textbook Markdown to a Word document with real fields."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import math
import re
from typing import Iterable

from docx import Document as WordDocument
from docx.enum.section import WD_ORIENT
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Mm, Pt, RGBColor
from PIL import Image

from mdlite import Block, Document, Inline, plain_inline, slugify
from latex_lite import latex_to_runs
from mermaid_offline import MermaidError, render_mermaid


ACCENT = "167B78"
TEXT = "182631"
MUTED = "637482"
LIGHT = "F3F7F7"
KEYWORD = "0B5CAD"
COMMENT = "16836B"
STRING = "9A4D16"
NUMBER = "7B4BA6"
WHITE = "FFFFFF"
A4_WIDTH_MM = 210
A4_HEIGHT_MM = 297
PAGE_MARGIN_MM = 17
CONTENT_WIDTH_MM = A4_WIDTH_MM - 2 * PAGE_MARGIN_MM - 53
# Word's PDF text boxes can extend a fraction beyond the nominal paragraph edge.
# Keep 1 mm of layout-side safety instead of relaxing the independent PDF check.
BODY_TEXT_SAFETY_MM = 1


@dataclass
class RenderOptions:
    title: str
    version: str
    source_date: str
    output_dir: Path
    browser: str | None = None
    right_indent_mm: int = 53


def ensure_update_fields(path: Path) -> None:
    """Restore Word's update-on-open flag after COM saves the real TOC."""
    document = WordDocument(str(path))
    settings = document.settings.element
    update = settings.find(qn("w:updateFields"))
    if update is None:
        update = OxmlElement("w:updateFields")
        settings.append(update)
    update.set(qn("w:val"), "true")
    document.save(str(path))


class DocxRenderer:
    def __init__(self, options: RenderOptions):
        self.options = options
        self.doc = WordDocument()
        self.bookmarks: dict[str, int] = {}
        self.block_anchors: dict[tuple[Path, int], str] = {}
        self.anchor_aliases: dict[str, str] = {}
        self.used_bookmarks: set[str] = set()
        self.current_document: Document | None = None
        self.headings: list[dict] = []
        self.warnings: list[str] = []
        self.mermaid_results: list[dict] = []
        self.image_count = 0
        self.table_count = 0
        self.code_count = 0
        self.formula_count = 0
        self.external_links = 0
        self._setup_page()
        self._setup_styles()
        self._setup_settings()

    def _setup_page(self) -> None:
        section = self.doc.sections[0]
        section.orientation = WD_ORIENT.PORTRAIT
        section.page_width, section.page_height = Mm(A4_WIDTH_MM), Mm(A4_HEIGHT_MM)
        section.top_margin = section.bottom_margin = Mm(PAGE_MARGIN_MM)
        section.left_margin = section.right_margin = Mm(PAGE_MARGIN_MM)
        section.header_distance, section.footer_distance = Mm(8), Mm(9)
        self._setup_header_footer(section)

    def _setup_settings(self) -> None:
        settings = self.doc.settings.element
        update = settings.find(qn("w:updateFields"))
        if update is None:
            update = OxmlElement("w:updateFields")
            settings.append(update)
        update.set(qn("w:val"), "true")
        if settings.find(qn("w:doNotAutoCompressPictures")) is None:
            settings.append(OxmlElement("w:doNotAutoCompressPictures"))
        compat = settings.find(qn("w:compat"))
        if compat is None:
            compat = OxmlElement("w:compat")
            settings.append(compat)
        setting = OxmlElement("w:compatSetting")
        setting.set(qn("w:name"), "compatibilityMode")
        setting.set(qn("w:uri"), "http://schemas.microsoft.com/office/word")
        setting.set(qn("w:val"), "15")
        compat.append(setting)
        props = self.doc.core_properties
        props.title = self.options.title
        props.subject = "个人电子教材｜科技风自然留白版"
        props.author = "个人学习资料"
        props.keywords = "电子教材, A4, 自然留白, 连续阅读"
        props.comments = f"版本：{self.options.version}；资料截止：{self.options.source_date}"

    def _setup_styles(self) -> None:
        styles = self.doc.styles
        normal = styles["Normal"]
        self._set_font(normal, 10.5)
        normal.paragraph_format.right_indent = Mm(self.options.right_indent_mm + BODY_TEXT_SAFETY_MM)
        normal.paragraph_format.line_spacing = 1.45
        normal.paragraph_format.space_after = Pt(7)
        normal.paragraph_format.widow_control = True
        for name, size, color, before, after in (
            ("Heading 1", 22, ACCENT, 0, 14),
            ("Heading 2", 15, TEXT, 16, 8),
            ("Heading 3", 12, ACCENT, 12, 6),
            ("Heading 4", 10.5, TEXT, 10, 5),
            ("Heading 5", 10.5, TEXT, 8, 4),
            ("Heading 6", 10.5, MUTED, 8, 4),
        ):
            style = styles[name]
            self._set_font(style, size, color, bold=True)
            pf = style.paragraph_format
            pf.right_indent = Mm(self.options.right_indent_mm)
            pf.space_before, pf.space_after = Pt(before), Pt(after)
            pf.keep_with_next, pf.keep_together, pf.widow_control = True, True, True
            pf.line_spacing = 1.15
        # Word updates the TOC after these styles exist, so page-number tab stops
        # stay inside the same 123 mm reading measure as body text.
        for level in range(1, 4):
            name = f"TOC {level}"
            try:
                style = styles[name]
            except KeyError:
                style = styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
            self._set_font(style, 10.5 if level == 1 else 9.5, TEXT, bold=(level == 1))
            pf = style.paragraph_format
            pf.left_indent = Mm((level - 1) * 5)
            pf.right_indent = Mm(self.options.right_indent_mm)
            pf.space_after = Pt(4)
            pf.tab_stops.add_tab_stop(Mm(CONTENT_WIDTH_MM - (level - 1) * 5), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        for name, size, color in (("Header", 8.5, MUTED), ("Footer", 8.5, MUTED), ("Caption", 9, MUTED)):
            style = styles[name]
            self._set_font(style, size, color)
            style.paragraph_format.line_spacing = 1.0
        styles["Caption"].paragraph_format.right_indent = Mm(self.options.right_indent_mm)
        styles["Caption"].paragraph_format.space_after = Pt(8)

    def _set_font(self, style, size: float, color: str = TEXT, bold: bool | None = None,
                  mono: bool = False) -> None:
        font = style.font
        font.name = "Consolas" if mono else "Calibri"
        font.size = Pt(size)
        font.color.rgb = RGBColor.from_string(color)
        if bold is not None:
            font.bold = bold
        rpr = style.element.get_or_add_rPr()
        fonts = rpr.rFonts
        if fonts is None:
            fonts = OxmlElement("w:rFonts")
            rpr.insert(0, fonts)
        fonts.set(qn("w:ascii"), "Consolas" if mono else "Calibri")
        fonts.set(qn("w:hAnsi"), "Consolas" if mono else "Calibri")
        fonts.set(qn("w:eastAsia"), "Microsoft YaHei")

    def _setup_header_footer(self, section) -> None:
        header = section.header
        p = header.paragraphs[0]
        p.style = self.doc.styles["Header"]
        p.paragraph_format.tab_stops.add_tab_stop(Mm(176), WD_TAB_ALIGNMENT.RIGHT)
        p.add_run(self.options.title + "\t电子教材")
        pPr = p._p.get_or_add_pPr()
        borders = OxmlElement("w:pBdr")
        bottom = OxmlElement("w:bottom")
        for key, value in (("val", "single"), ("sz", "5"), ("space", "5"), ("color", ACCENT)):
            bottom.set(qn("w:" + key), value)
        borders.append(bottom)
        pPr.append(borders)
        footer = section.footer
        p = footer.paragraphs[0]
        p.style = self.doc.styles["Footer"]
        p.paragraph_format.tab_stops.add_tab_stop(Mm(176), WD_TAB_ALIGNMENT.RIGHT)
        p.add_run(f"{self.options.version}  ·  资料截止 {self.options.source_date}\t")
        self._add_field(p, "PAGE", "1")

    def _add_field(self, paragraph, instruction: str, placeholder: str = "") -> None:
        run = paragraph.add_run()
        begin = OxmlElement("w:fldChar")
        begin.set(qn("w:fldCharType"), "begin")
        instr = OxmlElement("w:instrText")
        instr.set(qn("xml:space"), "preserve")
        instr.text = instruction
        separate = OxmlElement("w:fldChar")
        separate.set(qn("w:fldCharType"), "separate")
        text = OxmlElement("w:t")
        text.text = placeholder
        end = OxmlElement("w:fldChar")
        end.set(qn("w:fldCharType"), "end")
        for item in (begin, instr, separate, text, end):
            run._r.append(item)

    def _add_cover(self) -> None:
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(48)
        p.paragraph_format.right_indent = Mm(0)
        run = p.add_run("PERSONAL  /  DIGITAL TEXTBOOK")
        self._format_run(run, 9, ACCENT, bold=True)
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(28)
        p.paragraph_format.space_after = Pt(18)
        p.paragraph_format.right_indent = Mm(12)
        run = p.add_run(self.options.title)
        self._format_run(run, 30, TEXT, bold=True)
        self._paragraph_border(p, "bottom", ACCENT, 18, 12)
        p = self.doc.add_paragraph()
        p.paragraph_format.right_indent = Mm(18)
        p.paragraph_format.space_before = Pt(12)
        run = p.add_run("科技风 · 自然留白 · 纵向连续阅读")
        self._format_run(run, 12, ACCENT)
        for _ in range(6):
            spacer = self.doc.add_paragraph()
            spacer.paragraph_format.space_after = Pt(12)
        for label, value in (("版本", self.options.version), ("资料截止日期", self.options.source_date), ("版式", "A4 · 右侧约 53 mm 自然留白")):
            p = self.doc.add_paragraph()
            p.paragraph_format.right_indent = Mm(18)
            p.paragraph_format.space_after = Pt(6)
            self._format_run(p.add_run(label + "  "), 9, MUTED, bold=True)
            self._format_run(p.add_run(value), 10.5, TEXT)
        self.doc.add_page_break()
        p = self.doc.add_paragraph()
        p.paragraph_format.right_indent = Mm(self.options.right_indent_mm)
        run = p.add_run("目录")
        self._format_run(run, 22, ACCENT, bold=True)
        p.paragraph_format.space_after = Pt(14)
        p = self.doc.add_paragraph()
        p.paragraph_format.right_indent = Mm(self.options.right_indent_mm)
        self._add_field(p, r'TOC \o "1-3" \h \z \u', "在 Word 中更新字段以生成目录")

    def render(self, documents: list[Document], destination: str | Path) -> dict:
        self._register_bookmarks(documents)
        self._add_cover()
        for document in documents:
            self.warnings.extend(document.warnings)
            self._render_document(document)
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(destination)
        return {
            "headings": self.headings,
            "warnings": self.warnings,
            "mermaid": self.mermaid_results,
            "images": self.image_count,
            "tables": self.table_count,
            "code_blocks": self.code_count,
            "formulas": self.formula_count,
            "external_links": self.external_links,
        }

    def _register_bookmarks(self, documents: list[Document]) -> None:
        for document in documents:
            for block in document.blocks:
                if block.kind != "heading":
                    continue
                slug = slugify(plain_inline(block.text, document.references))
                anchor = self._unique_bookmark(slug)
                self.block_anchors[(document.path, block.line)] = anchor
                self.anchor_aliases.setdefault(slug, anchor)

    def _render_document(self, document: Document) -> None:
        self.current_document = document
        for block in document.blocks:
            self._render_block(block, document)
        self.current_document = None

    def _render_block(self, block: Block, document: Document) -> None:
        method = getattr(self, f"_block_{block.kind}", None)
        if method is None:
            raise ValueError(f"未实现 Markdown 块：{block.kind}")
        method(block, document)

    def _block_heading(self, block: Block, document: Document) -> None:
        level = min(max(block.level, 1), 6)
        p = self.doc.add_paragraph(style=f"Heading {level}")
        if level == 1:
            p.paragraph_format.page_break_before = True
        anchor = self.block_anchors[(document.path, block.line)]
        bookmark_id = self.bookmarks[anchor]
        start = OxmlElement("w:bookmarkStart")
        start.set(qn("w:id"), str(bookmark_id))
        start.set(qn("w:name"), anchor)
        p._p.append(start)
        self._add_inlines(p, parse_inline_with_refs(block.text, document))
        end = OxmlElement("w:bookmarkEnd")
        end.set(qn("w:id"), str(bookmark_id))
        p._p.append(end)
        self.headings.append({"level": level, "text": plain_inline(block.text, document.references), "anchor": anchor,
                              "source": document.path.name, "line": block.line})

    def _unique_bookmark(self, base: str) -> str:
        if not base[0].isascii() or not base[0].isalpha():
            base = "h_" + base
        base = re.sub(r"[^A-Za-z0-9_\-]", "_", base)[:38]
        candidate = base
        while candidate in self.used_bookmarks:
            candidate = (base[:30] + "_" + hashlib.sha1((base + str(len(self.used_bookmarks))).encode()).hexdigest()[:7])
        self.used_bookmarks.add(candidate)
        self.bookmarks[candidate] = len(self.bookmarks) + 1
        return candidate

    def _block_math(self, block: Block, document: Document) -> None:
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.right_indent = Mm(self.options.right_indent_mm + BODY_TEXT_SAFETY_MM)
        p.paragraph_format.space_before = Pt(5)
        p.paragraph_format.space_after = Pt(8)
        self._add_math(p, block.text, 11.5)

    def _block_paragraph(self, block: Block, document: Document) -> None:
        p = self.doc.add_paragraph()
        self._add_inlines(p, parse_inline_with_refs(strip_html(block.text), document))

    def _block_quote(self, block: Block, document: Document) -> None:
        # Review workbooks can request answer space without printing ruled boxes.
        # The marker is consumed here and never appears in the delivered PDF.
        answer_space = re.fullmatch(r"\s*【作答留白：(\d+)行?】\s*", block.text)
        if answer_space:
            lines = min(10, max(1, int(answer_space.group(1))))
            p = self.doc.add_paragraph()
            p.paragraph_format.right_indent = Mm(self.options.right_indent_mm + BODY_TEXT_SAFETY_MM)
            p.paragraph_format.space_before = Pt(3)
            p.paragraph_format.space_after = Pt(0)
            self._format_run(p.add_run("作答："), 9.5, MUTED)
            blank = self.doc.add_paragraph()
            blank.paragraph_format.right_indent = Mm(self.options.right_indent_mm + BODY_TEXT_SAFETY_MM)
            blank.paragraph_format.space_before = blank.paragraph_format.space_after = Pt(0)
            blank.paragraph_format.line_spacing = Pt(lines * 18)
            self._format_run(blank.add_run(" "), 9.5, MUTED)
            return
        p = self.doc.add_paragraph()
        pf = p.paragraph_format
        pf.left_indent = Mm(5)
        pf.right_indent = Mm(self.options.right_indent_mm + BODY_TEXT_SAFETY_MM)
        pf.space_before, pf.space_after = Pt(5), Pt(9)
        self._paragraph_border(p, "left", ACCENT, 14, 7)
        self._add_inlines(p, parse_inline_with_refs(strip_html(block.text), document), color=MUTED)

    def _block_hr(self, block: Block, document: Document) -> None:
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(6)
        self._paragraph_border(p, "bottom", MUTED, 5, 1)

    def _block_list(self, block: Block, document: Document) -> None:
        counters: dict[int, int] = {}
        for item in block.children:
            level = min(item.level, 3)
            if item.ordered:
                counters[level] = counters.get(level, item.start - 1) + 1
                marker = f"{counters[level]}."
                for deeper in list(counters):
                    if deeper > level:
                        del counters[deeper]
            else:
                marker = "•" if level == 0 else "–"
            value = item.text
            task = re.match(r"^\[([ xX])\]\s+(.*)$", value, re.S)
            if task:
                marker = "☑" if task.group(1).lower() == "x" else "☐"
                value = task.group(2)
            p = self.doc.add_paragraph()
            pf = p.paragraph_format
            pf.left_indent = Mm(6 + level * 5)
            pf.first_line_indent = Mm(-4.5)
            pf.right_indent = Mm(self.options.right_indent_mm + BODY_TEXT_SAFETY_MM)
            pf.space_after = Pt(3)
            self._format_run(p.add_run(marker + " "), 10, ACCENT, bold=True)
            self._add_inlines(p, parse_inline_with_refs(value, document))

    def _block_table(self, block: Block, document: Document) -> None:
        rows, columns = block.rows, len(block.rows[0])
        table = self.doc.add_table(rows=len(rows), cols=columns)
        self.table_count += 1
        table.alignment = WD_TABLE_ALIGNMENT.LEFT
        table.autofit = False
        tbl_pr = table._tbl.tblPr
        layout = tbl_pr.find(qn("w:tblLayout"))
        if layout is None:
            layout = OxmlElement("w:tblLayout")
            tbl_pr.append(layout)
        layout.set(qn("w:type"), "fixed")
        widths = self._column_widths(rows)
        font_size = 8.5 if columns <= 4 else 7.5
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                cell = table.cell(r, c)
                cell.width = Mm(widths[c])
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                self._cell_margins(cell, 70, 85)
                p = cell.paragraphs[0]
                p.paragraph_format.right_indent = Mm(0)
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(2)
                p.paragraph_format.line_spacing = 1.2
                p.alignment = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
                               "right": WD_ALIGN_PARAGRAPH.RIGHT}[block.aligns[c]]
                self._add_inlines(p, parse_inline_with_refs(value, document), size=font_size,
                                  color=WHITE if r == 0 else TEXT, bold=(r == 0))
                self._shade(cell, ACCENT if r == 0 else LIGHT if r % 2 == 0 else WHITE)
                self._cell_borders(cell, ACCENT if r == 0 else "DCE7E8")
        for cell in table.rows[0].cells:
            cell.paragraphs[0].paragraph_format.keep_with_next = True
            tr_pr = table.rows[0]._tr.get_or_add_trPr()
            if tr_pr.find(qn("w:tblHeader")) is None:
                repeat = OxmlElement("w:tblHeader")
                repeat.set(qn("w:val"), "true")
                tr_pr.append(repeat)
        if len(rows) >= 3:
            for cell in table.rows[-2].cells:
                for p in cell.paragraphs:
                    p.paragraph_format.keep_with_next = True
        # Explicitly allow every row to split; do not emit w:cantSplit.
        for row in table.rows:
            row.height_rule = WD_ROW_HEIGHT_RULE.AUTO
            tr_pr = row._tr.get_or_add_trPr()
            for cant_split in tr_pr.findall(qn("w:cantSplit")):
                tr_pr.remove(cant_split)
        after = self.doc.add_paragraph()
        after.paragraph_format.space_after = Pt(2)
        after.paragraph_format.space_before = Pt(0)
        after.paragraph_format.line_spacing = Pt(2)
        after.paragraph_format.right_indent = Mm(self.options.right_indent_mm)

    def _column_widths(self, rows: list[list[str]]) -> list[float]:
        weights = []
        for column in range(len(rows[0])):
            longest = max(display_width(re.sub(r"[`*_~]", "", row[column])) for row in rows[:21])
            weights.append(max(8, min(32, longest)))
        total = sum(weights)
        widths = [CONTENT_WIDTH_MM * weight / total for weight in weights]
        minimum = min(18, CONTENT_WIDTH_MM / len(weights) * 0.62)
        widths = [max(minimum, width) for width in widths]
        factor = CONTENT_WIDTH_MM / sum(widths)
        return [width * factor for width in widths]

    def _block_code(self, block: Block, document: Document) -> None:
        if block.language in {"mermaid", "mmd"}:
            self._block_mermaid(block, document)
            return
        self.code_count += 1
        table = self.doc.add_table(rows=0, cols=1)
        table.alignment = WD_TABLE_ALIGNMENT.LEFT
        table.autofit = False
        raw_lines = block.text.split("\n")
        longest = max((display_width(line.expandtabs(4)) for line in raw_lines), default=1)
        size = max(6.4, min(8.2, 8.2 * 76 / max(longest, 1)))
        wrap_at = max(42, int(76 * 8.2 / size))
        visual_lines: list[tuple[int | None, str]] = []
        for number, raw in enumerate(raw_lines, 1):
            wrapped = wrap_code(raw.expandtabs(4), wrap_at)
            visual_lines.extend((number if index == 0 else None, value) for index, value in enumerate(wrapped))
        for index, (number, line) in enumerate(visual_lines):
            # One small row per visual line prevents Word from moving a single
            # oversized code row to a fresh page and leaving a heading-only page.
            cell = table.add_row().cells[0]
            cell.width = Mm(CONTENT_WIDTH_MM)
            self._cell_margins(cell, 0, 110)
            self._shade(cell, LIGHT)
            edges = (("top",) if index == 0 else ()) + (("bottom",) if index == len(visual_lines) - 1 else ())
            self._cell_borders(cell, "DCE7E8", edges)
            p = cell.paragraphs[0]
            pf = p.paragraph_format
            pf.right_indent = Mm(0)
            pf.space_before = pf.space_after = Pt(0)
            pf.line_spacing = 1.12
            pf.tab_stops.add_tab_stop(Mm(8), WD_TAB_ALIGNMENT.LEFT)
            pf.keep_together = False
            pf.widow_control = False
            if index < len(visual_lines) - 1 and index < 1:
                pf.keep_with_next = True
            if index == len(visual_lines) - 2:
                pf.keep_with_next = True
            number_run = p.add_run(f"{number:>3}" if number is not None else "   ")
            self._format_run(number_run, size, MUTED, mono=True)
            self._format_run(p.add_run("\t"), size, TEXT, mono=True)
            self._add_highlighted_code(p, line, block.language, size)
        # Each visual line is a row and may flow independently; no row is locked.
        for row in table.rows:
            tr_pr = row._tr.get_or_add_trPr()
            for cant_split in tr_pr.findall(qn("w:cantSplit")):
                tr_pr.remove(cant_split)
        if block.title:
            self._caption(block.title)
        else:
            after = self.doc.add_paragraph()
            after.paragraph_format.line_spacing = Pt(3)
            after.paragraph_format.space_after = Pt(2)

    def _block_mermaid(self, block: Block, document: Document) -> None:
        cache = self.options.output_dir / ".build" / safe_filename(self.options.title) / "mermaid"
        digest = hashlib.sha256(block.text.encode("utf-8")).hexdigest()[:16]
        target = cache / f"{document.path.stem}-{block.line}-{digest}.png"
        try:
            result = render_mermaid(block.text, target, cache / "work", self.options.browser)
        except MermaidError as exc:
            raise MermaidError(f"{document.path}:{block.line} Mermaid 离线渲染失败：{exc}") from exc
        result.update({"source": str(document.path), "line": block.line})
        self.mermaid_results.append(result)
        self.warnings.extend(f"{document.path.name}:{block.line} {warning}" for warning in result["warnings"])
        self._insert_picture(target, block.title or "Mermaid 图")

    def _block_image(self, block: Block, document: Document) -> None:
        path = resolve_image(document.path, block.url)
        self._insert_picture(path, block.title or block.text)

    def _insert_picture(self, path: Path, caption: str = "") -> None:
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.right_indent = Mm(self.options.right_indent_mm)
        p.paragraph_format.keep_with_next = bool(caption)
        run = p.add_run()
        width, height = image_size(path)
        run.add_picture(str(path), width=Mm(width), height=Mm(height))
        self.image_count += 1
        if caption:
            self._caption(caption)

    def _caption(self, text: str) -> None:
        p = self.doc.add_paragraph(style="Caption")
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self._add_inlines(p, parse_inline_with_refs(strip_html(text), None))

    def _add_inlines(self, paragraph, tokens: list[Inline], size: float = 10.5,
                     color: str = TEXT, bold: bool = False, italic: bool = False) -> None:
        for token in tokens:
            if token.kind == "text":
                self._format_run(paragraph.add_run(token.text), size, color, bold, italic)
            elif token.kind == "code":
                run = paragraph.add_run(token.text)
                self._format_run(run, max(7.5, size - 0.5), TEXT, bold, italic, mono=True)
                self._shade_run(run, LIGHT)
            elif token.kind == "math":
                self._add_math(paragraph, token.text, size, bold)
            elif token.kind in {"strong", "em", "strike"}:
                before = len(paragraph.runs)
                self._add_inlines(paragraph, token.children, size, color,
                                  bold or token.kind == "strong", italic or token.kind == "em")
                if token.kind == "strike":
                    for run in paragraph.runs[before:]:
                        run.font.strike = True
            elif token.kind == "link":
                self._add_hyperlink(paragraph, token, size, color, bold, italic)
            elif token.kind == "image":
                if self.current_document is None:
                    raise ValueError("行内图片缺少 Markdown 源文件上下文。")
                path = resolve_image(self.current_document.path, token.url)
                width, height = image_size(path)
                paragraph.add_run().add_picture(str(path), width=Mm(width), height=Mm(height))
                self.image_count += 1
            elif token.kind == "break":
                paragraph.add_run().add_break()
            elif token.kind == "softbreak":
                # CJK soft wraps join naturally; Latin prose gets one space.
                previous = paragraph.text[-1:] if paragraph.text else ""
                following = next_text(tokens, token)
                spacer = "" if is_cjk(previous) and is_cjk(following[:1]) else " "
                if spacer:
                    self._format_run(paragraph.add_run(spacer), size, color)

    def _add_math(self, paragraph, source: str, size: float = 10.5, bold: bool = False) -> None:
        for text, script, upright in latex_to_runs(source):
            for index, part in enumerate(text.split("\n")):
                if index:
                    paragraph.add_run().add_break()
                if not part:
                    continue
                run = self._format_run(paragraph.add_run(part), size, TEXT, bold, not upright)
                run.font.name = "Cambria Math"
                fonts = run._r.get_or_add_rPr().rFonts
                for name in ("ascii", "hAnsi", "eastAsia"):
                    fonts.set(qn(f"w:{name}"), "Cambria Math")
                if script == "sub":
                    run.font.subscript = True
                elif script == "sup":
                    run.font.superscript = True
        self.formula_count += 1

    def _add_hyperlink(self, paragraph, token: Inline, size: float, color: str,
                       bold: bool, italic: bool) -> None:
        url = token.url.strip()
        hyperlink = OxmlElement("w:hyperlink")
        if url.startswith("#"):
            anchor = url[1:]
            if anchor not in self.used_bookmarks:
                anchor = self.anchor_aliases.get(slugify(anchor), anchor)
            if anchor not in self.used_bookmarks:
                raise ValueError(f"内部链接指向不存在的标题锚点：{url}")
            hyperlink.set(qn("w:anchor"), anchor)
            hyperlink.set(qn("w:history"), "1")
        else:
            relationship = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
            hyperlink.set(qn("r:id"), relationship)
            self.external_links += 1
        before = list(paragraph._p)
        children = token.children or [Inline("text", token.text or url)]
        self._add_inlines(paragraph, children, size, ACCENT, bold, italic)
        added = [element for element in paragraph._p if element not in before]
        for element in added:
            paragraph._p.remove(element)
            if element.tag == qn("w:r"):
                rpr = element.get_or_add_rPr()
                underline = rpr.find(qn("w:u"))
                if underline is None:
                    underline = OxmlElement("w:u")
                    rpr.append(underline)
                underline.set(qn("w:val"), "single")
            hyperlink.append(element)
        paragraph._p.append(hyperlink)

    def _add_highlighted_code(self, paragraph, line: str, language: str, size: float) -> None:
        keywords = {
            "python": "and as assert async await break class continue def del elif else except False finally for from global if import in is lambda None nonlocal not or pass raise return True try while with yield",
            "java": "abstract assert boolean break byte case catch char class const continue default do double else enum extends final finally float for if implements import instanceof int interface long native new package private protected public return short static strictfp super switch synchronized this throw throws transient try void volatile while var record sealed true false null",
            "c": "auto break case char const continue default do double else enum extern float for goto if inline int long register restrict return short signed sizeof static struct switch typedef union unsigned void volatile while bool true false NULL",
            "cpp": "auto bool break case catch char class const constexpr continue decltype default delete do double else enum explicit export extern false float for friend if inline int long namespace new noexcept nullptr operator private protected public register return short signed sizeof static struct switch template this throw true try typedef typename union unsigned using virtual void volatile while",
            "bash": "if then else elif fi for while in do done case esac function select until echo cd ls export local return exit set source sudo npm node python pip",
            "powershell": "param if else elseif foreach for while function return Write-Output Set-Content New-Object",
            "yaml": "true false null yes no on off",
            "json": "true false null",
            "xml": "xml version encoding",
        }
        language = {"py": "python", "js": "java", "javascript": "java", "ts": "java", "typescript": "java",
                    "sh": "bash", "shell": "bash", "ps1": "powershell", "yml": "yaml", "c++": "cpp"}.get(language, language)
        words = keywords.get(language, "")
        pattern = r'(?P<string>"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')'
        if language in {"python", "bash", "yaml", "powershell"}:
            pattern += r"|(?P<comment>\#.*$)"
        else:
            pattern += r"|(?P<comment>//.*$|<!--.*-->)"
        if words:
            pattern += r"|(?P<keyword>\b(?:" + "|".join(re.escape(word) for word in words.split()) + r")\b)"
        pattern += r"|(?P<number>\b(?:0[xX][0-9A-Fa-f]+|\d+(?:\.\d+)?)\b)"
        position = 0
        for match in re.finditer(pattern, line):
            if match.start() > position:
                self._format_run(paragraph.add_run(line[position:match.start()]), size, TEXT, mono=True)
            kind = match.lastgroup or "text"
            color = {"string": STRING, "comment": COMMENT, "keyword": KEYWORD, "number": NUMBER}.get(kind, TEXT)
            self._format_run(paragraph.add_run(match.group(0)), size, color, mono=True)
            position = match.end()
        if position < len(line):
            self._format_run(paragraph.add_run(line[position:]), size, TEXT, mono=True)

    def _format_run(self, run, size: float, color: str = TEXT, bold: bool = False,
                    italic: bool = False, mono: bool = False):
        run.font.name = "Consolas" if mono else "Calibri"
        run.font.size = Pt(size)
        run.font.color.rgb = RGBColor.from_string(color)
        run.bold, run.italic = bold, italic
        rpr = run._r.get_or_add_rPr()
        fonts = rpr.rFonts
        if fonts is None:
            fonts = OxmlElement("w:rFonts")
            rpr.insert(0, fonts)
        fonts.set(qn("w:ascii"), "Consolas" if mono else "Calibri")
        fonts.set(qn("w:hAnsi"), "Consolas" if mono else "Calibri")
        fonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        return run

    def _paragraph_border(self, paragraph, edge: str, color: str, size: int, space: int) -> None:
        ppr = paragraph._p.get_or_add_pPr()
        borders = ppr.find(qn("w:pBdr"))
        if borders is None:
            borders = OxmlElement("w:pBdr")
            ppr.append(borders)
        border = OxmlElement("w:" + edge)
        for key, value in (("val", "single"), ("sz", str(size)), ("space", str(space)), ("color", color)):
            border.set(qn("w:" + key), value)
        borders.append(border)

    def _shade(self, cell, fill: str) -> None:
        tcpr = cell._tc.get_or_add_tcPr()
        shd = tcpr.find(qn("w:shd"))
        if shd is None:
            shd = OxmlElement("w:shd")
            tcpr.append(shd)
        shd.set(qn("w:fill"), fill)

    def _shade_run(self, run, fill: str) -> None:
        rpr = run._r.get_or_add_rPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), fill)
        rpr.append(shd)

    def _cell_margins(self, cell, top_bottom: int, left_right: int) -> None:
        tcpr = cell._tc.get_or_add_tcPr()
        margins = tcpr.find(qn("w:tcMar"))
        if margins is None:
            margins = OxmlElement("w:tcMar")
            tcpr.append(margins)
        for edge, value in (("top", top_bottom), ("left", left_right), ("bottom", top_bottom), ("right", left_right)):
            node = margins.find(qn("w:" + edge))
            if node is None:
                node = OxmlElement("w:" + edge)
                margins.append(node)
            node.set(qn("w:w"), str(value))
            node.set(qn("w:type"), "dxa")

    def _cell_borders(self, cell, color: str, edges: tuple[str, ...] = ("top", "bottom")) -> None:
        tcpr = cell._tc.get_or_add_tcPr()
        borders = tcpr.find(qn("w:tcBorders"))
        if borders is None:
            borders = OxmlElement("w:tcBorders")
            tcpr.append(borders)
        for edge in edges:
            node = OxmlElement("w:" + edge)
            for key, value in (("val", "single"), ("sz", "4"), ("color", color)):
                node.set(qn("w:" + key), value)
            borders.append(node)


def parse_inline_with_refs(text: str, document: Document | None) -> list[Inline]:
    from mdlite import parse_inline
    return parse_inline(text, document.references if document else None)


def next_text(tokens: list[Inline], current: Inline) -> str:
    try:
        index = tokens.index(current)
    except ValueError:
        return ""
    for token in tokens[index + 1 :]:
        if token.text:
            return token.text
        if token.children:
            return plain_from_tokens(token.children)
    return ""


def plain_from_tokens(tokens: list[Inline]) -> str:
    return "".join(token.text or plain_from_tokens(token.children) for token in tokens)


def is_cjk(value: str) -> bool:
    return bool(value) and "\u2e80" <= value[0] <= "\u9fff"


def display_width(text: str) -> int:
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1 for char in text)


def wrap_code(line: str, limit: int) -> list[str]:
    if not line:
        return [""]
    result: list[str] = []
    remaining = line
    while display_width(remaining) > limit:
        width = 0
        cut = 0
        last_space = -1
        for index, char in enumerate(remaining):
            step = 2 if ord(char) > 127 else 1
            if width + step > limit:
                cut = index
                break
            width += step
            if char.isspace() or char in ",;/)]}":
                last_space = index + 1
        if last_space >= max(4, int(cut * 0.62)):
            cut = last_space
        if cut <= 0:
            cut = 1
        result.append(remaining[:cut])
        remaining = "  " + remaining[cut:].lstrip(" ")
    result.append(remaining)
    return result


def strip_html(text: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    return re.sub(r"</?[A-Za-z][^>]*>", "", text)


def resolve_image(source_path: Path, url: str) -> Path:
    if re.match(r"^https?://", url, re.I):
        raise ValueError(f"离线构建不下载远程图片：{url}；请先人工下载并在 Markdown 中改为相对路径。")
    if url.startswith("data:"):
        raise ValueError("data URI 图片尚未支持；请另存为 PNG/JPEG 后引用。")
    path = Path(url.replace("%20", " "))
    if not path.is_absolute():
        path = source_path.parent / path
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Markdown 图片不存在：{path}")
    with Image.open(path) as image:
        image.verify()
    return path


def image_size(path: Path) -> tuple[float, float]:
    with Image.open(path) as image:
        px_w, px_h = image.size
        dpi = image.info.get("dpi", (96, 96))
        dpi_x = dpi[0] if dpi and dpi[0] else 96
    width = min(CONTENT_WIDTH_MM, px_w / dpi_x * 25.4)
    height = width * px_h / px_w
    if height > 205:
        height = 205
        width = height * px_w / px_h
    return width, height


def safe_filename(value: str) -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .")
    return value or "book"
