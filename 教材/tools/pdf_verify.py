"""Independent structural and raster verification for generated textbook PDFs."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

from pypdf import PdfReader


A4 = (595.276, 841.890)
PT_PER_MM = 72 / 25.4
BODY_RIGHT = (17 + 123) * PT_PER_MM


def _count_outline(items: list) -> int:
    return sum(_count_outline(item) if isinstance(item, list) else 1 for item in items)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def verify_pdf(pdf_path: str | Path, report_path: str | Path, expected: dict[str, Any] | None = None,
               samples_dir: str | Path | None = None, pymupdf_dirs: list[str] | None = None,
               docx_path: str | Path | None = None) -> dict[str, Any]:
    expected = expected or {}
    pdf_path, report_path = Path(pdf_path), Path(report_path)
    errors: list[str] = []
    warnings: list[str] = []
    raw = pdf_path.read_bytes()
    if not raw.startswith(b"%PDF-"):
        errors.append("文件头不是 %PDF-")
    if b"%%EOF" not in raw[-2048:]:
        errors.append("文件尾缺少 %%EOF")
    reader = PdfReader(str(pdf_path), strict=False)
    if reader.is_encrypted:
        errors.append("PDF 被加密，无法执行完整验收")
    page_count = len(reader.pages)
    page_texts: list[str] = []
    bad_sizes: list[dict] = []
    external_links = internal_links = 0
    for index, page in enumerate(reader.pages, 1):
        width, height = float(page.mediabox.width), float(page.mediabox.height)
        if abs(width - A4[0]) > 1.0 or abs(height - A4[1]) > 1.0:
            bad_sizes.append({"page": index, "width": round(width, 2), "height": round(height, 2)})
        try:
            page_texts.append(page.extract_text() or "")
        except Exception as exc:
            page_texts.append("")
            errors.append(f"第 {index} 页文本提取失败：{exc}")
        for reference in page.get("/Annots", []) or []:
            try:
                annotation = reference.get_object()
                if annotation.get("/Subtype") != "/Link":
                    continue
                action = annotation.get("/A")
                if action and action.get("/URI"):
                    external_links += 1
                elif annotation.get("/Dest") or (action and action.get("/S") == "/GoTo"):
                    internal_links += 1
            except Exception as exc:
                warnings.append(f"第 {index} 页链接注释读取失败：{exc}")
    if bad_sizes:
        errors.append(f"存在非 A4 纵向页面：{bad_sizes[:5]}")
    layout = reader.trailer["/Root"].get("/PageLayout")
    if str(layout) != "/OneColumn":
        errors.append(f"PageLayout 应为 /OneColumn，实际为 {layout}")
    try:
        bookmarks = _count_outline(reader.outline)
    except Exception as exc:
        bookmarks = 0
        errors.append(f"书签读取失败：{exc}")
    expected_headings = expected.get("headings", [])
    expected_bookmarks = len(expected_headings)
    if bookmarks < expected_bookmarks:
        errors.append(f"PDF 书签 {bookmarks} 个，少于 Markdown 标题 {expected_bookmarks} 个")
    expected_external = expected.get("external_links", 0)
    if external_links < expected_external:
        errors.append(f"PDF 外部链接 {external_links} 个，少于 DOCX 写入的 {expected_external} 个")
    if expected_headings and internal_links == 0:
        errors.append("目录没有可点击的内部链接")

    toc_index = next((i for i, text in enumerate(page_texts) if "目录" in text), None)
    first_heading = expected_headings[0]["text"] if expected_headings else ""
    body_start = None
    if first_heading:
        normalized_heading = _normalize(first_heading)
        # The cover also contains the book title, and a multi-page TOC repeats
        # the first heading with dot leaders. Start after the TOC and skip
        # leader-only pages so all front-matter pages are excluded from the
        # body right-margin check.
        search_start = toc_index + 1 if toc_index is not None else 1
        body_start = next((i for i, text in enumerate(page_texts)
                           if i >= search_start and normalized_heading in _normalize(text)
                           and not re.search(r"\.{3,}", text)), None)
        if body_start is None:
            body_start = next((i for i, text in enumerate(page_texts)
                               if i >= search_start and normalized_heading in _normalize(text)), None)
    toc_text = ""
    toc_entries = 0
    if toc_index is None:
        errors.append("PDF 中找不到目录页")
    else:
        stop = body_start if body_start is not None and body_start > toc_index else min(page_count, toc_index + 4)
        toc_text = "\n".join(page_texts[toc_index:stop])
        toc_lines = [line.strip() for line in toc_text.splitlines() if line.strip()]
        toc_entries = sum(bool(re.search(r"(?:\.{3,}|\s+)\d+\s*$", line)) for line in toc_lines)
        heading_in_toc = any(_normalize(item["text"])[:10] in _normalize(toc_text) for item in expected_headings[:12])
        if toc_entries == 0 and not heading_in_toc:
            errors.append("目录为空：没有页码条目，也没有章节标题")
        elif not heading_in_toc:
            errors.append("目录页码条目存在，但未匹配任何预期章节标题")
        if toc_entries == 0:
            warnings.append("pypdf 未按行识别目录页码；已用章节标题作非空判据，请查看 PNG 抽样")

    all_text = "\n".join(page_texts)
    normalized_all = _normalize(all_text)
    expected_texts = [expected.get("title", ""), expected.get("version", ""), expected.get("source_date", "")]
    expected_texts += [item["text"] for item in expected_headings]
    missing = [text for text in expected_texts if text and _normalize(text) not in normalized_all]
    if missing:
        errors.append(f"PDF 缺少关键文本：{missing[:6]}")
    markdown_leaks: list[str] = []
    leak_patterns = {
        "fenced code": r"```|~~~",
        "unresolved link": r"!?\[[^\]\n]+\]\([^\)\n]+\)",
        "ATX heading": r"(?m)^\s{0,3}#{1,6}\s+\S",
        "bold marker": r"\*\*[^\s*][^*\n]*\*\*",
    }
    for name, pattern in leak_patterns.items():
        if re.search(pattern, all_text):
            markdown_leaks.append(name)
    if markdown_leaks:
        errors.append(f"PDF 疑似残留 Markdown 标记：{markdown_leaks}")
    formula_count = int(expected.get("formulas", 0))
    formula_leaks = bool(re.search(r"\\{1,4}(?:\(|\)|\[|\]|frac|mathrm|operatorname|Delta|alpha|omega|theta|pi|times)", all_text))
    if formula_count and formula_leaks:
        errors.append("PDF 疑似残留 LaTeX 公式定界符或命令")
    if formula_count and not re.search(r"[α-ωΑ-Ω×≈∑∫≤≥≠→]", all_text):
        errors.append("源文含公式，但 PDF 未提取到预期数学符号")

    page_number_pages = []
    for index, text in enumerate(page_texts, 1):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        # Word emits the PAGE field at the end of the header/footer text line,
        # and usually places that line near the start of the content stream.
        edge_lines = lines[:4] + lines[-4:]
        if any(re.search(rf"(?:^|\s){index}\s*$", line) for line in edge_lines):
            page_number_pages.append(index)
    if page_count >= 3 and len(page_number_pages) < page_count - 1:
        warnings.append(f"仅 {len(page_number_pages)}/{page_count} 页从页眉/页脚文本区识别到物理页码；请人工复核")

    docx_checks: dict[str, Any] = {}
    if docx_path:
        from zipfile import ZipFile
        with ZipFile(docx_path) as archive:
            document_xml = archive.read("word/document.xml").decode("utf-8")
            settings_xml = archive.read("word/settings.xml").decode("utf-8")
            docx_checks = {
                "tocField": "TOC \\o" in document_xml,
                "updateFields": "updateFields" in settings_xml,
                "bookmarkStarts": document_xml.count("bookmarkStart"),
                "repeatHeaders": document_xml.count("tblHeader"),
                "cantSplit": document_xml.count("cantSplit"),
            }
            if not docx_checks["tocField"] or not docx_checks["updateFields"]:
                errors.append("DOCX 缺少真实 TOC 域或 updateFields 设置")
            if docx_checks["cantSplit"]:
                errors.append("DOCX 表格含 w:cantSplit，可能阻止自然跨页")

    raster: dict[str, Any] = {"attempted": False}
    fitz = None
    fitz_errors = []
    for directory in pymupdf_dirs or []:
        try:
            if directory not in sys.path:
                sys.path.insert(0, directory)
            import fitz as candidate
            if hasattr(candidate, "open") and hasattr(candidate, "Matrix"):
                fitz = candidate
                break
        except Exception as exc:
            fitz_errors.append(f"{directory}: {exc}")
    if fitz is None:
        try:
            import fitz as candidate
            if hasattr(candidate, "open") and hasattr(candidate, "Matrix"):
                fitz = candidate
        except Exception as exc:
            fitz_errors.append(str(exc))
    if fitz is None:
        errors.append("未找到可用 PyMuPDF，未渲染抽样 PNG")
    else:
        raster["attempted"] = True
        document = fitz.open(str(pdf_path))
        text_overflow: list[dict] = []
        margin_overflow: list[dict] = []
        short_pages: list[dict] = []
        for index, page in enumerate(document):
            for block in page.get_text("dict")["blocks"]:
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        x0, y0, x1, y1 = span["bbox"]
                        if x0 < -0.5 or y0 < -0.5 or x1 > page.rect.width + 0.5 or y1 > page.rect.height + 0.5:
                            text_overflow.append({"page": index + 1, "text": span["text"][:40], "bbox": [round(v, 1) for v in span["bbox"]]})
                        # Exclude cover, TOC, running header/footer; body text must
                        # leave the requested natural whitespace on the right.
                        excluded = index == 0 or index == toc_index or (body_start is not None and toc_index is not None and toc_index <= index < body_start)
                        if not excluded and 55 < y0 < 790 and x1 > BODY_RIGHT + 3:
                            margin_overflow.append({"page": index + 1, "text": span["text"][:40], "right": round(x1, 1), "limit": round(BODY_RIGHT + 3, 1)})
            body_chars = len(_normalize(page.get_text()))
            if index > 0 and body_chars < 80:
                short_pages.append({"page": index + 1, "characters": body_chars})
        if text_overflow:
            errors.append(f"文本超出页面边界：{text_overflow[:5]}")
        if margin_overflow:
            errors.append(f"正文文本侵入右侧自然留白：{margin_overflow[:5]}")
        if short_pages:
            warnings.append(f"正文短页（可能是一行/一行表格尾页，需看 PNG）：{short_pages}")
        selected = [0]
        if toc_index is not None:
            selected.append(toc_index)
        if body_start is not None:
            selected.append(body_start)
        selected += [page_count // 2, page_count - 1]
        selected += [item["page"] - 1 for item in short_pages]
        selected = sorted(set(i for i in selected if 0 <= i < page_count))[:8]
        if samples_dir:
            samples_dir = Path(samples_dir)
            samples_dir.mkdir(parents=True, exist_ok=True)
            outputs = []
            for index in selected:
                target = samples_dir / f"page-{index + 1:03d}.png"
                document[index].get_pixmap(matrix=fitz.Matrix(1.7, 1.7), alpha=False).save(str(target))
                outputs.append(str(target))
            raster["samples"] = outputs
        raster.update({"fitzVersion": getattr(fitz, "__version__", "unknown"), "textOverflow": text_overflow,
                       "rightMarginOverflow": margin_overflow, "shortPages": short_pages})
        document.close()
    report = {
        "pdf": str(pdf_path), "bytes": len(raw), "pages": page_count, "a4Portrait": not bad_sizes,
        "pageLayout": str(layout), "tocPage": toc_index + 1 if toc_index is not None else None,
        "tocEntries": toc_entries, "bookmarks": bookmarks, "externalLinks": external_links,
        "internalLinks": internal_links, "pageNumberPages": page_number_pages,
        "missingKeyText": missing, "markdownLeaks": markdown_leaks, "formulas": formula_count,
        "formulaLeaks": formula_leaks, "docx": docx_checks,
        "raster": raster, "fitzErrors": fitz_errors, "warnings": warnings, "errors": errors,
        "passed": not errors,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="独立校验教材 PDF，并用隔离 PyMuPDF 渲染抽样页。")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--expect-json", type=Path)
    parser.add_argument("--samples-dir", type=Path)
    parser.add_argument("--pymupdf-dir", action="append", default=[])
    parser.add_argument("--docx", type=Path)
    args = parser.parse_args()
    expected = json.loads(args.expect_json.read_text(encoding="utf-8")) if args.expect_json else {}
    report = verify_pdf(args.pdf, args.report, expected, args.samples_dir, args.pymupdf_dir, args.docx)
    print(json.dumps({"passed": report["passed"], "pages": report["pages"], "errors": report["errors"], "warnings": report["warnings"]}, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
